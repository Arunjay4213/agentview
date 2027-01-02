"""Find sessions, follow their files, and give the exact picture of each piece of work.

Nothing here writes to Claude Code's folder. A `Home` reads one such folder, live or as it was at a moment T.
"""
import errno
import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import traceback

from . import records, state, times
from . import projects
from .private import OWN_RUNS, all_left, left_out, version
from .records import INPUT, LEFT_OUT, META, SESSION, Fold, LEFT_TEXT, cut, known, ms, naming, parse, record, names_of, blanked
from .redact import reads_env, redact, redact_all
from .store import Store

RECENT_MS = 3 * 24 * 3600_000
OLD_MS = 90 * 24 * 3600_000   # sessions older than RECENT_MS are only read when the owner opens their project
WHOLE = 20_000   # letters of a command that waits for a permission

def of_all(e):
    """Does this error stop the reading of every session? The database, a full disk and too many open files are not the fault of one of them."""
    return isinstance(e, sqlite3.Error) or isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EMFILE, errno.ENFILE)
def reason(e, path=''):
    """Why one session or file cannot be read, for the owner."""
    if isinstance(e, FileNotFoundError): return 'its file is a link that leads nowhere' if os.path.islink(path) else 'its file is gone'
    if isinstance(e, PermissionError): return 'your user may not read its file'
    if isinstance(e, OSError): return f'the disk reports an error ({e.strerror})'
    if isinstance(e, json.JSONDecodeError): return 'its content is damaged'
    return 'it names no running program' if str(e) == 'NO_PID' else f'it has a form that this version does not know ({type(e).__name__})'

