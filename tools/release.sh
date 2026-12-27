#!/bin/sh
# Makes the three files of a release: the package, its checksum and install.sh.   sh tools/release.sh FOLDER
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
[ $# = 1 ] || { echo "Name the folder for the files: sh tools/release.sh dist"; exit 2; }
mkdir -p "$1"; out=$(cd "$1" && pwd)
sh "$root/ship/build.sh" >/dev/null
# The licences travel with the program. Fixed times and owners, so that the same source gives the same checksum.
python3 -I - "$root" "$out" <<'PY'
import gzip, hashlib, io, os, sys, tarfile
root, out = sys.argv[1:]; name = 'agentview.tar.gz'
data = {m.name: (a.extractfile(m).read(), m.mode) for a in [tarfile.open(f'{root}/ship/{name}')] for m in a.getmembers() if m.isfile()}
for f in ('LICENSE', 'THIRD-PARTY.md'): data[f] = open(f'{root}/{f}', 'rb').read(), 0o644
raw = io.BytesIO()
with tarfile.open(fileobj=raw, mode='w', format=tarfile.USTAR_FORMAT) as t:
    for f in sorted(data): i = tarfile.TarInfo(f); i.size, i.mode = len(data[f][0]), data[f][1]; t.addfile(i, io.BytesIO(data[f][0]))
z = gzip.compress(raw.getvalue(), 9, mtime=0)
with open(f'{out}/{name}', 'wb') as f: f.write(z)
with open(f'{out}/{name}.sha256', 'w') as f: f.write(f'{hashlib.sha256(z).hexdigest()}  {name}\n')
PY
cp "$root/install.sh" "$out/"
echo "Made in $out:"; ls "$out"
