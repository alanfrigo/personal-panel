<div align="center">

<img src="docs/images/cover.png" alt="Everything you run, one screen. Seven phone screens in seven colors: today, AI, agents, infra, code, projects and SEO" width="100%">

# Personal Panel

**One private dashboard for your AI plans, coding agents, sites, servers, code, projects and SEO.**<br>
It runs on your own machine, speaks English and Brazilian Portuguese, and updates itself.

[![License: MIT](https://img.shields.io/badge/license-MIT-cdfb0a?style=for-the-badge&labelColor=0a0a0c)](LICENSE)
[![Built on Glance](https://img.shields.io/badge/built_on-Glance-ff7a2a?style=for-the-badge&labelColor=0a0a0c)](https://github.com/glanceapp/glance)
![Python 3.12+](https://img.shields.io/badge/python-3.12+-4a98ff?style=for-the-badge&labelColor=0a0a0c)
![Languages: en, pt-BR](https://img.shields.io/badge/languages-en_·_pt--BR-ae7dff?style=for-the-badge&labelColor=0a0a0c)
![Linux with systemd](https://img.shields.io/badge/linux-systemd-ff72ae?style=for-the-badge&labelColor=0a0a0c)

[Install](#install) · [Pages](#seven-pages) · [Language](#language) · [Configure](#configure) · [How it works](#how-it-works) · [Docs](#documentation)

</div>

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/alanfrigo/personal-panel/main/install.sh)
```

<img src="docs/images/today.png" alt="Today page: what needs attention as colored cards, and a timeline of the day with AI, agents, code, infra and site lanes">

Personal Panel opens with what needs you: the meeting about to start, the plan about to run out, the agent waiting for an answer, the build that broke, the certificate about to expire. When nothing does, it says so.

- **Answers first.** Every page starts with a sentence, not a wall of charts. Click any name for the full story.
- **Private.** It listens on `127.0.0.1` only and, if you want, on your [Tailscale](https://tailscale.com) network. No account, no telemetry, no cloud.
- **Read-only.** It never changes anything in your services or in the files of other programs.
- **Light.** Python's standard library and one small package for Google sign-in. No Docker, no Node, no database.
- **Looks after itself.** Each new version is tested on your machine, with your data, before it goes live. If it fails, the previous one stays.

> All images show made-up data, from the [demo mode](#try-it-with-made-up-data).

## Seven pages

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/ai.png" alt="AI page: the headline says which plan runs out today, and at what time">
<h3>AI</h3>
How much is left in each Claude, Codex and Antigravity account, and <b>when it runs out</b> at the current pace. Tokens by tool, project and model, plus <a href="https://github.com/decolua/9router">9router</a>, in 24 hours, 7 days, 30 days or this month.
</td>
<td width="50%" valign="top">
<img src="docs/images/agents.png" alt="Agents page: sessions working now, by tool">
<h3>Agents</h3>
Live sessions from Claude Code, Codex, Orca, Hermes and OMP: what each is doing, where, and who is waiting for you. Bot queues, automations and installed versions.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/images/infra.png" alt="Infra page: every site with response time, uptime, certificate and domain">
<h3>Infra</h3>
Sites with response time, uptime, certificate and domain expiry. <a href="https://dokploy.com">Dokploy</a> servers with services, deploys and backups. This machine, live, and your tailnet.
</td>
<td valign="top">
<img src="docs/images/code.png" alt="Code page: the broken build in the headline, commits per repository below">
<h3>Code</h3>
Your GitHub organizations: commits, pull requests, builds and serious vulnerabilities, grouped by the package to update.
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/images/seo.png" alt="SEO page: search clicks, chart and main numbers for the selected site">
<h3>SEO</h3>
Search Console, Analytics, Bing and Raptive side by side, per site and period: what works, what fell, what each post earned by age and topic, today hour by hour, and people apart from bots.
</td>
<td valign="top">
<img src="docs/images/sheet.png" alt="Side sheet of a site with uptime, response time and certificate">
<h3>Details on demand</h3>
Sites, servers, repositories and sessions open a side sheet with everything known about them. The address can be saved or shared across your devices.
</td>
</tr>
</table>

### What you are building, as a voyage

<img src="docs/images/projects.png" alt="Projects page: a pixel art lighthouse behind the headline 59.6% of the way to 1.0, with the weight of each area below">

Point it at a project folder and the **Projects** page reads the progress from its changelog: how far it is, what that number is made of, and what changed. Your own artwork is the cover, by day and by night.

<img src="docs/images/route.png" alt="The route to 1.0 as a nautical chart, with a small boat between the second and the third stop, and the artwork below">

Milestones become stops on a chart, and the boat only moves when criteria are met. Every story is a dot that lights up when it is done. [How to set it up](docs/projects.md).

### Your calendars, on the first page

<img src="docs/images/calendar.png" alt="Calendar on the Today page: the next event in large type with a Join button, the agenda beside it and five weeks ahead">

Google, Outlook, iCloud or any other calendar with an `.ics` link, all in one place. The next event comes first, with its meeting link, and events at the same time are pointed out. Turn on **Remind me** and the browser warns you ten minutes before.

### On your phone too

<img src="docs/images/mobile.png" alt="Four phone screens: today, AI, projects and SEO">

### Keyboard

<kbd>1</kbd> to <kbd>7</kbd> switch pages, <kbd>/</kbd> or <kbd>Ctrl</kbd> <kbd>K</kbd> finds anything by name, <kbd>Esc</kbd> closes.

<img src="docs/images/search.png" alt="Search box over the Today page, with matches from two areas for what was typed">

## Install

You need Linux with systemd and Python 3.12 or newer (Ubuntu 24.04, Debian 13 or later). Run the line at the top of this page. The installer:

1. installs what is missing (`git`, `curl`, `gh`, `python3-cryptography`), asking for `sudo` only if needed;
2. downloads this repository to `~/.local/share/personal-panel`;
3. downloads the pinned version of Glance and checks its sha256;
4. creates user services that keep running after you log out;
5. publishes the dashboard on your tailnet, if Tailscale is connected;
6. shows what is already connected and what is left.

Then open **http://127.0.0.1:8090**, or `https://<machine>.<tailnet>.ts.net:8443` from any device on your tailnet. Running the installer again is safe: it repairs the installation.

Options go before the command, as in `PANEL_LANGUAGE=pt-BR bash <(curl …)`:

| Variable | Effect |
|---|---|
| `PANEL_LANGUAGE=en` or `pt-BR` | language of the dashboard; by default, your system's |
| `PANEL_HTTPS=9443` | another port on the tailnet (default `8443`) |
| `PANEL_HTTPS=no` | this machine only, nothing on the tailnet |
| `PANEL_REPO=you/personal-panel` | installs and updates from your fork |

> [!IMPORTANT]
> Automatic updates run the code of the repository you installed from, as your user. If you would rather review changes first, install from your own fork and update it when you like.

### Try it with made-up data

No accounts, no keys, and nothing read from your machine. It needs the `glance` binary, either from an installation of this dashboard or [on your PATH](https://github.com/glanceapp/glance/releases):

```bash
git clone https://github.com/alanfrigo/personal-panel && cd personal-panel
scripts/demo.sh          # or: scripts/demo.sh pt-BR
```

## Language

The whole interface, the `panel` command and the notices come in **English** and **Brazilian Portuguese**. Change it whenever you like:

```bash
panel language pt-BR
panel language en
```

Want another one? Copy `locales/pt-BR.json`, translate the right-hand side and open a pull request. [How translations work](docs/architecture.md#languages).

## Configure

The dashboard starts empty, and fills in by itself with what it finds on the machine: logged-in AI tools, agents, GitHub and Tailscale. Add the rest with one command each:

```bash
panel site https://example.com "My site"
panel dokploy server-1 https://dokploy.example.com "Server 1"
panel account claude Work
panel seo example.com "My site"
panel calendar Work
panel project ~/my-game "My game"
panel connect google ~/Downloads/key.json
```

<details>
<summary><b>Every command</b></summary>

```
panel doctor                                     checks installation, connections and keys
panel account <claude|codex|antigravity> <name>  adds one more AI account
panel site <url> [name]                          tracks one more site
panel dokploy <id> <url> [name]                  adds a Dokploy server and asks for the key
panel key <id>                                   saves or replaces a Dokploy key
panel seo <domain> [name]                        adds a site to the SEO page
panel calendar <name>                            adds a calendar by its .ics link, or replaces the link
panel project <folder> [name]                    follows a project by the progress in its changelog
panel connect google <key.json>                  Search Console and Analytics
panel connect bing                               Bing Webmaster Tools
panel connect raptive                            Raptive
panel connect mcp <id>                           the site's own MCP
panel language <en|pt-BR>                        changes the language
panel edit                                       opens the configuration
panel restart                                    collects everything again now
panel update                                     gets the new version now
```

</details>

Your data stays outside this repository, and updates never touch it:

| Path | What is there |
|---|---|
| `~/.config/personal-panel/config.toml` | accounts, sites, servers, calendars, projects, language |
| `~/.config/personal-panel/secrets/` | keys, tokens and calendar links, readable only by you |
| `~/.config/personal-panel/accounts/` | logins of the extra AI accounts |
| `~/.local/state/personal-panel/` | history and the last reading of each source |
| `~/.local/share/personal-panel/` | this code, in use by the services; do not edit it here |

## How it works

```mermaid
flowchart LR
  S["Your services<br>AI, GitHub, Google, Dokploy, sites"] --> C
  M["This machine<br>agents, logs, CPU, tailnet"] --> C
  C["Collector<br>Python, 127.0.0.1:8091"] --> G["Glance<br>127.0.0.1:8090"]
  G --> L["Browser here"]
  G --> T["tailscale serve"] --> P["Your other devices"]
```

A small collector reads each source at its own pace and keeps the seven pages ready. [Glance](https://github.com/glanceapp/glance) serves them. The browser swaps only what changed, so nothing flickers and nothing reloads. If a source fails, you keep the last reading and a notice says since when.

## Documentation

| | |
|---|---|
| [Configuration](docs/configuration.md) | every option in `config.toml` |
| [Connections](docs/connections.md) | how to get and save each key: Dokploy, calendars, Google, Raptive, MCP, AI accounts, GitHub |
| [Projects](docs/projects.md) | the changelog format, milestones, stories and artwork |
| [Updates](docs/updates.md) | how automatic updates work, and how to pause them or go back |
| [Architecture](docs/architecture.md) | where each number comes from, and how to change a page or add a language |

## Troubleshooting

| Symptom | What to do |
|---|---|
| Something stopped and you do not know what | `panel doctor` |
| `panel: command not found` | open a new terminal, or add `~/.local/bin` to your `PATH` |
| The page does not open | `systemctl --user status personal-panel personal-panel-glance` |
| A number is missing | `journalctl --user -u personal-panel -n 50` |
| The dashboard says it could not update | `panel update` shows why; see [Updates](docs/updates.md) |
| A server has no key, or the key was rejected | `panel key <id>` |
| An AI account asks for a new login | sign in again in `claude`, `codex` or `agy`; for an extra account, repeat `panel account …` |
| No reminders from the calendar | keep the dashboard open in a tab and allow notifications for its address; it must be `https://` or `127.0.0.1` |
| Certificate error on the tailnet | turn on HTTPS at https://login.tailscale.com/admin/dns |

<details>
<summary><b>Uninstall</b></summary>

```bash
systemctl --user disable --now personal-panel-update.timer personal-panel-glance personal-panel
tailscale serve --https=8443 off
rm -r ~/.local/share/personal-panel ~/.local/lib/personal-panel ~/.local/bin/panel
rm -f ~/.config/systemd/user/personal-panel{,-glance,-update}.service ~/.config/systemd/user/personal-panel-update.timer
```

Your configuration, keys and history stay in `~/.config/personal-panel` and `~/.local/state/personal-panel`. Delete those folders too if you want nothing left.

</details>

## Credits

Built on [Glance](https://github.com/glanceapp/glance). Typeface: [Mona Sans](https://github.com/github/mona-sans), SIL OFL 1.1. Personal Panel is an independent project, not affiliated with any of the services it reads.

[MIT](LICENSE)
