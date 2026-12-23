"""SEO: Search Console, Bing Webmaster Tools, Google Analytics 4, Raptive and publishing (sitemap, public feed and the site's MCP).

Queries only. A site's MCP may have tools that publish; here there is a closed list of the ones that only read.
"""
import base64
import concurrent.futures as cf
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from zoneinfo import ZoneInfo

import infra
import core as n
from i18n import LANG

data = {}   # site id -> {source: {t, d, error, missing}}
live = {}    # site id -> visitors right now
inspected = {}  # url -> {t, ok, st, seen}
articles = {}  # site id -> {url: [published, title]}
details = {}   # site id -> {path: [published or 0, title, topic]}, of the pages that earn
WINDOWS = ("7", "28", "mtd", "90")
KEEP_DAYS = 182
RAPTIVE = "https://publisher-api.raptive.com"
GSC = "https://www.googleapis.com/webmasters/v3/sites"
GA = "https://analyticsdata.googleapis.com/v1beta/properties"
BING = "https://ssl.bing.com/webmaster/api.svc/json"
LANGUAGES = {"en": "English", "de": "German", "es": "Spanish", "fr": "French", "pt-br": "Portuguese", "ru": "Russian", "it": "Italian", "tr": "Turkish", "uk": "Ukrainian"}


# ── credentials ─────────────────────────────────────────────────
def post_form(url, fields, headers=None):
    r = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), headers=headers or {})
    with n.opener.open(r, timeout=20) as x:
        return json.load(x)


tokens = {}


def token(name, make):
    t = tokens.get(name)
    if not t or t[1] < time.time() + 60:
        r = make()
        t = tokens[name] = (r["access_token"], time.time() + int(r.get("expires_in") or 900))
    return t[0]


def google_h():
    raw = n.secret("google.json")
    if not raw:
        return None

    def make():
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        c = json.loads(raw)
        e64 = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=")
        now = int(time.time())
        body = e64(b'{"alg":"RS256","typ":"JWT"}') + b"." + e64(json.dumps({
            "iss": c["client_email"], "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600,
            "scope": "https://www.googleapis.com/auth/webmasters.readonly https://www.googleapis.com/auth/analytics.readonly"}).encode())
        key = serialization.load_pem_private_key(c["private_key"].encode(), None)
        jwt = body + b"." + e64(key.sign(body, padding.PKCS1v15(), hashes.SHA256()))
        return post_form("https://oauth2.googleapis.com/token",
                          {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt.decode()})
    return {"Authorization": "Bearer " + token("google", make)}


def raptive_h():
    s = n.secret("raptive.key")
    if not s:
        return None
    basic = base64.b64encode(s.encode()).decode()
    t = token("raptive", lambda: post_form(RAPTIVE + "/oauth/token", {"grant_type": "client_credentials"},
                                            {"Authorization": "Basic " + basic}))
    return {"Authorization": "Bearer " + t}


class NotConnected(Exception):
    """Source with no credential, or a credential with no access to this site."""


def google_or_none():
    h = google_h()
    if not h:
        raise NotConnected("google")
    return h


def domain(u):
    u = u.removeprefix("sc-domain:")
    h = urllib.parse.urlparse(u).hostname if "://" in u else u.strip("/")
    return (h or "").removeprefix("www.")


def daily_series(mapping, end, size=KEEP_DAYS):
    """Daily values in order, ending at `end`; a missing day counts as 0."""
    return [mapping.get((end - timedelta(size - 1 - i)).isoformat(), 0) for i in range(size)]


# ── sites ───────────────────────────────────────────────────────
found = {"t": 0, "gsc": {}, "rap": {}, "ga4": {}, "bing": {}}


def discover():
    """What the credentials can see: Search Console and Analytics properties, and Raptive sites."""
    if time.time() - found["t"] < 3600:
        return
    found["t"] = time.time() - 3300  # if something fails, try again in 5 min
    if h := google_h():
        g = {}
        for e in n.api(GSC, h).get("siteEntry", []):
            if e.get("permissionLevel") != "siteUnverifiedUser" and (domain(e["siteUrl"]) not in g or e["siteUrl"].startswith("sc-domain:")):
                g[domain(e["siteUrl"])] = e["siteUrl"]
        found["gsc"] = g
        base, a = "https://analyticsadmin.googleapis.com/v1beta", {}
        for c in n.api(base + "/accountSummaries?pageSize=200", h).get("accountSummaries", []):
            for p in c.get("propertySummaries", []):
                for f in n.api(f"{base}/{p['property']}/dataStreams", h).get("dataStreams", []):
                    a.setdefault(domain((f.get("webStreamData") or {}).get("defaultUri", "")), p["property"].split("/")[1])
        found["ga4"] = a
    if h := raptive_h():
        found["rap"] = {domain(x.get("url") or ""): x["id"] for x in n.api(RAPTIVE + "/creator-api/v1/sites", h)["data"]}
    if n.secret("bing.key"):
        try:
            found["bing"] = {domain(x["Url"]): x["Url"] for x in bing("GetUserSites") if x.get("IsVerified")}
        except Exception as e:  # the other sources do not depend on it
            n.log("bing", repr(e))
    found["t"] = time.time()


