"""Calendars published as iCalendar (.ics) links: Google, Outlook, iCloud, Nextcloud and the like.

The link opens the whole calendar to anyone who has it, so it is treated as a key: it lives in secrets/ and never
reaches the page, the state or the log.
"""
import hashlib
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html import unescape
from zoneinfo import ZoneInfo

import core as n

AHEAD, BEHIND = 120, 7  # days kept around today
REMIND = 10             # minutes before, when the calendar does not say otherwise
MAX_BYTES = 30 * 2 ** 20
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")

calendars = {}  # id -> {name, t, ok, error, events}
merged = []     # events of every calendar, in order, without repetitions


# ── reading the format ──────────────────────────────────────────
LINE = re.compile(r'([A-Za-z0-9-]+)((?:;[^=;:]+=(?:"[^"]*"|[^";:,]*)(?:,(?:"[^"]*"|[^";:,]*))*)*):(.*)', re.S)


def parse(txt):
    """(calendar properties, zones, events). A property is a list of (parameters, raw value)."""
    root, stack = {"kind": "", "p": {}, "sub": []}, []
    at = root
    for raw in re.sub(r"\r?\n[ \t]", "", txt).splitlines():
        m = LINE.match(raw)
        if not m:
            continue
        name, params, value = m[1].upper(), m[2], m[3]
        if name == "BEGIN":
            stack.append(at)
            fresh = {"kind": value.strip().upper(), "p": {}, "sub": []}
            at["sub"].append(fresh)
            at = fresh
        elif name == "END":
            at = stack.pop() if stack else root
        else:
            ps = {k.upper(): v.strip('"') for k, v in re.findall(r';([^=;:]+)=("[^"]*"|[^";:]*)', params)}
            at["p"].setdefault(name, []).append((ps, value))
    cal = next((x for x in root["sub"] if x["kind"] == "VCALENDAR"), None)
    if not cal:
        raise ValueError("not a calendar")
    zones = {first(z, "TZID"): z for z in cal["sub"] if z["kind"] == "VTIMEZONE"}
    return cal, zones, [x for x in cal["sub"] if x["kind"] == "VEVENT"]


def first(c, name):
    v = c["p"].get(name)
    return v[0][1].strip() if v else ""


def text(c, name):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], first(c, name)).strip()


# ── repetition (RFC 5545) ───────────────────────────────────────
def nth(days, spec):
    """Days of a period that match BYDAY: 'MO' is every Monday, '2MO' the second, '-1MO' the last."""
    out = set()
    for q, d in spec:
        same = [x for x in days if x.weekday() == d]
        if not q:
            out.update(same)
        elif abs(q) <= len(same):
            out.add(same[q - 1 if q > 0 else q])
    return out


def month_days(y, m):
    a = date(y, m, 1)
    return [a + timedelta(i) for i in range(((a.replace(day=28) + timedelta(4)).replace(day=1) - a).days)]


