"""Once after an update: what an earlier version of Agentview stored and this one would not store goes, also out of the bytes of the file.

Before version 0.2.0 the store held the text of every code file in the folders of open sessions, with the keys and passwords in it, and a few keys from records.
This runs beside the reading, on a connection of its own and in small steps, so that nobody waits for it. When it is broken off it begins again at the next start: only the last step writes that it is done.
"""
import glob
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import zlib
from contextlib import closing

from . import code as C
from . import records as R
from .remote import clean
from .store import TIDY

SPARE = 500_000_000   # bytes that stay free on the disk
STEP = .03   # seconds: about so long another writer may have to wait

def begin(store, stopping=lambda: False, raw=lambda *a: None):
    """In the background. raw: gives a long command whole, see CodeView.raw()."""
    if store.path == ':memory:': return None
    def run():
        try:
            if store.get('tidied') != TIDY: tidy(store, stopping, raw)
            for path in put_aside(store.path):
                if not stopping() and cleaned(path) and (a := store.get('put aside')) and a['file'] == path: store.set('put aside', dict(a, file=path + DONE))   # the page names this file to the owner
        except Exception: stopping() or os.path.exists(store.path) and traceback.print_exc()   # the next start tries it again
    t = threading.Thread(target=run, daemon=True, name='agentview tidy'); t.start(); return t

def room(path, times):
    """Is there room for so many more copies of this database, and SPARE besides? A vacuum writes a whole new one, first in the folder for temporary files and then in the -wal."""
    size = sum(os.path.getsize(path + x) for x in ('', '-wal') if os.path.exists(path + x)); return all(shutil.disk_usage(d).free > times * size + SPARE for d in (os.path.dirname(path) or '.', tempfile.gettempdir()))
def put_aside(path):
    """The damaged databases that were put aside beside this one. Also one of which only the -wal is left, because the program ended while it was deleted."""
    return sorted({p[:-4] if p.endswith(('-wal', '-shm')) else p for p in glob.glob(glob.escape(path) + '.damaged-*')})
def holds_old(path):
    """Can this database that was put aside hold keys from before version 0.2.0? The clean-up takes the table of the copies away."""
    try:
        with closing(sqlite3.connect(f'file:{urllib.parse.quote(path)}?mode=ro' + ('' if os.path.exists(path + '-wal') else '&immutable=1'), uri=True, timeout=1)) as db: return bool(db.execute("select 1 from sqlite_master where name in ('copy','body','fold')").fetchone())
    except sqlite3.Error: return True
DONE = '-cleaned'   # the end of the name of the new file
def away(path): [os.path.exists(path + x) and os.unlink(path + x) for x in ('', '-shm', '-wal')]
OWN = ('kv', 'act', 'note', 'moment', 'need', 'past')   # what only this file holds: nobody can make it again
def cleaned(path):
    """Takes the copies and the reading states out of a damaged database that was put aside. It is done on a second file. Only when everything of the owner stands in it, it gets its name, and then the first one goes. So one of them is whole at each moment, and an old -wal never meets the new file."""
    if path.endswith(DONE): return False
    if os.path.exists(path + DONE): away(path); return True   # the program ended while it deleted the old one
    if not holds_old(path) or not room(path, 3): return False
    new = path.replace('.damaged-', '.cleaning-'); count = lambda db: [db.execute(f'select count(*) from {t}').fetchone()[0] for t in OWN]
    drop = lambda: [os.path.exists(new + x) and os.unlink(new + x) for x in ('', '-wal', '-shm')]
    try:
        drop()
        for x in ('', '-wal'):
            if os.path.exists(path + x): shutil.copy2(path + x, new + x)
        with closing(sqlite3.connect(new, isolation_level=None, timeout=5)) as db:
            db.execute('pragma secure_delete=on'); had = count(db)
            for t in ('copy', 'body', 'fold'): db.execute(f'drop table if exists {t}')
            for i, b in db.execute('select id, body from act').fetchall(): db.execute('update act set body=? where id=?', (json.dumps(clean(json.loads(b)), ensure_ascii=False), i))
            db.execute('vacuum'); whole = db.execute('pragma quick_check(1)').fetchone()[0] == 'ok' and count(db) == had; db.execute('pragma wal_checkpoint(truncate)'); db.execute('pragma journal_mode=delete')
        if not whole: return False
        os.rename(new, path + DONE); away(path); return True
    except (sqlite3.Error, OSError, ValueError): return False
    finally: drop()
def left_behind(state):
    """What can still hold old keys in this folder, for `agentview status`."""
    out = [f'{p} is a damaged database that was put aside. It could not be cleaned, so it can still hold keys and passwords from before version 0.2.0. Agentview does not delete it, because your old settings and notes are in it. Delete it yourself when you do not need them' for n in ('agentview.db', 'collect.db') for p in put_aside(os.path.join(state, n)) if holds_old(p)]
    for p in (os.path.join(state, n) for n in ('agentview.db', 'collect.db')):
        try:
            with closing(sqlite3.connect(f'file:{urllib.parse.quote(p)}?mode=ro', uri=True, timeout=1)) as db: r = db.execute("select v from kv where k='tidied'").fetchone()
            if not (r and json.loads(r[0]) == TIDY): out.append(f'{p} can still hold old keys and passwords. ' + ('Agentview removes them after its start, which takes some minutes' if room(p, 2) else 'There is not enough free room on the disk to remove them. Make room and start Agentview again'))
        except sqlite3.Error: pass   # it is not there, or is damaged, which is said elsewhere
    return out

