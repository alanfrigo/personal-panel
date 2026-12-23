"""Infrastructure: sites, Dokploy servers, tailnet devices and this machine."""
import concurrent.futures as cf
import glob
import html
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path

import core as n

sites = {}       # url -> last check
servers = {}  # id -> Dokploy state
network = []        # tailnet devices
machine = {}
hist = {}        # url -> {30 min block: [checks, ok, ms sum, worst ms]}, 7 days
daily = {}      # url -> {day: [checks, ok, ms sum, visits timed]}, 90 days; days from before the ms was kept have only the first two
outages = []      # {u, start, end, reason}
domains = {}    # domain -> {expires, t}


# ── sites ───────────────────────────────────────────────────────
def reason(e):
    m = str(getattr(e, "reason", None) or e)
    return ("invalid certificate" if "CERTIFICATE" in m else "DNS does not resolve" if "Name or service" in m or "No address" in m or "Temporary failure" in m
            else "timed out" if "timed out" in m else "no connection")


def probe(url, body=1024, timeout=15, hops=4):
    """One full visit, timing each step. Follows the site's own redirects."""
    r = {"ok": False, "ms": None, "code": None, "hops": 0}
    start = time.monotonic()
    while True:
        u = urllib.parse.urlsplit(url)
        tls, port = u.scheme == "https", u.port or (443 if u.scheme == "https" else 80)
        s = None
        try:
            t0 = time.monotonic()
            family, kind, proto, _, dest = socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)[0]
            t1 = time.monotonic()
            s = socket.socket(family, kind, proto)
            s.settimeout(timeout)
            s.connect(dest)
            t2 = time.monotonic()
            if tls:
                ctx = ssl.create_default_context()
                ctx.set_alpn_protocols(["http/1.1"])
                s = ctx.wrap_socket(s, server_hostname=u.hostname)
                c = s.getpeercert()
                r["tls_expires"] = ssl.cert_time_to_seconds(c["notAfter"])
                r["tls_issuer"] = next((v for x in c["issuer"] for k, v in x if k == "organizationName"), None)
            t3 = time.monotonic()
            route = (u.path or "/") + (f"?{u.query}" if u.query else "")
            s.sendall((f"GET {route} HTTP/1.1\r\nHost: {u.netloc}\r\nUser-Agent: Mozilla/5.0 (personal-panel; monitor)\r\nAccept: text/html,*/*\r\n"
                       "Accept-Encoding: identity\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n").encode())
            buf = s.recv(16384)
            t4 = time.monotonic()
            while b"\r\n\r\n" not in buf and (p := s.recv(16384)):
                buf += p
            head_html, _, rest = buf.partition(b"\r\n\r\n")
            while len(rest) < body and (p := s.recv(65536)):
                rest += p
            t5 = time.monotonic()
        except Exception as e:
            r.update(code=reason(e), ms=None)
            return r
        finally:
            if s:
                s.close()
        ls = head_html.decode("latin-1").split("\r\n")
        h = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in ls[1:])}
        code = int(ls[0].split()[1])
        if code in (301, 302, 303, 307, 308) and h.get("location") and r["hops"] < hops:
            r["hops"] += 1
            url = urllib.parse.urljoin(url, h["location"])
            continue
        if h.get("x-vercel-mitigated") or h.get("cf-mitigated") or code == 429:
            r.update(ok=True, blocked=True, code=code, final=url, ip=dest[0], srv=h.get("server"))
            return r  # the host answered but blocked the automated visit: not an outage, and not a measure of the site
        phases = {"DNS": t1 - t0, "Connect": t2 - t1, "TLS": t3 - t2, "Server": t4 - t3, "Download": t5 - t4}
        r.update(code=code, ok=code < 400, ms=round((time.monotonic() - start) * 1000), final=url, ip=dest[0], srv=h.get("server"),
                 cache=h.get("cf-cache-status") or h.get("x-vercel-cache") or h.get("x-cache"), h3="h3" in h.get("alt-svc", ""),
                 phases={k: round(v * 1000) for k, v in phases.items()}, hsts="strict-transport-security" in h)
        if body > 5000:
            tx = rest.decode(errors="replace")
            t = re.search(r"<title[^>]*>(.*?)</title>", tx, re.S | re.I)
            m = re.search(r'<meta[^>]+name=["\']robots["\'][^>]*>', tx, re.I)
            d = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)', tx, re.I)
            r["page"] = {"title": html.unescape(re.sub(r"\s+", " ", t[1]).strip()) if t else None, "desc": html.unescape(d[1]) if d else None,
                        "noindex": "noindex" in (m[0].lower() if m else "") or "noindex" in h.get("x-robots-tag", "").lower(),
                        "kb": round(len(rest) / 1024), "t": time.time()}
        return r


