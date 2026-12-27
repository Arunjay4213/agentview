"""Everything that a text on the page names can be opened: files, pictures, finished pages, links, commits, helpers.

What may be opened is decided here and nowhere else. A file is served only when the records of that work show it: an agent
read or wrote exactly this file, or named it in a command or a message and it lies inside the folder of the work.
Files that usually hold secrets are never served, and text is cleaned of the secrets that redact.py knows. On another machine the same code
answers, with the records of that machine.
"""
import collections
import functools
import hashlib
import html
import itertools
import json
import mimetypes
import os
import re
import threading
import time

from . import records as R
from .private import IGNORE, KEPT, SECRET, closed, left_out
from .redact import redact, reads_env
from .store import NotThere

EXT = 'md|markdown|txt|rst|log|html?|pdf|png|jpe?g|gif|webp|svg|py|pyi|js|mjs|cjs|jsx|tsx?|css|scss|json|jsonl|ya?ml|toml|ini|cfg|conf|sh|bash|rs|go|c|cc|cpp|cxx|h|hpp|hh|cu|cuh|java|kt|swift|rb|php|sql|csv|tsv|ipynb|lean|tex|bib|lock|diff|patch|service|plist|xml|vue|svelte|zig|lua|pl|r|jl|ex|exs|nix|tf|proto|graphql|cmake|mk|out|err|wasm|zip|gz'
PATH = rf'(?:~/|\.{{0,2}}/)?(?:(?:[\w@+]|(?<=/)-)[\w.@+-]*/|\.[\w-]+/)*[\w@+.-]*\w\.(?:{EXT}){KEPT}(?![\w/]|\.\w)|\b(?:Makefile|Dockerfile|Justfile|LICENSE)\b'
FOLDER = r'(?:~/|\.{0,2}/)?(?:(?:[\w@+]|(?<=/)-)[\w.@+-]*/)+(?![\w*<{$])'
TOKEN = re.compile(rf'(?P<url>https?://[^\s<>"\'`)\]]+[\w/#=&%-]|(?<![\w./:@-])github\.com/[\w.-]+/[\w./#-]*\w|(?<![\w.:/@-])(?:127\.0\.0\.1|localhost):\d{{2,5}}\b(?:/[^\s<>"\'`)\]]*[\w/#=&%-]|/)?)|(?P<number>(?:(?<![\w.-])(?P<repo>[\w.-]+/[\w.-]+))?#\d{{1,6}}\b)|(?P<commit>(?<![0-9a-f]-)(?!(?<=-)[0-9a-f]{{17}}\b)\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{{7,40}}\b(?!-[0-9a-f]{{4}}\b))|(?P<path>(?<![\w/.~-]){PATH})|(?P<folder>(?<![\w/.~:-]){FOLDER})')
LIKELY = re.compile(r'(?<!\S)(?:[^\s/.#]*[/.#]\S*|(?=\S*?[0-9a-f]{7})\S+|\S*?(?:Makefile|Dockerfile|Justfile|LICENSE|localhost:\d)\S*)')   # a word in which TOKEN can find something. Looking at these only is many times faster
def tokens(text): return (m for w in LIKELY.finditer(text) for m in TOKEN.finditer(text, w.start(), w.end()))
BARE = re.compile(r'(?<![\w/.~:@-])(?:~/(?:(?:\.?[\w@+]|(?<=/)-)[\w.@+-]*/)*|(?:\.{0,2}/)?(?:(?:\.?[\w@+]|(?<=/)-)[\w.@+-]*/)+)[\w@+-][\w.@+-]*(?![\w/*<{$(@+-]|\.\w)')   # src/page: a folder when there is one, otherwise only words
CD = re.compile(r'(?:^|[;&|\n]\s*)cd\s+["\']?([^\s;&|"\']+)')   # where a command goes first
HUB = re.compile(r'github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git\b|(?=[/\s"\'#)>,]|$))(?:/(pull|issues|commit)/([0-9a-f]+))?')
LISTED = re.compile(r'^([0-9a-f]{7,12}) (\S.+)$', re.M)   # git log --oneline, right after a commit
COMMITTED = re.compile(r'^\[[^\]\n]*?\b([0-9a-f]{7,12})\] (.+)$', re.M)
BRANCH = re.compile(r'\bgit\b[^\n;|&]*?\s(?:checkout\s(?:-\S+\s)*-[bB]|switch\s(?:-\S+\s)*(?:-c|-C|--create)|worktree\s+add\s(?:-\S+\s)*-[bB]|branch)\s+([\w][\w./-]*[\w])')
MAKES = re.compile(r'\bgit\b[^\n;|&]*?\s(?:commit|cherry-pick|revert)\b')   # what makes a commit
ON = re.compile(r'^On branch ([\w./-]*\w)$|^\[([\w./-]*\w)(?: \(root-commit\))? [0-9a-f]{7,12}\] ', re.M)
SENT = re.compile(r'(?:\bpush\b[^\n;|&]*?\sHEAD:(?:refs/heads/)?|\bgh\s+pr\b[^\n;|&]*?\s--head[ =])([\w./-]*\w)')   # git push URL HEAD:refs/heads/NAME, and gh pr create --head NAME
PUSHED = re.compile(r'github\.com/([\w.-]+/[\w.-]+)/pull/new/([\w./-]*\w)')   # what GitHub answers to the first push of a branch
REQUEST = re.compile(r'\b(?:[Pp]ull requests?|PRs?|[Ii]ssues?) (\d{1,6})\b((?:(?:,? and|,) \d{1,6}\b)*)'); HOST = re.compile(r'\bssh\s+(?:-\w\s+\S+=\S+\s+|-\w+\s+)*([a-zA-Z][\w-]{2,})(?=$|[\s\'"`);|&])'); SITE = re.compile(r'https://((?:[\w-]+\.)+[a-z]{2,})(?=/|$)'); NEXT = re.compile(r'(?:,? and|,) (\d{1,6})')
TEXT_MAX, FILE_MAX = 600_000, 25_000_000
PAPER = re.compile(r'\.(?:md|markdown|html?|pdf)$', re.I)   # texts and pictures are mostly made for a check; one that a sentence names is a link there
PICTURE = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg')
def holds_picture(e):
    """Did an agent open a picture in this step? Its record then holds the picture itself, and no text. Never SVG: it can hold a program."""
    return e.get('tool') == 'Read' and e.get('status') == R.OK and not e.get('out') and bool(e.get('rref')) and (e.get('file') or '').lower().endswith(PICTURE[:-1]) and not SECRET.search(e['file'])

