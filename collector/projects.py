"""Projects in development: progress from the changelog, milestones, stories and artwork.

The changelog carries a machine-readable block per entry (docs/projects.md). The project folder is only read. When its
remote has commits the folder lacks, a small copy kept in the dashboard's own state is read instead.
"""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import time
from datetime import date
from pathlib import Path

import core as n

FILE = n.STATE / "projects.json"
COPIES = n.STATE / "projects"
IMAGES = n.PUBLIC / "projects"
CHANGELOGS = ("docs/CHANGELOG.md", "CHANGELOG.md")
BLOCK = re.compile(r"<!-- progress:start -->\s*```json\s*(.*?)```\s*<!-- progress:end -->", re.S)
ENTRY = re.compile(r"^## \[?(\d{4}-\d{2}-\d{2})\]?.*$", re.M)
STATUS = (("done", r"complete|done"), ("doing", r"in progress|in review|review"), ("blocked", r"blocked"))
MAX_IMAGE, MAX_IMAGES = 4 << 20, 40

data = {}  # id -> what the page draws


def configured():
    return [p for p in n.config().get("projects", []) if p.get("id") and p.get("path")]


def load():
    data.update(n.read_json(FILE, {}))


# ── where to read from ──────────────────────────────────────────
def git(folder, *a, timeout=60):
    """Never asks for a password, never runs the project's hooks. The address (it may carry a token) stays out of errors."""
    env = {**os.environ, "PATH": n.BIN, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_OPTIONAL_LOCKS": "0"}
    r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(folder), *a], capture_output=True, text=True, timeout=timeout, env=env)
    if r.returncode:
        raise RuntimeError(f"git {a[0]} failed")
    return r.stdout.strip()


def wanted(p):
    """What the copy needs to have, as sparse-checkout patterns."""
    paths = [p["changelog"]] if p.get("changelog") else [*CHANGELOGS]
    paths += [p.get("milestones", "production/milestones") + "/*.md", p.get("stories", "production/epics") + "/*/*.md", p.get("cover"), p.get("cover_night"), *p.get("gallery", [])]
    return ["/" + x.lstrip("/") for x in paths if x]


def source(p):
    """The folder, or the copy when the remote is ahead: (path, commit, error)."""
    folder = Path(p["path"]).expanduser()
    if not folder.is_dir():
        raise RuntimeError("the project folder is missing")
    try:
        here, url = git(folder, "rev-parse", "HEAD"), git(folder, "remote", "get-url", "origin")
    except (RuntimeError, subprocess.TimeoutExpired):
        return folder, "", None  # no git or no remote: the folder is all there is
    copy = COPIES / p["id"]
    try:
        there = git(folder, "ls-remote", "origin", "HEAD", timeout=30).split()[0]
        try:
            git(folder, "merge-base", "--is-ancestor", there, here)
            return folder, here, None
        except RuntimeError:
            pass  # the remote has something the folder does not
        if not (copy / ".git").exists():
            shutil.rmtree(copy, ignore_errors=True)
            COPIES.mkdir(mode=0o700, parents=True, exist_ok=True)
            git(COPIES, "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", "--no-tags", url, p["id"], timeout=600)
        git(copy, "sparse-checkout", "set", "--no-cone", *wanted(p), timeout=600)
        if git(copy, "rev-parse", "HEAD") != there:
            git(copy, "fetch", "-q", "--depth", "1", "--no-tags", "origin", "HEAD", timeout=600)
            git(copy, "reset", "-q", "--hard", "FETCH_HEAD", timeout=600)
        return copy, there, None
    except (RuntimeError, IndexError, subprocess.TimeoutExpired):
        last = copy if data.get(p["id"], {}).get("copy") and (copy / ".git").exists() else folder
        return last, "", "the remote did not answer"


# ── reading ─────────────────────────────────────────────────────
def plain(t):
    """Text without markdown, and without the gaps the marks leave before punctuation."""
    return re.sub(r" ([,.;:)])", r"\1", n.strip_md(t))


def natural(p):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.name)]


def number(v, top=None):
    v = float(v)
    return min(max(v, 0), top) if top is not None else v


def progress(raw):
    """The block of one entry, checked field by field. Raises when it is not usable."""
    b = json.loads(raw)
    if b.get("schema_version") != 1:
        raise ValueError("unknown version")
    areas = [{"id": str(a["id"]), "label": str(a["label"]), "weight": number(a["weight"], 100), "percent": number(a["percent"], 100), "done": int(a.get("done", 0)), "total": int(a.get("total", 0)), "unit": str(a.get("unit", ""))}
             for a in b["areas"]]
    return {"percent": number(b["percent"], 100), "target": str(b.get("target", "")), "stage": str(b.get("stage", "")), "milestone": b.get("milestone"), "areas": areas,
            "phases": next((int(a["phases_total"]) for a in b["areas"] if a.get("phases_total")), 0)}


