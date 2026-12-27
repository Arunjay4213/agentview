#!/bin/sh
# Installs the files of tools/release.sh for real, opens the page, updates, removes, and looks for what was left.   sh tools/try-install.sh FOLDER
# It changes the home folder of the user, so it runs only on a machine for tests: CI=true.
set -eu
[ "${CI:-}" = true ] || { echo "This installs and deletes for real. It runs only where CI=true."; exit 2; }
from=$(cd "$1" && pwd); export AGENTVIEW_FROM="file://$from"; port=4618; page=http://127.0.0.1:$port/
wrong() { echo "WRONG: $*"; cat "$HOME/.local/state/agentview/"*.log 2>/dev/null || true; exit 1; }
answers() { i=0; while [ $i -lt 30 ]; do curl -fsS "$page" >/dev/null 2>&1 && return 0; i=$((i + 1)); sleep 1; done; return 1; }
line() { sh "$from/install.sh" "$@"; }

[ ! -e "$HOME/.local/share/agentview" ] || wrong "it is installed here already"
line install --port $port; answers || wrong "the page does not answer after the install"
"$HOME/.local/bin/agentview" status | tee /dev/stderr | grep -q 'not asked yet' || wrong "the small model does not wait for a yes"
line; answers || wrong "the page does not answer after the update"
line remove; [ ! -e "$HOME/.local/share/agentview" ] && [ ! -e "$HOME/.local/bin/agentview" ] || wrong "the program is still there"
[ -d "$HOME/.local/state/agentview" ] || wrong "the cache went away without --all"
! curl -fsS -m 2 "$page" >/dev/null 2>&1 || wrong "the page still answers after the removal"
line remove --all; [ ! -e "$HOME/.local/state/agentview" ] || wrong "the cache of the earlier install is still there"
line install --port $port --small-model off; answers || wrong "the page does not answer after the second install"; "$HOME/.local/bin/agentview" status | grep 'switched off' || wrong "the small model is not off"
line remove --all; [ ! -e "$HOME/.local/state/agentview" ] || wrong "the cache is still there"
left=$(find "$HOME" -name '*agentview*' -not -path "$from/*" -not -path '*/work/*' 2>/dev/null || true); [ -z "$left" ] || wrong "left behind: $left"
echo "Install, update and remove: all right"
