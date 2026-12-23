#!/usr/bin/env bash
# Runs this copy of the dashboard on separate ports, with a copy of the state, and checks the seven pages.
# Does not touch the dashboard that is live.
#   scripts/rehearse.sh          tests and exits (exit code 0 = passed)
#   scripts/rehearse.sh --keep   keeps it running so you can look at it in the browser, until Ctrl+C
set -uo pipefail
APP=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
GLANCE=$HOME/.local/lib/personal-panel/glance
export PANEL_APP=$APP PANEL_PORT=${REHEARSE_PANEL:-8291} GLANCE_PORT=${REHEARSE_GLANCE:-8290}
TMP=$(mktemp -d); export PANEL_STATE=$TMP/state; mkdir -m 700 "$PANEL_STATE"
PIDS=()
finish() { [ ${#PIDS[@]} -gt 0 ] && kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null; rm -rf "$TMP"; }
trap finish EXIT; trap 'exit 130' INT TERM
fail() { echo "REHEARSAL FAILED: $1"; [ -f "$TMP/collector.log" ] && tail -n 15 "$TMP/collector.log"; exit 1; }

for p in "$PANEL_PORT" "$GLANCE_PORT"; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then fail "port $p is already in use"; fi
done
cp "$HOME"/.local/state/personal-panel/*.json "$PANEL_STATE"/ 2>/dev/null
for f in "$APP"/scripts/*.sh "$APP/install.sh"; do bash -n "$f" || fail "syntax error in ${f##*/}"; done
/usr/bin/python3 -I "$APP/scripts/check.py" || fail "code, texts or example configuration are not valid"
/usr/bin/python3 -I "$APP/collector/panel.py" env || fail "could not read the configuration"
set -a; . "$PANEL_STATE/glance.env"; set +a
export PANEL_VERSION=rehearsal-$$
"$GLANCE" --config "$APP/config/glance.yml" config:validate || fail "config/glance.yml is not valid"

/usr/bin/python3 -I "$APP/collector/panel.py" serve >"$TMP/collector.log" 2>&1 & PIDS+=($!)
"$GLANCE" --config "$APP/config/glance.yml" >"$TMP/glance.log" 2>&1 & PIDS+=($!)
for _ in $(seq 60); do curl -sf -o /dev/null "http://127.0.0.1:$PANEL_PORT/today" && break; sleep .5; done
if [ "${1:-}" = --keep ]; then echo "Rehearsal at http://127.0.0.1:$GLANCE_PORT (Ctrl+C stops it)"; wait; exit; fi
sleep "${REHEARSE_SECONDS:-12}"  # time for the first real readings to reach the pages

kill -0 "${PIDS[0]}" 2>/dev/null || fail "the collector crashed"
for p in today ai agents infra code projects seo; do
  h=$(curl -sf -m 10 "http://127.0.0.1:$PANEL_PORT/$p") || fail "page $p did not answer"
  case $h in *'data-h="failed"'*) fail "page $p failed to render";; *'class="screen"'*) ;; *) fail "page $p came out empty";; esac
  curl -sf -m 10 -o /dev/null "http://127.0.0.1:$GLANCE_PORT/$p" || fail "Glance did not serve $p"
done
grep -E "^screen |NameError|ImportError|UnboundLocalError|SyntaxError" "$TMP/collector.log" && fail "programming error in the log"
echo "Rehearsal passed: seven pages up."
