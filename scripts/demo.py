#!/usr/bin/env -S python3 -I
"""Fills the collectors with made-up data and serves the pages. Every name, address and number here is fictional. Started by demo.sh."""
import json
import math
import os
import random
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "collector"))
(Path(os.environ["PANEL_CONFIG"]) / "config.toml").write_text("""
[[sites]]
name = "Trail Notes"
url = "https://trailnotes.example"
[[sites]]
name = "Copper Kettle"
url = "https://copperkettle.example"
[[sites]]
name = "Copper Kettle API"
url = "https://api.copperkettle.example"
[[sites]]
name = "Atlas Docs"
url = "https://docs.atlas.example"
[[sites]]
name = "Lumen Studio"
url = "https://lumen.example"
[[seo]]
id = "trailnotes"
name = "Trail Notes"
domain = "trailnotes.example"
mcp = "https://trailnotes.example/api/mcp"
[[seo]]
id = "copperkettle"
name = "Copper Kettle"
domain = "copperkettle.example"
[[calendars]]
id = "work"
name = "Work"
[[calendars]]
id = "home"
name = "Home"
[[projects]]
id = "lantern-isle"
name = "Lantern Isle"
path = "%s/lantern-isle"
phases = ["Early Access", "1.0"]
cover = "art/day.png"
cover_night = "art/night.png"
gallery = ["art/sunset.png", "art/storm.png", "art/lamp.png", "art/house.png", "art/night.png", "art/boat.png", "art/day.png"]
""" % os.environ["PANEL_STATE"])
import panel  # noqa: E402
from panel import agenda, agents, ai, github, infra, n, pages, projects, seo  # noqa: E402
sys.path.insert(0, str(R / "scripts"))
import demo_art  # noqa: E402

pages.socket.gethostname = lambda: "workstation"  # not even the name of this machine shows up

rnd = random.Random(11)
NOW = time.time()
HOUR, DAY = 3600, 86400
today = date.today()
iso = lambda back: (today - timedelta(back)).isoformat()
hexid = lambda k=12: "".join(rnd.choice("0123456789abcdef") for _ in range(k))


def wave(t, low=.12):
    """How busy a moment of the day is: quiet at night, peaks mid-morning and mid-afternoon."""
    h = datetime.fromtimestamp(t).hour + datetime.fromtimestamp(t).minute / 60
    return low + math.exp(-((h - 10.5) / 2.6) ** 2) + .9 * math.exp(-((h - 16) / 3.2) ** 2)


# ── AI ──────────────────────────────────────────────────────────
WEEK = 7 * DAY


def account(prov, name, plan, windows):
    k = f"{prov}:{name}"
    js = []
    for label, used, left, dur in windows:
        js.append({"r": label, "p": used, "z": NOW + left, "d": dur})
        t0, pts = NOW + left - dur, []
        for i in range(25):
            f = i / 24
            pts.append([int(t0 + f * (dur - left)), round(used * (f ** 1.25 + .03 * math.sin(f * 21) * f * (1 - f) * 4), 1)])
        ai.hist.setdefault(k, {})[label] = pts
    ai.accounts[k] = {"prov": prov, "name": name, "plan": plan, "js": js, "t": NOW - 40, "error": None, "sources": ["this machine's login"] if name == "Work" else ["9router"]}


account("claude", "Work", "max", [("5 hours", 38, 2.6 * HOUR, 5 * HOUR), ("Week", 71, 2.9 * DAY, WEEK)])
account("claude", "Studio", "team", [("5 hours", 12, 4.1 * HOUR, 5 * HOUR), ("Week", 24, 3.8 * DAY, WEEK)])
account("codex", "Work", "pro", [("5 hours", 9, 3.2 * HOUR, 5 * HOUR), ("Week", 46, 3.3 * DAY, WEEK)])
account("codex", "Lab", "plus", [("Week", 93, 1.6 * DAY, WEEK)])
account("antigravity", "Personal", None, [("5 hours", 0, 5 * HOUR, 5 * HOUR), ("Week", 17, 5.2 * DAY, WEEK)])

