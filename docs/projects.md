# Projects

The Projects page follows something you are building, a game for instance, by what its own folder says: the changelog, the milestones, the stories and the artwork. The dashboard only reads; it never writes to the project.

```bash
panel project ~/my-game "My game"
```

The command checks that the changelog has progress in it, and only then saves:

```toml
[[projects]]
id = "my-game"
name = "My game"
path = "~/my-game"

# optional, all relative to the project folder
changelog = "docs/CHANGELOG.md"           # default: docs/CHANGELOG.md, then CHANGELOG.md
milestones = "production/milestones"      # one .md per milestone
stories = "production/epics"              # one folder per group, with story-*.md inside
phases = ["Early Access", "1.0"]          # stages after the last milestone file
cover = "art/ship.png"                    # behind the page and on Today
cover_night = "art/ship-night.png"        # the same, from 18:00 to 6:00
gallery = ["art/storm.png", "art/ui/*.png"]
```

Images can be PNG, GIF, WebP or JPEG, up to 4 MB each and 40 in the gallery. PNG and GIF up to 1400 px wide are treated as pixel art and enlarged with hard edges. Only files inside the project folder are accepted.

## The changelog

Each entry starts with its date, newest first, and carries one JSON block between two HTML comments, which stay invisible where the file is rendered:

````markdown
## [2030-05-14]

<!-- progress:start -->
```json
{
  "schema_version": 1,
  "date": "2030-05-14",
  "percent": 42.5,
  "target": "1.0",
  "stage": "Production",
  "milestone": "m2-first-playable",
  "areas": [
    {"id": "design", "label": "Design (approved documents)", "weight": 25, "percent": 80, "done": 8, "total": 10, "unit": "gdd"},
    {"id": "code", "label": "Code (finished stories)", "weight": 75, "percent": 30, "done": 30, "total": 100, "unit": "story"}
  ]
}
```
<!-- progress:end -->

### Added
- What changed, in your words.
````

| Field | What it does |
|---|---|
| `percent`, `target` | the headline |
| `areas` | the decks: `weight` is the height, `percent` the filled part. Weights add up to 100, so the filled surface is the total |
| `id: "code"` | the area quoted next to the total |
| `unit` | `gdd`, `adr`, `asset`, `story`, `criterion`, `task` and `issue` are translated; anything else shows as written |
| `milestone` | file name, without `.md`, of the milestone in progress |
| `phases_total` | optional, in any area: how many stages the route has in all |

The dashboard does not calculate progress, it shows what the changelog says. It is best written by a script in the project, so nobody has to estimate. From the second entry on, the page also shows the curve and the change since the last one.

## Milestones and stories

- **Milestone:** the first `# heading` is the name, the paragraph under a heading with "Goal" is the summary, and every `- [ ]` or `- [x]` line is a criterion. Files are ordered by name.
- **Story:** the first `# heading` is the name and `> **Status**: …` is the state: `Complete` or `Done`, `In Progress` or `In Review`, `Blocked`. Anything else counts as to do. The group's name comes from `EPIC.md`, if there is one.

Both are optional. Without them the page shows the rest.

## If you work on another machine

Every five minutes the dashboard asks the project's `origin` for its latest commit, using the Git access this machine already has. If there is something the folder does not have, it reads a small copy of its own in `~/.local/state/personal-panel/projects/`, with only the files above. Your folder stays as it was: no fetch, no pull. Once you update it, the dashboard goes back to reading it, including changes you have not committed.

If the remote does not answer, the last reading stays, with a notice.
