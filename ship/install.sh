#!/bin/sh
# Installs or updates Agentview for the current user. No questions, no sudo.
#   sh install.sh                      the page on this computer
#   sh install.sh --port 4600          the same, at another port
#   sh install.sh --collect ADDRESS    only the part for a second machine. "auto" takes its Tailscale address
#   sh install.sh --small-model on     a small model of your Claude plan writes the short sentences. It gets parts of your sessions
#   sh install.sh --small-model off    it gets nothing. Without one of the two, the first page asks once. Both can be changed later
# It needs Python 3.9 or later. Everything else it needs is in the package.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then echo "Run this without sudo. It installs only for your own user."; exit 1; fi

find_python() {
  for name in /usr/bin/python3 python3 python3.14 python3.13 python3.12 python3.11 python3.10 python3.9; do
    path=$(command -v "$name") || continue
    # A new Mac has a python3 that only opens a window about developer tools
    if [ "$path" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
    if "$path" -I -c 'import sqlite3, sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then echo "$path"; return; fi
  done
}
python=$(find_python)
if [ -z "$python" ]; then
  echo "Python 3.9 or later was not found. Nothing was installed."
  if [ "$(uname)" = Darwin ]; then echo "Get it with: xcode-select --install"; else echo "Install the package python3 of your system, then run this again."; fi
  exit 1
fi

if [ -f "$here/agentview.tar.gz" ]; then
  folder=$(mktemp -d); trap 'rm -rf "$folder"' EXIT INT TERM
  tar xzf "$here/agentview.tar.gz" -C "$folder"
elif [ -f "$here/agentview/installer.py" ]; then folder=$here
else echo "agentview.tar.gz is missing beside this script. Make it with build.sh."; exit 1; fi
"$python" -I -B "$folder" install "$@"
