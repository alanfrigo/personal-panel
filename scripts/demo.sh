#!/usr/bin/env bash
# The whole dashboard with made-up data: no accounts, no keys, nothing read from this machine.
#   scripts/demo.sh [en|pt-BR]   opens at http://127.0.0.1:8390 until Ctrl+C
set -euo pipefail
SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
GLANCE=$(command -v "$HOME/.local/lib/personal-panel/glance" || command -v glance) || { echo "Glance is missing. Install the dashboard first or put 'glance' in your PATH: https://github.com/glanceapp/glance"; exit 1; }
TMP=$(mktemp -d); cp -r "$SRC" "$TMP/app"; mkdir -m 700 "$TMP/state" "$TMP/config"; rm -rf "$TMP/app/web/data"
export PANEL_APP=$TMP/app PANEL_STATE=$TMP/state PANEL_CONFIG=$TMP/config PANEL_LANG=${1:-en} PANEL_PORT=${DEMO_PANEL:-8391} GLANCE_PORT=${DEMO_GLANCE:-8390}
PIDS=()
finish() { [ ${#PIDS[@]} -gt 0 ] && kill "${PIDS[@]}" 2>/dev/null; wait 2>/dev/null; rm -rf "$TMP"; }
trap finish EXIT; trap 'exit 130' INT TERM
/usr/bin/python3 -I "$TMP/app/scripts/demo.py" & PIDS+=($!)
for _ in $(seq 60); do curl -sf -o /dev/null "http://127.0.0.1:$PANEL_PORT/today" && break; sleep .25; done
set -a; . "$TMP/state/glance.env"; set +a; export PANEL_VERSION=demo-$$
"$GLANCE" --config "$TMP/app/config/glance.yml" >/dev/null 2>&1 & PIDS+=($!)
echo "Demo at http://127.0.0.1:$GLANCE_PORT (Ctrl+C stops it)"
wait
