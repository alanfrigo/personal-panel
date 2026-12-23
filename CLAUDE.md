# Personal Panel

A personal dashboard on top of Glance. Read `docs/architecture.md` before changing code. Code, comments, commits and documentation are in English; the interface is in English and Brazilian Portuguese.

## Workflow

- Work in a separate clone. **Never edit `~/.local/share/personal-panel`**: it is the installed copy, and changes there block updates.
- Change, run `scripts/rehearse.sh` and `scripts/privacy.py`, commit and push to `main`. Installed machines update themselves within about two minutes; confirm with `panel doctor`.
- Changed an option, command, data source or flow? Update the documentation in the same commit.
- Changed the look? Retake the images with `scripts/screenshots.cjs`, always from `scripts/demo.sh`, never from the real dashboard.

## Periods

- A card with a period uses `periods(name, …)` for the buttons and `by_period(name, …, f)` for the content (`ui.py`). The name is what the browser remembers: `t-` for cards on Today, and one prefix per page.
- Dates come from `n.span` and `n.cut`, and `cutDays` in `panel.js` follows the same rule. `mtd` is this month so far, compared with the same days of last month.
- Offer only periods the stored data covers.

## Privacy

Treat this repository as public. Nothing personal goes into files, images, commit messages, branch names or authorship: domains, sites, servers, IPs, machine and tailnet names, e-mails, clients, organizations, repositories, keys. Use `example.com`, generic names, and GitHub's `noreply` e-mail in commits. `scripts/privacy.py` compares the files and the history with the machine's real data.

## Texts

- Every visible text goes through `T("English text {}", value)` in Python or `T('…')` in `web/panel.js`, with its translation in `locales/pt-BR.json` or in the `PT` table of `panel.js`. `scripts/check.py` fails if one is missing.
- Collectors store plain English; `L(value)` translates it when the page is drawn.

## Fixed rules

- Local or tailnet access only. No `funnel`, nothing listening outside `127.0.0.1`.
- GitHub: organization repositories only, never personal ones.
- The dashboard only reads. Do not extend `Mcp.READ_ONLY` with tools that write, nor use Dokploy routes that return environment variables.
- A followed project (`projects.py`) is never written to, not even with `git fetch`.
- An update never changes the machine's configuration.

## Look

Vibrant colors, modern, detailed, no clutter, functional. Each area has one color. Text in ink, not in the series color; state never by color alone. Check at 390, 1440 and 2560 px, in both languages, with no horizontal scroll and a minimum contrast of 4.5:1.
