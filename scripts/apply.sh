#!/usr/bin/env bash
# Puts the version in this folder live: Glance, configuration, services. Safe to run as many times as you like.
# Called by install.sh and update.sh. Exits with an error if the dashboard does not answer at the end.
set -euo pipefail
APP=$HOME/.local/share/personal-panel
CONF=$HOME/.config/personal-panel
STATE=$HOME/.local/state/personal-panel
UNITS=$HOME/.config/systemd/user
GLANCE=$HOME/.local/lib/personal-panel/glance

glance() {  # installs the version pinned in config/glance.version, checking its sha256
  local arch sha tmp
  # shellcheck source=/dev/null
  . "$APP/config/glance.version"
  if [ -x "$GLANCE" ] && [ "$("$GLANCE" --version 2>/dev/null)" = "$VERSION" ]; then return; fi
  # shellcheck disable=SC2154  # both sums come from config/glance.version
  case $(uname -m) in x86_64) arch=amd64; sha=$SHA_amd64;; aarch64|arm64) arch=arm64; sha=$SHA_arm64;; *) echo "No Glance package for $(uname -m)."; return 1;; esac
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/g.tgz" "https://github.com/glanceapp/glance/releases/download/$VERSION/glance-linux-$arch.tar.gz"
  if ! echo "$sha  $tmp/g.tgz" | sha256sum -c --quiet; then rm -rf "$tmp"; echo "The Glance package does not match its sha256."; return 1; fi
  tar -xzf "$tmp/g.tgz" -C "$tmp" glance
  install -Dm755 "$tmp/glance" "$GLANCE"; rm -rf "$tmp"
  echo "Glance $VERSION installed."
}

configuration() {  # personal, lives only on this machine: the repository brings an example and never touches an existing one
  [ ! -f "$CONF/config.toml" ] || return 0
  sed "s/^language = \"en\"/language = \"${PANEL_LANGUAGE:-en}\"/" "$APP/config/config.example.toml" >"$CONF/config.toml"
  chmod 600 "$CONF/config.toml"
}

services() {
  local u
  mkdir -p "$UNITS" "$HOME/.local/bin"
  for u in "$APP"/systemd/*; do ln -sfn "$u" "$UNITS/${u##*/}"; done
  ln -sfn "$APP/collector/panel.py" "$HOME/.local/bin/panel"
  /usr/bin/python3 -I "$APP/collector/panel.py" env
  systemctl --user daemon-reload
  systemctl --user enable --quiet personal-panel.service personal-panel-glance.service personal-panel-update.timer
  systemctl --user restart personal-panel.service
  wait_for http://127.0.0.1:8091/today
  systemctl --user restart personal-panel-glance.service
  wait_for http://127.0.0.1:8090/today
  systemctl --user start personal-panel-update.timer
}

wait_for() { local _; for _ in $(seq 80); do curl -sf -m 5 -o /dev/null "$1" && return; sleep .25; done; echo "No answer at $1"; return 1; }

health() {
  local p h
  for p in today ai agents infra code projects seo; do
    h=$(curl -sf -m 10 "http://127.0.0.1:8091/$p") || { echo "Page $p did not answer."; return 1; }
    case $h in *'data-h="failed"'*) echo "Page $p failed."; return 1;; esac
    curl -sf -m 10 -o /dev/null "http://127.0.0.1:8090/$p" || { echo "Glance did not serve $p."; return 1; }
  done
}

mkdir -p "$CONF/secrets" "$CONF/accounts" "$STATE"; chmod 700 "$CONF" "$CONF/secrets" "$CONF/accounts" "$STATE"
if [ -e "$HOME/.local/bin/panel" ] && [ "$(readlink -f "$HOME/.local/bin/panel")" != "$(readlink -f "$APP/collector/panel.py")" ]; then
  echo "$HOME/.local/bin/panel already exists and is another program. Move it and run again."; exit 1
fi
glance
configuration
services
health
echo "Dashboard is up, version $(git -C "$APP" rev-parse --short HEAD)."
