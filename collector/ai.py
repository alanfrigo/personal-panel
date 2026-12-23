"""AI plans: quota and pace per account, tokens per tool, and 9router.

Reads existing credentials only to query the quota at the provider itself.
Never stores, renews or returns tokens.
"""
import concurrent.futures as cf
import glob
import json
import os
import re
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import core as n

PROV = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}
WARN, CRITICAL_AT = 75, 90
accounts = {}    # key -> account with its windows
hist = {}        # key -> {window: [[t, p], ...]}
usage = {}       # tool -> {15 min block: [calls, tokens, generated, cache]}
projects = {}    # (tool, project) -> {15 min block: [calls, tokens, generated, cache]}
log_models = {}  # (tool, model) -> {15 min block: [calls, tokens, generated, cache]}
sessions = []    # latest sessions, from every tool
router = {}
WINDOWS = ("24h", "7", "30", "mtd")  # periods offered for use


def reach(w):
    """When the period `w` starts, and the same stretch before it, up to the same time of day: (start, start before, end before)."""
    now = time.time()
    if w == "24h":
        a = (now // 3600 - 23) * 3600
        return a, a - 86400, now - 86400
    a, b = (datetime(d.year, d.month, d.day).timestamp() for d, _ in n.span(w, date.today()))
    return a, b, min(a, b + now - a)


# ── quotas ──────────────────────────────────────────────────────
def window(handle, used, reset, dur=None):
    return {"r": handle, "p": max(0.0, min(100.0, float(used))), "z": n.epoch(reset), "d": dur}


def quota_claude(c):
    h = {"Authorization": f"Bearer {c['token']}", "anthropic-beta": "oauth-2025-04-20"}
    u = n.api("https://api.anthropic.com/api/oauth/usage", h)
    js = []
    for l in u.get("limits") or []:
        esc = l.get("scope") or {}
        name = ((esc.get("model") or esc.get("surface") or {}).get("display_name")) or ""
        label, dur = {"session": ("5 hours", 18000), "weekly_all": ("Week", 604800), "team_daily": ("Team, day", 86400),
                    "team_weekly": ("Team, week", 604800)}.get(l["kind"], (name or l["kind"], 604800 if "week" in l["kind"] else None))
        # specific limits with no use would only take up space
        if l["kind"] not in ("session", "weekly_all") and not l.get("percent"):
            continue
        p = l.get("percent_precise")
        js.append(window(label, l["percent"] if p is None else p, l.get("resets_at"), dur))
    if not js:
        for k, label, dur in (("five_hour", "5 hours", 18000), ("seven_day", "Week", 604800)):
            if u.get(k):
                js.append(window(label, u[k]["utilization"], u[k].get("resets_at"), dur))
    return js


def quota_codex(c):
    h = {"Authorization": f"Bearer {c['token']}", "User-Agent": "codex-cli"}
    if c.get("account"):
        h["ChatGPT-Account-Id"] = c["account"]
    u = n.api("https://chatgpt.com/backend-api/wham/usage", h)
    c["plan"] = u.get("plan_type")
    js = []
    for k in ("primary_window", "secondary_window"):
        w = (u.get("rate_limit") or {}).get(k)
        if w:
            s = w["limit_window_seconds"]
            js.append(window({18000: "5 hours", 604800: "Week"}.get(s, n.duration(s)), w["used_percent"], w.get("reset_at"), s))
    return js


def quota_antigravity(c):
    h = {"Authorization": f"Bearer {c['token']}", "User-Agent": "antigravity"}
    base = "https://daily-cloudcode-pa.googleapis.com/v1internal:"
    body = {"project": c["project"]} if c.get("project") else {}
    js = []
    try:
        groups = n.api(base + "retrieveUserQuotaSummary", h, body).get("groups") or []
        with_quota = [g for g in groups if g.get("buckets")]
        for g in with_quota:
            pre = g["displayName"].replace(" models", "").replace(" Models", "")
            for b in g["buckets"]:
                label, dur = {"5h": ("5 hours", 18000), "weekly": ("Week", 604800)}.get(b.get("window"), (b.get("displayName"), None))
                js.append(window(f"{pre}, {label.lower()}" if len(with_quota) > 1 else label,
                                 100 * (1 - b.get("remainingFraction", 0)), b.get("resetTime"), dur))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise
    if not js:  # licenses with no summary: use the most spent model
        ms = n.api(base + "fetchAvailableModels", h, body).get("models") or {}
        qs = [m["quotaInfo"] for m in ms.values() if m.get("quotaInfo")]
        if qs:
            worst = min(qs, key=lambda q: q.get("remainingFraction", 0))
            js.append(window("Models", 100 * (1 - worst.get("remainingFraction", 0)), worst.get("resetTime")))
    js.sort(key=lambda j: "5 hours" not in j["r"].lower())
    return js


QUOTA = {"claude": quota_claude, "codex": quota_codex, "antigravity": quota_antigravity}


def folder_login(prov, folder, name=None):
    """Login of an official CLI stored in `folder`."""
    folder = Path(folder).expanduser()
    c = {"prov": prov, "name": name, "source": "this machine's login", "folder": str(folder)}
    if prov == "claude":
        o = (n.read_json(folder / ".credentials.json") or {}).get("claudeAiOauth")
        if not o:
            return None
        profile = folder / ".claude.json"
        if not profile.exists():
            profile = n.HOME / ".claude.json"
        q = (n.read_json(profile) or {}).get("oauthAccount") or {}
        plan = o.get("subscriptionType") or ""
        mult = re.search(r"(\d+x)$", o.get("rateLimitTier") or "")
        c.update(token=o["accessToken"], expires=n.epoch(o.get("expiresAt")), id=o.get("organizationUuid"),
                 handle=q.get("emailAddress"), plan=f"{plan} {mult[1] if mult else ''}".strip())
    elif prov == "codex":
        t = (n.read_json(folder / "auth.json") or {}).get("tokens")
        if not t:
            return None
        c.update(token=t["access_token"], account=t.get("account_id"), id=t.get("account_id"), handle=None)
    else:
        o = n.read_json(folder / ".gemini/antigravity-cli/antigravity-oauth-token-unified")
        if not o:
            return None
        c.update(token=o["token"]["access_token"], expires=n.epoch(o["token"].get("expiry")),
                 id=o.get("id_token_email"), handle=o.get("id_token_email"))
    return c


claude_ids = {}  # 9router connection -> [organization, plan, when], kept across restarts


def claude_id(key, token):
    """Organization of the account (so one account coming from two sources shows once)."""
    a = claude_ids.get(key)
    if not a or time.time() - a[2] > 86400:
        try:
            p = n.api("https://api.anthropic.com/api/oauth/profile",
                      {"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20"})
        except Exception:
            if a:
                return a[:2]
            raise
        o = p.get("organization") or {}
        kind = (o.get("organization_type") or "").replace("claude_", "")
        mult = re.search(r"(\d+x)$", o.get("rate_limit_tier") or "")
        claude_ids[key] = [o.get("uuid"), f"{kind} {mult[1] if mult else ''}".strip(), time.time()]
        n.write_json(n.STATE / "claude-ids.json", claude_ids)
    return claude_ids[key][:2]


NINE_DB = n.HOME / ".9router/db/data.sqlite"


def nine_credentials():
    out = []
    for r in n.query(NINE_DB, "select id,provider,name,email,data from providerConnections "
                              "where isActive=1 and authType='oauth' and provider in ('claude','codex','antigravity') "
                              "order by priority"):
        d = json.loads(r["data"])
        if not d.get("accessToken"):
            continue
        c = {"prov": r["provider"], "source": "9router", "token": d["accessToken"], "name": None,
             "expires": n.epoch(d.get("expiresAt")), "handle": r["name"] or r["email"], "id": r["email"] or r["name"]}
        if r["provider"] == "claude":
            c["id"] = c["nine_key"] = r["id"]
        elif r["provider"] == "codex":
            p = d.get("providerSpecificData") or {}
            c["account"] = p.get("chatgptAccountId") or p.get("accountId") or p.get("account_id")
            c["id"] = c["account"] or c["id"]
        else:
            c["project"] = d.get("projectId")
        out.append(c)
    return out


def credentials(cfg):
    ct, out = cfg.get("accounts", {}), []
    for e in ct.get("extra", []):
        c = folder_login(e["provider"], e["folder"], e.get("name"))
        out.append({**(c or {"prov": e["provider"], "name": e.get("name"), "id": e["folder"], "token": None, "source": "extra account"}),
                    "extra": True})
    if ct.get("cli", True):
        default = {"claude": n.HOME / ".claude", "codex": n.HOME / ".codex", "antigravity": n.HOME}
        out += [c for p, d in default.items() if (c := folder_login(p, d))]
    if ct.get("nine_router"):
        try:
            out += nine_credentials()
        except Exception as e:
            n.log("9router:", e)
    return out


def renew_via_cli(c):
    """Expired token: lets the official CLI renew it. Returns True if it is worth reading again."""
    env = {**os.environ, "PATH": n.BIN}
    if c["prov"] == "antigravity":
        cmd = ["agy", "models"]
        env["HOME"] = c["folder"]
    elif c.get("extra") and c["prov"] == "claude":
        # folder used only by the dashboard: nobody else would renew it. Costs one minimal message.
        cmd = ["claude", "-p", "ok", "--model", "haiku"]
        env["CLAUDE_CONFIG_DIR"] = c["folder"]
    elif c.get("extra") and c["prov"] == "codex":
        cmd = ["codex", "exec", "--skip-git-repo-check", "ok"]
        env["CODEX_HOME"] = c["folder"]
    else:
        return False
    try:
        subprocess.run(cmd, env=env, cwd=n.STATE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=90)
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


def collect_accounts():
    global accounts
    cfg = n.config()
    aliases = cfg.get("accounts", {}).get("names", {})
    groups = {}  # same account in several sources -> one entry, with alternatives
    for c in credentials(cfg):
        if c.get("nine_key"):
            try:
                c["id"], c["plan"] = claude_id(c["nine_key"], c["token"])
            except Exception as e:
                n.log("claude profile:", c["handle"], e)
        groups.setdefault((c["prov"], c["id"]), []).append(c)

    def one(item):
        (prov, ident), sources = item
        key = f"{prov}:{ident}"
        prev = accounts.get(key, {})
        sources = sorted(sources, key=lambda f: not f.get("project"))
        names = [f.get("name") for f in sources] + [aliases.get(f.get("handle")) for f in sources] \
            + [f["handle"] for f in sources if f.get("handle") and "@" not in f["handle"]] \
            + [f.get("handle") for f in sources]
        r = {"prov": prov, "name": next((x for x in names if x), "Main"), "plan": prev.get("plan"),
             "js": prev.get("js", []), "t": prev.get("t"), "error": None, "sources": sorted({f["source"] for f in sources})}
        age = time.time() - (prev.get("t") or 0)
        # a restart does not repeat queries, and a provider that asked us to wait is obeyed: insisting extends the block
        if (age < 170 and not prev.get("error")) or prev.get("wait", 0) > time.time():
            return key, {**r, "error": prev.get("error"), "wait": prev.get("wait", 0)}
        transient = False  # transient failure: the last reading is still good for half an hour
        for f in sources:
            if not f.get("token"):
                r["error"], transient = "not signed in", False
                continue
            try:
                if f.get("expires") and f["expires"] < time.time() + 30:
                    fresh = f.get("folder") and renew_via_cli(f) and folder_login(prov, f["folder"])
                    if not fresh or (fresh.get("expires") or 0) < time.time():
                        r["error"], transient = "session expired", False
                        continue
                    f["token"] = fresh["token"]
                js = QUOTA[prov](f)
                plan = next((x["plan"] for x in [f, *sources] if x.get("plan")), None)
                r.update(js=js, t=time.time(), error=None, plan=plan)
                break
            except urllib.error.HTTPError as e:
                r["error"] = {401: "session expired", 429: "rate limited"}.get(e.code, f"error {e.code}")
                transient = e.code == 429 or e.code >= 500
                if e.code == 429:
                    asked = e.headers.get("Retry-After") or ""
                    r["wait"] = time.time() + min(1800, max(300, int(asked) if asked.isdigit() else 600))
            except Exception as e:
                n.log(key, repr(e))
                r["error"], transient = "no response", True
        if r["error"] and transient and age < 1800:
            r["error"] = None
        return key, r

    with cf.ThreadPoolExecutor(6) as ex:
        fresh = dict(ex.map(one, groups.items()))
    now = time.time()
    with n.lock:
        accounts = fresh
        for k, c in fresh.items():
            if c["error"]:
                continue
            for j in c["js"]:
                h = hist.setdefault(k, {}).setdefault(j["r"], [])
                if not h or c["t"] > h[-1][0] and (abs(h[-1][1] - j["p"]) >= .05 or now - h[-1][0] > 1800):
                    h.append([int(c["t"]), round(j["p"], 2)])
                while h and h[0][0] < now - 8 * 86400:
                    h.pop(0)
        for k in [k for k in hist if k not in fresh]:
            del hist[k]
    n.write_json(n.STATE / "accounts.json", fresh)
    n.write_json(n.STATE / "quota-history.json", hist)


def current_windows(c):
    """A window whose reset passed since the last reading is back to zero."""
    js = [{"d": None, **j} for j in c["js"]]
    return [{**j, "p": 0.0, "z": None} if j["z"] and j["z"] < time.time() else j for j in js]


def pace(j):
    """Compares use with the time already elapsed in the window. None while there is nothing to project from."""
    if not j.get("d") or not j["z"]:
        return None
    missing = j["z"] - time.time()
    elapsed = j["d"] - missing
    if elapsed <= 0:
        return None
    r = {"ideal": 100 * elapsed / j["d"], "x": None, "runs_out": None}
    if j["p"] > 0 and elapsed > j["d"] * .03:
        r["x"] = j["p"] / r["ideal"]
        runs_out = elapsed * (100 - j["p"]) / j["p"]
        r["runs_out"] = runs_out if runs_out < missing else None
    return r


# ── tokens per tool (local logs) ────────────────────────────────
files = {}   # path -> {pos, s}
seen_ids = set()  # replies already counted (a resumed session copies its history)


def new_session(f, tool):
    return {"tool": tool, "file": f, "id": Path(f).stem, "cwd": None, "title": "", "start": None, "end": None, "n": 0,
            "tk": 0, "out": 0, "m": {}, "b": {}}


def add_usage(s, t, model, tot, out, cache):
    s["n"] += 1
    s["tk"] += tot
    s["out"] += out
    s["start"] = min(s["start"] or t, t)
    s["end"] = max(s["end"] or t, t)
    for target, k in ((s["b"], int(t // 900)), (s["m"], (model or "?", int(t // 900)))):
        x = target.setdefault(k, [0, 0, 0, 0])
        x[0] += 1
        x[1] += tot
        x[2] += out
        x[3] += cache


def claude_line(l, s):
    if '"type":"ai-title"' in l[:60]:
        s["title"] = json.loads(l).get("aiTitle") or s["title"]
    elif '"type":"assistant"' in l and '"usage"' in l:
        d = json.loads(l)
        m = d.get("message") or {}
        u, k = m.get("usage"), (m.get("id"), d.get("requestId"))
        s["cwd"] = s["cwd"] or d.get("cwd")
        if not u or k in seen_ids or m.get("model") == "<synthetic>":
            return
        seen_ids.add(k)
        cr = u.get("cache_read_input_tokens") or 0
        tot = (u.get("input_tokens") or 0) + (u.get("output_tokens") or 0) + cr + (u.get("cache_creation_input_tokens") or 0)
        add_usage(s, n.epoch(d["timestamp"]), m.get("model"), tot, u.get("output_tokens") or 0, cr)


def omp_line(l, s):
    if l.startswith('{"type":"session"'):
        s["cwd"] = json.loads(l).get("cwd") or s["cwd"]
    elif l.startswith('{"type":"title"'):
        s["title"] = json.loads(l).get("title") or s["title"]
    elif '"role":"assistant"' in l[:400] and '"usage"' in l:
        d = json.loads(l)
        m = d["message"]
        u, k = m.get("usage"), m.get("responseId") or d.get("id")
        if not u or k in seen_ids:
            return
        seen_ids.add(k)
        add_usage(s, n.epoch(d["timestamp"]), re.sub(r"^c[cx]/|\[1m\]$", "", m.get("model") or "?"),
              u.get("totalTokens") or 0, u.get("output") or 0, u.get("cacheRead") or 0)


def log_sources():
    folders = [n.HOME / ".claude"] + [Path(e["folder"]).expanduser() for e in n.config().get("accounts", {}).get("extra", [])
                                     if e.get("provider") == "claude"]
    for p in folders:
        for f in glob.glob(f"{p}/projects/**/*.jsonl", recursive=True):
            yield f, "Claude Code", claude_line
    for f in glob.glob(f"{n.HOME}/.omp/agent/sessions/**/*.jsonl", recursive=True):
        yield f, "OMP", omp_line


counters = {}  # Codex and Hermes only keep totals: the growth goes into the current block


def from_totals():
    """(tool, key, total, generated, cache, time, model, folder, title, start, calls)"""
    for r in n.query(n.HOME / ".codex/state_5.sqlite", "select id,tokens_used tk,updated_at t,created_at i,model,cwd,title,name from threads"):
        yield "Codex", r["id"], r["tk"] or 0, 0, 0, n.epoch(r["t"]), r["model"], r["cwd"], r["name"] or r["title"], n.epoch(r["i"]), 0
    for r in n.query(n.HOME / ".hermes/state.db",
                        "select u.session_id||'/'||u.model||'/'||coalesce(u.task,'') k, sum(u.input_tokens+u.output_tokens+u.cache_read_tokens+u.cache_write_tokens) tk,"
                        "sum(u.output_tokens) o,sum(u.cache_read_tokens) c,max(u.last_seen) t,u.model,s.cwd,s.title,s.started_at i,sum(u.api_call_count) n "
                        "from session_model_usage u left join sessions s on s.id=u.session_id group by 1"):
        yield ("Hermes", r["k"], r["tk"] or 0, r["o"] or 0, r["c"] or 0, r["t"], re.sub(r"^c[cx]/|\[1m\]$", "", r["model"] or "?"),
               r["cwd"], r["title"], r["i"], r["n"] or 0)


def folder_label(c):
    """Short name of the place where a session runs."""
    if not c:
        return "no folder"
    p = Path(c)
    h = str(n.HOME)
    if c == h:
        return "home folder"
    if c.startswith(f"{h}/.orca/bots/"):
        return (n.read_json(p / "bot.json") or {}).get("name") or bot_names.get(p.name) or p.name
    if c.startswith(f"{h}/orca/workspaces/"):
        parts = p.relative_to(f"{h}/orca/workspaces").parts
        return f"{parts[0]}, {parts[1].replace('-', ' ')}" if len(parts) > 1 else parts[0]
    if c.startswith("/tmp") or "/acp-tool-free/" in c:
        return "one-off tasks"
    return p.name


KEPT = 30 * 86400  # Claude Code deletes its logs after 30 days: anything older is only a part of what was used


def first_use():
    """When the logs on this machine start."""
    return min((min(u) * 900 for u in usage.values() if u), default=None)


def covered(t):
    """Whether the logs really reach back to `t`, so that a period starting there can be compared."""
    first = first_use()
    return first is not None and first <= t >= time.time() - KEPT


def short_title(t):
    """A session title on one line. Tools without titles store the whole first message, which for an Orca worker starts with pages of instructions."""
    t = t or ""
    if t.lstrip().startswith("You are working inside Orca"):
        t = t.partition("=== TASK ===")[2]
    t = n.strip_md(next((l for l in t.splitlines() if l.strip()), "")[:400])
    return t if len(t) <= 90 else t[:90].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"


bot_names = {}  # folder -> name, filled in by the agents module


def collect_usage():
    global usage, projects, log_models, sessions
    cutoff = time.time() - 32 * 86400  # the first of the month, seen from the end of its 31st day
    alive = set()
    for f, tool, read in log_sources():
        try:
            st = os.stat(f)
        except OSError:
            continue
        if st.st_mtime < cutoff:
            continue
        alive.add(f)
        a = files.get(f)
        if not a or st.st_size < a["pos"]:
            a = files[f] = {"pos": 0, "s": new_session(f, tool)}
        if st.st_size == a["pos"]:
            continue
        with open(f, "rb") as x:
            x.seek(a["pos"])
            for l in x:
                if not l.endswith(b"\n"):
                    break  # line still being written
                a["pos"] += len(l)
                try:
                    read(l.decode(errors="replace"), a["s"])
                except (ValueError, KeyError, TypeError):
                    continue
    for f in [f for f in files if f not in alive]:
        del files[f]
    u, pj, ml, ss = {}, {}, {}, []

    def merge(target, k, v):
        x = target.setdefault(k, [0] * len(v))
        for i, y in enumerate(v):
            x[i] += y
    for f, a in files.items():
        s = a["s"]
        for b, v in s["b"].items():
            merge(u.setdefault(s["tool"], {}), b, v)
            merge(pj.setdefault((s["tool"], folder_label(s["cwd"])), {}), b, v)
        for (m, b), v in s["m"].items():
            merge(ml.setdefault((s["tool"], m), {}), b, v)
    def union(x, y):
        """Adds two maps of lists without touching the originals."""
        r = {k: list(v) for k, v in x.items()}
        for k, v in y.items():
            merge(r, k, v)
        return r

    def by_model(m):
        r = {}
        for (name, _), v in m.items():
            merge(r, name, v)
        return r
    # OMP sub-agents live in a folder named after the session: they count towards the parent session
    by_file = {f: dict(a["s"], subs=0) for f, a in files.items() if a["s"]["n"]}
    for f in sorted(by_file, key=len, reverse=True):
        parent = by_file.get(str(Path(f).parent) + ".jsonl")
        if parent:
            s = by_file.pop(f)
            parent.update(tk=parent["tk"] + s["tk"], out=parent["out"] + s["out"], n=parent["n"] + s["n"], subs=parent["subs"] + 1 + s["subs"],
                       end=max(parent["end"], s["end"]), b=union(parent["b"], s["b"]), m=union(parent["m"], s["m"]))
    ss = [{"tool": s["tool"], "id": s["id"], "title": short_title(s["title"]), "where": folder_label(s["cwd"]), "start": s["start"], "end": s["end"], "n": s["n"],
           "tk": s["tk"], "out": s["out"], "subs": s["subs"], "m": max(ms, key=lambda k: ms[k][1]), "_b": s["b"], "ms": ms} for s in by_file.values() for ms in (by_model(s["m"]),)]
    g = counters.setdefault("g", {})
    totals_only = {}
    for tool, k, tot, out, cache, t, model, cwd, title, start, ch in from_totals():
        prev = g.get(f"{tool}/{k}", {"v": [0, 0, 0, 0]})
        diff = [ch - prev["v"][0], tot - prev["v"][1], out - prev["v"][2], cache - prev["v"][3]]
        if diff[1] > 0 and t:
            merge(prev.setdefault("b", {}), str(int(t // 900)), diff)
            prev["v"] = [ch, tot, out, cache]
            g[f"{tool}/{k}"] = prev
        for b, v in prev.get("b", {}).items():
            merge(u.setdefault(tool, {}), int(b), v)
            merge(pj.setdefault((tool, folder_label(cwd)), {}), int(b), v)
            merge(ml.setdefault((tool, model or "?"), {}), int(b), v)
        if tot and t:
            s = totals_only.setdefault((tool, k.split("/")[0]), {"tool": tool, "id": k.split("/")[0], "title": short_title(title), "where": folder_label(cwd), "start": start,
                                                          "end": t, "n": 0, "tk": 0, "out": 0, "subs": 0, "m": model, "largest": 0, "b": {}, "ms": {}})
            s.update(n=s["n"] + ch, tk=s["tk"] + tot, out=s["out"] + out, end=max(s["end"], t))
            merge(s["ms"], model or "?", [ch, tot, out, cache])
            for b, v in prev.get("b", {}).items():
                s["b"][int(b)] = s["b"].get(int(b), 0) + v[1]
            if tot > s["largest"]:
                s.update(m=model, largest=tot)
    ss += totals_only.values()
    ss = sorted(ss, key=lambda s: -s["end"])[:60]
    for s in ss:
        if "_b" in s:
            s["b"] = {b: v[1] for b, v in s.pop("_b").items()}
    with n.lock:
        usage, projects, log_models, sessions = u, pj, ml, ss
    n.write_json(n.STATE / "usage-totals.json", counters)


# ── 9router ─────────────────────────────────────────────────────
ROUTER = "http://127.0.0.1:20128"
latencies = {}  # model -> [(t, first token, total)]
lat_last = [""]
spent = {}      # (15 min block, model, provider, connection, id of the key) -> [requests, tokens, generated, cache, cost, last request]
read_up_to = [0]


def read_router(q):
    """Adds up only the requests that came in since the last reading: the table grows by thousands of rows a day."""
    first = min(reach(w)[1] for w in WINDOWS)
    ids = q("select min(id) a, max(id) z from usageHistory")[0]
    if not ids["z"] or not ids["a"] <= read_up_to[0] <= ids["z"]:  # first reading, or its history was erased
        spent.clear()
        read_up_to[0] = 0
    # the key itself never leaves the database: only its id, and later its name
    for r in q("select cast(strftime('%s',u.timestamp) as int)/900 b, u.model m, u.provider p, u.connectionId c, k.id k, count(*) n, sum(u.promptTokens+u.completionTokens) tk, "
               "sum(u.completionTokens) o, sum(coalesce(json_extract(u.tokens,'$.cached_tokens'),0)) ch, sum(u.cost) usd, max(cast(strftime('%s',u.timestamp) as int)) t "
               "from usageHistory u left join apiKeys k on k.key=u.apiKey where u.id>? and u.id<=? and u.timestamp>=? group by 1,2,3,4,5",
               read_up_to[0], ids["z"] or 0, time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(first))):
        x = spent.setdefault((r["b"], r["m"], r["p"], r["c"], r["k"]), [0] * 6)
        x[:] = [*(a + (r[k] or 0) for a, k in zip(x, ("n", "tk", "o", "ch", "usd"))), max(x[5], r["t"])]
    read_up_to[0] = ids["z"] or 0
    for k in [k for k in spent if k[0] < first // 900]:
        del spent[k]


def router_periods(names, start):
    """What went through 9router in each period: totals, totals of the period before, and use by model, client and connection."""
    out = {}
    for w in WINDOWS:
        a, b0, b1 = reach(w)
        r = {"tot": [0] * 6, "was": [0] * 6 if start is not None and start <= b0 else None, "models": {}, "clients": {}, "conns": {}}
        for (b, m, p, c, k), v in spent.items():
            if b * 900 >= a:
                to = (r["tot"], r["models"].setdefault((m, p), [0] * 6), r["clients"].setdefault(names.get(k) or "no key", [0] * 6), r["conns"].setdefault(c, [0] * 6))
            elif r["was"] and b0 <= b * 900 < b1:
                to = (r["was"],)
            else:
                continue
            for x in to:
                x[:] = [*(i + j for i, j in zip(x[:5], v)), max(x[5], v[5])]
        out[w] = r
    blocks = Counter()
    for k, v in spent.items():
        blocks[k[0]] += v[0]
    return {"by": out, "blocks": blocks, "since": start}


def collect_router():
    global router
    if not NINE_DB.exists():
        return
    t = time.monotonic()
    try:
        with urllib.request.urlopen(ROUTER + "/api/health", timeout=5) as x:
            ok = x.status < 500
    except urllib.error.HTTPError as e:
        ok = e.code < 500
    except Exception:
        ok = False
    ms = round((time.monotonic() - t) * 1000)
    q = lambda s, *a: n.query(NINE_DB, s, a)
    read_router(q)
    use = router_periods({r["id"]: r["name"] for r in q("select id,name from apiKeys")}, n.epoch(q("select min(timestamp) t from usageHistory")[0]["t"]))
    conns = []
    for c in q("select id,provider,name,email,authType,isActive,data from providerConnections order by provider"):
        d = json.loads(c["data"])
        conns.append({"id": c["id"], "p": c["provider"], "name": c["name"] or c["email"] or "", "kind": c["authType"], "active": bool(c["isActive"]),
                    "st": d.get("testStatus"), "error": d.get("lastError"), "te": n.epoch(d.get("lastErrorAt")) if d.get("lastErrorAt") else None})
    for r in q("select timestamp t, model m, json_extract(data,'$.latency.ttft') a, json_extract(data,'$.latency.total') b from requestDetails where timestamp>? order by timestamp", lat_last[0]):
        lat_last[0] = r["t"]
        if r["a"]:
            latencies.setdefault(r["m"], []).append((n.epoch(r["t"]), r["a"], r["b"] or r["a"]))
    lat = {}
    for m, v in latencies.items():
        v[:] = [x for x in v if x[0] > time.time() - 86400][-600:]
        if v:
            lat[m] = {"ttft": statistics.median(x[1] for x in v), "p95": sorted(x[2] for x in v)[int(.95 * (len(v) - 1))], "n": len(v)}
    with n.lock:
        router = {"ok": ok, "ms": ms, **use, "conns": conns, "lat": lat,
                  "failures": [c for c in conns if c["active"] and c["st"] not in ("active", None)]}


def load():
    accounts.update(n.read_json(n.STATE / "accounts.json", {}))
    hist.update(n.read_json(n.STATE / "quota-history.json", {}))
    claude_ids.update(n.read_json(n.STATE / "claude-ids.json", {}))
    counters.update(n.read_json(n.STATE / "usage-totals.json", {}))
