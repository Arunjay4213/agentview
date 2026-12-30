#!/bin/sh
# Runs every test, several at the same time.   sh tools/test.sh            all, with python3
#                                               PYTHON=python3.9 sh tools/test.sh code names   only these
# Some tests measure time and can fail on a busy computer. So a test that fails runs once more, alone, and the result says so.
# The tests need git and tmux. Those with a real browser also need node: see tools/shot/README.md. Without it they say SKIPPED.
set -u
cd "$(dirname "$0")/.."
export PYTHON="${PYTHON:-python3}" PYTHONDONTWRITEBYTECODE=1
mkdir -p "$HOME/.cache"   # some tests need a folder outside of /tmp, because the program treats /tmp as a place for things to throw away
OUT=$(mktemp -d); export OUT; export AGENTVIEW_OPEN_LOG="${AGENTVIEW_OPEN_LOG:-/dev/null}"   # no test opens your real browser
trap 'rm -rf "$OUT"' EXIT
[ $# -gt 0 ] || set -- $(ls tests/test_*.py | sed 's|tests/test_||; s|\.py$||')
for t in "$@"; do [ -f "tests/test_$t.py" ] || { echo "There is no test $t. The names are in tests/, without test_ and .py."; exit 2; }; done
printf '%s\n' "$@" | xargs -P "${JOBS:-6}" -n 1 sh -c '
  T=$(date +%s)
  if "$PYTHON" "tests/test_$1.py" > "$OUT/$1" 2>&1; then echo "ok    $1: $(tail -1 "$OUT/$1" | cut -c1-120), $(($(date +%s) - T)) s"
  else echo "again $1: it failed beside the others, and runs once more alone at the end"; echo "$1" >> "$OUT/failed"; fi' sh || { echo "The tests could not be started."; exit 1; }
for t in "$@"; do [ -e "$OUT/$t" ] || { echo "The test $t did not run."; exit 1; }; done
[ -e "$OUT/failed" ] || exit 0
wrong=0
for t in $(cat "$OUT/failed"); do
  if "$PYTHON" tests/test_$t.py > "$OUT/$t.2" 2>&1; then echo "ok    $t, only the second time. The first time:"; tail -5 "$OUT/$t" | sed 's/^/      /'
  else echo "FAIL  $t, two times"; tail -15 "$OUT/$t.2" | sed 's/^/      /'; wrong=1; fi
done
exit $wrong
