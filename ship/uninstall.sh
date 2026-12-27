#!/bin/sh
# Removes what install.sh made, and nothing else. The cache stays, unless you add --all.
set -eu
program="$HOME/.local/share/agentview"
if [ ! -f "$program/__main__.py" ]; then echo "Agentview is not installed. Nothing was removed."; exit 0; fi
# The command file names the Python that the install chose
python=$(sed -n "s/^exec '\(.*\)' -I .*/\1/p" "$HOME/.local/bin/agentview" 2>/dev/null || true)
[ -x "$python" ] || python=python3
"$python" -I -B "$program" uninstall "$@"
