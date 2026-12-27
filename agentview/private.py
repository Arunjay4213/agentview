"""What stays closed on this computer: files that usually hold secrets, and the folders that the owner left out. Everything that opens, lists or keeps something asks here, and nowhere else is a second rule.

A folder is left out by a file `.agentview-ignore` in it or above it, or by `agentview set leave-out`. Both count on the computer on which the folder lies, for the page and for the collector.
The setting stands in a file of its own, beside the database: a damaged database does not take it along, and the collector has another database.
"""
import fnmatch
import json
import os
import re
import sqlite3
import threading
import time
import urllib.parse

KEPT = r'(?:\.(?:current|orig|new|old|bak))?'   # CLAUDE.md.current: a copy that somebody put aside
SECRET = re.compile(r'(^|/)(\.env([._-].*)?|\.netrc|\.pgpass|\.npmrc|\.pypirc|\.git-credentials|id_(rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*(credential|secret|passwd|password)s?[^/]*\.(json|ya?ml|toml|ini|txt|cfg|conf|env|properties)|(([^/]*[._-])?(api|access|auth|private|deploy)[._-]?(key|token)s?|token|keys?)\.(json|ya?ml|toml|ini|txt|cfg|conf|properties)|tokens\.txt|(?-i:secrets|credentials|passwords|passwd)\.(py|rb|js|ts|php|md|sh|xml)|[^/]*\.env(\.(bak|old|local|prod|orig))?|env\.(prod|production|local|staging|dev)|\.envrc|[^/]*\.(key|pem|p12|pfx|keystore|jks|kdbx|asc|gpg)|authorized_keys|known_hosts|hosts\.yml)' + KEPT + r'$|(^|/)secrets?/[^/]+\.(json|ya?ml|toml|ini|txt|cfg|conf)' + KEPT + r'$|/\.(ssh|aws|gnupg|kube|docker|azure|password-store)/|/\.config/(gh|gcloud)/|/\.claude/(sessions|\.credentials)|/\.claude\.json$|^/proc/|^/sys/|^/dev/', re.I)
IGNORE, OWN_RUNS = '.agentview-ignore', 'agentview-model-'   # OWN_RUNS: the folders of the program's own runs of the small model
NEVER = float('-inf')   # not 0: with Python 3.9 on macOS the steady clock begins at 0 with each program, and 0 would mean "just now"
FRESH, LOOK = 10, 2   # seconds: how long the answer for a folder is remembered, and how often the setting is looked at

def state_name(): return os.environ.get('AGENTVIEW_STATE') or os.path.join(os.environ.get('XDG_STATE_HOME') or os.path.expanduser('~/.local/state'), 'agentview')
def state_dir(): os.makedirs(state_name(), mode=0o700, exist_ok=True); return state_name()
def setting_file(): return os.path.join(state_name(), 'left-out.json')

class Left:
    """The folders that are left out. `named`: by the owner's setting. `marked`: where the file was found. A marked folder that was deleted stays left out, because its sessions are still there and nobody took it back.
    `version` grows with each change of the two. What was stored before is deleted then, see Home.leave()."""
    def __init__(self): self.lock = threading.RLock(); self.path, self.sig, self.looked, self.version = None, None, NEVER, 0; self.named, self.marked, self.real = [], set(), set(); self.known = {}   # known: folder -> (left out?, when, its name without links)
    def look(self):
        """Reads the setting again when its file changed, and looks whether the marked folders still are."""
        if time.monotonic() - self.looked < LOOK: return
        with self.lock:
            path = setting_file(); was = (self.real, self.marked)
            try: st = os.stat(path); sig = (path, st.st_mtime_ns, st.st_size, st.st_ino)
            except FileNotFoundError: sig = (path, None)
            if sig != self.sig:
                d = {}
                if sig[1]:
                    try:
                        with open(path) as f: d = json.load(f)
                    except ValueError: raise ValueError(f'{path} cannot be read, so it is not known which folders are left out. Name them again with: agentview set leave-out') from None   # nothing is read until then
                self.named, self.marked, self.sig = d.get('folders', []), set(d.get('marked', [])), sig
            self.real = {x for f in self.named for x in (f, os.path.realpath(f))}; back = {f for f in self.marked if os.path.isdir(f) and not os.path.lexists(f + '/' + IGNORE)}
            if back: self.marked = self.marked - back; self.save()
            if was != (self.real, self.marked): self.changed()
            self.looked = time.monotonic()
    def changed(self): self.known = {}; self.version += 1
    def save(self):
        state_dir(); path = setting_file(); fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f: json.dump(dict(folders=self.named, marked=sorted(self.marked)), f, indent=1)
        os.replace(path + '.new', path); st = os.stat(path); self.sig = (path, st.st_mtime_ns, st.st_size, st.st_ino)
    def name(self, folders):
        with self.lock:
            self.looked = NEVER
            try: self.look()
            except ValueError: pass   # the broken file is replaced
            self.named = folders; self.save(); self.looked = NEVER; self.look()
    def mark(self, folder):
        with self.lock:
            if folder in self.marked: return
            self.looked = NEVER; self.look(); self.marked = self.marked | {folder}; self.save(); self.changed()   # first what the other program of Agentview on this computer wrote
    def out(self, folder, holds=None):
        """holds: does the file lie in this folder? Given by somebody who has just listed it and came there through no link, so that nothing is looked up on the disk."""
        self.look(); old = self.known.get(folder)
        if old and time.monotonic() - old[1] < FRESH and (old[0] or not holds): return old[0]
        up, last = os.path.split(folder); yes = last.startswith(OWN_RUNS) or folder in self.real or folder in self.marked or up != folder and self.out(up); real = folder
        if not yes:
            if holds is None:
                over = self.known.get(up); real = os.path.join(over[2] if over else os.path.realpath(up), last)   # so one look at the disk for each folder, and not one for each part of its name
                if os.path.islink(folder): real = os.path.realpath(folder)
            if real != folder: yes = self.out(real)   # reached through a link
            elif holds or holds is None and os.path.lexists(folder + '/' + IGNORE): self.mark(folder); yes = True
        if len(self.known) > 50_000: self.known = {}
        self.known[folder] = (yes, time.monotonic(), real); return yes