MODELS = {"Claude Code": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"], "Codex": ["gpt-6.3-astra", "gpt-6-luna"], "OMP": ["gemini-3.5-pro"]}
WEIGHT = {"Claude Code": 1, "Codex": .5, "OMP": .14}
PROJECTS = ["trail-notes", "copper-kettle", "atlas-docs", "lumen-site", "infra"]
block = int(NOW // 900)
for tool, w in WEIGHT.items():
    u = ai.usage.setdefault(tool, {})
    for b in range(block - 96 * 32, block + 1):
        a = wave(b * 900) * (.45 if datetime.fromtimestamp(b * 900).weekday() > 4 else 1) * w
        if rnd.random() < a * .8:
            calls = max(1, int(rnd.gammavariate(2, 9) * a))
            u[b] = [calls, calls * rnd.randint(28000, 61000), calls * rnd.randint(300, 900), calls * rnd.randint(20000, 40000)]
    for names, store in ((PROJECTS, ai.projects), (MODELS[tool], ai.log_models)):
        for b, v in u.items():  # one project and one model at a time, changing every few hours
            k = random.Random(f"{names} {b // 12}").choices(names, [1 / (i + 1) for i in range(len(names))])[0]
            store.setdefault((tool, k), {})[b] = v

TITLES = ["Speed up the image pipeline", "Fix checkout totals with coupons", "Write the migration for product variants", "Review the caching headers", "Add trail difficulty filters", "Investigate slow search queries",
          "Upgrade Next.js and React", "Draft the release notes", "Refactor the payment webhook", "Make the map work offline", "Split the monolith router", "Tidy up the design tokens", "Find the memory leak in the worker", "Add e2e tests for sign-up"]
for i in range(36):
    tool = rnd.choices(list(WEIGHT), [6, 3, 1])[0]
    end = NOW - 60 - i * rnd.randint(1500, 5200)
    dur = rnd.randint(900, 9000)
    b = {k: rnd.randint(200_000, 2_400_000) for k in range(int((end - dur) // 900), int(end // 900) + 1)}
    tk = sum(b.values())
    m = MODELS[tool][0]
    ai.sessions.append({"tool": tool, "id": hexid(32), "title": TITLES[i % len(TITLES)], "where": PROJECTS[i % len(PROJECTS)], "start": end - dur, "end": end, "n": tk // 45000, "tk": tk, "out": tk // 70,
                        "subs": rnd.choice([0, 0, 0, 2, 5]), "m": m, "b": b, "ms": {m: [tk // 45000, tk, tk // 70, tk * 7 // 10]}})

ROUTES = [("claude-opus-5-6", "claude", ("Work", "Studio"), 10, .19), ("gpt-6.3-astra", "codex", ("Work",), 6, .12), ("claude-sonnet-5-6", "claude", ("Studio", "Work"), 5, .06), ("gemini-3.5-pro", "antigravity", ("Personal",), 1, .05)]
for b in range(block - 96 * 63, block + 1):
    a = wave(b * 900, .05) * (.5 if datetime.fromtimestamp(b * 900).weekday() > 4 else 1) * (1 - .3 * (block - b) / 6048)  # a little more every week
    for m, p, names, w, usd in ROUTES:
        q = int(a * w * rnd.uniform(.3, 1.5))
        if q:
            ai.spent[(b, m, p, f"{p}:{rnd.choices(names, [3, 1][:len(names)])[0]}", rnd.choices(["editor", "nightly-jobs"], [5, 2])[0])] = [q, q * 41_000, q * 620, q * rnd.randint(27_000, 33_000), q * usd * rnd.uniform(.8, 1.2), min(NOW - 40, b * 900 + 800)]
conn = lambda p, name, error=None, st="active": {"id": f"{p}:{name}", "p": p, "name": name, "kind": "oauth", "active": True, "st": st, "error": error, "te": NOW - 700 if error else None}
conns = [conn("claude", "Work"), conn("claude", "Studio"), conn("codex", "Work"), conn("codex", "Lab", "[429]: usage limit reached", "unavailable"), conn("antigravity", "Personal")]
ai.router.update(ok=True, ms=21, **ai.router_periods({"editor": "editor", "nightly-jobs": "nightly-jobs"}, NOW - 63 * DAY), conns=conns,
                 lat={"claude-opus-5-6": {"ttft": 2480, "p95": 9100, "n": 412}, "gpt-6.3-astra": {"ttft": 1910, "p95": 7400, "n": 236}, "claude-sonnet-5-6": {"ttft": 1130, "p95": 4200, "n": 188}, "gemini-3.5-pro": {"ttft": 1640, "p95": 6900, "n": 41}},
                 failures=[c for c in conns if c["error"]])

# ── agents ──────────────────────────────────────────────────────
T = panel.T
BOTS = ["Release Manager", "Content Editor", "Night Watch", "Bug Triage"]
live = [("Speed up the image pipeline", "trail-notes", True, 25, "claude-opus-5-6"), ("Fix checkout totals with coupons", "copper-kettle", True, 70, "claude-opus-5-6"), ("Draft the release notes", "atlas-docs", False, 2400, "claude-sonnet-5-6")]
sess = lambda h, w, a, s, m, **k: {"heading": h, "where": w, "active": a, "t": NOW - s, "speech": "", "tk": rnd.randint(2, 38) * 1_000_000, "n": rnd.randint(30, 400), "m": m, "start": NOW - s - rnd.randint(1200, 9000), **k}
agents.roster[:] = [
    {"name": "Claude Code", "on": True, "sessions": [sess(*x) for x in live]},
    {"name": "Codex", "on": True, "sessions": [sess("Review the caching headers", "copper-kettle", True, 12, "gpt-6.3-astra")]},
    {"name": "Orca", "on": True, "sessions": [sess("Triage of new issues", None, False, 1500, "claude-sonnet-5-6", bot="Bug Triage")]},
    {"name": "Hermes", "on": True, "sessions": [], "platforms": {"telegram": "connected", "slack": "connected"}},
    {"name": "Antigravity", "on": False, "sessions": []}]
agents.bots[:] = [{"name": b, "folder": n.slug(b), "agent": "claude", "paused": False} for b in BOTS]


def item(num, bot, title, st, start, goal, note=None, question=None):
    t = NOW - start
    h = [(t, bot, T("opened the item"), ""), (t + 300, bot, T("commented"), note or "Started. I will report back here.")] + ([(NOW - 600, bot, T("asked"), question)] if question else [])
    agents.items.append({"hist": h[::-1], "question": question, "number": num, "bot": bot, "title": title, "st": st, "note": note, "goal": goal, "t": h[-1][0], "start": t, "end": NOW - start / 3 if st == "done" else None})


item(31, "Release Manager", "Ship 2.4 to production", "needs_you", 5 * HOUR, "Version 2.4 is live and the smoke tests pass.", "Staging is green, 212 tests passed.", "Ship tonight or wait for Monday?")
item(30, "Content Editor", "Refresh the autumn hiking guides", "working", 3 * HOUR, "Twelve guides reviewed with current opening dates.", "8 of 12 done.")
item(25, "Bug Triage", "Review trail-notes PR 198", "working", 30 * HOUR, "Every comment is answered.")
item(29, "Bug Triage", "Group the duplicate map reports", "waiting", 9 * HOUR, "One issue per real problem.", "Waiting for the next crash report.")
item(28, "Night Watch", "Rotate the old backups", "planned", 20 * HOUR, "Only the last 30 days are kept.")
item(27, "Bug Triage", "Checkout fails with two coupons", "done", 26 * HOUR, "The total is right with any mix of coupons.", "Fixed in PR 118.")
item(26, "Content Editor", "Broken links in the gear section", "done", 31 * HOUR, "No broken links left.", "14 links fixed.")
midnight = n.midnight()
auto = lambda name, bot, h, rec: {"id": hexid(), "name": name, "on": True, "recurrence": rec, "next_at": (t := midnight + h * HOUR) + (DAY if t < NOW else 0), "rrule": f"0 {h} * * *", "last": NOW - DAY / 2, "bot": bot}
every = lambda h: T("every day, {}", agents.at(h, "0"))
agents.automations[:] = [auto("Morning report", "Night Watch", 8, every(8)), auto("Issue triage", "Bug Triage", 14, every(14)), auto("Check scheduled posts", "Content Editor", 18, every(18)), auto("Verify backups", "Night Watch", 22, every(22))]
agents.runs[:] = [{"title": a["name"], "st": "completed", "t": midnight + h * HOUR, "bot": a["bot"], "error": None} for a, h in zip(agents.automations, (8, 14, 18, 22)) if midnight + h * HOUR < NOW]
agents.versions.update({"Claude Code": {"v": "2.1.355", "latest": None, "checked": True}, "Codex": {"v": "0.98.0", "latest": "0.99.1", "checked": True}, "Orca": {"v": "1.4.2", "latest": None, "checked": True}, "Hermes": {"v": "3.8.0", "latest": None, "checked": True}})
for b in range(block - 96 * 7, block + 1):
    if rnd.random() < wave(b * 900, .25) * .6:
        agents.orca_n[b] = rnd.randint(4, 60)
    if rnd.random() < .3:
        agents.hermes_n[b] = rnd.randint(1, 18)

# ── sites, servers, machine ─────────────────────────────────────
PAGE = {"Trail Notes": "Hiking routes, maps and gear for every season", "Copper Kettle": "Small-batch tea, roasted weekly", "Copper Kettle API": "", "Atlas Docs": "Atlas documentation", "Lumen Studio": "Lighting design for homes and stages"}
hb = int(NOW // 1800)
for i, s in enumerate(n.config()["sites"]):
    u, ms = s["url"], (182, 240, 96, 141, 410)[i]
    infra.sites[u] = {"name": s["name"], "down_since": None, "ok": True, "ms": ms, "code": 200, "hops": 0, "tls_expires": NOW + (61, 44, 44, 11, 73)[i] * DAY, "tls_issuer": "Let's Encrypt", "final": u, "ip": f"203.0.113.{10 + i}",
                      "srv": "cloudflare" if i < 2 else "nginx", "cache": "HIT" if i < 2 else None, "h3": i < 2, "hsts": True, "phases": {"DNS": 6, "Connect": 14, "TLS": 27, "Server": ms - 60, "Download": 13},
                      "page": {"title": PAGE[s["name"]] or s["name"], "desc": PAGE[s["name"]], "noindex": False, "kb": (212, 164, 2, 88, 310)[i], "t": NOW}}
    infra.hist[u] = {str(k): [30, 30 if not (i == 4 and k == hb - 19) else 21, int(30 * ms * (.8 + .35 * wave(k * 1800) * rnd.uniform(.6, 1.2)))] for k in range(hb - 335, hb + 1)}
    infra.daily[u] = {iso(d): [1440, 1440 - (rnd.choice([0, 0, 0, 2, 7]) if i == 4 else 0), int(1440 * ms * (.92 + .1 * math.sin(d / 3 + i)) * rnd.uniform(.95, 1.12)), 1440] for d in range(12 if i == 3 else 30)}  # one site was added later
    infra.domains[infra.root(u)] = {"expires": NOW + (210, 330, 330, 150, 32)[i] * DAY, "t": NOW}
infra.outages[:] = [{"u": "https://lumen.example", "start": NOW - 9.6 * HOUR, "end": NOW - 9.45 * HOUR, "reason": "timed out"}]
COMMITS = ["Add trail difficulty filters", "Cache map tiles at the edge", "Fix coupon rounding", "Bump dependencies", "Faster product search", "New empty states", "Handle expired sessions", "Rework the order e-mails", "Smaller hero images", "Retry failed webhooks"]


def server(ident, name, cpu, mem, disk, projects):
    services, deploys, backups = [], [], []
    for proj, items in projects.items():
        for sname, kind, host in items:
            sid = hexid()
            mine = []
            if kind == "app":
                for _ in range(rnd.randint(6, 16)):
                    start = NOW - rnd.uniform(.02, 31) * DAY
                    dur = rnd.uniform(45, 210)
                    mine.append({"id": hexid(), "sid": sid, "service": sname, "proj": proj, "stage": "production", "title": rnd.choice(COMMITS), "com": hexid(7), "st": "error" if rnd.random() < .05 else "done", "start": start, "end": start + dur, "dur": dur, "error": None})
                mine.sort(key=lambda x: -x["start"])
                mine[0]["st"] = "done"
            bk = None if kind in ("app", "Redis") else NOW - rnd.uniform(3, 9) * HOUR
            if bk:
                backups += [{"service": sname, "sid": sid, "st": "done", "t": bk - i * DAY, "dest": "offsite-bucket"} for i in range(7)]
            services.append({"id": sid, "proj": proj, "stage": "production", "name": sname, "kind": kind, "st": "done", "hosts": [f"https://{host}"] if host else [], "bk": bk, "last": mine[0] if mine else None,
                             "containers": [{"name": f"{sname}.1", "st": "running", "detail": "Up 6 days (healthy)", "bad": False, "cpu": round(rnd.uniform(.3, 9), 1), "mem": rnd.randint(90, 900) * 2 ** 20, "lim": 32 * 2 ** 30}]})
            deploys += mine
    deploys.sort(key=lambda x: -x["start"])
    infra.deploy_log[ident] = {"since": {}, "d": {x["id"]: [x["sid"], x["start"], x["st"]] for x in deploys}}
    infra.servers[ident] = {"name": name, "id": ident, "url": f"https://{ident}.example", "ok": True, "ms": 48, "msg": None, "services": services, "deploys": deploys, "containers": [c for s in services for c in s["containers"]], "backups": backups,
                            "remotes": [], "disk": {"totalBytes": 400 * 2 ** 30, "usedBytes": int(disk * 4 * 2 ** 30)}, "cores": 8, "version": "v0.26.1", "traefik": {"v": "3.6.7", "latest": None}, "t": NOW, "code": 200,
                            "backups_since": NOW - 30 * DAY, "cpu": cpu, "mem": mem * 2 ** 30, "mem_total": 32 * 2 ** 30, "down_since": None}


server("aurora", "Aurora", 23, 14.2, 41, {"Trail Notes": [("web", "app", "trailnotes.example"), ("worker", "app", None), ("database", "Postgres", None), ("cache", "Redis", None)], "Atlas": [("docs", "app", "docs.atlas.example")]})
server("borealis", "Borealis", 11, 9.6, 63, {"Copper Kettle": [("store", "app", "copperkettle.example"), ("api", "app", "api.copperkettle.example"), ("orders", "Postgres", None)], "Lumen": [("site", "app", "lumen.example")]})
infra.network[:] = [{"name": a, "so": so, "on": on, "seen": NOW - s, "exp": NOW + 120 * DAY, "ip": f"100.64.0.{i + 1}", "me": i == 0} for i, (a, so, on, s) in enumerate((("workstation", "linux", True, 0), ("laptop", "macOS", True, 0), ("phone", "iOS", True, 0), ("aurora", "linux", True, 0), ("tablet", "iOS", False, 2 * DAY)))]
G = 2 ** 30
load = {"cpu": 24.0, "rx": 400.0}


def machine():
    """The same reading the real collector makes, drifting gently."""
    t = time.time()
    load["cpu"] = max(6, min(82, load["cpu"] + rnd.uniform(-6, 6) + (26 - load["cpu"]) * .1))
    load["rx"] = max(60, min(1400, load["rx"] * rnd.uniform(.8, 1.26)))
    cpu = load["cpu"]
    ram = 46 + 3 * math.sin(t / 90)
    infra.machine.update(updates=4, security=0, reboot=False, failures=[], kernel="6.17.0-12-generic", cpu=cpu, per_core=[max(1, min(100, cpu * rnd.uniform(.3, 1.8))) for _ in range(12)], ram=ram, ram_used=int(ram * .64 * G), ram_total=64 * G,
                         cache=18 * G, swap_used=0, swap_total=8 * G, disk_pct=38.0, disk_used=760 * G, disk_free=1240 * G, disk_total=2000 * G, load_avg=(2.4, 2.1, 1.8), cores=12, rx=load["rx"] * 1024, tx=load["rx"] * 290, up=6.3 * DAY)


for i in range(120):
    machine()
    for k in infra.trend:
        infra.trend[k].append(round(infra.machine[k], 1))
infra.collect_machine = machine
for b in range(int(NOW // 600) - 1007, int(NOW // 600) + 1):
    t = b * 600
    if not 2.3 * DAY < NOW - t < 2.7 * DAY:  # the machine was off for a while: the gap shows
        busy = wave(t) * rnd.uniform(.7, 1.3)
        infra.past[str(b)] = [20] + [round(20 * v, 1) for v in (5 + 34 * busy, 34 + 12 * busy, 2.4e5 * busy, 7e4 * busy)]
infra.top_procs[:] = [{"name": a, "cpu": c, "mem": int(m * G), "n": q} for a, c, m, q in (("claude", 14.2, 2.9, 4), ("node", 8.1, 3.4, 11), ("codex", 5.6, 1.1, 2), ("postgres", 2.2, .8, 9), ("chrome", 1.9, 4.2, 23), ("glance", .1, .03, 1))]

# ── code ────────────────────────────────────────────────────────
PEOPLE = ["maya", "leo", "ines", "tom"]


def repo(name, lang, desc, per_day, ci="SUCCESS", prs=(), vulns=()):
    url, commits = f"https://github.example/acme/{name}", []
    for back in range(31):
        for _ in range(max(0, int(rnd.gauss(per_day, per_day * .8)) if (today - timedelta(back)).weekday() < 5 else rnd.random() < .2)):
            t = min(NOW - 300, n.midnight(-back) + rnd.gauss(14, 3) * HOUR) - (0 if back else rnd.uniform(0, 3 * HOUR))
            commits.append({"t": t, "title": rnd.choice(COMMITS), "url": url, "sha": hexid(7), "by": rnd.choice(PEOPLE)})
    commits.sort(key=lambda c: -c["t"])
    ps = [{"number": q, "title": t, "url": url, "start": NOW - a * DAY, "t": NOW - a * DAY / 3, "drafts": dr, "conflict": cf, "additions": ad, "deletions": de, "by": rnd.choice(PEOPLE), "ci": c} for q, t, a, dr, cf, ad, de, c in prs]
    vs = [{"g": g, "package": p, "title": t, "url": url, "fix": f, "t": NOW - 4 * DAY} for g, p, t, f in vulns]
    return {"id": n.slug(name), "name": name, "org": "acme", "url": url, "push": commits[0]["t"], "lang": lang, "desc": desc, "issues": rnd.randint(2, 24), "branches": rnd.randint(2, 14), "ver": {"tagName": f"v{rnd.randint(1, 4)}.{rnd.randint(0, 9)}.0", "url": url, "publishedAt": datetime.fromtimestamp(NOW - 5 * DAY).astimezone().isoformat()},
            "branch": "main", "ci": ci, "ci_failures": [{"name": "e2e", "detail": "2 tests failed", "url": url}] if ci == "FAILURE" else [], "last": commits[0]["t"], "commits": commits[:100], "log": [[c["t"], c["by"]] for c in commits],
            "prs": ps, "n_prs": len(ps), "vulns": vs, "n_vulns": len(vs)}


github.data.update(me="maya", t=NOW, error=None, rev=[{"number": 118, "title": "Retry failed webhooks", "url": "https://github.example/acme/copper-kettle", "repo": "copper-kettle", "t": NOW - 5 * HOUR}], repos=[
    repo("trail-notes", "TypeScript", "Hiking routes, maps and gear", 6, prs=[(204, "Offline maps", 3, False, False, 1240, 310, "SUCCESS"), (207, "Difficulty filters", 1, False, False, 380, 42, "PENDING")], vulns=[("MODERATE", "undici", "Response smuggling through malformed headers", "7.16.1")]),
    repo("copper-kettle", "TypeScript", "Tea shop: storefront and API", 4, "FAILURE", [(118, "Retry failed webhooks", 1, False, False, 214, 61, "SUCCESS"), (116, "New order e-mails", 4, False, True, 640, 520, "SUCCESS")], [("HIGH", "image-size", "Endless loop on a crafted image", "2.0.3")]),
    repo("atlas-docs", "MDX", "Product documentation", 2, prs=[(57, "Rewrite the quick start", 2, True, False, 420, 388, None)]), repo("infra", "HCL", "Servers, DNS and backups", 1), repo("design-tokens", "CSS", "Colors, type and spacing", 1)])


# ── SEO ─────────────────────────────────────────────────────────
def series(base, growth=.5, noise=.08, days=182, weekend=.8, digits=0):
    out = []
    for i in range(days):
        d = today - timedelta(days - i)
        v = base * (1 + growth * i / days) * (weekend if d.weekday() > 4 else 1) * (1 + .03 * math.sin(i / 9)) * rnd.gauss(1, noise)
        out.append(round(v, digits) if digits else int(v))
    return out


def seo_site(ident, dom, scale, posts, queries, scheduled=(), drafts=(), revenue=False):
    url = f"https://{dom}/"
    ok = lambda d, ttl=600: {"t": NOW, "ok": NOW - 200, "d": d, "error": None, "missing": None}
    pages = [url + n.slug(p) for p in posts]
    c, i = series(900 * scale), series(31000 * scale, .7)
    p = [round(14 - 4 * k / 182 + rnd.gauss(0, .35), 2) for k in range(182)]
    org, ppl = series(1050 * scale), series(1900 * scale)
    tot = [x + int(x * (.14 + .1 * math.sin(k / 9)) * scale) for k, x in enumerate(ppl)]  # some visits are bots
    # older posts keep earning: (title, topic, days since it went up, share)
    topics, kinds = ("Routes", "Gear", "Maps", "Food"), ("Easy loops near {}", "What to wear in {}", "{} on a paper map", "Lunch stops around {}")
    places = ("Alder Pass", "Birch Lake", "Cedar Ridge", "the North Rim", "Fern Valley", "Gull Point", "Heron Marsh", "the Old Quarry", "Juniper Flats", "Kestrel Hill", "Larch Wood", "Mill Creek")
    archive = [(t, topics[j % 4], 1 + 2.2 * j, 1 / (j + 1.6)) for j, t in enumerate(posts)] + [(kinds[j % 4].format(places[j % 12]), topics[j % 4], (40, 95, 210, 300, 520, 800, 1250, 1600)[(j * 5 + j // 12) % 8] + j, .62 / (j % 17 + 1.4) * (1.5 if j % 4 < 2 else .7)) for j in range(48)]
    seo.details[ident] = {"/" + n.slug(t): [int(NOW - back * DAY), t, topic] for t, topic, back, _ in archive}
    gs, ga, rv = {}, {}, {}
    for f in seo.WINDOWS:
        size = today.day if f == "mtd" else int(f)
        k = size / 28
        now_ = [int(x * scale * k) for x in (2900, 2100, 1650, 1200, 940, 700, 520, 410, 300, 210)]
        row = lambda names, sign: [[(a := int(v * .3)) * sign, v if sign > 0 else v - a, v - a if sign > 0 else v, nm, round(3 + j * .9, 1), round(3.6 + j * .9, 1)] for j, (v, nm) in enumerate(zip(now_, names))]
        gs[f] = {"up": row(pages, 1)[:8], "down": row(pages[::-1], -1)[3:8], "queries_up": row(queries, 1)[:8], "queries_down": row(queries[::-1], -1)[4:8],
                      "near": [[q, int(9000 * scale * k / (j + 1)), int(180 * scale * k / (j + 1)), round(6.1 + j * 1.3, 1)] for j, q in enumerate(queries)], "weak": [[u, int(12000 * scale * k / (j + 1)), 1.1, round(3.2 + j, 1), int(520 * scale * k / (j + 1))] for j, u in enumerate(pages[2:8])],
                      "devices": [["MOBILE", int(17000 * scale * k), int(14800 * scale * k), int(6e5 * scale * k)], ["DESKTOP", int(9100 * scale * k), int(8900 * scale * k), int(3e5 * scale * k)], ["TABLET", int(700 * scale * k), int(760 * scale * k), int(2e4 * scale * k)]],
                      "country": [[a, int(b * scale * k), int(b * .88 * scale * k), int(b * 34 * scale * k)] for a, b in (("usa", 11200), ("gbr", 4300), ("can", 3100), ("deu", 1900), ("aus", 1500), ("nld", 900), ("bra", 700), ("jpn", 480))],
                      "by_language": [["en", int(23000 * scale * k), int(20500 * scale * k)], ["de", int(2100 * scale * k), int(1500 * scale * k)], ["es", int(1700 * scale * k), int(1250 * scale * k)]], "n_pages": 340, "n_searches": 2900}
        v, b = (sum(n.cut(ppl, f, today - timedelta(1), skip)) for skip in (0, 1))
        ga[f] = {"channels": [[a, int(v * s), int(b * s * g)] for a, s, g in (("Organic Search", .57, .93), ("Direct", .19, 1.02), ("Referral", .09, .8), ("Organic Social", .08, .9), ("Email", .04, .7), ("AI Assistant", .03, .5))],
                      "country": [[a, int(v * s), int(b * s), g] for a, s, g in (("United States", .41, 63), ("United Kingdom", .15, 61), ("Canada", .11, 66), ("Germany", .07, 58), ("Australia", .05, 60), ("Netherlands", .03, 57))], "robots": ["Singapore"],
                      "devices": [["mobile", int(v * .62), int(b * .6)], ["desktop", int(v * .34), int(b * .36)], ["tablet", int(v * .04), int(b * .04)]], "ai": [["chatgpt.com", int(v * .017), int(b * .009)], ["perplexity.ai", int(v * .008), int(b * .005)], ["gemini.google.com", int(v * .005), int(b * .002)]],
                      "pgs": [[u.replace(url, "/"), int(v * .09 / (j + 1)), int(b * .08 / (j + 1)), 140 - 9 * j] for j, u in enumerate(pages)], "totals": {"at": [v, v * .8, .61, 128.0, v * 2.1], "an": [b, b * .8, .58, 119.0, b * 2.0]}}
        if revenue:
            g = 46 * size * scale
            cut = lambda names, s: [[nm, round(g * s / (j + 1), 2), round(24 - 2.1 * j, 2), int(g * s * 45 / (j + 1))] for j, nm in enumerate(names)]
            weight = sum(x[3] for x in archive)
            rv[f] = {"pgs": sorted(([f"/{n.slug(t)}", round(g * .94 * q / weight, 2), 0, int(g * .94 * q / weight * (38 + 5 * (j % 7)))] for j, (t, _, _, q) in enumerate(archive)), key=lambda x: -x[1]), "devices": cut(["Mobile", "Desktop", "Tablet"], .5), "traffic": cut(["Google Search", "Bing", "Direct", "Google Discover", "Pinterest", "Facebook"], .42), "country": cut(["United States", "United Kingdom", "Canada", "Australia", "Germany"], .43),
                          "ad_units": cut(["Content", "Footer", "Sidebar", "Video"], .47)}
    sources = seo.data.setdefault(ident, {})
    sources["gsc"] = ok({"end": iso(2), "c": c, "i": i, "p": p, "f": gs})
    sources["recent"] = ok({"hours": [[int(NOW // HOUR - k) * HOUR, int(38 * scale * wave(NOW - k * HOUR)), int(1300 * scale * wave(NOW - k * HOUR))] for k in range(76, 3, -1)], "page": {u: [int(60 * scale / (j + 1)), int(2100 * scale / (j + 1)), round(5 + j * .8, 1)] for j, u in enumerate(pages)},
                             "sitemaps": [{"url": url + "sitemap.xml", "read_at": NOW - 5 * HOUR, "errors": 0, "notices": 0, "urls": int(860 * scale)}]})
    sources["ga4"] = ok({"end": iso(1), "org": org, "tot": tot, "ppl": ppl, "bots": ["Singapore"], "f": ga, "hours": [[int(NOW // HOUR - k) * HOUR, int(130 * scale * wave(NOW - k * HOUR) * rnd.uniform(.85, 1.15))] for k in range(76, -1, -1)]})
    sources["raptive"] = ok({"end": iso(2), "g": series(44 * scale, .6, .1, digits=2), "pv": series(2100), "f": rv, "closed": NOW - 5 * HOUR}) if revenue else {"t": NOW, "ok": None, "d": None, "error": None, "missing": None}
    if revenue:
        bc, bi = series(310 * scale), series(9200 * scale, .7)
        week = lambda names, k: [[x, int(260 * scale * k / (j + 1.3)), int(228 * scale * k / (j + 1.3)), int(7400 * scale * k / (j + 1.3)), round(2.4 + j * .7, 1)] for j, x in enumerate(names)]
        sources["bing"] = ok({"end": iso(1), "c": bc, "i": bi, "f": {w: {"queries": week(queries, k), "pgs": week(pages[2:] + pages[:2], k)} for w, k in (("7", 1), ("28", 4), ("mtd", 3), ("90", 13))}})
        sources["pages"] = ok({"remaining": 0})
    times = [min(NOW - 1500 - 900 * j, midnight + (9 + 3.2 * j) * HOUR) if j < 2 else midnight - (j - 1.4) * DAY / 1.6 for j in range(len(posts))]
    sources["posts"] = ok({"day": today.isoformat(), "days": [rnd.choice([1, 1, 2, 2, 3, 4]) for _ in range(30)] + [2], "remaining": 0, "translated": [[times[0], "de"], [times[0], "es"]], "posts": [{"t": t, "title": x, "url": u} for t, x, u in zip(times, posts, pages)]})
    for j, u in enumerate(pages):
        seo.inspected[u] = {"t": NOW, "ok": j != 1, "st": "Submitted and indexed" if j != 1 else "Discovered - currently not indexed", "seen": NOW - 3 * HOUR}
    sources["schedule"] = ok({"scheduled": [{"t": NOW + h * HOUR, "title": t, "loc": "en", "id": k} for k, (h, t) in enumerate(scheduled)], "drafts": [{"id": 50 + k, "title": t, "loc": lo, "st": "draft", "t": NOW - (k + 1) * 9 * HOUR} for k, (t, lo) in enumerate(drafts)]})
    sources["index"] = ok({"n": len(posts)})
    sources["audit"] = ok({"loc": [["en", 412, 3], ["de", 96, 0], ["es", 88, 1]], "problems": [["Long title", 9, ["A guide to every hut on the northern ridge (en)"]], ["No description", 4, ["Rain gear compared (en)"]]]})
    v = [max(0, int(rnd.gauss(4, 1.6) * scale)) for _ in range(30)]
    seo.live[ident] = {"t": NOW, "n": int(58 * scale), "bots": int(9 * scale), "min": v, "pgs": [[t, int(14 * scale / (j + 1)) + 1] for j, t in enumerate(posts[:6])]}


seo_site("trailnotes", "trailnotes.example", 1, ["Seven ridge walks for clear winter days", "Which map app works without signal", "How to layer for wind and rain", "The quiet side of the lake loop", "Huts that stay open all year", "A first overnight, step by step", "Trail runners or boots", "What to pack for a two-day hike", "Reading the weather from the ridge", "Snacks that survive the climb"],
         ["winter ridge walks", "offline hiking map", "how to layer for hiking", "lake loop trail", "mountain huts open in winter", "first overnight hike", "trail runners vs boots", "two day hike packing list", "mountain weather signs", "best hiking snacks"],
         scheduled=((3.2, "Sunrise hikes under two hours"), (26, "Repairing a tent pole on the trail"), (49, "Five loops you can reach by train")), drafts=(("Rain gear compared", "en"), ("Hütten im Winter", "de"), ("Mapas sin conexión", "es")), revenue=True)
seo_site("copperkettle", "copperkettle.example", .34, ["How long to steep oolong", "Roasting notes: December", "Cold brew without bitterness", "A teapot for one", "Storing tea at home", "Green tea at the right heat", "Gift boxes for tea people", "What first flush means", "Matcha without lumps", "Tea and cheese"],
         ["how long to steep oolong", "roasted oolong", "cold brew tea", "small teapot", "how to store tea", "green tea temperature", "tea gift box", "first flush meaning", "matcha lumps", "tea and cheese pairing"], scheduled=((20, "Winter blends, tasted"),))


# ── calendar ────────────────────────────────────────────────────
def event(title, day, hour, minutes, service="", place="", about="", by="", guests=0, series=False, unsure=False):
    """`hour` None = the whole day; `day` counts from today."""
    a = datetime.combine(today + timedelta(day), datetime.min.time())
    s = a.timestamp() + (hour or 0) * HOUR
    link = {"Google Meet": "https://meet.google.com/abc-defg-hij", "Zoom": "https://zoom.us/j/5550100"}.get(service, "")
    return {"id": hexid(10), "s": int(s), "e": int(s + (minutes * 60 if hour is not None else DAY)), "day": hour is None, "series": series, "title": title, "place": place, "link": link,
            "service": service, "about": about, "by": by, "guests": guests, "free": hour is None, "unsure": unsure}


soon = (NOW + 11 * 60 - midnight) // 300 / 12  # starts in a few minutes, on a round time
work = [event("Release review", 0, soon, 45, "Google Meet", about="What shipped this week, what waits for the next one.\nBring one screenshot each.", by="Nora Quill", guests=6)]
work += [event("Team check-in", d, 9.5, 15, "Google Meet", guests=5, series=True) for d in range(-6, 34) if (today + timedelta(d)).weekday() in (0, 2, 4)]
work += [event("Design critique", d, 14, 60, "Zoom", guests=4, series=True) for d in range(-6, 34) if (today + timedelta(d)).weekday() == 3]
work += [event("Map provider call", 1, 11, 30, "Zoom", by="Ilan Brook", guests=3, unsure=True), event("Quarter planning", 6, 10, 120, "Google Meet", guests=9), event("Hiring sync", 8, 16, 30, "Google Meet", guests=3), event("Offsite", 15, None, 0, place="Lakeside Lodge")]
home = [event("Dentist", 1, 11.25, 45, place="12 Elm Street"), event("Swimming class", 2, 18.5, 60, series=True), event("Swimming class", 9, 18.5, 60, series=True), event("Swimming class", 16, 18.5, 60, series=True), event("Maya's birthday", 4, None, 0),
        event("Dinner with Theo", 5, 20, 120, place="Olive & Rye"), event("Ridge walk", 11, 8, 300, place="North car park"), event("Rent due", 13, None, 0), event("Lunch run", 0, 12.5, 40)]
for k, name, evs in (("work", "Work", work), ("home", "Home", home)):
    agenda.calendars[k] = {"name": name, "t": NOW, "ok": NOW, "error": None, "events": evs}
agenda.merge()


# ── a game in development ───────────────────────────────────────
def lantern_isle():
    """Writes a whole project folder and lets the real collector read it."""
    root = n.STATE / "lantern-isle"
    for d in ("docs", "art", "production/milestones"):
        (root / d).mkdir(parents=True, exist_ok=True)
    drawn = {k: demo_art.scene(k) for k in demo_art.SCENES}
    for k, px in {**drawn, "lamp": demo_art.crop(drawn["night"], 250, 20, 150, 130), "house": demo_art.crop(drawn["sunset"], 210, 125, 120, 90), "boat": demo_art.crop(drawn["day"], 80, 185, 120, 80)}.items():
        demo_art.png(root / f"art/{k}.png", px)
    stages = [("Light the lamp", 6, 6, "One night on the island: the lamp turns, ships pass and the player decides when to sleep."), ("A living harbor", 8, 8, "Ships arrive with stories and cargo. The harbor grows with what the keeper chooses to help."),
              ("Weather that matters", 9, 5, "Fog, storms and calm nights change what the lamp can do, and the player can read the sky before it happens."), ("Vertical slice", 11, 0, "One full season, finished in look and sound, that someone can play without help.")]
    things = ["The lamp keeps turning after a save and load", "A storm can be seen coming two nights ahead", "Fog halves the reach of the beam", "Every ship reacts to a dark lamp", "Night lasts eight minutes at normal speed", "The oil runs out with a clear warning", "Text can be read at arm's length on a handheld",
              "A new player lights the lamp in under a minute", "No crash in a two-hour session", "Sound of the sea follows the weather", "The keeper's log records what happened"]
    for i, (name, total, ok, goal) in enumerate(stages):
        (root / f"production/milestones/m{i + 1}.md").write_text(f"# Milestone {i + 1}: {name}\n\n## Goal\n\n{goal}\n\n## Success Criteria\n\n" + "\n".join(f"- [{'x' if j < ok else ' '}] {things[(j + i * 3) % len(things)]}" for j in range(total)) + "\n")
    verbs, nouns = ("Draw", "Save", "Balance", "Animate", "Test", "Tune", "Load", "Show"), ("the beam", "ship routes", "oil use", "the tide", "fog banks", "the log book", "night sounds", "harbor crates", "the storm warning")
    epics, count = (("Lamp and light", 34, 34, 0), ("Ships and routes", 46, 38, 3), ("Harbor", 52, 41, 4), ("Weather", 48, 22, 5), ("Save and load", 26, 21, 0), ("Keeper's log", 31, 9, 2), ("Sound", 38, 6, 2), ("Menus and options", 42, 3, 1)), [0, 0]
    for name, total, ok, doing in epics:
        d = root / "production/epics" / n.slug(name)
        d.mkdir(parents=True, exist_ok=True)
        (d / "EPIC.md").write_text(f"# Epic: {name}\n")
        count = [count[0] + ok, count[1] + total]
        for i in range(total):
            st = "Complete" if i < ok else "In Progress" if i < ok + doing else "Blocked" if i > total - 4 and ok < 10 else "Ready"
            (d / f"story-{i + 1:03}.md").write_text(f"# Story {i + 1:03}: {rnd.choice(verbs)} {rnd.choice(nouns)}\n\n> **Status**: {st}\n")
    notes = [(0, {"Added": ["Fog banks drift in from the west and halve the reach of the beam.", "The keeper's log now has a page for each night."], "Changed": ["Storms are announced **two nights ahead**, not one.", "Oil lasts 20% longer on calm nights."], "Fixed": ["The lamp stopped turning after loading a save made at dawn."]}),
             (4, {"Added": ["Eight new ship stories, three of them for winter."], "Changed": ["The harbor opens on the second night."]}), (9, {"Added": ["Rain, wind and the first storm."]}), (15, {"Changed": ["The tower was redrawn at the final size."]}),
             (22, {"Added": ["Cargo crates and the harbor crane."]}), (30, {"Added": ["Ships follow routes and wait for the light."]}), (41, {"Added": ["Saving, loading and three slots."]}), (55, {"Added": ["The lamp turns. It is a game now."]})]
    text = ["# Changelog"]
    for k, (back, sections) in enumerate(notes):
        z = 1 - k * .125
        areas = [("design", "Design (approved documents)", 15, 24, 24 - k), ("code", "Code (finished stories)", 45, count[1], int(count[0] * z)), ("art", "Final art", 25, 180, int(83 * z)), ("milestones", "Milestones", 15, 34, max(0, 19 - 3 * k))]
        block = [{"id": a, "label": b, "weight": w, "percent": round(100 * d / t, 1), "done": d, "total": t, "unit": {"design": "gdd", "code": "story", "art": "asset"}.get(a, "criterion")} for a, b, w, t, d in areas]
        block[-1]["phases_total"] = 6
        body = {"schema_version": 1, "date": iso(back), "percent": round(sum(a["weight"] * a["percent"] for a in block) / 100, 1), "target": "1.0", "stage": "Production", "milestone": "m3", "areas": block}
        text.append(f"## [{iso(back)}]\n\n<!-- progress:start -->\n```json\n{json.dumps(body, indent=2)}\n```\n<!-- progress:end -->\n\n" + "\n\n".join(f"### {h}\n" + "\n".join(f"- {x}" for x in xs) for h, xs in sections.items()))
    (root / "docs/CHANGELOG.md").write_text("\n\n".join(text) + "\n")
    projects.collect()


lantern_isle()
n.write_json(n.STATE / "update.json", {"t": int(NOW), "ok_at": int(NOW), "version": "demo", "kind": None, "error": None})

if __name__ == "__main__":
    n.PUBLIC.mkdir(mode=0o700, parents=True, exist_ok=True)
    panel.write_env()
    panel.build()
    n.repeat(panel.pulse, 5)
    panel.ThreadingHTTPServer(("127.0.0.1", panel.PORT), panel.Web).serve_forever()
