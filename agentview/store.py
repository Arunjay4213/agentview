"""Everything Agentview remembers, in one SQLite file (or in memory).

Events carry a growing number `seq`. A second machine is copied by asking for "everything after seq N",
so its work can still be read when that machine is off. See remote.py.
"""
import errno
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import zlib
from contextlib import contextmanager

from . import private, projects, records
from .mind import keep_keys
from .state import NOT_ASKED, ON
from .redact import redact_all

SCHEMA = """
create table if not exists event(sid text, agent text, n integer, seq integer, t integer, k text, body text, primary key(sid, agent, n)) without rowid;
create index if not exists event_seq on event(seq);
create index if not exists event_time on event(sid, t);
create index if not exists event_ask on event(sid, t) where k='ASK';
create index if not exists event_edit on event(sid, t) where k='CALL' and body like '%"add":%';
create table if not exists fold(sid text, agent text, state text, primary key(sid, agent)) without rowid;
create table if not exists moment(id integer primary key, sid text, t integer, body text);
create index if not exists moment_time on moment(sid, t);
create table if not exists noted(sid text, first integer, last integer, primary key(sid, first)) without rowid;
create table if not exists need(sid text, n integer, body text, primary key(sid, n)) without rowid;
create table if not exists note(sid text, kind text, made integer, upto integer, body text, primary key(sid, kind)) without rowid;
create table if not exists past(t integer primary key, body blob);
create table if not exists picture(machine text, sid text, body text, primary key(machine, sid)) without rowid;
create table if not exists kv(k text primary key, v text) without rowid;
create table if not exists act(id integer primary key, t integer, kind text, body text);
"""
VERSION = '21'   # a change here throws away what can be read again from the records

class NotThere(KeyError):
    """The page asks for something that does not exist, or does not exist any more. Every other KeyError is a fault of the program."""

SESSION = ('event', 'fold', 'moment', 'noted', 'need', 'note')   # the tables that hold something of a session
TIDY = 1       # kv 'tidied': what an earlier version stored was cleaned, see tidy.py
FORGOTTEN, LEFT, AGAIN = 'forgotten', 'LEFT', 'AGAIN'   # kv: {session: dict(t, how)}. LEFT: its folder is left out. AGAIN: it was read anew. A computer that has copies of it does the same with them, see remote.py
OF = ('id', 'work', 'by', 'card')   # the fields by which something belongs to a session
def is_of(x, sid): return isinstance(x, str) and any(y == sid or y.startswith((sid + ':', sid + '/')) for y in x.split('\t'))   # an id alone, or the id of something in this session. A path with the id in it, such as that of a scratch folder, is none: other sessions work there too
ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
def only_ids(x): return all(isinstance(y, str) and ID.search(y) for y in x)   # the sessions of a project: one goes and the others stay. [session, number, ...] is one thing that belongs to the session
def points(x, sid): return isinstance(x, dict) and any(is_of(x.get(k), sid) for k in OF) or isinstance(x, list) and x[:1] == [sid] and not only_ids(x) or is_of(x, sid)
def without(x, sid):
    """The same without what belongs to this session. A text that only mentions its id stays as it is."""
    if isinstance(x, list): return [without(y, sid) for y in x if not points(y, sid)]
    return {k: None if v == sid else without(v, sid) for k, v in x.items() if not is_of(k, sid) and (v == sid or not points(v, sid))} if isinstance(x, dict) else x
def picture_without(d, sid):
    """What the page showed, without this session. A project or a task that had only this one goes too. What was written about a project that had more can speak of it, so these texts go."""
    folders = {w['id']: w.get('folder') for w in d.get('works') or [] if w.get('id') != sid}
    for p in d.get('projects') or []:
        if sid in (p.get('works') or ()): p.update(name=next((f.rstrip('/').rsplit('/', 1)[-1] for i in p['works'] if (f := folders.get(i))), ''), about='', now='', next='', tasks=[t for t in p.get('tasks') or [] if t.get('works') != [sid]])
    return without(dict(d, projects=[p for p in d.get('projects') or [] if p.get('works') != [sid]]), sid)
