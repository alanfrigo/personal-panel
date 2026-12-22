#!/usr/bin/env bash
# Fetches main from GitHub. When there is a new version: rehearses it on the side, applies it, checks it and, if anything fails, goes back.
# Runs every minute through personal-panel-update.timer; by hand: panel update
set -uo pipefail
APP=$HOME/.local/share/personal-panel
STATE=$HOME/.local/state/personal-panel
export GIT_TERMINAL_PROMPT=0 PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

note() {  # note [kind] [message] [detail...]: the result the dashboard reads and translates; no arguments = all good
  python3 -I - "$STATE/update.json" "$(git -C "$APP" rev-parse --short HEAD)" "$@" <<'P'
import json, os, sys, time
path, version, *rest = sys.argv[1:]
kind, error = (rest[0], rest[1:]) if rest else (None, None)
try:
    before = json.load(open(path))
except (OSError, ValueError):
    before = {}
now = int(time.time())
with open(path + ".tmp", "w") as f:
    json.dump({"t": now, "ok_at": before.get("ok_at") if kind == "network" else now, "version": version, "kind": kind, "error": error}, f, ensure_ascii=False)
os.replace(path + ".tmp", path)
if error:
    print(error[0].format(*error[1:]))
P
}
stop() { note "$@"; exit 1; }
short() { git rev-parse --short "$1"; }

main() {
  local old new cand out r
  mkdir -p "$STATE"; exec 9>"$STATE/update.lock"
  if [ "${1:-}" = --now ]; then flock -w 280 9 || { echo "Another update has not finished."; exit 1; }  # waits for the automatic one
  else flock -n 9 || exit 0; fi
  cd "$APP" || exit 1
  old=$(git rev-parse HEAD)
  git fetch --quiet origin main 2>"$STATE/update.err" || stop network "Could not reach GitHub: {}" "$(tail -n1 "$STATE/update.err")"
  new=$(git rev-parse origin/main)
  if [ "$old" = "$new" ]; then
    note
    [ "${1:-}" = --now ] && echo "Already on the latest version, $(short HEAD)."
    exit 0
  fi
  # a version that already failed: waits for the next one, unless someone asks again
  if [ "${1:-}" != --now ] && [ "$(cat "$STATE/rejected" 2>/dev/null)" = "$new" ]; then exit 0; fi
  [ -z "$(git status --porcelain --untracked-files=no)" ] || stop version "There are changes made directly in {}. Commit them to the repository or undo them." "$APP"
  git merge-base --is-ancestor "$old" "$new" || stop version "The history of main was rewritten. Run the installer again to catch up."

  echo "New version $(short "$new"): rehearsing."
  cand=$(mktemp -d); git worktree add --quiet --detach "$cand/app" "$new" || stop version "Could not prepare the rehearsal."
  out=$(REHEARSE_PANEL=8191 REHEARSE_GLANCE=8190 bash "$cand/app/scripts/rehearse.sh" 2>&1 9>&-); r=$?
  git worktree remove --force "$cand/app"; rmdir "$cand"
  echo "$out"
  if [ $r -ne 0 ]; then echo "$new" >"$STATE/rejected"; stop version "Version {} did not pass the rehearsal: {}" "$(short "$new")" "$(grep -m1 'REHEARSAL FAILED' <<<"$out" | cut -d: -f2- | sed 's/^ *//')"; fi

  git merge --quiet --ff-only "$new" || stop version "Could not move to the new version."
  if ! bash "$APP/scripts/apply.sh" 9>&-; then
    echo "$new" >"$STATE/rejected"
    git reset --quiet --hard "$old" && bash "$APP/scripts/apply.sh" 9>&-
    stop version "Version {} failed when it went live. Back to {}." "$(short "$new")" "$(short "$old")"
  fi
  rm -f "$STATE/rejected"; note
  echo "Updated from $(short "$old") to $(short "$new")."
}
main "$@"; exit