class Index:
    """What the records of one work name, read from its events. Grows with them, also while another thread reads it: go through a list() of what it holds."""
    def __init__(self, store, sid, folder=''): self.lock = threading.Lock(); self.folder, self.writes, self.sites, self.hosts = folder, {}, set(), {'laptop'}; self.store, self.sid, self.seq, self.looked, self.touched, self.named, self.numbers, self.repos, self.commits, self.seen = store, sid, 0, None, {}, {}, {}, {}, {}, {}; self.tails, self.dirs, self.parts = set(), set(), set(); self.branches = {}; self.made, self.opened = {}, set(); self.mine, self.went = {}, {}; self.by_end, self.stems = {}, {}; self.pictures, self.merged = [], set()   # by_end: the names as the end of a path. pictures: the steps in which an agent opened one
    MERGED = re.compile(r'\bMerged? pull request (?:[\w.-]+/[\w.-]+)?(#\d+)')
    def read(self):
        self.store.flush(); old = self.seq
        for *_, seq, body in self.store.through(self.sid, 'seq', self.seq + 1): self.seq = seq; self.take(json.loads(body))
        return self.seq != old
    def end(self, kind, path):
        """Names are looked up by their last part, so that a session with thousands of them stays quick."""
        if kind == 'touched' and '/node_modules/' not in path:   # every folder above a file that an agent opened
            d = os.path.dirname(path)
            while d not in ('', '/') and d + '/' not in self.dirs: self.dirs.add(d + '/'); self.parts.add(os.path.basename(d)); d = os.path.dirname(d)
        k = (kind, path.rstrip('/').rsplit('/', 1)[-1]); had = self.by_end.setdefault(k, [])
        if path not in had: had.append(path)
        if kind == 'named' and (stem := k[1].rpartition('.')[0]) and re.fullmatch(r'[A-Z][A-Z0-9_-]{4,}', stem): self.stems.setdefault(stem, path)
    def ending(self, kind, tail): return [p for p in list(self.by_end.get((kind, tail.rstrip('/').rsplit('/', 1)[-1]), ())) if ('/' + p).endswith(tail)]
    def names(self, path):
        """Does a record name this file, with its whole path or the end of it?"""
        ps = path.strip('/').split('/'); return any('/'.join(ps[i:]) in self.tails for i in range(len(ps)))
    def never(self, ref):
        """The owner or a rule said no: what this step would have read or written was not opened by it."""
        same = lambda r: r and (r['n'], r['agent']) == (ref['n'], ref['agent'])
        for f, x in list(self.touched.items()):
            if not same(x['read']) and not same(x['wrote']): continue
            for k in x: x[k] = None if same(x[k]) else x[k]
            if f in self.writes: self.writes[f] = [r for r in self.writes[f] if not same(r)]
            if not self.writes.get(f): self.writes.pop(f, None)
            if not any(x.values()): self.touched.pop(f); self.mine.get(ref['agent'], {}).pop(f, None); self.by_end[('touched', f.rstrip('/').rsplit('/', 1)[-1])].remove(f)
    def take(self, e):
        ref = dict(n=e['n'], agent=e['agent'], t=e['t']); f = os.path.normpath(e['file']) if e.get('file') else None; st = e.get('status')
        if st in (R.REJECTED, R.BLOCKED): self.never(ref)
        if holds_picture(e): self.pictures.append(dict(ref, file=f, ref=e['rref']))
        if f and st not in (R.REJECTED, R.BLOCKED, R.RUNNING):   # a tool that still runs can wait for the owner's permission
            if f not in self.touched: self.end('touched', f)
            x = self.touched.setdefault(f, dict(read=None, wrote=None)); x['wrote' if 'add' in e else 'read'] = ref; self.mine.setdefault(e['agent'], {})[f] = e['t']
            if 'add' in e: self.writes.setdefault(f, []).append(ref)
        if e['k'] == R.CALL and e.get('tool') == 'Bash' and e.get('detail') and e.get('status') not in (R.REJECTED, R.BLOCKED):
            for what, fs in zip(('wrote', 'read'), used(e['detail'], e.get('cwd') or self.folder)):
                for f in fs if what == 'wrote' or st != R.RUNNING else ():   # a command in the background already writes its file
                    if f not in self.touched: self.end('touched', f)
                    self.touched.setdefault(f, dict(read=None, wrote=None))[what] = ref; self.mine.setdefault(e['agent'], {})[f] = e['t']
                    if what == 'wrote': self.writes.setdefault(f, []).append(ref)
        if e['k'] == R.THINK: return
        text = '\n'.join(t for t in (e.get('detail'), e.get('out'), e.get('text')) if t)
        if e['k'] == R.CALL and e.get('agent'):
            for m in CD.finditer(e.get('detail') or ''): self.went.setdefault(e['agent'], set()).add(os.path.normpath(os.path.join(e.get('cwd') or self.folder or '/', os.path.expanduser(m[1]) if not m[1].startswith('~') else (home_of(self.folder) or '~') + m[1][1:])))
        if e['k'] == R.CALL and 'pull request' in (e.get('out') or ''): self.merged.update(self.MERGED.findall(e['out']))
        if 'ssh' in text: self.hosts.update(h.lower() for h in HOST.findall(text))
        for m in HUB.finditer(text):
            self.repos[m[1]] = self.repos.get(m[1], 0) + 1
            if m[2] in ('pull', 'issues'): self.numbers['#' + m[3]] = f'https://github.com/{m[1]}/{m[2]}/{m[3]}'
        if e['k'] == R.CALL and ('git' in (e.get('detail') or '') or 'gh pr' in (e.get('detail') or '')):
            for h, what in COMMITTED.findall(e.get('out') or ''):
                self.commits[h] = dict(ref, what=what[:200])
                if MAKES.search(e['detail']) and st == R.OK: self.made[h] = dict(ref, end=e.get('end') or e['t'])
            if (m := re.search(r'\bgit\b[^\n;|&]*?\scommit\b', e['detail'])) and (m := LISTED.search(e.get('out') or '')): self.commits.setdefault(m[1], dict(ref, what=m[2][:200])); self.made.setdefault(m[1], dict(ref, end=e.get('end') or e['t'])) if st == R.OK else None   # a quiet commit, and the list after it begins with it
            for m in (*BRANCH.finditer(e.get('detail') or ''), *SENT.finditer(e.get('detail') or '')):
                if len(m[1]) > 5 and re.search(r'[-/_]', m[1]): self.branches.setdefault(m[1], dict(rec=dict(n=e['n'], agent=e['agent']), what='branch'))   # a plain word such as "develop" would match other things
            for m in ON.finditer(e.get('out') or ''):
                if len(n := m[1] or m[2]) > 5 and re.search(r'[-/_]', n): self.branches.setdefault(n, dict(rec=dict(n=e['n'], agent=e['agent']), what='branch'))   # made in a loop or by a program: git names it in its answer
            for m in PUSHED.finditer(e.get('out') or ''):
                if len(m[2]) > 5 and re.search(r'[-/_]', m[2]): self.branches[m[2]] = dict(rec=dict(n=e['n'], agent=e['agent']), what='branch', web=f'https://github.com/{m[1]}/tree/{m[2]}')   # opens here: on GitHub it is often deleted after the merge
        for m in tokens(text):
            if m['path'] and m[0] not in self.named: self.end('named', m[0])
            if m['path']: self.named[m[0]] = ref; self.tails.add(tail_of(m[0]))
            if m['url'] and (s := SITE.match(m[0])): self.sites.add(s[1])
            if m['commit']: self.seen.setdefault(m[0], ref)   # the first record that names it: where it was made or first read
            elif not m['url'] and not m['folder']: self.seen[m[0]] = ref   # the last record that names it

HERE = re.compile(r'<<-?\s*([\'"]?)(\w+)\1([^\n]*)\n.*?(?:^\s*\2[ \t]*$|\Z)', re.S | re.M)
SAVES = re.compile(r'''\bopen\(\s*(?:[rf]?(['"])([^'"\n]{1,300})\1|(\w+))\s*,\s*['"][wax]|(?:writeFileSync|appendFileSync)\(\s*(?:(['"])([^'"\n]{1,300})\4|(\w+))|\bPath\(\s*(['"])([^'"\n]{1,300})\7\s*\)\.write_''')
OUTPUT = {'curl', 'gcc', 'cc', 'g++', 'clang', 'clang++', 'nvcc', 'rustc', 'go', 'sort', 'pandoc', 'typst', 'tsc', 'esbuild', 'dot', 'jq'}   # for `rg` and `grep`, -o means something else
WORDS = re.compile(r'''(&>{1,2}|>&|>{1,2}\|?|<+|[();|&\n]+)|((?:[^\s'"\\();<>|&]|\\.|'[^']*'|"(?:[^"\\]|\\.)*")+)|(['"])''', re.S); QUOTES = re.compile(r'''['"\\]'''); QUOTED = re.compile(r'''\'([^']*)\'|"((?:[^"\\]|\\.)*)"|\\(.)''', re.S)
READS = re.compile(r'''\bopen\(\s*[rf]?(['"])([^'"\n]{1,300})\1\s*(?:\)|,\s*['"]r|,\s*encoding)|\bPath\(\s*(['"])([^'"\n]{1,300})\3\s*\)\.read_''')
READERS = {'cat', 'head', 'tail', 'less', 'bat', 'nl', 'wc', 'pdftotext', 'diff', 'source'}
def written(command, folder): return used(command, folder)[0]
def used(command, folder):
    """(written, read): the files that a command writes under a name of its own: `> file`, `tee file`, `-o file`, `cp a file`, `mv a file`, `sed -i file`, or a script in it that opens the file for writing, and those that it only reads: `cat file`, `cp file x`. Without a shell, so only plain names count."""
    if not folder or not re.search(r'>|\b(?:tee|cp|mv|install|sed|perl|open|\w+FileSync|write_\w+)\b|\s(?:-o|--output)\b|\b(?:cat|head|tail|less|bat|nl|wc|pdftotext|diff|source)\s', command): return [], []
    words = []
    for m in WORDS.finditer(HERE.sub(r'\3\n', command)):
        if m[3]: break   # the records cut long commands, also inside of a quoted text
        words.append(m[1] or (QUOTED.sub(lambda q: q[1] if q[1] is not None else re.sub(r'\\(.)', r'\1', q[2], flags=re.S) if q[2] is not None else q[3], m[2]) if QUOTES.search(m[2]) else m[2]))
    if any(SECRET.search(os.path.expanduser(w)) for w in words if '/' in w or '.' in w): return [], []   # what comes out of a command that reads secrets can hold them
    home, base, out, seen, part, moved = home_of(folder) or os.path.expanduser('~'), folder, [], [], [], []
    def full(name):
        if not name or re.search(r'[$*?{}`]', name) or name.startswith(('-', '/dev/')): return None
        name = home + name[1:] if name.startswith('~/') or name == '~' else name; return os.path.normpath(name if name.startswith('/') else os.path.join(base, name)) if base or name.startswith('/') else None
    def end():
        nonlocal base
        words_ = [w for w in part if not re.fullmatch(r'\w+=.*', w)]; part.clear()
        while words_ and words_[0] in ('nice', 'sudo', 'command', 'time', 'then', 'do', 'else'): words_.pop(0)
        if not words_: return
        name, args = words_[0].rsplit('/', 1)[-1], [w for w in words_[1:] if not w.startswith('-')]
        if name in READERS or name == 'sed': seen.extend(full(a) for a in args[name == 'sed':] if '/' in a or '.' in a)
        elif name in ('cp', 'mv') and len(args) > 1: seen.extend(map(full, args[:-1]))
        if name == 'cd': base = full(args[0]) if args else home; moved.append(base)
        elif name == 'tee': out.extend(map(full, args))
        elif name in ('sed', 'perl') and any(re.match(r'-\w*i|--in-place', w) for w in words_[1:]): out.extend(map(full, args[0 if any(re.match(r'-\w*e$', w) for w in words_) else 1:]))
        elif name in ('cp', 'mv', 'install') and len(args) > 1:
            to = full(args[-1]); many = len(args) > 2 or args[-1].endswith(('/', '.')) or to and os.path.isdir(to); out.extend([os.path.join(to, os.path.basename(a.rstrip('/'))) for a in args[:-1]] if to and many else [to])
        for a, b in zip(words_, words_[1:]):
            if a in ('-o', '--output') and name in OUTPUT: out.append(full(b))
    i = 0
    while i < len(words):
        w = words[i]
        if re.fullmatch(r'>{1,2}\|?|&>{1,2}', w) and i + 1 < len(words):
            if part and part[-1] in ('1', '2'): part.pop()
            out.append(full(words[i + 1])); i += 2; continue
        if re.fullmatch(r'[();|&\n<>]+', w): end() if '<' not in w and w != '>&' else None
        else: part.append(w)
        i += 1
    end(); places = {d for d in moved}
    for m in SAVES.finditer(command) if len(places) < 2 else ():   # with more than one `cd` it is not known where a script ran
        name = m[2] or m[5] or m[8]; var = m[3] or m[6]
        if var: got = re.search(rf'''\b{var}\s*=\s*[rf]?(['"])([^'"\n]{{1,300}})\1''', command); name = got and got[2]
        if name: out.append(full(name))
    if len(places) < 2: seen.extend(full(m[2] or m[4]) for m in READS.finditer(command))
    return tuple([p for p in dict.fromkeys(l) if p and len(p) < 400 and not SECRET.search(p)] for l in (out, seen))

