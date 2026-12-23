#!/usr/bin/env -S python3 -I
"""Looks for this machine's personal data in the versioned files and in the whole git history.

Compares them with the configuration, keys, the live dashboard's search, the tailnet and the machine name.
Shows where it found something; for keys, never the value. Exits with 1 if it finds anything.
"""
import json
import re
import socket
import subprocess
import sys
import tomllib
import urllib.parse
from pathlib import Path

H, R = Path.home(), Path(__file__).resolve().parent.parent
CONF, STATE = H / ".config/personal-panel", H / ".local/state/personal-panel"
GENERIC = set("""panel personal-panel name names sites accounts domain server servers main personal work company production staging principal
    agents code infra today session sessions account site bot bots project claude codex antigravity gemini hermes orca omp 9router glance dokploy raptive google calendar trabalho pessoal
    github tailscale linux ubuntu windows android iphone macos localhost page postgres postgresql mysql redis nginx .hermes home""".split())
GENERIC |= {"early access", "vertical slice", "first playable", "walking skeleton"}  # stages any game has
for p in (R / "locales").glob("*.json"):  # the dashboard's own titles
    GENERIC |= {t.lower() for kv in json.loads(p.read_text()).items() for t in kv}
SERVICES = re.compile(r"(^|\.)(googleapis|google|github|githubusercontent|anthropic|openai|chatgpt|raptive|tailscale|npmjs|gserviceaccount|w3|example)\.(com|org|net)$")
personal, keys = set(), set()


def git(*a):
    return subprocess.run(["git", "-C", R, *a], capture_output=True, check=True).stdout.decode(errors="replace")


def texts(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from texts(v)
    elif isinstance(o, list):
        for v in o:
            yield from texts(v)
    elif isinstance(o, str):
        yield o


def read(p, f=json.loads):
    try:
        return f(p.read_text(errors="replace"))
    except (OSError, ValueError):
        return {}


def add(t):
    """The text and the pieces that identify someone: domain, e-mail, IP."""
    personal.add(t.strip())
    for m in re.findall(r"[\w.+-]+@[\w.-]+|(?:[\w-]+\.)+[a-z]{2,}|\d+\.\d+\.\d+\.\d+", t):
        if not SERVICES.search(m.split("@")[-1]):
            personal.update((m, *(x for x in m.split("@")[0].split(".")[:-1])))


conf = read(CONF / "config.toml", tomllib.loads)
for t in [*texts({k: v for k, v in conf.items() if k != "language"}), *conf.get("accounts", {}).get("names", {})]:
    add(t)
for x in read(H / ".local/share/personal-panel/web/data/search.json") or []:
    if len(x[2].split("/")) > 1 and "#" in x[2] and not x[2].startswith("/projects"):  # projects come below, without one-word names
        add(x[0])
for x in (read(STATE / "code.json") or {}).get("repos", []):
    personal.update((x["name"], x["org"]))
for c in (read(STATE / "agenda.json") or {}).values():  # titles, places and people of the calendars
    for ev in c.get("events", []):
        personal.update(t for t in (ev["title"].strip(), *ev["place"].split("\n"), ev["by"]) if len(t) > 7)
        keys.update(re.findall(r"[\w-]{10,}", ev["link"].partition("//")[2].partition("/")[2]))
for p in (CONF / "secrets").glob("calendar-*.url"):  # each stretch of the link gives it away, as do the addresses in it
    u = urllib.parse.unquote(p.read_text().strip())
    keys.update(x for x in u.split("/")[3:] if len(x) >= 16)
    for m in re.findall(r"[\w.+-]+@[\w.-]+", u):
        personal.add(m)
        if not re.search(r"@(gmail|outlook|hotmail|icloud|yahoo)\.", m):
            personal.add(m.split("@")[1])
for p in conf.get("projects", []):  # what the followed projects say about themselves
    x = (read(STATE / "projects.json") or {}).get(p.get("id"), {})
    personal.update((p.get("id", ""), Path(p.get("path", "")).name))
    personal.update(m["name"] for m in x.get("milestones", []) if len(m["name"]) > 7)
    personal.update(t for g in x.get("stories", []) for t in (g["name"], *(i[1] for i in g["items"])) if len(t) > 11)
    try:
        add(subprocess.run(["git", "-C", Path(p["path"]).expanduser(), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10).stdout.strip())
    except (OSError, KeyError, subprocess.TimeoutExpired):
        pass
personal.add(socket.gethostname())
try:
    ts = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, timeout=10).stdout)
    personal.add(ts.get("MagicDNSSuffix", ""))
    for m in [ts["Self"], *(ts.get("Peer") or {}).values()]:
        personal.update((m["HostName"], m["DNSName"].split(".")[0], *(m.get("TailscaleIPs") or [])))
except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
    pass
for d in ("secrets", "accounts"):
    for p in (CONF / d).rglob("*"):
        if p.is_file():
            for t in texts(read(p) or p.read_text(errors="replace")):
                keys.update(x for x in re.findall(r"[\w\-.=+/@]{16,}", t) if re.search(r"\d", x) and "googleapis.com" not in x)

owner = re.sub(r".*[:/]([^/]+)/[^/]+$", r"\1", git("config", "--default", "", "remote.origin.url").strip()).lower()  # part of the repository address
personal = {t.lower() for t in personal if len(t) >= 4 and t.lower() not in GENERIC | {owner} and not t.isdigit()}
words = {t: set(re.findall(r"\w+", t)) for t in personal}
PATTERN = re.compile(r"(?<![a-z])sk-[\w\-]{16,}|gh[pousr]_\w{20,}|ya29\.|eyJ[\w\-]{20,}|-----BEGIN [A-Z ]*PRIVATE|AIza[\w\-]{30,}")
found = []


def look(where, text):
    here = set(re.findall(r"\w+", text.lower()))  # only the terms whose every word is in the text are worth searching
    near = sorted((t for t, w in words.items() if w <= here), key=len, reverse=True)
    target = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, near)) + r")(?![\w-])") if near else None
    for i, line in enumerate(text.split("\n"), 1):
        if target and (m := target.search(line.lower())):
            found.append(f"{where}:{i}: {m[1]}")
        if PATTERN.search(line) or any(k in line for k in keys):
            found.append(f"{where}:{i}: KEY")


for f in git("ls-files", "-co", "--exclude-standard").split("\n"):
    if f and (R / f).is_file():
        look(f, f + "\n" + (R / f).read_bytes().decode(errors="replace"))
if git("rev-list", "--all", "-n1"):
    seen = set()
    for l in git("rev-list", "--all", "--objects").split("\n"):
        h, _, name = l.partition(" ")
        if name and h not in seen and git("cat-file", "-t", h).strip() == "blob":
            seen.add(h)
            look(f"history {h[:7]} {name}", git("cat-file", "blob", h))
    look("commits", git("log", "--all", "--format=%an %s %b"))
    for e in set(git("log", "--all", "--format=%ae%n%ce").split()):
        if not e.endswith(("@users.noreply.github.com", "noreply@github.com")):
            found.append(f"commits: author e-mail {e}")
print(f"{len(personal)} personal terms and {len(keys)} keys compared.")
print("\n".join(found) or "No personal data found.")
sys.exit(bool(found))