def tidy(store, stopping=lambda: False, raw=lambda *a: None):
    db = sqlite3.connect(store.path, isolation_level=None, timeout=20)
    try:
        db.execute('pragma secure_delete=on'); db.execute('pragma wal_autocheckpoint=0'); copied = [0]
        def steps(todo, do):
            """do(x) for each x, some of them in one transaction, with a rest after each."""
            todo = iter(todo); left = True
            while left:
                if stopping(): raise InterruptedError
                t = time.monotonic(); db.execute('begin immediate')
                try:
                    while left and time.monotonic() - t < STEP:
                        if (x := next(todo, None)) is None: left = False
                        else: do(x)
                    db.execute('commit')
                except BaseException: db.in_transaction and db.execute('rollback'); raise
                if time.monotonic() - copied[0] > .2: db.execute('pragma wal_checkpoint(passive)'); copied[0] = time.monotonic()   # from the -wal into the file, which holds up nobody
                time.sleep(max(.002, time.monotonic() - t))
        def put(q, old, new, *key):
            if new != old: db.execute(q, (new, *key, old))   # only when nobody wrote it meanwhile
        def fold(k):
            for s, in db.execute('select state from fold where sid=? and agent=?', k): put('update fold set state=? where sid=? and agent=? and state=?', s, json.dumps(R.keys_cleaned(json.loads(s))), *k)
        def act(k):
            for b, in db.execute('select body from act where id=?', k): put('update act set body=? where id=? and body=?', b, json.dumps(clean(json.loads(b)), ensure_ascii=False), *k)
        copies = db.execute("select count(*) from sqlite_master where name='copy'").fetchone()[0]; paths = [p for p, in db.execute('select distinct path from copy')] if copies else []
        drop = lambda p: db.execute('delete from copy where path=?', (p,))
        def orphans(): steps([h for h, in db.execute('select hash from body where hash not in (select hash from copy)')], lambda h: db.execute('delete from body where hash=? and not exists (select 1 from copy where copy.hash=body.hash)', (h,)))
        steps(db.execute('select sid, agent from fold').fetchall(), fold); steps(db.execute('select id from act').fetchall(), act)
        if copies: steps([p for p in paths if not C.is_code(p)], drop); orphans()   # what may never be kept goes first

        told, unsure, near = {}, set(), set(); last = db.execute('select max(seq) from event').fetchone()[0] or 0; at = [0]
        def events(k):
            sid, agent, n, b = k
            e = json.loads(b); base = e.get('cwd') or ''; new = e
            if e.get('file'): told.setdefault(os.path.basename(e['file']), set()).add((e['file'], os.path.normpath(e['file']) if e['file'][0] == '/' else None))
            if e.get('tool') == 'Bash':
                text = e.get('detail') or ''
                if len(text) > C.CUT:   # only its beginning and its end stand here
                    whole = (raw(dict(id=sid), agent, e, 'ref') or {}).get('command'); text = whole or text
                    if not whole: unsure.add(sid); near.add(base)
                for t, p in C.paths_in(C.expand(text), base): told.setdefault(t.rsplit('/', 1)[-1], set()).add((t, p if base or t[0] in '/~' else None))
            if e.get('out') and R.shut(e.get('tool'), {'command': e.get('detail')}, e.get('file'), None) == R.SECRETS: new = dict(new, out=R.MARK, shut=R.SECRETS)
            if e.get('answers'): new = dict(new, answers=clean(e['answers']))
            if new is not e: db.execute('update event set body=? where sid=? and agent=? and n=? and body=?', (json.dumps(new, ensure_ascii=False), sid, agent, n, b))
        while at[0] < last:
            rows = db.execute("select sid, agent, n, body, seq from event where seq>? and seq<=? order by seq limit 1000", (at[0], last)).fetchall()
            if not rows: break
            at[0] = rows[-1][4]; steps([r[:4] for r in rows if r[3].find('"k": "CALL"', 0, 200) >= 0], events)
        def copy(p):
            if not C.is_code(p) or not C.means(told.get(os.path.basename(p), ()), p, lambda x: False) and not any(C.inside(p, f) for f in near): return drop(p)   # no record names it
            for t, h, z in db.execute('select t, hash, z from copy join body using(hash) where path=?', (p,)).fetchall():
                x = C.clean(p, zlib.decompress(z).decode()); new = C.hash_of(x)
                if new != h: db.execute('insert or ignore into body values(?,?)', (new, zlib.compress(x.encode(), 6))); db.execute('update copy set hash=? where path=? and t=?', (new, p, t))
        near = {f for f in near if f} | {f for sid in unsure if '.' not in sid for x in store.folds(sid).values() if (f := x.get('cwd'))}   # the record of a long command is gone there, so nobody knows which files it named
        if copies: steps(paths, copy); orphans()
        store.tidied += 1
        if not room(store.path, 2): print(f'There is not enough free room on the disk to remove old keys from the bytes of {store.path}. The next start tries it again.', file=sys.stderr); return
        store.rows('pragma busy_timeout=60000'); db.execute('vacuum')   # an old key can stand in free places of the file, from an SQLite that did not overwrite what it deleted. Which one wrote the file, nobody knows. Other writers wait for this some seconds, once
        for _ in range(2): db.execute('pragma wal_checkpoint(passive)')   # the first one can wait seconds for the disk, and holds up nobody. The second one takes what was written meanwhile, so that the last step finds nothing to do
        db.execute('pragma busy_timeout=0')   # this step holds the lock while it waits for readers, and a reader can be one that waits for the lock
        while not stopping():
            if db.execute('pragma wal_checkpoint(truncate)').fetchone()[0] == 0: store.set('tidied', TIDY); return
            time.sleep(.05)
    except InterruptedError: pass
    finally: db.close(); store.rows('pragma wal_autocheckpoint=1000'); store.rows('pragma busy_timeout=5000')
