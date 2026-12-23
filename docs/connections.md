# Connections

Each command tests the key before accepting it. If it does not work, the previous one stays. Keys live in `~/.config/personal-panel/secrets/`, readable only by your user, and never go to the repository.

`panel doctor` shows what is connected and what is left.

## AI accounts

- **Accounts on this machine:** sign in with `claude`, `codex` or `agy`, and that is it. The dashboard reads the login that is already there.
- **Accounts in 9router:** they show up by themselves if 9router is on this machine (`~/.9router`).
- **One more account of the same service:** `panel account claude Work` opens the official login and keeps that access in a separate folder, without touching your main login.

The dashboard does not renew logins itself. When the access of an extra account expires, it asks the official program to renew it, which in Claude and Codex spends one minimal message.

## Dokploy

1. In Dokploy, open **Settings, Profile, API/CLI Keys** and generate a key.
2. Run `panel dokploy <id> <url> [name]`, or `panel key <id>` if the server is already listed, and paste the key.

The key has the same power as the user who created it. The dashboard only reads.

## Calendars

Any calendar that offers an iCalendar link (`.ics`). The dashboard reads it every 5 minutes and never writes to it.

1. Get the link:
   - **Google Calendar:** Settings, pick the calendar, **Secret address in iCal format**;
   - **Outlook and Microsoft 365:** Settings, Calendar, Shared calendars, **Publish a calendar**, with all details, and copy the **ICS** link;
   - **iCloud:** share the calendar as public and copy the link.
2. Run `panel calendar Work` and paste it. Run it again with the same name to replace the link.

The link works like a password: anyone who has it can read the calendar. It is stored in `secrets/` and never appears on the page or in the log. If it leaks, reset it in Google or publish again in Outlook.

Services take a while to update these links, so a new event may not show up right away.

**Reminders.** The **Remind me** button on the calendar turns on browser notifications, one device at a time. They arrive while the dashboard is open in some tab, even in the background. It needs `https://` (the tailnet address) or `127.0.0.1`.

## Google: Search Console and Analytics

One service account covers both.

1. In the [Google Cloud Console](https://console.cloud.google.com), create or pick a project.
2. Under **APIs & Services**, enable **Google Search Console API**, **Google Analytics Data API** and **Google Analytics Admin API**.
3. Under **IAM & Admin, Service Accounts**, create an account. It needs no role in the project.
4. In that account, open **Keys, Add key, JSON** and download the file.
5. Give access to the e-mail of the service account (it ends in `gserviceaccount.com`):
   - **Search Console:** Settings, Users and permissions, Add user, **Full** permission, on each site;
   - **Analytics:** Admin, account or property access management, **Viewer** role.
6. Run `panel connect google ~/Downloads/file.json`.
7. Delete the downloaded file: the dashboard keeps its own copy.

It needs the `python3-cryptography` package, which the installer already adds.

## Bing Webmaster Tools

Shows clicks, impressions, searches and pages on Bing, which also feeds Copilot.

1. In [Bing Webmaster Tools](https://www.bing.com/webmasters), add and verify each site. It can import them from Search Console.
2. Open **Settings** (top right), **API Access**, accept the terms, then **API Key, Generate API Key**. One key works for every verified site.
3. Run `panel connect bing` and paste the key.

Daily numbers follow the chosen period. Bing gives searches and pages by whole weeks, so those two lists are rounded to weeks. Without a key, the page still compares what Bing and Google visitors earn, if Raptive is connected.

## Raptive

1. In the Raptive dashboard, open **Account Settings, Raptive Creator API** and create a credential.
2. Run `panel connect raptive` and enter the Client ID and the Client Secret.

The dashboard then reads the title, date and topic of each page that earned something, from the page itself: up to 60 pages every 10 minutes, each one only once. Until it finishes, the page says how many are missing.

## The site's MCP

Shows scheduled posts, drafts and the SEO audit.

1. Check that the site under `[[seo]]` has the line `mcp = "…"`.
2. Create the token in the admin area of the site.
3. Run `panel connect mcp <id>` and paste the token.

An MCP like this may also have tools that publish. The dashboard can only call three, all of them read-only (`Mcp.READ_ONLY` in `collector/seo.py`).

## GitHub

`gh auth login`. Vulnerability alerts only show up for repositories where you have permission to see them. If you install from a private fork, automatic updates use this same login.

## Orca, Hermes, OMP and Tailscale

No keys. If they are on this machine, the dashboard reads their files, always in read-only mode. What does not exist simply does not show up.

## Moving to another machine

Install on the new machine, then copy the configuration, the keys and, if you want to keep the charts, the history:

```bash
rsync -a old-machine:.config/personal-panel/config.toml ~/.config/personal-panel/
rsync -a old-machine:.config/personal-panel/secrets/ ~/.config/personal-panel/secrets/
rsync -a --exclude 'glance.env' --exclude 'update*' --exclude 'rejected' old-machine:.local/state/personal-panel/ ~/.local/state/personal-panel/
panel restart
```

Extra AI accounts have to sign in again: `panel account …`.
