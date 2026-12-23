"""Agents: live sessions, activity, Orca bot queue and automations, installed versions."""
import glob
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import ai
import github
import infra
import core as n
from i18n import LANG, T

roster = []        # one per agent, with live sessions
bots = []         # Orca bots
items = []        # the bots' work queue
automations = []
runs = []
versions = {}
samples = {}     # agent -> {15 min block: seconds working}, measured by the dashboard itself
orca_n = {}       # Orca activity blocks
hermes_n = {}
WINDOWS = ("24h", "7")  # periods offered for activity: what the dashboard measures by itself is kept for a week
ORCA = n.HOME / ".orca"
PROFILE = ORCA / "profiles/local-default/profile-state.db"


def cwd(p):
    try:
        return os.readlink(p["dir"] + "/cwd")
    except OSError:
        return ""


def session(heading, where="", active=False, t=None, **k):
    return {"heading": ai.short_title(heading) or where, "where": where, "active": active, "t": t, **k}


def from_log(ident):
    """Session data already summed from the logs (model, tokens, start)."""
    s = next((s for s in ai.sessions if s["id"] == ident or s["id"].endswith(str(ident))), None) if ident else None
    return {"tk": s["tk"], "n": s["n"], "m": s["m"], "start": s["start"], "log": s["id"]} if s else {}


def ag_claude(ps):
    alive = {p["pid"]: p for p in ps}
    out = []
    for f in glob.glob(str(n.HOME / ".claude/sessions/*.json")):
        s = n.read_json(f) or {}
        p = alive.get(s.get("pid"))
        if not p or (s.get("procStart") and s["procStart"] != p["start"]):
            continue
        place = ai.folder_label(s.get("cwd"))
        out.append(session(s.get("name") or place, place, s.get("status") == "busy",
                        n.epoch(s.get("statusUpdatedAt") or s.get("updatedAt") or s.get("startedAt")), **from_log(s.get("sessionId"))))
    return {"sessions": out, "on": bool(out)}


def ag_codex(ps):
    out = []
    for p in ps:
        if p["comm"] != "codex" or {"app-server", "exec-server", "mcp-server"} & set(infra.arguments(p)):
            continue
        c = cwd(p)
        r = n.query(n.HOME / ".codex/state_5.sqlite",
                       "select id,title,name,updated_at,tokens_used,model,created_at from threads where cwd=? and archived=0 order by updated_at desc limit 1", (c,))
        x = r[0] if r else {}
        t = x.get("updated_at")
        out.append(session(ai.short_title(x.get("name") or x.get("title")) or ai.folder_label(c), ai.folder_label(c), bool(t and time.time() - t < 60), t,
                        tk=x.get("tokens_used"), m=x.get("model"), start=x.get("created_at")))
    return {"sessions": out, "on": bool(out)}


def ag_omp(ps):
    by_pid = {p["pid"]: p for p in ps}
    out, via_orca = [], 0
    for p in ps:
        if p["comm"] != "omp" or any(a.startswith("__omp_") for a in infra.arguments(p)):
            continue
        ppid_proc = by_pid.get(p["ppid"])
        if ppid_proc and ppid_proc["comm"] == "omp":
            continue
        if ppid_proc and ppid_proc["comm"].startswith("orca-"):
            via_orca += 1
            continue
        c = cwd(p)
        rel_path = c.replace(str(n.HOME), "", 1) if c.startswith(str(n.HOME)) else c
        fs = glob.glob(str(n.HOME / ".omp/agent/sessions" / ("-" + rel_path.strip("/").replace("/", "-")) / "*.jsonl"))
        f = max(fs, key=os.path.getmtime, default=None)
        t = os.path.getmtime(f) if f else None
        out.append(session(ai.folder_label(c), "", bool(t and time.time() - t < 45), t, **from_log(Path(f).stem if f else None)))
    return {"sessions": out, "on": bool(out or via_orca), "note": T("{} via Orca", via_orca) if via_orca else None}


def ag_orca(ps):
    owner = n.read_json(ORCA / "orcad.lock") or {}
    if not any(p["pid"] == owner.get("pid") for p in ps):
        return {"sessions": [], "on": False}
    out = []
    for r in n.query(ORCA / "agent-session-domain.db", "select record_json from agent_session_records"):
        d = json.loads(r["record_json"])
        if (d.get("lease") or {}).get("claimStatus") != "live":
            continue
        folder, turn = d.get("launchDirectory"), d.get("lastTurn") or {}
        bot = ai.bot_names.get(Path(folder).name) if folder and "/.orca/bots/" in folder else None
        conv = d.get("conversationName")
        heading = bot if bot and conv in (None, "Home") else conv or bot or ai.folder_label(folder)
        nat = next((x["handle"].get("nativeId") for x in reversed(d.get("providerHandleChain") or []) if isinstance(x, dict) and x.get("handle")), None)
        out.append(session(heading, bot if bot != heading else "", bool(turn) and turn.get("state") != "settled",
                        n.epoch(turn.get("at") or d.get("updatedAt")), bot=Path(folder).name if bot else None, speech=turn.get("reply"), **from_log(nat)))
    return {"sessions": out, "on": True}


