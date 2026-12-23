# Updates

Every commit to `main` reaches the machines running the dashboard by itself, in one to two minutes.

Every minute, `personal-panel-update.timer` runs `scripts/update.sh`, which:

1. asks GitHub whether `main` moved;
2. **rehearses** the new version on the side (another folder, other ports, a copy of the history), collecting real data, and checks the seven pages;
3. if it passes, puts it live and restarts the services, without touching your configuration;
4. checks the pages again and, if anything fails, **goes back by itself** to the previous version.

A rejected version is not tried again; the next commit is. Meanwhile the dashboard stays on the last good version and says so on the Today page. The Agents page shows the version in use.

## Commands

```bash
panel update                                              # now, showing what happens (even a version that was rejected)
journalctl --user -u personal-panel-update -n 50          # what happened the last few times
systemctl --user stop personal-panel-update.timer         # pauses until the machine restarts
systemctl --user disable --now personal-panel-update.timer   # turns it off for good (the installer turns it back on)
systemctl --user enable --now personal-panel-update.timer    # turns it on again
```

## Going back to an old version

Undo it in the repository, not on the machine:

```bash
git revert <commit> && git push
```

## If it stops

| Message | Reason and way out |
|---|---|
| "Could not reach GitHub" | no internet, or, with a private fork, an expired `gh` login: `gh auth login`. The notice only shows up after 6 hours |
| "did not pass the rehearsal" | the version has a problem; fix it and commit again |
| "There are changes made directly in …" | someone edited the installed folder; take the change to a working clone and undo it there with `git checkout .` |
| "The history of main was rewritten" | there was a `push --force`; run the installation line again |

## Security

Whoever can commit to `main` can run code on this machine, as your user. Anyone may read a public repository, but only those with write permission publish to it. So:

- to follow this project at your own pace, install from your fork (`PANEL_REPO=you/personal-panel`) and update the fork after reading the changes;
- if you maintain a fork, think twice before adding collaborators or merging a pull request.