def sites():
    """The ones registered in [[seo]] and, after them, the ones the connected accounts can see."""
    cfg = n.config()
    out = [{"feed": f"https://{s['domain']}/feed/", **s} for s in cfg.get("seo", [])]
    known = {s["domain"] for s in out}
    names = {domain(s["url"]): s.get("name") for s in cfg.get("sites", [])}
    order = {domain(s["url"]): i for i, s in enumerate(cfg.get("sites", []))}
    for d in sorted({*found["gsc"], *found["rap"]}, key=lambda d: (order.get(d, 99), d)):
        if d and d not in known:
            out.append({"id": n.slug(d), "domain": d, "name": names.get(d) or d, "auto": True})
    return out


# ── Search Console ──────────────────────────────────────────────
CTR_POS = [28, 15, 10.5, 7.5, 5.5, 4.2, 3.3, 2.7, 2.3, 2]  # average click curve by position, in %


def language(url):
    m = re.match(r"^/([a-z]{2}(?:-[a-z]{2})?)(?:/|$)", urllib.parse.urlparse(url).path)
    return m[1] if m and m[1] in LANGUAGES else "en"


def col_gsc(s):
    h = google_or_none()
    prop = s.get("gsc") or found["gsc"].get(s["domain"])
    if not prop:
        raise NotConnected("gsc-access")
    url = f"{GSC}/{urllib.parse.quote(prop, safe='')}/searchAnalytics/query"

    def q(start, end, dims, lim, **k):
        return n.api(url, h, {"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dims, "rowLimit": lim, **k}, timeout=60).get("rows", [])
    end = date.today() - timedelta(2)
    days = {r["keys"][0]: r for r in q(end - timedelta(KEEP_DAYS + 3), end, ["date"], 400)}
    end = date.fromisoformat(max(days)) if days else end  # last day already closed by Google
    r = {"end": end.isoformat(), "c": daily_series({d: x["clicks"] for d, x in days.items()}, end), "i": daily_series({d: x["impressions"] for d, x in days.items()}, end),
         "p": [round(v, 2) for v in daily_series({d: x["position"] for d, x in days.items()}, end)], "f": {}}

    def compare(at, an, key="keys"):
        a, b = ({x["keys"][0]: x for x in v} for v in (at, an))
        zero = {"clicks": 0, "impressions": 0, "position": 0}
        return [(k, a.get(k, zero), b.get(k, zero)) for k in a.keys() | b.keys()]

    def window(d):
        at, an = n.span(d, end)
        with cf.ThreadPoolExecutor(6) as ex:
            f = {(dim, i): ex.submit(q, *per, [dim], lim) for dim, lim in (("page", 5000), ("query", 5000), ("device", 10), ("country", 60)) for i, per in enumerate((at, an))}
            v = {k: x.result() for k, x in f.items()}
        pg, bu = compare(v["page", 0], v["page", 1]), compare(v["query", 0], v["query", 1])
        diff = lambda ls: sorted(((a["clicks"] - b["clicks"], a["clicks"], b["clicks"], k, round(a["position"], 1), round(b["position"], 1)) for k, a, b in ls), key=lambda x: (-x[0], -x[1]))
        dp, db = diff(pg), diff(bu)
        near = [[k["keys"][0], k["impressions"], k["clicks"], round(k["position"], 1)] for k in sorted(v["query", 0], key=lambda x: -x["impressions"]) if 4 <= k["position"] <= 20 and k["impressions"] >= 10]
        weak = []
        for k in v["page", 0]:
            expected = CTR_POS[min(9, max(0, round(k["position"]) - 1))]
            if k["position"] <= 10 and k["impressions"] >= 50 and 100 * k["ctr"] < expected / 2:
                weak.append([k["keys"][0], k["impressions"], round(100 * k["ctr"], 2), round(k["position"], 1), round(k["impressions"] * (expected / 100 - k["ctr"]))])
        by_language = {}
        for k, a, b in pg:
            x = by_language.setdefault(language(k), [0, 0])
            x[0] += a["clicks"]
            x[1] += b["clicks"]
        pair = lambda ls, m=8: sorted(([k, a["clicks"], b["clicks"], a["impressions"]] for k, a, b in ls), key=lambda x: (-x[1], -x[3]))[:m]
        return {"up": [x for x in dp if x[0] > 0][:10], "down": [x for x in reversed(dp) if x[0] < 0][:10], "queries_up": [x for x in db if x[0] > 0][:10],
                "queries_down": [x for x in reversed(db) if x[0] < 0][:10], "near": near[:10], "weak": sorted(weak, key=lambda x: -x[4])[:10],
                "devices": pair(compare(v["device", 0], v["device", 1])), "country": pair(compare(v["country", 0], v["country", 1])),
                "by_language": sorted(([k, *x] for k, x in by_language.items() if x[0] or x[1]), key=lambda x: -x[1]), "n_pages": sum(x["clicks"] > 0 for x in v["page", 0]), "n_searches": len(v["query", 0])}
    for d in WINDOWS:
        r["f"][d] = window(d)
    return r


def col_recent(s):
    """Latest Search Console hours and what new posts have earned so far. Google's data is still partial."""
    h = google_or_none()
    prop = s.get("gsc") or found["gsc"].get(s["domain"])
    if not prop:
        raise NotConnected("gsc-access")
    url = f"{GSC}/{urllib.parse.quote(prop, safe='')}/searchAnalytics/query"
    today = date.today()
    hs = n.api(url, h, {"startDate": (today - timedelta(3)).isoformat(), "endDate": today.isoformat(), "dimensions": ["hour"], "dataState": "hourly_all", "rowLimit": 200}, timeout=40).get("rows", [])
    pg = n.api(url, h, {"startDate": (today - timedelta(9)).isoformat(), "endDate": today.isoformat(), "dimensions": ["page"], "dataState": "all", "rowLimit": 5000}, timeout=40).get("rows", []) if not s.get("auto") else []
    posts = {x["url"] for x in (d(s["id"], "posts") or {}).get("posts", [])}
    sitemaps = []
    for m in n.api(f"{GSC}/{urllib.parse.quote(prop, safe='')}/sitemaps", h).get("sitemap", []):
        sitemaps.append({"url": m["path"], "read_at": n.epoch(m["lastDownloaded"]) if m.get("lastDownloaded") else None, "errors": int(m.get("errors") or 0), "notices": int(m.get("warnings") or 0),
                      "urls": sum(int(c.get("submitted") or 0) for c in m.get("contents", []))})
    return {"hours": [[int(n.epoch(r["keys"][0])), r["clicks"], r["impressions"]] for r in hs], "page": {r["keys"][0]: [r["clicks"], r["impressions"], round(r["position"], 1)] for r in pg if r["keys"][0] in posts}, "sitemaps": sitemaps}


# ── Bing ────────────────────────────────────────────────────────
def bing(method, key="", **k):
    return n.api(f"{BING}/{method}?{urllib.parse.urlencode({**k, 'apikey': key or n.secret('bing.key')})}", timeout=60)["d"] or []


def bing_day(v):
    """'/Date(1316156400000-0700)/' -> the day it stands for. Bing counts days in Pacific time."""
    return datetime.fromtimestamp(int(re.search(r"-?\d+", v)[0]) / 1000, ZoneInfo("America/Los_Angeles")).date()


def bing_weeks(w, end):
    """Searches and pages come added up by week, so a period becomes whole weeks."""
    return -(-end.day // 7) if w == "mtd" else -(-int(w) // 7)


def col_bing(s):
    if not n.secret("bing.key"):
        raise NotConnected("bing")
    site = found["bing"].get(s["domain"])
    if not site:
        raise NotConnected("bing-access")
    days = {bing_day(x["Date"]): x for x in bing("GetRankAndTrafficStats", siteUrl=site)}
    if not days:
        return None
    end = max(days)
    r = {"end": end.isoformat(), "c": daily_series({d.isoformat(): x["Clicks"] for d, x in days.items()}, end), "i": daily_series({d.isoformat(): x["Impressions"] for d, x in days.items()}, end), "f": {w: {} for w in WINDOWS}}
    for name, method in (("queries", "GetQueryStats"), ("pgs", "GetPageStats")):
        weeks = {}
        for x in bing(method, siteUrl=site):
            weeks.setdefault(bing_day(x["Date"]), []).append(x)
        order = sorted(weeks, reverse=True)
        for w in WINDOWS:
            size, sums = bing_weeks(w, end), {}
            for i, day in enumerate(order[:2 * size]):
                for x in weeks[day]:
                    y = sums.setdefault(x["Query"], [0, 0, 0, 0, 0])  # clicks, clicks before, impressions, position x weight, weight
                    if i >= size:
                        y[1] += x["Clicks"]
                        continue
                    y[0] += x["Clicks"]
                    y[2] += x["Impressions"]
                    if x["AvgImpressionPosition"] > 0:
                        y[3] += x["AvgImpressionPosition"] * x["Impressions"]
                        y[4] += x["Impressions"]
            r["f"][w][name] = [[k, y[0], y[1], y[2], round(y[3] / y[4], 1) if y[4] else 0] for k, y in sorted(sums.items(), key=lambda z: (-z[1][0], -z[1][2])) if y[2]][:10]
    return r


# ── Analytics ───────────────────────────────────────────────────
AI_SOURCES = "chatgpt|openai|perplexity|claude|gemini|copilot|deepseek|grok|you\\.com"


def ga4_id(s):
    pid = str(s.get("ga4") or found["ga4"].get(s["domain"]) or "")
    if not pid:
        raise NotConnected("ga4-access")
    return pid


def rows(report):
    return [([v["value"] for v in l.get("dimensionValues", [])], [float(v["value"]) for v in l["metricValues"]]) for l in report.get("rows", [])]


def split_bots(report, end):
    """Bots per day, by country: many visits that do not read, scroll or click, looking at the 7 days up to each day.
    Returns (bots per day, {country: bots per day}, countries that look like bots now)."""
    first, by = end - timedelta(KEEP_DAYS - 1), {}
    for (d, country), (sessions, engaged) in rows(report):
        i = (date(int(d[:4]), int(d[4:6]), int(d[6:])) - first).days
        by.setdefault(country, [[0, 0] for _ in range(KEEP_DAYS)])[i] = [int(sessions), int(engaged)]
    bots, now = {}, []
    for country, v in by.items():
        for i in range(KEEP_DAYS):
            week = v[max(0, i - 6):i + 1]
            seen = sum(x[0] for x in week)
            if seen >= 25 and sum(x[1] for x in week) < .1 * seen:
                bots.setdefault(country, [0] * KEEP_DAYS)[i] = v[i][0]
                if i == KEEP_DAYS - 1:
                    now.append(country)
    return [sum(x) for x in zip(*bots.values())] or [0] * KEEP_DAYS, bots, now


def col_ga4(s):
    h, pid = google_or_none(), ga4_id(s)
    end = date.today() - timedelta(1)
    start = end - timedelta(KEEP_DAYS - 1)
    report = n.api(f"{GA}/{pid}:runReport", h, {"dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}], "limit": "20000",
                                             "dimensions": [{"name": "date"}, {"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}]}, timeout=60)
    org, tot, channels = {}, {}, {}
    for (d, channel), (v,) in rows(report):
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        tot[d] = tot.get(d, 0) + int(v)
        channels.setdefault(channel, {})[d] = int(v)
        if channel == "Organic Search":
            org[d] = int(v)
    r = {"end": end.isoformat(), "org": daily_series(org, end), "tot": daily_series(tot, end), "f": {}}
    bots, by_country, r["bots"] = split_bots(n.api(f"{GA}/{pid}:runReport", h, {"dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}], "limit": "100000", "dimensions": [{"name": "date"}, {"name": "country"}],
                                                                             "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}]}, timeout=60), end)
    r["ppl"] = [max(0, a - b) for a, b in zip(r["tot"], bots)]
    for f in WINDOWS:
        at, an = n.span(f, end)
        per = [{"startDate": p[0].isoformat(), "endDate": p[1].isoformat()} for p in (at, an)]
        ses = {"dateRanges": per, "metrics": [{"name": "sessions"}], "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}
        reqs = [{**ses, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "dimensions": [{"name": "country"}], "limit": "100"}, {**ses, "dimensions": [{"name": "deviceCategory"}], "limit": "10"},
                {**ses, "dimensions": [{"name": "sessionSource"}], "limit": "40", "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"matchType": "PARTIAL_REGEXP", "value": AI_SOURCES}}}},
                {"dateRanges": per, "dimensions": [{"name": "pagePath"}], "metrics": [{"name": "screenPageViews"}, {"name": "userEngagementDuration"}, {"name": "activeUsers"}], "limit": "60",
                 "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]},
                {"dateRanges": per, "metrics": [{"name": "sessions"}, {"name": "activeUsers"}, {"name": "engagementRate"}, {"name": "averageSessionDuration"}, {"name": "screenPageViews"}]}]
        rs = n.api(f"{GA}/{pid}:batchRunReports", h, {"requests": reqs}, timeout=60)["reports"]

        def pair(report, m):
            x = {}
            for (k, which), v in rows(report):
                x.setdefault(k, [0, 0])[which == "date_range_1"] = int(v[0])
            return sorted(([k, *v] for k, v in x.items()), key=lambda y: -y[1])[:m]
        pgs = {}
        for (k, which), v in rows(rs[3]):
            pgs.setdefault(k, [0, 0, 0])
            if which == "date_range_1":
                pgs[k][1] = int(v[0])
            else:
                pgs[k][0], pgs[k][2] = int(v[0]), round(v[1] / v[2]) if v[2] else 0
        pa = {}
        for (k, which), v in rows(rs[0]):
            y, i = pa.setdefault(k, [0, 0, 0, 0]), which == "date_range_1"
            y[i], y[2 + i] = int(v[0]), int(v[1])
        robot = {k: sum(n.cut(v, f, end)) for k, v in by_country.items()}
        totals = {("an" if ds[0] == "date_range_1" else "at"): v for ds, v in rows(rs[4])}
        total = lambda m, p: sum(v for d, v in m.items() if p[0].isoformat() <= d <= p[1].isoformat())
        r["f"][f] = {"channels": sorted(([k, total(m, at), total(m, an)] for k, m in channels.items() if total(m, at) or total(m, an)), key=lambda x: -x[1])[:9],
                          "country": [[k, y[0], y[1], round(100 * y[2] / y[0]) if y[0] else 0] for k, y in sorted(pa.items(), key=lambda z: -z[1][0])[:8]],
                          "robots": [k for k in sorted(robot, key=lambda k: -robot[k]) if robot[k]][:3], "devices": pair(rs[1], 4), "ai": pair(rs[2], 6), "pgs": sorted(([k, *v] for k, v in pgs.items()), key=lambda x: -x[1])[:10], "totals": totals}
    # by hour, in the property's time zone: becomes the curve of the day
    report = n.api(f"{GA}/{pid}:runReport", h, {"dateRanges": [{"startDate": "3daysAgo", "endDate": "today"}], "dimensions": [{"name": "dateHour"}, {"name": "country"}], "metrics": [{"name": "activeUsers"}], "limit": "50000"}, timeout=40)
    tz = ZoneInfo((report.get("metadata") or {}).get("timeZone") or "UTC")
    hours = {}
    for (k, country), (v,) in rows(report):
        if k.isdigit() and country not in r["bots"]:
            t = int(datetime.strptime(k, "%Y%m%d%H").replace(tzinfo=tz).timestamp())
            hours[t] = hours.get(t, 0) + int(v)
    r["hours"] = sorted([t, v] for t, v in hours.items())
    return r


def collect_live():
    """People over the last 30 minutes. The countries that look like bots (see split_bots) are counted apart."""
    if not google_h():
        return
    discover()

    def one(s):
        try:
            pid, h = ga4_id(s), google_h()
        except NotConnected:
            return
        u = f"{GA}/{pid}:runRealtimeReport"
        mins = rows(n.api(u, h, {"dimensions": [{"name": "minutesAgo"}, {"name": "country"}], "metrics": [{"name": "activeUsers"}], "limit": "5000"}))
        pgs = rows(n.api(u, h, {"dimensions": [{"name": "unifiedScreenName"}], "metrics": [{"name": "activeUsers"}], "limit": "8", "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}]}))
        country = rows(n.api(u, h, {"dimensions": [{"name": "country"}], "metrics": [{"name": "activeUsers"}], "limit": "250", "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}]}))
        tot = rows(n.api(u, h, {"metrics": [{"name": "activeUsers"}]}))
        flagged, m = (d(s["id"], "ga4") or {}).get("bots", []), {}
        for (i, c), (v,) in mins:
            if c not in flagged:
                m[int(i)] = m.get(int(i), 0) + int(v)
        bots = sum(int(v[0]) for k, v in country if k[0] in flagged)
        x = {"t": time.time(), "n": max(0, int(tot[0][1][0]) - bots) if tot else 0, "bots": bots, "min": [m.get(i, 0) for i in range(29, -1, -1)], "pgs": [[k[0], int(v[0])] for k, v in pgs]}
        with n.lock:
            live[s["id"]] = x
    with cf.ThreadPoolExecutor(4) as ex:
        for f in [ex.submit(one, s) for s in sites()]:
            try:
                f.result()
            except Exception as e:
                n.log("live", repr(e))


# ── Raptive ─────────────────────────────────────────────────────
def col_raptive(s):
    h = raptive_h()
    if not h:
        raise NotConnected("raptive")
    sid = found["rap"].get(s["domain"])
    if not sid:
        raise NotConnected("raptive-access")
    base = f"{RAPTIVE}/creator-api/v1/sites/{sid}"
    read = lambda route, **k: n.api(f"{base}/{route}" + (f"?{urllib.parse.urlencode(k)}" if k else ""), h, timeout=60)["data"]
    lim = read("date-bounds")["earningsDateBounds"]["range"]
    end, first_day = date.fromisoformat(lim["endDate"][:10]), lim["startDate"][:10]
    ls = read("earnings", startDate=max((end - timedelta(KEEP_DAYS - 1)).isoformat(), first_day), endDate=end.isoformat(), aggregationPeriod="daily", disableOverride="false")
    ls = {(l.get("date") or l["startDate"])[:10]: l for l in ls}
    r = {"end": end.isoformat(), "g": [round(v, 2) for v in daily_series({d: l.get("earnings") or 0 for d, l in ls.items()}, end)],
         "pv": daily_series({d: l.get("pageviews") or 0 for d, l in ls.items()}, end), "f": {}}
    was = d(s["id"], "raptive") or {}
    r["closed"] = time.time() if was and was["end"] != r["end"] else was.get("closed")  # when the last day showed up

    def cut(f, route, name, m, **k):
        """One breakdown of revenue. A route this site does not have returns an empty list."""
        (a, b), _ = n.span(f, end)
        try:
            v = read(route, startDate=max(a.isoformat(), first_day), endDate=b.isoformat(), **k)
        except urllib.error.HTTPError as e:
            if e.code in (401, 429):
                raise
            n.log("raptive", s["id"], route, e.code)
            return []
        if isinstance(v, dict):  # ad units: one group per device and "all" with the sum of them
            v = [{**x, "rpm": x.get("ecpm")} for x in v.get("all") or []]
        out = [[next((str(x[c]) for c in name if x.get(c)), "others"), round(x.get("earnings") or 0, 2), round(x.get("rpm") or x.get("pageRpm") or 0, 2), x.get("pageviews") or 0] for x in v if isinstance(x, dict)]
        return sorted((x for x in out if x[1] > 0), key=lambda x: -x[1])[:m]
    # 500 pages is the most one request returns, and practically all the revenue
    routes = {"pgs": ("pages/performance", ("pageUrl",), 500, {"sort": "-earnings", "page[size]": 500}), "devices": ("devices/performance", ("type",), 4, {}),
             "traffic": ("traffic-sources/performance", ("trafficSource", "source", "name"), 7, {}), "country": ("countries/performance", ("country", "countryName", "countryCode", "name"), 7, {"sort": "-earnings", "page[size]": 10}),
             "ad_units": ("ad-units/performance", ("adUnit",), 7, {})}
    with cf.ThreadPoolExecutor(4) as ex:
        fs = {(f, k): ex.submit(cut, f, route, name, m, **p) for f in WINDOWS for k, (route, name, m, p) in routes.items()}
        for (f, k), x in fs.items():
            r["f"].setdefault(f, {})[k] = x.result()
    return r


# ── publishing ──────────────────────────────────────────────────
def download(url):
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal-panel; monitor)"})
    with urllib.request.urlopen(r, timeout=20) as x:
        return x.read().decode(errors="replace")


def read_feed(url, since):
    """Feed items since `since`. The feed only has the latest 10 and may have a pinned one out of order."""
    out = {}
    for i in download(url).split("<item>")[1:]:
        t = parsedate_to_datetime(re.search(r"<pubDate>(.*?)</pubDate>", i)[1]).timestamp()
        if t >= since:
            title = re.sub(r"^<!\[CDATA\[|\]\]>$", "", re.search(r"<title>(.*?)</title>", i, re.S)[1])
            out[re.search(r"<link>(.*?)</link>", i)[1]] = (t, unescape(title))
    return out


def read_sitemap(s, since, cache):
    """Published since `since`: the sitemap says what changed and the page says when it was published (read only once).
    Returns (articles, remaining): new pages are read a few at a time to go easy on the site."""
    cut = datetime.fromtimestamp(since, timezone.utc).isoformat()[:19]
    pairs = lambda xml: [(m[1], m[2]) for m in re.finditer(r"<loc>(.*?)</loc>\s*<lastmod>(.*?)</lastmod>", xml)]
    others = tuple(u.split("/feed")[0] + "/" for u in s.get("translation_feeds", []))
    urls = [(t2, u) for m, t in pairs(download(f"https://{s['domain']}/sitemap.xml")) if "post-sitemap" in m and t[:19] >= cut
            for u, t2 in pairs(download(m)) if t2[:19] >= cut and not u.startswith(others)]
    urls = [u for _, u in sorted(urls, reverse=True)]

    def data(u):
        try:
            h = download(u)
            t = re.search(r'article:published_time"\s+content="([^"]+)"', h)
            title = re.search(r'og:title"\s+content="([^"]+)"', h)
            cache[u] = [n.epoch(t[1]) if t else 0, unescape(title[1]) if title else u]
        except Exception as e:
            n.log("article", u, repr(e))
    unread = [u for u in urls if u not in cache]
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(data, unread[:60]))
    return {u: tuple(cache[u]) for u in urls if cache.get(u, [0])[0] >= since}, max(0, len(unread) - 60)


def col_posts(s):
    if s.get("auto"):
        raise NotConnected("no-feed")
    zero = n.midnight()
    start = n.midnight(-30)  # enough for a whole month
    cache = articles.setdefault(s["id"], n.read_json(n.STATE / f"posts-{s['id']}.json", {}))
    try:
        items, remaining = read_sitemap(s, start, cache)
        n.write_json(n.STATE / f"posts-{s['id']}.json", cache)
    except Exception as e:  # no such sitemap: only today can be guaranteed
        n.log("sitemap", s["id"], repr(e))
        items, remaining = {}, None
    items.update(read_feed(s["feed"], start))
    days = [0] * 31
    for t, _ in items.values():
        days[(datetime.fromtimestamp(t).date() - date.today()).days + 30] += 1
    translated = []
    for u in s.get("translation_feeds", []):
        try:
            translated += [[t, u.rsplit("/", 3)[-3]] for t, _ in read_feed(u, zero).values()]
        except Exception as e:
            n.log("feed", u, repr(e))
    return {"day": date.today().isoformat(), "days": days if remaining is not None else None, "remaining": remaining, "translated": translated,
            "posts": [{"t": t, "title": title, "url": u} for u, (t, title) in sorted(items.items(), key=lambda x: -x[1][0])][:70]}


def col_pages(s):
    """Title, date and topic of the pages that earn, read from the pages themselves: a few at a time, each one only once."""
    r = d(s["id"], "raptive")
    if not r:
        raise NotConnected("no-revenue")
    f = n.STATE / f"pages-{s['id']}.json"
    known = details.setdefault(s["id"], n.read_json(f, {}))
    earned = {}
    for x in r["f"].values():
        for path, v, *_ in x.get("pgs", []):
            earned[path] = max(v, earned.get(path, 0))
    unread = [p for p in sorted(earned, key=lambda p: -earned[p]) if p not in known and p.startswith("/")]

    def read(p):
        try:
            h = download(f"https://{s['domain']}{urllib.parse.quote(p, safe='/%-_.~')}")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):  # gone: nothing more to learn from it
                known[p] = [0, "", ""]
            return
        except Exception as e:
            return n.log("page", s["id"], repr(e))
        at = lambda k: (m := re.search(rf'<meta[^>]+property="{k}"\s+content="([^"]*)"', h)) and unescape(m[1])
        t = at("article:published_time")
        known[p] = [int(n.epoch(t)) if t else 0, re.split(r" [-|–] (?=[^-|–]*$)", at("og:title") or "")[0], at("article:section") or ""]
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(read, unread[:60]))
    n.write_json(f, known)
    return {"remaining": sum(p not in known for p in unread)}


class Mcp:
    """Minimal MCP client over HTTP. Only calls read-only tools."""
    READ_ONLY = {"studio_list_items", "studio_list_schedule", "studio_read_seo_catalog_audit"}

    def __init__(self, url, key):
        self.url, self.i, self.h = url, 0, {
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "today", "version": "1.0"}})
        self.rpc("notifications/initialized", {}, notice=True)

    def rpc(self, method, params, notice=False):
        self.i += 1
        body = {"jsonrpc": "2.0", "method": method, "params": params, **({} if notice else {"id": self.i})}
        r = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=self.h)
        with n.opener.open(r, timeout=30) as x:
            if x.headers.get("Mcp-Session-Id"):
                self.h["Mcp-Session-Id"] = x.headers["Mcp-Session-Id"]
            txt = x.read().decode()
        if notice or not txt.strip():
            return None
        if not txt.lstrip().startswith("{"):  # SSE
            ms = [json.loads(l[5:]) for l in txt.splitlines() if l.startswith("data:") and l[5:].strip()]
            m = next(m for m in ms if m.get("id") == self.i)
        else:
            m = json.loads(txt)
        if m.get("error"):
            raise RuntimeError(m["error"].get("message"))
        return m["result"]

    def use(self, name, **args):
        if name not in self.READ_ONLY:
            raise ValueError(name)
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        txt = r["content"][0]["text"]
        if r.get("isError"):
            raise RuntimeError(txt[:200])
        return json.loads(txt)


def mcp_do(s):
    key = n.secret(f"mcp-{s['id']}.key")
    if not s.get("mcp"):
        raise NotConnected("no-mcp")
    if not key:
        raise NotConnected("mcp")
    return Mcp(s["mcp"], key)


def col_schedule(s):
    m, before, drafts = mcp_do(s), None, []
    for _ in range(8):  # latest 200 posts
        p = m.use("studio_list_items", section="posts", **({"before": before} if before else {}))
        drafts += [i for i in p["items"] if i["status"] != "published"]
        before = p["next"]
        if not before:
            break
    scheduled = []
    for i in drafts[:80]:
        for e in (m.use("studio_list_schedule", section="posts", id=i["id"]) or {}).get("entries", []):
            if e["action"] == "publish" and e["state"] in ("queued", "processing"):
                scheduled.append({"t": n.epoch(e["scheduledFor"]), "title": i["title"], "loc": (i["locale"] or "en").lower(), "id": i["id"]})
    scheduled.sort(key=lambda a: a["t"])
    known = {a["id"] for a in scheduled}
    return {"scheduled": scheduled, "drafts": [{"id": i["id"], "title": i["title"], "loc": (i["locale"] or "en").lower(), "st": i["status"], "t": n.epoch(i["updatedAt"])} for i in drafts if i["id"] not in known][:40]}


ISSUES = {"isolated-translation": "Translations not linked to the original", "missing-description": "No description", "missing-title": "No SEO title", "duplicate-title": "Duplicate title",
             "duplicate-description": "Duplicate description", "long-title": "Long title", "long-description": "Long description", "short-description": "Short description", "noindex": "Kept out of the index on purpose"}


def col_audit(s):
    a = mcp_do(s).use("studio_read_seo_catalog_audit")
    return {"loc": [[(x["locale"] or "en").lower(), x["published"], x["noindex"]] for x in a.get("locales", [])], "problems": sorted(([ISSUES.get(i["issue"], i["issue"]), i["total"],
            [f"{e['title']} ({e['locale']})" for e in i.get("examples") or []][:8]] for i in a.get("issues") or []), key=lambda x: -x[1])}


def col_index(s):
    """Has Google indexed last week's posts yet? Asks about a few at a time; an indexed one is not asked again."""
    h = google_or_none()
    prop = s.get("gsc") or found["gsc"].get(s["domain"])
    p = (data.get(s["id"], {}).get("posts") or {}).get("d")
    if not prop or not p:
        raise NotConnected("no-feed")
    now = time.time()
    queue = [x for x in p["posts"] if now - 7 * 86400 < x["t"] < now - 1200]

    def stale(u, t):
        i = inspected.get(u)
        return not i or (not i["ok"] and now - i["t"] > (3 * 3600 if now - t < 2 * 86400 else 12 * 3600))

    def one(x):
        try:
            r = n.api("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", h, {"inspectionUrl": x["url"], "siteUrl": prop, "languageCode": LANG}, timeout=60)
            i = r["inspectionResult"]["indexStatusResult"]
            inspected[x["url"]] = {"t": now, "ok": i.get("verdict") == "PASS", "st": i.get("coverageState"), "seen": n.epoch(i["lastCrawlTime"]) if i.get("lastCrawlTime") else None}
        except Exception as e:
            n.log("indexing", x["url"], repr(e))
    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(one, [x for x in queue if stale(x["url"], x["t"])][:24]))
    for u in [u for u, i in inspected.items() if now - i["t"] > 12 * 86400]:
        del inspected[u]
    return {"n": len(queue)}


SOURCES = {"posts": (col_posts, 600), "schedule": (col_schedule, 600), "gsc": (col_gsc, 3600), "recent": (col_recent, 1200), "ga4": (col_ga4, 1800),
          "raptive": (col_raptive, 3600), "bing": (col_bing, 3 * 3600), "index": (col_index, 1800), "audit": (col_audit, 6 * 3600), "pages": (col_pages, 600)}  # the slowest one last
CONNECTION = {"google", "gsc-access", "ga4-access", "raptive", "raptive-access", "mcp", "bing", "bing-access"}


def one_site(s):
    for name, (f, ttl) in SOURCES.items():
        a = data.get(s["id"], {}).get(name, {})
        # the day turned: "posts today" must reset right away
        rolled_over = name == "posts" and a.get("d") and a["d"]["day"] != date.today().isoformat()
        if time.time() - a.get("t", 0) < (300 if a.get("missing") in CONNECTION else ttl) and not rolled_over:
            continue
        r = {"t": time.time(), "ok": a.get("ok"), "d": a.get("d"), "error": None, "missing": None}
        try:
            r["d"] = f(s)
            r["ok"] = time.time()
        except NotConnected as e:
            r.update(d=None, missing=str(e))
        except urllib.error.HTTPError as e:
            detail = e.read(600).decode(errors="replace")
            n.log("seo", s["id"], name, e.code, re.sub(r"\s+", " ", detail)[:300])
            r["error"] = {401: "credential rejected", 403: "no permission", 429: "rate limited"}.get(e.code, f"error {e.code}")
            r["t"] -= ttl - 300  # try again in 5 min
        except Exception as e:
            n.log("seo", s["id"], name, repr(e))
            r["error"], r["t"] = "no response", r["t"] - ttl + 300
        with n.lock:
            data.setdefault(s["id"], {})[name] = r
        n.dirty.set()


def collect():
    try:
        discover()
    except Exception as e:
        n.log("seo discovery", repr(e))
    ss = sites()
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(one_site, ss))
    with n.lock:
        for k in [k for k in data if k not in {s["id"] for s in ss}]:
            del data[k]
        n.write_json(n.STATE / "seo.json", {"data": data, "inspected": inspected, "found": {**found, "t": 0}})


def d(sid, source):
    """Last good reading of a source, or None."""
    return (data.get(sid, {}).get(source) or {}).get("d")


def total(v, w, end, skip=0):
    """Sum of a daily series, whose last value is the day `end`, over a period (skip=1: the one before it)."""
    return sum(n.cut(v, w, date.fromisoformat(end), skip))


def revenue():
    """Daily revenue of every site together, up to the last day all of them have closed: (end, values, [(site, end, values)])."""
    by_site = [(s, r["end"], r["g"]) for s in sites() if (r := d(s["id"], "raptive"))]
    if not by_site:
        return None
    end = min(e for _, e, _ in by_site)
    by_site = [(s, end, v[:len(v) - (date.fromisoformat(e) - date.fromisoformat(end)).days]) for s, e, v in by_site]
    size = min(len(v) for *_, v in by_site)
    return end, [round(sum(x), 2) for x in zip(*(v[-size:] for *_, v in by_site))], by_site


def month_pace(v, end):
    """(where this month closes at the average of the last 7 days, its last day, total of the month before)."""
    day = date.fromisoformat(end)
    (first, _), (before, _) = n.span("mtd", day)
    last = (first + timedelta(31)).replace(day=1) - timedelta(1)
    size = (first - before).days
    whole = v[len(v) - day.day - size:len(v) - day.day] if len(v) >= day.day + size else []
    return sum(v[-day.day:]) + (last - day).days * sum(v[-7:]) / 7, last, sum(whole)


def load():
    x = n.read_json(n.STATE / "seo.json", {})
    data.update(x.get("data", {}))
    for sources in data.values():  # what an update added is read right away
        for name, r in sources.items():
            y = r.get("d") or {}
            if "f" in y and set(WINDOWS) - set(y["f"]) or name == "raptive" and y and "closed" not in y:
                r["t"] = 0
            if name == "ga4" and y and "ppl" not in y:
                r.update(t=0, d=None)
    for f in n.STATE.glob("pages-*.json"):
        details[f.stem.removeprefix("pages-")] = n.read_json(f, {})
    inspected.update(x.get("inspected", {}))
    found.update(x.get("found", {}))


# ── what each post earned ───────────────────────────────────────
AGES = ((30, "Up to 30 days"), (180, "1 to 6 months"), (365, "6 to 12 months"), (1095, "1 to 3 years"), (0, "Over 3 years"))


def earners(sid, w):
    """Posts that earned in a period, the best first: [{path, title, topic, t, usd, views}]. The home page and lists are left out once they are known."""
    r, known, out = d(sid, "raptive"), details.get(sid, {}), []
    for path, v, _, views in (r["f"].get(w) or {}).get("pgs", []):
        t, title, topic = known.get(path, (None, "", ""))
        if path != "/" and t != 0:
            out.append({"path": path, "title": title, "topic": topic, "t": t, "usd": v, "views": views})
    return out


def age(t, end):
    """Position in AGES of something published at `t`."""
    k = (end - date.fromtimestamp(t)).days
    return next((i for i, (lim, _) in enumerate(AGES) if k < lim), len(AGES) - 1)


def hour_by_hour(points, settling):
    """(today, yesterday) by hour of the day. The latest hours, still being counted, are left out."""
    z, by = int(n.midnight()), {x[0]: x[1] for x in points}
    now, before = [by.get(z + 3600 * i) for i in range(24)], [by.get(z - 86400 + 3600 * i, 0) for i in range(24)]
    last = max((i for i, v in enumerate(now) if v is not None), default=-1)
    return [v or 0 for v in now[:max(0, last + 1 - settling)]], before