def ag_hermes(ps):
    g = n.read_json(n.HOME / ".hermes/gateway_state.json") or {}
    if g.get("gateway_state") != "running" or not any(p["pid"] == g.get("pid") for p in ps):
        return {"sessions": [], "on": False}
    pl = {k: v.get("state") for k, v in (g.get("platforms") or {}).items()}
    bad_ones = [k for k, v in pl.items() if v != "connected"]
    busy = g.get("active_agents") or 0
    rs = n.query(n.HOME / ".hermes/state.db",
                    "select id,title,source,model,started_at i,message_count mc,input_tokens+output_tokens+cache_read_tokens+cache_write_tokens tk,"
                    "coalesce(last_activity_at,started_at) t from sessions where ended_at is null and message_count>0 and coalesce(last_activity_at,started_at)>? "
                    "order by t desc limit 6", (time.time() - 2 * 86400,))
    out = [session(r["title"] or T("Conversation"), r["source"].capitalize(), i < busy, r["t"], tk=r["tk"], n=r["mc"], start=r["i"],
                m=re.sub(r"^c[cx]/|\[1m\]$", "", r["model"] or "")) for i, r in enumerate(rs)]
    return {"sessions": out, "on": True, "platforms": pl, "alert": T("{} disconnected", ', '.join(bad_ones)) if bad_ones else None}


AGENTS = (("Orca", ag_orca), ("Hermes", ag_hermes), ("Claude Code", ag_claude), ("Codex", ag_codex), ("OMP", ag_omp))
last_sample = [0.0]
last_write = [0.0]


def counted(known, b, db, sql, unit):
    """Events per 15 min block over a week. Closed blocks are kept: only the last two are read again."""
    first = max(known) - 1 if known else b - 700
    return {**{k: v for k, v in known.items() if b - 700 <= k < first}, **{int(r["b"]): r["n"] for r in n.query(db, sql, (first * unit,))}}


