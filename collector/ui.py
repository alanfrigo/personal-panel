"""HTML building blocks. All text from outside goes through `e`."""
import json
import time
from datetime import datetime
from html import escape

import core as n
from i18n import T

COLORS = {"today": "today", "ai": "ai", "agents": "agents", "infra": "infra", "code": "code", "seo": "seo", "calendar": "calendar"}

ICONS = {
    "external": '<path d="M5 11 11 5M6 5h5v5"/>', "ir": '<path d="M3 8h10M9 4l4 4-4 4"/>', "ok": '<circle cx="8" cy="8" r="6.2"/><path d="m5.4 8.2 1.8 1.8 3.4-3.8"/>',
    "warn": '<path d="M8 2.2 14.4 13.4H1.6Z"/><path d="M8 6.6v3M8 11.5v.1"/>', "crit": '<path d="M5.4 1.8h5.2l3.6 3.6v5.2l-3.6 3.6H5.4l-3.6-3.6V5.4Z"/><path d="m5.8 5.8 4.4 4.4M10.2 5.8l-4.4 4.4"/>',
    "off": '<circle cx="8" cy="8" r="5.8" stroke-dasharray="2.4 2.2"/>', "live": '<circle cx="8" cy="8" r="3.4" fill="currentColor" stroke="none"/><circle class="echo" cx="8" cy="8" r="3.4"/>',
    "clock": '<circle cx="8" cy="8" r="6.2"/><path d="M8 4.6V8l2.4 1.6"/>', "shield": '<path d="M8 1.8 13.4 4v4c0 3.2-2.2 5.3-5.4 6.4C4.8 13.3 2.6 11.2 2.6 8V4Z"/>',
    "up": '<path d="M8 13V3.4M4 7.2l4-4 4 4"/>', "down": '<path d="M8 3v9.6M4 8.8l4 4 4-4"/>', "pr": '<circle cx="4.2" cy="3.8" r="1.7"/><circle cx="4.2" cy="12.2" r="1.7"/><circle cx="11.8" cy="12.2" r="1.7"/><path d="M4.2 5.5v5M8 3.8h2.2a1.6 1.6 0 0 1 1.6 1.6v5.1"/>',
    "equal": '<path d="M3 8h10"/>', "note": '<circle cx="8" cy="8" r="5.9"/><path d="M5.4 8h5.2"/>',
}


def e(s):
    return escape(str(s if s is not None else ""))


def ic(name, cls=""):
    return f'<svg class="ic i-{name} {cls}" viewBox="0 0 16 16" aria-hidden="true">{ICONS[name]}</svg>'


def badge(kind, text="", cls=""):
    """State: always shape + word, never color alone."""
    return f'<span class="badge {kind} {cls}">{ic(kind)}{f"<span>{e(text)}</span>" if text else ""}</span>'


def external(url, text, cls=""):
    """External link."""
    u = str(url or "")
    if not u.startswith(("https://", "http://")):
        return e(text)
    start, _, end = str(text).rpartition(" ")
    if len(end) > 22:  # a long word must be able to break
        start, end = str(text), ""
    end = f'<span class="nowrap">{e(end)}{ic("external")}</span>'  # the arrow never sits alone on a line
    return f'<a class="external {cls}" href="{e(u)}" target="_blank" rel="noreferrer">{e(start)}{" " if start and len(end) else ""}{end}</a>'


def sheet(ident, text, cls=""):
    """Opens the side sheet `ident`."""
    return f'<a class="open-sheet {cls}" href="#{e(ident)}">{e(text)}</a>'


def sheet_template(ident, heading, sub, body, area):
    """Content of a side sheet, inert until opened."""
    return f'<template id="{e(ident)}" data-area="{area}"><header><h2>{e(heading)}</h2><p>{sub}</p></header><div class="inner">{body}</div></template>'


def block(heading, body, cls="", sub="", side="", ident=""):
    head_html = f'<header><h2>{heading}</h2>{f"<div class=side>{side}</div>" if side else ""}{f"<p>{sub}</p>" if sub else ""}</header>' if heading else ""
    return f'<section class="b {cls}"{f" id={chr(34)}{ident}{chr(34)}" if ident else ""}>{head_html}{body}</section>'


def delta(at, an, inverse=False, label=""):
    """Percentage change with an arrow."""
    if not an:
        return f'<span class="delta">{T("no baseline")}</span>'
    v = 100 * (at - an) / an
    if abs(v) < 1:
        return f'<span class="delta">{T("{}steady{}", ic("equal"), label)}</span>'
    good = (v > 0) != inverse
    return f'<span class="delta {"good" if good else "bad"}">{ic("up" if v > 0 else "down")}{n.thousands(abs(v))}%{label}</span>'


