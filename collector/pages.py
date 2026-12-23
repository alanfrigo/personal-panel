"""The seven pages of the dashboard. Only HTML is built here: the data comes ready from the collectors."""
import bisect
import collections
import hashlib
import re
import socket
import time
import urllib.parse
from datetime import date, datetime, timedelta

import agenda
import agents as ag
import github as gh
import ai
import infra
import core as n
from i18n import L, T
import projects as pj
import seo
from ui import (bars, block, delta, iso_day, e, badge, strip, sheet, external, chart, clock, ic, legend, meter, sheet_template, choices, time_ago, countdown, table, empty, day_label, periods, by_period, within)

TOOLS = {"OMP": "var(--s1)", "Claude Code": "var(--s2)", "Codex": "var(--s3)", "Hermes": "var(--s4)"}  # color follows the tool, always
WEEKDAYS = [T("Monday#2"), T("Tuesday#2"), T("Wednesday#2"), T("Thursday#2"), T("Friday#2"), T("Saturday#2"), T("Sunday#2")]
MONTHS = [T("January"), T("February"), T("March"), T("April"), T("May"), T("June"), T("July"), T("August"), T("September"), T("October"), T("November"), T("December")]
NUMBERS = {1: T("One"), 2: T("Two"), 3: T("Three"), 4: T("Four"), 5: T("Five"), 6: T("Six"), 7: T("Seven"), 8: T("Eight"), 9: T("Nine"), 10: T("Ten")}
COUNTRIES = {"usa": "United States", "gbr": "United Kingdom", "bra": "Brazil", "fra": "France", "deu": "Germany", "idn": "Indonesia", "ind": "India", "can": "Canada", "rus": "Russia",
             "esp": "Spain", "ita": "Italy", "tur": "Türkiye", "ukr": "Ukraine", "mex": "Mexico", "phl": "Philippines", "pol": "Poland", "nld": "Netherlands", "aus": "Australia", "sgp":
             "Singapore", "chn": "China", "jpn": "Japan", "kor": "South Korea", "vnm": "Vietnam", "tha": "Thailand", "mys": "Malaysia", "arg": "Argentina", "col": "Colombia", "chl":
             "Chile", "per": "Peru", "prt": "Portugal", "swe": "Sweden", "nor": "Norway", "dnk": "Denmark", "fin": "Finland", "bel": "Belgium", "che": "Switzerland", "aut": "Austria",
             "irl": "Ireland", "zaf": "South Africa", "egy": "Egypt", "sau": "Saudi Arabia", "are": "United Arab Emirates", "isr": "Israel", "pak": "Pakistan", "bgd": "Bangladesh",
             "hkg": "Hong Kong", "twn": "Taiwan", "rou": "Romania", "hun": "Hungary", "cze": "Czechia", "grc": "Greece", "nzl": "New Zealand", "irq": "Iraq", "kaz": "Kazakhstan", "mar":
             "Morocco", "dza": "Algeria", "nga": "Nigeria", "ken": "Kenya"}


def country(x):
    """Search Console sends ISO codes, Analytics sends names in English."""
    return T("Unidentified") if x in ("(not set)", "zzz", "others") else T(COUNTRIES.get(x) or (x.upper() if len(x) == 3 else x))


def url_path(u):
    return urllib.parse.unquote(urllib.parse.urlparse(u).path).strip("/") or T("home page")


def full_stop(t):
    return e(t if t.endswith((".", "!", "?")) else t + ".")


def pill(h):
    """The title pill gets extra room below when its text has descenders."""
    return re.sub(r"<b>([^<]*[gjpqyç,][^<]*)</b>", r'<b class="descends">\1</b>', h)


def screen(area, body, headline, lead="", side=""):
    headline = pill(headline)
    return (f'<div class="screen" data-area="{area}"><header class="hero"><div class="speech"><h1>{headline}</h1>{f"<p>{lead}</p>" if lead else ""}</div>'
            f'{f"<div class=side>{side}</div>" if side else ""}</header>{body}</div>')


def skyline(vs, ds, label):
    """Tall black bars standing on the first card of the page."""
    tp = max(vs, default=0) or 1
    bs = "".join(f'<i style="--v:{v / tp:.3f}" data-d="{e(d)}"></i>' for v, d in zip(vs, ds))
    return f'<figure class="skyline"><figcaption>{label}</figcaption><div class="minutes" role="img" aria-label="{e(re.sub("<[^>]+>", "", label))}">{bs}</div></figure>'


# ── what needs attention ────────────────────────────────────────
def tightest(c):
    """Tightest window of an account."""
    js = ai.current_windows(c)
    return max(js, key=lambda j: j["p"], default=None)


def account_name(c):
    return f"{ai.PROV[c['prov']]} {c['name']}" if "@" not in c["name"] else f"{ai.PROV[c['prov']]} {c['name'].split('@')[0]}"


def anchor(k):
    """Short anchor for an account: the real identifier never reaches the page."""
    return "account-" + hashlib.blake2s(k.encode(), digest_size=4).hexdigest()


def first_up(s):
    """Capital first letter, the rest untouched (weekday names keep theirs)."""
    return s[:1].upper() + s[1:]


def outlook(j):
    """'runs out today 14:46, renews Sat 17:00'"""
    r, t = ai.pace(j), []
    if j["p"] >= 99.5:
        t.append(T("used up"))
    elif r and r["runs_out"]:
        t.append(T("runs out {}", n.when(time.time() + r['runs_out'])))
    if j["z"]:
        t.append(T("renews {}", n.when(j['z'])))
    return ", ".join(t)