def changelog(text):
    """Entries, newest first: date, progress block, and the text by heading."""
    heads, out = list(ENTRY.finditer(text)), []
    for h, end in zip(heads, [x.start() for x in heads[1:]] + [len(text)]):
        part = text[h.end():end]
        m = BLOCK.search(part)
        try:
            b = progress(m[1]) if m else None
        except (ValueError, KeyError, TypeError):
            b = None
        sections, items = [], None
        for line in BLOCK.sub("", part).splitlines():
            if line.startswith("### "):
                items = []
                sections.append([line[4:].strip(), items])
            elif x := re.match(r"[-*] +(.+)", line):
                if items is None:
                    items = []
                    sections.append(["", items])
                items.append(x[1].strip())
            elif items and line.startswith("  ") and line.strip():  # the item goes on in the next line
                items[-1] += " " + line.strip()
        date.fromisoformat(h[1])
        out.append({"date": h[1], "progress": b, "sections": [s for s in sections if s[1]]})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def milestones(folder):
    out = []
    for f in sorted(folder.glob("*.md"), key=natural):
        t = f.read_text(errors="replace")
        title = re.search(r"^# (.+)$", t, re.M)
        goal = re.search(r"^## [^\n]*(?:Goal|Objetivo)[^\n]*\n+(.+?)(?:\n\s*\n|\Z)", t, re.M | re.S | re.I)
        out.append({"id": f.stem, "name": re.sub(r"^(?:Milestone|Marco|Phase|Fase)\s*\d*\s*[:.–—-]\s*", "", title[1].strip(), flags=re.I) if title else f.stem, "goal": plain(goal[1]) if goal else "",
                    "criteria": [[x[0] in "xX", plain(x[1])] for x in re.findall(r"^[-*] \[([ xX])\] +(.+)$", t, re.M)]})
    return out


def stories(folder):
    """Groups of stories (one folder each) with the state of every story."""
    out = []
    for d in sorted((x for x in folder.glob("*") if x.is_dir()), key=natural):
        items = []
        for f in sorted(d.glob("story-*.md"), key=natural):
            with f.open(errors="replace") as h:
                t = h.read(3000)
            title, st = re.search(r"^# (.+)$", t, re.M), re.search(r"^> \*\*Status\*\*: *(.+)$", t, re.M | re.I)
            items.append([next((k for k, r in STATUS if st and re.match(rf"(?:{r})\b", st[1], re.I)), "ready"), plain(re.sub(r"^Story\s*[\w-]*\s*[:.–—-]\s*", "", title[1], flags=re.I) if title else f.stem)[:140]])
        if items:
            epic = d / "EPIC.md"
            name = re.search(r"^# (.+)$", epic.read_text(errors="replace"), re.M) if epic.exists() else None
            name = re.sub(r"^Epic\s*[:.–—-]\s*", "", name[1].strip(), flags=re.I) if name else d.name
            out.append({"id": n.slug(d.name), "name": plain(re.sub(r"\s*\([^()]*\)$", "", name)), "about": plain(name), "items": items})
    return out


def size(b):
    """Width and height from the first bytes of a PNG or GIF."""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    return struct.unpack("<HH", b[6:10]) if b[:4] == b"GIF8" else (0, 0)


def publish(root, ident, name):
    """Copies one image to where the browser can get it. Only images, only from inside the project."""
    f = (root / name).resolve()
    if not f.is_relative_to(root.resolve()) or f.suffix.lower() not in (".png", ".gif", ".webp", ".jpg", ".jpeg") or not f.is_file() or f.stat().st_size > MAX_IMAGE:
        return None
    b = f.read_bytes()
    out = IMAGES / ident / f"{hashlib.blake2b(b, digest_size=8).hexdigest()}{f.suffix.lower()}"
    if not out.exists():
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        n.write_file(out, b)
    w, h = size(b)
    return {"url": f"/assets/data/projects/{ident}/{out.name}", "w": w, "h": h, "name": f.stem, "path": str(f.relative_to(root.resolve()))}


def images(root, p):
    files = []
    for pattern in p.get("gallery", []):
        base = pattern.split("*")[0].rpartition("/")[0]
        found = [pattern] if "*" not in pattern else sorted(str(f.relative_to(root)) for f in (root / base).rglob("*") if fnmatch.fnmatch(str(f.relative_to(root)), pattern))
        files += [f for f in found if f not in files]
    out = {k: publish(root, p["id"], p[k]) if p.get(k) else None for k in ("cover", "cover_night")}
    out["gallery"] = [x for x in (publish(root, p["id"], f) for f in files[:MAX_IMAGES]) if x]
    keep = {Path(x["url"]).name for x in [out["cover"], out["cover_night"], *out["gallery"]] if x}
    for f in (IMAGES / p["id"]).glob("*"):
        if f.name not in keep and time.time() - f.stat().st_mtime > 3600:  # an open page may still show the old one
            f.unlink()
    return out


def read(p):
    root, commit, error = source(p)
    log = next((root / x for x in ([p["changelog"]] if p.get("changelog") else CHANGELOGS) if (root / x).is_file() and (p.get("changelog") or BLOCK.search((root / x).read_text(errors="replace")))), None)
    if not log:
        raise RuntimeError("no changelog with a progress block")
    entries = changelog(log.read_text(errors="replace"))
    if not entries or not entries[0]["progress"]:
        raise RuntimeError("the newest changelog entry has no valid progress block")
    return {"entries": entries[:60], "history": [[x["date"], x["progress"]["percent"]] for x in reversed(entries) if x["progress"]], "milestones": milestones(root / p.get("milestones", "production/milestones")),
            "stories": stories(root / p.get("stories", "production/epics")), **images(root, p), "copy": root == COPIES / p["id"], "commit": commit[:7], "warning": error}


def collect():
    fresh = {}
    for p in configured():
        old = data.get(p["id"], {})
        try:
            x = {**read(p), "error": None, "t": time.time()}
            x["remote_ok"] = old.get("remote_ok", time.time()) if x["warning"] else time.time()
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
            x = {**old, "error": str(e) if isinstance(e, RuntimeError) else "the project could not be read"}
            n.log("projects", p["id"], repr(e))
        fresh[p["id"]] = {**x, "id": p["id"], "name": p.get("name") or p["id"], "names": p.get("phases", [])}
    with n.lock:
        data.clear()
        data.update(fresh)
    n.write_json(FILE, fresh)