def chart(kind, series, x, fmt="int", label="", height=220, **k):
    """Chart drawn by panel.js at the real screen size."""
    g = {"t": kind, "s": series, "x": x, "f": fmt, **k}
    j = json.dumps(g, ensure_ascii=False, separators=(",", ":")).replace("&", "&amp;").replace("'", "&#39;").replace("<", "&lt;")
    return f'''<figure class="g" style="--height:{height}px" tabindex="0" role="group" aria-label="{e(label)}" data-g='{j}'></figure>'''


def legend(series):
    return '<ul class="legend">' + "".join(f'<li><i style="background:{s["c"]}"></i>{e(s["n"])}</li>' for s in series) + "</ul>"


def strip(vals, hints, label, cls="", top=0):
    """Strip of cells; height = value relative to `top`, or to the largest. None = no data."""
    top = top or max((v for v in vals if v), default=1) or 1
    cells = "".join(f'<i{" class=none" if v is None else ""} style="--v:{0 if not v else max(.08, v / top):.2f}" data-d="{e(d)}"></i>' for v, d in zip(vals, hints))
    return f'<div class="strip {cls}" role="img" aria-label="{e(label)}">{cells}</div>'


def meter(label, pct, value, cls=""):
    level = "crit" if pct >= 92 else "warn" if pct >= 82 else ""
    return (f'<div class="meter {level} {cls}"><div><span>{e(label)}</span><b>{e(value)}</b></div>'
            f'<div class="track"><i style="width:{max(.6, min(100, pct)):.1f}%"></i></div></div>')


def bars(rows, fmt, empty=T("No data for this period.")):
    """List of horizontal bars: [(name as HTML, value, detail as HTML)]."""
    if not rows:
        return f'<p class="empty">{empty}</p>'
    top = max(v for _, v, _ in rows) or 1
    return '<ul class="bars">' + "".join(
        f'<li><span class="name">{name}</span><b>{fmt(v)}</b><span class="detail">{detail}</span><i style="width:{max(.5, 100 * v / top):.1f}%"></i></li>' for name, v, detail in rows) + "</ul>"


def table(cols, rows, cls="", empty=T("Nothing here.")):
    """cols: [(title, class)]; rows: lists of HTML. The first column names the row."""
    if not rows:
        return f'<p class="empty">{empty}</p>'
    th = "".join(f'<th scope="col" class="{c}">{t}</th>' for t, c in cols)
    tr = "".join('<tr>' + "".join(f'<{"th scope=row" if i == 0 else "td"} class="{cols[i][1]}" data-r="{e(cols[i][0])}">{c}</{"th" if i == 0 else "td"}>' for i, c in enumerate(l)) + "</tr>" for l in rows)
    return f'<div class="scroller"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def choices(name, items, label, default=""):
    """Buttons that switch what a section shows (panel.js remembers the choice). Without `default`, the first one wins."""
    return f'<div class="choices" role="group" aria-label="{e(label)}" data-op="{name}"{f" data-p={default}" if default else ""}>' + "".join(f'<button type="button" data-v="{e(v)}">{e(t)}</button>' for v, t in items) + "</div>"


PERIODS = {"1h": "1 h", "24h": "24 h", "7": T("7 days"), "28": T("28 days"), "30": T("30 days"), "mtd": T("This month"), "90": T("90 days")}


def periods(name, options, default=""):
    """Period selector. `name` is what the browser remembers, so each card keeps its own choice."""
    return choices(name, [(w, PERIODS[w]) for w in options], T("Period"), default)


def by_period(name, options, f):
    """The same content once per period; the browser shows the chosen one."""
    return "".join(f'<div data-se="{name}={w}">{f(w)}</div>' for w in options)


def within(w):
    """'in 28 days' or 'this month', to go after a number."""
    return T("this month") if w == "mtd" else T("in 24 hours") if w == "24h" else T("in {} days", w)


def empty(t):
    return f'<p class="empty">{t}</p>'


def time_ago(t):
    """Relative time: the browser keeps it current."""
    return f'<time data-t="{int(t)}">{n.ago(t)}</time>' if t else ""


def countdown(s, e):
    """Time left to something, then until when it runs: the browser keeps it current."""
    now = time.time()
    t = T("in {}", n.duration(s - now + 59)) if now < s else T("now, until {}", clock(e)) if now < e else T("ended")
    return f'<time data-in="{int(s)}" data-out="{int(e)}">{t}</time>'


def day_label(t):
    """Position (0 to 100) of a moment within today."""
    return (t - n.midnight()) / 864


def clock(t):
    return datetime.fromtimestamp(t).strftime("%H:%M")


def iso_day(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))