def tail_in(p, folder): return (p[len(folder) + 1:] if folder and inside(p, folder) else p).split('/')[:-1]
def before(text, name, most=200):
    """The words right before each place where a text has this name. A plain search for the name comes first: one pattern for both would try every word of a long text."""
    i = text.find(name)
    while i >= 0 and most: yield text[max(0, i - 80):i]; i, most = text.find(name, i + 1), most - 1
ORDINARY = set('check test tests build data source notes docs text page report reports file files work main final code raw run runs script scripts server client bench tools the and'.split())   # these words stand before a name without meaning the folder of that name
OWNER = re.compile(r"(?<![\w./-])([\w.-]{3,}?)(?:'s)? [`*]*$"); FOLDER = re.compile(r'(?<![\w./-])([\w.-]{3,}) `?$'); COPY = re.compile(r"(?<![\w-])([\w-]+)(?:'s|(?: copy of| has an? (?:older|newer|other|different))(?: the)?) $")   # "the Shop README", "distro README.md", "server has an older CLAUDE.md"
def since_gone(p):
    """(the folder that was removed, the path of the file in it), or None when its folder is still there."""
    d, root = os.path.dirname(p), None
    while d not in ('', '/') and not os.path.isdir(d): d, root = os.path.dirname(d), d
    return (root, p[len(root) + 1:]) if root else None
def main_repo(repos, text):
    """Whose number "#226" is: the only repository that the text names, or the one that most of the records name. None when that is not clear."""
    all_ = dict(repos); said = [r for r in all_ if r.rpartition('/')[2] in text and re.search(rf"(?<![\w-]){re.escape(r.rpartition('/')[2])}(?![\w-])", text)]
    if len(said) == 1: return said[0]
    most = max(all_, key=all_.get, default=None); return most if most and all_[most] > .6 * sum(all_.values()) else None
def real_root(name): return name[0] != '/' or not name.startswith('/dev/') and os.path.isdir('/' + name.split('/')[1])   # /usr/lib/x is a place, /message_delta/message_stop is not, and nobody wants to read /dev/null
def plain(s): return re.sub(r'[-_]+', '-', s.lower())
def tail_of(name): return re.sub(r'^(?:~|\.{0,2})/(?:\.{0,2}/)*', '', name)

