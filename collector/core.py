"""Shared base of the dashboard: paths, configuration, HTTP, SQLite, dates, numbers and scheduling."""
import json
import os
import re
import sqlite3
import sys
import threading
import time
import tomllib
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from i18n import CONF, LANG, T

HOME = Path.home()
TOML = CONF / "config.toml"
SECRETS = CONF / "secrets"
STATE = Path(os.environ.get("PANEL_STATE") or HOME / ".local/state/personal-panel")  # rehearsals use a copy
APP = Path(__file__).resolve().parent.parent
PUBLIC = APP / "web/data"  # served by Glance at /assets/data
BIN = f"{HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"

lock = threading.RLock()


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ── files ───────────────────────────────────────────────────────
_cfg = (None, None)


def config():
    global _cfg
    m = TOML.stat().st_mtime_ns
    if _cfg[0] != m:
        with open(TOML, "rb") as f:
            _cfg = (m, tomllib.load(f))
    return _cfg[1]


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return default


def write_file(p, txt):
    """Replaces the file in one step, readable only by its owner."""
    tmp = Path(f"{p}.{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(txt if isinstance(txt, bytes) else txt.encode())
    tmp.replace(p)


def write_json(p, obj):
    write_file(p, json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def secret(name):
    p = SECRETS / name
    return p.read_text().strip() if p.exists() else None


def query(db, sql, args=()):
    """Rows (dict) from another program's SQLite, always read-only."""
    db = Path(db)
    if not db.exists():
        return []
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=3)
    try:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


# ── HTTP ────────────────────────────────────────────────────────
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


opener = urllib.request.build_opener(NoRedirect)  # a token never follows a redirect
opener.addheaders = [("User-Agent", "personal-panel/2.0")]  # Python's default is blocked by Cloudflare


def api(url, headers=None, body=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, headers=headers or {}, data=data)
    if data:
        r.add_header("Content-Type", "application/json")
    with opener.open(r, timeout=timeout) as x:
        return json.load(x)


# ── time ────────────────────────────────────────────────────────
def epoch(v):
    """ISO 8601, seconds or milliseconds -> seconds."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else v
    v = re.sub(r"\.(\d{6})\d+", r".\1", v)
    return datetime.fromisoformat(v).timestamp()


def duration(s):
    s = max(0, int(s))
    if s < 60:
        return T("under 1 min")
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d}d {h}h" if h and d < 10 else f"{d}d" if d < 60 else T("{} months", d // 30)
    if h:
        return T("{}h {:02d}min", h, m) if m else f"{h}h"
    return f"{m} min"


def ago(t):
    s = time.time() - t
    return T("now") if s < 60 else T("{} ago", duration(s if s < 3600 else s // 3600 * 3600))


DOW = [T("Mon"), T("Tue"), T("Wed"), T("Thu"), T("Fri"), T("Sat"), T("Sun")]


def when(t):
    """Short unambiguous date: 'today 14:00', 'tomorrow 09:00', 'Mon 10:00', '01/05 10:30'."""
    x, h = datetime.fromtimestamp(t), datetime.now().date()
    q = (x.date() - h).days
    day = {0: T("today"), 1: T("tomorrow"), -1: T("yesterday")}.get(q) or (DOW[x.weekday()] if 1 < q < 7 else short_date(x, x.year != h.year and abs(q) >= 60))
    return f"{day} {x:%H:%M}"


def short_date(d, year=False):
    """Day and month in the order the language uses."""
    return d.strftime(T("%m/%d/%y") if year else T("%m/%d"))


def midnight(days=0):
    h = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return h.timestamp() + days * 86400


def span(w, end):
    """The period `w` that ends on the day `end`, and the one it is compared with: ((first, last), (first, last)).
    `w` is a number of days or "mtd", this month so far, which is compared with the same days of the previous month."""
    if w == "mtd":
        start = end.replace(day=1)
        last = start - timedelta(1)
        return (start, end), (last.replace(day=1), min(last, last.replace(day=1) + (end - start)))
    start = end - timedelta(int(w) - 1)
    return (start, end), (start - timedelta(int(w)), start - timedelta(1))


def cut(v, w, end, skip=0):
    """The part of a daily series, whose last value is the day `end`, inside a period (skip=1: the one before it)."""
    a, b = span(w, end)[skip]
    return v[max(0, len(v) - 1 - (end - a).days):max(0, len(v) - (end - b).days)]


# ── numbers ─────────────────────────────────────────────────────
def thousands(n, decimals=0):
    r = f"{n:,.{decimals}f}"
    return r if LANG == "en" else r.replace(",", "§").replace(".", ",").replace("§", ".")


def compact(n):
    for lim, unit in ((1e9, T("B")), (1e6, T("M")), (1e4, T("k"))):
        if abs(n) >= lim:
            v = n / (1e3 if lim == 1e4 else lim)
            return re.sub(r"[.,]0$", "", thousands(v, 0 if v >= 100 else 1)) + unit
    return thousands(n)


def usd(n):
    return T("${}", thousands(n, 2 if abs(n) < 1000 else 0))


def gb(n):
    v = n / 1024 ** 3
    return f"{thousands(n / 1024 ** 2)} MB" if v < .995 else f"{thousands(v, 1 if v < 10 else 0)} GB"


def strip_md(t):
    """Running text from markdown, to fit on one line. Stops before the first table."""
    t = t or ""
    tab = re.search(r"\s\|[^|\n]+\|", t)
    if tab and tab.start() > 40:
        t = t[:tab.start()]
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"^\s*(?:#+|[-*]|\d+\.)\s+", "", t, flags=re.M)
    return re.sub(r"\s+", " ", re.sub(r"\*\*|__|\x60|:?-{3,}:?|\|", " ", t)).strip()


def plural(n, one, many):
    return f"{thousands(n)} {one if n == 1 else many}"


def slug(s):
    s = s.lower()
    for a, x in zip("áàâãäéêíóôõöúüç", "aaaaaeeioooouuc"):
        s = s.replace(a, x)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


# ── scheduling ──────────────────────────────────────────────────
dirty = threading.Event()


def repeat(f, seconds):
    def loop():
        while True:
            t = time.monotonic()
            try:
                f()
            except Exception as e:
                log(f.__module__, f.__name__, repr(e))
            if f.__name__ != "pulse":
                dirty.set()
            time.sleep(max(1, seconds - (time.monotonic() - t)))
    threading.Thread(target=loop, daemon=True, name=f"{f.__module__}.{f.__name__}").start()