def process_start(pid):
    """Start time of a process in the form Claude Code stores it, or None when the process is gone."""
    try:
        with open(f'/proc/{pid}/stat') as f: x = f.read().rsplit(')', 1)[1].split()
        return None if x[0] in 'ZX' else x[19]   # Z: it has ended, and only its number is still there
    except OSError: pass
    if sys.platform != 'linux':
        out = subprocess.run(['ps', '-o', 'lstart=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
        return out or None
    return None

def live_in(path):
    """What Claude Code writes about a session that runs. None when the file is about something else. ValueError when it cannot be used."""
    with open(path, 'rb') as f: d = known(parse(f.read()), SESSION)
    if not d or 'sessionId' not in d: return None
    if 'pid' not in d: raise ValueError('NO_PID')
    return dict(redact_all({k: d[k] for k in SESSION if k in d and k != 'name'}), cwd=d.get('cwd'), name=d.get('name') and cut(d['name'], 300))
def is_alive(live):
    start = process_start(live['pid'])
    if start is None: return False
    return start == str(live.get('procStart')) if start.isdigit() and str(live.get('procStart', '')).isdigit() else True

def parent_of(pid):
    try:
        with open(f'/proc/{pid}/stat') as f: return int(f.read().rsplit(')', 1)[1].split()[1])
    except (OSError, ValueError): pass
    if sys.platform != 'linux':
        out = subprocess.run(['ps', '-o', 'ppid=', '-p', str(pid)], capture_output=True, text=True).stdout.strip(); return int(out) if out.isdigit() else 0
    return 0

def in_words(i):
    """All of what a tool call wants to do, as text: {text, left}. `left` is the number of letters that were left out."""
    plain = known(i, INPUT) == i; edits = plain and (i.get('edits') or ([i] if 'new_string' in i or 'content' in i else []))   # not plain: a value has another type than expected. Then all of them are listed as they are
    if plain and i.get('command'): text = i['command']
    elif edits: text = str(i.get('file_path') or i.get('notebook_path') or '') + '\n' + '\n'.join('\n'.join(['- ' + l for l in str(x.get('old_string') or '').split('\n') if x.get('old_string')] + ['+ ' + l for l in str(x.get('new_string') or x.get('content') or '').split('\n')]) for x in edits)
    else: text = '\n'.join(f'{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}' for k, v in i.items())
    return dict(text=redact(text[:WHOLE], reads_env(text)), left=max(0, len(text) - WHOLE))

def touched(path):
    """When a file was written last. A link that leads nowhere has a time of its own."""
    try: return os.path.getmtime(path)
    except FileNotFoundError: return os.lstat(path).st_mtime

def shells_of(pid):
    """How many shell commands of this Claude Code process really run now. None when that cannot be known."""
    try: out = subprocess.run(['ps', '-A', '-o', 'ppid=,command='], capture_output=True, text=True, timeout=5, errors='replace').stdout
    except (OSError, subprocess.SubprocessError): return None
    return sum(l.split(None, 1)[0] == str(pid) and 'shell-snapshots' in l for l in out.split('\n') if l.strip()) if out else None

def rules_of(folder, root):
    """The rules that the owner wrote for agents: CLAUDE.md in the folder of the work, then the general one."""
    out = []
    for f in (os.path.join(folder, 'CLAUDE.md') if folder else None, os.path.join(root, 'CLAUDE.md')):
        try:
            with open(f or '', encoding='utf-8', errors='replace') as x: out.append(cut(x.read(20_000), 12_000))
        except OSError: pass
    return '\n\n'.join(out)

class Tail:
    """Follows one file by byte offset. A half-written last line waits for its end."""
    def __init__(self, path, new_fold, until=None, ending=lambda: False): self.path, self.new_fold, self.fold, self.until, self.done, self.ending, self.left = path, new_fold, new_fold(False), until, False, ending, None   # new_fold(True) forgets what was read before. left: the folder of this conversation, when it is left out. Then nothing of it is read
    def read(self):
        if self.done: return False
        try: size = os.path.getsize(self.path)
        except FileNotFoundError:   # Claude Code deletes old sessions. What was read of them stays
            if os.path.islink(self.path): raise
            return False
        if size < self.fold.s['offset']: self.fold = self.new_fold(True)   # replaced by a shorter file: only what is in it now counts
        if size == self.fold.s['offset']: return False
        with open(self.path, 'rb') as f:
            f.seek(self.fold.s['offset'])
            for line in f:
                if not line.endswith(b'\n') or self.ending(): break   # the program is ending: the next start goes on at this line
                if self.until and self._after(line): self.done = True; break
                if self.fold.s['cwd'] is None and b'"cwd"' in line:   # before the first word of it is kept
                    try: at = record(line).get('cwd')
                    except ValueError: at = None
                    self.left = at if left_out(at) else None
                    if self.left: return False
                self.fold.feed_line(line)
        return True
    def _after(self, line):
        i = line.find(b'"timestamp":"')
        return i >= 0 and line[i + 13:i + 37].decode(errors='replace') > self.until

NAMELESS = 'Subagent without a name'
def name_apart(helpers):
    """Helpers of one team can all carry the same name, such as the first line of rules that every order begins with. Then each is called by the first line that only its own order has. A name that somebody gave, such as "home-3", stays, and says which run of it this is."""
    same = {}
    for h in helpers: same.setdefault(h['title'], []).append(h)
    for title, hs in same.items():
        if len(hs) < 2 or title == NAMELESS: continue
        begins = ' '.join(title.split())[:30]
        if not any(' '.join((h['order'] or '').split()).lstrip('#*> ').startswith(begins) for h in hs):
            for i, h in enumerate(sorted(hs, key=lambda h: h['start'] or 0)[1:]): h['title'] = f'{title}, run {i + 2}'
            continue
        lines = [[l for l in (re.sub(r'^[\s#*>-]+|[\s*:.]+$', '', x) for x in re.split(r'\n|(?<=[a-z0-9)][.!?])\s', h['order'] or '')) if len(l) > 8] for h in hs]; often = {}
        for ls in lines:
            for l in set(ls): often[l] = often.get(l, 0) + 1
        for h, ls in zip(hs, lines):
            own = next((l for l in ls if often[l] == 1), None)
            if own: h['title'] = own if len(own) <= 70 else own[:70].rsplit(' ', 1)[0] + ' ...'

PART, LEAST = 3, 1000   # seconds: about so long one session is read before the others get their turn. LEAST: lines of it that are read in any case, so that it comes to its end also on a very slow computer

class Work:
    """One session with everything it started."""
    def __init__(self, path, store, until=None):
        self.path, self.id, self.store, self.until = path, os.path.basename(path)[:-6], store, until
        self.saved = store.folds(self.id)
        self.stop_at, self.cut, self.lines = None, False, 0; self.main = Tail(path, self.fold(''), until, self.ending); self.failed = {}; self.unsaved = {}   # failed: what of it cannot be read or shown, path or 'PICTURE' -> the error. unsaved: the folds that are not in the store yet
        self.agents, self.journals, self.version = {}, {}, 0
        self.seen_dirs = {}; self.next_read = 0; self.asked = (None, None); self.started_by = store.get('started_by:' + self.id); self.touched = touched(path); self.cached = (None, None)

    def ending(self):
        """Asked before each line. A session of hundreds of megabytes is read in parts, so that the others are shown meanwhile. cut: such a part has ended, and the next one goes on at this line."""
        self.lines += 1
        if self.stop_at and self.lines > LEAST and time.time() > self.stop_at: self.cut = True
        return self.cut or self.store.ending
    def fold(self, agent):
        def new(again):
            if again: self.store.forget(self.id, agent); self.saved.pop(agent, None)
            return Fold(agent, self.saved.get(agent), lambda e: self.store.put(self.id, e))
        return new
    def attempt(self, what, do):
        """One file of the session, or its picture. When that fails, the rest goes on, and `failed` says why."""
        try: out = do(); self.failed.pop(what, None); return out
        except Exception as e:
            if of_all(e): raise
            if what not in self.failed and not isinstance(e, OSError): traceback.print_exc()   # once, and not at every look
            self.failed[what] = e

    def follow(self, agent, tail):
        at = tail.fold.s['offset']; self.attempt(tail.path, tail.read)
        if tail.fold.s['offset'] != at: self.unsaved[agent] = tail.fold

    def read(self):
        self.follow('', self.main)
        if self.main.left: return False
        base = self.path[:-6] + '/subagents'
        for d in [base] + glob.glob(base + '/workflows/wf_*'):
            try: m = os.stat(d).st_mtime_ns
            except OSError: continue
            if self.seen_dirs.get(d) == m: continue
            names = self.attempt(d, lambda: os.listdir(d))
            if names is None: continue
            self.seen_dirs[d] = m
            for f in names:
                if f.startswith('agent-') and f.endswith('.jsonl') and f[6:-6] not in self.agents:
                    aid = f[6:-6]; self.agents[aid] = dict(tail=Tail(f'{d}/{f}', self.fold(aid), self.until, self.ending), meta={}, run=os.path.basename(d) if d != base else None)
                if f == 'journal.jsonl': self.journals[os.path.basename(d)] = f'{d}/{f}'
        for aid, a in self.agents.items():
            self.follow(aid, a['tail'])
            if not a['meta']:
                try:
                    with open(a['tail'].path[:-6] + '.meta.json', 'rb') as f: m = known(parse(f.read()), META) or {}
                    a['meta'] = {k: cut(m[k], 500) for k in META if k in m}
                except (OSError, ValueError): pass
        if not self.unsaved: return False
        self.version += 1; self.store.save_folds(self.id, [(f.agent, f.s) for f in self.unsaved.values()]); self.unsaved = {}; return True   # when it cannot be written, it stays for the next look

    def size(self):
        if self.next_read: return 0
        try: return os.path.getsize(self.path) + sum(os.path.getsize(f) for f in glob.glob(self.path[:-6] + '/subagents/**/*.jsonl', recursive=True))
        except OSError: return 0
    def folder(self): return self.main.left or self.main.fold.s['cwd']
    def folds(self): return [self.main.fold] + [a['tail'].fold for a in self.agents.values()]

    def helpers(self, alive, began=0):
        """Every helper agent with its state. A parent that finished while its own helpers run is WAITING. began: when the program of the session began. What ran in the program before it does not run any more."""
        notes = self.store.notes(self.id); out = {}; stopped = {k for f in self.folds() for k in f.s['stopped']}; given = {k: v for f in self.folds() for k, v in f.s['given'].items()}
        started, jobs, called = ({k: v for f in self.folds() for k, v in f.s[x].items()} for x in ('started', 'jobs', 'called'))
        name = lambda aid, m: m.get('description') or (started.get(aid) or {}).get('title') or jobs.get(m.get('toolUseId')) or jobs.get(called.get(aid)) or NAMELESS   # its own file can be missing: then the call that started it, or the notice of its end, which names that call
        for aid, a in self.agents.items():
            s, m = a['tail'].fold.s, a['meta']
            if not s['first']: continue
            n = notes.get(aid); here_ = alive and s['last'] >= began - 60_000
            if s['ended_by'] in ('OWNER', 'PARENT'): st = state.STOPPED
            elif s['ended_by'] == 'ERROR': st = state.FAILED if not here_ or (n and n['status'] == 'FAILED') else state.RUNNING
            elif s['turn_ended']: st = state.WAITING if alive and s['background'] and n and n['status'] == 'WAITING' else state.FINISHED
            elif n and n['t'] >= (s['last'] or 0) and n['status'] in ('FAILED', 'STOPPED', 'FINISHED'): st = n['status']
            elif aid in stopped: st = state.STOPPED
            else: st = state.RUNNING if here_ else state.LOST
            said = s['last_say']; told = st == state.LOST and said and (s['turn'] or 0) > said['t'] and not s['open'] and not self.store.rows("select 1 from event where sid=? and agent=? and n>? and k='CALL' limit 1", self.id, aid, said['n'])   # it had finished. When its session opens again, a notice about a background command lands in its file, and nobody answers that
            if told: st = state.FINISHED
            out[aid] = dict(id=aid, title=cut(name(aid, m), 200), parent=m.get('parentAgentId') or '', run=a['run'], phase=m.get('workflowPhase'), start=s['first'], since=s['woken'] or s['first'], orders=s['orders'], last=s['last'], state=st,
                            end=(said['t'] if told else s['turn_ended']) if st == state.FINISHED else s['last'] if st in (state.STOPPED, state.FAILED, state.LOST) else None,
                            calls=s['calls'], failed=s['failed'], now=next((c['title'] for c in reversed(list(s['open'].values()))), None), said=st == state.FINISHED and s.get('gave') or (s['last_say'] or {}).get('text'), said_end=None if st == state.FINISHED and s.get('gave') else (s['last_say'] or {}).get('end'), asked=(s['prompt'] or given.get(m.get('toolUseId')) or '')[:1500], order=s['prompt'], tip=s['n'], background=len(s['background']))
        for h in out.values():   # who started whom is a tree. A ring in the files is cut here, because others go up in it
            seen, up = {h['id']}, h['parent']
            while up in out and up not in seen: seen.add(up); up = out[up]['parent']
            if up in seen: h['parent'] = ''
        name_apart(out.values())
        for h in out.values(): del h['order']
        for a in list(out.values()) if alive else []:   # an agent that finished its turn while a helper of its own still runs is waiting
            p = out.get(a['parent']) if a['state'] in (state.RUNNING, state.WAITING) else None
            while p and p['state'] == state.FINISHED: p['state'], p['end'] = state.WAITING, None; p = out.get(p['parent'])
        return out

    def workflows(self, helpers, alive):
        main = self.main.fold.s; notes = self.store.notes(self.id); out = []
        for run, w in main['started'].items():
            if w['kind'] != 'WORKFLOW': continue
            mine = [h for h in helpers.values() if h['run'] == run]; n = notes.get(w.get('task'))
            running = alive and not n and w.get('task') not in main['stopped'] and not (mine and all(h['state'] == state.STOPPED for h in mine))
            out.append(dict(id=run, title=w['title'], start=w['t'], state=state.RUNNING if running else (n or {}).get('status') or state.STOPPED, done=sum(h['state'] == state.FINISHED for h in mine), started=len(mine)))
        return out

    def asking(self, d):
        """The open call that the owner has to answer, of the session itself or of a helper. The time tells which one: a wait begins right after the call that caused it."""
        if d['state'] != state.NEEDS_YOU: return None
        skip = ('Agent', 'Task', 'Workflow'); own = [dict(c, agent='') for c in self.main.fold.s['open'].values() if c['tool'] not in skip]
        # Claude Code asks for several calls of one message one after the other. With several, the window says which one, see deliver.on_screen
        pick = lambda cs: cs[0] if len({c['tool'] for c in cs}) == 1 else cs[-1] if cs else None
        if d['need'] not in (state.PERMISSION, state.UNKNOWN_INPUT): c = pick(own)
        else:
            calls = own + [dict(c, agent=a, by=x['meta'].get('description') or 'A subagent') for a, x in self.agents.items() for c in x['tail'].fold.s['open'].values() if c['tool'] not in skip]
            before = [c for c in calls if c['t'] <= d['since'] + 1500 and (not c['agent'] or d['since'] - c['t'] <= 15_000)]; near = max(before, key=lambda c: c['t'], default=None)
            c = near and pick([c for c in before if c['agent'] == near['agent']])   # only later calls are open: the records cannot tell which one it is, the window can
        return c and dict({k: c.get(k) for k in ('n', 't', 'tool', 'title', 'detail', 'questions', 'plan', 'agent', 'by')}, whole=self.whole(c) if d['need'] == state.PERMISSION else None)

    def whole(self, c):
        """All of what an open call wants to do. The owner must never allow something that was shown only in part."""
        key = (c['agent'], c['n'])
        if self.asked[0] != key: self.asked = (key, self.input_of(c))
        return self.asked[1]
    def input_of(self, c):
        e = self.store.event(self.id, c['agent'], c['n'])
        if e and e.get('shut') == LEFT_OUT: return None
        path = self.path if not c['agent'] else self.agents[c['agent']]['tail'].path
        try:
            with open(path, 'rb') as f: f.seek(e['ref'][0]); r = parse(f.read(e['ref'][1]))   # not record(): what does not fit must be shown here
            return in_words(next(b['input'] for b in r['message']['content'] if isinstance(b, dict) and b.get('id') == e['id']))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration): return None

    def picture(self, now, live, alive, check_processes=False):
        """Everything exact about this piece of work."""
        started = (live or {}).get('startedAt') or 0; s = self.main.fold.s; helpers = self.helpers(alive, started); flows = self.workflows(helpers, alive)
        running = [h for h in helpers.values() if h['state'] == state.RUNNING]
        commands = [dict(id=k, **b) for k, b in s['background'].items() if alive and k not in self.agents and b['t'] >= started - 60_000]
        if commands and check_processes and shells_of(live['pid']) == 0: commands = []   # their end was never written down
        last = max([s['last'] or 0] + [h['last'] or 0 for h in helpers.values()]); strange = s.get('strange', 0)
        if strange and alive and check_processes: last = max(last, min(now, int(touched(self.path) * 1000)))   # nobody can read what it writes now, and still it writes
        d = state.decide(now, live, alive, s, len(running) or sum(f['state'] == state.RUNNING for f in flows), len(commands), last, settle=check_processes)
        lost = sum(h['state'] == state.LOST for h in helpers.values())
        if d['state'] == state.ENDED and lost: d['why'] = f'The process is gone. {lost} subagent{"s" if lost > 1 else ""} ended in the middle of {"their" if lost > 1 else "its"} work.'
        asking = self.asking(d)
        named = s['named'] or ((live or {}).get('name') if (live or {}).get('nameSource') == 'user' else None)
        return dict(id=self.id, continued=s.get('continued'), alive=bool(alive), project=projects.of_folder(s['cwd']), asking=asking, started_by=self.started_by, named=named, goal=s['goal'], first_ask=s['first_ask'], title=s['title'] or ((live or {}).get('name') if (live or {}).get('nameSource') != 'derived' else None), window=(live or {}).get('name'), tmux=(live or {}).get('tmux'), pid=(live or {}).get('pid'), proc=(live or {}).get('procStart'), refused=s['refused'], folder=s['cwd'] or (live or {}).get('cwd'), version=s['version'],
                    decision=d, start=s['first'], last=last, own_last=s['last'], turn=s['ran_at'] if d['state'] == state.WORKING and s['turn_ended'] and s.get('ran_at', 0) > s['turn_ended'] else s['turn'], turn_ended=s['turn_ended'], last_ask=s['last_ask'], last_say=s['last_say'], asks=s['asks'], auto=s['auto'], error=s.get('error') if s['ended_by'] == 'ERROR' else None, lost=lost,
                    open=[{k: c.get(k) for k in ('n', 't', 'tool', 'title', 'detail', 'questions', 'plan')} for c in s['open'].values()], commands=commands,
                    helpers=list(helpers.values()), workflows=flows, tasks=self.tasks(), files=s['files'], test=s['test'], tip=s['n'], calls=s['calls'], failed=s['failed'], by_program=(s['entrypoint'] or '').startswith('sdk'), mode=s['mode'], model=s['model'],
                    unknown=s['unknown'], strange=strange, bad=s['bad'], rev=self.version)

    def tasks(self):
        s = self.main.fold.s
        if s['tasks']: return dict(done=sum(v == 'completed' for v in s['tasks'].values()), total=len(s['tasks']), now=None)
        return s['todo']

def folder_in(path):
    """The folder of a session, from its file."""
    try:
        with open(path, 'rb') as f:
            for l in f:
                if b'"cwd"' in l and (at := record(l).get('cwd')): return at
    except (OSError, ValueError): pass
    return None
def first_words(path):
    """The folder of a session that a person started and wrote to, from the beginning of its file. None for one that a program ran."""
    folder, typed = None, False
    try:
        with open(path, 'rb') as f: head = f.read(200_000)
    except OSError: return None
    for l in head.split(b'\n')[:-1] or [head]:
        try: r = record(l)
        except ValueError: continue
        if (r.get('entrypoint') or '').startswith('sdk'): return None
        folder = folder or r.get('cwd'); typed = typed or r.get('type') == 'user' and not r.get('isMeta') and (r.get('promptSource') in (None, 'typed'))
        if folder and typed: return folder
    return None

class Home:
    """One Claude Code folder. With `moment`, the folder is a cut moment and time stands still."""
    def __init__(self, root=None, store=None, moment=None, until=None):
        self.root = root or os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
        self.store = store or Store(); self.moment = moment; self.until = until; self.timer = self.asks = None; self.timers = {}; self.works = {}; self.wanted = set(); self.heads = {}; self.old = (0, []); self.unread, self.unread_open = 1, 0; self.failed = {}; self.left = {}; self.version = None   # left: the sessions of folders that are left out -> the folder. version: of what is left out, when the store was last compared with it
        # until the first look, nobody knows. failed: files that belong to no session that is read here, path -> the error
        self.shut, self.last_live = {}, {}   # shut: folders of records that cannot be opened, path -> the error
    def now(self): return ms(self.moment['now']) if self.moment else int(time.time() * 1000)
    def inside(self, folder, end=''):
        """What lies in a folder of records. One that is not there is empty. One that cannot be opened is not: `shut` holds it, and the page says so."""
        try: return [f'{folder}/{x}' for x in os.listdir(folder) if x.endswith(end) and x[0] != '.']
        except (FileNotFoundError, NotADirectoryError): return []
        except OSError as e:
            if of_all(e): raise
            self.shut[folder] = e; return []
    def records(self): return [f for d in self.inside(self.root + '/projects') for f in self.inside(d, '.jsonl')]
    def live(self):
        out = {}; files = self.inside(here := self.root + '/sessions', '.json')
        if here in self.shut: return {sid: dict(d, alive=d['pid'] in self.moment['alive'] if self.moment else is_alive(d)) for sid, d in self.last_live.items()}   # what was known, and which programs still run
        for f in files:
            try:
                if not (d := live_in(f)): continue
            except FileNotFoundError: continue   # its program ended just now
            except (OSError, ValueError) as e:
                if of_all(e): raise
                if time.time() - os.lstat(f).st_mtime > 5: self.failed[f] = e   # a younger one is being written
                continue
            d['alive'] = d['pid'] in self.moment['alive'] if self.moment else is_alive(d)
            old = out.get(d['sessionId'])
            if not old or (d['alive'], d.get('updatedAt', 0)) > (old['alive'], old.get('updatedAt', 0)): out[d['sessionId']] = d
        return out
    def scan(self):
        """Read what is new, running and newest sessions first. Stops after about a second when there is much to read, so that the page has something early.
        `unread` says how many sessions are left, `unread_open` how many of them are open now. Returns the ids of changed works."""
        self.store.flush(); began, self.unread, self.unread_open, self.failed, self.shut = time.time(), 0, 0, {}, {}   # flush: what cannot be kept is not read either
        now, live, changed = self.now(), self.live(), []
        if self.version != (v := version()):
            with self.store.together(): self.compare()
            self.version = v
        for p in self.records():
            sid = os.path.basename(p)[:-6]
            if sid in self.works or left_out(self.left.get(sid)): continue
            l = live.get(sid)
            try:
                if self.moment or (l and l['alive']) or sid in self.wanted or touched(p) * 1000 > now - RECENT_MS: self.works[sid] = Work(p, self.store, self.until); self.left.pop(sid, None); self.store.gone.discard(sid)
            except Exception as e:
                if of_all(e): raise
                self.failed[p] = e
        for w in sorted(self.works.values(), key=lambda w: (w.cut, 0 if w.id in live else 1 if w.id in self.wanted else 2, w.size() if w.id in live else -w.touched)):   # small ones first, so that something is there early, and one that is read in parts after all others. What the owner asked for comes before what is only new
            if self.store.ending: self.unread += 1; break   # nobody may take this for a finished reading
            alive = (live.get(w.id) or {}).get('alive')
            if left_out(w.folder()): self.leave(w); continue
            if not w.next_read and time.time() - began > .8: self.unread += 1; self.unread_open += bool(alive); continue
            if not alive and now < w.next_read: continue   # a closed session is looked at once in 20 seconds
            w.stop_at, w.cut, w.lines = None if w.next_read else time.time() + PART, False, 0; w.next_read = now + 20_000
            if w.read(): changed.append(w.id)
            if w.cut: w.next_read = 0; self.unread += 1; self.unread_open += bool(alive)   # it is not shown before all of it is read
            if w.main.left: self.leave(w)
        self.last_live = live; self.find_parents(live); self.wipe = self.wipe and not self.store.empty_log(); return changed
    def leave(self, w):
        """The folder of this session is left out: nothing of it stays here."""
        del self.works[w.id]; self.left[w.id] = w.folder(); self.wipe = self.store.leave(w.id) or self.wipe
    def compare(self):
        """Something else is left out than before. The store is gone through once: sessions of such a folder go, also those that are too old to be in `works`, and those that hold something of it, or that are without something that is open again, are read anew. When the file of such a session is gone, only the texts that name the folder go."""
        known = {sid: json.loads(s)['cwd'] for sid, s in self.store.rows("select sid, state from fold where agent=''") if '.' not in sid}
        for sid, in self.store.rows('select sid from event union select sid from noted union select sid from need union select sid from note where kind in (?,?)', 'BOARD', 'LEDGER'):
            if '.' not in sid and '/' not in sid: known.setdefault(sid, None)   # not of another computer, and not of a subagent
        there = set()
        for p in glob.glob(self.root + '/projects/*/*.jsonl'):
            there.add(os.path.basename(p)[:-6])
            if not known.get(sid := os.path.basename(p)[:-6]): known[sid] = folder_in(p)   # its events were deleted after a month, its notes stay
        had = set(self.store.get('left before') or []); now = all_left(); other = now ^ had
        if starts := [(i,) for i, b in self.store.rows("select id, body from act where kind='START'") if left_out(json.loads(b)['act'].get('folder'))]: self.store.write(('delete from act where id=?', starts)); self.wipe = True   # also of a start that never became a session. Before the names of the folders are taken out below
        for sid, folder in known.items():
            if left_out(folder):
                self.works.pop(sid, None); self.left[sid] = folder; self.wipe = self.store.leave(sid, tell=OWN_RUNS not in folder) or self.wipe; continue
            rx = naming(now - had, folder); names = {json.dumps(n, ensure_ascii=False)[1:-1] for n in names_of(now - had, folder)}
            holds = any(blanked(d := json.loads(b), rx) != d for n in names for t, c in (('event', 'body'), ('fold', 'state')) for b, in self.store.rows(f'select {c} from {t} where sid=? and instr({c}, ?)', sid, n))
            if sid in there and (holds or had - now and self.store.rows("""select 1 from event where sid=? and (instr(body, '"shut": "LEFT_OUT"') or instr(body, ?)) limit 1""", sid, LEFT_TEXT)): self.works.pop(sid, None); self.store.again(sid); self.wipe = True
            elif holds: self.store.blank(rx, sid); self.wipe = True
        if now - had: self.wipe = self.store.leave_pictures([sid for sid, folder in known.items() if left_out(folder)]) or self.wipe
        if now - had: self.store.blank(naming(now - had)); self.wipe = True
        if other: self.store.set('left before', sorted(now))
    wipe = False   # something was deleted, and the -wal file still holds it
    def older(self):
        """The sessions that the owner had before the time that is read by itself: [dict(id, folder, project, last, size)]. Only the beginning of each file is read, once. One that was asked for stays here until it is read."""
        if self.moment: return []
        if time.time() - self.old[0] < 60: return [x for x in self.old[1] if not self.has(x['id'])]
        out, now = [], self.now()
        for p in self.records():
            sid = os.path.basename(p)[:-6]
            try: st = os.stat(p)
            except OSError: continue
            if self.has(sid) or st.st_mtime * 1000 < now - OLD_MS: continue
            if sid not in self.heads: self.heads[sid] = first_words(p)
            folder = self.heads[sid]
            if folder and not left_out(folder): out.append(dict(id=sid, folder=folder, project=projects.of_folder(folder)['key'], last=int(st.st_mtime * 1000), size=st.st_size))
        self.old = (time.time(), out); return out
    def has(self, sid): w = self.works.get(sid); return bool(w and (w.next_read or sid not in self.wanted))
    def find_parents(self, live):
        """A session that a program started stands below the process of the session that started the program."""
        if self.moment: return
        pids = {l['pid']: sid for sid, l in live.items() if l['alive'] and sid not in self.left}
        for sid, l in live.items():
            w = self.works.get(sid)
            if not w or w.started_by or not l['alive'] or not (l.get('entrypoint') or '').startswith('sdk'): continue
            pid, n = l['pid'], 0
            while pid > 1 and n < 30:
                pid = parent_of(pid); n += 1
                if pids.get(pid, sid) != sid: w.started_by = pids[pid]; w.version += 1; self.store.set('started_by:' + sid, w.started_by); break
    def pictures(self):
        now = self.now(); out = []; waits = set()
        for w in self.works.values():
            if not w.next_read or not w.main.fold.s['n'] and w.path in w.failed: continue   # not read yet, or nothing of it could be read
            p = w.attempt('PICTURE', lambda: self.picture_of(w, now, waits))
            if p or 'PICTURE' in w.failed and (p := w.cached[1]): out.append(p)   # the last good one stays
        self.timers = {k: v for k, v in self.timers.items() if k in waits}
        return out
    def picture_of(self, w, now, waits):
        l = self.last_live.get(w.id); alive = bool(l and l['alive'])
        key = (w.version, json.dumps(l, sort_keys=True), now // 5000 if alive else 0)   # silence and processes change without a new record
        if w.cached[0] != key: w.cached = (key, w.picture(now, l, alive, not self.moment))
        p = w.cached[1]; d = p['decision']
        if self.timer and d['state'] == state.NEEDS_YOU and l and l.get('tmux'):
            key = (w.id, d['since']); waits.add(key); until, looked, begun, asks = self.timers.get(key) or (None, 0, now, None)
            if not until and now - looked >= 4000 and now - begun < 120_000: until = self.timer(l); asks = asks or (self.asks(l) if self.asks and not p['asking'] else None); self.timers[key] = (until, now, begun, asks)
            if (until, asks) != (d.get('blocks_at'), d.get('asks')): w.cached = (w.cached[0], dict(p, decision=dict(d, blocks_at=until, asks=asks)))
        return w.cached[1]
    OWN = ('PICTURE', 'SENT')   # what can fail besides reading a file. SENT: what the second computer adds, see Collector.scan()
    def trouble(self):
        """One sentence, without its last point, for each session and file that could not be read. All others are read as always."""
        out = []; left = lambda path, e: f'The session {os.path.basename(path)[:8]} is left out: {reason(e, path)} ({path.replace(os.path.expanduser("~") + "/", "~/")})'
        for path, e in list(self.shut.items()):
            why = f"{'your user may not open it' if isinstance(e, PermissionError) else reason(e)} ({path.replace(os.path.expanduser('~') + '/', '~/')})"
            out.append(f'Open sessions can look closed here, because the folder that lists them cannot be read: {why}' if path == self.root + '/sessions' else f'Sessions are missing here, because their folder cannot be read: {why}')
        for path, e in list(self.failed.items()):
            d, name = path.split('/')[-2:]
            out.append(f'The file {d}/{name} cannot be used, so its session can look closed: {reason(e, path)}' if d == 'sessions' else left(path, e))
        for w in list(self.works.values()):
            if not w.failed: continue
            s = w.main.fold.s; name = s['named'] or s['title'] or w.id[:8]; own = next((e for f, e in w.failed.items() if f in (w.path, *self.OWN)), None); rest = [(f, e) for f, e in w.failed.items() if f not in (w.path, *self.OWN)]
            if own: out.append(f'The session "{name}" stands as it was: {reason(own, w.path)}' if w.cached[1] else left(w.path, own))
            if rest: out.append(f"{len(rest)} subagent{'s' * (len(rest) > 1)} of the session \"{name}\" cannot be read: {reason(rest[0][1], rest[0][0])}")
        return out