class Things:
    def __init__(self, store, work_of, ask_other=lambda work, path, **q: None):
        """work_of: id -> picture. ask_other: the same question to the machine of the work."""
        self.store, self.work_of, self.ask_other = store, work_of, ask_other; self.indexes, self.there, self.lock, self.made = {}, {}, threading.Lock(), {}; self.below, self.told, self.offered = {}, {}, {}   # offered: work -> the paths to which Agentview itself made a link. told: the texts of a made page and its files, which name what else may be read
        self.heads, self.roots, self.logs = {}, {}, {}; self.beside = {}   # folder -> the working copies in it

    def forget(self):
        for x in (self.indexes, self.there, self.made, self.below, self.told, self.offered, self.heads, self.roots, self.logs, self.beside): x.clear()
    def index(self, sid):
        with self.lock:
            if sid not in self.indexes:
                while len(self.indexes) > 40:   # the oldest ones go. One that the picture needs comes to the end instead: it would be read again at once
                    old = next(iter(self.indexes)); x = self.indexes.pop(old)
                    if self.shown(old): self.indexes[old] = x; break
                self.indexes[sid] = Index(self.store, sid, (self.work_of(sid) or {}).get('folder') or '')
            x = self.indexes[sid]
        with x.lock:   # each session has its own: a large one that is read for the first time holds up no other one
            if x.looked != self.store.seq: now = self.store.seq; x.read(); x.looked = now   # only when something was stored since then: one page asks for hundreds of names
            new = [h for h in list(x.made) if h not in x.opened]; x.opened.update(new)   # before the lock goes, so that this happens once
        if new: self.committed(sid, x, new)
        return x
    def shown(self, sid):
        try: return bool(self.work_of(sid))
        except KeyError: return False   # also NotThere
    def ready(self, sid):
        """Were the names of this session read before? Then only what is new since then has to be read."""
        x = self.indexes.get(sid); return bool(x and x.looked is not None)
    def committed(self, sid, x, new):
        """An agent often writes files with a program, in a working copy that is removed after the merge, and commits them. So the files of a commit that an agent of this work made count as written by it, where they lie now. The output of a command can name any commit, also one of somebody else: so it counts only when git says that it was made while that command ran."""
        from .code import git   # code.py uses this file too
        w = self.work_of(sid) or {}
        if not w.get('local', True) or not w.get('folder'): return
        for top in self.tops(w):
            log = lambda form, which, *more: (git(top, 'log', '--no-walk=unsorted', '--ignore-missing', *more, f'--format={form}', *which, '--') or b'').decode('utf-8', 'replace'); own = {}
            for h, ct in (l.split(' ') for l in log('%H %ct', new[-2000:]).split('\n') if l):   # first which commits count, then the files of these only: a file name in a foreign commit can look like the head of another one
                if r := next((r for n in new if h.startswith(n) and (r := x.made[n])['t'] - 2000 <= int(ct) * 1000 <= r['end'] + 2000), None): own[h] = dict(n=r['n'], agent=r['agent'], t=r['t'])
            for part in (log('%x01%H', own, '--no-renames', '--name-only', '-z') if own else '').split('\x01')[1:]:
                h, _, rest = part.partition('\0'); ref = own.get(h.strip()); names = [n for n in rest.removeprefix('\n').split('\0') if n]   # a name can hold a line break, so only \0 ends it
                if not ref or len(names) > 500: continue   # a whole foreign project that was put into the repository
                for p in (top + '/' + n for n in names):
                    if closed(p) or os.path.islink(p) or not os.path.isfile(p) or any(os.path.isfile(o) for o in x.ending('touched', p[len(top):])): continue   # only what no agent opened in any working copy: this fills gaps and moves no name
                    with x.lock:
                        if p in x.touched: continue
                        x.end('touched', p); x.touched[p] = dict(read=None, wrote=ref); x.mine.setdefault(ref['agent'], {}).setdefault(p, ref['t'])

    # -- which file a name means ---------------------------------------------
    def candidates(self, w, name, told=False):
        """Full paths that this name can mean, the most likely first. Only paths that the records allow. told: the name comes from a text of the work and not from the browser."""
        x = self.index(w['id']); home = home_of(w['folder']); name = home + name[1:] if name.startswith('~/') and home else name; out = []
        if name in x.touched: out.append(name)
        tail = '/' + re.sub(r'^(\.{0,2}/)+', '', name) if not name.startswith('/') else None
        if tail: out += sorted((f for f in x.ending('touched', tail) if f.endswith(tail)), key=lambda f: -max(((x.touched[f][k] or {}).get('t', 0) + 1e12 * (k == 'wrote' and bool(x.touched[f][k]))) for k in ('read', 'wrote')))
        if w['folder']:   # named in a command or a message: only inside the folder of the work
            full = os.path.normpath(name if name.startswith('/') else os.path.join(w['folder'], name))
            top, _, rest = name.partition('/')
            if rest and top == os.path.basename(w['folder']) and not os.path.exists(full): full = os.path.join(w['folder'], os.path.normpath(rest))   # "shop/page.py", said about the folder shop
            if inside(full, w['folder']) and (told or full in self.offered.get(w['id'], ()) or x.names(full)): out.append(full)
            if tail: out += [p for p in (os.path.normpath(n if n.startswith('/') else os.path.join(w['folder'], n)) for n in x.ending('named', tail)) if inside(p, w['folder'])][:8]
        shut = closed if w.get('local', True) else SECRET.search; out = [p for p in dict.fromkeys(out) if not shut(p)][:160]   # a project with many working folders has a README in each of them
        if w['folder'] and w.get('local', True) and '/' not in name and (told or name in x.tails):
            made = self.by_name(w['folder'], name); new = [p for p in made if os.stat(p).st_mtime * 1000 >= (w.get('start') or 0)] if any(os.path.exists(p) for p in out) else made; wrote = any(os.path.exists(p) and (x.touched.get(p) or {}).get('wrote') for p in out); out = list(dict.fromkeys(out + made if wrote else new + out + made))   # no edit tool wrote a file of this name: a newer one that a command made comes before an old one that was only read
        return out
    def own_files(self, x, name, agent):
        """The files of this name that this agent itself read or wrote, the last one first."""
        mine = x.mine.get(agent, {}) if agent is not None else {}; tail = '/' + tail_of(name)
        return sorted((f for f in x.ending('touched', tail) if f in mine and f.endswith(tail) and not closed(f)), key=lambda f: -mine[f])[:20]
    def at_top(self, w, paths, mine):
        """The one that lies directly in a repository or in the folder of the work: first where this agent worked."""
        below = lambda p: sum(f.startswith(os.path.dirname(p) + '/') for f in mine); own = lambda p: os.path.dirname(p) != w['folder']
        return min((p for p in paths if not own(p) or os.path.exists(os.path.dirname(p) + '/.git')), key=lambda p: (not below(p), own(p), -below(p)), default=None)
    def meant(self, w, name, paths, texts, every=(), agent=None):
        """Several files have this name: [the one that is meant, the others, whether that is sure].
        In the text of a subagent the file with which it worked itself comes first, then the one whose folder its texts name. In a text of the orchestrator the file whose folder stands beside the name in most places comes first, then the one directly in its own folder.
        A subagent often works in a folder that is removed later: then the same file of the repository is meant, and without one its own page, which shows what was written."""
        x = self.index(w['id']); own = x.touched; mine = x.mine.get(agent, {}) if agent is not None else {}; common = {plain(y) for y in (w['folder'] or '').split('/')} | {'home', 'users', 'agents', 'projects', 'work', 'play'}; spots = []; all_ = plain('\n'.join(texts)) if agent else ''
        for t in texts:
            i = t.find(name)
            while i >= 0 and len(spots) < 200:
                a, b = t.rfind('\n', 0, i) + 1, t.find('\n', i)
                if t[i - 1:i] != '/': m = OWNER.search(t[max(a, i - 80):i]); spots.append((plain(t[max(a, i - 120):i + 80 if b < 0 else min(b, i + 80)]), plain(m[1]) if m else ''))
                i = t.find(name, i + 1)
        title = re.fullmatch(r'[A-Z][A-Z0-9_-]+(\.\w+)?', name)   # README, STATUS.md: when nothing else is said, the one at the top
        top = lambda p: 0 if os.path.dirname(p) == w['folder'] else 1 if os.path.exists(os.path.dirname(p) + '/.git') else 2
        gone = sorted((g for g in (since_gone(p) for p in every if p in mine and p not in paths) if g), key=lambda g: g[1].count('/'))
        if any(p in mine for p in paths): gone = [g for g in gone if title and '/' not in g[1] and not any(p in mine and top(p) < 2 for p in paths)]   # the writer worked on it in a folder that is not there any more: (that folder, the path in it)
        if 2 * sum(o == 'root' for _, o in spots) > len(spots):   # "the root README.md"
            gone = [g for g in gone if '/' not in g[1]]
            if p := self.at_top(w, paths, mine): return [p, *(o for o in paths if o != p), True]
        twin = next((p for _, rel in gone for p in sorted((p for p in paths if p.endswith('/' + rel) and os.path.exists(p[:-len(rel)] + '.git')), key=lambda p: (not os.path.isdir(p[:-len(rel)] + '.git'), top(p)))), None)
        if twin: return [twin, *(p for p in paths if p != twin), True]
        words = {p: {plain(y) for y in tail_in(p, w['folder']) if len(y) > 2} - common for p in paths}; alike = set.intersection(*words.values()) if len(paths) > 1 else set()
        beside = lambda y, near: re.search(rf'(?<![a-z0-9]){re.escape(y)}(?![a-z0-9])', near) is not None   # "in designs/two the file BRIEF.md"
        owns = lambda o, p: o == 'root' and top(p) < 2 or len(o) > 2 and any(y == o or len(o) > 5 and y.startswith(o.rstrip('s')) or len(o) > 3 and o not in ORDINARY and o in re.split('[-_ ]', y) for y in words[p])   # "the Shop README", "apple-pie README" in apple_pie_2026-01-02
        many = lambda hits: 2 * sum(hits) > len(spots)
        dirs = [d.split('/') for d in {os.path.dirname(f) for f in list(mine)[-400:]} | x.went.get(agent, set())] if agent else []
        def close(p):
            a = os.path.dirname(p).split('/'); return max((sum(1 for _ in itertools.takewhile(lambda ab: ab[0] == ab[1], zip(a, b))) for b in dirs), default=0)
        count = collections.Counter(y for m in re.findall(r'[a-z0-9.~-]*(?:/[a-z0-9.-]+)+|[a-z0-9.]+(?:-[a-z0-9.]+)+', all_) for y in m.split('/')) if agent else {}   # parts of paths, and names such as build-new-oven
        went = [d + '/' for d in x.went.get(agent, ()) if not inside(w['folder'] or '/', d)] if agent else []; is_mine = {p: p in mine or any(p.startswith(d) for d in went) for p in paths}; level = lambda p: (0 if p in mine else 1 if is_mine[p] else 2) if not p.startswith(('/tmp/', '/var/tmp/')) else 1.5   # a copy in a folder for trying things out is rarely what a report means
        def said(p):   # "checks/check_numbers.py" in the order: how many folders before the name stand in the texts too
            ys = p.split('/'); n = 0
            while n + 2 < len(ys) and re.search(rf'(?<![\w.-]){re.escape("/".join(ys[-n - 2:]))}(?![\w-])', whole): n += 1
            return n
        whole = '\n'.join(texts) if agent else ''; told = {p: said(p) for p in paths} if agent else {}; most_told = max(told.values(), default=0)
        rank = {}
        for p in paths:
            owned = many(owns(o, p) for _, o in spots); named = sum(any(beside(y, near) for y in words[p] - alike) for near, _ in spots); most = named if 2 * named > len(spots) else 0; first = (0 if owned else 1,)
            rank[p] = (first[0], 0 if told[p] == most_told else 1, level(p), p.count('/') if title and is_mine[p] else 0, -sum(min(count.get(y, 0), 5) for y in words[p] - alike), -most, -close(p), 0 if inside(p, w['folder'] or '/') else 1, top(p)) if agent else (*first, -most, 0 if top(p) == 0 else 1, 0 if p in mine else 1, -named, 0 if title or (own.get(p) or {}).get('wrote') else 1, top(p) if title else 2)
        order = sorted(paths, key=lambda p: rank[p])
        if agent and len(order) > 1:   # the same file in another working copy of the repository, whose name the texts use more often: "wt/build-new-oven"
            from .code import top_of
            z = top_of(order[0]) or ''; uses = lambda y: len(re.findall(rf'(?<![\w-]){re.escape(os.path.basename(y))}(?![\w-])', whole))
            if z and order[0].startswith(z + '/'):
                same = [(uses(y), p) for p in order[1:] if (y := top_of(p)) and y != z and '-' in os.path.basename(y) and p[len(y):] == order[0][len(z):]]
                if same and max(same)[0] > uses(z): best = max(same)[1]; return [best, *(p for p in order if p != best), True]
        best = order[0]; sure = (lambda p: rank[p][:6]) if agent else (lambda p: rank[p]); clear = len(paths) == 1 or sure(best) < sure(order[1]) and not (agent and best.startswith(('/tmp/', '/var/tmp/')) and not all(p.startswith(('/tmp/', '/var/tmp/')) for p in paths))   # when only the nearness of the folders decides, it is a guess
        if not is_mine.get(best, best in mine) and rank[best][0] and not most_told and not (rank[best][5] if agent else rank[best][1]) and top(best) == 2:   # nothing speaks for it
            if gone: return [gone[0][0] + '/' + gone[0][1], True]
            if not agent and w.get('local', True) and (title or not any((own.get(p) or {}).get('wrote') for p in paths)):   # a file that is still there and was made in this work comes before one in a removed folder. Not so for a README: there are many, and they have nothing in common
                newer = itertools.takewhile(lambda p: p != paths[0], every); lost = next((p for p in newer if (own.get(p) or {}).get('wrote') and not p.startswith(('/tmp/', '/var/tmp/')) and not os.path.isdir(os.path.dirname(p))), None)
                if lost: return [lost, True]
        return [*order, clear and (rank[best][0] == 0 or most_told or best in mine or top(best) < 2 or bool(rank[best][4] or rank[best][5] if agent else rank[best][1]))]
    def copies(self, top):
        """The working copies that lie beside this one."""
        d = os.path.dirname(top); old = self.beside.get(d)
        if not old or time.time() - old[0] > 300:
            try: found = [e.path for e in os.scandir(d) if e.is_dir() and os.path.exists(e.path + '/.git')][:200]
            except OSError: found = []
            old = self.beside[d] = (time.time(), found)
        return old[1]
    def elsewhere(self, x, name, text, paths):
        """"nixpkgs CONTRIBUTING.md": the word before the name is a folder of this work, and none of the files that are still there lies in one of that name. Then those are other files. The web address of the right one when the same text has it, an empty dict when not, None when nothing speaks against these files."""
        for m in filter(None, map(FOLDER.search, before(text, name))):
            part = f'/{m[1]}/'
            if any(part in p + '/' for p in paths) or m[1] not in x.parts or m[1].lower() in ORDINARY: continue
            url = next((u[0] for u in re.finditer(r'https?://[^\s<>"\'`)\]#]+', text) if part in u[0] and u[0].endswith('/' + name)), None)
            return dict(url=url) if url else {}
    def last_in(self, x, folder):
        """The last record of a file that an agent read or wrote in this folder."""
        return max((r for f, v in list(x.touched.items()) if f.startswith(folder) for r in v.values() if r), key=lambda r: r['t'], default=None)
    def by_name(self, folder, name):
        """Files with this name anywhere below the folder of the work, the newest first: a report often names only the file and not its place."""
        old = self.below.get(folder)
        if not old or time.time() - old[0] > 60:
            names, todo, n = {}, [folder], 0
            while todo and n < 20_000:
                try: es = list(os.scandir(d := todo.pop()))
                except OSError: continue
                if left_out(d, any(e.name == IGNORE for e in es)): continue
                for e in es:
                    n += 1
                    if e.is_symlink() or e.name.startswith('.') or e.name in ('node_modules', '__pycache__', 'target', 'site-packages'): continue
                    if e.is_dir(): todo.insert(0, e.path)   # the near ones first
                    else: names.setdefault(e.name, []).append(e.path)
            old = self.below[folder] = (time.time(), names)
        def age(p):
            try: return -os.stat(p).st_mtime
            except OSError: return 0
        return sorted((p for p in old[1].get(name, []) if not closed(p)), key=age)[:120]

    def folders(self, w, name):
        """The folder that a name means: inside the folder of the work, or one from which its agents opened files. Of such a folder only those files are shown."""
        if not w['folder']: return []
        home = home_of(w['folder']); name = home + name[1:] if name.startswith('~/') and home else name
        p = os.path.normpath(name if name.startswith('/') else os.path.join(w['folder'], name)); return [p + '/'] if p != '/' and (inside(p, w['folder']) or p + '/' in self.index(w['id']).dirs) and not SECRET.search(p) and not (closed if w.get('local', True) else SECRET.search)(p + '/') else []
    def may(self, w, path, told=False): return self.folders(w, path) if path.endswith('/') else self.candidates(w, path, told)

    def exists(self, w, paths):
        """Which of these files are there now."""
        there = self.times(w, paths); return [p for p in paths if p in there]
    def times(self, w, paths):
        """{path: when it was written last} of these files, as far as they are there now. Asked on the machine of the work, and remembered for half a minute."""
        now = time.time(); key = lambda p: (w['machine'], p); ask = [p for p in paths if (x := self.there.get(key(p))) is None or now - x[1] > (30 if x[0] or not w.get('local', True) else 3)]   # a file that is missing can be written at any moment
        if ask:
            found = self.times_here(w, ask) if w.get('local', True) else (self.ask_other(w, '/exists', paths=ask) or {}).get('found')
            for p in ask if found is not None else (): self.there[key(p)] = (found.get(p), now)   # a machine that does not answer changes nothing of what is known
            if len(self.there) > 20_000: self.there.clear()
        return {p: t for p in paths if (t := self.there.get(key(p), (None,))[0])}
    def times_here(self, w, paths):
        out = {}
        for p in paths:
            try:
                if r := self.real(w, p): out[p] = max(1, int(os.stat(r).st_mtime * 1000))
            except OSError: pass   # it went away in this moment
        return out

    def real(self, w, path):
        """The path to read, or None when it is not there or may not be served. A link must not lead out of what is allowed."""
        if path.endswith('/'):
            p = os.path.realpath(path); ok = self.folders(w, path) and os.path.isdir(p) and not closed(p + '/')
            return p if ok and (inside(p, os.path.realpath(w['folder'])) or p == path.rstrip('/') and path in self.index(w['id']).dirs) else None
        try: p = os.path.realpath(path); ok = os.path.isfile(p) and os.path.getsize(p) <= FILE_MAX
        except (OSError, ValueError): return None
        if not ok or closed(p) or closed(path) or path != os.path.normpath(path): return None
        x = self.index(w['id']); return p if inside(p, os.path.realpath(w['folder'] or '/nowhere')) or path in x.touched and (p in (path, '/private' + path) or p in x.touched) else None   # a file that an agent opened can have become a link to another one

    def documents(self, w):
        """{path: [the records that wrote it]} of the texts for people, pages and PDFs of a work. Scratch files are left out."""
        if not w.get('local', True) and (d := self.ask_other(w, '/documents')): return d
        return {f: refs for f, refs in list(self.index(w['id']).writes.items()) if PAPER.search(f) and not f.startswith(('/tmp/', '/var/tmp/')) and '/.claude/' not in f and not re.search(r'scratch[^/]*/', f)}

    # -- links for the texts of the page -------------------------------------
    def links(self, w, texts, agent=None, beside=''):
        """agent: whose texts these are ('' for the orchestrator), because a name means the file with which its writer worked. {word in the text: where it leads}. Every name of a file, number or commit gets one, at least to the record that names it. The machine of the work knows more, because it also sees its files. When it does not answer, the copied records tell what they can."""
        texts = [t for t in texts if t]
        if not texts: return {}
        if w.get('local', True) or not (there := self.ask_other(w, '/links', texts=texts, agent=agent, beside=beside)): return self.links_here(w, texts, agent=agent, beside=beside)
        return there['links']
    def links_here(self, w, texts, told=True, agent=None, beside=''):
        """told: the texts come from this program itself. Another computer can send any text, so there a name counts only when a record of this work names it too."""
        names, base = {}, {}
        for t in texts:
            cd = CD.search(t or '')
            for m in tokens(t or ''):
                names.setdefault(m[0].rstrip('.'), m)
                if cd and w['folder'] and m[0][0] not in '/~': base.setdefault(m[0].rstrip('.'), os.path.normpath(os.path.join(w['folder'], cd[1], m[0].rstrip('.'))) + ('/' if m['folder'] else ''))
        x = self.index(w['id']); out = {}; text = '\n'.join(t or '' for t in texts)
        for stem, n in list(x.stems.items()):   # NOTES-1 for the file NOTES-1.md
            if stem in text and stem not in names and (ps := list(dict.fromkeys(self.own_files(x, os.path.basename(n), agent) + self.candidates(w, os.path.basename(n), told)))) and (p := self.exists(w, ps)): out[stem] = dict(path=(m := self.meant(w, stem, p, texts, ps, agent))[0], page=False, **({} if m[-1] else {'guess': True}))
        for n, to in list(x.branches.items()):
            if n in text and n not in names and re.search(rf'(?<![\w./-]){re.escape(n)}(?![\w/-]|\.\w)', text): out[n] = dict(to, commit=n) if 'rec' in to else to   # it opens as its newest commit, or at the record that made it when it is gone
        whose = functools.cache(lambda: main_repo(x.repos, text))   # once for the whole page: it can hold hundreds of numbers
        for m in REQUEST.finditer(text):
            for name, n in [(m[0][:len(m[0]) - len(m[2])], m[1]), *((k[0].strip(), k[1]) for k in NEXT.finditer(m[2]))]:   # "issues 58, 59 and 60" are three
                if '#' + n in x.numbers: out[name] = dict(url=x.numbers['#' + n])
                elif '#' + m[1] in x.numbers: out[name] = dict(url=re.sub(r'/(?:pull|issues)/\d+$', f'/issues/{n}', x.numbers['#' + m[1]]))   # the same repository. GitHub leads from there to a pull request too
                elif repo := whose(): out[name] = dict(url=f'https://github.com/{repo}/issues/{n}')
        for n in list(x.sites):   # example.dev: a web page when the records hold its address
            if n in text and n not in names and re.search(rf'(?<![\w./@-]){re.escape(n)}(?![\w/-]|\.\w)', text): out[n] = dict(url='https://' + n)
            if f'{n} branch' in text: out[f'{n} branch'] = dict(none=True)   # not the site. Without an address there is nothing to open
            if (b := f'{n} branch') in text and len(to := {b['web'] for b in list(x.branches.values()) if f'/{n}/tree/' in b.get('web', '')}) == 1: out[b] = dict(url=to.pop())   # the branch of the repository with this name, not the site
        bare = [n for n in dict.fromkeys(m[0].rstrip('.') for t in texts for m in BARE.finditer(t or '')) if n not in names and n not in out][:400]; at = {n: self.folders(w, n + '/')[:1] for n in bare}
        found = set(self.exists(w, [p for ps in at.values() for p in ps])); out.update({n: dict(path=ps[0], page=False) for n, ps in at.items() if ps and ps[0] in found})
        for n, ps in at.items():
            if ps and n not in out and ps[0] in x.dirs and (r := self.last_in(x, ps[0])): out[n] = dict(rec=dict(n=r['n'], agent=r['agent']), gone=ps[0])   # it is gone: the last record of a file in it
        for n in bare:   # a folder of another repository, named by its end, or a place on this computer that does not open here: then the record that names it
            if n in out: continue
            if n[0] not in '/~.' and len(n) > 3 and len(ds := self.exists(w, sorted(d for d in x.dirs if d.endswith(f'/{n}/'))[:40])) == 1: out[n] = dict(path=ds[0], page=False)
            elif n[0] in '/~' and n.count('/') > 1 and real_root(n): out[n] = dict(find=True, gone=n)
            elif n[0] not in '/~' and self.lies(w, n) and (told or self.last(w, n)): out[n] = dict(find=True, gone=n)
        for m in re.finditer(r'\b[Dd]ecision (\d{1,5})\b', text):   # an entry of the file of decisions, when that file really has it
            if m[0] not in out and (p := next((p for p in self.log(w) if int(m[1]) in self.entries(p)), None)): out[m[0]] = dict(path=p, page=False, entry=int(m[1]))
        ends = {}   # `home-2-plus`: a folder without a slash, when only one has this name
        for d in list(x.dirs) if '`' in text else (): ends.setdefault(d.rstrip('/').rpartition('/')[2], []).append(d)
        for n in dict.fromkeys(re.findall(r'`([\w.-]*[A-Za-z][-_][\w-]+)`', text)):
            if n not in out and n not in names and len(ds := self.exists(w, ends.get(n, [])[:40])) == 1: out[n] = dict(path=ds[0], page=False)
        for n in self.refs(w):   # git knows more branches than the records say they made, and one that is here opens here: on GitHub it can be deleted by now
            if n in text and (n not in out or 'url' in out[n]) and re.search(rf'(?<![\w./-]){re.escape(n)}(?![\w/-]|\.\w)', text): out[n] = dict(find=True, what='branch', commit=n)
        if not names: return out
        near = [os.path.dirname(home + n[1:] if n.startswith('~/') and (home := home_of(w['folder'])) else n) for n, m in names.items() if m['path'] and n[0] in '/~']   # "~/a/b.tex and c.pdf": c.pdf lies beside b.tex
        files = {n: (self.may(w, base[n], told) if n in base else []) + (self.own_files(x, n, agent) if m['path'] else []) + self.may(w, n, told) + ([p for d in list(x.dirs) if d.endswith('/' + n.rpartition('/')[0] + '/') for p in self.may(w, d + n.rpartition('/')[2], told)][:8] if told and m['path'] and '/' in n and n[0] not in '/~.' else []) for n, m in names.items() if m['path'] or m['folder']}   # after "cd X", X/name comes first
        for n, ps in files.items() if beside else ():   # what lies beside the document that names it comes first
            if names[n]['path'] and n[0] not in '/~': files[n] = list(dict.fromkeys(self.may(w, os.path.normpath(os.path.join(beside, n)), told) + ps))
        if agent and w.get('local', True):   # a working copy beside a known one, named in the texts
            from .code import top_of
            for n, ps in files.items():
                if '/' in n: continue
                more = []
                for p in ps[:12]:
                    z = top_of(p)
                    if z and z != w['folder']: more += [q for y in self.copies(z) if y != z and '-' in os.path.basename(y) and os.path.basename(y) in text and (q := y + p[len(z):]) not in ps]
                files[n] = list(dict.fromkeys(ps + more))
        if agent and w.get('local', True) and (went := [d for d in x.went.get(agent, ()) if inside(d, w['folder']) and d != w['folder']]):
            from .code import top_of
            tops = [y for y in dict.fromkeys(top_of(d + '/x') for d in went if os.path.isdir(d)) if y and y != w['folder']][:6]
            for n, ps in files.items():
                if tops and '/' not in n: files[n] = list(dict.fromkeys(ps + [y + p[len(z):] for p in ps[:30] if (z := top_of(p)) for y in tops if y != z]))
        offered = self.offered.setdefault(w['id'], set())
        if len(offered) > 20_000: offered.clear()
        offered.update(p for ps in files.values() for p in ps if not p.endswith('/')); there = set(self.exists(w, list(dict.fromkeys(p for ps in files.values() for p in ps)))) if files else set()
        for n, m in names.items():
            ref = x.seen.get(n); to = None
            if m['url'] and re.search(re.escape(n) + r'/?<(?!br\b)[\w -]+>', text): continue   # https://host/packages/<name>: a pattern and no address
            if m['url']: out[n] = dict(url=n if '://' in n else ('https://' if n.startswith('github.com/') else 'http://') + n)
            elif m['number']:
                repo = m['repo'] if m['repo'] and '/' in m['repo'] else None; num = '#' + n.rpartition('#')[2]
                if repo: out[n] = dict(url=f'https://github.com/{repo}/issues/{num[1:]}')
                elif num in x.numbers: out[n] = dict(url=x.numbers[num])
                elif repo := whose(): out[n] = dict(url=f'https://github.com/{repo}/issues/{num[1:]}')   # GitHub leads from there to a pull request too
                elif ref: out[n] = dict(rec=dict(n=ref['n'], agent=ref['agent']), what='number')
            elif m['commit']:
                c = next((c for h, c in list(x.commits.items()) if h.startswith(n) or n.startswith(h)), None)
                if not c and (re.fullmatch(r'\d+[acd]\d+', n) and re.search(rf'^{n}$', text, re.M) or w['id'].rpartition('.')[2].startswith(n)): continue   # a line of `diff`, or the session itself
                if c or ref: out[n] = dict(rec=dict(n=(c or ref)['n'], agent=(c or ref)['agent']), what='commit', commit=n)
            else:
                near_ = os.path.normpath(os.path.join(beside, n)) if beside and n[0] not in '/~' else None   # beside: the folder of the file that holds these texts. A name in it means first of all what lies there
                if near_ and (near_ in files[n] and near_ in there or m['folder'] and near_ + '/' in x.dirs): out[n] = dict(path=near_ + '/' * bool(m['folder']), page=near_.lower().endswith(('.html', '.htm'))); continue
                if m['folder']:
                    if p := next((p for p in files[n] if p in there), None): out[n] = dict(path=p, page=False)
                    elif n[0] not in '/~.' and len(to := {u.rstrip('/') + '/' for u, k in names.items() if k['url'] and (u.rstrip('/') + '/').endswith('/' + n)}) == 1: out[n] = dict(url=to.pop())   # "the page is at shop/apples/", and its address stands in the same text
                    elif len(n) > 3 and n[0] not in '/~.' and (l := self.lies(w, './' + n).get('lies')) and l + '/' in x.dirs: out[n] = dict(path=l + '/', page=False)   # many folders are called tests/: the one of the repository of most of the work
                    elif len(n) > 3 and n[0] not in '/~.' and len(ds := [d for d in self.exists(w, sorted(d for d in x.dirs if d.endswith('/' + n))[:40])]) == 1: out[n] = dict(path=ds[0], page=False) if not (lies := self.lies(w, n).get('lies')) or lies + '/' == ds[0] else dict(find=True, gone=n)   # a folder of another repository, named by its end. Only when there is one, and not when the repository of most of the work has such a folder itself, in which no agent opened a file
                    elif (p := next(iter(files[n]), None)) and p in x.dirs and (r := self.last_in(x, p)): out[n] = dict(rec=dict(n=r['n'], agent=r['agent']), gone=p)
                    continue
                here = list(dict.fromkeys(p for p in files[n] if p in there))
                if '/' not in n and here:   # "server has an older CLAUDE.md" is not the file of that name in this folder. The words together lead to the record, the name alone still to the file
                    for y in filter(None, map(COPY.search, before(text, n))):
                        if y[1].lower() in x.hosts and ref: out[y[0] + n] = dict(rec=dict(n=ref['n'], agent=ref['agent']), copy=y[1])
                if '/' not in n and here and not any(p in x.mine.get(agent, ()) for p in here) and (to := self.elsewhere(x, n, text, here)) is not None:
                    if to: out[n] = to; continue
                    here = []
                if '/' not in n and f'root {n}' in text and (p := self.at_top(w, here, x.mine.get(agent, ()))): out[f'root {n}'] = dict(path=p, page=False)   # the words together are a name of their own: in the same text the name alone can be another file
                for m9 in re.finditer(rf'(?<![\w-])([A-Za-z]{{6,}}) {re.escape(n)}(?!\w)', text) if '/' not in n and len(here) > 1 else ():   # "the proposed CLAUDE.md" is the one in the folder proposals/, whatever the name alone means
                    if len(hits := [p for p in here if any(y[:6].lower() == m9[1][:6].lower() for y in tail_in(p, w['folder']))]) == 1: out[m9[0]] = dict(path=hits[0], page=False)
                sure = True
                if '/' not in n and here: (*here, sure) = self.meant(w, n, here, texts, files[n], agent)
                if unread := '/' not in n and not any(p in x.mine.get(agent, ()) for p in here) and w.get('local', True) and not any(d + '/' + n in here for d in near) and any(os.path.isfile(d + '/' + n) for d in near): here = []   # it is meant, and no agent opened it. Another file of that name would be the wrong one
                p = next(iter(here), None) or not unread and to is None and next((p for p in files[n] if (x.touched.get(p) or {}).get('wrote')), None)
                if p: out[n] = dict(path=p, page=p.lower().endswith(('.html', '.htm')) and p in there, **({} if sure else {'guess': True}))
            if n not in out and m['path'] and (y := next((x.touched[p] for p in files[n] if p in x.touched), None)): ref = y['read'] or y['wrote'] or ref   # the file is gone: the record in which an agent read it still shows its text
            if n not in out and ref and not re.search(r'\b(?:NN|XX+|N)\b', n): out[n] = dict(rec=dict(n=ref['n'], agent=ref['agent']), **(dict(gone=n) if m['path'] else {}))   # src/NN.md is a pattern and not a file
        for n, m in names.items():   # what is left is named with its path and does not open: the record that names it. Not looked for on the disk, so it tells nobody what is there
            if n not in out and (m['folder'] and ('/' in n.strip('/~.') or len(n) > 3 and n[0] not in '/~.' and self.lies(w, './' + n) and (told or self.last(w, n))) or m['path'] and n[0] in '/~') and real_root(n) and f'${n}' not in text and not re.search(r'\b(?:NN|XX+|N)\b', n): out[n] = dict(find=True, gone=n)
        return out

    def last(self, w, words):
        """[(n, agent)] of the last record that holds these words."""
        return self.store.rows("select n, agent from event where sid=? and instr(body, ?) order by seq desc limit 1", w['id'], json.dumps(words, ensure_ascii=False)[1:-1]) if len(words) > 3 else None
    def where(self, w, name):
        """The owner pressed a name that does not open here: dict(rec=the last record that holds it, lies=its path when it is on this computer). A question can bring any word, so what no record names stays unknown. Only asked for at a press, because it looks through all records."""
        if not w.get('local', True): return self.ask_other(w, '/where', name=name)
        last = lambda s: self.last(w, s)
        if r := last(name): return dict(rec=dict(n=r[0][0], agent=r[0][1]), **self.lies(w, name))
        up = name.rstrip('/')   # long orders are kept shortened, so the name can stand in the part that is not kept: then its folder. Where the file lies is not told, because no kept record names it
        while '/' in up.lstrip('/~.'):
            up = os.path.dirname(up)
            if r := last(up): return dict(rec=dict(n=r[0][0], agent=r[0][1]), folder=up)
        raise NotThere(name)
    def log(self, w):
        """The files of decisions with which the agents of this work worked, those in its own folder first, the ones nearest to it before others, then the newest."""
        x = self.index(w['id']); at = lambda p: max((r['t'] for r in ((x.touched[p] or {}).get('wrote'), (x.touched[p] or {}).get('read')) if r), default=0)
        return self.exists(w, sorted((p for p in x.ending('touched', '/DECISIONS.md') if p.endswith('/DECISIONS.md') and p in x.touched), key=lambda p: (not inside(p, w['folder'] or '/nowhere'), p.count('/'), -at(p)))[:40])[:8]
    def entries(self, path):
        """The numbers of the entries of such a file. Read again only when it was written."""
        try:
            t = os.stat(path).st_mtime
            if self.logs.get(path, (0,))[0] != t:
                with open(path, errors='replace') as f: self.logs[path] = (t, {int(n) for n in re.findall(r'(?mi)^(?:#+ *)?(?:\*\*)?(?:decision *)?#?(\d{1,5})(?:[.):]|\*\*| -)', f.read(TEXT_MAX))})
            return self.logs[path][1]
        except OSError: return set()
    def tops(self, w):
        """The repositories in which this work read or wrote files: that of its own folder first, then those with the most files."""
        from .code import top_of   # code.py uses this file too
        old = self.roots.get(w['id'])
        if old and time.time() - old[0] < 5: return old[1]
        self.roots[w['id']] = (time.time(), out := list(itertools.islice(dict.fromkeys(t for d in [w['folder'], *(d for d, _ in collections.Counter(os.path.dirname(p) for p in list(self.index(w['id']).touched)).most_common())] if d and os.path.isdir(d) and (t := top_of(d + '/x'))), 12))); return out
    def lies(self, w, name):
        """Where a file is that a record names and that does not open here: {lies: its path}, or nothing when it is not on this computer."""
        home = home_of(w['folder'] or ''); name = home + name[1:] if name.startswith('~/') and home else name
        p = next((p for p in ([name] if name[0] == '/' else [os.path.normpath(os.path.join(d, name)) for d in [w['folder'] or '/', *self.tops(w)]] if '/' in name else []) if os.path.exists(p) and not closed(p) and not left_out(p)), None); return dict(lies=p) if p else {}
    def refs(self, w):
        """The branches of the repositories of this work that lie on this computer."""
        from .code import git
        old = self.heads.get(w['id'])
        if not old or time.time() - old[0] > 60:
            out = {n for top in self.tops(w) for n in (git(top, 'for-each-ref', '--format=%(refname:lstrip=2)', '--count=3000', 'refs/heads') or b'').decode('utf-8', 'replace').split('\n') if len(n) > 5 and re.search(r'[-/_]', n)}
            old = self.heads[w['id']] = (time.time(), out)
        return old[1]

    # -- opening ---------------------------------------------------------------
    def open(self, w, path, near=''):
        """One file for the reader beside the page. The machine of the work answers for its files. When it is silent, the copied records still say who wrote the file."""
        if not w.get('local', True) and (d := self.ask_other(w, '/file', path=path, near=near[:2000])):
            if d['kind'] == 'UNKNOWN': raise NotThere(path)
            return d
        if not path.startswith('/'): path = next(iter(self.exists(w, self.may(w, path))), path)   # only a name, from a text that is older than the file
        if not self.may(w, path): raise NotThere(path)
        if not w.get('local', True):
            from .remote import away   # it imports this module
            d = dict(kind='AWAY', why=f'{away(w)}, so this file cannot be read.')
        else: d = self.read(w, path, near)
        x = self.index(w['id']).touched.get(path) or {}; r = x.get('wrote'); d.update(path=path, name=path.rstrip('/').rsplit('/', 1)[-1], wrote=r, read=x.get('read'))
        if r: d['edits'] = [dict(n=n, agent=a, t=e['t'], add=e.get('add', 0), rem=e.get('rem', 0)) for a, n, b in self.store.rows("select agent, n, body from event where sid=? and k='CALL' and body like '%\"add\":%' and instr(body, ?) order by t desc limit 30", w['id'], json.dumps(path, ensure_ascii=False)) for e in [json.loads(b)] if e.get('file') and os.path.normpath(e['file']) == path]
        if r and r['agent']: d['by'] = next((h['title'] for h in w['helpers'] if h['id'] == r['agent']), None)
        if not path.endswith('/'): d['others'] = [dict(path=p, page=p.lower().endswith(('.html', '.htm'))) for p in sorted(self.exists(w, [p for p in self.candidates(w, d['name'], True) if p != path and p.endswith('/' + d['name'])]), key=lambda p: os.path.dirname(p) != w['folder'])][:6]   # "the root README.md" is always among them
        return d

    def read(self, w, path, near=''):
        p = self.real(w, path); what = 'folder' if path.endswith('/') else 'file'
        try: os.stat(path); there = True
        except PermissionError: return dict(kind='GONE', why=f'Your user may not read this {what}.')   # a folder above it is closed
        except (OSError, ValueError): there = False
        if not p: return dict(kind='GONE', why=f'This {what} is not there any more.' if not there else f'This file has more than {FILE_MAX // 1_000_000} MB, too much for this page.' if os.path.isfile(path) and os.path.getsize(path) > FILE_MAX else 'This may not be shown: it can hold secrets, or it leads to a place that no agent of this session opened.')
        try: return self.listing(w, path, p) if path.endswith('/') else self.reading(path, p, near)
        except PermissionError: return dict(kind='GONE', why=f'Your user may not read this {what}.')
    def reading(self, path, p, near):
        low, st = p.lower(), os.stat(p); d = dict(size=st.st_size, t=int(st.st_mtime * 1000))
        if low.endswith(PICTURE): return dict(d, kind='PICTURE')
        if low.endswith('.pdf'): return dict(d, kind='PDF')
        with open(p, 'rb') as f: raw = f.read(TEXT_MAX + 1)
        if b'\0' in raw[:8000]: return dict(d, kind='BINARY', why='This file is not text and not a picture.')
        text = redact(raw[:TEXT_MAX].decode('utf-8', 'replace'), reads_env(p)); kind = 'MARKDOWN' if low.endswith(('.md', '.markdown')) else 'PAGE' if low.endswith(('.html', '.htm')) else 'TEXT'
        return dict(d, kind=kind, text=text, cut=len(raw) > TEXT_MAX, line=place(text, near) if near and kind != 'PAGE' else 0)

    def listing(self, w, path, p):
        """What lies in a folder, and its README when it has one."""
        out, hidden, odd, x, away = [], [], [], self.index(w['id']), not inside(path.rstrip('/'), w['folder'])
        def is_dir(e):
            try: return e.is_dir()
            except OSError: return False   # a link that leads to itself
        for e in sorted(os.scandir(p), key=lambda e: (not is_dir(e), e.name.lower())):
            full = path + e.name + ('/' if is_dir(e) else ''); name = os.fsencode(e.name).decode('utf-8', 'replace')
            if name != e.name: odd.append(name.replace('\ufffd', '?')); continue   # its name is no text, so no page and no record can name the file
            if away and full not in (x.dirs if is_dir(e) else x.touched): hidden.append(e.name); continue   # outside of the folder of the work, even the names are not shown
            if e.name.startswith('.') or e.name in ('node_modules', '__pycache__') or not self.real(w, full): continue
            if not self.may(w, full): hidden.append(e.name); continue   # in no record
            out.append(dict(name=e.name, path=full, size=None if is_dir(e) else e.stat().st_size, page=e.name.lower().endswith(('.html', '.htm'))))
        me = next((x for x in out if x['name'].lower() == 'readme.md'), None); more = self.read(w, me['path']) if me else {}
        return dict(kind='FOLDER', items=out[:300], hidden=len(hidden), left=[] if away else hidden[:12], odd=[] if away else odd[:12], text=more.get('text', ''), line=0)   # it opens at its top, where the files are

    def picture(self, w, path):
        """The bytes of a picture or a PDF."""
        if not path.lower().endswith(PICTURE + ('.pdf',)): raise NotThere(path)
        if not w.get('local', True): return self.ask_other(w, '/picture', path=path), kind_of(path)
        if not self.candidates(w, path): raise NotThere(path)
        p = self.real(w, path)
        if not p: raise NotThere(path)
        with open(p, 'rb') as f: return f.read(), kind_of(path)

    # -- finished pages ---------------------------------------------------------
    def commit(self, w, name):
        """One commit that the records of this work name: its message and how much it changed in each file. Never the changed lines. None when no repository of the work has it."""
        if not w.get('local', True): return self.ask_other(w, '/commit', name=name)
        from .code import git   # code.py uses this file too
        x = self.index(w['id'])
        branch = 'rec' in x.branches.get(name, ()) or name in self.refs(w) and bool(self.where(w, name))
        if not branch and (not re.fullmatch(r'[0-9a-f]{7,40}', name) or name not in x.seen and not any(h.startswith(name) or name.startswith(h) for h in list(x.commits))): raise NotThere(name)
        for top in self.tops(w):
            if not (got := git(top, 'show', '--no-renames', '--numstat', '--format=%H%x02%at%x02%B%x02', ('refs/heads/' + name if branch else name) + '^{commit}', '--')): continue
            h, at, text, rest = (got.decode('utf-8', 'replace').split('\x02') + ['', '', ''])[:4]; text = redact(re.sub(r'(?mi)^(?:Co-authored-by|Signed-off-by):.*\n?', '', text).strip()); files = [l for l in (l.split('\t', 2) for l in rest.strip().split('\n') if l.count('\t') == 2) if not left_out(os.path.dirname(top + '/' + l[2]))]
            begins = (git(top, 'rev-parse', '--is-shallow-repository') or b'').strip() == b'true' and not (git(top, 'log', '-1', '--format=%P', h.strip(), '--') or b'').strip()   # a copy without the older commits: git counts every file as new in the first one that it has
            return dict(begins=begins, id=h[:9 if branch else len(name)], branch=name if branch else None, t=int(at) * 1000, title=text.split('\n')[0], text='\n'.join(text.split('\n')[1:]).strip()[:6000], n=len(files), files=[dict(name=redact(f), path=redact(top + '/' + f), add=int(a) if a.isdigit() else None, rem=int(b) if b.isdigit() else None) for a, b, f in files[:200]])
        return None
    def page(self, w, path):
        """A page that an agent made opens in its own tab, cut off from Agentview. Returns the number of its place."""
        if not path.lower().endswith(('.html', '.htm')) or not (self.exists(w, [path]) or self.candidates(w, path)): raise NotThere(path)
        k = hashlib.sha256(f"{w['id']} {path} {os.getpid()}".encode()).hexdigest()[:24]; self.made[k] = (w['id'], path, set()); return k
    def part(self, key, rel):
        """The page itself (rel is empty), or a file next to it that one of its own files names."""
        sid, path, texts = self.made[key]; w = self.work_of(sid); target = path if not rel else os.path.normpath(os.path.join(os.path.dirname(path), rel))
        if rel and (not inside(target, os.path.dirname(path)) or not any(rel.rsplit('/', 1)[-1] in t for t in texts) or SECRET.search(target)): raise NotThere(rel)
        body = self.ask_other(w, '/part', path=path, rel=rel) if not w.get('local', True) else self.part_here(w, path, rel)
        if body is None: raise NotThere(rel)
        kind = kind_of(target)
        if kind.startswith('text/') or 'javascript' in kind or 'json' in kind:
            body = redact(body.decode('utf-8', 'replace'), sure=True); texts.add(body)
            if kind == 'text/html': body = as_text(body) if TEMPLATE.search(body) and '<script' not in body else with_memory(body)
            body = body.encode()
        return body, kind
    def part_here(self, w, path, rel):
        """A page that an agent made, or a file below its folder that the page or one of its files names."""
        page = self.real(w, path) if path.lower().endswith(('.html', '.htm')) and self.candidates(w, path) else None
        if not page: return None
        if len(self.told) > 60: self.told.clear()
        told = self.told.setdefault((w['id'], path), {}); p = os.path.realpath(os.path.normpath(os.path.join(os.path.dirname(page), rel))) if rel else page
        if rel and '' not in told: self.part_here(w, path, '')
        if rel and not any(os.path.basename(rel) in t for t in told.values()) or not inside(p, os.path.dirname(page)) or closed(p) or not os.path.isfile(p) or os.path.getsize(p) > FILE_MAX: return None
        with open(p, 'rb') as f: b = f.read()
        kind = kind_of(p)
        if not (kind.startswith('image/') and 'svg' not in kind or kind.startswith(('font/', 'audio/', 'video/')) or kind in ('application/wasm', 'application/pdf') or b'\0' in b[:8000]): b = redact(b.decode('utf-8', 'replace'), sure=True).encode(); told[rel] = b.decode()
        return b

    # -- on the other machine ----------------------------------------------------
    def answer(self, path, q):
        """The questions of the owner's machine. Returns JSON or bytes."""
        w = self.work_of(q['id'])
        if path == '/exists': return dict(found=self.times_here(w, [p for p in map(str, q['paths'][:5000]) if self.may(w, p)]))
        if path == '/documents': return self.documents(w)
        if path == '/commit': return self.commit(w, str(q['name']))
        if path == '/where': return self.where(w, str(q['name'])[:500])
        if path == '/links': return dict(links=self.links_here(w, [str(t) for t in q['texts']], told=False, agent=None if q.get('agent') is None else str(q['agent']), beside=str(q.get('beside') or '')))
        if path == '/file':
            try: return self.open(w, str(q['path']), str(q.get('near', '')))
            except KeyError: return dict(kind='UNKNOWN')   # no record of this work allows it
        if not self.may(w, q['path']): raise NotThere(q['path'])
        if path == '/picture': return self.picture(w, q['path'])[0]
        if path == '/part':
            b = self.part_here(w, q['path'], q.get('rel', ''))
            if b is not None: return b
        raise NotThere(path)

