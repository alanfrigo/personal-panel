"""GitHub, organization repositories only: vulnerabilities, builds, PRs and commits. Uses the `gh` login, queries only."""
import concurrent.futures as cf
import json
import os
import subprocess
import time
from datetime import date, datetime, timedelta

import core as n

data = {}
ACTIVE = 90 * 86400
DAYS = 31  # a whole month
PAGES = 10  # of 100 commits per repository

REPOS = """query($f:String){viewer{login repositories(first:100,after:$f,isArchived:false,
ownerAffiliations:[ORGANIZATION_MEMBER,COLLABORATOR]){pageInfo{hasNextPage endCursor}
nodes{nameWithOwner isInOrganization viewerPermission}}}}"""
DETAIL = """query($o:String!,$r:String!,$d:GitTimestamp!){repository(owner:$o,name:$r){nameWithOwner name url isPrivate pushedAt description
primaryLanguage{name} issues(states:OPEN){totalCount} refs(refPrefix:"refs/heads/",first:1){totalCount} latestRelease{tagName publishedAt url}
defaultBranchRef{name target{... on Commit{committedDate statusCheckRollup{state contexts(first:20){nodes{__typename
... on StatusContext{context state description targetUrl} ... on CheckRun{name conclusion detailsUrl}}}}
history(first:100,since:$d){totalCount pageInfo{hasNextPage endCursor} nodes{oid url committedDate messageHeadline author{name user{login}}}}}}}
pullRequests(states:OPEN,first:30,orderBy:{field:UPDATED_AT,direction:DESC}){totalCount nodes{number title url createdAt updatedAt isDraft mergeable additions deletions
author{login} commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}
vulnerabilityAlerts(first:100,states:OPEN){totalCount nodes{number createdAt securityAdvisory{summary permalink}
securityVulnerability{severity vulnerableVersionRange firstPatchedVersion{identifier} package{name}}}}}}"""
LOG = """query($o:String!,$r:String!,$d:GitTimestamp!,$a:String){repository(owner:$o,name:$r){defaultBranchRef{target{... on Commit{
history(first:100,since:$d,after:$a){pageInfo{hasNextPage endCursor} nodes{committedDate author{name user{login}}}}}}}}}"""
REVIEWS = """{search(query:"is:open is:pr review-requested:@me archived:false",type:ISSUE,first:50){
nodes{... on PullRequest{number title url createdAt repository{name isInOrganization}}}}}"""
SEVERITY = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3}


def gql(query, **variables):
    p = subprocess.run(["gh", "api", "graphql", "--input", "-"], text=True, capture_output=True, timeout=40,
                       input=json.dumps({"query": query, "variables": variables}), env={**os.environ, "PATH": n.BIN})
    try:
        d = json.loads(p.stdout)
    except ValueError:
        raise RuntimeError(p.stderr.strip()[:200] or "no response")
    if not d.get("data"):
        raise RuntimeError(str(d.get("errors") or d.get("message"))[:200])
    return d["data"]


