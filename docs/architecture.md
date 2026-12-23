# Architecture

```
browser ──> tailscale serve :8443 ──> Glance 127.0.0.1:8090 ──> collector 127.0.0.1:8091
                                        │  serves web/ at /assets
                                        └─ web/data/ : rendered pages and live values, written by the collector
```

The **collector** (Python, standard library plus `cryptography`) gathers the data in the background and keeps the seven pages ready as HTML. **Glance** is the frame: menu, routes and files. The **browser** reads `live.json` every 5 s and, when the page changes, swaps only what changed.

## Folders

| Folder | What is there |
|---|---|
| `collector/` | the program; `panel.py` is both the service and the `panel` command |
| `locales/` | translations of the interface |
| `web/` | CSS, JavaScript, fonts and icons |
| `config/` | Glance pages, pinned Glance version and the example configuration |
| `systemd/` | user services and the update timer |
| `scripts/` | see below |

| Script | What it does |
|---|---|
| `rehearse.sh` | tests this copy with your data, without touching the live dashboard |
| `apply.sh` | puts the installed version live |
| `update.sh` | does both when `main` moves |
| `demo.sh` | the whole dashboard with made-up data |
| `check.py` | syntax and translations; also runs on GitHub |
| `privacy.py` | looks for your personal data in the files and in the git history |
| `screenshots.cjs` | retakes the images in the README from the demo |

## Modules and sources

| Module | What it collects | From where | Every |
|---|---|---|---|
| `ai.py` | quotas per account | each service's usage API, with the existing login | 3 min |
| | tokens by tool, project and model | logs in `~/.claude`, `~/.omp`, `~/.codex`, `~/.hermes` | 30 s |
| | 9router: use by model, client and connection | `~/.9router/db/data.sqlite`, only the requests since the last reading | 30 s |
| `agents.py` | open sessions | processes and files of each agent | 10 s |
| | Orca queue, bots and automations; an item about a PR that is no longer open on GitHub is not counted as in progress | `~/.orca` | 30 s |
| | installed versions | `--version` and the npm registry | 6 h |
| `infra.py` | sites | one full visit to each | 1 min |
| | domain expiry | RDAP, from the official registry in IANA's list | 6 h |
| | Dokploy | the server's API, and a log of deploys kept here, because Dokploy deletes the old ones | 1 min, slow parts from 3 min to 1 h |
| | tailnet, processes | `tailscale status`, `/proc` | 1 min, 30 s |
| | CPU, memory, network | `/proc` | 5 s, kept as 10 min averages for 7 days |
| `github.py` | repositories of organizations | GitHub's GraphQL, through `gh` | 5 min |
| `agenda.py` | calendars, with repetitions and exceptions | each `.ics` link | 5 min |
| `projects.py` | progress, milestones, stories and artwork of projects | the project folder, or a copy of its remote when that is newer ([how](projects.md)) | 5 min |
| `seo.py` | Search Console, Analytics, Raptive, feed, MCP | official APIs and the site itself | each source at its own pace (`SOURCES`) |
| | Bing: clicks, searches and pages | Bing Webmaster Tools API | 3 h |
| | title, date and topic of the posts that earn | the posts themselves, each one once, kept in `pages-<site>.json` | up to 60 every 10 min |
| | visitors now | Analytics in real time | 1 min |

Calendar reminders are the browser's job: `live.json` carries the events of the next 12 hours and `web/panel.js` shows a system notification through `web/sw.js`, which has no other role and caches nothing.

**Since your last visit.** `news.json` has the events of the last 7 days, with a kind for each one (`KINDS` in `pages.py`). The browser remembers when it was last here (`panel-visit`), counts what came after and fills the strip on Today. Half an hour away starts a new visit. Nothing about visits leaves the browser.

**People and bots.** Analytics does not say which visits are bots, so this is an estimate: a country with 25 visits or more in 7 days and under 10% of them engaged is counted as bots (`split_bots` in `seo.py`). Totals named "people" leave those countries out.

**When a page does not come.** `panel.js` draws an outline while it waits. After 9 s it says what is wrong (the collector stopped, or this device lost contact), offers a button and tries again every 5 s.