def inside(p, folder): return bool(folder) and (p + '/').startswith(folder.rstrip('/') + '/')
def home_of(folder):
    m = re.match(r'(/home/[^/]+|/Users/[^/]+|/root)(?:/|$)', folder or ''); return m[1] if m else None
def kind_of(path): return {'.js': 'text/javascript', '.mjs': 'text/javascript', '.wasm': 'application/wasm', '.woff2': 'font/woff2'}.get(os.path.splitext(path)[1].lower()) or mimetypes.guess_type(path)[0] or 'application/octet-stream'

WORD = re.compile(r'[A-Za-z][\w-]{3,}')
def entry_line(text, n):
    """The line of a numbered entry, such as "228. We keep the key" or "## Decision 228". None when there is none."""
    m = re.search(rf'(?mi)^(?:#+ *)?(?:\*\*)?(?:decision *)?#?0*{int(n)}(?:[.):]|\*\*| -)', text); return text.count('\n', 0, m.start()) if m else None
def place(text, near):
    """The line where the reader should start: the heading or paragraph that shares the most rare words with the text that led here."""
    if m := re.fullmatch(r'entry (\d{1,5})', near): return entry_line(text, m[1]) or 0
    lines = text.split('\n'); want = {w.lower()[:7] for w in WORD.findall(near)}; count = {}
    if len(lines) < 30 or not want: return 0
    sets = [{w.lower()[:7] for w in WORD.findall(l)} & want for l in lines]   # the first letters: "contradictions" also finds "contradict"
    for s in sets:
        for w in s: count[w] = count.get(w, 0) + 1
    score = lambda s: sum(1 / count[w] for w in s if count[w] <= max(3, len(lines) / 12)); best, line = 0.0, 0
    heads = [i for i, l in enumerate(lines) if re.match(r'#{1,6} ', l)] or list(range(0, len(lines), 12)); heads.append(len(lines))
    for a, b in zip(heads, heads[1:]):
        s = 2.5 * score(sets[a]) + score(set().union(*sets[a:min(b, a + 60)]))
        if s > best: best, line = s, a
    return line if best > .6 else 0