def one_repo(name):
    owner, r = name.split("/")
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(n.midnight(1 - DAYS)))
    for attempt in (1, 2):
        try:
            x = gql(DETAIL, o=owner, r=r, d=since)["repository"]
            break
        except RuntimeError:  # GitHub returns 502 now and then on large queries
            if attempt == 2:
                raise
            time.sleep(2)
    ref = x["defaultBranchRef"] or {}
    target = ref.get("target") or {}
    ck = target.get("statusCheckRollup") or {}
    bad = [{"name": c.get("context") or c.get("name"), "detail": c.get("description") or "", "url": c.get("targetUrl") or c.get("detailsUrl")}
            for c in (ck.get("contexts") or {}).get("nodes", []) if (c.get("state") or c.get("conclusion")) in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED")]
    hs = target.get("history") or {"totalCount": 0, "nodes": []}
    who = lambda c: (c["author"].get("user") or {}).get("login") or c["author"].get("name") or "?"
    log, page = [[n.epoch(c["committedDate"]), who(c)] for c in hs["nodes"]], hs.get("pageInfo") or {}
    for _ in range(PAGES - 1):  # a busy repository goes well past the first 100
        if not page.get("hasNextPage"):
            break
        more = gql(LOG, o=owner, r=r, d=since, a=page["endCursor"])["repository"]["defaultBranchRef"]["target"]["history"]
        log, page = log + [[n.epoch(c["committedDate"]), who(c)] for c in more["nodes"]], more["pageInfo"]
    cms = [{"t": n.epoch(c["committedDate"]), "title": c["messageHeadline"], "url": c["url"], "sha": c["oid"][:7],
            "by": who(c)} for c in hs["nodes"]]
    prs = [{"number": p["number"], "title": p["title"], "url": p["url"], "start": n.epoch(p["createdAt"]), "t": n.epoch(p["updatedAt"]), "drafts": p["isDraft"],
            "conflict": p["mergeable"] == "CONFLICTING", "additions": p["additions"], "deletions": p["deletions"], "by": (p["author"] or {}).get("login") or "?",
            "ci": ((p["commits"]["nodes"] or [{"commit": {}}])[0]["commit"].get("statusCheckRollup") or {}).get("state")} for p in x["pullRequests"]["nodes"]]
    vs = [{"g": v["securityVulnerability"]["severity"], "package": v["securityVulnerability"]["package"]["name"], "title": v["securityAdvisory"]["summary"],
           "url": v["securityAdvisory"]["permalink"], "fix": (v["securityVulnerability"]["firstPatchedVersion"] or {}).get("identifier"), "t": n.epoch(v["createdAt"])}
          for v in x["vulnerabilityAlerts"]["nodes"]]
    vs.sort(key=lambda v: (SEVERITY.get(v["g"], 9), v["package"]))
    return {"id": n.slug(x["name"]), "name": x["name"], "org": owner, "url": x["url"], "push": n.epoch(x["pushedAt"]), "lang": (x["primaryLanguage"] or {}).get("name"),
            "desc": x["description"], "issues": x["issues"]["totalCount"], "branches": x["refs"]["totalCount"], "ver": x["latestRelease"], "branch": ref.get("name"),
            "ci": ck.get("state"), "ci_failures": bad, "last": n.epoch(target.get("committedDate")), "commits": cms, "log": log,
            "prs": prs, "n_prs": x["pullRequests"]["totalCount"], "vulns": vs, "n_vulns": x["vulnerabilityAlerts"]["totalCount"]}


def collect():
    global data
    try:
        names, end = [], None
        while True:
            v = gql(REPOS, f=end)["viewer"]
            r = v["repositories"]
            names += [x["nameWithOwner"] for x in r["nodes"] if x["isInOrganization"] and x["viewerPermission"] == "ADMIN"]
            end = r["pageInfo"]["endCursor"]
            if not r["pageInfo"]["hasNextPage"]:
                break
        with cf.ThreadPoolExecutor(4) as ex:
            rev = ex.submit(gql, REVIEWS)
            repos = list(ex.map(one_repo, names))
        rev = [{"number": p["number"], "title": p["title"], "url": p["url"], "repo": p["repository"]["name"], "t": n.epoch(p["createdAt"])}
               for p in rev.result()["search"]["nodes"] if p and p["repository"]["isInOrganization"]]
        repos.sort(key=lambda r: -(r["push"] or 0))
        fresh = {"repos": repos, "rev": rev, "me": v["login"], "t": time.time(), "error": None}
    except Exception as e:
        n.log("github", repr(e))
        fresh = {**data, "error": "GitHub login expired: run gh auth login" if "auth" in str(e).lower() or "401" in str(e) else "GitHub did not respond"}
    with n.lock:
        data = fresh
    n.write_json(n.STATE / "code.json", fresh)


def active_repos():
    return [r for r in data.get("repos", []) if time.time() - (r["last"] or 0) < ACTIVE]


def log(r, first=None):
    """[when, who] of each commit since the day `first`; without it, the last 30 days."""
    t = datetime.combine(first or date.today() - timedelta(29), datetime.min.time()).timestamp()
    return [x for x in r.get("log") or [[c["t"], c["by"]] for c in r["commits"]] if x[0] >= t]


def severe(r):
    """(critical, high) open alerts."""
    return sum(v["g"] == "CRITICAL" for v in r["vulns"]), sum(v["g"] == "HIGH" for v in r["vulns"])


def load():
    data.update(n.read_json(n.STATE / "code.json", {}))
