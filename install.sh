#!/usr/bin/env bash
# Installs Personal Panel on this machine (or repairs an existing installation).
#   bash <(curl -fsSL https://raw.githubusercontent.com/alanfrigo/personal-panel/main/install.sh)
# Options, as environment variables:
#   PANEL_LANGUAGE=en|pt-BR   language of the dashboard (default: the system's)
#   PANEL_HTTPS=8443|no       port on your tailnet; "no" keeps it on this machine only
#   PANEL_REPO=you/your-fork  where to install and update from
set -euo pipefail
REPO=${PANEL_REPO:-alanfrigo/personal-panel}
ORIGIN=${PANEL_ORIGIN:-https://github.com/$REPO.git}
HTTPS=${PANEL_HTTPS:-8443}
APP=$HOME/.local/share/personal-panel
case ${PANEL_LANGUAGE:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}} in pt*|PT*) export PANEL_LANGUAGE=pt-BR;; *) export PANEL_LANGUAGE=en;; esac

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die() { printf '\n\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

requirements() {
  [ "$(uname -s)" = Linux ] || die "The dashboard only runs on Linux with systemd."
  [ "$(id -u)" -ne 0 ] || die "Run it as your own user, without sudo."
  export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
  systemctl --user show-environment >/dev/null 2>&1 || die "The user's systemd is not available. Sign in over SSH or on the desktop as this user (not through su)."
  local f=()
  command -v git >/dev/null || f+=(git)
  command -v curl >/dev/null || f+=(curl)
  command -v gh >/dev/null || f+=(gh)
  command -v python3 >/dev/null || f+=(python3)
  /usr/bin/python3 -I -c 'import cryptography' 2>/dev/null || f+=(python3-cryptography)
  if [ ${#f[@]} -gt 0 ]; then
    say "Installing packages: ${f[*]}"
    command -v apt-get >/dev/null || die "Install these with your distribution's package manager and run again: ${f[*]}"
    sudo apt-get update -qq && sudo apt-get install -y -qq "${f[@]}"
  fi
  /usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 12))' || die "Needs Python 3.12 or newer at /usr/bin/python3 (Ubuntu 24.04, Debian 13 or later)."
}

code() {
  if [ -z "${PANEL_ORIGIN:-}" ]; then
    # a public repository needs no login; a private one (a fork of yours, for example) uses gh's
    GIT_TERMINAL_PROMPT=0 git -c credential.helper= ls-remote -q "$ORIGIN" main >/dev/null 2>&1 || gh auth status >/dev/null 2>&1 || { say "Sign in to GitHub"; gh auth login --hostname github.com --git-protocol https --web; }
  fi
  local helper; helper="!$(command -v gh) auth git-credential"
  if [ -d "$APP/.git" ]; then
    say "Already installed: getting the latest version"
    [ -z "$(git -C "$APP" status --porcelain --untracked-files=no)" ] || die "There are changes made directly in $APP. Commit them to the repository or undo them first."
    git -C "$APP" fetch --quiet origin main
    git -C "$APP" checkout --quiet -B main origin/main
  else
    say "Downloading the dashboard"
    [ ! -e "$APP" ] || die "$APP exists and is not an installation of the dashboard."
    mkdir -p "$(dirname "$APP")"
    git -c credential.https://github.com.helper= -c credential.https://github.com.helper="$helper" clone --quiet --branch main "$ORIGIN" "$APP"
    # automatic updates use gh's login, even when git on this machine is not set up for it
    git -C "$APP" config --add credential.https://github.com.helper ""
    git -C "$APP" config --add credential.https://github.com.helper "$helper"
  fi
}

tailnet() {
  [ "$HTTPS" != no ] || return 0
  if ! command -v tailscale >/dev/null || ! tailscale status >/dev/null 2>&1; then echo "Tailscale is not connected: the dashboard stays at http://127.0.0.1:8090 only"; return 0; fi
  local dest
  dest=$(tailscale serve status --json 2>/dev/null | python3 -I -c '
import json, sys
j = json.load(sys.stdin) or {}
print(next((h.get("Proxy") or "something else" for k, w in (j.get("Web") or {}).items() if k.endswith(":" + sys.argv[1]) for h in w["Handlers"].values()), ""))' "$HTTPS" || true)
  case $dest in
    http://127.0.0.1:8090) ;;
    "") tailscale serve --bg --https="$HTTPS" http://127.0.0.1:8090 >/dev/null 2>&1 || sudo tailscale serve --bg --https="$HTTPS" http://127.0.0.1:8090 >/dev/null \
          || { echo "Could not publish on the tailnet. Turn on HTTPS at https://login.tailscale.com/admin/dns and run again."; return 0; } ;;
    *) echo "Port $HTTPS on the tailnet is already used by $dest. Run again with PANEL_HTTPS=<another port>."; return 0 ;;
  esac
  echo "On your tailnet: https://$(tailscale status --json | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'):$HTTPS"
}

main() {
  requirements
  code
  loginctl enable-linger 2>/dev/null || sudo loginctl enable-linger "$(id -un)" || echo "Warning: without 'linger', the dashboard stops when you log out."
  say "Starting the dashboard"
  bash "$APP/scripts/apply.sh"
  bash "$APP/scripts/update.sh" --now || true
  echo "On this machine: http://127.0.0.1:8090"
  tailnet
  say "Check"
  "$HOME/.local/bin/panel" doctor
  printf '\nWhat is left to connect is explained in %s/docs/connections.md\n' "$APP"
}
main "$@"