TEMPLATE = re.compile(r'\{\{[^{}\n]{1,80}\}\}|\{%[^\n]{1,120}%\}|<%[^\n]{1,120}%>')
def as_text(body):
    """A template is no finished page: a program fills in its marked places. Opened as a page it would look broken."""
    return f'<!DOCTYPE html><meta charset="utf-8"><body style="font:15px/1.5 system-ui;margin:24px;max-width:120ch"><p>This is a template. A program fills in the marked places and makes the finished page from it. This is its text.</p><pre style="font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap">{TEMPLATE.sub(lambda m: "<mark>" + m[0] + "</mark>", html.escape(body))}</pre>'
# The rules of a browser do not cover WebRTC, a way to the internet, so the page does not get it. A frame inside of the page would have it again, also when it stands in a shadow root, so frames are taken out.
# A closed shadow root hides them, so each one becomes an open one in attachShadow(). A root that stands in the text of the page comes without any sign, perhaps long after its element was looked at. So the browser does not make it, see with_memory(): roots() does, when the page is read, and until then nothing in it can run. The functions that make a closed one out of a text while the page runs are taken away, and write() gets a simple form that makes none.
# The page can replace every function of the browser, so the guard takes its own ones before the page runs, and uses no other: no `for of`, no `instanceof`, no options that could get something from Object.prototype.
CUT_OFF = """<script>(()=>{for(const n of['RTCPeerConnection','webkitRTCPeerConnection'])try{Object.defineProperty(window,n,{value:undefined})}catch{}
const F='iframe,frame,object,embed,fencedframe',all=Element.prototype.querySelectorAll,sall=DocumentFragment.prototype.querySelectorAll,is=Element.prototype.matches,out=Element.prototype.remove,call=Function.prototype.call.bind(Function.prototype.call),each=Array.prototype.forEach,shadow=Element.prototype.attachShadow,root=Object.getOwnPropertyDescriptor(Element.prototype,'shadowRoot').get,inside=Object.getOwnPropertyDescriptor(HTMLTemplateElement.prototype,'content').get,add=Node.prototype.appendChild,get=(o,k)=>Object.getOwnPropertyDescriptor(o.prototype,k).get,kind=get(Node,'nodeType'),added=get(MutationRecord,'addedNodes'),has=WeakSet.prototype.has,mark=WeakSet.prototype.add,observe=MutationObserver.prototype.observe,below={__proto__:null,childList:true,subtree:true};
const look=e=>{if(call(kind,e)!==1)return;if(call(is,e,F))return call(out,e);const r=call(root,e);if(r)watch(r);call(each,call(all,e,'*'),x=>{const r=call(root,x);if(r)watch(r);if(call(is,x,F))call(out,x)})};
const seen=new WeakSet,sees=new MutationObserver(l=>call(each,l,m=>call(each,call(added,m),look))),watch=r=>{if(call(has,seen,r))return;call(observe,sees,r,below);call(mark,seen,r);call(each,call(sall,r,'*'),look)};
const roots=(all,at)=>call(each,call(all,at,'template[data-rootmode]'),t=>{const c=call(inside,t);call(each,call(sall,c,F),x=>call(out,x));try{const r=call(shadow,t.parentNode,{mode:'open',delegatesFocus:t.hasAttribute('shadowrootdelegatesfocus'),clonable:t.hasAttribute('shadowrootclonable')});call(out,t);call(add,r,c);watch(r);roots(sall,r)}catch{}});
call(observe,sees,document,below);document.addEventListener('readystatechange',()=>roots(document.querySelectorAll,document),{once:true});Element.prototype.attachShadow=function(o){const r=call(shadow,this,{...o,mode:'open'});watch(r);return r};
for(const o of[Element.prototype,ShadowRoot.prototype,CharacterData.prototype,DocumentType.prototype,Document.prototype,Document])for(const k of Object.getOwnPropertyNames(o))if(/HTML/.test(k)&&!/^(inner|outer|get|insertAdjacent)HTML$/.test(k))delete o[k];
let text='';Document.prototype.write=function(...t){const s=document.currentScript;if(!text)queueMicrotask(()=>{const f=document.createRange().createContextualFragment(text);text='';s?s.after(f):document.body.append(f)});text+=t.join('')};Document.prototype.writeln=function(...t){this.write(...t,'\\n')};
addEventListener('securitypolicyviolation',e=>{const u=String(e.blockedURI),h=String(e.documentURI).split('/').slice(0,5).join('/')+'/';if(/^connect-src/.test(e.effectiveDirective)&&u.startsWith(h))parent.postMessage({agentviewWanted:u.slice(h.length)},'*')})})()</script>"""
def with_memory(html):
    """Such a page has no storage of its own. Many pages stop with an error then, so it gets one that lasts until the tab is closed."""
    script = CUT_OFF + "<script>addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');if(a&&/^https?:/.test(a.href)&&!a.href.startsWith(document.baseURI.split('#')[0])){e.preventDefault();parent.postMessage({agentviewLink:a.href},'*')}},true)</script><script>(()=>{for(const n of['localStorage','sessionStorage']){const m=new Map(),s={getItem:k=>m.has(String(k))?m.get(String(k)):null,setItem:(k,v)=>{m.set(String(k),String(v))},removeItem:k=>{m.delete(String(k))},clear:()=>m.clear(),key:i=>[...m.keys()][i]??null,get length(){return m.size}};try{Object.defineProperty(window,n,{value:s,configurable:true})}catch{}}})()</script>"
    html = re.sub(r'''(?i)(?<=[\s/"'])shadowrootmode(?=[\s/>=])''', 'data-rootmode', html)
    i = re.match(r'(?:\s|<!--[^>]*-->)*(?:<!doctype[^>]*>)?', html, re.I).end(); return html[:i] + script + html[i:]   # before all that the page can run
