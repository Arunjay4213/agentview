"""The code of a task: which lines of which file it changed, who changed them, and in which step.

The records alone are not enough. Agents change most files with shell commands, and the records do not hold what those did. So all known
texts of a file are put in order of time:
  the edits in the records, files that a command wrote whole, the copies that Claude Code keeps, the commits of the repository,
  the copies that Agentview keeps itself since it runs, and the file as it is now.
Between two texts something changed. An edit in the records says exactly who did it. For everything else the commands of that time say it.
Then every line is followed from text to text, so that a task shows only its own lines, also in a file that several tasks changed.
What cannot be told is said to be unknown. Nothing here is guessed by a model.
"""
import array
import collections
import concurrent.futures
import difflib
import functools
import hashlib
import itertools
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
import zlib

from . import records as R
from .private import IGNORE, closed, left_out, version
from .redact import MARK, redact, reads_env
from .things import inside, used

TEXT_MAX, FILES_MAX, FOLDER_MAX, KEEP_MAX, WAIT_MAX, SAME_MAX = 400_000, 12_000, 400, 80_000_000, 60_000_000, 400_000
GIT_MAX = 12_000_000   # so much text of one file is read from its commits
LATE_MS = 86_400_000
CUT = 1400   # a longer command stands in the store without its middle
WATCHED_MS = 60_000   # between two copies of a file that is looked at all the time lies less than this
CODE = re.compile(r'\.(?:py|pyi|js|mjs|cjs|ts|tsx|jsx|vue|svelte|rs|go|java|kt|swift|c|h|cc|cpp|cxx|hpp|hh|cu|cuh|cs|rb|php|lua|sh|bash|zsh|sql|html|css|scss|toml|yaml|yml|md|txt|tex|bib|cmake|gradle|proto|graphql|r|jl|zig|nix|ini|cfg|service|xml)$|(?:^|/)(?:Makefile|Dockerfile|CMakeLists\.txt|justfile|(?:package|package-lock|tsconfig|jsconfig|composer|manifest|settings|launch|tasks|[\w.-]*config|\.\w+rc)(?:\.[\w-]+)?\.json)$')   # other .json files are mostly data that a program wrote
TRY = re.compile(r'(^|/)(concepts?|prototypes?|mock-?ups?|experiments?|sketch(es)?|scratch|drafts?|spikes?|playground)\d*/', re.I)   # a try, and not the finished version. code/view.js knows the same names
SKIP = {'.git', 'node_modules', '__pycache__', 'venv', 'env', 'site-packages'}
MADE = {'target', 'dist', 'build', 'out', 'vendor', 'coverage'}   # mostly made by programs. Such a folder counts when an agent wrote a file in it with its edit tool
written_in = set()   # those folders
cut_short = set()    # projects with more code files than FILES_MAX
MECHANICAL = re.compile(r'(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|Cargo\.lock|poetry\.lock|uv\.lock|go\.sum|composer\.lock)$|\.(?:min\.(?:js|css)|snap|map|lock)$|(?:^|/)(?:generated|__snapshots__)/')
WRITES = re.compile(r"(?<![<>=&\d-])>>?\s*(?!/dev/null)[\w$./~'\"-]|\bsed\s+(?:-\w+\s+)*-i|\bperl\s+-\w*i|\.write\(|write_text|writeFile|\btee\b|\b(?:mv|cp|rm|patch|install)\b|\bgit\s+(?:apply|checkout|restore|stash|merge|rebase|reset|revert|cherry-pick|am|mv|rm)\b|\bfmt\b|\bformat\b|prettier|\bblack\b|\bruff\b|gofmt|rustfmt|eslint.*--fix")
WHOLE = re.compile(r"(?:^|\n|;|&&)\s*(?:cat\s*>\s*(?P<a>[^\s<>|;&]+)\s*<<-?\s*(?P<q>['\"]?)(?P<tag>\w+)(?P=q)|cat\s*<<-?\s*(?P<q2>['\"]?)(?P<tag2>\w+)(?P=q2)\s*>\s*(?P<b>[^\s<>|;&]+))[^\n]*\n")
PATHS = re.compile(r'[\w@+./~-]+')
CD = re.compile(r'(?:^|\n|;|&&|\()\s*cd\s+([^\s;&|)]+)')

# -- the texts of a file, on the computer where it lies --------------------------------------

def is_code(path): return bool(CODE.search(path)) and not closed(path) and path.isprintable()   # a line end in a name would be a second name for git
def may_show(path): return not closed(path) and path.isprintable()   # any other file is shown only when an agent wrote it itself: with its edit tool, or whole in a command
def plain(path, tops):
    """Does the file lie where its name says? A link can lead to any file of this computer."""
    top = max((t for t in tops if inside(path, t)), key=len, default=None); return bool(top) and os.path.realpath(path) == os.path.realpath(top) + path[len(top):]

