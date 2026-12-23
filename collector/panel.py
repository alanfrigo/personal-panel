#!/usr/bin/python3
"""Collector: gathers everything and hands it to Glance at 127.0.0.1:8091. It is also the `panel` command."""
import getpass
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agenda  # noqa: E402
import agents  # noqa: E402
import i18n  # noqa: E402
import github  # noqa: E402
import ai  # noqa: E402
import infra  # noqa: E402
import core as n  # noqa: E402
import projects  # noqa: E402
from i18n import T  # noqa: E402
import seo  # noqa: E402
import pages  # noqa: E402

PORT = int(os.environ.get("PANEL_PORT", 8091))

# ── rendered pages ──────────────────────────────────────────────
rendered = {}  # page -> (fingerprint, HTML)
VOLATILE = re.compile(r'(<time data-(?:t="\d+"|in="\d+" data-out="\d+")>)[^<]*|data-s="[^"]*"|--x:[\d.]+|<b>\d\d:\d\d</b></div></div><div class="axis"|(data-v="\w+">)[^<]*|(data-rt="[^"]+">)\d+|(data-rtm="[^"]+"[^>]*>)(?:<i [^>]*></i>)*')
FAILED = f'<div class="screen" data-h="failed"><header class="hero"><div class="speech"><h1>{T("This page failed")}</h1><p>{T("See why with: {}", "journalctl --user -u personal-panel -n 50")}</p></div></header></div>'


def build():
    """Renders the pages again. The fingerprint ignores what the browser updates on its own."""
    built = []
    for name, f in pages.PAGES.items():
        try:
            with n.lock:
                h = f()
        except Exception:
            import traceback
            n.log("screen", name, traceback.format_exc())
            rendered.setdefault(name, ("failed", FAILED))
            continue
        d = hashlib.blake2b(VOLATILE.sub("", h).encode(), digest_size=8).hexdigest()
        fresh = h.replace('<div class="screen"', f'<div class="screen" data-h="{d}"', 1)
        if rendered.get(name, ("",))[0] != d:  # Glance does not compress: on updates the browser reads this copy
            n.write_file(n.PUBLIC / f"{name}.gz", gzip.compress(fresh.encode(), 6))
        rendered[name] = (d, fresh)
        built.append((name, h))
    entries = [[t, a, f"/{p}", T("page")] for t, a, p in ((T("Today"), "today", "today"), (T("AI"), "ai", "ai"), (T("Agents"), "agents", "agents"), ("Infra", "infra", "infra"), (T("Code"), "code", "code"), ("SEO", "seo", "seo"), (T("Projects"), "projects", "projects"))]
    text = lambda x: pages.seo.unescape(re.sub(r"<[^>]+>", " ", x)).strip()
    for name, h in built:
        label = {"ai": T("AI"), "agents": T("Agents"), "infra": "Infra", "code": T("Code"), "projects": T("Projects")}.get(name)
        if label:
            entries += [[re.sub(r"\s+", " ", text(t)), name, f"/{name}#{i}", label] for i, t in re.findall(r'<template id="([^"]+)"[^>]*><header><h2>(.*?)</h2>', h) + re.findall(r'<section class="b [^"]*" id="([^"]+)"><header><h2>(.*?)</h2>', h)]
        if name == "seo":
            entries += [[f"{s['name']}: {t}", "seo", f"/seo?site={s['id']}&part={k}", "SEO"] for s in seo.sites() for k, t in pages.seo_parts.get(s["id"], [])]
    first = {}
    for ev in pages.calendar_events()[1]:  # of a series, only the next one
        if ev["e"] > time.time():
            first.setdefault((ev["title"], ev["series"] or ev["s"]), ev)
    entries += [[f"{pages.event_title(ev)}, {n.when(ev['s'])}", "calendar", f"/today#event-{ev['id']}", T("Calendar")] for ev in first.values()]
    n.write_json(n.PUBLIC / "search.json", entries)
    with n.lock:
        news = pages.news()
    n.write_json(n.PUBLIC / "news.json", news)


