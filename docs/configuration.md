# Configuration

Everything lives in `~/.config/personal-panel/config.toml`. Save it and it applies at the next reading, with no restart (only `language` needs one, and `panel language` does it for you). To open it: `panel edit`.

The file is yours: it stays on your machine and updates never touch it. The repository only brings `config/config.example.toml`, copied at the first installation. Keep a backup of your own.

**Never put keys in this file.** They live in `~/.config/personal-panel/secrets/`. See [Connections](connections.md).

## Language

```toml
language = "en"   # "en" or "pt-BR"
```

`panel language pt-BR` changes the line and restarts the dashboard.

## AI accounts

```toml
[accounts]
cli = true          # logins on this machine: claude, codex or agy
nine_router = true  # Claude, Codex and Antigravity accounts signed in to 9router

[accounts.names]
"person@example.com" = "Work"      # e-mail or original name = name on the dashboard

[[accounts.extra]]                 # created by: panel account claude Work
provider = "claude"                # claude | codex | antigravity
name = "Work"
folder = "~/.config/personal-panel/accounts/claude-work"
```

The same account coming from two sources shows up only once.

## Sites

```toml
[[sites]]
name = "My site"
url = "https://example.com"
```

With the command: `panel site https://example.com "My site"`. The dashboard makes one visit per minute and measures response time, uptime, certificate, domain expiry and `noindex`. The order in the file is the order on screen. Response and uptime can be seen over 24 hours, 7 days or 30 days, on Today, on Infra and in each site's sheet; the browser remembers the choice made in each place.

The domain expiry comes from the official registry of each ending (`.com`, `.org`, `.dev`…). Some registries do not publish it, and then the column stays empty.

## Dokploy servers

```toml
[[dokploy]]
id = "server-1"     # also the name of the key: secrets/server-1.key
name = "Server 1"
url = "https://dokploy.example.com"
```

With the command, which also asks for the key: `panel dokploy server-1 https://dokploy.example.com "Server 1"`. The address can be an IP on your tailnet.

The backup notice looks at production databases (with "prod" in the name or environment) and follows the rhythm of each one: a weekly backup is only considered late after about ten days.

## SEO

```toml
[[seo]]
id = "example"                # used in the address and in the name of the MCP key
name = "My site"
domain = "example.com"

# optional
feed = "https://example.com/feed/"                      # default: https://<domain>/feed/
translation_feeds = ["https://example.com/es/feed/"]    # counts translations separately
mcp = "https://example.com/api/mcp"                     # scheduled posts and audit
gsc = "sc-domain:example.com"                           # forces the Search Console property
ga4 = "123456789"                                       # forces the Analytics property
```

With the command: `panel seo example.com "My site"`.

Search Console, Analytics and Raptive are matched by domain. Sites that the connected accounts can see show up on the page even when they are not listed here, just without publishing data.

Posts are counted from `https://<domain>/sitemap.xml` with `post-sitemap` maps, the WordPress convention. Without them, only what is in the feed counts. `mcp` only works with a site that offers the tools `studio_list_items`, `studio_list_schedule` and `studio_read_seo_catalog_audit`.

## Calendars

```toml
[[calendars]]
id = "work"      # also the name of the link: secrets/calendar-work.url
name = "Work"
remind = 15      # optional: minutes before each event (default 10, 0 = never)
```

With the command, which asks for the link: `panel calendar Work`. **The link never goes in this file**: whoever has it can read the whole calendar. See [Connections](connections.md#calendars).

The order in the file decides how each calendar is drawn: filled, outlined, hatched. The same event on two calendars shows up once, with both names. Cancelled events and those you declined are left out.

## Projects

```toml
[[projects]]
id = "my-game"
name = "My game"
path = "~/my-game"
```

With the command: `panel project ~/my-game "My game"`. The changelog needs a progress block. The format, the cover, the gallery and the other options are in [Projects](projects.md).

## Code

Nothing to configure. It uses the `gh` login and reads only the repositories of **organizations**; personal ones are left out on purpose. To change that, see `REPOS` in `collector/github.py`.

## Ports and looks

| What | Where |
|---|---|
| Glance port (8090) | `systemd/personal-panel-glance.service`, `collector/panel.py`, `scripts/` and `install.sh` |
| collector port (8091) | `systemd/personal-panel.service`, `systemd/personal-panel-glance.service` and `scripts/` |
| colors, fonts and layout | `web/panel.css` (the color of each area is a variable at the top of the file) |
| pages and menu | `config/glance.yml` |

These are part of the code, so change them in [your fork](updates.md#security), not in the installed copy.