def pending():
    """Everything that needs an action from you: g 0 = urgent, 1 = attention."""
    P, now = [], time.time()
    add = lambda g, a, t, h, detail="": P.append({"g": g, "a": a, "t": t, "h": h, "detail": detail})
    for ev in agenda.merged:
        early = agenda.remind(ev)
        if early and not ev["free"] and -300 < ev["s"] - now <= max(early, 15) * 60:
            add(0, "calendar", T("{} starts at {}", event_title(ev), clock(ev["s"])) if ev["s"] > now else T("{} started at {}", event_title(ev), clock(ev["s"])), f"#event-{ev['id']}", event_where(ev))
    for c in agenda.calendars.values():
        if c["error"] and (c["error"] == "the link no longer works" or now - (c["ok"] or 0) > 3600):
            add(1, "calendar", T("Calendar {}: {}", c["name"], L(c["error"])), "#calendar", T("Last reading {}. The dashboard retries on its own", n.ago(c["ok"])) if c["ok"] else T("The dashboard retries on its own"))
    for k, c in ai.accounts.items():
        h = f"/ai#{anchor(k)}"
        if c["error"]:
            add(1, "ai", f"{account_name(c)}: {L(c['error'])}", h, T("Sign in again so the quota can be read") if c["error"] in ("not signed in", "session expired") else T("Last reading {}. The dashboard retries on its own", n.ago(c['t'])) if c["t"] else T("The dashboard retries on its own"))
            continue
        j = tightest(c)
        if not j:
            continue
        r = ai.pace(j)
        if j["p"] >= ai.CRITICAL_AT:
            add(0, "ai", T("{}: {:.0f}% of the {} left", account_name(c), 100 - j['p'], L(j['r']).lower()) if j["r"] == "Week" else T("{}: {:.0f}% left ({})", account_name(c), 100 - j['p'], L(j['r']).lower()), h, first_up(outlook(j)))
        elif r and r["runs_out"] and j["p"] >= 45 and (j["d"] or 0) > 86400:
            add(1, "ai", T("{} runs out before it renews", account_name(c)), h, first_up(outlook(j)))
    for u, s in infra.sites.items():
        h = f"/infra#site-{n.slug(s['name'])}"
        if not s["ok"]:
            add(0, "infra", T("{} is down", s['name']), h, T("{}, for {}", L(s['code']) if isinstance(s['code'], str) else T('error {}', s['code']), n.duration(now - (s['down_since'] or now))))
        if s.get("tls_expires") and s["tls_expires"] - now < 14 * 86400:
            add(0 if s["tls_expires"] - now < 4 * 86400 else 1, "infra", T("{} certificate expires in {}", s['name'], n.plural(int((s['tls_expires'] - now) // 86400), T('day'), T('days'))), h)
        if (s.get("page") or {}).get("noindex"):
            add(0, "infra", T("{} is set to noindex", s['name']), h, T("Google will not show the home page"))
    for d, x in infra.domains.items():
        if x.get("expires") and x["expires"] - now < 45 * 86400:
            s = next((s for u, s in infra.sites.items() if infra.root(u) == d), None)
            add(0 if x["expires"] - now < 7 * 86400 else 1, "infra", T("Domain {} expires in {}", d, n.plural(int((x['expires'] - now) // 86400), T('day'), T('days'))), f"/infra#site-{n.slug(s['name'])}" if s else "/infra",
                T("Expires on {:%Y-%m-%d}, according to the official registry", datetime.fromtimestamp(x['expires'])))
    for d in infra.servers.values():
        if not d["ok"]:
            add(0, "infra", T("Dokploy {} is down", d['name']), f"/infra#server-{d['id']}")
        elif d["msg"]:
            add(1, "infra", f"Dokploy {d['name']}: {L(d['msg'])}", f"/infra#server-{d['id']}")
        for s in d["services"]:
            u = s["last"]
            if u and u["st"] == "error":
                add(1, "infra", T("{} deploy failed", s['name']), f"/infra#server-{d['id']}", f"{d['name']}, {n.ago(u['start'])}")
            elif s["st"] == "error":
                add(1, "infra", T("{} has an error in Dokploy", s['name']), f"/infra#server-{d['id']}", d["name"])
        bad_ones = [c for c in d["containers"] if c["bad"]]
        if bad_ones:
            add(1, "infra", n.plural(len(bad_ones), T("container is unhealthy"), T("containers are unhealthy")), f"/infra#server-{d['id']}", d["name"])
        sb = infra.without_backup(d)
        if sb:
            add(1, "infra", T("No recent backup: {}", ', '.join(s['name'] for s in sb)), f"/infra#server-{d['id']}", T("{}. Overdue or never recorded in Dokploy", d['name']))
        if d["disk"] and d["disk"]["usedBytes"] / d["disk"]["totalBytes"] > .85:
            add(0, "infra", T("{} disk at {:.0f}%", d['name'], 100 * d['disk']['usedBytes'] / d['disk']['totalBytes']), f"/infra#server-{d['id']}")
    at = gh.active_repos()
    cr = [(r, gh.severe(r)[0]) for r in at if gh.severe(r)[0]]
    if cr:
        add(1, "code", T("{} in {}", n.plural(sum(x for _, x in cr), T('critical vulnerability'), T('critical vulnerabilities')), n.plural(len(cr), T('repository'), T('repositories'))), "/code#vulnerabilities",
            ", ".join(f"{r['name']} {x}" for r, x in sorted(cr, key=lambda y: -y[1])))
    for r in at:
        if r["ci"] in ("FAILURE", "ERROR"):
            add(1, "code", T("Build failing in {}", r['name']), f"/code#repo-{r['id']}", "; ".join(f"{c['name']}: {c['detail']}" for c in r["ci_failures"][:2]))
    rev = gh.data.get("rev") or []
    if rev:
        add(1, "code", T("{} your review", n.plural(len(rev), T('PR awaits'), T('PRs await'))), "/code#prs")
    prec = [i for i in ag.items if i["st"] == "needs_you"]
    if prec:
        add(0, "agents", T("{} needs you", prec[0]['bot']) if len(prec) == 1 else T("{} bot items need you", len(prec)), "/agents#queue", prec[0]["question"] or prec[0]["title"])
    at = n.read_json(n.STATE / "update.json", {})
    if at.get("error") and (at.get("kind") == "version" or now - (at.get("ok_at") or 0) > 6 * 3600):
        add(1, "infra", T("The dashboard could not update itself"), "/agents#versions", T(*at["error"]))
    for a in ag.roster:
        if a.get("alert"):
            add(1, "agents", f"{a['name']}: {a['alert']}", "/agents")
    if ai.router and not ai.router["ok"]:
        add(0, "ai", T("9router is not responding"), "/ai#router")
    m = infra.machine
    if m.get("disk_pct", 0) > 88:
        add(0, "infra", T("This machine's disk is at {:.0f}%", m['disk_pct']), "/infra#machine")
    if m.get("ram", 0) > 92:
        add(0, "infra", T("This machine's memory is at {:.0f}%", m['ram']), "/infra#machine")
    if m.get("failures"):
        add(1, "infra", T("Failed service: {}", ', '.join(m['failures'])), "/infra#machine")
    for s in seo.sites():
        p = seo.d(s["id"], "posts")
        not_indexed = [x for x in (p or {}).get("posts", []) if 2 * 86400 < now - x["t"] < 7 * 86400 and seo.inspected.get(x["url"]) and not seo.inspected[x["url"]]["ok"]]
        if not_indexed:
            add(1, "seo", T("{} from Google after 2 days", n.plural(len(not_indexed), T('post still missing'), T('posts still missing'))), f"/seo#publishing-{s['id']}", not_indexed[0]["title"])
    for k, p in pj.data.items():
        if p["error"]:
            add(1, "projects", f"{p['name']}: {L(p['error'])}", f"/projects?project={k}", T("Last reading {}. The dashboard retries on its own", n.ago(p["t"])) if p.get("t") else T("The dashboard retries on its own"))
        elif p.get("warning") and now - p["remote_ok"] > 86400:
            add(1, "projects", f"{p['name']}: {L(p['warning'])}", f"/projects?project={k}", T("Last answer {}", n.ago(p["remote_ok"])))
    P.sort(key=lambda p: p["g"])
    return P


# ── what happened ───────────────────────────────────────────────
# kind of event -> (area, one, many, where it is seen, needs attention)
KINDS = {"down": ("infra", T("outage"), T("outages"), "/infra", 1), "deploy_failed": ("infra", T("failed deploy"), T("failed deploys"), "/infra", 1), "needs_you": ("agents", T("item that needs you"), T("items that need you"), "/agents", 1),
         "run_failed": ("agents", T("failed automation"), T("failed automations"), "/agents", 1), "revenue": ("revenue", T("day of revenue closed"), T("days of revenue closed"), "/seo#revenue", 0), "post": ("seo", "post", "posts", "/seo#publishing", 0),
         "commit": ("code", "commit", "commits", "/code", 0), "pr": ("code", T("new PR"), T("new PRs"), "/code", 0), "deploy": ("infra", "deploy", "deploys", "/infra", 0), "done": ("agents", T("agent task done"), T("agent tasks done"), "/agents", 0),
         "run": ("agents", T("automation run"), T("automation runs"), "/agents", 0)}


def events(hours=30):
    """Single timeline: [(time, area, text as HTML, detail, kind, how many)]. The kind is None for what only follows up on another event."""
    E, since = [], time.time() - hours * 3600
    for s in seo.sites():
        for p in (seo.d(s["id"], "posts") or {}).get("posts", []):
            E.append((p["t"], "seo", external(p["url"], p["title"]), T("published"), "post", 1))
        if (x := seo.d(s["id"], "raptive")) and x.get("closed"):
            E.append((x["closed"], "revenue", f'<a href="/seo#revenue">{n.usd(x["g"][-1])}</a>', T("revenue of {}, {}", n.short_date(date.fromisoformat(x["end"])), s["name"]), "revenue", 1))
    for d in infra.servers.values():
        for x in d["deploys"][:200]:
            ok = {"done": T("live#2"), "error": T("failed"), "running": T("rolling out now")}.get(x["st"], x["st"])
            E.append((x["end"] or x["start"], "infra", e(x["service"]), f"deploy {ok}: {x['title'][:70]}", "deploy_failed" if x["st"] == "error" else "deploy", 1))
    for q in infra.outages:
        name = infra.sites.get(q["u"], {}).get("name", q["u"])
        E.append((q["start"], "infra", e(name), T("went down, {}", q['reason']), "down", 1))
        if q["end"]:
            E.append((q["end"], "infra", e(name), T("came back after {}", n.duration(q['end'] - q['start'])), None, 1))
    for r in gh.data.get("repos", []):
        group = None
        for c in r["commits"]:  # back-to-back commits in one repository become one line
            if group and group[0] - c["t"] < 2700:
                group[2] += 1
                continue
            group = [c["t"], c, 1]
            E.append((c["t"], "code", group, r, "commit", 1))
        for p in r["prs"]:
            E.append((p["start"], "code", external(p["url"], p["title"]), T("PR opened in {} by {}", r['name'], p['by']), "pr", 1))
    for i in ag.items:
        if i["st"] == "done" and i["end"]:
            E.append((i["end"], "agents", e(i["title"]), T("done by {}", i['bot']), "done", 1))
        elif i["st"] == "waiting":
            E.append((i["t"], "agents", e(i["title"]), T("waiting on {}", i['bot']), None, 1))
        elif i["st"] == "needs_you":
            E.append((i["t"], "agents", e(i["title"]), T("{} needs you", i['bot']), "needs_you", 1))
    for x in ag.runs:
        E.append((x["t"], "agents", e(x["title"]), {"completed": T("automation finished"), "failed": T("automation failed")}.get(x["st"], T("automation ") + x["st"]), "run_failed" if x["st"] == "failed" else "run", 1))
    out = []
    for t, a, h, detail, kind, q in sorted((x for x in E if since < x[0] <= time.time() + 60), key=lambda x: -x[0]):
        if isinstance(h, list):
            q = h[2]
            detail, h = T("{} commits in {}", h[2], detail['name']) if h[2] > 1 else T("commit in {}", detail['name']), external(h[1]["url"], h[1]["title"])
        out.append((t, a, h, detail, kind, q))
    return out


def news():
    """A week of events for the browser, which knows when this person was last here: {kinds, ev: [[time, kind, how many, text, detail]]}."""
    ev = [x for x in events(168) if x[4]]
    return {"kinds": KINDS, "ev": [[int(t), k, q, h if KINDS[k][4] or i < 60 or k == "revenue" else "", detail if KINDS[k][4] or i < 60 or k == "revenue" else ""] for i, (t, _, h, detail, k, q) in enumerate(ev)]}


def event_list(ev):
    return '<ol class="feed">' + "".join(f'<li data-area="{a}"><time>{clock(t) if iso_day(t) == iso_day(time.time()) else n.when(t)}</time><i></i><div><p>{h}</p><small>{e(detail)}</small></div></li>' for t, a, h, detail, *_ in ev) + "</ol>"


# ── the ribbon of the day ───────────────────────────────────────
def ribbon():
    z = n.midnight()
    now, x = time.time(), lambda t: f"{day_label(t):.3f}%"
    strips = []
    if agenda.configured():
        m, ends = "", [0, 0]
        for ev in agenda.on(date.today()):
            if ev["day"]:
                continue
            a, b = max(ev["s"], z), min(ev["e"], z + 86400)
            row = 0 if a >= ends[0] or a < ends[1] else 1  # events at the same time take the second row
            ends[row] = max(ends[row], b)
            m += f'<i class="pill ev k{agenda.order(ev) % 3} r{row}" style="left:{x(a)};width:max(9px,{(b - a) / 864:.3f}%)" data-d="{clock(ev["s"])}, {e(event_title(ev))}{chr(10)}{e(event_where(ev))}"></i>'
        strips.append(("calendar", T("Calendar"), m))
    # AI: tokens every 15 min, renewals and projected end
    b0 = int(z // 900)
    tot = [sum(u.get(b0 + i, (0, 0))[1] for u in ai.usage.values()) for i in range(96)]
    top = max(tot) or 1
    m = "".join(f'<i class="bar" style="left:{i / .96:.3f}%;height:{max(4, 100 * (v / top) ** .6):.0f}%" data-d="{clock(z + i * 900)}, {n.compact(v)} tokens{"".join(f"{chr(10)}{e(f)} {n.compact(u[b0 + i][1])}" for f, u in ai.usage.items() if b0 + i in u)}"></i>' for i, v in enumerate(tot) if v)
    for c in ai.accounts.values():
        for j in ai.current_windows(c):
            if j["z"] and now < j["z"] < z + 86400:
                m += f'<i class="pin" style="left:{x(j["z"])}" data-d="{T("{}, {} renews ({})", clock(j["z"]), e(account_name(c)), e(L(j["r"]).lower()))}">{ic("clock")}</i>'
            r = ai.pace(j)
            if r and r["runs_out"] and j["p"] >= 45 and now + r["runs_out"] < z + 86400:
                t = now + r["runs_out"]
                m += f'<i class="end" style="--at:{x(t)}" data-d="{T("{}, at the average pace {} runs out ({})", clock(t), e(account_name(c)), e(L(j["r"]).lower()))}">{ic("crit")}<b>{T("runs out")}</b></i>'
    strips.append(("ai", T("AI"), m))
    m = ""
    for r in ag.runs:
        if r["t"] >= z:
            m += f'<i class="dot" style="left:{x(r["t"])}" data-d="{clock(r["t"])}, {e(r["title"])}"></i>'
    for i in ag.items:
        if i["end"] and i["end"] >= z:
            m += f'<i class="dot" style="left:{x(i["end"])}" data-d="{T("{}, done: {}", clock(i["end"]), e(i["title"]))}"></i>'
    upcoming = [(t, a) for a in ag.automations if a["on"] for t in ag.occurrences(a, z + 86400)]
    m += "".join(f'<i class="ring" style="left:{x(t)}" data-d="{clock(t)}, {e(a["name"])}{chr(10)}{e(a["bot"])}"></i>' for t, a in upcoming)
    strips.append(("agents", T("Agents"), m))
    cs = collections.defaultdict(collections.Counter)
    for r in gh.data.get("repos", []):
        for c in r["commits"]:
            if c["t"] >= z:
                cs[int((c["t"] - z) // 900)][r["name"]] += 1
    top = max((sum(c.values()) for c in cs.values()), default=1)
    strips.append(("code", T("Code"), "".join(
        f'<i class="bar" style="left:{b / .96:.3f}%;height:{max(18, 100 * sum(c.values()) / top):.0f}%" data-d="{clock(z + b * 900)}, {n.plural(sum(c.values()), "commit", "commits")}{chr(10)}{e(", ".join(c))}"></i>' for b, c in sorted(cs.items()))))
    m = ""
    for d in infra.servers.values():
        for p in d["deploys"]:
            if p["start"] >= z:
                m += (f'<i class="pill{" bad" if p["st"] == "error" else ""}" style="left:{x(p["start"])};width:max(9px,{(p["dur"] or 60) / 864:.3f}%)" '
                      f'data-d="{clock(p["start"])}, {T("deploy of {}", e(p["service"]))}{T(" failed") if p["st"] == "error" else f" {T("in {}", n.duration(p["dur"]))}" if p["dur"] else ""}{chr(10)}{e(p["title"][:80])}"></i>')
        m += "".join(f'<i class="square" style="left:{x(b["t"])}" data-d="{T("{}, {} backup", clock(b["t"]), e(b["service"]))}"></i>' for b in d["backups"] if b["t"] >= z)
    for q in infra.outages:
        if (q["end"] or now) >= z:
            a = max(q["start"], z)
            m += f'<i class="pill bad" style="left:{x(a)};width:max(5px,{((q["end"] or now) - a) / 864:.3f}%)" data-d="{T("{}, {} down", clock(a), e(infra.sites.get(q["u"], {}).get("name", "")))}"></i>'
    strips.append(("infra", "Infra", m))
    m = ""
    ss = [s for s in seo.sites() if not s.get("auto")] or seo.sites()[:1]
    for s in ss[:1]:
        hs = [(t, v) for t, v in (seo.d(s["id"], "ga4") or {}).get("hours", []) if t >= z]
        top = max((v for _, v in hs), default=1) or 1
        m += "".join(f'<i class="backdrop" style="left:{x(t)};height:{100 * v / top:.0f}%" data-d="{T("{}, {} in the hour", clock(t), n.plural(v, T("visitor"), T("visitors")))}"></i>' for t, v in hs)
    for s in ss:
        m += "".join(f'<i class="dot" style="left:{x(p["t"])}" data-d="{T("{}, published{}{}", clock(p["t"]), chr(10), e(p["title"]))}"></i>' for p in (seo.d(s["id"], "posts") or {}).get("posts", []) if p["t"] >= z)
        m += "".join(f'<i class="ring" style="left:{x(a["t"])}" data-d="{T("{}, scheduled{}{}", clock(a["t"]), chr(10), e(a["title"]))}"></i>' for a in (seo.d(s["id"], "schedule") or {}).get("scheduled", []) if a["t"] < z + 86400)
    strips.append(("seo", "Site", m))
    lanes = "".join(f'<div class="lane" data-area="{a}"><span>{r}</span><div>{m}</div></div>' for a, r, m in strips)
    axis = "".join(f'<span style="left:{h / .24:.3f}%">{h}h</span>' for h in range(0, 24, 3))
    return (f'<section class="ribbon" aria-label="{T("Today, hour by hour")}"><div class="lanes" data-now style="--x:{day_label(now):.3f}">{lanes}<div class="now-line"><b>{clock(now)}</b></div></div>'
            f'<div class="axis"><div>{axis}</div></div><p class="key-row"><span><i class="dot"></i>{T("happened")}</span><span><i class="ring"></i>{T("planned#2")}</span><span><i class="pill"></i>deploy</span><span><i class="square"></i>{T("backup")}</span><span><i class="bar"></i>{T("volume per 15 min")}</span></p></section>')


# ── calendar ────────────────────────────────────────────────────
def event_title(ev):
    return ev["title"] or T("Untitled")


def event_where(ev):
    """'Work, Teams' or 'Personal, Main Street'"""
    return ", ".join(filter(None, [" + ".join(agenda.names(ev)), ev["service"] or ev["place"].split("\n")[0]]))


def long_day(d):
    q = (d - date.today()).days
    t = T("{0}, {2} {1}", WEEKDAYS[d.weekday()], d.day, MONTHS[d.month - 1])
    return {0: T("Today"), 1: T("Tomorrow")}.get(q, t)


def join(ev, cls=""):
    return f'<a class="join {cls}" href="{e(ev["link"])}" target="_blank" rel="noreferrer">{T("Join")}{ic("external")}</a>' if ev["link"] else ""


def event_row(ev, day):
    now, a = time.time(), datetime.fromtimestamp(ev["s"])
    if ev["day"]:
        at = T("all day")
    elif a.date() < day:
        at = T("until {}", clock(ev["e"])) if iso_day(ev["e"]) == day.isoformat() else T("all day")
    else:
        at = f"{clock(ev['s'])}<small>{n.duration(ev['e'] - ev['s'])}</small>" if ev["e"] > ev["s"] else clock(ev["s"])
    other = agenda.clash(ev) if ev["e"] > now else None
    live = not ev["day"] and ev["s"] <= now < ev["e"]
    return (f'<li class="k{agenda.order(ev) % 3}{" past" if ev["e"] <= now else " live" if live else ""}"><div class="at">{at}</div><i></i><div><p>{sheet("event-" + ev["id"], event_title(ev))}</p><small>{e(event_where(ev))}</small>'
            + (f'<small class="clash">{ic("warn")} {T("Same time as {}", e(event_title(other)))}</small>' if other else "") + "</div>"
            + (join(ev) if ev["link"] and not ev["day"] and day == date.today() and ev["e"] > now else "") + "</li>")


def event_sheet(ev):
    a, b = datetime.fromtimestamp(ev["s"]), datetime.fromtimestamp(ev["e"])
    if ev["day"]:
        last = (b - timedelta(hours=12)).date()
        span = long_day(a.date()) if last <= a.date() else T("{} to {}", long_day(a.date()), long_day(last))
        length = T("all day")
    else:
        span = f"{long_day(a.date())}, {a:%H:%M}" + ("" if b == a else T(" to {}", f"{b:%H:%M}" if b.date() == a.date() else n.when(ev["e"])))
        length = n.duration(ev["e"] - ev["s"]) if b > a else ""
    other = agenda.clash(ev)
    dl = [(T("When"), e(span)), (T("Duration"), length), (T("Calendar"), e(" + ".join(agenda.names(ev)))), (T("Place"), e(ev["place"]).replace("\n", "<br>")), (T("Online"), external(ev["link"], ev["service"]) if ev["link"] else ""), (T("Organized by"), e(ev["by"])),
          (T("Guests"), n.thousands(ev["guests"]) if ev["guests"] > 1 else ""), (T("Your answer"), T("not confirmed yet") if ev["unsure"] else ""), (T("Repeats"), T("yes") if ev["series"] else ""), (T("Same time as"), sheet("event-" + other["id"], event_title(other)) if other else "")]
    about = "".join(f"<p>{e(x)}</p>" for x in ev["about"].split("\n") if x.strip())
    return sheet_template("event-" + ev["id"], event_title(ev), countdown(ev["s"], ev["e"]) if not ev["day"] and abs(ev["s"] - time.time()) < 86400 else e(span),
                          f'{join(ev, "big")}<dl>{"".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in dl if v)}</dl>' + (f'<h3>{T("Description")}</h3><div class="about">{about}</div>' if about else ""), "calendar")


def calendar_events():
    """Events with a sheet of their own: the five weeks on screen and the next ones after them."""
    a = date.today() - timedelta((date.today().weekday() + 1) % 7)
    lim, since = datetime.combine(a + timedelta(35), datetime.min.time()).timestamp(), datetime.combine(a, datetime.min.time()).timestamp()
    seen = [x for x in agenda.merged if x["e"] > since or x["s"] >= since]
    return a, [x for x in seen if x["s"] < lim] + [x for x in seen if x["s"] >= lim][:10]


def calendar_tile():
    today_, now = date.today(), time.time()
    a, evs = calendar_events()
    timed = [x for x in evs if not x["day"] and x["e"] > now]
    going, soon = next((x for x in timed if x["s"] <= now), None), next((x for x in timed if x["s"] > now), None)
    x = soon if soon and (not going or soon["s"] - now < 900) else going
    if x:
        d = datetime.fromtimestamp(x["s"])
        near = d.date() <= today_
        label = countdown(x["s"], x["e"]) if near else f"{long_day(d.date())}"
        lead = (f'<div class="giant"><b>{d:%H:%M}</b><span>{label}</span></div><p class="what">{sheet("event-" + x["id"], event_title(x))}</p><p class="line">{e(event_where(x))}</p>' + (join(x, "big") if near else ""))
    elif agenda.unread():
        lead = f'<div class="giant"><b>?</b><span>{T("not read yet: {}", e(", ".join(agenda.unread())))}</span></div>'
    else:
        lead = f'<div class="giant"><b>{T("Free#2")}</b><span>{T("nothing scheduled ahead")}</span></div>'
    # five weeks, starting with this one
    cells, panels = "", ""
    for i in range(35):
        d = a + timedelta(i)
        xs = agenda.on(d)
        # this week has room for more events per day when it is the only one on screen
        chips = "".join(f'<span class="k{agenda.order(v) % 3}{" whole" if v["day"] else ""}"{" data-se=cal=week" if j > 2 else ""}>{"" if v["day"] or iso_day(v["s"]) != d.isoformat() else f"<time>{clock(v["s"])}</time> "}{e(event_title(v))}</span>' for j, v in enumerate(xs[:6 if i < 7 else 3]))
        more = (f'<small data-se="cal=month">+{len(xs) - 3}</small>' if len(xs) > 3 else "") + (f'<small data-se="cal=week">+{len(xs) - 6}</small>' if len(xs) > 6 and i < 7 else "")
        tip = "\n".join([long_day(d), *(f"{T('all day') if v['day'] else clock(v['s'])} {event_title(v)}" for v in xs[:8])])
        name = f"{d.day} <em>{MONTHS[d.month - 1][:3].lower() if n.LANG != 'en' else MONTHS[d.month - 1][:3]}</em>" if not i or d.day == 1 else d.day
        cls = " ".join(filter(None, ["now" if d == today_ else "gone" if d < today_ else "", "odd" if d.month != today_.month else ""]))
        cells += (f'<button type="button" data-v="{d.isoformat()}"{" data-se=cal=month" if i > 6 else ""} class="{cls}" data-d="{e(tip)}" aria-label="{e(long_day(d))}, {n.plural(len(xs), T("event"), T("events")) if xs else T("free")}"><b>{name}</b>{chips}{more}</button>')
        if d == today_:  # today also shows what comes next
            groups = [(d, xs)]
            ahead = [v for v in evs if v["s"] >= datetime.combine(d + timedelta(1), datetime.min.time()).timestamp()][:7]
            for v in ahead:
                k = datetime.fromtimestamp(v["s"]).date()
                if groups[-1][0] != k:
                    groups.append((k, []))
                groups[-1][1].append(v)
        else:
            groups = [(d, xs)]
        body = "".join(f'<h3>{long_day(k)}</h3>' + (f'<ol>{"".join(event_row(v, k) for v in vs)}</ol>' if vs else empty(T("not read yet: {}", e(", ".join(agenda.unread()))) if agenda.unread() else T("Nothing scheduled."))) for k, vs in groups)
        panels += f'<div data-se="day={d.isoformat()}"{"" if d == today_ else " hidden"}>{body}</div>'
    names = "".join(f"<span>{n.DOW[(i + 6) % 7]}</span>" for i in range(7))
    cs = agenda.configured()
    key = '<p class="cal-key">' + "".join(f'<span><i class="k{i % 3}"></i>{e(c.get("name") or c["id"])}</span>' for i, c in enumerate(cs)) + "</p>" if len(cs) > 1 else ""
    return (f'<section class="p p-cal" data-area="calendar" id="calendar"><h2><span>{T("Calendar")}</span>{key}{choices("cal", [("week", T("This week")), ("month", T("5 weeks"))], T("Weeks on screen"))}<button type="button" class="bell" data-bell hidden></button></h2>'
            f'<div class="next">{lead}</div><div class="weeks"><div class="week-names" aria-hidden="true">{names}</div><div class="days" role="group" aria-label="{T("Pick a day")}" data-op="day" data-p="{today_.isoformat()}">{cells}</div></div>'
            f'<div class="agenda">{panels}</div>{"".join(event_sheet(v) for v in evs)}</section>')


# ── Today ───────────────────────────────────────────────────────
def tank(k, c):
    j = tightest(c)
    ident = ai.PROV[c["prov"]]
    name = c["name"].split("@")[0]
    if not j:
        return f'<li class="tank"><div class="vessel empty"></div><b>?</b><a href="/ai#{anchor(k)}">{ident}</a><small>{e(name)}</small><small>{e(L(c["error"]) or T("no quota"))}</small></li>'
    r, left_pct = ai.pace(j), 100 - j["p"]
    mark = f'<em style="bottom:{max(0, 100 - r["ideal"]):.0f}%"></em>' if r else ""
    pz = T("used up") if left_pct < .5 else T("runs out {}", n.when(time.time() + r['runs_out']).removeprefix(T('today '))) if r and r["runs_out"] and j["p"] >= 45 else T("renews {}", n.when(j['z']).removeprefix(T('today ')).rsplit(' ', 1)[0] if j['z'] and iso_day(j['z']) != iso_day(time.time()) else clock(j['z'])) if j["z"] else T("full")
    return (f'<li class="tank{" low" if j["p"] >= ai.CRITICAL_AT else ""}" data-d="{T("{}, {}{}{:.0f}% used{}{}{}", e(account_name(c)), e(L(j["r"]).lower()), chr(10), j["p"], T(", ideal so far {:.0f}%", r["ideal"]) if r else "", chr(10), e(outlook(j)))}">'
            f'<div class="vessel" style="--p:{left_pct:.1f}"><i class="liquid"></i>{mark}</div><b>{left_pct:.0f}%</b><a href="/ai#{anchor(k)}">{ident}</a><small>{e(name)}</small><small class="pz">{e(pz)}</small></li>')


def tile(area, heading, href, body, cls="", side="", carry=""):
    """`side` holds the period selector; `carry` ("days:t-revenue") opens the page on the period chosen here."""
    h = f'<h2><a href="{href}"{f" data-carry={carry}" if carry else ""}>{heading}{ic("ir")}</a></h2>'
    return f'<section class="p {cls}" data-area="{area}">{f"<div class=top>{h}{side}</div>" if side else h}{body}</section>'


def bots_line(k):
    return f'<p class="line">{T("{} more look like bots and are not counted", f"<strong>{n.thousands(k)}</strong>")}</p>'


def revenue_tile(w, end, v, by_site):
    day = date.fromisoformat(end)
    vs, a, b = n.cut(v, w, day), seo.total(v, w, end), seo.total(v, w, end, 1)
    tp = max(vs, default=0) or 1
    bs = "".join(f'<i style="--v:{x / tp:.2f}" data-d="{n.short_date(day - timedelta(len(vs) - 1 - i))}, {n.usd(x)}"></i>' for i, x in enumerate(vs))
    out = f'<div class="giant"><b>{n.usd(a)}</b><span>{within(w)} {delta(a, b)}</span></div><div class="minutes">{bs}</div>'
    if w == "mtd":
        out += f'<p class="line">{pace_text(v, end)}</p>'
    if len(by_site) > 1:
        out += '<p class="line">' + ", ".join(f'{e(s["name"])} <strong>{n.usd(seo.total(x, w, end))}</strong>' for s, _, x in by_site) + "</p>"
    return out + f'<p class="line"><strong>{n.usd(v[-1])}</strong> {T("on the last closed day, {:%m/%d}", day)}</p>'


def pace_text(v, end):
    """Where the month is heading, against how the last one closed."""
    p, last, before = seo.month_pace(v, end)
    return T("On pace for {} by {}.", f"<strong>{n.usd(p)}</strong>", n.short_date(last)) + (" " + T("Last month closed at {}.", f"<strong>{n.usd(before)}</strong>") if before else "")


def response_text(s):
    """Response time as text; empty while there is no reading."""
    return f"{n.thousands(s['ms'])} ms" if s["ok"] and s["ms"] is not None else ""


BLOCKED = T("the site's protection blocked the check")


SITE_PERIODS = ("24h", "7", "30")
MACHINE_PERIODS = ("1h", "24h", "7")


def cell_time(t, w):
    """What a cell of a strip covers: '14:30', 'Mon 15:00–18:00' or '05/21'."""
    if w == "30":
        return n.short_date(date.fromtimestamp(t))
    return clock(t) if w == "24h" else f"{n.DOW[datetime.fromtimestamp(t).weekday()]} {clock(t)}–{clock(t + infra.STEP[w])}"


def site_strip(name, cells, w, cls=""):
    """Average response per cell; None = no reading."""
    vs, ds = [], []
    for t, checks, ok, ms, timed in cells:
        t = cell_time(t, w)
        vs.append(ms / timed if timed else 0 if checks and not ok else None)
        ds.append(T("{}, no reading", t) if not checks else T("{}, down", t) if not ok else
                  (T("{}, {} ms", t, n.thousands(ms / timed)) if timed else T("{}, up, response not kept", t)) + (T(", {} of {} failed", checks - ok, n.thousands(checks)) if ok < checks else ""))
    return strip(vs, ds, T("{}: response time {}", name, within(w)), cls)


def site_numbers(cells):
    """(uptime, average response, failed checks) as text. Uptime rounds down: 100% is only for no failure at all."""
    checks, ok, ms = infra.totals(cells)
    up = "" if not checks else "100%" if ok == checks else f"{n.thousands(int(10000 * ok / checks) / 100, 2)}%"
    return up, f"{n.thousands(ms)} ms" if ms is not None else "", n.thousands(checks - ok) if checks else ""


def recorded(cells):
    """'2 days' when the readings cover less than the period; empty when they cover it all."""
    first = next((c[0] for c in cells if c[1]), None)
    if not first or first <= cells[1][0]:
        return ""
    s = time.time() - first
    return T("{} days", int(s // 86400 + 1)) if s > 86400 else n.duration(s if s < 3600 else s // 3600 * 3600)


def rate(b):
    return f"{n.thousands(b / 1048576, 1)} MB/s" if b >= 1048576 else f"{n.thousands(b / 1024)} KB/s"


def machine_past(k, w, label):
    """(average, strip, detail) of the CPU, memory or network of this machine in a period that is not live."""
    f = rate if k in ("rx", "tx") else lambda v: f"{v:.0f}%"
    cells = infra.usage(k, w)
    vs = [s / q if q else None for _, q, s in cells]
    known = [(v, t) for v, (t, _, _) in zip(vs, cells) if v is not None]
    if not known:
        return "", "", T("Nothing recorded yet. The first reading takes half a minute.")
    top, at = max(known)
    detail = T("on average") + (T(", up to {} ({})", f(top), cell_time(at, w)) if len(known) > 1 else "")
    if known[0][1] > cells[1][0]:
        detail += T(". Recorded since {}", n.when(known[0][1]))
    s = strip(vs, [T("{}, no reading", cell_time(t, w)) if v is None else f"{cell_time(t, w)}, {f(v)}" for v, (t, _, _) in zip(vs, cells)], f"{label} {within(w)}", "tall", {"ram": 100, "cpu": max(12, top)}.get(k, 0))
    return f(sum(s for _, _, s in cells) / sum(q for _, q, _ in cells)), s, detail


def today():
    ps = pending()
    k = len(ps)
    hj = datetime.now()
    data = T("{0}, {2} {1}", WEEKDAYS[hj.weekday()], hj.day, MONTHS[hj.month - 1])
    headline = T("All clear") if not k else f"<b>{NUMBERS.get(k, k)}</b> {T("{} you", T('thing needs') if k == 1 else T('things need'))}"
    li = "".join(f'<li data-area="{p["a"]}" class="g{p["g"]}"><a href="{p["h"]}"><span class="sel">{ic("warn" if p["g"] else "clock" if p["a"] == "calendar" else "crit")}</span><span><strong>{e(p["t"])}</strong>{f"<small>{e(p["detail"])}</small>" if p["detail"] else ""}</span>{ic("ir")}</a></li>' for p in ps)
    todo = f'<ul class="tasks">{li}</ul>' if li else ""
    pcs = {}  # name -> tile; the order on screen is at the end
    if agenda.configured():
        pcs["calendar"] = calendar_tile()
    pcs["projects"] = "".join(project_tile(k, p) for k, p in pj.data.items() if p.get("entries"))
    # plans
    cs = sorted(ai.accounts.items(), key=lambda kc: -(tightest(kc[1]) or {"p": -1})["p"])
    pcs["ai"] = tile("ai", T("What is left in your plans"), "/ai", f'<ul class="tanks">{"".join(tank(k, c) for k, c in cs)}</ul>' if cs else empty(T("No account connected.")), "p-ai")
    # audience
    ss = seo.sites()
    s = next((s for s in ss if not s.get("auto")), ss[0] if ss else None)
    if s:
        v, g = seo.live.get(s["id"]), seo.d(s["id"], "gsc")
        c = ""
        if v:
            tp = max(v["min"]) or 1
            c = (f'<div class="giant"><b data-rt="{e(s["id"])}">{v["n"]}</b><span>{T("{} on {} in the last half hour", T("person") if v["n"] == 1 else T("people"), e(s["name"]))}</span></div>'
                 f'<div class="minutes" role="img" aria-label="{T("Visitors per minute over the last 30 minutes")}" data-rtm="{e(s["id"])}">' + "".join(f'<i style="--v:{x / tp:.2f}" data-d="{T("{} min ago, {}", 29 - i, n.plural(x, T("person"), T("people")))}"></i>' for i, x in enumerate(v["min"])) + "</div>")
            c += bots_line(v["bots"]) if v.get("bots") else ""
        ga, short = seo.d(s["id"], "ga4"), ("7", "28", "mtd")
        now_, before = seo.hour_by_hour((seo.d(s["id"], "recent") or {}).get("hours", []), 1)
        if now_ and sum(before) >= 20:
            c += f'<p class="line"><strong>{n.thousands(sum(now_))}</strong> {T("Google clicks today until {}h", len(now_))} {delta(sum(now_), sum(before[:len(now_)]))}</p>'

        def readers(w):
            return "".join(f'<p class="line"><strong>{n.thousands(a)}</strong> {what} {within(w)} {delta(a, seo.total(v_, w, x["end"], 1))}</p>'
                           for x, k, what in ((g, "c", T("Google clicks#3")), (ga, "ppl", T("visits by people"))) if x for v_ in [x[k]] for a in [seo.total(v_, w, x["end"])])
        if g or ga:
            c += by_period("t-readers", short, readers)
        p, a = seo.d(s["id"], "posts"), seo.d(s["id"], "schedule")
        if p:
            nh = sum(x["t"] >= n.midnight() for x in p["posts"])
            na = sum(x["loc"].startswith("en") for x in (a or {}).get("scheduled", []))
            c += f'<p class="line"><strong>{nh}</strong> {T("{} today,", "post" if nh == 1 else "posts")} <strong>{na}</strong> {T("scheduled") if na == 1 else T("scheduled#2")}</p>'
        pcs["seo"] = tile("seo", T("Who is reading"), "/seo", c or empty(T("Connect Analytics to see who is on the site.")), "p-seo", periods("t-readers", short, "7") if g or ga else "", "days:t-readers")
        if r := seo.revenue():
            pcs["revenue"] = tile("revenue", T("Revenue"), "/seo#revenue", by_period("t-revenue", short, lambda w: revenue_tile(w, *r)), "p-revenue", periods("t-revenue", short, "28"), "days:t-revenue")
    # agents
    lin, at = "", sum(x["active"] for a in ag.roster for x in a["sessions"])
    for a in ag.roster:
        live_values = sum(x["active"] for x in a["sessions"])
        st = badge("live", T("working")) if live_values else badge("off", T("off")) if a["on"] is False else badge("ok", n.plural(len(a["sessions"]), T("session"), T("sessions")) if a["sessions"] else a.get("note") or T("idle"))
        lin += f'<li><strong>{e(a["name"])}</strong><div class="when">{by_period("t-agents", ag.WINDOWS, lambda w: activity_strip(a["name"], w, {"24h": 2, "7": 16}[w]))}</div>{st}</li>'
    next_at = next((a for a in ag.automations if a["on"] and a["next_at"] and a["next_at"] > time.time()), None)
    pcs["agents"] = tile("agents", n.plural(at, T("session working"), T("sessions working")) if at else T("Agents idle"), "/agents", f'<ul class="scheduled">{lin}</ul>'
                    + (f'<p class="line">{T("Next:")} <strong>{e(next_at["name"])}</strong>, {n.when(next_at["next_at"])}</p>' if next_at else ""), "p-agents", periods("t-agents", ag.WINDOWS), "a-activity:t-agents")
    # code
    rs = gh.data.get("repos", [])
    if rs:
        def commits(w):
            days, cd = commit_days(rs, w)
            tp = max(cd) or 1
            return (f'<div class="giant"><b>{n.thousands(sum(cd))}</b><span>{"commit" if sum(cd) == 1 else "commits"} {within(w)}</span></div>'
                    f'<div class="minutes">{"".join(f"""<i style="--v:{x / tp:.2f}" data-d="{n.short_date(d)}, {n.plural(x, "commit", "commits")}"></i>""" for d, x in zip(days, cd))}</div>')
        cr = sum(gh.severe(r)[0] for r in gh.active_repos())
        failing = [r for r in gh.active_repos() if r["ci"] in ("FAILURE", "ERROR")]
        pcs["code"] = tile("code", T("Code"), "/code", by_period("t-code", CODE_PERIODS, commits)
                        + f'<p class="line"><strong>{sum(r["n_prs"] for r in rs)}</strong> {T("open PRs,")} <strong>{cr}</strong> {T("{},", T("critical vulnerability#2") if cr == 1 else T("critical vulnerabilities#2"))} ' + (f'<strong>{len(failing)}</strong> {T("broken build")}' if len(failing) == 1 else f'<strong>{len(failing)}</strong> {T("broken builds")}' if failing else T("builds passing")) + "</p>", "p-code", periods("t-code", CODE_PERIODS, "30"), "c-days:t-code")
    # sites and servers
    li = ""
    for u, s in infra.sites.items():
        def row(w):
            cells = infra.readings(u, w)
            up, ms, _ = site_numbers(cells)
            return (f'{site_strip(s["name"], cells, w)}<b data-d="{T("Average response {}", within(w))}">{badge("warn", T("blocked")) if s.get("blocked") else ms if s["ok"] else badge("crit", T("down"))}</b>'
                    f'<b class="up" data-d="{T("Uptime {}", within(w))}">{up}{f"<small>{span}</small>" if (span := recorded(cells)) else ""}</b>')
        li += f'<li><a href="/infra#site-{n.slug(s["name"])}" data-carry="i-site:t-sites">{e(s["name"])}</a>{by_period("t-sites", SITE_PERIODS, row)}</li>'
    sv = ""
    for d in infra.servers.values():
        disk_pct = d["disk"]
        sv += (f'<div class="sv"><strong>{e(d["name"])}</strong>' + (meter("CPU", d["cpu"], f"{d['cpu']:.0f}%") if d.get("cpu") is not None else "") + (meter(T("Memory"), 100 * d["mem"] / d["mem_total"], n.gb(d["mem"])) if d.get("mem") and d.get("mem_total") else "")
               + (meter(T("Disk"), 100 * disk_pct["usedBytes"] / disk_pct["totalBytes"], f"{100 * disk_pct['usedBytes'] / disk_pct['totalBytes']:.0f}%") if disk_pct else "") + (f'<p class="line">{e(L(d["msg"]))}</p>' if d["msg"] else "") + "</div>")
    no = sum(s["ok"] for s in infra.sites.values())
    pcs["infra"] = tile("infra", T("{} of {} sites up", no, len(infra.sites)) if infra.sites else "Sites", "/infra", f'<ul class="sts">{li}</ul><div class="svs">{sv}</div>', "p-infra",
                    periods("t-sites", SITE_PERIODS) if li else "", "i-sites:t-sites" if li else "")
    m = infra.machine
    if m.get("ram_total"):
        def cpu(w):
            if w == "1h":
                return f'<div class="giant"><b><span data-v="cpu">{m["cpu"] or 0:.0f}</span>%</b><span>{T("of CPU, {} cores", m["cores"])}</span></div><figure class="live" data-live="cpu" data-s="{",".join(map(str, infra.trend["cpu"]))}" aria-label="{T("CPU over the last hour")}"></figure>'
            avg, st, detail = machine_past("cpu", w, "CPU")
            return f'<div class="giant"><b>{avg}</b><span>{T("of CPU")} {detail}</span></div>{st}' if avg else empty(detail)
        pcs["machine"] = tile("machine", T("This machine"), "/infra#machine", by_period("t-machine", MACHINE_PERIODS, cpu)
                        + meter(T("Memory"), m["ram"], T("{} of {}", n.gb(m['ram_used']), n.gb(m['ram_total'])), "v-ram") + meter(T("Disk"), m["disk_pct"], T("{} free", n.gb(m['disk_free']))), "p-machine", periods("t-machine", MACHINE_PERIODS), "i-machine:t-machine")
    pcs["feed"] = f'<section class="p p-feed"><h2>{T("Just happened")}</h2>{event_list(events()[:18])}</section>'
    order = ("revenue", "seo", "calendar", "ai", "agents", "infra", "code", "projects", "machine", "feed")
    return screen("today", f'<section class="away" data-away hidden></section>{ribbon()}<div class="mosaic">{"".join(pcs.get(k, "") for k in order)}</div>', headline, data, todo)


# ── AI ──────────────────────────────────────────────────────────
def burn(k, j):
    """Measured use across the window against the ideal pace."""
    if not j["z"] or not j["d"]:
        return ""
    t0, now, r = j["z"] - j["d"], time.time(), ai.pace(j)
    pts = [p for p in ai.hist.get(k, {}).get(j["r"], []) if p[0] >= t0] + [[int(now), round(j["p"], 1)]]
    return chart("burn", [], [], label=T("Use of the {} window so far: {:.0f}%", L(j['r']).lower(), j['p']), height=150, t0=int(t0), t1=int(j["z"]), pts=pts, runs_out=int(now + r["runs_out"]) if r and r["runs_out"] else None)


def ai_account(k, c):
    ident = anchor(k)
    js = sorted(ai.current_windows(c), key=lambda j: -(j["d"] or 0))
    ap = tightest(c)
    cx = ""
    for j in js:
        r, left_pct = ai.pace(j), 100 - j["p"]
        niv = " low" if j["p"] >= ai.CRITICAL_AT else ""
        if r and r["x"]:
            fr = T("{}× the ideal pace", n.thousands(r['x'], 1)) if r["x"] >= 1.05 else T("on pace")
        else:
            fr = T("unused") if not j["p"] else T("window just opened")
        cx += (f'<div class="win{niv}"><div class="jt"><h3>{e(L(j["r"]))}</h3><b>{left_pct:.0f}%</b><span>{T("left")}</span></div>'
               f'<div class="tube" style="--p:{left_pct:.1f}" data-d="{T("{:.1f}% used{}", j["p"], T("{}ideal so far {:.0f}%", chr(10), r["ideal"]) if r else "")}"><i class="liquid"></i>{f"<em style={chr(34)}left:{100 - r["ideal"]:.1f}%{chr(34)}></em>" if r else ""}</div>'
               f'<p>{e(first_up(outlook(j)) or T("No renewal date"))}</p><p class="detail">{T("{:.0f}% used, {}", j["p"], fr)}</p></div>')
    q = burn(k, ap) if ap and ap["p"] >= 1 and (ap["d"] or 0) > 86400 else ""
    plan = f'<span class="tag">{e({"prolite": "Pro Lite"}.get(c["plan"], c["plan"]))}</span>' if c.get("plan") else ""
    error = f'<p class="notice">{T("{} Showing the last reading, {}.", badge("warn", L(c["error"])), time_ago(c["t"]) if c.get("t") else T("no date"))}</p>' if c["error"] else ""
    body = f'{error}<div class="windows">{cx or empty(T("This plan did not report any quota."))}</div>{f"<div class=qm><p class=detail>{T("{}: measured use, ideal pace and projection", e(L(ap["r"])))}</p>{q}</div>" if q else ""}'
    return block(f'<small>{ai.PROV[c["prov"]]}</small>{e(c["name"])}', body, f"account{' featured' if ap and ap['p'] >= ai.CRITICAL_AT else ''}", "", plan + f'<span class="detail">via {e(f" {T('and')} ".join(map(L, c["sources"])))}</span>', ident)


def usage_series(starts):
    """Tokens per tool in consecutive intervals; the last one runs until now."""
    out = []
    for f, color in TOOLS.items():
        v = [0] * len(starts)
        for b, x in ai.usage.get(f, {}).items():
            i = bisect.bisect_right(starts, b * 900) - 1
            if i >= 0:
                v[i] += x[1]
        if sum(v):
            out.append({"n": f, "c": color, "v": v})
    return out


def intervals(w):
    """The bars of a period, hours in 24 h and days in the others: (when each one starts, its label)."""
    a = ai.reach(w)[0]
    if w == "24h":
        ts = [a + i * 3600 for i in range(24)]
        return ts, [f"{datetime.fromtimestamp(t).hour}h" for t in ts]
    first = date.fromtimestamp(a)
    ds = [first + timedelta(i) for i in range((date.today() - first).days + 1)]
    return [datetime(d.year, d.month, d.day).timestamp() for d in ds], [f"{n.DOW[d.weekday()]} {n.short_date(d)}" if w == "7" else n.short_date(d) for d in ds]


def versus(at, before, fmt):
    """Change against the period before, in plain ink: using more is neither good nor bad. Empty without a full period to compare with."""
    if not before:
        return ""
    return f' <span class="against" data-d="{T("Period before, up to the same time: {}", fmt(before))}">{delta(at, before).replace("delta good", "delta").replace("delta bad", "delta")}</span>'


def use_totals(w, v, was, *more):
    """Requests, tokens, generated and cache of a period: the numbers above a chart."""
    was = was or [0] * 4
    rows = [(n.compact(v[1]), T("tokens {}", within(w)) + versus(v[1], was[1], n.compact)), *more]
    return '<div class="kp">' + "".join(f"<div><b>{x}</b><span>{t}</span></div>" for x, t in (*rows, (f"{100 * v[3] / v[1]:.0f}%" if v[1] else "0%", T("read from cache")))) + "</div>"


def records_note(first, w):
    """Said when the period asks for more than what there is."""
    return f'<p class="detail">{T("Records start on {}.", n.short_date(datetime.fromtimestamp(first)))}</p>' if first and date.fromtimestamp(first) > date.fromtimestamp(ai.reach(w)[0]) else ""


def nine_error(t):
    """A provider's raw error in words."""
    m = re.search(r"\b([45]\d\d)\b", str(t or ""))
    k = int(m[1]) if m else 0
    return (T("access denied") if k in (401, 403) else T("limit reached") if k == 429 else T("out of credit") if k == 402 else T("provider is down") if k >= 500 else T("with an error")) + (f" ({k})" if k else "")


def page_ai():
    cs = sorted(ai.accounts.items(), key=lambda kc: -(tightest(kc[1]) or {"p": -1})["p"])
    worst = next(((k, c, tightest(c)) for k, c in cs if not c["error"] and tightest(c)), None)
    headline, lead = T("No AI account connected"), ""
    if worst:
        k, c, j = worst
        r = ai.pace(j)
        if j["p"] >= 99.5:
            headline = f"{e(account_name(c))} <b>{T("used up#2")}</b>"
        elif r and r["runs_out"] and j["p"] >= 45:
            q = n.when(time.time() + r["runs_out"])
            headline = f"{T("{} runs out", e(account_name(c)))} <b>{q.replace(' ', T(' at '), 1)}</b>"
        else:
            headline = f"{T("Every plan")} <b>{T("has room to spare")}</b>"
        slack = [account_name(x) for _, x in cs if tightest(x) and tightest(x)["p"] < 45 and x is not c]
        lead = (f"{T("{:.0f}% left ({}).", 100 - j['p'], e(L(j['r']).lower()))} " + (f"{T("It does not renew until {}.", n.when(j['z']))} " if r and r["runs_out"] and j["z"] else "") + (T("With room to spare: {}.", e(', '.join(slack))) if slack else ""))
    blocks = f'<div class="accounts">{"".join(ai_account(k, c) for k, c in cs)}</div>'
    # tokens
    now = time.time()

    def tokens(w):
        a, b0, b1 = ai.reach(w)
        total = lambda since, until: [sum(x[i] for u in ai.usage.values() for b, x in u.items() if since <= b * 900 < until) for i in range(4)]
        v, was = total(a, now), total(b0, b1) if ai.covered(b0) else [0] * 4
        ts, labels = intervals(w)
        s = usage_series(ts)
        return (use_totals(w, v, was, (n.thousands(v[0]), T("replies") + versus(v[0], was[0], n.thousands)), (n.compact(v[2]), T("tokens generated") + versus(v[2], was[2], n.compact)))
                + (f'{legend(s) if len(s) > 1 else ""}{chart("bars", s, labels, "tok", T("Tokens by tool"), 390)}{records_note(ai.first_use(), w)}' if s else empty(T("No use recorded."))))

    color = lambda f: f'<i class="swatch" style="background:{TOOLS.get(f, "var(--text3)")}"></i>'

    def where(w):
        since, ls, ml = ai.reach(w)[0] // 900, [], {}
        for (f, p), use in ai.projects.items():
            v = [x for b, x in use.items() if b >= since]
            tk, q = sum(x[1] for x in v), sum(x[0] for x in v)
            if tk:
                ls.append((f"{color(f)}{e(L(p))}", tk, f"{f}{T(', {} replies', n.thousands(q)) if q else ''}"))
        for (f, m), use in ai.log_models.items():
            v = [x for b, x in use.items() if b >= since]
            x = ml.setdefault(m, [0, {}])
            x[0] += sum(y[2] for y in v)
            x[1][f] = sum(y[1] for y in v)
        mo = []
        for m, (out, by) in ml.items():
            fs = sorted((f for f in by if by[f]), key=lambda f: -by[f])
            if fs:
                mo.append((f"{color(fs[0])}{e(m)}", sum(by.values()), T("{} generated, {}", n.compact(out), ", ".join(fs)) if out else ", ".join(fs)))
        top = lambda rows: bars(sorted(rows, key=lambda x: -x[1])[:10], n.compact)
        return f'<div data-se="by=project">{top(ls)}</div><div data-se="by=model">{top(mo)}</div>'
    blocks += block(T("Tokens by tool"), by_period("period", ai.WINDOWS, tokens), "l8", T("Read from each tool's own logs on this machine"), periods("period", ai.WINDOWS))
    blocks += block(T("Where they were spent"), by_period("period", ai.WINDOWS, where), "l4", T("For the period selected here"), choices("by", [("project", T("Project")), ("model", T("Model"))], T("View by")))
    # 9router
    R = ai.router
    if R:
        seconds = lambda v: f"{n.thousands(v / 1000, 1)} s" if v else ""

        def through(w):
            r = R["by"][w]
            v, was = r["tot"], r["was"] or [0] * 6
            ts, labels = intervals(w)
            c = [0] * len(ts)
            for b, q in R["blocks"].items():
                i = bisect.bisect_right(ts, b * 900) - 1
                if i >= 0:
                    c[i] += q
            top = sorted(r["models"].items(), key=lambda x: -x[1][1])[:9]
            cols = [(T("Model"), ""), (T("Provider"), ""), (T("Requests"), "n"), ("Tokens", "n"), (T("From cache"), "n"), (T("At API prices"), "n")]
            rows = [[f"<strong>{e(m)}</strong>", e(p), n.thousands(x[0]), n.compact(x[1]), f"{100 * x[3] / x[1]:.0f}%" if x[1] else "", n.usd(x[4])] for (m, p), x in top]
            if w == "24h":  # 9router keeps only its latest response times
                cols[5:5] = [(T("First token"), "n"), (T("95% within"), "n")]
                for l, ((m, _), _) in zip(rows, top):
                    l[5:5] = [seconds(R["lat"].get(m, {}).get(k)) for k in ("ttft", "p95")]
            return (use_totals(w, v, was, (n.thousands(v[0]), T("requests") + versus(v[0], was[0], n.thousands)), (n.usd(v[4]), T("at API prices") + versus(v[4], was[4], n.usd)))
                    + (chart("bars", [{"n": T("Requests"), "c": "var(--c)", "v": c}], labels, "int", T("Requests in 9router"), 170) + records_note(R["since"], w) + table(cols, rows) if v[0] else empty(T("No use recorded."))))

        def connections(w):
            r, li = R["by"][w], ""
            tk = lambda c: r["conns"].get(c["id"], [0, 0])[1]
            for c in sorted(R["conns"], key=lambda c: (not c["active"], c["st"] in ("active", None), -tk(c))):
                st = badge("off", T("off#2")) if not c["active"] else badge("ok", T("active")) if c["st"] in ("active", None) else badge("warn", nine_error(c["error"]))
                li += f'<li><div><strong>{e(c["p"])}</strong><small>{e(c["name"].split("@")[0])}</small></div><span>{n.compact(tk(c)) if tk(c) else ""}</span>{st}</li>'
            cl = bars([(e(L(k) if k == "no key" else k), x[1], T("{} requests, {}", n.thousands(x[0]), n.ago(x[5]))) for k, x in sorted(r["clients"].items(), key=lambda x: -x[1][1])], n.compact)
            return f'<h3>{T("Who used it")}</h3>{cl}<h3>{T("{} connections", len(R["conns"]))}</h3><ul class="conns">{li}</ul>'
        st = badge("ok", T("live, {} ms", R["ms"])) if R["ok"] else badge("crit", T("not responding"))
        blocks += block("9router", by_period("a-router", ai.WINDOWS, through), "l8", T("API prices are only a reference: your accounts are subscriptions"), st + periods("a-router", ai.WINDOWS), "router")
        blocks += block(T("Connections and clients"), by_period("a-router", ai.WINDOWS, connections), "l4 scroll follow", T("For the period selected here"))
    h0 = int(ai.reach("24h")[0])
    ts = list(range(h0, int(now) + 1, 1800))
    vs = [sum(v) for v in zip(*(x["v"] for x in usage_series(ts)))]
    side = skyline(vs, [f"{clock(t)}, {n.compact(v)} tokens" for t, v in zip(ts, vs)], f"<b>{n.compact(sum(vs))}</b> {T("tokens in 24 hours")}") if vs else ""
    return screen("ai", f'<div class="grid">{blocks}</div>', headline, lead, side)


# ── Agents ──────────────────────────────────────────────────────
def session_ident(i):
    return "session-" + n.slug(str(i))


def session_sheet(s):
    """One session from the inside: pace, models and tokens."""
    g, bs = "", s.get("b") or {}
    if bs:
        start, end = min(bs), max(bs)
        step = next((p for p in (1, 2, 4, 8, 16, 32) if (end - start) // p < 60), 96)
        v = [0] * ((end - start) // step + 1)
        for b, t in bs.items():
            v[(b - start) // step] += t
        long = end - start > 96
        label = [(lambda d: f"{n.DOW[d.weekday()]} {d:%H:%M}" if long else f"{d:%H:%M}")(datetime.fromtimestamp((start + i * step) * 900)) for i in range(len(v))]
        g = f"<h3>{T("Tokens over the session")}</h3>" + chart("bars", [{"n": "Tokens", "c": "var(--c)", "v": v}], label, "tok", T("Tokens over the session"), 190)
    ms = sorted((s.get("ms") or {}).items(), key=lambda x: -x[1][1])
    cache = sum(v[3] for _, v in ms)
    kp = "".join(f"<div><b>{v}</b><span>{t}</span></div>" for v, t in ((n.compact(s["tk"]), "tokens"), (n.thousands(s["n"]), T("replies")), (n.compact(s["out"]), T("tokens generated")), (f"{100 * cache / s['tk']:.0f}%" if s["tk"] else "0%", T("read from cache"))))
    dl = [(T("Tool"), e(s["tool"])), (T("Where"), e(L(s["where"]))), (T("Started"), n.when(s["start"]) if s["start"] else ""), (T("Last activity"), n.when(s["end"])), (T("Start to finish"), n.duration(s["end"] - s["start"]) if s["start"] and s["end"] - s["start"] > 60 else ""), (T("Sub-agents"), str(s["subs"] or ""))]
    tb = table([(T("Model"), ""), (T("Replies"), "n"), ("Tokens", "n"), (T("Generated"), "n"), (T("From cache"), "n")], [[e(m), n.thousands(v[0]), n.compact(v[1]), n.compact(v[2]), f"{100 * v[3] / v[1]:.0f}%" if v[1] else ""] for m, v in ms])
    return sheet_template(session_ident(s["id"]), s["title"] or L(s["where"]), e(s["tool"]), f'<div class="kp">{kp}</div>{g}<dl>{"".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in dl if v)}</dl><h3>{T("Models used")}</h3>{tb}', "agents")


def session_row(x):
    detail = [e(L(x["where"]))] if x.get("where") else []
    if x.get("m"):
        detail.append(e(x["m"]))
    if x.get("tk"):
        detail.append(f"{n.compact(x['tk'])} tokens")
    if x.get("t"):
        detail.append(time_ago(x["t"]))
    speech = n.strip_md(x.get("speech"))
    speech = f'<blockquote>{e(speech[:260])}{"…" if len(speech) > 260 else ""}</blockquote>' if speech else ""
    title = sheet(session_ident(x["log"]), x["heading"]) if x.get("log") in {s["id"] for s in ai.sessions[:18]} else e(x["heading"])
    return f'<li class="{"active" if x["active"] else ""}">{badge("live" if x["active"] else "ok", T("working") if x["active"] else T("open"))}<div><strong>{title}</strong><small>{" · ".join(detail)}</small>{speech}</div></li>'


def cell_hints(w, cell, texts):
    """Names each cell of a period by its time, with the day when there is more than one."""
    a = ai.reach(w)[0]
    ts = [datetime.fromtimestamp(a + i * cell * 900) for i in range(len(texts))]
    return [f"{f'{t:%H:%M}' if w == '24h' else f'{n.DOW[t.weekday()]} {t:%H:%M}'}, {x}" for t, x in zip(ts, texts)]


def activity_strip(name, w, cell, cls=""):
    v = ag.activity(name, w, cell)
    return strip([x or None for x in v], cell_hints(w, cell, [T("{} activity", T("with") if x else T("no")) for x in v]), T("{} activity {}", name, within(w)), cls)


def page_agents():
    at = [(a, x) for a in ag.roster for x in a["sessions"] if x["active"]]
    prec, tr, expected = ([i for i in ag.items if i["st"] in st] for st in (("needs_you",), ("working",), ("waiting", "planned")))
    closed = [i for i in tr if ag.over(i)]
    tr = [i for i in tr if i not in closed]
    headline = (f"<b>{NUMBERS.get(len(at), len(at))}</b> {T("{} now", T('session working') if len(at) == 1 else T('sessions working'))}" if at else f"{T("All agents")} <b>{T("idle")}</b>")
    ap = []
    if prec:
        ap.append(T("{} you.", n.plural(len(prec), T('queue item needs'), T('queue items need'))))
    elif tr or expected:
        ap.append(T("In the bot queue, {} in progress and {} waiting.", len(tr), len(expected)))
    next_at = next((a for a in ag.automations if a["on"] and a["next_at"] and a["next_at"] > time.time()), None)
    if next_at:
        ap.append(T("Next automation {}: {}", n.when(next_at['next_at']), full_stop(next_at['name'])))
    def stretch(name, w):
        since = ai.reach(w)[0]
        tk = sum(x[1] for b, x in ai.usage.get(name, {}).items() if b * 900 >= since)
        day = datetime.fromtimestamp(since)
        return (activity_strip(name, w, {"24h": 1, "7": 8}[w], "tall") + f'<div class="axis24"><span>{T("24 h ago") if w == "24h" else f"{n.DOW[day.weekday()]} {n.short_date(day)}"}</span>'
                + (f"<span>{n.compact(tk)} tokens</span>" if tk else "") + f'<span>{T("now")}</span></div>')
    cards = ""
    for a in ag.roster:
        live_values = any(x["active"] for x in a["sessions"])
        st = badge("live", T("working")) if live_values else badge("off", T("off")) if a["on"] is False else badge("warn", T("no reading")) if a["on"] is None else badge("ok", T("on"))
        ver = ag.versions.get(a["name"])
        info = [T("version {}", ver['v']) + (T(", {} is out", ver['latest']) if ver["latest"] else "")] if ver else []
        if a.get("note"):
            info.append(a["note"])
        for k, s in (a.get("platforms") or {}).items():
            info.append(f"{k.capitalize()} {T('connected') if s == 'connected' else s}")
        cards += block(e(a["name"]), by_period("a-activity", ag.WINDOWS, lambda w: stretch(a["name"], w)) + (f'<ul class="session">{"".join(session_row(x) for x in a["sessions"])}</ul>' if a["sessions"] else empty(T("No open session.")))
                       + (f'<p class="detail">{e(", ".join(info))}</p>' if info else ""), "agent full" if live_values else "agent", "", st)
    body = f'<div class="ags5">{cards}</div>'

    def history(i):
        return f'<h3>{T("History")}</h3><ol class="feed hist">' + "".join(f'<li{" class=me" if q == T("You") else ""}><time>{n.when(t)}</time><i></i><div><p>{e(q)} {o}</p>{f"<small>{e(x)}</small>" if x else ""}</div></li>' for t, q, o, x in i["hist"]) + "</ol>" if i["hist"] else ""

    def card(i, mark=""):
        note = f'<p>{e(i["note"][:300])}{"…" if len(i["note"]) > 300 else ""}</p>' if i["note"] else ""
        ident = f"item-{i['number']}-{n.slug(i['bot'])}"
        m = sheet_template(ident, i["title"], e(i["bot"]), f'{f"<h3>{T("Status")}</h3><p>{e(i["note"])}</p>" if i["note"] else ""}{f"<h3>{T("Done when")}</h3><p>{e(i["goal"])}</p>" if i["goal"] else ""}{history(i)}', "agents")
        return f'<li><strong>{sheet(ident, i["title"])}</strong>{mark or note}<small>{e(i["bot"])} · {T("planned ") if i["st"] == "planned" else ""}{time_ago(i["end"] or i["t"])}</small>{m}</li>'
    fe = sorted((i for i in ag.items if i["st"] == "done"), key=lambda i: -(i["end"] or i["t"]))[:8]
    left_over = f'<ul class="over">{"".join(card(i, badge("off", T("PR already closed"))) for i in closed)}</ul>' if closed else ""
    col = lambda t, ls, k, vz, more="": f'<div class="col {k}"><h3>{t} <b>{len(ls)}</b></h3>{f"<ul>{"".join(card(i) for i in ls)}</ul>" if ls else empty(vz)}{more}</div>'
    body += block(T("Bot queue"), f'<div class="cols">{col(T("Needs you"), prec, "expected", "") if prec else ""}{col(T("In progress"), tr, "tra", T("Nothing in progress."), left_over)}{col(T("Waiting"), expected, "", T("Nothing waiting."))}{col(T("Recently done"), fe, "", T("Nothing done yet."))}</div>', "l8", T("What the Orca bots opened. Waiting means another bot, a time or an event"), ident="queue")
    lin = "".join(f'<li><time>{n.when(a["next_at"])}</time><div><strong>{e(a["name"])}</strong><small>{e(a["recurrence"])}{f" · {e(a["bot"])}" if a["bot"] else ""}</small></div></li>' for a in ag.automations if a["on"] and a["next_at"])
    evt = "".join(f'<li><time>{T("event")}</time><div><strong>{e(a["name"])}</strong><small>{e(a["recurrence"])} · {e(a["bot"])}{f" {T("· last {}", n.when(a["last"]))}" if a["last"] else ""}</small></div></li>' for a in ag.automations if a["on"] and not a["next_at"])
    body += block(T("Scheduled automations"), f'<ol class="schedule">{lin}{evt}</ol>' if lin or evt else empty(T("No automation enabled.")), "l4 scroll follow", T("{} in Orca", len(ag.automations)), ident="automations")
    ls = []
    for s in ai.sessions[:18]:
        dur = (s["end"] or 0) - (s["start"] or s["end"] or 0)
        ls.append([sheet(session_ident(s["id"]), s["title"] or L(s["where"])) + (f'<small>{e(L(s["where"]))}</small>' if s["title"] else ""), f'<i class="swatch" style="background:{TOOLS.get(s["tool"], "var(--text3)")}"></i>{e(s["tool"])}', e(s["m"]), n.compact(s["tk"]),
                   n.thousands(s["n"]) if s["n"] else "", str(s["subs"]) if s["subs"] else "", n.duration(dur) if dur > 60 else "", time_ago(s["end"])])
    body += block(T("Latest sessions"), table([(T("Session"), ""), (T("Tool"), ""), (T("Model"), "x"), ("Tokens", "n"), (T("Replies"), "n x"), (T("Sub-agents"), "n x"), (T("Duration"), "n x"), (T("Last activity"), "n")], ls) + "".join(session_sheet(s) for s in ai.sessions[:18]), "l12", T("From every tool. Click one to see its pace and models"))
    vs = "".join(f'<li><strong>{e(k)}</strong><b>{e(v["v"])}</b>{badge("warn", T("{} is out", v["latest"])) if v["latest"] else badge("ok", T("up to date")) if v["checked"] else ""}</li>' for k, v in ag.versions.items())
    at = n.read_json(n.STATE / "update.json", {})
    if at.get("version"):
        vs += f'<li><strong>{T("This dashboard")}</strong><b>{e(at["version"])}</b>{badge("warn", T("did not update")) if at.get("error") else badge("ok", T("up to date"))}</li>'
    if vs:
        body += block(T("Installed versions"), f'<ul class="versions">{vs}</ul>' + (f'<p class="detail">{e(T(*at["error"]))}</p>' if at.get("error") else ""), "l12", ident="versions")

    def crowd(w):
        cell = {"24h": 2, "7": 16}[w]
        who = [[name for name, x in xs if x] for xs in zip(*([(a["name"], x) for x in ag.activity(a["name"], w, cell)] for a in ag.roster))]
        return skyline([len(q) for q in who], cell_hints(w, cell, [", ".join(q) or T("nobody") for q in who]), f"<b>{len({x for q in who for x in q})}</b> {T("agents active {}", within(w))}")
    side = periods("a-activity", ag.WINDOWS) + by_period("a-activity", ag.WINDOWS, crowd) if ag.roster else ""
    return screen("agents", f'<div class="grid">{body}</div>', headline, " ".join(ap), side)


# ── Infra ───────────────────────────────────────────────────────
PHASES = ("DNS", "Connect", "TLS", "Server", "Download")


def site_sheet(u, s):
    now = time.time()
    dom = infra.domains.get(infra.root(u), {})
    f = s.get("phases") or {}
    tot = sum(f.values()) or 1
    et = "".join(f'<li><span>{L(k)}</span><b>{f[k]} ms</b><i style="width:{max(.6, 100 * f[k] / tot):.1f}%"></i></li>' for k in PHASES if k in f)
    od = infra.where_hosted(u)
    pg = s.get("page") or {}
    dl = [(T("Address"), external(u, u.split("//")[1])), (T("Response"), f"{s['code']}" + (T(", {} to {}", n.plural(s['hops'], T('redirect'), T('redirects')), e(s.get('final'))) if s.get("hops") else "")),
          (T("Hosting"), T("{}, on {}", e(od[1]['name']), e(od[0]['name'])) if od else e(s.get("srv") or T("not identified"))), (T("Edge server"), e(s.get("srv") or T("not reported")) + (f", cache {e(s['cache'])}" if s.get("cache") else "")),
          (T("Certificate"), T("expires {:%Y-%m-%d}, in {} ({})", datetime.fromtimestamp(s['tls_expires']), n.duration(s['tls_expires'] - now), e(s.get('tls_issuer'))) if s.get("tls_expires") else T("no reading")),
          (T("Domain"), T("expires {:%Y-%m-%d}, in {}", datetime.fromtimestamp(dom['expires']), n.duration(dom['expires'] - now)) if dom.get("expires") else T("this registry does not publish the date")),
          (T("Title"), e(pg.get("title") or T("no title"))), (T("Description"), e(pg.get("desc") or T("no description"))), ("Google", badge("crit", T("noindex on the home page")) if pg.get("noindex") else badge("ok", T("home page is indexable")) if pg else T("no reading")),
          (T("HTML size"), f"{n.thousands(pg['kb'])} KB" if pg.get("kb") else "")]
    qs = [q for q in reversed(infra.outages) if q["u"] == u][:8]

    def history(w):
        cells = infra.readings(u, w)
        up, ms, failed = site_numbers(cells)
        span = recorded(cells)
        return ('<div class="kp">' + "".join(f"<div><b>{v}</b><span>{t}</span></div>" for v, t in ((up, ", ".join(x for x in (T("uptime"), span) if x)), (ms, T("average response")), (failed, T("failed check") if failed == "1" else T("failed checks"))) if v) + "</div>"
                + site_strip(s["name"], cells, w, "tall"))
    body = (f'<div class="pick"><h3>{T("Uptime and response")}</h3>{periods("i-site", SITE_PERIODS)}</div>{by_period("i-site", SITE_PERIODS, history)}<h3>{T("Latest visit, step by step")}</h3><ul class="steps">{et}</ul>'
             + "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in dl if v) + f"</dl><h3>{T("Outages")}</h3>"
             + ("<ul class=plain>" + "".join(f'<li>{n.when(q["start"])}: {e(L(q["reason"]))}, {T("lasted {}", n.duration(q["end"] - q["start"])) if q["end"] else T("still down")}</li>' for q in qs) + "</ul>" if qs else empty(T("None recorded since the dashboard started tracking."))))
    return sheet_template(f"site-{n.slug(s['name'])}", s["name"], badge("warn", BLOCKED) if s.get("blocked") else badge("ok", ", ".join(x for x in (T("live#2"), response_text(s)) if x)) if s["ok"] else badge("crit", T("down")), body, "infra")


def service_badge(s):
    if s["kind"] in infra.DATABASES or s["kind"] == "Redis":
        return badge("off", T("database"))  # Dokploy does not report the state of databases
    return {"done": badge("ok", T("deployed")), "error": badge("crit", T("with an error")), "running": badge("live", T("deploying")), "idle": badge("off", T("stopped"))}.get(s["st"], badge("off", s["st"] or T("no status")))


def deploy_count(idents, w, complete, tag="span"):
    """'<b>42</b> deploys in 7 days', or 'at least' when older ones may have been lost."""
    q = sum(x for _, x, _ in infra.deploys(idents, w))
    t = f'<{tag}>{n.thousands(q)}</{tag}> {"deploy" if q == 1 else "deploys"} {within(w)}'
    return t if complete else T("At least {}", t)


def server_block(d):
    t = models = ""
    disk_pct = d["disk"]
    if d["msg"] or not d["ok"]:
        return block(e(d["name"]), empty(e(L(d["msg"]) or T("It did not respond to the last check."))), "l6", ident=f"server-{d['id']}")
    meds = (meter("CPU", d["cpu"], T("{}% of {} cores", n.thousands(d['cpu'], 1), d['cores'])) if d.get("cpu") is not None else "") + (meter(T("Container memory"), 100 * d["mem"] / d["mem_total"], T("{} of {}", n.gb(d['mem']), n.gb(d['mem_total']))) if d.get("mem") and d.get("mem_total") else "") \
        + (meter(T("Disk"), 100 * disk_pct["usedBytes"] / disk_pct["totalBytes"], T("{} of {}", n.gb(disk_pct['usedBytes']), n.gb(disk_pct['totalBytes']))) if disk_pct else "")
    groups = collections.OrderedDict()
    for s in d["services"]:
        groups.setdefault(s["proj"], []).append(s)
    for proj, ss in sorted(groups.items()):
        li = ""
        for s in sorted(ss, key=lambda s: (s["stage"] != "production", s["kind"] in infra.DATABASES, s["name"].lower())):
            ident = f"service-{n.slug(s['id'] or s['name'])}"
            u = s["last"]
            mem = sum(c["mem"] or 0 for c in s["containers"])
            detail = " · ".join(x for x in (s["stage"] if s["stage"] != "production" else "", f"{n.gb(mem)}" if mem else "", f"deploy {n.ago(u['start'])}" if u else "", f"backup {n.ago(s['bk'])}" if s["bk"] else "") if x)
            li += f'<li>{service_badge(s)}<div>{sheet(ident, s["name"])}<small>{e(detail or L(s["kind"]))}</small></div></li>'
            deps = [x for x in d["deploys"] if x["sid"] == s["id"]][:12]
            dl = [(T("Project"), f"{e(proj)}, {e(s['stage'])}"), (T("Type"), e(L(s["kind"]))), (T("Addresses"), "<br>".join(external(x, x.split("//")[1]) for x in s["hosts"])), (T("Last backup"), n.when(s["bk"]) if s["bk"] else T("none recorded") if s["kind"] in infra.DATABASES else "")]
            body = "<dl>" + "".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in dl if b) + "</dl>"
            if s["containers"]:
                body += f"<h3>{T("Containers")}</h3>" + table([(T("Name"), ""), ("CPU", "n"), (T("Memory"), "n"), (T("State"), "")], [[f'<span class="mono">{e(c["name"])}</span>', f"{n.thousands(c['cpu'], 1)}%" if c["cpu"] is not None else "", n.gb(c["mem"]) if c["mem"] else "", badge("crit" if c["bad"] else "ok", c["detail"])] for c in s["containers"]])
            if deps:
                body += "<h3>Deploys</h3>" + table([(T("When"), ""), (T("What"), ""), (T("Time"), "n"), ("", "")], [[n.when(x["start"]), e(x["title"]) + (f' <span class="mono">{x["com"]}</span>' if x["com"] else ""), n.duration(x["dur"]) if x["dur"] else "", badge({"done": "ok", "error": "crit", "running": "live"}.get(x["st"], "off"), {"done": T("done"), "error": T("failed"), "running": T("now")}.get(x["st"], x["st"]))] for x in deps])
            models += sheet_template(ident, s["name"], service_badge(s), body, "infra")
        t += f'<div class="proj"><h3>{e(proj)}</h3><ul class="svcs">{li}</ul></div>'
    op, ws = f"i-deploys-{d['id']}", infra.deploy_periods([d["id"]])

    def per_day(w):
        ds = infra.deploys([d["id"]], w)
        sr = [{"n": T("Finished"), "c": "var(--c)", "v": [q - f for _, q, f in ds]}, {"n": T("Failed"), "c": "var(--crit)", "v": [f for _, _, f in ds]}]
        if not sum(sr[1]["v"]):
            sr = sr[:1]
        return f'{legend(sr) if len(sr) > 1 else ""}{chart("bars", sr, [n.short_date(x) for x, _, _ in ds], "int", T("Deploys per day"), 110)}'
    count = by_period(op, ws or ["7"], lambda w: deploy_count([d["id"]], w, bool(ws)))
    g = f'<div class="pick"><h3>{count}</h3>{periods(op, ws, "30") if len(ws) > 1 else ""}</div>{by_period(op, ws or ["7"], per_day)}'
    if len(ws) < 3:
        g += f'<p class="detail">{T("Dokploy keeps only the last {} deploys of each service. The count here is complete since {}, and longer periods show up as the history grows.", infra.KEEPS, n.when(infra.deploys_since([d["id"]])))}</p>'
    top = sorted((c for c in d["containers"] if c["mem"]), key=lambda c: -c["mem"])[:7]
    g += f"<h3>{T("Top memory use")}</h3>" + bars([(e(c["name"].split(".")[0][:46]), c["mem"], f"CPU {n.thousands(c['cpu'] or 0, 1)}%") for c in top], n.gb, T("No reading."))
    bk, copies = d["backups"], ""
    if bk:
        last = collections.OrderedDict()
        for b in sorted(bk, key=lambda b: -b["t"]):
            last.setdefault(b["sid"], b)
        late = {k: infra.overdue(d, k) for k in last}
        never = "".join(f'<li>{badge("warn", s["name"])}<small>{T("no backup recorded")}</small></li>' for s in infra.without_backup(d) if not s["bk"])
        copies = "<h3>Backups</h3><ul class=plain>" + never + "".join(f'<li>{badge("crit" if b["st"] != "done" else "warn" if late[b["sid"]] else "ok", b["service"])}<small>{T("overdue, last ") if late[b["sid"]] else ""}{n.when(b["t"])}{T(", to {}", e(b["dest"])) if b["dest"] else ""}</small></li>' for b in sorted(last.values(), key=lambda b: not late[b["sid"]])) + "</ul>"
    if len(d["services"]) < 14:  # few services: the backups fill the left column
        t += copies
    else:
        g += copies
    tr = d.get("traefik") or {}
    sub = " · ".join(x for x in (f"Dokploy {d['version']}" if d["version"] else "", f"Traefik {tr['v']}" + (T(", {} recommended", tr['latest']) if tr.get("latest") else "") if tr.get("v") else "", T("responds in {} ms", n.thousands(d['ms'])),
                                 n.plural(sum(c["st"] == "running" for c in d["containers"]), T("container running"), T("containers running"))) if x)
    return block(e(d["name"]), f'<div class="meds">{meds}</div><div class="two-cols"><div>{t}</div><div>{g}</div></div>{models}', "l12 host-card", sub, badge("ok", T("live#2")) + external(d["url"], T("open#3")), f"server-{d['id']}")


def page_infra():
    ss, now = infra.sites, time.time()
    downs = [s for s in ss.values() if not s["ok"]]
    if downs:
        headline = f"<b>{e(downs[0]['name'])}</b> {T("is down")}" if len(downs) == 1 else f"<b>{len(downs)} sites</b> {T("down")}"
    else:
        headline = f"<b>{NUMBERS.get(len(ss), len(ss))}</b> {T("sites are\u00a0up, none down")}" if ss else T("No site added yet")
    med = [s for s in ss.values() if response_text(s) and not s.get("blocked")]
    slowest, rap = max(med, key=lambda s: s["ms"], default=None), min(med, key=lambda s: s["ms"], default=None)
    ap = T("The fastest right now is {}, at {} ms. The slowest, {}, at {} ms.", e(rap['name']), n.thousands(rap['ms']), e(slowest['name']), n.thousands(slowest['ms'])) if rap and slowest and rap is not slowest else ""
    ls, fs = "", ""
    for u, s in ss.items():
        dom = infra.domains.get(infra.root(u), {})
        td = lambda t, lim: f'<span class="{"short" if t and t - now < lim * 86400 else ""}">{n.duration(t - now) if t else T("no date")}</span>'

        def row(w):
            cells = infra.readings(u, w)
            up, ms, failed = site_numbers(cells)
            hint = T("{} visits {}, {} failed", n.thousands(infra.totals(cells)[0]), within(w), failed or 0)
            return (f'{site_strip(s["name"], cells, w, "tall")}<div class="d"><b data-d="{e(hint)}">{ms if s["ok"] else e(L(s["code"]) if isinstance(s["code"], str) else s["code"])}</b><small>{T("response")}</small></div>'
                    f'<div class="d"><b data-d="{e(hint)}">{up}</b><small>{T("uptime")}{f", {span}" if (span := recorded(cells)) else ""}</small></div>')
        ls += (f'<li class="{"" if s["ok"] else "is-down"}"><div class="who">{badge("warn" if s.get("blocked") else "ok" if s["ok"] else "crit")}<div>{sheet(f"site-{n.slug(s["name"])}", s["name"])}<small>{BLOCKED if s.get("blocked") else e(u.split("//")[1])}</small></div></div>{by_period("i-sites", SITE_PERIODS, row)}'
               f'<div class="d"><b>{td(s.get("tls_expires"), 14)}</b><small>{T("certificate")}</small></div><div class="d"><b>{td(dom.get("expires"), 45)}</b><small>{T("domain")}</small></div></li>')
        fs += site_sheet(u, s)
    body = block("Sites", f'<ul class="site-list">{ls}</ul>{fs}' if ls else empty(f"{T("Add one with")} <code>panel site https://…</code>."), "l12", T("One full visit per minute, averaged over the period. Click a name for steps, certificate, title and outages"), periods("i-sites", SITE_PERIODS) if ls else "", "sites")
    body += "".join(server_block(d) for d in infra.servers.values())
    m = infra.machine
    if m.get("ram_total"):
        sr = infra.trend
        nu = "".join(f'<i style="--v:{x / 100:.3f}" data-n="{i}"></i>' for i, x in enumerate(m["per_core"]))
        av = [x for x in (f"{n.plural(m['updates'], T('pending update'), T('pending updates'))}" + (T(", {} security", m['security']) if m.get("security") else "") if m.get("updates") else "", T("needs a reboot") if m.get("reboot") else "", T("up for {}", n.duration(m['up'])), f"kernel {m.get('kernel')}") if x]
        live = {"cpu": f'<h3>CPU <b><span data-v="cpu">{m["cpu"] or 0:.0f}</span>%</b></h3><figure class="live" data-live="cpu" data-s="{",".join(map(str, sr["cpu"]))}" aria-label="{T("CPU over the last hour")}"></figure><div class="per_core" role="img" aria-label="{T("Use of each core")}">{nu}</div>',
                "ram": f'<h3>{T("Memory")} <b><span data-v="ram">{m["ram"]:.0f}</span>%</b></h3><figure class="live" data-live="ram" data-s="{",".join(map(str, sr["ram"]))}" aria-label="{T("Memory over the last hour")}"></figure><p class="detail">{T("{} used of {}, {} cache", n.gb(m["ram_used"]), n.gb(m["ram_total"]), n.gb(m["cache"]))}</p>',
                "rx": f'<h3>{T("Network")} <b><span data-v="rx">0</span></b></h3><figure class="live" data-live="rx" data-s="{",".join(map(str, sr["rx"]))}" aria-label="{T("Download over the last hour")}"></figure><p class="detail">{T("receiving, and sending")} <span data-v="tx">0</span></p>'}

        def usage(k, label):
            def one(w):
                if w == "1h":
                    return live[k]
                avg, st, detail = machine_past(k, w, label)
                if k == "rx" and avg:
                    detail = f'{T("received")} {detail}. {T("Sent: {}", machine_past("tx", w, "")[0])}'
                return f'<h3>{label} <b>{avg}</b></h3>{st}<p class="detail">{detail}</p>'
            return f'<div>{by_period("i-machine", MACHINE_PERIODS, one)}</div>'
        c = (f'<div class="alive">{usage("cpu", "CPU")}{usage("ram", T("Memory"))}{usage("rx", T("Network"))}'
             f'<div>{meter(T("Disk"), m["disk_pct"], T("{} of {}", n.gb(m["disk_used"]), n.gb(m["disk_total"])))}<p class="detail">{e(", ".join(av))}</p><p class="detail">{T("Load {}", " / ".join(n.thousands(x, 2) for x in m["load_avg"]))}</p></div></div>'
             + table([(T("Program"), ""), ("CPU", "n"), (T("Memory"), "n"), (T("Processes"), "n")], [[f"<strong>{e(p['name'])}</strong>", f"{n.thousands(p['cpu'], 1)}%", n.gb(p["mem"]), str(p["n"])] for p in infra.top_procs], empty=T("Measuring programs…")))
        body += block(T("This machine"), c, "l8 machine full", T("{}, live", e(socket.gethostname())), periods("i-machine", MACHINE_PERIODS), "machine")
    li = ""
    for p in infra.network:
        expiring = p["exp"] and p["exp"] < now
        st = badge("ok", T("this one")) if p["me"] else badge("ok", T("on")) if p["on"] else badge("off", n.ago(p["seen"]) if p["seen"] else T("off"))
        li += f'<li><div><strong>{e(p["name"])}</strong><small>{e(p["so"])} · {e(p["ip"])}{T(" · key expired") if expiring else f" {T("· key until {:%m/%d}", datetime.fromtimestamp(p["exp"]))}" if p["exp"] and p["exp"] - now < 60 * 86400 else ""}</small></div>{st}</li>'
    if li:
        body += block(T("Your tailnet"), f'<ul class="conns">{li}</ul>', "l4 scroll follow", T("{} of {} devices online", sum(p['on'] for p in infra.network), len(infra.network)))
    side, ids = "", list(infra.servers)
    if any(infra.deploy_log.get(i, {}).get("d") for i in ids):
        ws = infra.deploy_periods(ids)

        def towers(w):
            ds = infra.deploys(ids, w)
            return skyline([q for _, q, _ in ds], [f"{n.short_date(d)}, {n.plural(q, 'deploy', 'deploys')}" + (T(", {} failed", f) if f else "") for d, q, f in ds], deploy_count(ids, w, bool(ws), "b"))
        side = (periods("i-deploys", ws, "30") if len(ws) > 1 else "") + by_period("i-deploys", ws or ["7"], towers)
    return screen("infra", f'<div class="grid">{body}</div>', headline, ap, side)


# ── Code ────────────────────────────────────────────────────────
SEVERITY = {"CRITICAL": ("crit", T("critical")), "HIGH": ("warn", T("high")), "MODERATE": ("note", T("medium")), "LOW": ("off", T("low"))}
CI = {"SUCCESS": ("ok", T("passed")), "FAILURE": ("crit", T("failed")), "ERROR": ("crit", T("failed")), "PENDING": ("live", T("running")), "EXPECTED": ("live", T("running"))}


def vuln_list(vs, lim=None):
    joined = collections.OrderedDict()  # one package often has several alerts
    for v in vs:
        joined.setdefault((v["g"], v["package"]), []).append(v)
    out = ""
    for (g, package), x in list(joined.items())[:lim]:
        fix = max((y["fix"] or "" for y in x), key=lambda s: [int(i) if i.isdigit() else 0 for i in s.replace("-", ".").split(".")])
        st = SEVERITY.get(g, ("off", g.lower()))
        out += (f'<li>{badge(*st, "severity")}<div><strong>{e(package)}</strong><small>{T("fixed in {}", e(fix)) if fix else T("no fix yet")}{T(", {} alerts", len(x)) if len(x) > 1 else ""}</small></div>'
                f'<div class="oq">{external(x[0]["url"], x[0]["title"])}</div></li>')
    return f'<ul class="vuln">{out}</ul>'


def pr_row(p, r=None):
    st = badge("crit", T("conflict")) if p["conflict"] else badge(*CI[p["ci"]]) if p["ci"] in CI else badge("off", T("draft")) if p["drafts"] else f'<span class="detail">{T("no CI")}</span>'
    return [external(p["url"], p["title"]) + f'<small>{T("#{} by {}{}", p["number"], e(p["by"]), f" {T("in {}", e(r["name"]))}" if r else "")}</small>', st, f'<span class="additions">+{n.thousands(p["additions"])}</span> <span class="deletions">−{n.thousands(p["deletions"])}</span>', time_ago(p["start"]), time_ago(p["t"])]


def repo_sheet(r):
    c, a = gh.severe(r)
    ver = r["ver"]
    dl = [(T("Description"), e(r["desc"])), (T("Language"), e(r["lang"])), (T("Default branch"), e(r["branch"])), (T("Branches"), str(r["branches"])), (T("Open issues"), str(r["issues"])), (T("Latest release"), external(ver["url"], ver["tagName"]) + f", {n.when(n.epoch(ver['publishedAt']))}" if ver else "")]
    body = f'<div class="kp"><div><b>{n.thousands(len(gh.log(r)))}</b><span>{T("commits in 30 days")}</span></div><div><b>{r["n_prs"]}</b><span>{T("Open PRs")}</span></div><div><b>{r["n_vulns"]}</b><span>{T("vulnerabilities")}</span></div></div>'
    if r["ci_failures"]:
        body += f"<h3>{T("What failed on the last commit")}</h3><ul class=plain>" + "".join(f'<li>{badge("crit", x["name"])} {external(x["url"], x["detail"] or T("see details"))}</li>' for x in r["ci_failures"]) + "</ul>"
    body += "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in dl if v) + "</dl>"
    if r["vulns"]:
        body += f"<h3>{T("Vulnerabilities")}</h3>{vuln_list(r['vulns'])}"
    if r["prs"]:
        body += f"<h3>{T("Open PRs")}</h3>" + table([("PR", ""), (T("Status"), ""), (T("Lines"), "n"), (T("Opened"), "n"), (T("Updated"), "n")], [pr_row(p) for p in r["prs"]])
    if r["commits"]:
        body += f"<h3>{T("Latest commits")}</h3>" + table([("Commit", ""), (T("Who"), ""), (T("When"), "n")], [[external(c["url"], c["title"]), e(c["by"]), time_ago(c["t"])] for c in r["commits"][:20]])
    return sheet_template(f"repo-{r['id']}", r["name"], external(r["url"], f"{r['org']}/{r['name']}"), body, "code")


CODE_PERIODS = ("7", "30", "mtd")


def commit_days(rs, w):
    """The days of a period and the commits of these repositories on each one."""
    (first, last), _ = n.span(w, date.today())
    days = [first + timedelta(i) for i in range((last - first).days + 1)]
    c = collections.Counter(date.fromtimestamp(t) for r in rs for t, _ in gh.log(r, first))
    return days, [c[d] for d in days]


def page_code():
    rs, at = gh.data.get("repos", []), gh.active_repos()
    if not rs:
        return screen("code", "", T("Reading repositories"), e(gh.data.get("error") or T("The first reading takes a few seconds.")))
    cr, al = sum(gh.severe(r)[0] for r in at), sum(gh.severe(r)[1] for r in at)
    failing = [r for r in at if r["ci"] in ("FAILURE", "ERROR")]
    broken = [p["ci"] in ("FAILURE", "ERROR") for r in rs for p in r["prs"]]
    con = sum(p["conflict"] for r in rs for p in r["prs"])
    stuck = sum(p["conflict"] or b for p, b in zip((p for r in rs for p in r["prs"]), broken))
    if cr:
        headline = f"<b>{NUMBERS.get(cr, cr)}</b> {T("{} {}", T('critical vulnerability#2') if cr == 1 else T('critical vulnerabilities#2'), T('open') if cr == 1 else T('open#2'))}"
    elif failing:
        headline = f"{T("Broken build in")} <b>{e(failing[0]['name'])}</b>"
    elif stuck:
        headline = f"<b>{NUMBERS.get(stuck, stuck)}</b> {T("PR stuck") if stuck == 1 else T("PRs stuck")}"
    elif al:
        headline = f"<b>{NUMBERS.get(al, al)}</b> {T("high-severity alert") if al == 1 else T("high-severity alerts")}"
    else:
        headline = f"{T("Code")} <b>{T("in good shape")}</b>"
    ap = []
    if failing and cr:
        ap.append(T("Build failing in {}.", e(', '.join(r['name'] for r in failing))))
    if al:
        ap.append(f"{n.plural(al, T('more is high severity'), T('more are high severity')) if cr else n.plural(al, T('high-severity alert'), T('high-severity alerts'))}.")
    ap.append(f"{n.plural(sum(r['n_prs'] for r in rs), T('open PR'), T('open PRs'))}" + (T(", {} with conflicts", con) if con else "") + (T(", {} failing checks", sum(broken)) if any(broken) else "") + ".")
    if gh.data.get("error"):
        ap.append(e(L(gh.data["error"])) + ".")
    # commit calendar: one repository per row
    def heat(w):
        li, rows = "", sorted(((r, *commit_days([r], w)) for r in rs), key=lambda x: -sum(x[2]))
        for r, days, vs in rows:
            li += heat_row(r, days, vs)
        days = rows[0][1]
        axis = "".join(f'<span style="grid-column:{i + 1} / span {1 if len(days) < 8 else min(7, len(days) - i)}">{n.short_date(d)}</span>' for i, d in enumerate(days) if (i % 7 == 0 or len(days) < 8) and (len(days) - i > 1 or len(days) < 8))
        return f'<div style="--days:{len(days)}"><ul class="heat">{li}</ul><div class="axis30"><div>{axis}</div></div></div>'

    def heat_row(r, days, vs):
        cells = "".join(f'<i style="--v:{0 if not v else min(1, .22 + .78 * (v / 30) ** .5):.2f}" data-d="{n.short_date(d)}, {n.plural(v, "commit", "commits")}"></i>' for d, v in zip(days, vs))
        return f'<li><div>{sheet(f"repo-{r["id"]}", r["name"])}</div><div class="month-grid" role="img" aria-label="{T("Commits per day")}">{cells}</div><b>{n.thousands(sum(vs))}</b></li>'
    scale = f'<span class="scale">{T("less")} <i style="--v:.22"></i><i style="--v:.5"></i><i style="--v:1"></i> {T("more")}</span>'
    body = block(T("Commits per day"), by_period("c-days", CODE_PERIODS, heat), "l8", T("On each repository's default branch"), scale + periods("c-days", CODE_PERIODS, "30"))

    def who(w):
        cs = [x for r in rs for x in gh.log(r, n.span(w, date.today())[0][0])]
        add, hs = collections.Counter(b for _, b in cs), collections.Counter(datetime.fromtimestamp(t).hour for t, _ in cs)
        tp = max(hs.values(), default=0) or 1
        hr = '<div class="minutes hours">' + "".join(f'<i style="--v:{v / tp:.2f}" data-d="{i}h, {n.plural(v, "commit", "commits")}"></i>' for i in range(24) for v in [hs[i]]) + '</div><div class="axis24"><span>0h</span><span>6h</span><span>12h</span><span>18h</span><span>23h</span></div>'
        return bars([(e(k), v, "") for k, v in add.most_common(5)], n.thousands, T("No commits in this period.")) + (f"<h3>{T("By hour of day")}</h3>{hr}" if cs else "")
    body += block(T("Who and when"), by_period("c-days", CODE_PERIODS, who), "l4", T("For the period selected here"))
    vs = "".join(f'<div><h3>{sheet(f"repo-{r["id"]}", r["name"])}<small>{T("{} in total", r["n_vulns"])}</small></h3>{vuln_list([v for v in r["vulns"] if v["g"] in ("CRITICAL", "HIGH")])}</div>' for r in sorted(rs, key=lambda r: tuple(-x for x in gh.severe(r))) if sum(gh.severe(r)))
    body += block(T("Serious vulnerabilities"), f'<div class="vulns">{vs}</div>' if vs else empty(T("No critical or high alert open.")), "l12", T("Critical and high, grouped by package. The rest are in each repository's sheet"), ident="vulnerabilities")
    ls = []
    for r in sorted(rs, key=lambda r: -(r["last"] or 0)):
        c, a = gh.severe(r)
        ls.append([f'{sheet(f"repo-{r["id"]}", r["name"])}<small>{e(r["org"])}</small>', badge(*CI[r["ci"]]) if r["ci"] in CI else f'<span class="detail">{T("no CI")}</span>', str(r["n_prs"] or ""), str(r["issues"] or ""), str(r["branches"]),
                   (f'<strong>{c + a}</strong> {T("of {}", r["n_vulns"])}' if r["n_vulns"] else f'<span class="detail">{T("none")}</span>'), time_ago(r["last"])])
    body += block(T("Repositories"), table([(T("Repository"), ""), (T("Last build"), ""), ("PRs", "n"), ("Issues", "n x"), (T("Branches"), "n x"), (T("Serious alerts"), "n"), (T("Last commit"), "n")], ls) + "".join(repo_sheet(r) for r in rs), "l12", T("Organizations only. Click one to open its sheet"))
    prs = sorted(((p, r) for r in rs for p in r["prs"]), key=lambda x: -x[0]["t"])
    body += block(T("Open PRs"), table([("PR", ""), (T("Status"), ""), (T("Lines"), "n"), (T("Opened"), "n"), (T("Updated"), "n")], [pr_row(p, r) for p, r in prs]), "l8 scroll", ident="prs")
    cs = sorted(((c, r) for r in rs for c in r["commits"][:40]), key=lambda x: -x[0]["t"])[:30]
    body += block(T("Latest commits"), '<ol class="feed">' + "".join(f'<li data-area="code"><time>{n.when(c["t"]).removeprefix(T("today "))}</time><i></i><div><p>{external(c["url"], c["title"])}</p><small>{T("{}, by {}", e(r["name"]), e(c["by"]))}</small></div></li>' for c, r in cs) + "</ol>", "l4 scroll follow")

    def tall(w):
        days, vs = commit_days(rs, w)
        return skyline(vs, [f"{n.short_date(d)}, {n.plural(v, 'commit', 'commits')}" for d, v in zip(days, vs)], f"<b>{n.thousands(sum(vs))}</b> commits {within(w)}")
    side = by_period("c-days", CODE_PERIODS, tall) if any(gh.log(r) for r in rs) else ""
    return screen("code", f'<div class="grid">{body}</div>', headline, " ".join(ap), side)


# ── SEO ─────────────────────────────────────────────────────────
CONNECT = {"google": (T("Google Search Console and Analytics"), T("One Google service account covers both."), "panel connect google path/to/key.json"),
         "bing": ("Bing Webmaster Tools", T("Create a key in Settings, API access."), "panel connect bing"), "bing-access": ("Bing Webmaster Tools", T("This site is not verified in that Bing account."), None),
         "gsc-access": ("Search Console", T("The service account has no access to this site. Add its e-mail in Settings, Users and permissions."), None),
         "ga4-access": ("Analytics", T("No property for this domain is shared with the service account. Add its e-mail in Admin, Access management."), None),
         "raptive": ("Raptive", T("Create a token in Account Settings, Raptive Creator API."), "panel connect raptive"), "mcp": (T("Scheduled posts"), T("Create a token in the site's admin area."), "panel connect mcp {id}")}
SOURCE_NAMES = {"posts": T("Site feed"), "schedule": T("Site schedule"), "gsc": "Search Console", "recent": T("Search Console (partial)"), "ga4": "Analytics", "raptive": "Raptive", "pages": T("Titles of the posts"), "bing": "Bing", "index": T("Indexing"), "audit": T("Site audit")}
DEVICES = {"MOBILE": T("Phone"), "DESKTOP": T("Computer"), "TABLET": "Tablet", "mobile": T("Phone"), "desktop": T("Computer"), "tablet": "Tablet", "smart tv": "TV", "Mobile": T("Phone"), "Desktop": T("Computer"), "Tablet": "Tablet"}
TRAFFIC = {"direct": T("Direct"), "google search": "Google", "other": T("Others"), "google discover": "Google Discover", "facebook": "Facebook", "pinterest": "Pinterest", "unknown": T("Unidentified")}


def by_window(f):
    return "".join(f'<div data-se="days={d}">{f(d)}</div>' for d in seo.WINDOWS)


def seo_list(ls, vz):
    """[(name, url or None, number as HTML, detail)]"""
    if not ls:
        return empty(vz)
    return '<ul class="ls">' + "".join(f'<li><span class="name">{external(u, t) if u else e(t)}</span><b>{v}</b><small>{d}</small></li>' for t, u, v, d in ls) + "</ul>"


def month_race(r):
    """Revenue added up day by day: this month against the last one."""
    day = date.fromisoformat(r["end"])
    (first, _), (before, _) = n.span("mtd", day)
    size = (first - before).days
    add = lambda v: [round(sum(v[:i + 1]), 2) for i in range(len(v))]
    now, last = add(r["g"][-day.day:]), add(r["g"][len(r["g"]) - day.day - size:len(r["g"]) - day.day])
    q = max(size, ((first + timedelta(31)).replace(day=1) - first).days)
    sr = [{"n": T("This month"), "c": "var(--c)", "v": now + [None] * (q - len(now))}, {"n": T("Last month"), "c": "var(--text3)", "v": last + [None] * (q - len(last)), "tr": 1}]
    return legend(sr) + chart("area", sr, [str(i + 1) for i in range(q)], "usd", T("Revenue added up over the month"), 260)


def people_and_bots(a, w):
    end = date.fromisoformat(a["end"])
    tot, ppl = (n.cut(a[k], w, end) for k in ("tot", "ppl"))
    bots = [x - y for x, y in zip(tot, ppl)]
    sr = [{"n": T("People"), "c": "var(--c)", "v": ppl}, {"n": T("Look like bots"), "c": "var(--text3)", "v": bots}]
    x, y = sum(ppl), sum(bots)
    kp = (f'<div class="kp"><div><b>{n.thousands(x)}</b><span>{T("visits by people")} {delta(x, seo.total(a["ppl"], w, a["end"], 1))}</span></div><div><b>{n.thousands(y)}</b><span>{T("look like bots")}{f", {T("{:.0f}% of all", 100 * y / (x + y))}" if y else ""}</span></div></div>')
    return kp + legend(sr) + chart("bars", sr, [n.short_date(end - timedelta(len(ppl) - 1 - i)) for i in range(len(ppl))], "int", T("Visits per day, people and bots"), 230)


def bing_blocks(s, x, r):
    """What Bing brings. Without a key there is still what its visitors earn, next to Google's."""
    b, out = x.get("d"), ""
    if b:
        side = lambda w: "".join(f"<div><b>{v}</b><span>{t} {dl}</span></div>" for t, v, dl in (
            (T("clicks"), n.thousands(seo.total(b["c"], w, b["end"])), delta(seo.total(b["c"], w, b["end"]), seo.total(b["c"], w, b["end"], 1))),
            (T("impressions"), n.compact(seo.total(b["i"], w, b["end"])), delta(seo.total(b["i"], w, b["end"]), seo.total(b["i"], w, b["end"], 1)))))
        drawn = chart("area", [{"n": T("Bing clicks"), "c": "var(--c)", "v": b["c"]}], [], "int", T("{} per day", T("Bing clicks")), 220, cmp=1, days=1, u=b["end"])
        out += block("Bing", by_window(lambda w: f'<div class="kp">{side(w)}{bing_earns(r, w)}</div>') + drawn, "l12", T("Clicks on Bing and Copilot, up to {}", n.short_date(date.fromisoformat(b["end"]))), ident=f"bing-{s['id']}")
        ls = lambda name, f: by_window(lambda w: seo_list([(*f(k), n.thousands(c), f'{T("{} impressions, position {}", n.thousands(i), n.thousands(pos, 1)) if pos else T("{} impressions", n.thousands(i))} {delta(c, was)}') for k, c, was, i, pos in b["f"][w].get(name, [])[:8]], T("Nothing relevant in this period.")))
        weeks = T("Bing adds these up by whole weeks")
        out += block(T("Top searches on Bing"), ls("queries", lambda k: (k, None)), "l6", weeks) + block(T("Top pages on Bing"), ls("pgs", lambda k: (url_path(k), k if "://" in k else None)), "l6", weeks)
    elif x.get("missing") in ("bing", "bing-access") and r and any(bing_earns(r, w) for w in seo.WINDOWS):
        t, detail, cmd = CONNECT[x["missing"]]
        out += block("Bing", by_window(lambda w: f'<div class="kp">{bing_earns(r, w) or empty(T("No revenue in this period."))}</div>') + f'<p class="line">{T("To see searches, clicks and positions on Bing, connect Bing Webmaster Tools.")} {detail}</p>' + (f"<p><code>{cmd}</code></p>" if cmd else ""),
                     "l12", T("What Bing visitors earn, next to Google's"), ident=f"bing-{s['id']}")
    return out


def bing_earns(r, w):
    by = {k.lower(): (usd, rpm) for k, usd, rpm, _ in ((r or {}).get("f", {}).get(w) or {}).get("traffic", [])}
    return "".join(f'<div><b>{n.usd(by[k][0])}</b><span>{T("{} revenue, RPM {}", name, n.usd(by[k][1]))}</span></div>' for k, name in (("bing", "Bing"), ("google search", "Google")) if k in by) if "bing" in by else ""


def post_blocks(s, r, p):
    """What each post earned, and what that says about age and topic."""
    sid, base, end = s["id"], f"https://{s['domain']}", date.fromisoformat(r["end"])
    now, known = time.time(), seo.details.get(sid, {})
    remaining = len({x[0] for f in r["f"].values() for x in f.get("pgs", [])} - set(known))

    def rows(w, keep):
        out = []
        for x in [x for x in seo.earners(sid, w) if keep(x)][:25]:
            out.append([external(base + x["path"], x["title"] or url_path(x["path"])) + (f'<small>{e(x["topic"])}</small>' if x["topic"] else ""), (time_ago(x["t"]) if now - x["t"] < 60 * 86400 else n.short_date(date.fromtimestamp(x["t"]), True)) if x["t"] else "", n.thousands(x["views"]), n.usd(1000 * x["usd"] / x["views"]) if x["views"] else "", n.usd(x["usd"])])
        return table([(T("Post"), ""), (T("Published"), "n"), (T("Views"), "n"), ("RPM", "n"), (T("Earned"), "n")], out, empty=T("No revenue in this period."))
    groups = (("all", T("All"), lambda x: True), ("new", T("Up to 90 days"), lambda x: x["t"] and now - x["t"] < 90 * 86400), ("old", T("Over a year"), lambda x: x["t"] and now - x["t"] > 365 * 86400))
    pending_ = f'<p class="detail">{T("Reading dates and topics from the site: {} pages to go.", n.thousands(remaining))}</p>' if remaining else ""
    out = block(T("What each post earned"), pending_ + "".join(f'<div data-se="posts={k}">{by_window(lambda w: rows(w, keep))}</div>' for k, _, keep in groups), "l8 gold scroll", T("The 25 best of each group, in the chosen period"), choices("posts", [(k, t) for k, t, _ in groups], T("Age of the post")), f"posts-{sid}")

    def by_age(w):
        sums = [[0, 0] for _ in seo.AGES]
        for x in seo.earners(sid, w):
            if x["t"]:
                y = sums[seo.age(x["t"], end)]
                y[0] += x["usd"]
                y[1] += 1
        if not any(q for _, q in sums):
            return empty(T("No revenue in this period."))
        unread = sum(x["usd"] for x in seo.earners(sid, w) if x["t"] is None)
        return bars([(L(name), usd, T("{}, {} each", n.plural(q, "post", "posts"), n.usd(usd / q)) if q else "") for (_, name), (usd, q) in zip(seo.AGES, sums)], n.usd) + (f'<p class="line">{T("{} come from posts whose date has not been read yet.", f"<strong>{n.usd(unread)}</strong>")}</p>' if unread >= .01 else "")

    def fresh(w):
        """Is it worth writing? What was published inside the period, and what it already earned."""
        (first, _), _ = n.span(w, end)
        es = [x for x in seo.earners(sid, w) if x["t"] and date.fromtimestamp(x["t"]) >= first]
        usd, every = sum(x["usd"] for x in es), seo.total(r["g"], w, r["end"])
        made = sum(n.cut(p["days"], "28" if w == "90" else w, date.today())) if p and p.get("days") and w != "90" else 0
        if not es or not every:
            return ""
        return f'<p class="line">{T("Posts published in this period earned {}, {:.0f}% of the total.", f"<strong>{n.usd(usd)}</strong>", 100 * usd / every)}{f" {T("{} of the {} published already earn something.", len(es), n.thousands(made))}" if made >= len(es) and not remaining else ""}</p>'
    out += block(T("New or old posts"), by_window(lambda w: by_age(w) + fresh(w)), "l4 gold", T("Revenue by how long ago the post went up"))

    def by_topic(w):
        sums = {}
        for x in seo.earners(sid, w):
            if x["topic"]:
                y = sums.setdefault(x["topic"], [0, 0, 0])
                y[0] += x["usd"]
                y[1] += 1
                y[2] += x["views"]
        ls = sorted(sums.items(), key=lambda z: -z[1][0])[:14]
        tp = max((usd for _, (usd, _, _) in ls), default=0) or 1
        return table([(T("Topic"), ""), (T("Posts that earned"), "n"), (T("Views"), "n"), ("RPM", "n"), (T("Per post"), "n"), (T("Earned"), "n")],
                     [[f'{e(k)}<i class="share" style="--v:{usd / tp:.3f}"></i>', str(q), n.thousands(views), n.usd(1000 * usd / views) if views else "", n.usd(usd / q), n.usd(usd)] for k, (usd, q, views) in ls], empty=T("No revenue in this period."))
    return out + block(T("Topics that pay"), by_window(by_topic), "l12 gold", T("By the section of the site each post is in. Per post tells what is worth writing more of"))


seo_parts = {}  # site -> parts with content, for the search


def site_panel(s):
    f, sid = seo.data.get(s["id"], {}), s["id"]
    g, a, r, rc, p, ag_, au = (seo.d(sid, k) for k in ("gsc", "ga4", "raptive", "recent", "posts", "schedule", "audit"))
    v = seo.live.get(sid)
    base = f"https://{s['domain']}"
    kp, figs, metrics = "", "", []

    def metric(k, label, vals, fmt, txt, end, inv=False, average=False, weight=None):
        """An indicator with its value in the three windows and the chart it opens."""
        def val(d, skip=0):
            if not average:
                return seo.total(vals, d, end, skip)
            x, w = (n.cut(v_, d, date.fromisoformat(end), skip) for v_ in (vals, weight))  # weighted average (CTR and position)
            return sum(i * j for i, j in zip(x, w)) / sum(w) if sum(w) else 0
        def changed(d):
            x, y = val(d), val(d, 1)
            if k != "pos" or not x or not y:
                return delta(x, y, inv)
            return f'<span class="delta">{T("{}steady", ic("equal"))}</span>' if abs(x - y) < .05 else f'<span class="delta {"good" if x < y else "bad"}">{ic("up" if x < y else "down")}{T("improved") if x < y else T("got worse")} {n.thousands(abs(x - y), 1)}</span>'
        vs = "".join(f'<span data-se="days={d}"><b>{txt(val(d))}</b>{changed(d)}</span>' for d in seo.WINDOWS)
        metrics.append(k)
        nonlocal kp, figs
        kp += f'<button type="button" data-v="{k}"><em>{label}</em>{vs}</button>'
        figs += f'<div data-se="metric={k}">{chart("area", [{"n": label, "c": "var(--c)", "v": vals}], [], fmt, T("{} per day", label), 300, cmp=1, inv=int(inv), days=1, u=end)}</div>'
    if g:
        metric("clicks", T("Google clicks"), g["c"], "int", n.thousands, g["end"])
        metric("impr", T("Impressions"), g["i"], "int", n.compact, g["end"])
        metric("ctr", "CTR", [round(100 * c / i, 2) if i else 0 for c, i in zip(g["c"], g["i"])], "pct", lambda x: f"{n.thousands(x, 1)}%", g["end"], average=True, weight=g["i"])
        metric("pos", T("Average position"), g["p"], "pos", lambda x: n.thousands(x, 1), g["end"], inv=True, average=True, weight=g["i"])
    if a:
        metric("org", T("Organic visits"), a["org"], "int", n.thousands, a["end"])
        metric("ppl", T("Visits by people"), a["ppl"], "int", n.thousands, a["end"])
    if r:
        metric("recurrence", T("Revenue"), r["g"], "usd", n.usd, r["end"])
        metric("rpm", T("Page RPM"), [round(1000 * x / y, 2) if y else 0 for x, y in zip(r["g"], r["pv"])], "usd", n.usd, r["end"], average=True, weight=r["pv"])
    body, P = "", collections.OrderedDict((k, "") for k in ("search", "publishing", "revenue", "audience", "health"))
    if kp:
        body += f'<section class="b l12 chart-box"><div class="kpis" data-op="metric" role="group" aria-label="{T("Chart metric")}">{kp}</div>{figs}<p class="detail note-lg">{T("Solid line: selected period. Dashed: the previous period of the same length; for this month, the same days of last month.")}</p></section>'
    # today against yesterday, for what has enough movement to draw
    hourly = [(k, label, now_, before) for k, label, points, settling in (("ppl", T("People"), (a or {}).get("hours", []), 2), ("clicks", T("Google clicks"), (rc or {}).get("hours", []), 1),
                                                                         ("impr", T("Impressions"), [(x[0], x[2]) for x in (rc or {}).get("hours", [])], 1))
              for now_, before in [seo.hour_by_hour(points, settling)] if sum(now_) + sum(before) >= 20]
    if v:
        tp = max(v["min"]) or 1
        ms = "".join(f'<i style="--v:{x / tp:.2f}" data-d="{T("{} min ago, {}", 29 - i, n.plural(x, T("person"), T("people")))}"></i>' for i, x in enumerate(v["min"]))
        pg = seo_list([(t.split(" - ")[0].split(" | ")[0] or T("no title"), None, str(q), "") for t, q in v["pgs"][:7]], T("Nobody on the site right now."))
        body += block(T("Live"), f'<div class="giant"><b data-rt="{e(sid)}">{v["n"]}</b><span>{T("{} in the last half hour", T("person") if v["n"] == 1 else T("people"))}</span></div><div class="minutes" data-rtm="{e(sid)}" role="img" aria-label="{T("Visitors per minute")}">{ms}</div>{bots_line(v["bots"]) if v.get("bots") else ""}{pg}', "l4 full" if hourly else "l12 full wide")
    if hourly:
        def day(label, now_, before):
            sr = [{"n": T("Today"), "c": "var(--c)", "v": now_ + [None] * (24 - len(now_))}, {"n": T("Yesterday"), "c": "var(--text3)", "v": before, "tr": 1}]
            said = f'<div class="kp"><div><b>{n.thousands(sum(now_))}</b><span>{T("today until {}h", len(now_))} {delta(sum(now_), sum(before[:len(now_)]), label=T(" vs yesterday at this time")) if len(now_) > 2 else ""}</span></div><div><b>{n.thousands(sum(before))}</b><span>{T("in the whole of yesterday")}</span></div></div>'
            return said + legend(sr) + chart("area", sr, [f"{i}h" for i in range(24)], "int", T("{}, hour by hour", label), 330)
        body += block(T("Today, hour by hour"), "".join(f'<div data-se="hour={k}">{day(*x)}</div>' for k, *x in hourly), "l8" if v else "l12", T("Google and Analytics take a few hours to settle the latest numbers"),
                      choices("hour", [(k, label) for k, label, *_ in hourly], T("What to count")))
    # what works and what does not
    if g:
        F = lambda d: g["f"].get(d) or collections.defaultdict(list)
        nm = lambda x: url_path(x)
        mv = lambda x, s_: (f'<span class="{"good" if s_ > 0 else "bad"}">{"+" if s_ > 0 else "−"}{n.thousands(abs(x[0]))}</span>')
        page = lambda ch, sg: by_window(lambda d: seo_list([(nm(x[3]), x[3], mv(x, sg), T("{} to {} clicks, position {}", n.thousands(x[2]), n.thousands(x[1]), n.thousands(x[4], 1)) if x[4] else T("{} to {} clicks", n.thousands(x[2]), n.thousands(x[1]))) for x in F(d)[ch][:8]], T("Nothing relevant in this period.")))
        bus = lambda ch, sg: by_window(lambda d: seo_list([(x[3], None, mv(x, sg), T("{} to {} clicks", n.thousands(x[2]), n.thousands(x[1])) + (T(", position {}", n.thousands(x[4], 1)) if x[4] else T(", gone from the results"))) for x in F(d)[ch][:8]], T("Nothing relevant in this period.")))
        two = lambda p_, b_: f'<div data-se="by=page">{p_}</div><div data-se="by=query">{b_}</div>'
        op = choices("by", [("page", T("Pages")), ("query", T("Searches"))], T("View by"))
        P["search"] += block(T("Working"), two(page("up", 1), bus("queries_up", 1)), "l6 good", T("What gained the most clicks"), op)
        P["search"] += block(T("Not working"), two(page("down", -1), bus("queries_down", -1)), "l6 poor", T("What lost the most clicks"), op)
        P["search"] += block(T("Almost at the top"), by_window(lambda d: seo_list([(x[0], None, T("#{}", n.thousands(x[3], 1)), T("{} impressions, {}", n.thousands(x[1]), n.plural(x[2], T('click'), T('clicks')))) for x in F(d)["near"][:8]], T("No search between positions 4 and 20."))), "l6", T("Searches between positions 4 and 20 with the most demand"))
        P["search"] += block(T("Seen but not clicked"), by_window(lambda d: seo_list([(nm(x[0]), x[0], f"{n.thousands(x[2], 2 if x[2] < .1 else 1)}%", T("position {}, {} impressions; about {} clicks below normal", n.thousands(x[3], 1), n.thousands(x[1]), n.thousands(x[4]))) for x in F(d)["weak"][:8]], T("No page with a CTR far below expected."))), "l6", T("CTR under half of what is common for the position. Start with the title and description"))
    P["search"] += bing_blocks(s, f.get("bing") or {}, r)
    # publishing
    if p:
        z, nh = n.midnight(), 0
        dd = p["days"]
        calendar = ""
        posts_in = lambda w: n.cut(dd, "28" if w == "90" else w, date.today())  # the site map is read one month back

        def month_bars(w):
            vs = posts_in(w)
            tp = max(vs, default=0) or 1
            return ('<div class="minutes months">' + "".join(f'<i style="--v:{x / tp:.2f}" class="{"is-today" if i == len(vs) - 1 else ""}" data-d="{n.short_date(date.today() - timedelta(len(vs) - 1 - i))}, {n.plural(x, "post", "posts")}"></i>' for i, x in enumerate(vs)) + "</div>"
                    + (f'<div class="axis24"><span>{n.short_date(date.today() - timedelta(len(vs) - 1))}</span><span>{T("today")}</span></div>' if len(vs) > 1 else ""))
        if dd:
            calendar = by_window(month_bars) + (f'<p class="detail">{T("Reading the history: {} pages to go.", p["remaining"])}</p>' if p.get("remaining") else "")
        hj = [x for x in p["posts"] if x["t"] >= z]
        en = [x for x in (ag_ or {}).get("scheduled", []) if x["loc"].startswith("en")]
        head_html = f'<div class="kp"><div><b>{len(hj)}</b><span>{T("{} today", "post" if len(hj) == 1 else "posts")}</span></div><div><b>{len(p["translated"])}</b><span>{T("translations today")}</span></div>' + (f'<div><b>{len(en)}</b><span>{T("scheduled#2")}</span></div>' if ag_ else "") + ("".join(f'<div data-se="days={w}"><b>{sum(posts_in(w))}</b><span>{within("28" if w == "90" else w)}</span></div>' for w in seo.WINDOWS) if dd else "") + "</div>"
        ls = []
        for x in [x for x in p["posts"] if x["t"] > time.time() - 7 * 86400][:30]:
            i, k = seo.inspected.get(x["url"]), ((rc or {}).get("page") or {}).get(x["url"])
            ls.append([external(x["url"], x["title"]), n.when(x["t"]), badge("ok", T("indexed")) if i and i["ok"] else badge("warn", i["st"] or T("not on Google")) if i else f'<span class="detail">{T("to be checked")}</span>', n.thousands(k[0]) if k else "", n.thousands(k[1]) if k else "", n.thousands(k[2], 1) if k else ""])
        P["publishing"] += block(T("Publishing"), f'{head_html}{calendar}{table([(T("Post, last 7 days"), ""), (T("Published"), "n"), (T("On Google"), ""), (T("Clicks"), "n"), (T("Impressions"), "n"), (T("Position"), "n")], ls)}', "l8 scroll", ident=f"publishing-{sid}")
        lin = "".join(f'<li><time>{n.when(x["t"])}</time><div><strong>{e(x["title"])}</strong>{f"<small>{e(L(seo.LANGUAGES.get(x["loc"], x["loc"])))}</small>" if not x["loc"].startswith("en") else ""}</div></li>' for x in (ag_ or {}).get("scheduled", []))
        ras = "".join(f'<li><strong>{e(x["title"])}</strong><small>{T("{}, edited {}", e(L(seo.LANGUAGES.get(x["loc"], x["loc"]))), time_ago(x["t"]))}</small></li>' for x in (ag_ or {}).get("drafts", [])[:12])
        if ag_:
            P["publishing"] += block(T("Scheduled"), (f'<ol class="schedule">{lin}</ol>' if lin else empty(T("Nothing in the publishing queue."))) + (f'<h3>{T("Drafts with no date")}</h3><ul class="plain">{ras}</ul>' if ras else ""), "l4 scroll follow")
    # revenue
    if r:
        R = lambda d: r["f"].get(d) or {}
        P["revenue"] += block(T("The month so far"), month_race(r), "l12 gold", pace_text(r["g"], r["end"]))
        q = lambda ch, translated=lambda x: x: by_window(lambda d: bars([(e(translated(x[0])), x[1], f"RPM {n.usd(x[2])}" if x[2] else "") for x in R(d).get(ch, [])], n.usd))
        P["revenue"] += block(T("Revenue by source"), q("traffic", lambda x: TRAFFIC.get(x.lower(), x)), "l4 gold", T("Where the paying traffic came from"), ident=f"revenue-{sid}")
        P["revenue"] += block(T("By country"), q("country", country), "l4 gold")
        P["revenue"] += block(T("By device and ad"), q("devices", lambda x: DEVICES.get(x, x)) + f"<h3>{T("Ad formats")}</h3>" + q("ad_units"), "l4 gold")
        P["revenue"] += post_blocks(s, r, p)
    # audience
    if a:
        A = lambda d: a["f"].get(d) or collections.defaultdict(list)
        pair = lambda ch, translated=lambda x: x: by_window(lambda d: bars([(e(translated(x[0])), x[1], delta(x[1], x[2])) for x in A(d)[ch]], n.thousands, T("No visits in this period.")))
        P["audience"] += block(T("People and bots"), by_window(lambda w: people_and_bots(a, w)), "l12", T("Bots are visits from countries where almost nobody reads, scrolls or clicks: under 10% over 7 days"))
        P["audience"] += block(T("Where visits come from"), pair("channels", L), "l4")
        P["audience"] += block(T("AI assistants"), pair("ai") + f'<p class="detail">{T("Visits that arrived through links in AI answers.")}</p>', "l4")
        eng = lambda x: "" if len(x) < 4 else " · " + (badge("warn", T("{}% engaged", x[3])) if x[3] < 10 and x[1] >= 100 else T("{}% engaged", x[3]))
        P["audience"] += block(T("Countries"), by_window(lambda d: bars([(e(country(x[0])), x[1], delta(x[1], x[2]) + eng(x)) for x in A(d)["country"]], n.thousands, T("No visits in this period."))), "l4", T("Under 10% engaged visits usually means bots"))

        def overview(d):
            at, an = ((A(d)["totals"] or {}).get(k) or [0] * 5 for k in ("at", "an"))
            ls = ((T("Visitors, bots included"), n.thousands(at[1]), delta(at[1], an[1])), (T("Engagement"), f"{100 * at[2]:.0f}%", delta(at[2], an[2])), (T("Time per visit"), f"{at[3]:.0f} s", delta(at[3], an[3])), (T("Pages per visit"), n.thousands(at[4] / at[0], 2) if at[0] else "0", delta(at[4] / at[0] if at[0] else 0, an[4] / an[0] if an[0] else 0)))
            return '<div class="kp">' + "".join(f"<div><b>{x}</b><span>{t} {dl}</span></div>" for t, x, dl in ls) + "</div>"
        P["audience"] += block(T("How the audience behaves"), by_window(overview) + f"<h3>{T("Most viewed pages")}</h3>" + by_window(lambda d: seo_list([(url_path(x[0]), base + x[0], n.thousands(x[1]), T("{} {} s reading", delta(x[1], x[2]), x[3])) for x in A(d)["pgs"][:8]], T("No visits."))), "l8")
        P["audience"] += block(T("Devices"), pair("devices", lambda x: DEVICES.get(x, x)), "l4")
    if g:
        if len(F("90")["by_language"]) > 1:
            P["search"] += block(T("Search languages"), by_window(lambda d: bars([(e(L(seo.LANGUAGES.get(x[0], x[0]))), x[1], delta(x[1], x[2])) for x in F(d)["by_language"]], n.thousands)), "l4", T("Google clicks by site version"))
        P["search"] += block(T("Search countries"), by_window(lambda d: bars([(e(country(x[0])), x[1], f"{delta(x[1], x[2])} {n.compact(x[3])} impr.") for x in F(d)["country"]], n.thousands)), "l4", T("Google clicks#2"))
        P["search"] += block(T("Search devices"), by_window(lambda d: bars([(e(DEVICES.get(x[0], x[0])), x[1], f"{delta(x[1], x[2])} {n.compact(x[3])} impr.") for x in F(d)["devices"]], n.thousands)), "l4", T("Google clicks#2"))
    # health
    sa = langs = ""
    for m in (rc or {}).get("sitemaps", []):
        sa += f'<li>{badge("crit" if m["errors"] else "warn" if m["notices"] else "ok", T("{} URLs in the sitemap", n.thousands(m["urls"])))}<small>{e(m["url"].split("/")[-1])}, {T("{} errors", m["errors"]) if m["errors"] else T("{} warnings", m["notices"]) if m["notices"] else T("no errors")}{T(", read by Google {}", time_ago(m["read_at"])) if m["read_at"] else ""}</small></li>'
    if p:
        rec = [x for x in p["posts"] if time.time() - 7 * 86400 < x["t"] < time.time() - 1200 and x["url"] in seo.inspected]
        ok = sum(seo.inspected[x["url"]]["ok"] for x in rec)
        if rec:
            sa += f'<li>{badge("ok" if ok == len(rec) else "warn", T("{} of {} posts this week indexed", ok, len(rec)))}<small>{T("checked directly in Search Console")}</small></li>'
    if au:
        for t, q_, ex in au["problems"]:
            sa += f'<li>{badge("warn", f"{n.thousands(q_)}: {L(t).lower()}")}<small>{e("; ".join(ex[:3]))}</small></li>'
        langs = table([(T("Language#2"), ""), (T("Published#2"), "n"), (T("Not indexed"), "n")], [[e(L(seo.LANGUAGES.get(k, k))), n.thousands(q_), str(no or "")] for k, q_, no in au["loc"]])
    t1, people = (seo.total(a[k], "28", a["end"]) if a else 0 for k in ("tot", "ppl"))
    rob_p = 100 * (t1 - people) / t1 if t1 else 0
    if rob_p >= 5:
        ps = [country(x) for x in a["f"]["28"]["robots"]]
        sa += (f'<li>{badge("warn", T("{:.0f}% of visits look like bots", rob_p))}<small>{T("{} in 28 days, from {}, with under 10% engagement.", n.thousands(t1 - people), e(", ".join(ps[:-1]) + " " + T("and") + " " + ps[-1] if len(ps) > 1 else ps[0]))} '
               f'{T("Without them, {} visits {}", n.thousands(people), delta(people, seo.total(a["ppl"], "28", a["end"], 1)))}</small></li>')
    st = next((x for u, x in infra.sites.items() if seo.domain(u) == s["domain"]), None)
    if st and st.get("page"):
        sa += f'<li>{badge("crit", T("home page set to noindex")) if st["page"].get("noindex") else badge("ok", T("home page open to Google"))}<small>{T("{}HTML is {} KB", f"{T("responds in {},", response_text(st))} " if response_text(st) else "", n.thousands(st["page"].get("kb") or 0))}</small></li>'
    missing_list, notices = [], ""
    for name, x in f.items():
        k = x.get("missing")
        if k in CONNECT and k not in missing_list and not (s.get("auto") and k == "raptive") and not (k.startswith("bing") and 'id="bing-' in P["search"]):
            missing_list.append(k)
        if x.get("error"):
            notices += f'<li>{badge("warn", f"{SOURCE_NAMES[name]}: {L(x["error"])}")}<small>{T("showing the reading from ") + time_ago(x["ok"]) if x.get("ok") else T("no reading yet")}</small></li>'
    for k in missing_list:
        t, detail, cmd = CONNECT[k]
        notices += f'<li>{badge("off", T("{}: not connected yet", t))}<small>{detail}{f" <code>{e(cmd.format(id=sid))}</code>" if cmd else ""}</small></li>'
    if sa or notices:
        P["health"] += block(T("Technical health"), f'<ul class="health">{sa}{notices}</ul>', "l8") + (block(T("By language"), langs, "l4", T("Posts on the site, according to its own audit")) if langs else "")
    notice = sa.count('class="badge warn') + sa.count('class="badge crit') + notices.count('class="badge warn')
    by_label = lambda f_: "".join(f'<span data-se="days={w}">{f_(w)}</span>' for w in seo.WINDOWS)

    def visits(w):
        return f'{T("{} visits by people", n.compact(seo.total(a["ppl"], w, a["end"])))} {within(w)}'
    label = {"search": (T("Search"), T("what works and what does not")), "publishing": (T("Publishing"), T("{} today, {}", n.plural(len(hj), 'post', 'posts'), n.plural(len(en), T('scheduled'), T('scheduled#2'))) if p else ""),
           "revenue": (T("Revenue"), by_label(lambda w: f"{n.usd(seo.total(r['g'], w, r['end']))} {within(w)}") if r else ""), "audience": (T("Audience"), by_label(visits) if a else ""),
           "health": (T("Technical health"), n.plural(notice, T("point to check"), T("points to check")) if notice else T("all good"))}
    seo_parts[sid] = [(k, label[k][0]) for k, x in P.items() if x]
    tabs = "".join(f'<button type="button" data-v="{k}"><em>{label[k][0]}</em><span>{label[k][1]}</span></button>' for k, x in P.items() if x)
    return (f'<div class="grid">{body}{f"<div class=parts data-op=part role=group aria-label='{T("Sections")}'>{tabs}</div>" if tabs else ""}</div>'
            + "".join(f'<div class="grid" data-se="part={k}">{x}</div>' for k, x in P.items() if x))


def page_seo():
    ss = seo.sites()
    if not ss:
        return screen("seo", "", T("No site connected"), f"{T("Add one with")} <code>panel seo example.com Name</code>.")
    fr, cont, hz = "", "", ""
    for s in ss:
        g, a = seo.d(s["id"], "gsc"), seo.d(s["id"], "ga4")
        for d in seo.WINDOWS:
            v, end = (g["c"], g["end"]) if g else (a["org"], a["end"]) if a else (None, "")
            t, ap = e(s["name"]), ""
            if v:
                x, y = seo.total(v, d, end), seo.total(v, d, end, 1)
                p = 100 * (x - y) / y if y else 0
                q = T("Search clicks") if g else T("Organic visits")
                t = f"{q} <b>{T("steady")}</b>" if abs(p) < 1 or not y else f"{q} {T('rose') if p > 0 else T('fell')} <b>{abs(p):.0f}%</b>"
                ap = (T("{}: {} this month up to {}, against {} on the same days of last month.", e(s['name']), n.thousands(x), n.short_date(date.fromisoformat(end)), n.thousands(y)) if d == "mtd"
                      else T("{}: {} in {} days, against {} in the previous {}.", e(s['name']), n.thousands(x), d, n.thousands(y), d))
                if g:
                    m = lambda pl: (lambda ps, i: sum(z * w for z, w in zip(ps, i)) / sum(i) if sum(i) else 0)(*(n.cut(g[k], d, date.fromisoformat(end), pl) for k in ("p", "i")))
                    p1, p0 = m(0), m(1)
                    if abs(p1 - p0) >= .2 and p0:
                        ap += f" {T("The average position {} from {} to {}.", T('improved') if p1 < p0 else T('got worse'), n.thousands(p0, 1), n.thousands(p1, 1))}"
            fr += f'<div data-se="site={s["id"]}"><div data-se="days={d}"><h1>{pill(t)}</h1><p>{ap}</p></div></div>'
        cont += f'<div data-zone data-se="site={s["id"]}">{site_panel(s)}</div>'
        if g and sum(g["c"][-90:]):
            vs, f1 = g["c"][-90:], date.fromisoformat(g["end"])
            hz += f'<div data-se="site={s["id"]}">{skyline(vs, [f"{n.short_date(f1 - timedelta(len(vs) - 1 - i))}, {n.plural(v, T("click"), T("clicks"))}" for i, v in enumerate(vs)], f"<b>{n.compact(sum(vs))}</b> {T("clicks in 90 days")}")}</div>'
    side = choices("site", [(s["id"], s["name"]) for s in ss], "Site") + periods("days", seo.WINDOWS, "28")
    return f'<div class="screen" data-area="seo"><header class="hero"><div class="speech">{fr}</div>{f"<div class=side>{hz}</div>" if hz else ""}</header><div class="cmd">{side}</div>{cont}</div>'


# ── projects ────────────────────────────────────────────────────
UNITS = {"gdd": T("documents"), "adr": T("decisions"), "asset": T("assets"), "story": T("stories"), "criterion": T("criteria"), "task": T("tasks"), "issue": T("issues")}
STORY = {"done": T("done#2"), "doing": T("in progress"), "ready": T("to do"), "blocked": T("blocked#2")}
BOAT = ('<svg viewBox="0 0 22 17" shape-rendering="crispEdges" aria-hidden="true"><path fill="var(--boat, #ff6b57)" d="M1 9h20v2h-1v2h-1v2H4v-2H3v-2H1z"/><path fill="#fff4dc" d="M5 5h10v4H5zM2 9h19v1H2z"/><path fill="#17324a" d="M6 6h2v2H6zM9 6h2v2H9zM12 6h2v2h-2zM16 2h2v7h-2z"/>'
        '<path fill="#ffc53d" d="M16 3h2v2h-2z"/><path fill="#fff4dc" opacity=".55" d="M18 0h2v1h-2zM20 1h2v1h-2z"/></svg>')


def pct(v):
    return f"{n.thousands(v, 0 if v == int(v) else 1)}%"


def split_label(t):
    """'Design (approved documents)' -> name and detail."""
    m = re.fullmatch(r"(.+?)\s*\((.+)\)", t)
    return (m[1], m[2]) if m else (t, "")


def inline(t):
    """The little markdown a changelog item uses: code, bold and links (only their text)."""
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", e(t))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", re.sub(r"`([^`]+)`", r"<code>\1</code>", t))


def art(x, alt="", cls="", lazy=True):
    return f'<img class="{cls}" src="{e(x["url"])}" alt="{e(alt)}"{f" width={x["w"]} height={x["h"]}" if x["w"] else ""}{" loading=lazy" if lazy else ""} decoding="async">'


def crisp(x):
    """Small pictures are taken as pixel art: enlarged with hard edges."""
    return "crisp" if 0 < x["w"] <= 1400 else ""


def scenery(p):
    """The cover: by day or by night, as outside."""
    x = (p.get("cover_night") if not 6 <= datetime.now().hour < 18 else None) or p.get("cover")
    if not x:
        return ""
    return f'<div class="scenery" aria-hidden="true">{art(x, cls=crisp(x), lazy=False)}</div>'


def route(p):
    """Every stage up to the target: (name, milestone or None)."""
    b, ms, names = p["entries"][0]["progress"], p["milestones"], p["names"]
    out = [(m["name"], m) for m in ms] + [(x, None) for x in names]
    out += [("", None)] * (b["phases"] - len(out))
    if b["target"] and out and not out[-1][0]:
        out[-1] = (b["target"], None)
    return [(name or T("Stage {}", i + 1), m) for i, (name, m) in enumerate(out)]


def met(m):
    return sum(c[0] for c in m["criteria"])


def current_stage(p):
    """Position in the route of the milestone being worked on."""
    r, now = route(p), p["entries"][0]["progress"]["milestone"]
    return next((i for i, (_, m) in enumerate(r) if m and m["id"] == now), next((i for i, (_, m) in enumerate(r) if not m or met(m) < len(m["criteria"])), len(r) - 1))


def code_line(b):
    """How much of the code is ready, always said next to the total."""
    a = next((a for a in b["areas"] if a["id"] == "code"), None)
    return T("Code: {}, {} of {} {}.", pct(a["percent"]), n.thousands(a["done"]), n.thousands(a["total"]), UNITS.get(a["unit"], a["unit"])) if a else ""


def moved(p):
    """Change since the previous measured entry."""
    h = p["history"]
    v = round(h[-1][1] - h[-2][1], 1) if len(h) > 1 else None
    return "" if v is None else f'<span class="step">{ic("up" if v > 0 else "down" if v < 0 else "equal")}{T("{} points", n.thousands(abs(v), 1)) if v else T("no change")}</span>'


def decks(b):
    """One deck per area: height is its weight, the filled length is what is ready. The filled surface is the total."""
    li = ""
    for a in b["areas"]:
        name, detail = split_label(a["label"])
        count = T("{} of {} {}", n.thousands(a["done"]), n.thousands(a["total"]), UNITS.get(a["unit"], e(a["unit"]))) if a["total"] else ""
        points = a["weight"] * a["percent"] / 100
        li += (f'<li style="--w:{a["weight"]:g};--p:{a["percent"]:g}" data-d="{e(name)}{chr(10)}{e(first_up(detail))}{chr(10) if detail else ""}{T("Worth {} of 100 points, {} earned", f"{a["weight"]:g}", n.thousands(points, 1))}">'
               f'<div class="deck-name"><strong>{e(name)}</strong><small>{count}</small></div><div class="hold"><i class="liquid"></i></div><b>{pct(a["percent"])}</b></li>')
    return f'<ul class="decks">{li}</ul>'


def voyage(p):
    """The route to the target as a nautical chart. The boat only moves with criteria met."""
    r, at = route(p), current_stage(p)
    k = len(r)
    xs, ys = [100 * (i + 1.05) / (k + .85) for i in range(k)], [66 if i % 2 else 30 for i in range(k)]
    X, Y = [0, *xs], [62, *ys]
    curve = lambda i: f"C{(X[i] + X[i + 1]) / 2:.2f} {Y[i]} {(X[i] + X[i + 1]) / 2:.2f} {Y[i + 1]} {X[i + 1]:.2f} {Y[i + 1]}"
    line = f"M{X[0]} {Y[0]}" + "".join(curve(i) for i in range(k))
    behind = f"M{X[0]} {Y[0]}" + "".join(curve(i) for i in range(at))
    m = r[at][1]
    f = met(m) / len(m["criteria"]) if m and m["criteria"] else 0
    f = .24 + .2 * f  # always at sea, clear of the two stops
    q, mid = 1 - f, (X[at] + X[at + 1]) / 2
    bx = q ** 3 * X[at] + 3 * q * q * f * mid + 3 * q * f * f * mid + f ** 3 * X[at + 1]
    by = (q ** 3 + 3 * q * q * f) * Y[at] + (3 * q * f * f + f ** 3) * Y[at + 1]
    ports = ""
    for i, (name, m) in enumerate(r):
        full = m and m["criteria"] and met(m) == len(m["criteria"])
        st = "done" if full else "now" if i == at else "ahead" if m else "far"
        small = T("{} of {} criteria", met(m), len(m["criteria"])) if m else T("not detailed yet")
        label = sheet(f"milestone-{p['id']}-{m['id']}", name) if m else f"<span>{e(name)}</span>"
        ports += f'<li class="{st}" style="--x:{xs[i]:.2f};--y:{ys[i]}"><i>{ic("ok") if full else i + 1}</i><div>{label}<small>{small}</small></div>{f'<div class="here">{BOAT}</div>' if st == "now" else ""}</li>'
    return (f'<div class="chart" style="--k:{k}"><svg class="course" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="{line}"/><path class="sailed" d="{behind}"/></svg>'
            f'<div class="boat" style="--x:{bx:.2f};--y:{by:.1f}">{BOAT}</div><ol>{ports}</ol></div>')


def milestone_sheet(p, m, i):
    k = met(m)
    li = "".join(f'<li class="{"yes" if ok else "no"}">{ic("ok" if ok else "off")}<span>{e(t)}</span></li>' for ok, t in m["criteria"])
    return sheet_template(f"milestone-{p['id']}-{m['id']}", m["name"], T("Stage {} of {}, {} of {} criteria", i + 1, len(route(p)), k, len(m["criteria"])),
                          (f'<p class="goal">{e(m["goal"])}</p>' if m["goal"] else "") + f'<h3>{T("To close this stage")}</h3><ul class="criteria">{li}</ul>', "projects")


def story_sheet(p, g):
    items = sorted(g["items"], key=lambda i: list(STORY).index(i[0]))
    rows = "".join(f'<li><i class="{st}"></i><span>{e(t)}</span>{"" if st == "ready" else f"<small>{STORY[st]}</small>"}</li>' for st, t in items)
    return sheet_template(f"stories-{p['id']}-{g['id']}", g["name"], T("{} of {} {}", sum(i[0] == "done" for i in items), len(items), T("stories")), (f'<p class="goal">{e(g["about"])}</p>' if g["about"] != g["name"] else "") + f'<ul class="story-list">{rows}</ul>', "projects")


def story_field(p):
    """Every story is one dot, grouped by the part of the game it builds."""
    groups, sheets, tot = "", "", collections.Counter(i[0] for g in p["stories"] for i in g["items"])
    order = list(STORY)
    for g in sorted(p["stories"], key=lambda g: (-sum(i[0] == "done" for i in g["items"]) / len(g["items"]), -sum(i[0] == "doing" for i in g["items"]), -len(g["items"]))):
        items = sorted(g["items"], key=lambda i: order.index(i[0]))
        k = sum(i[0] == "done" for i in items)
        ident = f"stories-{p['id']}-{g['id']}"
        dots = "".join(f'<i class="{st}" data-d="{e(t)}{chr(10)}{STORY[st]}"></i>' for st, t in items)
        groups += f'<li><div>{sheet(ident, g["name"])}<b>{k}<small>/{len(items)}</small></b></div><div class="dots" role="img" aria-label="{T("{} of {} {}", k, len(items), T("stories"))}">{dots}</div></li>'
        sheets += story_sheet(p, g)
    key = "".join(f'<span><i class="{s}"></i>{n.thousands(tot[s])} {t}</span>' for s, t in STORY.items())
    return block(T("{} stories to build", n.thousands(sum(tot.values()))) if tot["done"] < sum(tot.values()) else T("Every story built"), f'<p class="dot-key">{key}</p><ul class="field">{groups}</ul>{sheets}', "l12", T("One dot per story. It lights up when the story is done"))


def story_list(p):
    """Before the first story starts, a field of equal dots says nothing: only the parts and their size."""
    groups = sorted(p["stories"], key=lambda g: -len(g["items"]))
    li = "".join(f'<li>{sheet(f"stories-{p["id"]}-{g["id"]}", g["name"])} <b>{len(g["items"])}</b></li>' for g in groups)
    tot = sum(len(g["items"]) for g in groups)
    return block(T("{} stories to build", n.thousands(tot)), f'<ul class="parts-list">{li}</ul>{"".join(story_sheet(p, g) for g in groups)}', "l12", T("None has started. Each one becomes a dot here when the first one moves"))


def next_stop(p, r, at):
    """What is missing to reach the next stop of the route."""
    name, m = r[at]
    if not m or not m["criteria"]:
        return ""
    k, tot = met(m), len(m["criteria"])
    li = "".join(f'<li class="{"yes" if ok else "no"}">{ic("ok" if ok else "off")}<span>{e(t)}</span></li>' for ok, t in m["criteria"])
    return block(T("To reach {}", e(name)), (f'<p class="goal">{e(m["goal"])}</p>' if m["goal"] else "") + f'<ul class="criteria two">{li}</ul>', "l12 stop", T("{} of {} criteria", k, tot))


def ship_log(p):
    out = ""
    for i, x in enumerate(p["entries"][:30]):
        d = date.fromisoformat(x["date"])
        b = x["progress"]
        body = "".join((f"<h4>{e(h)}</h4>" if h else "") + "<ul>" + "".join(f"<li>{inline(t)}</li>" for t in items) + "</ul>" for h, items in x["sections"])
        out += f'<li><header><h3>{long_day(d)}{f" {d.year}" if d.year != date.today().year else ""}</h3>{f"<b>{pct(b["percent"])}</b>" if b else ""}</header>{body}</li>'
    h = p["history"][-40:]
    graph = chart("area", [{"n": T("Ready"), "c": "var(--c)", "v": [v for _, v in h]}], [n.short_date(date.fromisoformat(d)) for d, _ in h], "pct", T("Progress at each entry"), 170) if len(h) > 1 else ""
    return block(T("Changelog"), f'<div>{graph}<ol class="log">{out}</ol></div>', "l5 scroll follow", T("What changed, in the project's own words"))


def gallery(p):
    if not p.get("gallery"):
        return ""
    li, sheets = "", ""
    for i, x in enumerate(p["gallery"]):
        name, ident = first_up(re.sub(r"[_-]+", " ", re.sub(r"[_-](?:x\d+|\d+x|L\d)$", "", x["name"]))), f"art-{p['id']}-{i + 1}"
        li += f'<li><a href="#{ident}" aria-label="{e(name)}">{art(x, cls=crisp(x))}<span>{e(name)}</span></a></li>'
        sheets += sheet_template(ident, name, f"{x['w']} × {x['h']} px" if x["w"] else "", f'<a class="picture" href="{e(x["url"])}" target="_blank" rel="noreferrer">{art(x, name, crisp(x))}</a><p class="detail mono">{e(x["path"])}</p>', "projects")
    return block(T("Artwork"), f'<ul class="film">{li}</ul>{sheets}', "l12", T("Straight from the project folder. Click a picture to see it whole"))


def project_view(p, menu):
    if not p.get("entries"):
        return f'<header class="hero"><div class="speech"><h1>{e(p["name"])}</h1><p>{e(L(p["error"])) + "." if p.get("error") else T("The first reading takes a few seconds.")}</p></div>{menu}</header>'
    b, r, at = p["entries"][0]["progress"], route(p), current_stage(p)
    back = scenery(p)
    lead = " ".join(filter(None, [T("Next stop: {}.", e(r[at][0])) if r else "", code_line(b)]))
    tag = " · ".join(filter(None, [e(L(b["stage"])), T("changelog of {}", n.short_date(date.fromisoformat(p["entries"][0]["date"])))]))
    top = (f'<header class="hero{" art" if back else ""}">{back}<div class="speech"><p class="plate name"><strong>{e(p["name"])}</strong><span>{tag}</span></p><h1><b class="total">{pct(b["percent"])}</b> <b>{T("of the way to {}", e(b["target"])) if b["target"] else T("ready")}</b></h1>'
           f'<p class="plate">{lead}</p></div>{menu}</header>')
    notice = p["error"] or p.get("warning")
    warn = f'<p class="notice">{badge("warn", L(notice))} {T("Showing the last reading, {}.", time_ago(p["t"]))}</p>' if notice else ""
    made = block(T("Where the {} comes from", pct(b["percent"])), decks(b), "full l7", T("The height of each deck is how much it counts. The dark part is what is ready"), moved(p))
    moving = any(i[0] in ("done", "doing") for g in p["stories"] for i in g["items"])
    body = (f'<div class="grid">{made}{ship_log(p)}{block(T("The route to {}", e(b["target"])) if b["target"] else T("The route"), voyage(p), "l12 sea", T("The boat moves as criteria are met. Click a stop to see its list"), ident=f"route-{p["id"]}") if r else ""}'
            f'{next_stop(p, r, at) if r else ""}{gallery(p)}{(story_field if moving else story_list)(p) if p["stories"] else ""}</div>{"".join(milestone_sheet(p, m, i) for i, (_, m) in enumerate(r) if m)}')
    return top + body.replace('<div class="grid">', f'<div class="grid">{warn}', 1)


def page_projects():
    ps = list(pj.data.items())
    if not ps:
        return screen("projects", "", T("No project followed"), f'{T("Add one with")} <code>panel project ~/my-game</code>.' if not pj.configured() else T("The first reading takes a few seconds."))
    menu = f'<div class="side">{choices("project", [(k, p["name"]) for k, p in ps], T("Project"))}</div>' if len(ps) > 1 else ""
    return '<div class="screen" data-area="projects">' + "".join(f'<div data-se="project={e(k)}"{" hidden" if i else ""}>{project_view(p, menu)}</div>' if menu else project_view(p, "") for i, (k, p) in enumerate(ps)) + "</div>"


def project_tile(k, p):
    b, r, at = p["entries"][0]["progress"], route(p), current_stage(p)
    m = r[at][1] if r else None
    stop = T("Next stop: {}.", e(r[at][0])) if r else ""
    parts = "".join(f'<i style="--w:{a["weight"]:g};--p:{a["percent"]:g}" data-d="{e(split_label(a["label"])[0])}: {pct(a["percent"])}"></i>' for a in b["areas"])
    return (f'<section class="p p-project" data-area="projects">{scenery(p)}<h2><a class="plate" href="/projects?project={e(k)}">{e(p["name"])}{ic("ir")}</a></h2>'
            f'<div class="plate sum"><b>{pct(b["percent"])}</b><div><p>{T("of the way to {}", e(b["target"])) if b["target"] else T("ready")} {moved(p)}</p><p class="line">{stop}{f" {T("{} of {} criteria", met(m), len(m["criteria"]))}." if m else ""}</p><p class="line">{code_line(b)}</p></div>'
            f'<div class="parts-bar" role="img" aria-label="{pct(b["percent"])}">{parts}</div></section>')


PAGES = {"today": today, "ai": page_ai, "agents": page_agents, "infra": page_infra, "code": page_code, "projects": page_projects, "seo": page_seo}