def clean(path, text): return redact(text, reads_env(path))
def hash_of(text): return hashlib.sha256(text.encode()).hexdigest()[:32]
class Copies:
    """Keeps the text of each code file on which the agents work, whenever it changed: without its secrets, in Agentview's own store, for this user only.
    A command changes a file before anybody knows which one it will be. So the first text and the newest one of every other file wait in memory. They are written when a record names the file, and otherwise never."""
    def __init__(self, store):
        self.store, self.seen, self.next, self.histories, self.gits, self.blobs, self.much = store, {}, {}, {}, {}, {}, 0   # blobs: what a file was in a commit. much: the letters in all of them
        self.waiting, self.weight, self.left, self.looking = {}, 0, None, threading.Lock()   # left: None, because a folder can have been left out while this program was stopped, so the first look deletes such copies. waiting: path -> [(time, text), ...], at most two of them, compressed. weight: their bytes
        store.rows('create table if not exists copy(path text, t integer, hash text, primary key(path, t)) without rowid'); store.rows('create table if not exists body(hash text primary key, z blob) without rowid'); store.rows('create index if not exists copy_hash on copy(hash)')
        for p, t in store.rows('select path, max(t) from copy group by path'): self.seen[p] = t   # path -> its (time, size) at the last look. Before the first one: when the newest copy was written
        self.tidied = store.tidied

    def look(self, tops, named, budget=.4, wait=False):
        """One look at each folder, at most every three seconds. `tops` are the folders of living sessions. named: does a record name this file? The first time takes several looks: each stops after `budget` seconds and the next one goes on. wait: for a look that goes on in another thread. Without it, this one does nothing then."""
        if not self.looking.acquire(wait): return
        try: self._look(tops, named, budget)
        finally: self.looking.release()
    def _look(self, tops, named, budget):
        if self.left != version(): self.left = version(); self.leave()
        if self.tidied != self.store.tidied:   # copies were thrown away: such a file waits again, like every other one
            self.tidied = self.store.tidied; have = {p for p, in self.store.rows('select distinct path from copy')}; self.seen = {p: x for p, x in self.seen.items() if p in have or p in self.waiting}; self.next.clear()
        for p in [p for p in self.waiting if not any(inside(p, t) for t in tops)]: self.drop(p); self.seen.pop(p, None)   # no agent works there any more
        end = time.time() + budget
        for p in [p for p in self.waiting if named(p)]:
            if time.time() > end: break
            for t, z in self.drop(p): self.keep(p, t, zlib.decompress(z).decode())
        for top in tops:
            at = time.time()
            if self.next.get(top, 0) > at: continue
            files = list(walk(top)); took = time.time() - at; self.next[top] = time.time() + max(3, took * 30); end = time.time() + budget
            for path, st in files:
                old = self.seen.get(path); sig = (st.st_mtime_ns, st.st_size); t = int(st.st_mtime * 1000)
                if old in (sig, t): self.seen[path] = sig; continue
                if time.time() > end: self.next[top] = 0; break
                text = read(path)
                if text is None: continue
                self.seen[path] = sig; (self.keep if named(path) else self.wait)(path, t, text)

    def wait(self, path, t, text):
        z = zlib.compress(text.encode(), 1); had = self.drop(path)[:1]
        if self.weight + len(z) + sum(len(x) for _, x in had) > WAIT_MAX: return   # this one is copied from its next change on, when a record names it
        self.waiting[path] = [*had, (t, z)]; self.weight += sum(len(x) for _, x in self.waiting[path])
    def drop(self, path): had = self.waiting.pop(path, []); self.weight -= sum(len(z) for _, z in had); return had
    def keep(self, path, t, text):
        """The only place that writes a copy."""
        text = clean(path, text); h = hash_of(text)
        if redact(path) != path or self.store.rows('select hash from copy where path=? order by t desc limit 1', path) == [(h,)]: return   # its name is a secret, or nothing changed
        self.store.write(('insert or ignore into body values(?,?)', [(h, zlib.compress(text.encode(), 6))]), ('insert or replace into copy values(?,?,?)', [(path, t, h)]))
    def leave(self):
        """Other folders are left out now. Their copies go."""
        gone = [p for p in {*self.seen, *self.waiting} if closed(p)]
        for p in gone: self.seen.pop(p, None); self.drop(p)
        if gone: self.store.write(('delete from copy where path=?', [(p,) for p in gone]), ('delete from body where hash not in (select hash from copy)', [()])); self.store.empty_log()
        self.histories.clear(); self.gits.clear(); self.forget()

    def prune(self, now):
        """Copies older than 30 days go, apart from the last one of a file that is still there. When all of them take more than KEEP_MAX, the oldest go first."""
        gone = [p for p, in self.store.rows('select path from copy group by path having max(t)<?', now - 30 * 86_400_000) if not os.path.exists(p)]
        for p in gone: self.store.rows('delete from copy where path=?', p); self.seen.pop(p, None)
        self.store.rows('delete from copy where t<? and t<(select max(t) from copy c where c.path=copy.path)', now - 30 * 86_400_000); self.store.rows('delete from body where hash not in (select hash from copy)')
        size = self.store.rows('select coalesce(sum(length(z)), 0) from body')[0][0]
        if size > KEEP_MAX:
            for p, t, n in self.store.rows('select path, t, length(z) from copy join body using(hash) where t<(select max(t) from copy c where c.path=copy.path) order by t'):
                if size <= KEEP_MAX: break
                self.store.rows('delete from copy where path=? and t=?', p, t); size -= n
            self.store.rows('delete from body where hash not in (select hash from copy)')

    def texts(self, path, works, since, place=None):
        """[dict(t, text, how, by)] in order of time. place: (folder, repository, branch) of a file that lies outside of the project. `works`: the pictures of the sessions of this project on this computer."""
        out = [dict(t=t, text=zlib.decompress(z).decode(), how='COPY', by=None) for t, z in self.store.rows('select t, z from copy join body using(hash) where path=? order by t', path)]
        for w in works: out += self.from_history(w, path)
        out += self.from_git(path, since, place)
        try: st = os.stat(path); text = read(path, any_name=may_show(path))
        except OSError: text = None
        if text is not None: out.append(dict(t=int(st.st_mtime * 1000), text=text, how='NOW', by=None))
        return out

    def from_history(self, w, path):
        """What Claude Code itself kept of the files that its edit tool touched, to be able to go back."""
        f = w.get('path'); sid = w['id']
        if not f: return []
        try: size = os.path.getsize(f)
        except OSError: return []
        old = self.histories.get(sid)
        if not old or old[0] != size:
            by = old[1] if old else {}
            with open(f, 'rb') as h:
                h.seek(old[0] if old else 0)
                for l in h:
                    if b'"file-history-' not in l[:40]: continue
                    try: r = R.known(R.parse(l), R.KEPT) or {}
                    except ValueError: continue
                    found = [(r['trackingPath'], r['backup'])] if r.get('trackingPath') and r.get('backup') else list(((r.get('snapshot') or {}).get('trackedFileBackups') or {}).items())
                    for name, b in found:
                        if b.get('backupFileName'): by.setdefault(os.path.normpath(os.path.join(b.get('realParentDir') if '/' not in name and b.get('realParentDir') else w['folder'] or '/', name)), {})[b['backupFileName']] = b.get('backupTime')
            old = self.histories[sid] = (size, by)
        base = os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), 'file-history', sid); out = []
        for name, t in old[1].get(path, {}).items():
            text = read(os.path.join(base, os.path.basename(name)), any_name=True)
            if text is not None and t: out.append(dict(t=R.ms(t), text=text, how='HISTORY', by=None))
        return out

    def commits(self, top, since, branch='HEAD'):
        """[(hash, time, first parent, [files])] since a moment, the oldest first. Remembered for half a minute."""
        key = (top, since // 3600_000, branch); old = self.gits.get(key)
        if old and time.time() - old[0] < 30: return old[1]
        out = []
        for part in (git(top, 'log', '--no-renames', '--no-merges', '--name-only', '-n', '5000', f'--since={since // 1000}', '--format=%x01%H %ct %P', branch, '--') or b'').decode('utf-8', 'replace').split('\x01')[1:]:
            head, _, names = part.partition('\n'); h, ct, *ps = head.split(); out.append((h, int(ct) * 1000, ps[0] if ps else None, [n for n in names.split('\n') if n]))
        out.reverse(); self.gits[key] = (time.time(), out); return out
    def from_git(self, path, since, place=None):
        root, top, branch = place or (top_of(path), top_of(path), 'HEAD')
        if not top: return []
        rel, out = path[len(root) + 1:], []; mine = [c for c in self.commits(top, since, branch) if rel in c[3]]
        want = ([(mine[0][2], since)] if mine and mine[0][2] else []) + [(h, t) for h, t, _, _ in mine] or [('HEAD', since)]
        for (h, t), text in zip(want, self.committed(top, [f'{h}:{rel}' for h, _ in want])):
            if text is not None: out.append(dict(t=t, text=text, how='COMMIT', by=None, commit=h[:9] if t != since else None))
            elif t == since and h != 'HEAD': out.append(dict(t=t, text='', how='COMMIT', by=None, absent=True))   # the commit made the file
        return out
    def messages(self, top, since):
        """[(name, time, message, {files})] of the commits in all branches, the oldest first. A branch is often gone when its work is merged, so the time of the writing counts. Remembered for a minute."""
        key = (top, since // 3600_000, 'messages'); old = self.gits.get(key)
        if old and time.time() - old[0] < 60: return old[1]
        out = []
        for part in (git(top, 'log', '--exclude=refs/stash', '--all', '--no-renames', '--no-merges', '--name-only', '-n', '5000', f'--since={since // 1000}', '--format=%x01%h%x02%at%x02%B%x02') or b'').decode('utf-8', 'replace').split('\x01')[1:]:
            h, at, text, names = (part.split('\x02') + ['', '', ''])[:4]; out.append((h, int(at) * 1000, re.sub(r'(?m)^(?:Co-authored-by|Signed-off-by):.*\n?', '', text, flags=re.I).strip(), {n for n in names.split('\n') if n}))
        out.sort(key=lambda c: c[1]); self.gits[key] = (time.time(), out); return out
    def commits_of(self, project, files):
        """Tells for each file of a task in which commit each of its steps went: `commits` is [dict(id, t, text, steps)], and `left_out` says that it lies in no commit although later work of the task does. A one-time script is known by that."""
        seen, last = {}, {}
        for f in files:
            x = project.place(f['path']); last[f['path']] = max((b['t'] for s in f['steps'] for b in s['by']), default=0); found = {}
            if x:
                rel = f['path'][len(x[0]) + 1:]; mine = [c for c in self.messages(x[1], project.since) if rel in c[3]]
                for s in f['steps']:
                    t = max((b['t'] for b in s['by']), default=0); c = next((c for c in mine if t and c[1] >= t - 60_000), None)
                    if c: found.setdefault(c[0], dict(id=c[0], t=c[1], text=redact(c[2])[:900], steps=[]))['steps'].append(s['k'])
                seen[f['path']] = bool(mine)
            f['commits'] = list(found.values())
        end = max((c['t'] for f in files for c in f['commits']), default=0)
        for f in files: f['left_out'] = not seen.get(f['path']) and last[f['path']] < end
    def committed(self, top, names):
        """A commit never changes. Many working folders of one repository ask for the same files of it, so that what was read, and what was left out, is remembered."""
        new = [n for n in names if (top, n) not in self.blobs]; got = dict(zip(new, blobs(top, new))); out = [got[n] if n in got else self.blobs[top, n] for n in names]
        stay = {(top, n): t for n, t in got.items() if not n.startswith('HEAD:')}; self.blobs.update(stay); self.much += sum(len(t or '') for t in stay.values())
        if self.much > 5 * GIT_MAX: self.forget()
        return [zlib.decompress(t).decode() if isinstance(t, bytes) else t for t in out]
    def squeeze(self):
        """A project was read. The next reading comes much later, so that what is remembered of the commits waits for it compressed, as bytes."""
        for k, t in list(self.blobs.items()):
            if isinstance(t, str) and k in self.blobs: self.blobs[k] = zlib.compress(t.encode(), 1)
        for k in [k for k, x in list(self.gits.items()) if time.time() - x[0] > 60]: self.gits.pop(k, None)   # too old to be used again. The time in its name moves on with the work, so that nothing would replace it
    def forget(self): self.blobs.clear(); self.much = 0
    def changed_in_git(self, top, since, root=None, branch='HEAD'): return {(root or top) + '/' + n for c in self.commits(top, since, branch) for n in c[3]} if top else set()

def walk(top):
    """The code files below a folder, at most FILES_MAX. Folders that hold no source of the project are left out."""
    todo, n = collections.deque([top]), 0; cut_short.discard(top)
    while todo:   # the shallow folders first, so that a large folder of data cannot hide the program
        d = todo.popleft(); here = 0
        try: es = list(os.scandir(d))
        except OSError: continue
        if left_out(d, any(e.name == IGNORE for e in es)): continue
        for e in es:
            try:
                if e.is_symlink() or e.name.startswith('.'): continue
                if e.is_dir(): e.name in SKIP or e.name in MADE and e.path not in written_in or todo.append(e.path)
                elif here < FOLDER_MAX and is_code(e.path):
                    st = e.stat()
                    if stat.S_ISREG(st.st_mode) and st.st_size <= TEXT_MAX: n += 1; here += 1; yield e.path, st
            except OSError: continue
            if n >= FILES_MAX: cut_short.add(top); return

def read(path, any_name=False):
    if not any_name and not is_code(path): return None
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:   # no link, and no waiting for a pipe
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): return None
            b = f.read(TEXT_MAX + 1)
    except OSError: return None
    return None if len(b) > TEXT_MAX or b'\0' in b[:8000] else b.decode('utf-8', 'replace')

_tops = {}
def top_of(path):
    """The repository of a file."""
    d = os.path.dirname(path)
    if d not in _tops or time.time() - _tops[d][0] > 300:
        x = d
        while x.strip('/') and not os.path.exists(x + '/.git'): x = os.path.dirname(x)   # a web address begins with two of them
        _tops[d] = (time.time(), x if x.strip('/') else None)
    return _tops[d][1]

def git(top, *a, stdin=None):
    """One of git's reading commands. It never talks to a server, runs no program that a repository names, and writes nothing."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_CONFIG_NOSYSTEM='1', LC_ALL='C')
    try: r = subprocess.run(['git', '-C', top, '--no-pager', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null', '-c', 'core.quotePath=false', '-c', 'log.showSignature=false', *a], input=stdin, capture_output=True, timeout=10, env=env)
    except (OSError, subprocess.SubprocessError): return None
    return r.stdout if r.returncode == 0 else None

def blobs(top, names):
    """The texts of files in commits. The sizes come first: a data file that is committed every hour has hundreds of versions of many megabytes, and all of them at once filled the memory. The first version and the newest ones count."""
    if not names: return []
    ask = lambda how, xs: git(top, 'cat-file', how, stdin=('\n'.join(xs) + '\n').encode()) or b''
    sizes = [int(h[2]) if len(h) == 3 and h[1] == b'blob' and h[2].isdigit() else None for h in map(bytes.split, ask('--batch-check', names).splitlines())]; left, want = GIT_MAX, []
    for i in [0, *range(len(sizes) - 1, 0, -1)] if len(sizes) == len(names) else []:
        if sizes[i] is None or sizes[i] > TEXT_MAX: continue
        left -= sizes[i]
        if left < 0: break
        want.append(i)
    b, at, out = ask('--batch', [names[i] for i in want]) if want else b'', 0, [None] * len(names)
    for i in want:
        if at >= len(b): break
        j = b.index(b'\n', at); x = b[j + 1:j + 1 + sizes[i]]; at = j + sizes[i] + 2; out[i] = None if b'\0' in x[:8000] else x.decode('utf-8', 'replace')
    return out

# -- what the records say about a change ---------------------------------------------------------

def written_whole(command, folder):
    """[(path, text)] of the files that a command writes whole with `cat > file << 'E'`."""
    out = []
    for m in WHOLE.finditer(command):
        path, tag, quoted = m['a'] or m['b'], m['tag'] or m['tag2'], m['q'] or m['q2']; end = re.search(rf'(?m)^{re.escape(tag)}[ \t]*$', command[m.end():])
        if not end: continue
        body = command[m.end():m.end() + end.start()]
        if not quoted and re.search(r'[$`\\]', body): continue   # the shell changes this text
        p = resolve(path.strip('\'"'), folder, command[:m.start() + 1])
        if p: out.append((p, body))
    return out
NAMES = re.compile(r'[\w@+-]*\.[\w.@+-]*\w|(?<![\w@+-])[A-Z]\w+(?![\w.@+-])')   # with an ending, or like Makefile
@functools.lru_cache(maxsize=8_000)
def _names_code(name): return bool(CODE.search(name))
PATCH = re.compile(r'\b(?:patch|git\s+(?:-C\s+\S+\s+)?apply)\b([^\n;|&]*)')
def patched(text, folder):
    """What a command puts in with `patch` or `git apply`: the names of the files and the new lines, as if the command held them itself."""
    out = []
    for m in PATCH.finditer(text):
        cut = re.search(r'-p(\d)', m[1]); names = [t.strip('\'"<') for t in m[1].split() if t.strip('\'"<').endswith(('.patch', '.diff'))]
        for path in filter(None, (resolve(t, folder, text[:m.start() + 1]) for t in names)):
            try:
                if closed(path) or not os.path.isfile(path) or os.path.getsize(path) > TEXT_MAX: continue
                with open(path, encoding='utf-8', errors='replace') as f: body = f.read()
            except OSError: continue
            for l in body.split('\n'):
                if l.startswith(('+++ ', '--- ')): out.append('/'.join(l[4:].split('\t')[0].strip().split('/')[int(cut[1]) if cut else 1:]))
                elif l.startswith('+'): out.append(l[1:])
    return '\n' + '\n'.join(out) if out else ''
def paths_in(text, folder, also=()):
    """[(name of a code file as it stands in a command, the whole path or None)]. Each `cd` counts for what comes after it. also: last names of files that count too."""
    base, out, cds = folder or '/', set(), list(CD.finditer(text))
    for m in PATHS.finditer(text):
        while cds and cds[0].end() <= m.start():
            d = cds.pop(0)[1].strip('\'"'); base = None if '$' in d or base is None and d[:1] not in '/~' else os.path.normpath(os.path.join(base or '/', os.path.expanduser(d)))
        t = m[0].rstrip('.')
        if ('.' in t or t.endswith('file')) and _names_code(t) or t.rsplit('/', 1)[-1] in also: out.add((t, None if m.start() and text[m.start() - 1] in '$}' or base is None and t[:1] not in '/~' else _whole(base or '/', t)))
    return out
@functools.lru_cache(maxsize=4_000)
def _whole(base, name): return os.path.normpath(os.path.join(base, os.path.expanduser(name)))
HERE = re.compile(r'''<<-?\s*(['"]?)(\w+)\1[^\n]*\n(.*?)(?:\n\2(?=\n|$)|\Z)''', re.S)
SETS = re.compile(r'''(?:^|[;&\n(]\s*|export\s+)([A-Za-z_]\w*)=(["']?)(~?/[^\s;&|"'$`*?()<>]*)\2(?=[\s;&]|$)''')
def expand(text):
    """A command with its own simple variables put in: after `D=/a/b` the name $D/c is /a/b/c. The text of a file that is written with it stays as it is."""
    if '$' not in text: return text
    out, at, known = [], 0, {}
    def part(t):
        i, r = 0, []
        for m in [*SETS.finditer(t)] + [None]:
            piece = t[i:m.end() if m else None]; r.append(re.sub(r'\$(?:\{(\w+)\}|(\w+))', lambda v: known.get(v[1] or v[2], v[0]), piece)); i = m.end() if m else len(t)
            if m: known[m[1]] = m[3]
        return ''.join(r)
    for m in HERE.finditer(text): out += [part(text[at:m.start(3)]), text[m.start(3):m.end(3)] if m[1] else part(text[m.start(3):m.end(3)])]; at = m.end(3)
    return ''.join(out) + part(text[at:])

READS = re.compile(r'^\s*(?:\(|\{|!|do |then |else |if |while |time |nice (?:-n ?\d+ )?|timeout \S+ |sudo )*\s*(?:cat|head|tail|less|wc|rg|e?grep|diff|cmp|ls|stat|file|sort|cut|jq|md5sum|sha\d*sum|node --check|sed(?! +(?:-\S+ +)*-i)|cd|echo|printf|test|\[|git (?:--no-pager |-C \S+ )*(?:show|log|diff|blame|status|grep|ls-files|cat-file))\b(?![^\n]*(?<![0-9&])>(?![&=])\s*(?!/dev/null)\S)')
SCRIPT = re.compile(r'<<|\b(?:python[\d.]*|node|ruby|perl|php|(?:ba|z|da)?sh)\s+(?:-\S+\s+)*-\w*[ce]\b')
DOES = re.compile(r'''\bopen\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*,\s*(?:mode\s*=\s*)?['"][rbt]*[wax+]|\bopen\([^)\n]*,\s*[A-Za-z]|\.write|write_|writeFile|appendFile|copyFile|\bdump\(|\bsave|\bto_\w+\(|unlink|rename|\.replace\([^,()]*\)|shutil|subprocess|os\.|system|spawn|exec|popen|check_call|check_output|\brun\(|\bimport_module|\b(?:ba|z|da)?sh\b\s*(?:<<|-)|\b(?:patch|tee|ed|ex|vim?)\b|git\s+apply|sed\s+(?:-\w+\s+)*-i|perl\s+-\w*i''', re.I)   # what a script can change a file with. One word of these, and the script counts as one that writes
USES = re.compile(r'''(?m)(?:^|[;'"])\s*(?:import|from)\s+([\w.]+)|\brequire\(\s*['"]([^'"]*)|\bfrom\s+['"]([^'"]+)''')
HARMLESS = set('json re yaml csv sqlite3 collections math itertools datetime time glob pathlib ast tomllib hashlib statistics difflib textwrap random string functools typing sys struct base64 zlib gzip fs path node:fs node:path util node:util'.split())   # any other module can hold a function that writes
_scripts = {}   # hash of a command -> what _script() found out. The texts themselves would take a hundred times the room
def _script(text):
    """Is a command a script, and can it write? One long command can name hundreds of files: this is read once for all of them."""
    k = hash(text); known = _scripts.get(k)
    if known is None:
        if len(_scripts) > 20_000: _scripts.clear()
        known = _scripts[k] = _read_script(text)
    return known
def _read_script(text): return bool(SCRIPT.search(text)), bool(DOES.search(text) or {m[1] or m[2] or m[3] for m in USES.finditer(text)} - HARMLESS) if SCRIPT.search(text) else False
def only_reads(text, name):
    """Does a command name this file only in places that read it? A script counts as reading only when nothing in it can write."""
    script, writes = _script(text)
    if script:
        if writes: return False
        text = INTO.sub(lambda m: m[0] if name in m[0] else ' ', HERE.sub('<<\n', text))   # what is left of it names files in a script that writes nothing, or outside of it
        if WRITES.search(text): return False
        if name not in text: return True
    at = [s for s in re.split(r'&&|\|\||[;\n|]', text) if name in s]; return bool(at) and all(READS.match(s) or COPIES_IT.match(s) and name not in s.rstrip().rsplit(None, 1)[-1] for s in at)
INTO = re.compile(r'(?<![<>=&\d-])>>?\s*[^\s;|&<>()]+')   # where a command puts what it prints
COPIES_IT = re.compile(r'\s*cp\s')

def resolve(name, folder, before=''):
    if '$' in name or '*' in name: return None
    base = folder or '/'
    for d in CD.findall(before):
        d = d.strip('\'"')
        if '$' in d: base = None if not d.startswith('/') else base; continue
        base = os.path.normpath(os.path.join(base or '/', os.path.expanduser(d)))
    name = os.path.expanduser(name); return os.path.normpath(os.path.join(base or '/', name)) if base or name.startswith('/') else None

# -- following the lines -----------------------------------------------------------------------------

class Lines(dict):   # line -> its number
    """Every different line of a project, held once. A kept text is only the numbers of its lines, as bytes: two versions of a file have nearly the same lines, and hundreds of whole versions of a long file filled the memory.
    Equal texts give equal bytes, so that kept texts can be compared, and looked up, without the texts themselves."""
    def __init__(self): self.all, self.kept = [], {}   # kept: hash of a text -> its kept form
    def __missing__(self, line): n = self[line] = len(self.all); self.all.append(line); return n
    def keep(self, text):   # the same file in twenty working folders has the same texts: each is held once, and to compare it is faster than to look up its lines again
        old = self.kept.get(hash(text))
        if old is not None and self.text(old) == text: return old
        new = self.kept[hash(text)] = array.array('I', map(self.__getitem__, lines(text))).tobytes(); return new
    @staticmethod
    def marks(kept): return array.array('I', kept).tolist()
    def of(self, kept): return [self.all[i] for i in array.array('I', kept)]
    def text(self, kept): return '\n'.join(self.of(kept))
    def close(self):
        """All texts are known. The tables that find the number of a line and a kept text go, and the lines stand in one piece."""
        self.clear(); self.kept.clear(); self.all = Shelf(self.all)
class Shelf:
    """Many lines in one piece, each read by its number. As a text of its own, a line takes twice as much, and Python gives the places between a hundred thousand small texts to nobody else."""
    def __init__(self, lines): ls = [l.encode('utf-8', 'surrogatepass') for l in lines]; self.at = array.array('I', itertools.accumulate(map(len, ls), initial=0)); self.all = b''.join(ls)
    def __getitem__(self, i): return self.all[self.at[i]:self.at[i + 1]].decode('utf-8', 'surrogatepass')

def changes(a, b):
    """The differing ranges of two lists of lines: [(i1, i2, j1, j2)]."""
    i, n, m = 0, len(a), len(b)
    while i < n and i < m and a[i] == b[i]: i += 1
    while n > i and m > i and a[n - 1] == b[m - 1]: n -= 1; m -= 1
    many = collections.Counter(b[i:m])
    if sum(many[l] for l in a[i:n]) > SAME_MAX: return [(i, n, i, m)]   # thousands of equal lines would take minutes to compare
    return [(i + x1, i + x2, i + y1, i + y2) for tag, x1, x2, y1, y2 in difflib.SequenceMatcher(None, a[i:n], b[i:m], autojunk=False).get_opcodes() if tag != 'equal']

def said(text):
    """The lines that a command holds, also as they are written inside a string of a script."""
    plain = text.replace('\\n', '\n').replace("\\'", "'").replace('\\"', '"').replace('\\\\', '\\')
    return {q for t in (text, plain) for l in t.split('\n') for q in (l.strip(), l.strip().rstrip('\'",)')) if len(q) > 5}

def split(old, new, calls, fill=True, ops=None):
    """One step between two known texts, taken apart when several commands lie between them: [(text, calls, certain)]. A new line belongs to the first command that holds it word for word, and a line that none holds to the one of its neighbours. Without `fill` only a short line does, between two lines of the same command, and the others stay unknown."""
    a, b = lines(old), lines(new); ops = changes(a, b) if ops is None else ops; own = {}; hold = [said(c['text']) for c in calls]
    def first(l): l = l.strip(); return next((k for k, h in enumerate(hold) if l in h), None) if len(l) > 5 else None
    odd = [l for *_, j1, j2 in ops for l in b[j1:j2] if len(l.strip()) > 24 and first(l) is None][:60]; half = {}
    if odd and sum(map(len, hold)) < 4000:   # a command that replaces a part of a line holds that part
        for l in odd:
            k = max(((len(h), -k) for k, hs in enumerate(hold) for h in hs if len(h) > 14 and h in l), default=None)
            if k: half[l] = -k[1]
    whole = first
    def first(l): k = whole(l); return half.get(l) if k is None else k
    for n, (i1, i2, j1, j2) in enumerate(ops):
        who = [first(l) for l in b[j1:j2]]; near = None
        if not fill:
            for j, l in enumerate(b[j1:j2]):
                if who[j] is None and len(l.strip()) < 6:
                    up = next((who[i] for i in range(j - 1, -1, -1) if who[i] is not None or len(b[j1 + i].strip()) > 5), None); down = next((who[i] for i in range(j + 1, len(who)) if who[i] is not None or len(b[j1 + i].strip()) > 5), None)
                    if up == down: who[j] = up
            own[n] = (None, who); continue
        for j, k in enumerate(who):   # down, then up
            if k is None: who[j] = near
            else: near = k
        near = None
        for j in range(len(who) - 1, -1, -1):
            if who[j] is None: who[j] = near
            else: near = who[j]
        out = next((k for k in (first(l) for l in a[i1:i2]) if k is not None), None) if not who or who[0] is None else who[0]   # a command that replaces a line often holds the old one too
        own[n] = (out, who)
    used = sorted({k for o, w in own.values() for k in [o, *w] if k is not None}); steps = [None] * any(k is None for o, w in own.values() for k in ([o] if not w else w)) + used
    def upto(m):   # the text after the first m steps
        done = set(steps[:m]); out, at = [], 0
        for n, (i1, i2, j1, j2) in enumerate(ops):
            o, w = own[n]; out += a[at:i1]; at = i2
            if o not in done: out += a[i1:i2]
            out += [l for l, k in zip(b[j1:j2], w) if k in done]
        return out + a[at:]
    if len(steps) < 2 and None in steps or not steps: return None
    return [('\n'.join(upto(m + 1)) if m + 1 < len(steps) else new, k) for m, k in enumerate(steps)]

def lines(t): return t.split('\n') if t else []
def weave(texts, between=lambda old, new: changes(lines(old), lines(new)), lines=lines):
    """All lines that a file ever had, in their places: [line, born, died, came with, went with]. born and died are the numbers of the steps between the texts, -1 is the first text. The last two name the single change of that step."""
    cloth = [[l, -1, None, None, None] for l in lines(texts[0])]
    for k, (old, new) in enumerate(zip(texts, texts[1:])):
        a, b = lines(old), lines(new); alive = [i for i, x in enumerate(cloth) if x[2] is None]; put = {}
        for i1, i2, j1, j2 in between(old, new):
            for i in range(i1, i2): cloth[alive[i]][2] = k; cloth[alive[i]][4] = (k, i1)
            put[alive[i2 - 1] + 1 if i2 > i1 else alive[i1] if i1 < len(alive) else len(cloth)] = [[l, k, None, (k, i1), None] for l in b[j1:j2]]   # new lines come after the ones they replace
        if put:
            out, at = [], 0
            for i in sorted(put): out += cloth[at:i]; out += put[i]; at = i
            cloth = out + cloth[at:]
    return cloth
NO = (-1, -1)
def fold(cloth):
    """What weave() made of numbered lines, as seven numbers for each line. It is kept for as long as the project, and lists take six times as much."""
    return array.array('i', [n for l, born, died, came, went in cloth for n in (l, born, -1 if died is None else died, *(came or NO), *(went or NO))])
def unfold(kept, lines):
    return [(lines[l], born, None if died < 0 else died, None if c < 0 else (c, ci), None if g < 0 else (g, gi)) for l, born, died, c, ci, g, gi in zip(*[iter(kept)] * 7)]

def undone(cloth, mine):
    """The changes of the steps in `mine` that took lines away and have no part in what stands there now."""
    fate, others, gone = {}, set(), {}   # what became of the lines that each change wrote, the lines of others now, the lines that each change of this task took away
    for l, born, died, c, g in cloth:
        if c: fate.setdefault(c, set()).add('HERE' if died is None else g if died in mine else 'REPLACED')
        if died is None and born not in mine: others.add(l.strip())
        if died in mine and born not in mine: gone.setdefault(g, []).append(l.strip())
    def over(g):   # what replaced these lines was replaced again by another task, or the lines came back: then the task has no part in what stands there now
        todo, met = [g], set()
        while todo:   # through the later changes of the same task
            x = todo.pop(); met.add(x); f = fate.get(x)
            if f is None or 'HERE' in f: break
            todo += [y for y in f if y != 'REPLACED' and y not in met]
        else: return True
        ls = [l for l in gone[g] if len(l) > (3 if len(gone[g]) > 2 else 24)]; return bool(ls) and sum(l in others for l in ls) >= .8 * len(ls)
    return {g for g in gone if over(g)}
def part_of(cloth, mine):
    """The file without and with the steps in `mine`, and which step each line comes from: (before, after, came, went, later)."""
    before, after, came, went, later, dead = [], [], [], [], 0, undone(cloth, mine)
    for l, born, died, _, g in cloth:
        if born in mine and died is not None and died not in mine: later += 1
        if born not in mine and (died is None or died in mine and g not in dead): before.append(l); went.append(died if died is not None else -1)
        if died is None: after.append(l); came.append(born if born in mine else -1)
    return before, after, came, went, later

# -- the changes of one project ------------------------------------------------------------------------

ADDS = re.compile(r'\bgit\b((?:\s+-C\s+\S+)?)[^\n;|&]*?\sworktree\s+add\s+([^\n;|&]*)'); BLANK = re.compile(r'\\\$(?:\\\{\w+\\\}|\w+)|<\w+>')   # `for n in a b; do git worktree add ~/wt/$n -b work/$n`
OWN_TREE = re.compile(r'(/.+)/\.claude/worktrees/([^/]+)(?=/)')   # Claude Code itself makes these for a subagent
SURE, MAYBE = 'SURE', 'MAYBE'
def means(told, path, there):
    """Can the names in a command mean this file? told: [(the name as it stands there, the whole path or None)]"""
    if any(p == path for _, p in told): return SURE
    return MAYBE if any(path.endswith('/' + re.sub(r'^(\.{0,2}/)+', '', t)) for t, p in told if not p or not there(p)) else None   # a path that a script puts together. One that leads to another file does not count
class Named:
    """The files that the records of one session name, for the copies. Grows with the records. raw: gives a long command whole."""
    def __init__(self, store, w, raw): self.store, self.w, self.raw, self.seq, self.told, self.todo = store, w, raw, 0, {}, collections.deque()   # told: the last part of a name -> {(the name, the whole path or None)}
    def read(self, end=None):
        """Stops at the time `end`, and the next call goes on. Until then a file of which nobody knows waits, see Copies."""
        now, new = self.store.seq, self.seq
        if now != new: self.store.flush(); self.seq = now; self.todo.extend(n for n, in self.store.rows(f"select seq from event where {'+' if new else ''}sid=? and seq>? and k='CALL'", self.w['id'], new))   # +: by the numbers, so that a long session is not gone through again for each new record
        while self.todo and not (end and time.time() > end):
            row = self.store.rows('select agent, body from event where seq=?', self.todo.popleft())   # one at a time: all commands of a long session are 50 MB
            if not row: continue   # it was written again meanwhile, and comes with its new number
            (a, b), = row; e = json.loads(b); at = e.get('cwd') or self.w['folder'] or '/'; text = e.get('detail') or ''
            if e.get('status') in (R.REJECTED, R.BLOCKED): continue
            if e.get('file'): f = os.path.normpath(os.path.join(at, e['file'])); self.told.setdefault(os.path.basename(f), set()).add((f, f))
            if e.get('tool') != 'Bash': continue
            if len(text) > CUT: text = (self.raw(self.w, a, e, 'ref') or {}).get('command') or text
            for t, p in paths_in(expand(text), at): self.told.setdefault(t.rsplit('/', 1)[-1], set()).add((t, p))
    def names(self, path): told = self.told.get(path.rsplit('/', 1)[-1]); return bool(told) and bool(means(told, path, os.path.exists))
def text_of(c):
    """The text of a command of a Project. A large project has thousands of them, and each is read a few times: they wait compressed."""
    return zlib.decompress(c['packed']).decode('utf-8', 'surrogatepass')
class Project:
    """The changes in all files of a project, each with who made it. app: gives the records. ask: asks the computer of a session for the texts of a file."""
    def __init__(self, store, works, texts, raw, since):
        self.store, self.works, self.texts, self.raw, self.since = store, {w['id']: w for w in works}, texts, raw, since; self.calls, self.exact, self.known, self.by_name = [], {}, {}, {}; self.done = {}; self.meant, self.sure_of, self.is_there, self.first = {}, {}, {}, {}; self.lines, self.pairs = Lines(), {}; self.reading, self.making = threading.Lock(), threading.Lock(); self.reading_only = {}; self.begin, self.partly = {}, set()   # known: path -> [its texts as `lines` keeps them, who made each step, the cloth, see fold()]. partly: files of which some lines have no known author
        self.links, self.bases = {}, {top_of(w['folder'] + '/x') or w['folder'] for w in works if w['folder']}   # links: a path that an agent used -> the file that it leads to, see real()
        self.shown = None; self.adds, self.places, self.trees_, self.branches = [], {}, {}, {}   # the working folders that agents made of a repository, and where a file outside of the project belongs
        self.touched = {}; self.by_hand, self.hand_names = set(), set(); self.seen, self.said, self.opened = set(), set(), set()   # the files that its tools and commands name, and those that an agent really read or wrote: only these may be shown when they lie outside of the project. by_hand: files that are no code by their name, and that an agent wrote itself
        for w in works:
            for a, n, _, b in store.through(w['id'], 't', since, "and k='CALL'"):
                e = json.loads(b); tool = e.get('tool')
                if e.get('status') in (R.REJECTED, R.BLOCKED): continue   # it never happened
                if e.get('file'): f = e['file'] if e['file'].startswith('/') else os.path.normpath(os.path.join(w['folder'] or '/', e['file'])); self.seen |= {f, self.real(f)}; self.opened |= {f, self.real(f)}
                if tool == 'Bash' and 'worktree' in (e.get('detail') or ''): self.trees(w, e)
                if tool == 'Bash':
                    self.said.update(p for t, p in paths_in(e.get('detail') or '', e.get('cwd') or w['folder']) if p and '.' in t)
                    for fs in used(e.get('detail') or '', e.get('cwd') or w['folder']): self.opened.update(fs)
                if tool in ('Edit', 'MultiEdit', 'Write', 'NotebookEdit') and e.get('file') and e.get('status') == R.OK: self.edit(w, a, e)
                elif tool == 'Bash': self.command(w, a, e)
        self.calls.sort(key=lambda c: c['t']); self.hand_names = {f.rsplit('/', 1)[-1] for f in self.by_hand}
        for c in self.calls:
            for name in {n.rstrip('.') for n in NAMES.findall(text_of(c))}:
                if _names_code(name) or name in self.hand_names: self.by_name.setdefault(name, []).append(c)
    def trees(self, w, e):
        text = expand(e['detail'])
        for m in ADDS.finditer(text):
            words = [x.strip('"\'') for x in m[2].split()]; at = e.get('cwd') or w['folder']; before = text[:m.start() + 1]; repo = resolve(m[1].split()[-1] if m[1].strip() else '.', at, before)
            branch = next((b for a, b in zip(words, words[1:]) if a in ('-b', '-B')), ''); free = [x for i, x in enumerate(words) if not x.startswith('-') and '>' not in x and not (i and words[i - 1] in ('-b', '-B'))]
            if not repo or not free: continue
            to = os.path.expanduser(free[0]); base = resolve(m[1].split()[-1] if m[1].strip() else '.', at, before); to = os.path.normpath(to if to.startswith('/') else os.path.join(base, to)); names = []
            shape = BLANK.sub(lambda v: names.append(v[0]) or (r'([^/]+)' if names.count(v[0]) == 1 else rf'\\{list(dict.fromkeys(names)).index(v[0]) + 2}'), re.escape(to))
            self.adds.append((re.compile(f'({shape})(?=/)'), names, repo, re.escape(branch or (free[1] if len(free) > 1 else ''))))
    def place(self, path):
        """(folder, repository, branch) of a file that an agent changed outside of the folders of its project. The folder can be gone: the work of agents is often merged and their working folder removed. None: it lies in no repository."""
        d = os.path.dirname(path)
        if d not in self.places: self.places[d] = self._place(d + '/')
        return self.places[d]
    def _place(self, d):
        root = top_of(d + 'x'); no = ('/', os.path.expanduser('~'), '/tmp')
        made = [self.tree(m[1], repo, re.sub(r'\\(.)', r'\1', functools.reduce(lambda b, x: b.replace(x[1], m[x[0] + 2]), enumerate(dict.fromkeys(names)), branch))) for rx, names, repo, branch in sorted(self.adds, key=lambda x: len(x[1])) if (m := rx.match(d)) and not os.path.isdir(m[1])]
        if made := [x for x in made if x]: return made[0]   # the same folder can have been made more than once
        if (m := OWN_TREE.match(d)) and not os.path.isdir(m[0]): return self.tree(m[0], m[1], 'worktree-' + m[2])
        return (root, root, 'HEAD') if root and root not in no and (not inside(root, '/tmp') or os.path.isfile(root + '/.git')) else None
    def tree(self, root, repo, branch):
        if (root, repo, branch) not in self.trees_: self.trees_[root, repo, branch] = self._tree(root, repo, branch)
        return self.trees_[root, repo, branch]
    def _tree(self, root, repo, branch):
        repo = top_of(repo + '/x')
        if not repo: return None
        if repo not in self.branches: self.branches[repo] = set((git(repo, 'for-each-ref', '--format=%(refname)', 'refs/heads') or b'').decode('utf-8', 'replace').split('\n'))
        known = re.fullmatch(r'[\w][\w./+-]*', branch or '') and 'refs/heads/' + branch in self.branches[repo]; return (root, repo, 'refs/heads/' + branch) if known else None   # without its branch it is not known which texts were its own
    def by(self, w, a, e): return dict(work=w['id'], agent=a, n=e['n'], t=e['t'], title=e.get('title') or '')
    def edit(self, w, a, e):
        r = self.raw(w, a, e, 'rref') or {}; u = r.get('toolUseResult'); u = u if isinstance(u, dict) else {}; f = u.get('filePath') or e['file']; f = self.real(f if f.startswith('/') else os.path.normpath(os.path.join(w['folder'] or '/', f)))
        if not self.hand(f): return
        i = None if u.get('oldString') is not None or u.get('content') is not None else self.raw(w, a, e, 'ref') or {}
        got = dict(old=u.get('oldString'), new=u.get('newString'), all=u.get('replaceAll'), content=u.get('content'), first=u.get('originalFile')) if i is None else dict(old=i.get('old_string'), new=i.get('new_string'), all=i.get('replace_all'), content=i.get('content'), first=None)
        for x in MADE.intersection(f.split('/')[1:-1]): written_in.add(f[:f.index('/' + x + '/') + len(x) + 1])
        self.exact.setdefault(f, []).append(dict(got, t=e.get('end') or e['t'], by=self.by(w, a, e)))
    def command(self, w, a, e):
        text = e.get('detail') or ''
        if len(text) > 1500 or '<<' in text: text = (self.raw(w, a, e, 'ref') or {}).get('command') or text   # the store holds only the beginning of a long command
        if not WRITES.search(text): return
        text = expand(text); text += patched(text, e.get('cwd') or w['folder']); c = dict(t=e['t'], end=e.get('end') or e['t'] + 600_000, packed=zlib.compress(text.encode('utf-8', 'surrogatepass'), 1), by=self.by(w, a, e), at=e.get('cwd') or w['folder']); self.calls.append(c)
        for f, body in written_whole(text, e.get('cwd') or w['folder']):
            f = self.real(f)
            if self.hand(f): self.exact.setdefault(f, []).append(dict(old=None, new=None, content=body, first=None, t=c['end'] if e.get('end') else e['t'], by=c['by']))

    def real(self, f):
        """The file that a link leads to, when it lies in the same folder of the project: git and the page know it by that name. Any other path stays as it is, and plain() decides about it."""
        if f not in self.links:
            top = max((t for t in self.bases if inside(f, t)), key=len, default=None); base = top and os.path.realpath(top); p = os.path.realpath(f)
            self.links[f] = top + p[len(base):] if top and inside(p, base) else f
        return self.links[f]
    def hand(self, f):
        """An agent wrote this file itself. May it be shown? A file of data or a text without an ending is remembered as one that is no code."""
        if not is_code(f) and may_show(f): self.by_hand.add(f)
        return is_code(f) or f in self.by_hand
    def shows(self, f): return is_code(f) or f in self.by_hand
    def ready(self, w, paths):
        """The files to show, with their histories. Two questions can come at the same moment, and a history that is merged twice grows without end."""
        with self.reading:
            if self.shown is None: self.learn(w, paths); self.shown = self.merged(paths); self.let_go()
            return self.shown
    def let_go(self):
        """All histories are read now, and what only the reading needs goes: the whole texts of the edits, the tables that find a line, and what was worked out for each name in each command."""
        self.lines.close(); self.reading_only.clear(); self.texts = None   # this function names the project itself, and Python lets go of such a ring only much later
        for xs in self.exact.values(): xs[:] = [dict(by=x['by']) for x in xs]
    def cloth(self, path, make=False):
        """All lines that a file ever had, see weave(). None when nobody asked for them with `make` before."""
        known = self.known.get(path)
        if make and known[2] is None: known[2] = fold(weave(known[0], self.between, self.lines.marks))
        return unfold(known[2], self.lines.all) if known and known[2] is not None else None
    def between(self, old, new):
        """The differing lines of two kept texts. They are compared once, also when many files have both."""
        if (old, new) not in self.pairs: self.pairs[old, new] = changes(Lines.marks(old), Lines.marks(new))
        return self.pairs[old, new]

    def learn(self, w, paths):
        """Reads the changes of all files. A file that was copied from another one begins with the text that it was copied from: only what was changed after that is work. When the other one was a try, or was moved, the lines keep those who wrote them there."""
        new = [p for p in paths if p not in self.known]
        for p in new: ts, who = self.history(w, p); self.known[p] = [[*map(self.lines.keep, ts)], who, None]
        if not new: return
        self.first.clear(); like = {}
        for p in self.known: like.setdefault(p.rsplit('/', 1)[-1], []).append(p)
        for p in sorted(new, key=self.age):
            if self.begin.get(p, (0, ''))[1] not in ('COPY', 'NOW') or not (found := self.origin(p, like[p.rsplit('/', 1)[-1]])): continue
            at, text, src, k = found; ts, who = self.history(w, p, (at, self.lines.text(text))); ts = [*map(self.lines.keep, ts)]
            if not TRY.search(p) and (TRY.search(src) or not self.there(src)): ts[:1] = self.known[src][0][:k + 1]; who[:0] = self.known[src][1][:k]
            self.known[p] = [ts, who, None]; self.partly.discard(p)
    def merged(self, paths):
        """The files to show. Agents work on a branch in a folder of its own, and the work is merged later: the same file then lies in several folders of one repository. It is shown once, where the work ended, and its lines keep those who wrote them on the branch. Work that was never merged stays a file of its own."""
        same, gone = {}, set()
        for p in paths:
            if len(self.known[p][0]) > 1 and (x := self.place(p)): same.setdefault((x[1], p[len(x[0]) + 1:]), []).append((x[0] == x[1], max([b['t'] for by, _ in self.known[p][1] for b in by], default=0), p))
        for group in same.values():
            group = [p for *_, p in sorted(group)]   # the main folder of the repository last
            for i, p in enumerate(group):
                texts = self.known[p][0]; new = [l for l in map(str.strip, set(self.lines.of(texts[-1])) - set(self.lines.of(texts[0]))) if len(l) > 5]
                for q in group[i + 1:]:
                    has = {l.strip() for l in self.lines.of(self.known[q][0][-1])}
                    if texts[-1] in self.known[q][0] or new and sum(l in has for l in new) >= .8 * len(new): self.adopt(p, q); gone.add(p); break
        return [p for p in paths if p not in gone]
    def adopt(self, p, q):
        """Where the history of q takes a text over from p, the steps in between and their authors come from p."""
        ts, who = self.known[p][:2]; out, by = self.known[q][0][:1], []; at = {t: i for i, t in enumerate(ts)}
        for text, w in zip(self.known[q][0][1:], self.known[q][1]):
            i, j = at.get(out[-1]), at.get(text)
            if j is not None and i is not None and i < j: out += ts[i + 1:j + 1]; by += who[i:j]; continue
            if j and not (w[0] and w[1]): b = [b for x, _ in who[:j] for b in x]; w = (b, len({(x['work'], x['agent']) for x in b}) == 1 and all(s for _, s in who[:j])) if b else w   # the file had changed there meanwhile
            out.append(text); by.append(w)
        self.known[q] = [out, by, None]
    def age(self, path):
        """When a file is seen first: its text, or a command that names it."""
        c = next((c for c in self.naming(path) if id(c) in self.sure_of[path]), None); return min(self.begin.get(path, (1 << 60,))[0], c['t'] if c else 1 << 60)
    def origin(self, path, like):
        """(when, text, path, number of the text): the text of another file with the same name that this one was copied from. Most of its lines are the same, and the other file was there before."""
        t, _, text = self.begin[path]; born = self.age(path); mine = {l.strip() for l in self.lines.of(text) if len(l.strip()) > 5}; best = None
        if len(mine) < 5: return None
        for p in like:
            if p == path or p not in self.begin or self.age(p) >= born: continue
            ts, who = self.known[p][:2]; at = self.age(p)
            for k, x in enumerate(ts):
                if k and who[k - 1][0]: at = max(at, min(b['t'] for b in who[k - 1][0]))
                if at > min(t, born): break   # it began as a copy of what the other one was then
                has = {l.strip() for l in self.lines.of(x) if len(l.strip()) > 5}; same = len(mine & has)
                if same >= .5 * len(mine) and same >= .5 * len(has) and (best is None or (same / len(mine | has), at) >= best[:2]): best = (same / len(mine | has), at, x, p, k)
        return best and best[1:]

    def history(self, w, path, base=None):
        """(texts, who): the texts of a file in order, and for each step between two of them who made it: a list, and whether that is certain. base: (when, text) of the file that it was copied from."""
        snaps = [dict(s) for s in self.texts(w, path, self.since)] + ([dict(t=base[0], text=base[1], how='BASE', by=None)] if base else [])
        for x in self.exact.get(path, []):   # an edit gives the text before and after it, or only what it replaced
            if x['first'] is not None and x['old'] is not None: snaps += [dict(t=x['t'] - 1, text=x['first'], how='EDIT', by=None), dict(t=x['t'], text=x['first'].replace(x['old'], x['new'], -1 if x['all'] else 1), how='EDIT', by=x['by'])]
            elif x['content'] is not None: snaps += ([dict(t=x['t'] - 1, text=x['first'], how='EDIT', by=None)] if x['first'] is not None else []) + [dict(t=x['t'], text=x['content'], how='EDIT', by=x['by'])]
            else: snaps.append(dict(t=x['t'], swap=(x['old'], x['new'], x['all']), how='SWAP', by=x['by']))
        if any(s['how'] == 'COPY' and MARK in s['text'] for s in snaps):   # a secret was taken out of a copy. The same is done with all other texts of the file, or it would look like a change
            for s in snaps: s.update({'text': clean(path, s['text'])} if 'text' in s else {'swap': (*(clean(path, x) for x in s['swap'][:2]), s['swap'][2])})
        made = [(s['t'], s['text']) for s in snaps if s['how'] == 'EDIT' and s['by']]   # a copy can be taken between the writing and the moment that the record holds. Then the edit says who wrote it
        snaps = [s for s in snaps if s['how'] not in ('COPY', 'NOW', 'HISTORY') or not any(t - 5000 <= s['t'] < t and s['text'] == x for t, x in made)]
        order = {'BASE': -1, 'COMMIT': 0, 'HISTORY': 1, 'EDIT': 2, 'SWAP': 2, 'COPY': 3, 'NOW': 4}; snaps.sort(key=lambda s: (s['t'], order[s['how']])); texts, who = [], []
        if snaps and not base and 'text' in snaps[0]: self.begin[path] = (snaps[0]['t'], snaps[0]['how'], self.lines.keep(snaps[0]['text']))
        def add(text, by, t):
            if texts and texts[-1] == text: return
            if texts and not by:
                near = [c for c in self.naming(path) if c['end'] >= last[0] - 1000 and c['t'] <= t + 1000][-200:]; parts = split(texts[-1], text, [dict(text=text_of(c)) for c in near], ops=self.between(self.lines.keep(texts[-1]), self.lines.keep(text))) if len({(c['by']['work'], c['by']['agent'], c['by']['t']) for c in near}) > 1 else None
                if parts:
                    for x, k in parts:
                        if x != texts[-1]: who.append(([near[k]['by']], True) if k is not None else (self.guess(path, last[0], t)[0], False)); texts.append(x)   # a line that no command holds is never certain
                    return
            if texts: who.append(by if by else self.guess(path, last[0], t))
            texts.append(text)
        last = [self.since]; wait = []
        for s in snaps:
            if 'swap' in s:   # only the replaced words are known. They can be put into the text that is known at that moment
                old, new, all_ = s['swap']; now = texts[-1] if texts else None
                if now is None: wait.append(s)
                elif old and old in now and not (new and old in new and new in now and s['t'] - last[0] < 5000): add(now.replace(old, new or '', -1 if all_ else 1), ([s['by']], True), s['t'])
                elif new and new in now and who and s['t'] - last[0] < 5000: who[-1] = ([s['by']], True)   # the copy was taken just before the record
                last[0] = s['t']; continue
            if not texts and wait:   # the edits before the first known text are taken back from it
                back = [s['text']]
                for x in reversed(wait):
                    old, new, all_ = x['swap']; t = back[0]
                    if new and new in t and old is not None: back.insert(0, t.replace(new, old, -1 if all_ else 1))
                    else: break
                known = wait[len(wait) - len(back) + 1:]
                for i, t in enumerate(back): add(t, ([known[i - 1]['by']], True) if i else None, s['t'])
                wait = []
            else: add(s['text'], ([s['by']], True) if s['by'] else None, s['t'])
            last[0] = s['t']
        if base or not texts: return texts, who
        if first := self.made(path, snaps): texts.insert(0, ''); who.insert(0, first)
        elif snaps[0]['how'] in ('COPY', 'NOW') and (calls := [c for c in self.naming(path) if c['t'] <= snaps[0]['t'] + 2000 and id(c) in self.sure_of[path]][-200:]):   # it was there before anybody looked. What the commands hold word for word is theirs, the rest is not known
            parts = split('', texts[0], [dict(text=text_of(c)) for c in calls], fill=False) or []; rest = [k for _, k in parts if k is not None]
            if rest and parts[0][1] is None and len(lines(parts[0][0])) > 5: self.partly.add(path)
            if rest and parts[0][1] is None: texts[:1] = [x for x, _ in parts]; who[:0] = [([calls[k]['by']], True) for k in rest]
            elif rest: texts[:1] = ['', *(x for x, _ in parts)]; who[:0] = [([calls[k]['by']], True) for k in rest]
        return texts, who
    def made(self, path, snaps):
        """The first known text can be the one with which the file began."""
        s = snaps[0]
        if s.get('absent') or s['how'] == 'COMMIT' and not s.get('commit'): return None
        if s['by'] and s['how'] == 'EDIT': return ([s['by']], True)
        c = [c for c in self.naming(path) if c['t'] <= s['t'] + 2000]; c = [x for x in c if id(x) in self.sure_of[path]] or c; return ([c[0]['by']], False) if c and s['t'] - c[0]['t'] < 600_000 and s['how'] != 'HISTORY' else None

    def naming(self, path):
        """The commands that can mean this file. A path in a command that leads to another place does not count."""
        if path in self.meant: return self.meant[path]
        base = path.rsplit('/', 1)[-1]; sure, maybe = [], []
        for c in self.by_name.get(base, []):
            if 'told' not in c: c['told'] = tuple((sys.intern(t), p and sys.intern(p)) for t, p in paths_in(text_of(c), c['at'], self.hand_names))   # the paths of a command are read once. Many commands name the same ones
            told = [(t, p) for t, p in c['told'] if t.endswith(base) and t.rsplit('/', 1)[-1] == base]
            how = means(told, path, self.there)
            if how: (sure if how == SURE else maybe).append(c)
        sure, maybe = [c for c in sure if not self.reads(c, base)], [c for c in maybe if not self.reads(c, base)]
        self.meant[path] = sorted(sure + maybe, key=lambda c: c['t']); self.sure_of[path] = {id(c) for c in sure} if sure else (); return self.meant[path]
    def reads(self, c, base, how='WHOLE'):
        """only_reads() for a command and the last part of a path, worked out once: many folders have a file of the same name. how: WHOLE, or BARE without the places where the command puts what it prints."""
        key = (id(c), how, base); known = self.reading_only.get(key)
        if known is None:
            text = text_of(c); known = self.reading_only[key] = only_reads(text if how == 'WHOLE' else INTO.sub(' ', text), base)
        return known
    def handled(self, path):
        """Did an agent read or write this file? Its tools say so, or a command that ran and that does more with the file than to name it, as `ls -l file > list` does."""
        if path not in self.touched: self.touched[path] = path in self.opened or any(id(c) in self.sure_of[path] and not self.reads(c, path.rsplit('/', 1)[-1], 'BARE') for c in self.naming(path))
        return self.touched[path]
    def there(self, path):
        if path not in self.is_there: self.is_there[path] = os.path.exists(path)
        return self.is_there[path]
    def guess(self, path, t1, t2):
        """Who changed a file between two moments: the commands that name it, or the only one that wrote anything just then. Returns (list, certain)."""
        there = lambda c: c['end'] >= t1 - 1000 and c['t'] <= t2 + 1000; named = [c for c in self.naming(path) if there(c)]
        at = [c for c in named if c['t'] - 1000 <= t2 <= c['end'] + 1000]
        if at and t2 - t1 < WATCHED_MS: named = at   # the file was watched all the time, so the change happened just then
        best = [c for c in named if id(c) in self.sure_of.get(path, ())]
        if best: named = best
        if named and t2 - max(c['end'] for c in named) > LATE_MS: return [], False   # the change was first seen days after the last command that names the file: somebody else can have made it
        elif path not in self.seen and path not in self.said: named = []   # only the end of its path fits: that alone is no record of this file
        if named: return [c['by'] for c in named[-6:]], len(named) == 1 or bool(named[0]['by']['agent']) and len({(c['by']['work'], c['by']['agent']) for c in named}) == 1   # the main agent works on many things, so one of its commands is not as good as another
        if path not in self.seen and path not in self.said: return [], False   # no record names it: it may be the work of the owner, and its text stays here
        just = [c for c in self.calls if there(c) and c['t'] - 1000 <= t2 <= c['end'] + 1000]; one = {(c['by']['work'], c['by']['agent']) for c in just}
        return ([just[-1]['by']], False) if len(one) == 1 else ([], False)

    # -- tasks -----------------------------------------------------------------------------------
    def files(self, copies, tops):
        """Every code file of the project that changed since it began."""
        out = set(self.exact) | {p for p, n in self.store.rows('select path, count(*) from copy group by path having max(t) >= ?', self.since) if n > 1 or self.naming(p)} if copies else set(self.exact)
        for top in tops: out |= copies.changed_in_git(top_of(top + '/x'), self.since) if copies else set()
        out_ = lambda f: OWN_TREE.match(f) or not any(inside(f, t) for t in tops); away = {f for f in self.exact if out_(f)}; known = self.seen | self.said; mine = away | {f for f in known if is_code(f) and out_(f) and self.handled(f)}; roots = {x for f in mine if (x := self.place(f))}   # work in other repositories: only the files that an agent read or wrote there
        if copies:   # git is asked about four branches at a time: a project with many working folders has a hundred of them. `commits` remembers the answers for the next line
            with concurrent.futures.ThreadPoolExecutor(4) as four: list(four.map(lambda x: copies.commits(x[0], self.since, x[1]), {x[1:] for x in roots}))
            away |= {f for root, repo, branch in roots for f in copies.changed_in_git(repo, self.since, root, branch) if f in mine or f in known and self.handled(f)}
        away = {f for f in away if self.shows(f) and (x := self.place(f)) and not closed(x[1] + f[len(x[0]):]) and plain(f, [x[0]]) and not any(n in SKIP or f not in self.exact and (n in MADE or n.startswith('.')) for n in f[len(x[0]) + 1:].split('/')[:-1])}
        return sorted(away | {f for f in out if self.shows(f) and not OWN_TREE.match(f) and any(inside(f, t) for t in tops) and plain(f, tops) and not any(x in SKIP or x.startswith('.') and f not in self.exact or x in MADE and f[:f.index('/' + x + '/') + len(x) + 1] not in written_in for x in f.split('/')[1:-1] if not any(('/' + x + '/') in t + '/' for t in tops))})

def claims(tasks, note, store):
    """What says that a change belongs to a task: its subagents, and the owner's requests in it. [dict(id, title, agents, spans)]"""
    asks, out = {}, []; lost = [x[:3] for x in (note or {}).get('nowhere', []) if len(x) >= 3]   # changes that fit no task
    def until(sid, n):
        if sid not in asks: asks[sid] = [(e['n'], e['t']) for e in store.events(sid, agent='', kinds=(R.ASK,)) if e.get('via') != 'AUTO']
        return next((t for m, t in asks[sid] if m > n), 1 << 60)
    named = {t['id']: t for t in (note or {}).get('tasks', [])}
    for t in tasks:
        refs = [note['ids'][i] for i in named[t['id']]['items'] if i in note['ids']] if t['id'] in named else []
        spans = [(r['work'], r['t'], until(r['work'], r['ask'])) for r in refs if r.get('ask') is not None] or [(w, 0, 1 << 60) for w in t['works'] if sum(w in x['works'] for x in tasks) == 1]
        placed = [(r.get('agent') or r['work'], *r['changes']) for i in (named[t['id']]['items'] if t['id'] in named else []) if (r := note['ids'].get(i)) and r.get('changes')]
        steps = [(s['start'], s['end'] or 1 << 60) for s in t['steps'] if s['start'] and s['st'] != 'NEXT']; both = [h for s in (named[t['id']]['steps'] if t['id'] in named else []) for i in s['helpers'] for h in (note['ids'].get(i) or {}).get('helpers', [])]; out.append(dict(lost=lost, id=t['id'], title=t['title'], agents=list(dict.fromkeys([*t['agents'], *both])), spans=spans, placed=placed, steps=steps))
    return out

def owners(by, claims_):
    """The tasks that one change belongs to. A subagent decides it alone, or the order that it got later. For the session itself it is the group of changes, which was sorted by its words, or the only task of the request that it worked on. Empty: not known."""
    if by['agent'] and (new := [c['id'] for c in claims_ if any(w == by['agent'] and a <= by['t'] <= b for w, a, b in c['placed'])]): return new   # it had finished and got a new order
    if by['agent'] or any(by['work'] in c['agents'] for c in claims_): return [c['id'] for c in claims_ if (by['agent'] or by['work']) in c['agents']]
    mine = [c for c in claims_ if any(w == by['work'] and a <= by['t'] <= b for w, a, b in c['placed'])]
    if mine: return [c['id'] for c in mine]
    if claims_ and any(w == by['work'] and a <= by['t'] <= b for w, a, b in claims_[0].get('lost', ())): return []   # it was looked at, and it fits no task
    mine = [c for c in claims_ if any(w == by['work'] and a <= by['t'] < b for w, a, b in c['spans'])]
    if len(mine) > 1: mine = [c for c in mine if any(a <= by['t'] <= b for a, b in c['steps'])] or mine
    return [c['id'] for c in mine] if len(mine) == 1 else []   # of two tasks that one request asked for, the time does not say which
def tasks_of(step, claims_):
    """The tasks of one step of a file: (who could have made it, whether that is certain). When it could be the work of three tasks or more, nobody knows."""
    by, sure = step
    if len(claims_) == 1: return [claims_[0]['id']]   # a project with one task has no other place for it
    each = [owners(b, claims_) for b in by]; ts = sorted({i for x in each for i in x}); return ts if sure or len(each) == 1 or all(each) and len(ts) == 1 else []   # several could have made it: only when all of them worked on the same task it is known

def asked_by(by, claim):
    """Had the owner asked for this task when this was done, in the session that did it?"""
    spans = claim['spans']; return not spans or any(w == by['work'] and by['t'] >= a - 60_000 for w, a, _ in spans)
def sorter(claims_):
    """tasks_of() for many single steps of a session. What one subagent did belongs to one place, unless it got a new order later, so it is worked out once for each."""
    known, again = {}, {w for c in claims_ for w, _, _ in c['placed']}
    def of(work, agent, t):
        if not agent or agent in again: return tasks_of(([dict(work=work, agent=agent, t=t)], True), claims_)
        if agent not in known: known[agent] = tasks_of(([dict(work=work, agent=agent, t=t)], True), claims_)
        return known[agent]
    return of

def tasks_at(path, step, claims_):
    """The tasks of one step of this file. The name of a document can say it better than the time."""
    return [c['id'] for c in claims_ if path in c.get('papers', ()) and any(asked_by(b, c) for b in step[0])] or tasks_of(step, claims_)

def kind(path, before, after):
    if MECHANICAL.search(path): return 'MECHANICAL'
    if not is_code(path): return 'DATA'
    squeeze = lambda ls: re.sub(r'[\s,;]+', '', ''.join(ls))
    return 'MECHANICAL' if before and after and squeeze(before) == squeeze(after) else 'CODE'

def runs(marks, mine):
    """[[first line, number of lines, step]] for the lines that belong to the steps in `mine`."""
    out = []
    for i, k in enumerate(marks):
        if k not in mine: continue
        if out and out[-1][2] == k and out[-1][0] + out[-1][1] == i: out[-1][1] += 1
        else: out.append([i, 1, k])
    return out

def copied(project, path, texts, who):
    """Is this file an unchanged copy of one that was there before?"""
    if not project.first:
        for p, (ts, by, _) in project.known.items():
            for k, t in enumerate(ts): at = min((b['t'] for b in by[k - 1][0]), default=0) if k else 0; project.first[t] = min(project.first.get(t, (1 << 60, '')), (at, p))
    return not texts[0] and len(texts) == 2 and project.first[texts[1]][1] != path and len(project.lines.text(texts[1])) > 200   # short files are often equal by chance
def replaced(project, paths, claims_, task):
    """[dict(path, work, n)]: the files in which this task surely wrote n lines, and of which nothing is left because of later changes."""
    out = []
    for path in paths:
        texts, who, _ = project.known.get(path) or ([], [], None); mine = {k for k, s in enumerate(who) if s[1] and task in tasks_at(path, s, claims_)}
        if not mine or len(texts) < 2 or not (cloth := project.cloth(path)): continue
        before, after, _, _, later = part_of(cloth, mine)
        if before == after and later: out.append(dict(path=path, work=next(b['work'] for k in mine for b in who[k][0]), n=later))
    return out

def outside(project, tops, claims_, task):
    """How many files the agents of this task wrote that lie in no folder of the project and in no repository, as a script in /tmp, or to which a link in the project leads. They are not in its list."""
    return sum((not plain(f, tops) if any(inside(f, t) for t in tops) else not project.place(f)) and any(task in owners(x['by'], claims_) for x in xs) for f, xs in project.exact.items())

def grown(project, path, claims_, task, side, first, last):
    """How one piece of a file came to be: [dict(k, by, sure, rows)], one entry for each step of this task that changed a line in it, the first one first. rows: [sign, text, line], where line is the place in the file as it was after that step, or before it for a line that went.
    The piece is given by its lines: in the file as it is now (side 'n'), or for a piece that was taken away in the file before the task (side 'o')."""
    _, who, _ = project.known.get(path) or ([], [], None); mine = {k for k, s in enumerate(who) if task in tasks_at(path, s, claims_)}; cloth = project.cloth(path) if mine else None
    if not mine or not cloth or first < 0 or last < first: return []
    dead = undone(cloth, mine) if side == 'o' else (); alive = [i for i, x in enumerate(cloth) if (x[2] is None if side == 'n' else x[1] not in mine and (x[2] is None or x[2] in mine and x[4] not in dead))]   # the lines of the file as the page has it, see part_of
    if last >= len(alive): return []
    a, b = alive[first], alive[last]
    if side == 'n':
        while a and cloth[a - 1][2] is not None and cloth[a - 1][4] == cloth[a][3]: a -= 1   # the lines that its first line replaced
    hide, out = reads_env(path), []
    for k in sorted({n for x in cloth[a:b + 1] for n in x[1:3] if n in mine}):
        was, now = ([i for i, x in enumerate(cloth) if x[1] < k + s and (x[2] is None or x[2] >= k + s)] for s in (0, 1)); at = [{i: (n, t) for n, (i, t) in enumerate(zip(l, redact('\n'.join(cloth[i][0] for i in l), hide).split('\n')))} for l in (was, now)]   # each version is cleaned as a whole: a secret can go over several lines
        rows = [['+' if i not in at[0] else '-' if i not in at[1] else ' ', *(at[1].get(i) or at[0][i])[::-1]] for i in range(a, b + 1) if i in at[0] or i in at[1]]
        if any(r[0] != ' ' and r[1].strip() for r in rows): out.append(dict(k=k, by=[b for b in who[k][0] if task in owners(b, claims_)] or who[k][0], sure=who[k][1], rows=rows))
    return out

def of_task(project, paths, place, claims_, task):
    """The code of one task: [dict(path, before, after, new, gone, came, went, by, sure, shared, later, kind)]. `place`: the session through which a file is read."""
    out = []
    for path in project.ready(place, paths):
        texts, who, _ = project.known[path]
        if len(texts) < 2: continue
        own = [tasks_at(path, s, claims_) for s in who]; mine = {k for k, o in enumerate(own) if task in o}
        if not mine: continue
        before, after, came, went, later = part_of(project.cloth(path, make=True), mine)
        if before == after: continue
        steps = [dict(k=k, by=[b for b in who[k][0] if task in owners(b, claims_)] or who[k][0], sure=who[k][1], also=[i for i in own[k] if i != task]) for k in sorted(mine)]; hide = reads_env(path)
        clean = lambda ls: redact('\n'.join(ls), hide)
        out.append(dict(path=path, before=clean(before), after=clean(after), new=not before, gone=not after, came=runs(came, mine), went=runs(went, mine), steps=steps, later=later, kind='MECHANICAL' if copied(project, path, texts, who) else kind(path, before, after)))
    return out
