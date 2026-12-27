#!/bin/sh
# Agentview: try it, install it, update it, remove it. For your own user only, no sudo, no questions.
#
#   curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh | sh
#   curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh | sh -s demo
#   curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh | sh -s remove
#
# "install" (or nothing) also updates. Options after it go to the installer: sh -s install --port 4600
# "demo" installs nothing: it downloads into a temporary folder and deletes that folder when you press Ctrl+C.
# "remove" takes away what the install made. "remove --all" also deletes the cache.
# "sh -s install --small-model off" says no to the small model before the page asks. No text goes to it until you switch it on.
set -eu

FROM=${AGENTVIEW_FROM:-https://github.com/Arunjay4213/agentview/releases/latest/download}   # another address, for tests or for one fixed version

say() { printf '%s\n' "$@"; }
stop() { say "$@" >&2; exit 1; }

get() {   # get NAME FILE
  if command -v curl >/dev/null 2>&1; then curl -fsSL --connect-timeout 20 --speed-limit 1 --speed-time 30 "$FROM/$1" -o "$2"
  elif command -v wget >/dev/null 2>&1; then wget -q -T 30 -t 2 "$FROM/$1" -O "$2"
  else stop "Neither curl nor wget was found. Install one of them, then run this again."; fi || stop "The download did not work: $FROM/$1" "Nothing was changed. Check your connection, then run the same line again."
}

find_python() {
  for name in /usr/bin/python3 python3 python3.15 python3.14 python3.13 python3.12 python3.11 python3.10 python3.9; do
    path=$(command -v "$name") || continue
    # A new Mac has a python3 that only opens a window about developer tools
    if [ "$path" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
    if "$path" -I -c 'import sqlite3, sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then echo "$path"; return; fi
  done
}

how_to_get_python() {
  if [ "$(uname)" = Darwin ]; then echo "Get it with: xcode-select --install"
  elif command -v apt-get >/dev/null 2>&1; then echo "Get it with: sudo apt install python3"
  elif command -v dnf >/dev/null 2>&1; then echo "Get it with: sudo dnf install python3"
  else echo "Install the package python3 of your system."; fi
}

main() {
  case ${1:-} in
    -h|--help) say "Words: install (also updates), demo, remove. Options come after the word:" "  install --port 4600         another port" "  install --small-model off   say no to the small model now. Without this, the page asks once" "  remove --all                also deletes the cache"; exit 0;;
    -*) what=install;;
    *) what=${1:-install}; [ $# = 0 ] || shift;;
  esac
  case $what in install|demo|remove) ;; *) stop "Unknown word: $what. There are: install, demo, remove.";; esac
  case $(uname) in
    Linux|Darwin) ;;
    *) stop "Agentview runs on Linux, on macOS, and on Windows inside WSL." "Open a WSL terminal and run the same line there. WSL: https://learn.microsoft.com/windows/wsl/install";;
  esac
  if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then stop "Run this without sudo. It works only for your own user."; fi

  if [ "$what" = remove ]; then
    case "$*" in ""|--all) ;; *) stop "Unknown option: $*. There is only: remove --all. Nothing was removed.";; esac
    if [ -f "$HOME/.local/share/agentview/uninstall.sh" ]; then sh "$HOME/.local/share/agentview/uninstall.sh" "$@"; exit; fi
    # The cache can still be there from an earlier install. Only the program knows which files in it are its own, so it is loaded for that.
    state=${AGENTVIEW_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/agentview}
    case "$*" in --all) [ -e "$state" ] || { say "Agentview is not installed, and there is no cache. Nothing was removed."; exit 0; };;
      *) say "Agentview is not installed. Nothing was removed."; [ ! -e "$state" ] || say "The cache of an earlier install is still there. To delete it: the same line with \"remove --all\"."; exit 0;; esac
  fi

  python=$(find_python)
  [ -n "$python" ] || stop "Python 3.9 or later was not found. Nothing was changed." "$(how_to_get_python)" "Then run the same line again."

  folder=$(mktemp -d); trap 'rm -rf "$folder"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
  get agentview.tar.gz "$folder/agentview.tar.gz"; get agentview.tar.gz.sha256 "$folder/sum"
  "$python" -I -c 'import hashlib, sys; a, b = sys.argv[1:]; sys.exit(hashlib.sha256(open(a, "rb").read()).hexdigest() != open(b).read().split()[0])' "$folder/agentview.tar.gz" "$folder/sum" 2>/dev/null ||
    stop "The download is damaged: its checksum is wrong. Nothing was changed. Run the same line again."
  mkdir "$folder/program"; tar xzf "$folder/agentview.tar.gz" -C "$folder/program"

  if [ "$what" = demo ]; then "$python" -I -B "$folder/program" demo "$@" </dev/null || exit $?
  elif [ "$what" = remove ]; then "$python" -I -B "$folder/program" uninstall "$@" </dev/null || exit $?
  else sh "$folder/program/install.sh" "$@" </dev/null || { code=$?; say "" "If it needs an option: put it at the end of the line, behind \"install\", for example: ... | sh -s install --port 4600"; exit $code; }; fi
}

main "$@"   # the last line, so that half a download does nothing