def collect_live():
    global roster, orca_n, hermes_n
    ps, out = [p for p in infra.processes() if p["mine"]], []
    for name, f in AGENTS:
        try:
            a = f(ps)
        except Exception as e:
            n.log("agent", name, repr(e))
            a = {"sessions": [], "on": None}
        a["sessions"].sort(key=lambda s: (not s["active"], -(s["t"] or 0)))
        out.append({"name": name, **a})
    now = time.time()
    dt = min(30, now - last_sample[0]) if last_sample[0] else 0
    last_sample[0] = now
    b = int(now // 900)
    o = counted(orca_n, b, ORCA / "agent-session-domain.db", "select saved_at/900000 b, count(*) n from journal_events where saved_at>=? group by 1", 900000)
    h = counted(hermes_n, b, n.HOME / ".hermes/state.db", "select cast(timestamp/900 as int) b, count(*) n from messages where timestamp>=? group by 1", 900)
    with n.lock:
        for a in out:
            if any(s["active"] for s in a["sessions"]) and dt:
                x = samples.setdefault(a["name"], {})
                x[str(b)] = round(x.get(str(b), 0) + dt)
        for x in samples.values():
            for k in [k for k in x if int(k) < b - 700]:
                del x[k]
        roster, orca_n, hermes_n = out, o, h
    if now - last_write[0] > 60:
        last_write[0] = now
        n.write_json(n.STATE / "activity.json", samples)


def activity(name, w, cell):
    """Activity since the period `w` started, in cells of `cell` 15 min blocks: log events or, without them, time measured by the dashboard."""
    source = {"Orca": orca_n, "Hermes": hermes_n}.get(name) or {k: v[0] or 1 for k, v in ai.usage.get(name, {}).items()}
    am = samples.get(name, {})
    v = [source.get(b, 0) or am.get(str(b), 0) / 60 for b in range(int(ai.reach(w)[0] // 900), int(time.time() // 900) + 1)]
    return [sum(v[i:i + cell]) for i in range(0, len(v), cell)]


# ── Orca bots ───────────────────────────────────────────────────
DAYS = {"MO": T("Monday"), "TU": T("Tuesday"), "WE": T("Wednesday"), "TH": T("Thursday"), "FR": T("Friday"), "SA": T("Saturday"), "SU": T("Sunday")}


def at(h, m):
    """'9am' or '9:30pm' in English, '9h' or '21h30' in Portuguese."""
    if LANG != "en":
        return f"{h}h" + ("" if m == "0" else m.zfill(2))
    return f"{int(h) % 12 or 12}" + ("" if m == "0" else f":{m.zfill(2)}") + ("am" if int(h) < 12 else "pm")


def recurrence(a):
    """(text, next run). Orca stores cron, rrule, a single date or an event trigger."""
    r, next_at = a.get("rrule") or "", a.get("nextRunAt")
    next_at = next_at / 1000 if next_at and next_at < 4e12 else None  # far away dates are only internal markers
    if a.get("on"):
        return T("on every GitHub event"), None
    if a.get("once"):
        return T("once"), (a["once"].get("by") or 0) / 1000 or next_at
    m = re.match(r"(\S+) ([\d,]+) \* \* \*$", r)
    if m:
        return T("every day, ") + ", ".join(at(h, m[1]) for h in m[2].split(",")), next_at
    c = dict(x.split("=", 1) for x in r.split(";") if "=" in x)
    clock = at(c.get("BYHOUR", "0"), c.get("BYMINUTE", "0"))
    if c.get("FREQ") == "WEEKLY":
        return T("every {}, {}", f" {T('and')} ".join(DAYS.get(x, x) for x in c.get('BYDAY', '').split(',')), clock), next_at
    return (T("every day, {}", clock) if c.get("FREQ") == "DAILY" else r), next_at


def occurrences(a, until):
    """Future runs until `until`, for the timeline of the day."""
    if not a["next_at"]:
        return []
    out, m = [a["next_at"]], re.match(r"(\d+) ([\d,]+) \* \* \*$", a["rrule"])
    if m:
        d0 = datetime.fromtimestamp(a["next_at"]).replace(minute=int(m[1]), second=0, microsecond=0)
        for d in range(0, 3):
            for h in m[2].split(","):
                t = (d0 + timedelta(days=d)).replace(hour=int(h)).timestamp()
                if t > a["next_at"]:
                    out.append(t)
    return [t for t in sorted(out) if time.time() < t <= until]


PR_REF = re.compile(r"github\.com/[\w.-]+/([\w.-]+)/pull/(\d+)|([\w.-]+)(?:\s+PR\s*#?|#)(\d+)\b", re.I)


def over(i):
    """Whether every PR an item is about was already merged or closed. Only the open ones are known, so any doubt means no."""
    gh = github.data
    if gh.get("error") or (gh.get("t") or 0) < max(i["start"] or 0, time.time() - 3600):
        return False
    found = [(a or c, int(b or d)) for a, b, c, d in PR_REF.findall(i["title"])]
    for name, number in found:
        rs = [r for r in gh["repos"] if r["name"].lower() == name.lower()]
        if len(rs) != 1 or rs[0]["n_prs"] > len(rs[0]["prs"]) or any(p["number"] == number for p in rs[0]["prs"]):
            return False
    return bool(found) and not re.search(r"\bPR\b|#\d", PR_REF.sub("", i["title"]), re.I)


STATES = {"planned": T("planned"), "working": T("in progress"), "waiting": T("waiting"), "needs_you": T("needs you"), "done": T("done"), "canceled": T("canceled")}
ENDINGS = {"cancelled": T("canceled#2"), "deadline": T("time was up"), "event": T("the event arrived")}


def story(r, name):
    """One queue event in words: (when, who, what they did, text). Events with nothing to say return None."""
    d, a, k = json.loads(r["data"] or "{}"), json.loads(r["actor"] or "{}"), r["kind"]
    who = T("You") if a.get("kind") == "owner" else name.get(a.get("botId"), T("Removed bot")) if a.get("kind") == "bot" else "Orca"
    if k == "commented":
        pg = ((d.get("ask") or {}).get("questions") or [{}])[0].get("prompt")
        oq, tx = (T("asked"), pg) if pg else (T("answered") if d.get("answers") else T("commented"), d.get("text"))
    elif k == "status":
        oq, tx = T("moved to {}", STATES.get(d.get('to'), d.get('to'))) if d.get("from") != d.get("to") else T("updated the status"), d.get("note")
    elif k == "made":
        oq, tx = T("opened the item"), d.get("description")
    elif k == "wait_ended":
        oq, tx = T("ended the wait"), f"{d.get('name') or T('unnamed')}: {ENDINGS.get((d.get('ending') or {}).get('kind'), T('ended'))}"
    elif k == "linked" and d.get("automations"):
        oq, tx = T("scheduled an automation"), ", ".join(x.get("name") or "" for x in d["automations"])
    else:
        return None
    return n.epoch(r["t"]), who, oq, n.strip_md(tx)[:420] if tx else ""


def strip_site(t):
    """Drops the site name from the start of a title: "My Site · Review" becomes "Review"."""
    for s in n.config().get("seo", []):
        t = t.removeprefix(f"{s.get('name')} · ")
    return t


def collect_bots():
    global bots, items, automations, runs
    doc = lambda d: json.loads((n.query(PROFILE, "select payload from profile_state_documents where domain=?", (d,)) or [{"payload": "[]"}])[0]["payload"]) or []
    bs = doc("bots")
    ai.bot_names.update({b["folder"]: b["name"] for b in bs})
    name = {b["id"]: b["name"] for b in bs}
    its, hs = [], {}
    for r in n.query(ORCA / "bot-items.sqlite", "select item_uid u,kind,actor,data,created_at t from item_events where item_uid in (select uid from items order by last_activity_at desc limit 80) order by id desc limit 1500"):
        hs.setdefault(r["u"], []).append(r)
    for r in n.query(ORCA / "bot-items.sqlite",
                        "select i.uid,i.number,i.owner_bot_id b,i.title,i.status,i.done_means,i.last_activity_at t,i.created_at c,i.closed_at f,i.close_note,"
                        "(select data from item_events e where e.item_uid=i.uid and e.kind='status' order by e.id desc limit 1) d from items i order by i.last_activity_at desc limit 80"):
        note = (json.loads(r["d"]) if r["d"] else {}).get("note") or r["close_note"]
        hx = [h for h in (story(x, name) for x in hs.get(r["uid"], [])[:40]) if h]
        its.append({"hist": hx, "question": next((h[3] for h in hx if h[2] == T("asked")), None), "number": r["number"], "bot": name.get(r["b"], T("Removed bot")), "title": r["title"], "st": r["status"], "note": note, "goal": r["done_means"],
                    "t": n.epoch(r["t"]), "start": n.epoch(r["c"]), "end": n.epoch(r["f"])})
    autos = []
    for a in doc("automations"):
        rec, next_at = recurrence(a)
        autos.append({"id": a["id"], "name": strip_site(a["name"]), "on": a.get("enabled"), "recurrence": rec, "next_at": next_at, "rrule": a.get("rrule") or "",
                    "last": n.epoch(a.get("lastRunAt")), "bot": name.get((a.get("bot") or {}).get("botId"), "")})
    autos.sort(key=lambda a: (a["next_at"] is None, a["next_at"] or 0))
    ex = []
    for r in n.query(PROFILE, "select payload from profile_state_automation_runs"):
        d = json.loads(r["payload"])
        ex.append({"title": strip_site(re.sub(r" run \d+$", "", d["title"])), "st": d["status"], "t": n.epoch(d.get("startedAt") or d["scheduledFor"]),
                   "bot": d.get("workspaceDisplayName") or "", "error": d.get("error")})
    with n.lock:
        bots = [{"name": b["name"], "folder": b["folder"], "agent": b["agent"], "paused": b.get("paused")} for b in bs]
        items, automations, runs = its, autos, sorted(ex, key=lambda x: -x["t"])


# ── versions ────────────────────────────────────────────────────
PACKAGES = {"Claude Code": ("claude", "@anthropic-ai/claude-code"), "Codex": ("codex", "@openai/codex"), "OMP": ("omp", "@oh-my-pi/pi-coding-agent"),
           "9router": ("9router", "9router"), "Hermes": ("hermes", None), "Antigravity": ("agy", None)}


def collect_versions():
    global versions
    out = {}
    for name, (cmd, package) in PACKAGES.items():
        try:
            t = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=20, env={**os.environ, "PATH": n.BIN}, stdin=subprocess.DEVNULL).stdout
            v = re.search(r"\d+\.\d+\.\d+", t)
            if not v:
                continue
            latest = n.api(f"https://registry.npmjs.org/{package}/latest", timeout=10).get("version") if package else None
        except Exception as e:
            n.log("version", name, repr(e))
            continue
        num = lambda x: [int(i) for i in re.findall(r"\d+", x)[:3]]
        out[name] = {"v": v[0], "latest": latest if latest and num(latest) > num(v[0]) else None, "checked": bool(package)}
    with n.lock:
        versions = out


def load():
    samples.update(n.read_json(n.STATE / "activity.json", {}))