`core.py` has what is shared (paths, HTTP, dates, numbers). `ui.py` has the visual blocks. `pages.py` builds the pages and the list of what needs you on Today. `i18n.py` picks the language.

## Project rules

- **Read-only.** No collector writes to an external service or to the files of other programs. Other programs' SQLite is opened with `mode=ro`.
- **Local and tailnet only.** The services listen on `127.0.0.1`. Do not use `tailscale funnel`.
- **No secrets on the page or in the log.** In Dokploy, do not use routes that return environment variables (`application.one`, `compose.one`).
- **A followed project is never touched.** Not even a `git fetch`: newer commits go to a copy in the state folder. Only its images are published, on this machine.
- **A calendar link is a key.** It stays in `secrets/`, and errors about it never include the address.
- **A failing source does not take the page down:** the last reading stays, with a notice.
- **AI quotas without insisting.** Restarting does not repeat recent queries. If a service asks to wait, the dashboard waits 5 to 30 min, and only says so when the last reading is more than half an hour old.
- **Missing is not an error.** A program that is not on the machine does not show up.

## Periods

A card that can show more than one period uses `periods(name, options)` for the buttons and `by_period(name, options, f)` for the content: every period is in the HTML, and the browser shows the chosen one and remembers it under `name`. Each place has its own name (`t-` on Today, `i-` on Infra).

What Infra keeps in the state folder, and for how long:

| File | What | How long |
|---|---|---|
| `history.json` | checks and response of each site, every 30 min | 7 days |
| `sites.json` | checks and response of each site, per day; outages | 90 days |
| `machine.json`, `machine-history.json` | CPU, memory and network, every 30 s and every 10 min | 1 hour, 7 days |
| `deploys.json` | deploys of each Dokploy server | 90 days |

A period the history does not cover is never passed off as complete: a time without readings stays empty, the uptime says how many days it covers, and a deploy period only becomes an option when the log covers all of it.

## Languages

The English text is the key. In Python, `T("Runs out {}", when)` looks it up in `locales/<language>.json`; in `web/panel.js`, `T('Go to…')` looks it up in the `PT` table at the top. Two uses of one English word that need different translations get a suffix that is never shown: `T("open#2")`.

Collectors always store English, so switching languages does not depend on collecting again. `L(value)` translates a stored value when the page is drawn.

To add a language:

1. copy `locales/pt-BR.json` to `locales/<code>.json` and translate the values, keeping every `{}`;
2. add its table to `web/panel.js`, next to `PT`;
3. review the date and number formats in `collector/core.py` and `web/panel.js`, where only `en` is told apart from `pt-BR` today;
4. run `scripts/check.py` and `scripts/demo.sh <code>`.

## Changing a page

```bash
gh repo fork alanfrigo/personal-panel --clone && cd personal-panel
scripts/rehearse.sh --keep    # opens this copy at http://127.0.0.1:8290, with your data
scripts/rehearse.sh           # full test, the same one automatic updates run
git commit -am "…" && git push
```

The rehearsal uses the Glance, configuration and keys already installed on the machine, and a copy of the history.

**New block on a page:** collect it in a module, keep it in a module variable under `n.lock`, schedule it in `serve()` in `panel.py` and draw it in `pages.py` with `block(...)`.

**Period selector:** `periods(name, options)` draws it and `by_period(name, options, f)` calls `f` once per period; the browser shows the chosen one and remembers it under `name`, so give each card its own (`t-` on Today, `a-` on AI and Agents). Offer only periods the source really covers: AI use has 24 h, 7 days, 30 days and this month (`ai.WINDOWS`), agent activity has 24 h and 7 days (`agents.WINDOWS`). `ai.reach(w)` says when a period starts and which stretch it is compared with; the comparison only shows when the records go back that far, and Claude Code deletes its logs after 30 days.

**New item on Today:** add an `add(severity, area, title, link, detail)` in `pending()`; severity 0 is urgent and 1 is a warning.

**New Glance version:** change `VERSION` and both sha256 in `config/glance.version`. The values are on the release page on GitHub.

The Mona Sans fonts are under the SIL OFL 1.1 license (`web/mona-LICENSE.txt`).
