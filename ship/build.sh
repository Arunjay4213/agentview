#!/bin/sh
# Makes ship/agentview.tar.gz from the sources: the program, the page, install.sh and uninstall.sh. Nothing else goes in.
set -eu
cd "$(dirname "$0")/.."
PYTHONDONTWRITEBYTECODE=1 python3 -c 'from agentview.installer import archive; open("ship/agentview.tar.gz.new", "wb").write(archive())'
mv ship/agentview.tar.gz.new ship/agentview.tar.gz
echo "Made ship/agentview.tar.gz:"
tar tzf ship/agentview.tar.gz | sed 's/^/  /'