_left = Left()
def take_over():
    """Before version 0.2.0 the setting stood in the database of the page. A computer with only the collector never opens that one, so it is read here, once. When it cannot be read, nothing else is read either."""
    old = os.path.join(state_name(), 'agentview.db')
    if os.path.lexists(setting_file()) or not os.path.exists(old): return
    db = sqlite3.connect(f'file:{urllib.parse.quote(old)}?mode=ro', uri=True, timeout=5)
    try: r = db.execute("select v from kv where k='left out'").fetchone()
    except sqlite3.Error as e:
        if 'no such table' in str(e): return
        raise ValueError(f'{old} cannot be read, so it is not known which folders are left out. Name them again with: agentview set leave-out') from None
    finally: db.close()
    leave_out(json.loads(r[0]) or [] if r else [])

def left_out(folder, holds=None):
    """Did the owner leave this folder out, or one above it?"""
    return bool(folder) and folder[0] == '/' and folder != '/' and _left.out(folder.rstrip('/') if '//' not in folder and '/.' not in folder else os.path.normpath(folder), holds)
def closed(path):
    """May this file never be opened, listed or kept? By its name alone, so before it is opened. A folder ends with "/"."""
    return bool(SECRET.search(path)) or left_out(os.path.dirname(path))
def named_out(folder):
    """Does the setting of this computer name this folder, or one above it? By the name only, for a folder on another computer."""
    _left.look(); return any(((folder or '') + '/').startswith(f.rstrip('/') + '/') for f in _left.named)
def left_folders(): _left.look(); return _left.named
def leave_out(folders): _left.name(folders)
def version():
    """Another number after each change of what is left out."""
    _left.look(); return _left.version
def all_left(): _left.look(); return _left.real | _left.marked
WORDS = re.compile(r"""[^\s'"`;|&()<>=,]+""")
def names_left(text, base, command=False):
    """Does a text name something in a folder that is left out? base: where it was written. In what a step printed only a path counts, in a command also the folder's name alone, or with * in it."""
    words = None
    for f in all_left():
        name = os.path.basename(f)
        if name not in text and not (command and ('*' in text or '?' in text)): continue
        words = words or {w.rstrip(':0123456789') for w in WORDS.findall(text)}; parts = f.split('/')
        for w in words:
            wild = command and ('*' in w or '?' in w)
            if not wild and (name not in w or not command and '/' not in w): continue
            for x in (w, w[2:]) if w[:2] in ('a/', 'b/') else (w,):   # `git diff` writes a/ and b/ before a name
                p = os.path.normpath(os.path.join(base or '/', os.path.expanduser(x)))
                if (p + '/').startswith(f + '/'): return True
                ps = p.split('/') if wild else ()
                if len(ps) >= len(parts) and p[-2:] != '/*' and all(a == b or fnmatch.fnmatchcase(a, b) for a, b in zip(parts, ps)): return True
    return False