def pulse():
    """Small file the browser reads every 5 s: live values and the fingerprint of each page."""
    if n.dirty.is_set() or not rendered:
        n.dirty.clear()
        build()
    infra.collect_machine()
    m = infra.machine
    n.write_json(n.PUBLIC / "live.json", {
        "t": int(time.time()), "h": {k: v[0] for k, v in rendered.items()}, "rt": {k: {"n": v["n"], "min": v["min"]} for k, v in seo.live.items()}, "ev": agenda.reminders(),
        "m": {"cpu": round(m["cpu"] or 0, 1), "ram": round(m["ram"], 1), "rx": round(m["rx"]), "tx": round(m["tx"]), "per_core": [round(x) for x in m["per_core"]]}})


class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.split("?")[0].strip("/")
        if name not in pages.PAGES:
            return self.send_error(404)
        body = rendered.get(name, ("", FAILED))[1].encode()
        self.send_response(200)
        self.send_header("Widget-Content-Type", "html")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def serve():
    n.STATE.mkdir(parents=True, exist_ok=True)
    n.PUBLIC.mkdir(mode=0o700, parents=True, exist_ok=True)
    for m in (ai, infra, agents, github, seo, agenda, projects):
        m.load()
    infra.collect_machine()
    try:
        agents.collect_bots()  # names the bot folders before the logs are first read
    except Exception as e:
        n.log("bots", repr(e))
    build()
    for f, s in ((ai.collect_accounts, 180), (ai.collect_usage, 30), (ai.collect_router, 30), (agents.collect_live, 10), (agents.collect_bots, 30), (agents.collect_versions, 6 * 3600),
                 (infra.collect_sites, 60), (infra.collect_domains, 6 * 3600), (infra.collect_servers, 60), (infra.collect_network, 60), (infra.collect_processes, 30), (infra.collect_system, 600),
                 (github.collect, 300), (agenda.collect, 300), (projects.collect, 300), (seo.collect, 60), (seo.collect_live, 60)):
        n.repeat(f, s)
    n.repeat(pulse, 5)
    ThreadingHTTPServer(("127.0.0.1", PORT), Web).serve_forever()


# ── command line ────────────────────────────────────────────────
HELP = T("""panel: manages the dashboard

  panel account <claude|codex|antigravity> <name>  signs in to one more account and tracks its quota
  panel site <url> [name]                          adds a site to monitor
  panel dokploy <id> <url> [name]                  adds a Dokploy server and asks for its key
  panel key <id>                                   saves or replaces a Dokploy key
  panel seo <domain> [name]                        tracks one more site on the SEO page
  panel calendar <name>                            adds a calendar by its .ics link, or replaces the link
  panel project <folder> [name]                    follows a project by the progress in its changelog
  panel connect google <key.json>                  Search Console + Analytics (service account)
  panel connect bing                               Bing Webmaster Tools
  panel connect raptive                            Raptive Creator API
  panel connect mcp <id>                           the site's own MCP, to see scheduled posts
  panel language <{}>                        changes the language
  panel edit                                       opens the configuration
  panel restart                                    collects everything again now
  panel update                                     gets the new version from GitHub now (it is automatic anyway)
  panel doctor                                     checks installation, connections and keys
""", "|".join(i18n.LANGUAGES))


def append_config(txt):
    before = n.TOML.read_text()
    fresh = before.rstrip() + "\n\n" + txt
    tomllib.loads(fresh)
    n.TOML.write_text(fresh)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or sys.exit(T("Invalid name."))


def restart(*also):
    subprocess.run(["systemctl", "--user", "restart", "personal-panel.service", *also], check=True)