def damaged(e):
    """Is the file itself broken? "Locked" and "full" are of another class, and they go away."""
    return type(e) is sqlite3.DatabaseError
def reason_of(e):
    """What an error means for a press on the page. It stands behind "That did not work: "."""
    text = str(e) if isinstance(e, sqlite3.Error) else ''
    if 'full' in text or getattr(e, 'errno', None) == errno.ENOSPC: return 'the disk is full. Make room, then press again.'
    if 'locked' in text: return 'another program holds the database of Agentview. Press again in a moment.'
    if damaged(e): return 'the database of Agentview is damaged. Start Agentview again: it puts this file aside and reads the records anew.'
    return f'an error in Agentview ({type(e).__name__})'
def trouble(e, path=''):
    """What an error that stops everything means for the owner, in one sentence without its last point."""
    text = str(e) if isinstance(e, sqlite3.Error) else ''
    if 'full' in text or getattr(e, 'errno', None) == errno.ENOSPC: return 'The disk is full. This picture stands still, and what is new comes as soon as there is room again'
    if 'locked' in text: return f'Another program holds the database of Agentview ({path}). This picture stands still until it lets go'
    if damaged(e): return f'The database of Agentview is damaged ({path}). Start Agentview again: it puts this file aside and reads the records anew'
    return f'An error in Agentview stops the reading, so this picture stands still ({type(e).__name__}: {e})'[:300]

LOST = 'The database {}was damaged. A new one was started and the records are read again. Your settings, notes and marks from before are in {}'

def open_store(path):
    """The store in this file. A damaged file is put aside under a name that says so, and a new one begins. It is never deleted: the settings, notes and marks of the owner stand only there."""
    try: return Store(path, check=True)
    except sqlite3.DatabaseError as e:
        if not damaged(e): raise
    aside = f"{path}.damaged-{time.strftime('%Y-%m-%d-%H%M%S')}"
    for end in ('', '-wal', '-shm'):
        if os.path.exists(path + end): os.replace(path + end, aside + end)
    s = Store(path); s.set('put aside', dict(file=aside, told=None)); return s   # what the owner had said about the small model cannot be read any more, so it is asked again

def _load(path):
    """Reads the file once from its beginning to its end. The check below reads it in small pieces from everywhere: 100 MB took 13 seconds when the system did not hold the file in memory, and with this 1."""
    try:
        with open(path, 'rb', buffering=0) as f:
            while f.read(1 << 20): pass
    except OSError: pass   # the check says what is wrong