def repeats(start, rule, stop):
    """Wall-clock times of a rule, from `start` until `stop`, in order. COUNT is applied here; UNTIL by the caller."""
    r = dict(x.split("=", 1) for x in rule.upper().split(";") if "=" in x)
    ints = lambda k: [int(x) for x in r[k].split(",")] if r.get(k) else []
    freq, step, left = r.get("FREQ"), max(1, int(r.get("INTERVAL") or 1)), int(r["COUNT"]) if r.get("COUNT") else None
    by_day = [(int(m[1] or 0), DAYS.index(m[2])) for m in re.finditer(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", r.get("BYDAY", ""))]
    by_month, by_md, pos = ints("BYMONTH"), ints("BYMONTHDAY"), ints("BYSETPOS")
    d0, weekdays = start.date(), {d for _, d in by_day}
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        yield start
        return
    md = lambda ds: {x for x in ds if x.day in by_md or x.day - len(ds) - 1 in by_md}

    def in_month(ds):
        if by_md:
            return {x for x in md(ds) if not by_day or x.weekday() in weekdays}
        return nth(ds, by_day) if by_day else {x for x in ds if x.day == d0.day}

    week0 = d0 - timedelta((d0.weekday() - DAYS.index(r.get("WKST", "MO"))) % 7)
    for i in range(0, 40000 * step, step):
        if freq == "DAILY":
            a = d0 + timedelta(i)
            hit = {a} if (not by_day or a.weekday() in weekdays) and (not by_md or a in md(month_days(a.year, a.month))) else set()
        elif freq == "WEEKLY":
            a = week0 + timedelta(7 * i)
            hit = {x for x in (a + timedelta(k) for k in range(7)) if x.weekday() in (weekdays or {d0.weekday()})}
        elif freq == "MONTHLY":
            y, m = divmod(d0.year * 12 + d0.month - 1 + i, 12)
            a = date(y, m + 1, 1)
            hit = in_month(month_days(y, m + 1))
        else:
            y = d0.year + i
            a = date(y, 1, 1)
            if by_day and not by_month and not by_md:
                hit = nth([a + timedelta(k) for k in range((date(y + 1, 1, 1) - a).days)], by_day)
            else:
                hit = set().union(*(in_month(month_days(y, m)) for m in (by_month or (range(1, 13) if by_md else [d0.month]))))
        if a > stop.date():
            return
        hit = sorted(x for x in hit if not by_month or x.month in by_month)
        if pos:
            hit = sorted({hit[p - 1 if p > 0 else p] for p in pos if 0 < abs(p) <= len(hit)})
        for x in hit:
            if x < d0:
                continue
            if left is not None:
                if not left:
                    return
                left -= 1
            t = datetime.combine(x, start.time())
            if t > stop:
                return
            yield t


# ── dates and zones ─────────────────────────────────────────────
def offset(v):
    m = re.fullmatch(r"([+-])(\d\d)(\d\d)(\d\d)?", v)
    s = int(m[2]) * 3600 + int(m[3]) * 60 + int(m[4] or 0)
    return timedelta(seconds=-s if m[1] == "-" else s)


def instant(t, tzid, zones):
    """Wall-clock time in a zone -> epoch. Outlook uses Windows zone names, described inside the file itself."""
    if tzid:
        try:
            return t.replace(tzinfo=ZoneInfo(tzid)).timestamp()
        except (KeyError, ValueError, OSError):
            pass
        best = None
        for o in (zones.get(tzid) or {"sub": []})["sub"]:
            a = wall(first(o, "DTSTART"))
            if first(o, "RRULE") and a.year < t.year - 1:
                a = a.replace(year=t.year - 1, day=min(a.day, 28))
                on = [x for x in repeats(a, re.sub(r";?(UNTIL|COUNT)=[^;]*", "", first(o, "RRULE")), t)]
                a = on[-1] if on else a
            if a <= t and (best is None or a > best[0]):
                best = (a, offset(first(o, "TZOFFSETTO")))
        if best:
            return t.replace(tzinfo=timezone(best[1])).timestamp()
    return t.timestamp()  # no zone: this machine's


def wall(v):
    v = v.strip().rstrip("Z")
    return datetime.strptime(v, "%Y%m%dT%H%M%S" if "T" in v else "%Y%m%d")


def moments(c, name, zones):
    """[(wall clock, zone, is it a whole day?)] of a date property, which may hold several."""
    out = []
    for ps, v in c["p"].get(name, []):
        for x in v.split(","):
            x = x.split("/")[0].strip()
            if x:
                out.append((wall(x), "UTC" if x.endswith("Z") else ps.get("TZID", ""), "T" not in x))
    return out


def length(c, start, zones):
    """How long an event lasts, in days for whole days and in seconds for the others."""
    end, whole = moments(c, "DTEND", zones), start[2]
    if end:
        return max(1, (end[0][0] - start[0]).days) if whole else max(0, instant(end[0][0], end[0][1], zones) - instant(start[0], start[1], zones))
    m = re.fullmatch(r"\+?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", first(c, "DURATION"))
    s = sum(int(q or 0) * k for q, k in zip(m.groups(), (604800, 86400, 3600, 60, 1))) if m else 0
    return max(1, s // 86400) if whole else s


# ── events ──────────────────────────────────────────────────────
MEETING = re.compile(r"https://(?:meet\.google\.com/[a-z]|teams\.(?:microsoft|live)\.com/(?:l/meetup-join|meet)/|[\w.-]*zoom\.us/(?:j|my|w)/|[\w.-]*webex\.com/|whereby\.com/|meet\.jit\.si/)[^\s<>\"'\\)\]]+")
SERVICES = (("meet.google", "Google Meet"), ("teams.", "Teams"), ("zoom.us", "Zoom"), ("webex", "Webex"), ("whereby", "Whereby"), ("jit.si", "Jitsi"))
CANCELLED = re.compile(r"\s*(cancell?ed|cancelad[oa]|annul[ée]e?|abgesagt|annullato|geannuleerd)\s*:", re.I)  # Outlook only marks it in the title


def running_text(t):
    """Plain text of a description, without HTML nor the block that meeting services add at the end."""
    t = re.sub(r"<br\s*/?>|</(?:p|div|li)>", "\n", t, flags=re.I)
    t = unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    t = re.split(r"\n?\s*(?:_{12,}|-::~|-{20,})", t)[0]
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()[:1500]


def details(c, me):
    """What is worth showing, or None when the event was cancelled or declined."""
    title, busy = text(c, "SUMMARY"), first(c, "X-MICROSOFT-CDO-BUSYSTATUS").upper()
    if first(c, "STATUS").upper() == "CANCELLED" or CANCELLED.match(title):
        return None
    guests = c["p"].get("ATTENDEE", [])
    mine = next((ps.get("PARTSTAT", "").upper() for ps, v in guests if me and v.lower().removeprefix("mailto:") == me), "")
    if mine == "DECLINED":
        return None
    place, about = text(c, "LOCATION"), text(c, "DESCRIPTION")
    m = MEETING.search("\n".join((text(c, "X-GOOGLE-CONFERENCE"), text(c, "X-MICROSOFT-SKYPETEAMSMEETINGURL"), text(c, "CONFERENCE"), text(c, "URL"), place, unescape(about))))
    link = m[0].rstrip(".,;") if m else ""
    service = next((s for k, s in SERVICES if k in link.split("/")[2]), "") if link else ""
    if "https://" in place or re.fullmatch(r"(?i)[^,\d]*(microsoft teams|google meet|zoom)[^,\d]*", place):
        place = ""  # it only repeats that it is online
    who = next((ps.get("CN", "") for ps, _ in c["p"].get("ORGANIZER", [])), "")
    return {"title": title, "place": place, "link": link, "service": service, "about": running_text(about), "by": "" if "@" in who else who, "guests": len(guests),
            "free": first(c, "TRANSP").upper() == "TRANSPARENT", "unsure": mine in ("NEEDS-ACTION", "TENTATIVE") or busy == "TENTATIVE"}


def expand(txt, since, until):
    """Every occurrence between two days, already with the exceptions of each series applied."""
    cal, zones, events = parse(txt)
    me = first(cal, "X-WR-CALNAME").lower()  # Google names the main calendar after its owner's address
    me = me if "@" in me else ""
    a, z = datetime.combine(since, datetime.min.time()), datetime.combine(until, datetime.min.time())
    key = lambda t: t[0].date() if t[2] else int(instant(t[0], t[1], zones))
    moved = {}
    for c in events:
        r = moments(c, "RECURRENCE-ID", zones)
        if r:
            moved.setdefault(first(c, "UID"), set()).add(key(r[0]))
    out = []
    for c in events:
        start = next(iter(moments(c, "DTSTART", zones)), None)
        about = start and details(c, me)
        if not about:
            continue
        size, uid, single = length(c, start, zones), first(c, "UID"), "RECURRENCE-ID" in c["p"]
        times, rule = [start[0]], first(c, "RRULE")
        if rule and not single:
            until_at = re.search(r"UNTIL=(\w+)", rule.upper())
            limit = until_at and ((wall(until_at[1]), "UTC" if until_at[1].endswith("Z") else start[1], "T" not in until_at[1]))
            within = lambda t: not limit or (t.date() <= limit[0].date() if limit[2] or start[2] else instant(t, start[1], zones) <= instant(limit[0], limit[1], zones))
            times = []
            for t in repeats(start[0], rule, z):
                if not within(t):
                    break
                times.append(t)
        if not single:
            times += [t for t, *_ in moments(c, "RDATE", zones) if t not in times]
        skip = {key(x) for x in moments(c, "EXDATE", zones)} | (moved.get(uid, set()) if not single else set())
        margin = timedelta(size + 1 if start[2] else size / 86400 + 2)
        for t in times:
            if t + margin < a or t > z + timedelta(1) or key((t, start[1], start[2])) in skip:
                continue
            if start[2]:
                s, e = t.timestamp(), (t + timedelta(size)).timestamp()
            else:
                s = instant(t, start[1], zones)
                e = s + size
            local = datetime.fromtimestamp(s)
            whole = start[2] or (size >= 86400 and size % 86400 == 0 and local.hour == local.minute == 0)
            if e <= a.timestamp() and s < a.timestamp() or s >= z.timestamp():
                continue
            out.append({"id": hashlib.blake2s(f"{uid}|{int(s)}".encode(), digest_size=5).hexdigest(), "s": int(s), "e": int(e), "day": whole, "series": bool(rule) or single, **about})
    return out


# ── collection ──────────────────────────────────────────────────
def configured():
    return [c for c in n.config().get("calendars", []) if c.get("id")]


def address(txt):
    """Accepts the link as calendars offer it (webcal:// is https://)."""
    u = re.sub(r"^webcals?://", "https://", txt.strip())
    if not re.fullmatch(r"https://[^\s/]+\.[^\s/]+/\S+", u):
        raise ValueError("this is not an https:// calendar link")
    return u


def fetch(url):
    """The calendar text. Errors never carry the address."""
    try:
        with n.opener.open(urllib.request.Request(address(url), headers={"Accept": "text/calendar"}), timeout=40) as r:
            raw = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise RuntimeError("the link no longer works" if e.code in (401, 403, 404, 410) else f"error {e.code}") from None
    except (OSError, urllib.error.URLError):
        raise RuntimeError("no answer") from None
    if len(raw) > MAX_BYTES:
        raise RuntimeError("the calendar is too large")
    txt = raw.decode("utf-8-sig", "replace")
    if "BEGIN:VCALENDAR" not in txt[:2000]:
        raise RuntimeError("the link does not return a calendar")
    return txt


def window():
    t = date.today()
    return t - timedelta(BEHIND), t + timedelta(AHEAD)


def merge():
    """One list for everything. The same meeting on two calendars becomes one line, with both names."""
    seen = {}
    for c in configured():
        for ev in calendars.get(c["id"], {}).get("events", []):
            k = (ev["s"], ev["e"], ev["title"].casefold())
            if k in seen:
                old = seen[k]
                if c["id"] not in old["cals"]:
                    old["cals"].append(c["id"])
                for f in ("link", "service", "place", "about", "by"):
                    old[f] = old[f] or ev[f]
                old["unsure"] = old["unsure"] and ev["unsure"]
            else:
                seen[k] = {**ev, "cals": [c["id"]]}
    merged[:] = sorted(seen.values(), key=lambda x: (x["s"], not x["day"], x["e"]))


def collect():
    ids = set()
    for c in configured():
        ident, now = c["id"], time.time()
        ids.add(ident)
        old = calendars.get(ident) or {"events": [], "ok": None}
        fresh = {**old, "name": c.get("name") or ident, "t": now, "error": None}
        url = n.secret(f"calendar-{ident}.url")
        try:
            if not url:
                raise RuntimeError("no link")
            fresh.update(events=expand(fetch(url), *window()), ok=now)
        except RuntimeError as e:
            fresh["error"] = str(e)
        except Exception as e:  # a malformed event must not take the others down; the text could hold private data
            n.log("agenda", ident, type(e).__name__)
            fresh["error"] = "the calendar could not be read"
        with n.lock:
            calendars[ident] = fresh
    with n.lock:
        for k in calendars.keys() - ids:
            del calendars[k]
        merge()
    n.write_json(n.STATE / "agenda.json", calendars)


def load():
    calendars.update(n.read_json(n.STATE / "agenda.json", {}))
    merge()


# ── questions the pages ask ─────────────────────────────────────
def unread():
    """Calendars that never had a good reading: until then nobody can say the day is free."""
    return [c.get("name") or c["id"] for c in configured() if not calendars.get(c["id"], {}).get("ok")]


def names(ev):
    return [calendars[c]["name"] for c in ev["cals"] if c in calendars]


def order(ev):
    """Position of the event's calendar in the configuration: it decides how the event is drawn."""
    return next((i for i, c in enumerate(configured()) if c["id"] == ev["cals"][0]), 0)


def remind(ev):
    """Minutes before the start at which to warn; None when that calendar has warnings off."""
    v = [c.get("remind", REMIND) for c in configured() if c["id"] in ev["cals"]]
    v = [x for x in v if isinstance(x, int) and x > 0]
    return None if ev["day"] or not v else max(v)


def on(day):
    """Events that touch a day, whole-day ones first."""
    a = datetime.combine(day, datetime.min.time()).timestamp()
    z = datetime.combine(day + timedelta(1), datetime.min.time()).timestamp()
    return sorted((x for x in merged if x["s"] < z and (x["e"] > a or x["s"] >= a)), key=lambda x: (not x["day"], x["s"]))


def clash(ev):
    """Another busy event at the same time."""
    if ev["day"] or ev["free"]:
        return None
    return next((x for x in merged if x is not ev and not x["day"] and not x["free"] and x["s"] < ev["e"] and x["e"] > ev["s"]), None)


def reminders():
    """What the browser needs to warn on time, for the next 12 hours."""
    now = time.time()
    return [[x["id"], x["title"], x["s"], x["e"], remind(x), ", ".join(filter(None, [" + ".join(names(x)), x["service"] or x["place"].split("\n")[0]])), x["link"]]
            for x in merged if remind(x) and now - 60 < x["s"] < now + 12 * 3600]