def write_env():
    """What Glance needs to know: version (busts the browser cache), language and page names."""
    v = subprocess.run(["git", "-C", str(n.APP), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "0"
    names = {"TODAY": T("Today"), "AI": T("AI"), "AGENTS": T("Agents"), "INFRA": "Infra", "CODE": T("Code"), "PROJECTS": T("Projects"), "SEO": "SEO"}
    n.write_file(n.STATE / "glance.env", f"PANEL_VERSION={v}\nPANEL_LANG={n.LANG}\nPANEL_NAME={T('Panel')}\n" + "".join(f'NAV_{k}="{x}"\n' for k, x in names.items()))


def set_language(code):
    new = i18n.match(code) or sys.exit(T("Available languages: {}", ", ".join(i18n.LANGUAGES)))
    txt = n.TOML.read_text()
    line = f'language = "{new}"'
    m = re.search(r"^language\s*=.*$", txt.split("\n[")[0], re.M)
    txt = txt[:m.start()] + line + txt[m.end():] if m else line + "\n\n" + txt
    tomllib.loads(txt)
    n.TOML.write_text(txt)
    subprocess.run([sys.executable, "-I", __file__, "env"], check=True)  # a new process, so it speaks the new language
    restart("personal-panel-glance.service")
    print(line)


def store_secret(name, txt):
    fd = os.open(n.SECRETS / name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, txt.encode())
    os.close(fd)


def connect(a):
    """Checks the credential against the service; if it fails, the previous one comes back."""
    if a[0] == "google" and len(a) == 2:
        name, txt = "google.json", Path(a[1]).expanduser().read_text()
        c = json.loads(txt)
        if c.get("type") != "service_account":
            sys.exit(T("This JSON is not a service account key (type: service_account)."))
        try_it = lambda: [e["siteUrl"] for e in n.api("https://www.googleapis.com/webmasters/v3/sites", seo.google_h()).get("siteEntry", [])]
        hint = T("Give {} read access in Search Console and Analytics.", c['client_email'])
    elif a == ["bing"]:
        name = "bing.key"
        print(T("In Bing Webmaster Tools: Settings, API access, API key."))
        txt = getpass.getpass(T("Paste the key (hidden while typing): ")).strip()
        try_it = lambda: [seo.domain(x["Url"]) for x in seo.bing("GetUserSites", txt) if x.get("IsVerified")]
        hint = ""
    elif a == ["raptive"]:
        name = "raptive.key"
        txt = input("Client ID: ").strip() + ":" + getpass.getpass(T("Client Secret (hidden while typing): ")).strip()
        try_it = lambda: [s["name"] for s in n.api(seo.RAPTIVE + "/creator-api/v1/sites", seo.raptive_h())["data"]]
        hint = ""
    elif a[0] == "mcp" and len(a) == 2:
        s = next((x for x in seo.sites() if x["id"] == a[1] and x.get("mcp")), None) or sys.exit(T("There is no site {} with mcp in the configuration.", a[1]))
        name = f"mcp-{a[1]}.key"
        print(T("Create the token in the admin area of {}", s['domain']))
        txt = getpass.getpass(T("Paste the token (hidden while typing): ")).strip()
        try_it = lambda: [T("{} posts read", len(seo.Mcp(s['mcp'], txt).use('studio_list_items', section='posts')['items']))]
        hint = ""
    else:
        return print(HELP)
    before = n.secret(name)
    store_secret(name, txt)
    try:
        hits = try_it()
    except Exception as e:
        store_secret(name, before) if before else (n.SECRETS / name).unlink()
        detail = f"{e.code} {e.read(300).decode(errors='replace')}" if isinstance(e, urllib.error.HTTPError) else e
        sys.exit(T("It did not work, nothing was saved: {}", detail))
    print(T("Connected:"), ", ".join(hits) or T("no site visible yet."))
    if hint:
        print(hint)
    restart()


def add_calendar(name):
    """Checks the link before saving it. The link is a key: hidden while typing, kept in secrets/, never in the configuration."""
    ident = slug(name)
    print(T("Google: Settings, the calendar, \"Secret address in iCal format\". Outlook: Settings, Calendar, Shared calendars, Publish, ICS link."))
    url = getpass.getpass(T("Paste the link (hidden while typing): ")).strip()
    try:
        q = len(agenda.expand(agenda.fetch(url), *agenda.window()))
    except (ValueError, RuntimeError) as e:
        sys.exit(T("It did not work, nothing was saved: {}", i18n.L(str(e))))
    store_secret(f"calendar-{ident}.url", agenda.address(url))
    if ident not in [c["id"] for c in agenda.configured()]:
        append_config(f"[[calendars]]\nid = {json.dumps(ident)}\nname = {json.dumps(name, ensure_ascii=False)}\n")
    restart()
    print(T("Calendar {} connected: {} from last week to the next four months.", name, n.plural(q, T("event"), T("events"))))


def add_project(folder, name):
    """Checks that the folder has a changelog with progress before saving it."""
    path = Path(folder).expanduser().resolve()
    ident = slug(name or path.name)
    home = f"~/{path.relative_to(n.HOME)}" if path.is_relative_to(n.HOME) else str(path)
    if ident in [p["id"] for p in projects.configured()]:
        sys.exit(T("There is already a project called {}.", ident))
    try:
        x = projects.read({"id": ident, "path": str(path)})
    except (OSError, RuntimeError, ValueError) as e:
        sys.exit(T("It did not work, nothing was saved: {}", i18n.L(str(e))))
    append_config(f"[[projects]]\nid = {json.dumps(ident)}\nname = {json.dumps(name or path.name, ensure_ascii=False)}\npath = {json.dumps(home, ensure_ascii=False)}\n")
    restart()
    print(T("{} followed: {} ready. Cover and artwork are options in the configuration.", name or path.name, pages.pct(x["entries"][0]["progress"]["percent"])))


def ask_key(ident):
    d = next((x for x in n.config().get("dokploy", []) if x["id"] == ident), None) or sys.exit(T("There is no Dokploy with id {}.", ident))
    print(T("In Dokploy ({}): Settings > Profile > API/CLI Keys > Generate.", d['url']))
    key = getpass.getpass(T("Paste the key (hidden while typing): ")).strip()
    try:
        q = len(n.api(d["url"].rstrip("/") + "/api/project.all", {"x-api-key": key}))
    except urllib.error.HTTPError as e:
        sys.exit(T("Dokploy rejected the key ({}). Nothing was saved.", e.code))
    store_secret(f"{ident}.key", key)
    print(T("Valid key, {} projects found.", q))
    restart()


def doctor():
    """Checks what is installed and connected. Read-only; never shows keys."""
    H = n.HOME
    ok = lambda c, t, hint="": print(f"  {'✓' if c else '✗'} {t}" + (f"\n      {hint}" if hint and not c else ""))
    op = lambda c, t, hint="": print(f"  {'✓' if c else '·'} {t}" + (f"  ({hint})" if hint and not c else ""))

    def run_cmd(*c):
        try:
            r = subprocess.run(c, capture_output=True, text=True, timeout=20, env={**os.environ, "PATH": n.BIN})
            return r.returncode == 0, r.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return False, ""
    print(T("Installation"))
    ok(sys.version_info >= (3, 12), f"Python {sys.version.split()[0]}", T("needs 3.12 or newer"))
    for u in ("personal-panel.service", "personal-panel-glance.service", "personal-panel-update.timer"):
        ok(run_cmd("systemctl", "--user", "is-active", u)[0], u, f"systemctl --user status {u}")
    ok("yes" in run_cmd("loginctl", "show-user", os.environ.get("USER") or str(os.getuid()), "-p", "Linger")[1], T("keeps running with no open session"), "loginctl enable-linger")
    at = n.read_json(n.STATE / "update.json", {})
    ok(at and not at.get("error"), T("automatic updates: version {}", at.get('version', '?')), T(*at["error"]) if at.get("error") else T("has not run yet"))
    ok(n.TOML.exists(), T("configuration at {}", n.TOML), T("copy config/config.example.toml there"))
    s = run_cmd("tailscale", "serve", "status")[1]
    op("127.0.0.1:8090" in s, T("published on the tailnet"), "tailscale serve --bg --https=8443 http://127.0.0.1:8090")
    print("\n" + T("Connections"))
    op(run_cmd("gh", "auth", "status")[0], "GitHub", "gh auth login")
    try:
        import cryptography  # noqa: F401
        cr = True
    except ImportError:
        cr = False
    if n.secret("google.json"):
        ok(cr, T("Google (Search Console and Analytics)"), T("the python3-cryptography package is missing"))
    else:
        op(False, T("Google (Search Console and Analytics)"), "panel connect google <key.json>")
    op(n.secret("bing.key"), "Bing Webmaster Tools", "panel connect bing")
    op(n.secret("raptive.key"), "Raptive", "panel connect raptive")
    for c in agenda.configured():
        op(n.secret(f"calendar-{c['id']}.url"), T("Calendar {}", c.get("name") or c["id"]), f"panel calendar {c['id']}")
    for p in projects.configured():
        op(Path(p["path"]).expanduser().is_dir(), T("Project {}", p.get("name") or p["id"]), T("not found"))
    for d in n.config().get("dokploy", []):
        op(n.secret(f"{d['id']}.key"), f"Dokploy {d.get('name') or d['id']}", f"panel key {d['id']}")
    for x in n.config().get("seo", []):
        if x.get("mcp"):
            op(n.secret(f"mcp-{x['id']}.key"), f"MCP {x.get('name') or x['id']}", f"panel connect mcp {x['id']}")
    print("\n" + T("Sources on this machine (optional)"))
    for t, p in (("Claude Code", ".claude/.credentials.json"), ("Codex", ".codex/auth.json"), ("Antigravity", ".gemini/antigravity-cli"), ("9router", ".9router/db/data.sqlite"),
                 ("Orca", ".orca"), ("Hermes", ".hermes/state.db"), ("OMP", ".omp/agent/sessions")):
        op((H / p).exists(), t, T("not found"))


def main(a):
    if a == ["serve"]:
        return serve()
    if a == ["env"]:
        return write_env()
    if len(a) == 2 and a[0] == "language":
        return set_language(a[1])
    if len(a) >= 3 and a[0] == "account" and a[1] in ai.PROV:
        prov, name = a[1], " ".join(a[2:])
        folder = n.CONF / "accounts" / f"{prov}-{slug(name)}"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        var, cmd = {"claude": ("CLAUDE_CONFIG_DIR", ["claude", "auth", "login"]),
                    "codex": ("CODEX_HOME", ["codex", "login"]),
                    "antigravity": ("HOME", ["agy", "login"])}[prov]
        subprocess.run(cmd, env={**os.environ, "PATH": n.BIN, var: str(folder)})
        if not ai.folder_login(prov, folder):
            sys.exit(T("The login was not completed. Nothing was added."))
        if str(folder) not in [str(Path(e["folder"]).expanduser()) for e in n.config().get("accounts", {}).get("extra", [])]:
            append_config(f"[[accounts.extra]]\nprovider = {json.dumps(prov)}\nname = {json.dumps(name, ensure_ascii=False)}\nfolder = {json.dumps(str(folder))}\n")
        restart()
        return print(T("Account {} added.", name))
    if len(a) >= 2 and a[0] == "site":
        url = a[1] if "://" in a[1] else "https://" + a[1]
        name = " ".join(a[2:]) or url.split("://")[1].strip("/")
        append_config(f"[[sites]]\nname = {json.dumps(name, ensure_ascii=False)}\nurl = {json.dumps(url)}\n")
        return print(T("{} added. It shows up within 1 minute.", name))
    if len(a) >= 3 and a[0] == "dokploy":
        ident = slug(a[1])
        append_config(f"[[dokploy]]\nid = {json.dumps(ident)}\nname = {json.dumps(' '.join(a[3:]) or a[1], ensure_ascii=False)}\nurl = {json.dumps(a[2])}\n")
        return ask_key(ident)
    if len(a) == 2 and a[0] == "key":
        return ask_key(a[1])
    if len(a) >= 2 and a[0] == "connect":
        return connect(a[1:])
    if len(a) >= 2 and a[0] == "seo":
        d = seo.domain(a[1])
        append_config(f"[[seo]]\nid = {json.dumps(slug(d.split('.')[0]))}\nname = {json.dumps(' '.join(a[2:]) or d, ensure_ascii=False)}\ndomain = {json.dumps(d)}\n")
        return print(T("{} added to the SEO page.", d))
    if len(a) >= 2 and a[0] == "calendar":
        return add_calendar(" ".join(a[1:]))
    if len(a) >= 2 and a[0] == "project":
        return add_project(a[1], " ".join(a[2:]))
    if a == ["edit"]:
        return subprocess.run([os.environ.get("EDITOR", "nano"), str(n.TOML)]).returncode
    if a == ["restart"]:
        return restart()
    if a == ["update"]:
        return subprocess.run(["bash", str(n.APP / "scripts/update.sh"), "--now"]).returncode
    if a == ["doctor"]:
        return doctor()
    print(HELP)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