class Store:
    def __init__(self, path=':memory:', check=False):
        self.ending = False   # True: the program was told to end, so nothing long is begun or gone on with
        self.path = path; self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None); self.lock = threading.RLock(); self.noted_at = object(); self.around = (None, {})   # noted_at: another one after each note about the records. around: see thinker.py
        try: self._open(check)
        except sqlite3.Error: self.db.close(); raise
    def _open(self, check):
        if check: _load(self.path)
        if check and (found := self.db.execute('pragma quick_check(1)').fetchone()[0]) != 'ok': raise sqlite3.DatabaseError(found)
        self._only_mine(); self.db.execute('pragma journal_mode=wal'); self._only_mine(); self.db.execute('pragma synchronous=normal'); self.db.execute('pragma cache_size=-8000'); self.db.execute('pragma secure_delete=on')   # what is deleted is overwritten. Not every SQLite does that by itself
        self.db.executescript(SCHEMA)
        if self.get('version') != VERSION:
            for t in ('event', 'fold', 'picture'): self.db.execute(f'delete from {t}')
            if self.get('version') is None: self.set('tidied', TIDY); self.keep('small model', NOT_ASKED)   # a new store. Before the version, so that another program that opens it now does not take it for an old one
            self.set('version', VERSION); self.set('id', secrets.token_hex(8))   # the numbers `seq` start again, so this counts as a new store
        if self.get('small model') is None:   # a store from before the question. Only calls that were counted there prove that it was at work. A setting, or the part for a second machine, makes such a file too
            self.keep('small model', ON if (self.get('model') or {}).get('calls') else NOT_ASKED)
        said = "kind in ('NOTIFY','DISMISSED','OPENED') and coalesce(json_extract(body, '$.title'), json_extract(body, '$.headline')) is not null"   # earlier versions wrote the text of a session here without its id, so leave() could not find it
        if self.db.execute(f'select 1 from act where {said} limit 1').fetchone():
            try: self.db.execute(f'delete from act where {said}'); self.empty_log()
            except sqlite3.OperationalError: pass   # another program writes just now. The next start does it
        if not self.get('id'): self.set('id', secrets.token_hex(8))
        self.id = self.get('id')
        if self.path != ':memory:' and self.get('tidied') != TIDY: self.db.execute('pragma wal_autocheckpoint=0')   # tidy.py does it, beside the others. A -wal of a hundred megabytes would hold up the first answer
        self.seq = max(self.db.execute('select coalesce(max(seq), 0) from event').fetchone()[0], self.get('seq') or 0)   # kv: a number is never given twice, also when the newest events were deleted. The first computer asks for what came after the last one it has
        self.last_notes = {}; self.pending = []; self.gone = set(); self.leaves = 0; self.tidied = 0; self.begun = threading.local()   # begun.at: the `leaves` when this thread began a note. gone: sessions whose folder is left out now. leaves: how often something was deleted for that. tidied: how often copies were thrown away since this program began, see tidy.py
        if (old := self.get('left out')) is not None:   # before version 0.2.0 the setting stood here
            if old and not private.left_folders(): private.leave_out(old)
            self.rows("delete from kv where k='left out'")

    @contextmanager
    def together(self):
        """Many writes as one: all of them, or none. The disk is asked once and not for each of them, which on a busy disk is the difference between a second and minutes."""
        with self.lock:
            self.db.execute('begin immediate')
            try: yield; self.db.execute('commit')
            except BaseException:
                if self.db.in_transaction: self.db.execute('rollback')
                raise
    def write(self, *parts):
        """Some statements together, each with its rows: all of them, or none. After an error the next write can begin."""
        with self.lock:
            if self.db.in_transaction:   # inside of together(), which ends it
                for q, rows in parts: self.db.executemany(q, rows)
                return
            self.db.execute('begin immediate')
            try:
                for q, rows in parts: self.db.executemany(q, rows)
                self.db.execute('commit')
            except BaseException:
                if self.db.in_transaction: self.db.execute('rollback')
                raise

    # -- events ------------------------------------------------------------
    def put(self, sid, e):
        with self.lock:   # the link to another machine puts its events from a second thread
            self.seq += 1; e['seq'] = self.seq
            self.pending.append((sid, e['agent'], e['n'], self.seq, e['t'], e['k'], json.dumps(e, ensure_ascii=False)))
            if e['k'] == records.NOTE and sid in self.last_notes: self._note(sid, e)
            if len(self.pending) % 2000 == 0:
                try: self.flush()
                except sqlite3.Error: pass   # nothing is lost: it stays in `pending`, and the next flush says what is wrong. An error here would break off a record in its middle
    def flush(self, *more):
        """Writes what is pending, together with `more`. What could not be written stays pending."""
        with self.lock:
            if self.pending or more: self.write(('insert or replace into event values(?,?,?,?,?,?,?)', self.pending), *more); self.pending = []
    def forget(self, sid, agent, after=0):
        """The file of one conversation became shorter: what came after this record is not in it any more. The notes about the session speak of it, so they are written anew."""
        with self.lock:
            self.pending = [r for r in self.pending if (r[0], r[1]) != (sid, agent) or r[2] <= after]; self.last_notes.pop(sid, None); self.noted_at = object()
            self.write(('insert or replace into kv values(?,?)', [('seq', json.dumps(self.seq))]), ('delete from event where sid=? and agent=? and n>?', [(sid, agent, after)]), ('delete from fold where sid=? and agent=?', [(sid, agent)]), *((f'delete from {t} where sid=?', [(sid,)]) for t in ('moment', 'noted', 'need', 'note') if not agent))
    def _only_mine(self):
        """Nobody but this user may read the files, whichever command made them. A new -wal and -shm get the rights of the database from SQLite."""
        for p in () if self.path == ':memory:' else (self.path + end for end in ('', '-wal', '-shm')):
            try: os.stat(p).st_mode & 0o077 and os.chmod(p, 0o600)
            except FileNotFoundError: pass   # not there yet, or gone just now
    def _acts(self, sid):
        """The numbers of all lines of the log that hold something of this session. A start has its id only in the later lines, so the other lines of the same act go with them."""
        said = [(i, d, d.get('act') or {}) for i, d in ((i, json.loads(b)) for i, b in self.rows('select id, body from act where instr(body, ?)', sid))]
        mine = [(i, a) for i, d, a in said if points(d, sid) or points(a, sid) or points(a.get('answer'), sid) or sid in (d.get('works') or ()) or sid in re.split(r'[^\w.-]', str(d.get('address') or ''))]   # address: the page on which the owner marked a sentence as wrong. works: the sessions of the project that it was about
        same = {a['id'] for _, a in mine if a.get('id')}
        return {i for i, _ in mine} | ({i for i, b in self.rows("select id, body from act where kind in ('SEND','START','SENT_THERE')") if json.loads(b)['act'].get('id') in same} if same else set())
    def _anything(self, sid, own):
        """Is something of this session here, also when its events were deleted after a month?"""
        return any(r[0] == sid for r in self.pending) or any(self.rows(f'select 1 from {t} where {own[0]} limit 1', *own[1]) for t in SESSION) or bool(self._acts(sid))   # not in the earlier pictures: they are large, see leave_pictures()
    def leave_pictures(self, sids):
        """Earlier pictures of the page lose these sessions, also those of which nothing else is here. All at once, because each picture must be unpacked. Returns whether there was anything."""
        with self.lock:
            new = []
            for t, z in self.db.execute('select t, body from past').fetchall():
                b = zlib.decompress(z).decode(); d = json.loads(b) if (here := [x for x in sids if x in b]) else None
                for x in here: d = picture_without(d, x)
                if here and d != json.loads(b): new.append((zlib.compress(json.dumps(d, ensure_ascii=False).encode('utf-8', 'replace'), 6), t))
            if new: self.write(('update past set body=? where t=?', new))
            return bool(new)
    def leave(self, sid, tell=False):
        """The folder of this session is left out: everything that is kept of it goes. Of other sessions only what points at this one goes, found by the fields that hold its id and never by words. tell: other computers can have it, also when nothing of it is here any more. Returns whether there was anything."""
        with self.lock:
            self.leaves += 1; self.gone.add(sid); own = 'sid=? or substr(sid, 1, ?)=?', (sid, len(sid) + 1, sid + '/')
            if not self._anything(sid, own):
                if tell and (self.get(FORGOTTEN) or {}).get(sid, {}).get('how') != LEFT: self._told(sid, LEFT)
                return False
            marks = self._marks(own); self._read_anew(sid)
            self._told(sid, LEFT)
            json_ = lambda x: json.dumps(x, ensure_ascii=False); parts = []
            for k, v in self.rows('select k, v from kv where instr(v, ?) and k not in (?,?)', sid, FORGOTTEN, 'kept'): parts.append(('update kv set v=? where k=?', [(json.dumps(without(json.loads(v), sid)), k)]))
            for t, z in self.db.execute('select t, body from past').fetchall():   # what the page showed before
                if sid in (b := zlib.decompress(z).decode()): parts.append(('update past set body=? where t=?', [(zlib.compress(json_(picture_without(json.loads(b), sid)).encode('utf-8', 'replace'), 6), t)]))
            for s, k, b in self.rows(f'select sid, kind, body from note where instr(body, ?) and not ({own[0]})', sid, *own[1]):
                d = json.loads(b)
                if k == 'TASKS': d, touched = projects.without(d, sid); parts.append(('delete from note where sid=? and kind=?', [(s, 'CODE:' + i) for i in touched]))   # what was written about the code of these tasks is written anew
                parts.append(('update note set body=? where sid=? and kind=?', [(json_(without(d, sid)), s, k)]))
            for t in ('need', 'moment'):
                key = 'sid=? and n=?' if t == 'need' else 'id=?'
                for *of, b in self.rows(f"select {'sid, n' if t == 'need' else 'id'}, body from {t} where instr(body, ?) and not ({own[0]})", sid, *own[1]): parts.append((f'update {t} set body=? where {key}', [(json_(without(json.loads(b), sid)), *of)]))
            self.write(*((f'delete from {t} where {own[0]}', [own[1]]) for t in SESSION), ("delete from kv where k in (?,?,?,'kept')", [tuple(x + sid for x in ('started_by:', 'floor:', 'floor-new:'))]), *parts, *marks, ('delete from act where id=?', [(i,) for i in self._acts(sid)])); return True
    def again(self, sid):
        """A session holds something of a folder that is left out now, or is without something that is open again: its records are read anew. Only what is made from them goes. Its marks, and what was sent to it, stay."""
        with self.lock:
            self.leaves += 1; self.gone.discard(sid); own = 'sid=?', (sid,); marks = self._marks(own); self._read_anew(sid); self._told(sid, AGAIN)
            self.write(*((f'delete from {t} where sid=?', [(sid,)]) for t in SESSION), *marks)
    def _read_anew(self, sid): self.pending = [r for r in self.pending if r[0] != sid]; self.last_notes.pop(sid, None); self.noted_at = object(); self.around = (None, {}); self.set('seq', self.seq)
    def _told(self, sid, how): self.set(FORGOTTEN, {**(self.get(FORGOTTEN) or {}), sid: dict(t=int(time.time() * 1000), how=how)})
    def _marks(self, own):
        """The numbers of deleted moments are given again, so a mark "put away" on such a number goes with them."""
        ids = {i for i, in self.rows(f'select id from moment where {own[0]}', *own[1])}; old = self.get('dismissed') or []
        return [('update kv set v=? where k=?', [(json.dumps([i for i in old if i not in ids]), 'dismissed')])] if ids & {i for i in old if isinstance(i, int)} else []
    def blank(self, rx, sid=None):
        """Texts that name a folder that is left out now go, and all else stays. sid: a session of which the records are gone, so that it cannot be read anew. None: what stands outside of the sessions: the log of what was sent, the tasks of the projects, and what the page showed before."""
        with self.lock:
            self.flush(); parts = []; json_ = lambda x: json.dumps(x, ensure_ascii=False)
            def go(q, rows, back):
                for *key, b in rows:
                    old = json.loads(b); new = records.blanked(old, rx)
                    if new != old: parts.append((q, [(*back(new), *key)])); yield new
            if sid:
                self.leaves += 1; own = 'sid=? or substr(sid, 1, ?)=?', (sid, len(sid) + 1, sid + '/')
                for e in go('', self.rows('select body from event where sid=?', sid), lambda e: ()): self.put(sid, e)   # with new numbers, so that the other computer gets them too
                parts.clear(); self.flush(); self.last_notes.pop(sid, None); self.around = (None, {})
                for q, rows in (('update fold set state=? where sid=? and agent=?', self.rows('select sid, agent, state from fold where sid=?', sid)), ('update need set body=? where sid=? and n=?', self.rows(f'select sid, n, body from need where {own[0]}', *own[1])),
                                ('update note set body=? where sid=? and kind=?', self.rows(f'select sid, kind, body from note where {own[0]}', *own[1])), ('update moment set body=? where id=?', self.rows(f'select id, body from moment where {own[0]}', *own[1]))): list(go(q, rows, lambda e: (json_(e),)))
            else:
                list(go('update note set body=? where sid=? and kind=?', self.rows("select sid, kind, body from note where kind='TASKS' or kind like 'CODE:%'"), lambda e: (json_(e),)))
                for t, z in self.db.execute('select t, body from past').fetchall():
                    old = json.loads(zlib.decompress(z)); new = records.blanked(old, rx)
                    if new != old: parts.append(('update past set body=? where t=?', [(zlib.compress(json_(new).encode('utf-8', 'replace'), 6), t)]))
            here = lambda b: (b.get('act') or b).get('work') == sid if sid else '.' not in str((b.get('act') or b).get('work') or '')   # a session of another computer has the name of that computer before its id, and there the same name is another folder
            list(go('update act set body=? where id=?', [r for r in self.rows('select id, body from act') if here(json.loads(r[1]))], lambda e: (json_(e),)))
            if parts: self.write(*parts)
            self.noted_at = object()
    def empty_log(self):
        """What was deleted stands on in the -wal file until that is emptied."""
        with self.lock: return self.db.execute('pragma wal_checkpoint(truncate)').fetchone()[0] == 0
    def _note(self, sid, e): self.last_notes[sid][e['task']] = dict(t=e['t'], status=e['status'], exit=e['exit'], title=e['title'])
    def notes(self, sid):
        """The last report of each background task."""
        if sid not in self.last_notes:
            self.last_notes[sid] = {}
            for e in self.events(sid, kinds=(records.NOTE,)): self._note(sid, e)
        return self.last_notes[sid]
    def events(self, sid, since=0, until=None, agent=None, kinds=None, limit=None, after=None, limit_first=None):
        self.flush(); q, a = 'select body from event where sid=? and t>=?', [sid, since]
        if until is not None: q += ' and t<=?'; a.append(until)
        if agent is not None: q += ' and agent=?'; a.append(agent)
        if after is not None: q += ' and n>?'; a.append(after)
        if kinds == (records.ASK,): q += " and k='ASK'"   # written out, because only then the index of the requests is used
        elif kinds: q += f" and k in ({','.join('?' * len(kinds))})"; a += kinds
        if limit_first: return [json.loads(b) for b, in self.rows(q + ' order by t, agent, n limit ?', *a, limit_first)]
        q += ' order by t, agent, n' if not limit else ' order by t desc, agent desc, n desc limit ?'
        if limit: a.append(limit)
        with self.lock: rows = [json.loads(b) for b, in self.db.execute(q, a)]
        return rows if not limit else rows[::-1]
    def event(self, sid, agent, n):
        self.flush()
        with self.lock: r = self.db.execute('select body from event where sid=? and agent=? and n=?', (sid, agent, n)).fetchone()
        return json.loads(r[0]) if r else None
    def after(self, seq, limit=3000):
        self.flush()
        with self.lock: return [dict(sid=s, e=json.loads(b)) for s, b in self.db.execute('select sid, body from event where seq>? order by seq limit ?', (seq, limit))]

    def through(self, sid, by, start, more=''):
        """(agent, n, seq, body) of the events of one session whose `seq` or `t` is at least `start`, in the order of that column. Read in parts: a long session has 50 MB of them, and most of what all of them at once take is not given back."""
        ask = lambda what, *a: self.rows(f"select {what} from event where {'+' if by == 'seq' else ''}sid=? and {by}>=? {'and ' + by + '<? ' if len(a) > 1 else ''}{more} order by {by}", sid, *a)   # +: by the numbers, or each part goes through the whole session
        at = [x for x, in ask(by, start)]; cuts = sorted({*at[::500]})
        for a, b in zip(cuts, [*cuts[1:], at[-1] + 1] if at else []): yield from ask('agent, n, seq, body', a, b)

    # -- everything else ---------------------------------------------------
    def rows(self, q, *a):
        with self.lock: return self.db.execute(q, a).fetchall()
    def save_folds(self, sid, folds):
        """Together with the events read so far: after a crash, both or neither are there."""
        self.flush(('insert or replace into fold values(?,?,?)', [(sid, a, json.dumps(s)) for a, s in folds]))
    def folds(self, sid): return {a: json.loads(s) for a, s in self.rows('select agent, state from fold where sid=?', sid)}
    def get(self, k, default=None):
        r = self.rows('select v from kv where k=?', k); return json.loads(r[0][0]) if r else default
    def set(self, k, v): self.rows('insert or replace into kv values(?,?)', k, json.dumps(v))
    def keep(self, k, v): self.rows('insert or ignore into kv values(?,?)', k, json.dumps(v))   # only when nothing stands there
    def log(self, kind, **body): self.rows('insert into act(t, kind, body) values(?,?,?)', int(time.time() * 1000), kind, json.dumps(redact_all(body), ensure_ascii=False))
    def add_wrong(self, body):
        """A sentence of the page that the owner marked as not true. seq: how far the records had been read, so that the same moment can be looked at again."""
        with self.lock: return self.db.execute('insert into act(t, kind, body) values(?,?,?)', (int(time.time() * 1000), 'WRONG', json.dumps(dict(body, seq=self.seq), ensure_ascii=False))).lastrowid
    def wrongs(self): return [dict(json.loads(b), id=i, t=t) for i, t, b in self.rows("select id, t, body from act where kind='WRONG' order by id desc limit 200")]
    def add_moments(self, sid, first, last, moments):
        """The records first..last are noted, with these turning points."""
        if self.late(sid): return
        self.write(('insert or replace into noted values(?,?,?)', [(sid, first, last)]), ('insert into moment(sid, t, body) values(?,?,?)', [(sid, m['t'], json.dumps(m, ensure_ascii=False)) for m in moments])); self.noted_at = object()
    def late(self, sid=''):
        """Was this note begun before something was left out? It can speak of that, so it is not kept and is written anew."""
        return sid.partition('/')[0] in self.gone or getattr(self.begun, 'at', self.leaves) != self.leaves
    def judge_moment(self, id, verdict, upto):
        with self.lock: self.db.execute("update moment set body=json_set(body, '$.verdict', ?, '$.upto', ?) where id=?", (verdict, upto, id)); self.noted_at = object()
    def moments(self, sid, limit=200): return [dict(json.loads(b), id=i) for i, b in self.rows('select id, body from moment where sid=? order by t desc, id desc limit ?', sid, limit)][::-1]
    def noted(self, sid): return self.rows('select first, last from noted where sid=? order by first', sid)
    def need(self, sid, n):
        r = self.rows('select body from need where sid=? and n=?', sid, n); return json.loads(r[0][0]) if r else None
    def set_need(self, sid, n, d): self.late(sid) or self.rows('insert or replace into need values(?,?,?)', sid, n, json.dumps(keep_keys(d, self.need(sid, n)), ensure_ascii=False)); self.noted_at = object()
    def set_note(self, sid, kind, made, upto, d): self.late(sid) or self.rows('insert or replace into note values(?,?,?,?,?)', sid, kind, made, upto, json.dumps(d, ensure_ascii=False)); self.noted_at = object()
    def note(self, sid, kind):
        r = self.rows('select made, upto, body from note where sid=? and kind=?', sid, kind); return dict(json.loads(r[0][2]), made=r[0][0], upto=r[0][1]) if r else None
    def project_name(self, key):
        """The name that the notes give a project, without reading all of them."""
        r = self.rows("select json_extract(body, '$.name') from note where sid=? and kind='TASKS'", key); return r[0][0] if r else None

    # -- earlier pictures ----------------------------------------------------
    def keep_picture(self, t, body, key):
        """Keeps what the page showed, so that the owner can go back: every five minutes for two days, then every half hour for a month."""
        old = self.get('kept') or [0, '']
        if t - old[0] < (60_000 if key != old[1] else 300_000): return
        self.rows('insert or replace into past values(?,?)', t, zlib.compress(body.encode('utf-8', 'replace'), 6)); self.set('kept', [t, key])
        if t // 3600_000 != old[0] // 3600_000:
            day = 86400_000; self.rows('delete from past where t<?', t - 30 * day)
            self.rows('delete from past where t<? and t not in (select max(t) from past group by t/1800000)', t - 2 * day)
    def past(self, t):
        r = self.rows('select t, body from past where t<=? order by t desc limit 1', t) or self.rows('select t, body from past order by t limit 1')
        return (r[0][0], zlib.decompress(r[0][1]).decode()) if r else None
    def prune(self, now, days=30, but=()):
        """Events of sessions that nobody touched for a month are read again from the records when they are needed. Notes stay, and the sessions in `but`. Copies from another machine stay while their picture is here, because nothing else would bring them back."""
        old = [s for s, in self.rows("select sid from event where sid not in (select machine || '.' || sid from picture) group by sid having max(t)<?", now - days * 86400_000)]
        for s in set(old) - set(but):
            for t in ('event', 'fold'): self.rows(f'delete from {t} where sid=?', s)
        return len(old)