def record(u, ok, ms):
    b, h = str(int(time.time() // 1800)), hist.setdefault(u, {})
    x = h.setdefault(b, [0, 0, 0, 0])
    if len(x) == 3:
        x.append(0)
    x[0] += 1
    if ok:
        x[1] += 1
        x[2] += ms
        x[3] = max(x[3], ms)
    for k in [k for k in h if int(k) <= int(b) - 336]:
        del h[k]
    d = daily.setdefault(u, {})
    y = d.setdefault(time.strftime("%Y-%m-%d"), [0, 0, 0, 0])
    y += [0] * (4 - len(y))
    y[0] += 1
    y[1] += ok
    if ok:
        y[2] += ms
        y[3] += 1
    while len(d) > 90:
        del d[min(d)]


def collect_sites():
    global sites
    entries = n.config().get("sites", [])

    def one(s):
        u, a = s["url"], sites.get(s["url"], {})
        if a.get("retry_at", 0) > time.time():
            return u, a  # blocked a moment ago: insisting only extends the block
        deep = time.time() - ((a.get("page") or {}).get("t") or 0) > 1800
        r = probe(u, 2_000_000 if deep else 1024)
        if not r["ok"]:  # a single failure does not count as an outage
            time.sleep(3)
            r = probe(u)
        if r.get("blocked"):
            r.update(ms=a.get("ms"), retry_at=time.time() + 290)
        for k in ("page", "tls_expires", "tls_issuer", "phases", "ip", "srv"):
            if r.get(k) is None and a.get(k) is not None:
                r[k] = a[k]
        if r["ok"] and deep and not r.get("blocked"):
            r["ms"] = r["ms"] - r["phases"]["Download"]  # full page downloaded only for analysis: keep it out of the timing
        return u, {"name": s.get("name") or u, "down_since": None if r["ok"] else a.get("down_since") or time.time(), **r}
    with cf.ThreadPoolExecutor(8) as ex:
        fresh = dict(ex.map(one, entries))
    with n.lock:
        for u, s in fresh.items():
            if not s.get("blocked"):
                record(u, s["ok"], s["ms"] or 0)
            ab = next((q for q in outages if q["u"] == u and not q["end"]), None)
            if not s["ok"] and not ab:
                outages.append({"u": u, "start": s["down_since"], "end": None, "reason": f"error {s['code']}" if isinstance(s["code"], int) else s["code"]})
            elif s["ok"] and ab:
                ab["end"] = time.time()
        for d in (hist, daily):
            for k in [k for k in d if k not in fresh]:
                del d[k]
        outages[:] = [q for q in outages if q["u"] in fresh and q["start"] > time.time() - 90 * 86400]
        sites = fresh
    n.write_json(n.STATE / "history.json", hist)
    n.write_json(n.STATE / "sites.json", {"daily": daily, "outages": outages, "domains": domains})


def registries():
    """Official registry lookup of each TLD, from IANA's list, refreshed once a month. Not every TLD has one."""
    f = n.STATE / "rdap.json"
    known = n.read_json(f, {})
    if time.time() - known.get("t", 0) > 30 * 86400:
        try:
            found = n.api("https://data.iana.org/rdap/dns.json")["services"]
            known = {"t": time.time(), "urls": {tld: urls[0] for tlds, urls in found for tld in tlds}}
            n.write_json(f, known)
        except Exception as e:
            n.log("domain registries", repr(e))
    return known.get("urls", {})


def root(url):
    h = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.").split(".")
    return ".".join(h[-3:] if len(h) > 2 and h[-1] in ("br", "uk", "pt", "au", "nz", "za", "jp") and h[-2] in ("com", "net", "org", "co", "gov") else h[-2:])


def collect_domains():
    registry = registries()
    for u in {root(s["url"]) for s in n.config().get("sites", [])}:
        a, base = domains.get(u, {}), registry.get(u.rsplit(".", 1)[-1])
        if not base or time.time() - a.get("t", 0) < 86400:
            continue
        try:
            ev = n.api(f"{base}domain/{u}").get("events", [])
            domains[u] = {"expires": next((n.epoch(e["eventDate"]) for e in ev if e["eventAction"] == "expiration"), None), "t": time.time()}
        except Exception as e:
            n.log("domain", u, repr(e))
            domains[u] = {**a, "t": time.time() - 80000}


STEP = {"24h": 1800, "7": 10800}  # seconds per cell


def slots(w):
    """Start of each cell of a period: 48 of 30 min or 56 of 3 h, the last one still open."""
    step, t0 = STEP[w], n.midnight()
    last = int(t0 + (time.time() - t0) // step * step)
    return [last - i * step for i in reversed(range({"24h": 48, "7": 56}[w]))]


def readings(u, w):
    """Visits to a site per cell of the period: [(start, checks, ok, ms sum, visits timed)]."""
    if w == "30":
        ds = [date.today() - timedelta(i) for i in range(29, -1, -1)]
        return [(datetime(d.year, d.month, d.day).timestamp(), *(daily.get(u, {}).get(d.isoformat(), []) + [0] * 4)[:4]) for d in ds]
    h, out = hist.get(u, {}), []
    for t in slots(w):
        v = [x for i in range(STEP[w] // 1800) if (x := h.get(str(t // 1800 + i)))]
        out.append((t, sum(x[0] for x in v), sum(x[1] for x in v), sum(x[2] for x in v), sum(x[1] for x in v)))
    return out


def totals(cells):
    """(checks, ok, average ms or None) of a list of readings."""
    c, o, ms, timed = (sum(x[i] for x in cells) for i in (1, 2, 3, 4))
    return c, o, ms / timed if timed else None


# ── Dokploy ─────────────────────────────────────────────────────
KINDS = {"applications": "app", "compose": "compose", "postgres": "Postgres", "mysql": "MySQL", "mariadb": "MariaDB", "mongo": "MongoDB",
         "redis": "Redis", "libsql": "libSQL"}
DATABASES = {"Postgres", "MySQL", "MariaDB", "MongoDB", "libSQL"}
slow_cache = {}  # id -> {route: (time, response)}
KEEPS = 10  # Dokploy deletes the older deploys of each service, so the counts come from a history kept here
deploy_log = {}  # id -> {"since": {service: complete from}, "d": {deploy: [service, start, status]}}, 90 days


def parse_size(s):
    m = re.match(r"([\d.]+)\s*([KMGT]?i?)B", s.strip())
    return float(m[1]) * {"": 1, "K": 1e3, "Ki": 1024, "M": 1e6, "Mi": 1024 ** 2, "G": 1e9, "Gi": 1024 ** 3, "T": 1e12, "Ti": 1024 ** 4}[m[2]] if m else 0


def collect_dokploy(d):
    base, ident = d["url"].rstrip("/"), d["id"]
    r = {"name": d.get("name") or ident, "id": ident, "url": base, "ok": False, "ms": None, "msg": None, "services": [], "deploys": [], "containers": [],
         "backups": [], "remotes": [], "disk": None, "cores": None, "version": None, "traefik": None, "t": time.time()}
    p = probe(base + "/api/health")
    if not p["ok"]:
        time.sleep(3)
        p = probe(base + "/api/health")
    r.update(ok=p["ok"], ms=p["ms"], code=p["code"])
    key = n.secret(f"{ident}.key")
    if not r["ok"]:
        return r
    if not key:
        r["msg"] = "no key"
        return r
    h, cache = {"x-api-key": key}, slow_cache.setdefault(ident, {})
    read = lambda route, t=20: n.api(f"{base}/api/{route}", h, timeout=t)

    def now_and_then(route, ttl, t=25):
        a = cache.get(route)
        if not a or time.time() - a[0] > ttl:
            try:
                a = cache[route] = (time.time(), read(route, t))
            except Exception as e:  # secondary route: keep the last reading
                n.log("dokploy", ident, route, repr(e))
                a = cache[route] = (time.time() - ttl + 120, a and a[1])
        return a[1]
    try:
        with cf.ThreadPoolExecutor(6) as ex:
            f = {k: ex.submit(read, k) for k in ("project.all", "deployment.allCentralized", "docker.getContainers")}
            g = {k: ex.submit(now_and_then, k, ttl) for k, ttl in (
                ("swarm.getContainerStats", 180), ("docker.getServerHealth", 600), ("overview.domains", 1800), ("overview.backups", 900),
                ("settings.getDokployVersion", 3600), ("settings.getTraefikOverview", 3600), ("server.all", 900))}
            proj, deps, containers = (f[k].result() for k in f)
            stats, health, hosts, bks, ver, trf, rem = (g[k].result() for k in g)
    except urllib.error.HTTPError as e:
        r["msg"] = "key rejected" if e.code in (401, 403) else f"API returned {e.code}"
        return r
    except Exception as e:
        n.log("dokploy", ident, repr(e))
        r["msg"] = "API did not respond"
        return r
    app = {}  # service -> internal name, which prefixes its containers
    for x in deps:
        a = x.get("application") or x.get("compose") or {}
        sid = x.get("applicationId") or x.get("composeId")
        if a.get("appName"):
            app[sid] = a["appName"]
        env = a.get("environment") or {}
        start, end = n.epoch(x.get("startedAt") or x["createdAt"]), n.epoch(x.get("finishedAt"))
        r["deploys"].append({"id": x["deploymentId"], "sid": sid, "service": a.get("name") or "server", "proj": (env.get("project") or {}).get("name") or "",
                             "stage": env.get("name") or "", "title": x["title"].split("\n")[0], "com": (re.search(r"Commit: (\w{7})", x.get("description") or "") or [0, None])[1],
                             "st": x["status"], "start": start, "end": end, "dur": end - start if end and start else None, "error": x.get("errorMessage")})
    r["deploys"].sort(key=lambda x: -x["start"])
    st = {s["Name"]: s for s in stats or []}
    for c in containers:
        s = st.get(c["name"])
        usage, _, lim = s["MemUsage"].partition("/") if s else ("", "", "")
        r["containers"].append({"name": c["name"], "st": c["state"], "detail": c["status"], "bad": "unhealthy" in c["status"],
                           "cpu": float(s["CPUPerc"].rstrip("%")) if s else None, "mem": parse_size(usage) if s else None, "lim": parse_size(lim) if s else None})
    owner = {}
    for x in hosts or []:
        if x.get("enabled", True):
            owner.setdefault(x["serviceOwnerId"], []).append(("https://" if x["https"] else "http://") + x["host"] + (x["path"] if x["path"] != "/" else ""))
    last_backup = {}
    for x in bks or []:
        r["backups"].append({"service": x["serviceName"], "sid": x["serviceOwnerId"], "st": x["status"], "t": n.epoch(x["createdAt"]), "dest": x.get("destinationName")})
        if x["status"] == "done":
            last_backup[x["serviceOwnerId"]] = max(last_backup.get(x["serviceOwnerId"], 0), n.epoch(x["createdAt"]))
    r["backups_since"] = min((x["t"] for x in r["backups"]), default=None)
    for pr in proj:
        for stage in pr.get("environments") or [pr]:
            for kind, label in KINDS.items():
                for s in stage.get(kind) or []:
                    sid = next((s[k] for k in s if k.endswith("Id")), None)
                    pre = app.get(sid)
                    mine = [c for c in r["containers"] if pre and (c["name"].startswith(pre + ".") or c["name"].startswith(pre + "-"))]
                    r["services"].append({"id": sid, "proj": pr["name"], "stage": stage.get("name") or "", "name": s.get("name") or label, "kind": label,
                                       "st": s.get("applicationStatus") or s.get("composeStatus"), "hosts": owner.get(sid, []), "bk": last_backup.get(sid),
                                       "containers": [c for c in mine if c["st"] == "running" or c["bad"]], "last": next((x for x in r["deploys"] if x["sid"] == sid), None)})
    if health:
        r.update(disk=health.get("disk"), cores=(health.get("resources") or {}).get("cpuCount"))
    r["cpu"] = sum(c["cpu"] or 0 for c in r["containers"]) / (r["cores"] or 1) if st else None
    r["mem"] = sum(c["mem"] or 0 for c in r["containers"]) if st else None
    r["mem_total"] = max((c["lim"] or 0 for c in r["containers"]), default=None)
    r["version"] = ver if isinstance(ver, str) else None
    r["traefik"] = {"v": trf.get("currentVersion"), "latest": trf.get("recommendedVersion") if trf.get("versionStatus") == "outdated" else None} if trf else None
    r["remotes"] = [{"name": s.get("name"), "st": s.get("serverStatus")} for s in rem or []]
    return r


def log_deploys(ident, rows):
    """Adds what Dokploy lists now. A full list with nothing known in it means some may have been missed."""
    x, by = deploy_log.setdefault(ident, {"since": {}, "d": {}}), {}
    for q in rows:
        by.setdefault(q["sid"] or "", []).append(q)
    for sid, v in by.items():
        if len(v) < KEEPS:
            x["since"].setdefault(sid, 0)
        elif sid not in x["since"] or not any(q["id"] in x["d"] for q in v):
            x["since"][sid] = int(min(q["start"] for q in v))
    x["d"].update({q["id"]: [q["sid"], int(q["start"]), q["st"]] for q in rows})
    x["d"] = {k: v for k, v in x["d"].items() if v[1] > time.time() - 90 * 86400}


def deploys(idents, w):
    """[(day, deploys, failed)] of these servers in a period."""
    (a, b), _ = n.span(w, date.today())
    c = {a + timedelta(i): [0, 0] for i in range((b - a).days + 1)}
    for i in idents:
        for _, t, st in deploy_log.get(i, {}).get("d", {}).values():
            if x := c.get(date.fromtimestamp(t)):
                x[0] += 1
                x[1] += st == "error"
    return [(d, *x) for d, x in c.items()]


def deploys_since(idents):
    """From when the count is complete; 0 = always."""
    return max((t for i in idents for t in deploy_log.get(i, {}).get("since", {}).values()), default=0)


def deploy_periods(idents):
    """The periods the history covers from start to end."""
    since = deploys_since(idents)
    return [w for w in ("7", "30", "mtd") if datetime.combine(n.span(w, date.today())[0][0], datetime.min.time()).timestamp() >= since]


def overdue(d, sid, days=3):
    """Is the next backup late? Follows the service's own rhythm (daily, weekly), with some slack."""
    ts = sorted(b["t"] for b in d["backups"] if b["sid"] == sid and b["st"] == "done")
    if not ts:
        return True
    gs = sorted(y - x for x, y in zip(ts, ts[1:]))
    return time.time() - ts[-1] > max(days * 86400, 1.5 * gs[len(gs) // 2] if gs else 0)


def without_backup(d, days=3):
    """Production databases with no recent backup recorded in Dokploy."""
    if not d["backups"] or not d["backups_since"] or d["backups_since"] > time.time() - days * 86400:
        return []
    return [s for s in d["services"] if s["kind"] in DATABASES and "prod" in (s["stage"] + s["name"]).lower() and overdue(d, s["id"], days)]


def collect_servers():
    global servers
    entries = n.config().get("dokploy", [])
    with cf.ThreadPoolExecutor(4) as ex:
        fresh = {d["id"]: r for d, r in zip(entries, ex.map(collect_dokploy, entries))}
    with n.lock:
        for k, r in fresh.items():
            r["down_since"] = None if r["ok"] else (servers.get(k) or {}).get("down_since") or time.time()
            if r["deploys"]:
                log_deploys(k, r["deploys"])
        for k in [k for k in deploy_log if k not in fresh]:
            del deploy_log[k]
        servers = fresh
    n.write_json(n.STATE / "deploys.json", deploy_log)


def where_hosted(url):
    """(server, service) in Dokploy that hosts this site, if it is one of the registered ones."""
    h = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    for d in servers.values():
        for s in d["services"]:
            if any((urllib.parse.urlsplit(x).hostname or "").removeprefix("www.") == h for x in s["hosts"]):
                return d, s
    return None


# ── tailnet ─────────────────────────────────────────────────────
def collect_network():
    global network
    j = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=15).stdout)
    out = []
    for p, me in [(j["Self"], True)] + [(p, False) for p in (j.get("Peer") or {}).values()]:
        name = p["DNSName"].split(".")[0]
        exp = n.epoch(p["KeyExpiry"]) if p.get("KeyExpiry") else None
        seen = n.epoch(p["LastSeen"]) if p.get("LastSeen") and not p["LastSeen"].startswith("0001") else None
        out.append({"name": name, "so": p["OS"], "on": p["Online"], "seen": seen, "exp": exp, "ip": (p.get("TailscaleIPs") or [""])[0], "me": me})
    out.sort(key=lambda p: (not p["me"], not p["on"], -(p["seen"] or 0), p["name"]))
    with n.lock:
        network = out


# ── this machine ────────────────────────────────────────────────
prev = {}
trend = {k: deque(maxlen=120) for k in ("cpu", "ram", "rx", "tx")}  # 1 point every 30 s = 1 hour
past = {}  # 10 min block -> [points, cpu sum, ram sum, rx sum, tx sum], 7 days
acc = []
top_procs = []


def keep(point):
    """One more point of 30 s in the long history. Time without points has no block, and stays a gap."""
    b = int(time.time() // 600)
    new = str(b) not in past
    if new:  # the previous block is closed: save it
        for k in [k for k in past if int(k) <= b - 1008]:
            del past[k]
        n.write_json(n.STATE / "machine-history.json", past)
    x = past.setdefault(str(b), [0, 0, 0, 0, 0])
    past[str(b)] = [x[0] + 1] + [round(a + v, 1) for a, v in zip(x[1:], point)]


def usage(k, w):
    """Average of cpu, ram, rx or tx per cell of a period: [(start, points, sum)]."""
    i, out = ("cpu", "ram", "rx", "tx").index(k) + 1, []
    for t in slots(w):
        v = [x for j in range(STEP[w] // 600) if (x := past.get(str(t // 600 + j)))]
        out.append((t, sum(x[0] for x in v), sum(x[i] for x in v)))
    return out


def processes():
    """Every visible process, with accumulated CPU time and memory."""
    out, page = [], os.sysconf("SC_PAGE_SIZE")
    for d in glob.glob("/proc/[0-9]*"):
        try:
            st = Path(d, "stat").read_text()
            c = st[st.rindex(")") + 2:].split()
            out.append({"pid": int(d[6:]), "comm": st[st.index("(") + 1:st.rindex(")")], "ppid": int(c[1]), "start": c[19], "dir": d,
                        "cpu": int(c[11]) + int(c[12]), "mem": int(c[21]) * page, "mine": os.stat(d).st_uid == os.getuid()})
        except (OSError, ValueError, IndexError):
            continue
    return out


def arguments(p):
    try:
        return Path(p["dir"], "cmdline").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        return []


def program_name(p):
    """A name a person would recognize: the script, in the case of node/python."""
    if p["comm"] in ("node", "MainThread", "python3", "python", "bun") or p["comm"].startswith("next-server"):
        a = [x for x in arguments(p)[1:] if x and not x.startswith("-")]
        m = re.search(r"(9router|headroom|hermes|orca|omp|claude|codex|glance|next)", " ".join(arguments(p)[:3]))
        return m[1] if m else Path(a[0]).name if a else p["comm"]
    return "chrome" if "chrome" in p["comm"] or "headless" in p["comm"] else p["comm"].split(" ")[0]


def collect_processes():
    global top_procs
    now, ps, hz = time.monotonic(), processes(), os.sysconf("SC_CLK_TCK")
    a = prev.get("ps")
    prev["ps"] = (now, {(p["pid"], p["start"]): p["cpu"] for p in ps})
    if not a:
        return
    g = {}
    for p in ps:
        x = g.setdefault(program_name(p) if p["mem"] > 30e6 or p["cpu"] > a[1].get((p["pid"], p["start"]), p["cpu"]) else p["comm"], [0, 0, 0])
        x[0] += 100 * (p["cpu"] - a[1].get((p["pid"], p["start"]), p["cpu"])) / hz / (now - a[0]) / (os.cpu_count() or 1)
        x[1] += p["mem"]
        x[2] += 1
    top = [{"name": k, "cpu": v[0], "mem": v[1], "n": v[2]} for k, v in g.items()]
    with n.lock:
        top_procs = sorted(top, key=lambda p: -(p["cpu"] * 3 + 100 * p["mem"] / machine.get("ram_total", 1e12)))[:9]


def collect_machine():
    global machine, acc
    now = time.monotonic()
    ls = Path("/proc/stat").read_text().splitlines()
    cpus = {}
    for l in ls:
        if l.startswith("cpu"):
            v = [int(x) for x in l.split()[1:9]]
            cpus[l.split()[0]] = (sum(v), v[3] + v[4])
    pct = {}
    for k, (tot, idle) in cpus.items():
        a = prev.get("cpu", {}).get(k)
        if a and tot > a[0]:
            pct[k] = max(0, 100 * (1 - (idle - a[1]) / (tot - a[0])))
    net = [0, 0]
    for l in Path("/proc/net/dev").read_text().splitlines()[2:]:
        k, _, v = l.partition(":")
        if not re.match(r"lo|tailscale|docker|br-|veth", k.strip()):
            v = v.split()
            net[0] += int(v[0])
            net[1] += int(v[8])
    dt = now - prev.get("t", now)
    rx, tx = ((net[i] - prev["net"][i]) / dt for i in (0, 1)) if dt else (0, 0)
    prev.update(cpu=cpus, net=net, t=now)
    m = {l.split(":")[0]: int(l.split()[1]) * 1024 for l in Path("/proc/meminfo").read_text().splitlines()}
    used = m["MemTotal"] - m["MemAvailable"]
    disk_pct = shutil.disk_usage("/")
    if "cpu" in pct:
        acc.append((pct["cpu"], 100 * used / m["MemTotal"], rx, tx))
        if len(acc) == 6:
            point = [round(sum(a[i] for a in acc) / 6, 1) for i in range(4)]
            for k, v in zip(("cpu", "ram", "rx", "tx"), point):
                trend[k].append(v)
            with n.lock:
                keep(point)
            acc = []
            if len(trend["cpu"]) % 4 == 0 or len(trend["cpu"]) == 120:
                n.write_json(n.STATE / "machine.json", {"t": time.time(), "s": {k: list(v) for k, v in trend.items()}})
    with n.lock:
        machine = {**{k: machine.get(k) for k in ("updates", "security", "reboot", "failures", "kernel")}, "cpu": pct.get("cpu"), "per_core": [pct.get(f"cpu{i}", 0) for i in range(os.cpu_count())],
                   "ram": 100 * used / m["MemTotal"], "ram_used": used, "ram_total": m["MemTotal"], "cache": m["Cached"] + m["Buffers"],
                   "swap_used": m["SwapTotal"] - m["SwapFree"], "swap_total": m["SwapTotal"], "disk_pct": 100 * disk_pct.used / (disk_pct.used + disk_pct.free), "disk_used": disk_pct.used, "disk_free": disk_pct.free, "disk_total": disk_pct.total,
                   "load_avg": os.getloadavg(), "cores": os.cpu_count(), "rx": rx, "tx": tx, "up": float(Path("/proc/uptime").read_text().split()[0])}


def collect_system():
    """Pending updates and failed services."""
    try:
        t = Path("/var/lib/update-notifier/updates-available").read_text()
    except OSError:
        t = ""
    updates = re.search(r"(\d+) updates? can be applied", t)
    security = re.search(r"(\d+) of these updates (?:is|are)", t)
    failures = []
    for a in ([], ["--user"]):
        r = subprocess.run(["systemctl", *a, "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=15).stdout
        failures += [l.split()[0] for l in r.splitlines() if l.strip()]
    with n.lock:
        machine.update(updates=int(updates[1]) if updates else 0, security=int(security[1]) if security else 0, failures=failures, kernel=os.uname().release,
                       reboot=Path("/var/run/reboot-required").exists())


def load():
    hist.update(n.read_json(n.STATE / "history.json", {}))
    x = n.read_json(n.STATE / "sites.json", {})
    daily.update(x.get("daily", {}))
    outages.extend(x.get("outages", []))
    domains.update(x.get("domains", {}))
    x = n.read_json(n.STATE / "machine.json", {})
    if time.time() - x.get("t", 0) < 600:
        for k, v in x["s"].items():
            trend[k].extend(v)
    lim = time.time() // 600 - 1008
    past.update({k: v for k, v in n.read_json(n.STATE / "machine-history.json", {}).items() if int(k) > lim})
    deploy_log.update(n.read_json(n.STATE / "deploys.json", {}))
    if not daily:  # first run: reuse the 24 h history that already existed
        for u, h in hist.items():
            for b, v in h.items():
                y = daily.setdefault(u, {}).setdefault(time.strftime("%Y-%m-%d", time.localtime(int(b) * 1800)), [0, 0])
                y[0] += v[0]
                y[1] += v[1]
    for u, days in daily.items():  # days kept before the ms was: take it from the 30 min blocks, where they still exist
        for d, y in days.items():
            if len(y) < 4:
                v = [x for b, x in hist.get(u, {}).items() if time.strftime("%Y-%m-%d", time.localtime(int(b) * 1800)) == d]
                y += [sum(x[2] for x in v), sum(x[1] for x in v)]
