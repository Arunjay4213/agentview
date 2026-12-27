#!/usr/bin/env python3
"""What stands in the store: no password and no key, from no file and from no record, and copies only of files that the agents worked on. What an earlier version stored is gone from the files on the disk. The code view shows the same as before. Everything is invented."""
import glob, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.makedirs(os.path.expanduser('~/.cache'), exist_ok=True)
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = os.path.realpath(tempfile.mkdtemp(prefix='agentview-store-', dir=os.path.expanduser('~/.cache')))   # not in /tmp: a folder there is a scratch folder
os.environ.update(AGENTVIEW_STATE=D + '/state', HOME=D + '/home', CLAUDE_CONFIG_DIR=D + '/none'); [os.makedirs(D + x) for x in ('/state', '/home')]
OPENED = set(); sys.addaudithook(lambda what, a: OPENED.add(a[0]) if what == 'open' and isinstance(a[0], str) else None)   # every file that this program opens
from invented import MIN, NOW, Session, live
from agentview import codeview, remote as L, sources
from agentview.app import App
from agentview.mind import Model
from agentview.thinker import Thinker
from agentview.records import Fold
from agentview.store import Store
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:600], 'should be', str(right)[:300])
def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f: f.write(t)
def until(f, s=20):
    end = time.time() + s
    while not f() and time.time() < end: time.sleep(.05)
    return bool(f())
def on_disk(path, *what): return [x for x in what if any(x in open(f, 'rb').read() for f in (path, path + '-wal') if os.path.exists(f))]   # the bytes in the files, not what a query says
KEY = 'sk-ant-' + 'q7Rz' * 9; PART = b'q7Rzq7Rz'; WORD = 'violet-Harbor-93'
def kept(store): return {p[len(W) + 1:]: [zlib.decompress(z).decode() for z, in store.rows('select z from copy join body using(hash) where path=? order by t', p)] for p, in store.rows('select distinct path from copy')}
def claims(sid): return [dict(id='t1', title='', agents=[], spans=[(sid, 0, 1 << 60)], placed=[], lost=[], steps=[]), dict(id='t2', title='', agents=['nobody'], spans=[], placed=[], lost=[], steps=[])]
try:
    # -- copies: only of what the agents work on, cleaned, and never from a file for secrets
    A, W, db = D + '/A', D + '/home/shop', D + '/one.db'
    put(W + '/price.py', 'from tax import add_tax\n\ndef price(x):\n    return add_tax(x)\n'); put(W + '/tax.py', 'def add_tax(x):\n    return x * 1.2\n'); put(W + '/diary.md', f'Nobody works on this. {KEY}\n')
    put(W + '/mail.toml', f'server = "one"\nkey = "{KEY}"\npassword = "{WORD}"\n'); put(W + '/fruit/a.py', 'n = 1\n'); put(W + '/fruit/b.py', 'n = 1\n')
    closed = [f'{W}/{f}' for f in ('.env', '.env.local', 'prod.env', 'server.key', 'credentials.json', 'secrets.yaml', 'secrets/pay.toml', 'api_keys.json', 'token.txt')]
    for f in closed: put(f, f'STRIPE={WORD}\n{KEY}\n')
    for f in glob.glob(W + '/**/*.*', recursive=True): os.utime(f, (NOW / 1000 - 36_000,) * 2)
    s = Session(A, W); s.ask(NOW - 60 * MIN, 'Sell with tax.'); s.tool(NOW - 55 * MIN, NOW - 55 * MIN + 100, 'Read', file_path=W + '/tax.py'); live(A, s, 'busy')
    for f in closed: s.tool(NOW - 54 * MIN, NOW - 54 * MIN + 100, 'Bash', out=f'STRIPE={WORD}\n{WORD}\n{KEY}', command=f'cat {f}', description='Look'); s.tool(NOW - 54 * MIN, NOW - 54 * MIN + 100, 'Read', out=f'1\t{WORD}\n2\t{KEY}', file_path=f)
    store = Store(db); home = sources.Home(A, store); codes = codeview.CodeView(store, home); OPENED.clear()
    def look():
        home.scan(); store.flush(); ws = [dict(p, local=True, machine='') for p in home.pictures()]
        for _ in range(3): codes.copies.next.clear(); codes.look(ws)
        return ws
    look(); now = int(time.time() * 1000)
    def run(command, *files):
        t = int(time.time() * 1000); [put(f'{W}/{f}', x) for f, x in files]; s.tool(t - 200, t + 200, 'Bash', command=command, description='Change'); time.sleep(.3); look()
    run("sed -i 's/add_tax(x)/add_tax(x + 1)/' price.py", ('price.py', 'from tax import add_tax\n\ndef price(x):\n    return add_tax(x + 1)\n'))
    run("sed -i 's/one/two/' mail.toml", ('mail.toml', f'server = "two"\nkey = "{KEY}"\npassword = "{WORD}"\n'))
    run("sed -i 's/1/2/' fruit/*.py", ('fruit/a.py', 'n = 2\n'), ('fruit/b.py', 'n = 2\n')); put(W + '/diary.md', f'Still nobody. {KEY}\n'); look()
    t = int(time.time() * 1000); s.tool(t, t + 100, 'Read', out='n = 2', file_path=W + '/fruit/a.py'); s.say(t + 200, 'Done.'); ws = look(); have = kept(store)
    want('copies only of files that the agents worked on', sorted(have), ['fruit/a.py', 'mail.toml', 'price.py', 'tax.py'])
    want('a file that is read only after a command had changed it has both texts', have.get('fruit/a.py'), ['n = 1\n', 'n = 2\n'])
    want('the secrets of a copied file are not in its copies', [x for x in have.get('mail.toml', []) if KEY in x or WORD in x] or len(have.get('mail.toml', [])), 2)
    want('files for secrets are never opened', sorted(OPENED & set(closed)), [])
    d = codes.task('k', ws, claims(s.id), 't1'); fs = {f['name']: f for f in d['files']}
    line = lambda t, i: (t.split('\n') + [''] * 9)[i]
    want('the text before a change that a command made', {n: (line(f['before'], i), line(f['after'], i)) for n, i in (('price.py', 3), ('mail.toml', 0), ('fruit/a.py', 0)) if (f := fs.get(n))}, {'price.py': ('    return add_tax(x)', '    return add_tax(x + 1)'), 'mail.toml': ('server = "one"', 'server = "two"'), 'fruit/a.py': ('n = 1', 'n = 2')})
    want('a name that is defined in a file that nobody changed', [(x['name'], 'def add_tax' in x['text']) for x in d['around']], [('tax.py', True)])
    want('no secret on the page of the code', [x for x in (KEY, WORD) if x in json.dumps(d)], [])

    # -- records and what the owner types
    s.ask(NOW + 1000, f'Use {KEY} for the shop.'); s.w(NOW + 2000, 'user', message=dict(role='user', content=f'<task-notification><task-id>b1</task-id><status>completed</status><summary>Ran {KEY}</summary></task-notification>'), origin={'kind': 'task-notification'})
    s.tool(NOW + 3000, NOW + 3100, 'AskUserQuestion', data=dict(answers={f'Is {KEY} right?': 'yes'}), questions=[dict(question=f'Is {KEY} right?', header='Key', options=[dict(label='yes', description='')], multiSelect=False)])
    s.tool(NOW + 4000, NOW + 4100, 'Read', file_path=f'{W}/{KEY}.md'); s.tool(NOW + 4200, NOW + 4300, 'Write', data=dict(type='create', filePath=f'{W}/{KEY}.md', content='x'), file_path=f'{W}/{KEY}.md', content='x'); s.say(NOW + 5000, f'It is {KEY}.'); app = App(home, store, '', Thinker(store, Model('/bin/false')), opener=False); app.tick()
    app.ask(dict(question=f'Is {KEY} still right?'))
    app.tick(); store.flush(); want('no secret in the files of the store', on_disk(db, PART, WORD.encode()), [])
    rows = {t: [str(r) for r in store.rows(f'select * from {t}')] for t in ('event', 'fold', 'act', 'kv', 'note', 'moment', 'need')}; want('and where it would stand', [t for t, rs in rows.items() if any(PART.decode() in r or WORD in r for r in rs)], [])
    want('the same words for the third time are still known as a script', [s.ask(NOW + (10 + i) * 1000, f'Go on with {KEY} please, it is the next round.') for i in range(3)] and home.scan() and [e['via'] for e in store.events(s.id, kinds=('ASK',)) if 'next round' in e['text']], ['AUTO'] * 3)

    # -- what an earlier version left behind
    state = Fold('').s
    def old(path, how):
        """A store as an earlier version left it, on a computer whose SQLite overwrites what it deletes (page) or does not (collect): raw copies, raw words, freed pages and a -wal."""
        store = Store(path); d = store.db; d.execute(f"pragma secure_delete={'on' if how == 'page' else 'off'}"); codeview.C.Copies(store); d.execute("delete from kv where k='tidied'"); sid = 'an-older-session'
        for i, (f, x) in enumerate([('price.py', 'old = 1\n'), ('price.py', 'old = 2\n'), ('mail.toml', f'key = "{KEY}"\n'), ('mail.toml', f'a = 1\nkey = "{KEY}"\n'), ('nobody.md', f'{WORD} {KEY}'), ('secrets.yaml', KEY), ('gone.md', f'gone {KEY}')]):
            x += ''.join(f'# line {i} {j}\n' for j in range(3000)); z = zlib.compress(x.encode(), 6); blobs.append((f, z[60:120])); d.execute('insert into body values(?,?)', (f'h{i}', z)); d.execute('insert into copy values(?,?,?)', (f'{W}/{f}', NOW - (90 - i) * MIN, f'h{i}'))
        d.execute("delete from copy where path like '%gone.md'"); d.execute("delete from body where hash='h6'")   # its bytes stay in free pages
        d.execute('insert or replace into fold values(?,?,?)', (sid, '', json.dumps(dict(state, cwd=W, heads={f'Use {KEY}'[:30]: [dict(n=1, text='Use [secret removed] for the shop.')]}, last_note=f'b1:completed:Ran {KEY}', filler='y' * 30000))))
        e = lambda n, **k: d.execute('insert into event values(?,?,?,?,?,?,?)', (sid, '', n, n, NOW - 80 * MIN + n, 'CALL', json.dumps(dict(n=n, seq=n, t=NOW - 80 * MIN + n, k='CALL', agent='', status='OK', **k))))
        e(1, tool='Bash', detail='sed -i s/1/2/ price.py mail.toml', file=None, out=''); e(2, tool='Read', detail='', file=W + '/token.txt', out=f'1\t{WORD}'); e(3, tool='Read', detail='', file=W + '/price.py', out='old = 2'); store.log('ASKED', question=f'Is {KEY} right?')
        d.execute('pragma wal_autocheckpoint=0'); store.set('x', 1); shutil.copy(path, path + '.copy'); shutil.copy(path + '-wal', path + '.copy-wal'); d.close(); [os.path.exists(path + x) and os.unlink(path + x) for x in ('', '-wal', '-shm')]; os.rename(path + '.copy', path); os.rename(path + '.copy-wal', path + '-wal')
        want(f'the invented store holds them at first ({how})', len(on_disk(path, PART, WORD.encode(), *(z for f, z in blobs if f != 'gone.md'))) >= 8, True)
    for how in ('page', 'collect'):
        blobs = []; path = f'{D}/{how}.db'; old(path, how); s2 = Store(path); home2 = sources.Home(A, s2); home2.scan()
        if how == 'page': a2 = App(home2, s2, opener=False); go, stop = a2.run, lambda: (setattr(a2, 'stopping', True), a2.wake.set())
        else: a2 = L.Collector(home2); go, stop = a2.run, a2.stop
        th = threading.Thread(target=go, daemon=True); th.start(); gone = until(lambda: not on_disk(path, PART, WORD.encode(), *(z for f, z in blobs if f != 'price.py')), 12); want(f'what was stored before is gone from the disk ({how})', gone or [x if x in (PART, WORD.encode()) else next(f for f, z in blobs if z == x) for x in on_disk(path, PART, WORD.encode(), *(z for f, z in blobs if f != 'price.py'))], True)
        if gone: got = kept(s2); want(f'the earlier texts of files that an agent worked on stay, cleaned ({how})', ([x.split('\n')[0] for x in got.get('price.py', [])][:2], [x.split('\n')[0] for x in got.get('mail.toml', [])][:2], sorted(got)), (['old = 1', 'old = 2'], ['key = "[secret removed]"', 'a = 1'], ['fruit/a.py', 'mail.toml', 'price.py', 'tax.py'] if 'tax.py' in got else ['mail.toml', 'price.py']))
        stop(); th.join(5)

    # -- the clean-up does not throw away what an agent worked on, and nothing comes back after it
    from agentview import tidy
    A, W = D + '/A2', D + '/home/long'; [put(f'{W}/{f}', x) for f, x in (('diary.md', 'Nobody one\n'), ('tail.py', 't = 1\n'), ('lost/far.py', 'f = 1\n'))]; [os.utime(f'{W}/{f}', (NOW / 1000 - 36_000,) * 2) for f in ('diary.md', 'tail.py', 'lost/far.py')]
    long = lambda f: "python3 - <<'E'\n" + ''.join(f'print({i})  # some words to make it long\n' for i in range(120)) + f'E\nsed -i s/1/2/ {f}\n' + "echo '" + 'z ' * 600 + "'"
    s = Session(A, W); s.ask(NOW - 60 * MIN, 'Sell.'); s.tool(NOW - 54 * MIN, NOW - 54 * MIN + 100, 'Bash', command=long('tail.py'), description='Change'); live(A, s, 'busy'); lost = Session(A, W + '/lost'); lost.ask(NOW - 60 * MIN, 'Look.'); lost.tool(NOW - 54 * MIN, NOW - 54 * MIN + 100, 'Bash', command=long('far.py'), description='Change'); live(A, lost, 'idle')
    st = Store(D + '/long.db'); codeview.C.Copies(st); st.rows("delete from kv where k='tidied'")
    for i, (f, x) in enumerate([('diary.md', 'Nobody one\n'), ('tail.py', 't = 0\n'), ('tail.py', 't = 1\n'), ('lost/far.py', f'f = 0\nkey = "{KEY}"\n')]): st.rows('insert into body values(?,?)', f'h{i}', zlib.compress(x.encode(), 6)); st.rows('insert into copy values(?,?,?)', f'{W}/{f}', int(os.stat(f'{W}/{f}').st_mtime * 1000) - (1000 if i == 1 else 0), f'h{i}')
    home = sources.Home(A, st); codes = codeview.CodeView(st, home); store = st; look(); os.unlink(lost.f.name); home.works.pop(lost.id); tidy.tidy(st, raw=codes.raw)
    right = {'tail.py': ['t = 0\n', 't = 1\n'], 'lost/far.py': ['f = 0\nkey = "[secret removed]"\n']}
    want('a file whose name stands in the middle of a long command keeps its copies, also when the record is gone', kept(st), right)
    put(W + '/diary.md', 'Nobody two\n'); look(); want('a file that no agent touched is not copied again after the clean-up', kept(st), right)
    codes = codeview.CodeView(st, home); put(W + '/diary.md', 'Nobody three\n'); look(); want('nor after a restart', kept(st), right)
    t = int(time.time() * 1000); put(W + '/diary.md', 'An agent\n'); s.tool(t, t + 50, 'Bash', command='sed -i s/x/y/ diary.md', description='Change'); look(); want('and when a record names it then, it is there with the text before', kept(st).get('diary.md'), ['Nobody three\n', 'An agent\n'])

    # -- keys in free places, which an SQLite left there that did not overwrite. No room for a vacuum. A damaged database that was put aside
    os.makedirs(D + '/free'); path = D + '/free/agentview.db'; st = Store(path); st.db.execute('pragma secure_delete=off')
    for i in range(1500): st.db.execute('insert or replace into fold values(?,?,?)', (f's{i * 7 % 60}', '', json.dumps(dict(state, last_note='b:completed:' + KEY, filler='y' * (i * 37 % 2500)))))
    st.set('note', 'mine'); st.log('SEND', act=dict(id='x', work='s1', said='go on')); st.rows("delete from kv where k='tidied'"); real = shutil.disk_usage; shutil.disk_usage = lambda p: real(p)._replace(free=1_000_000)
    tidy.tidy(st); want('without room it is tried again at the next start', (st.get('tidied'), 'not enough free room' in str(tidy.left_behind(D + '/free'))), (None, True)); shutil.disk_usage = real; tidy.tidy(st); want('no key is left in free places', (st.get('tidied'), on_disk(path, PART)), (1, [])); want('and nothing is told any more', tidy.left_behind(D + '/free'), [])
    codeview.C.Copies(st); st.rows('insert into body values(?,?)', 'h', PART); st.rows('insert into copy values(?,?,?)', '/x.py', 1, 'h'); st.db.execute('pragma wal_checkpoint(truncate)'); os.makedirs(D + '/aside'); live_ = D + '/aside/agentview.db'; good, broken = live_ + '.damaged-2026-01-01-000000', live_ + '.damaged-2026-01-02-000000'; shutil.copy(path, good); put(broken, 'no database ' + PART.decode()); st2 = Store(live_)
    want('both are told of', len(tidy.left_behind(D + '/aside')), 2); th = tidy.begin(st2); th.join(20); d = sqlite3.connect(good + '-cleaned'); want('the first file is gone', os.path.exists(good), False); want('the copies are gone from a database that was put aside, and what the owner did is there', (on_disk(good + '-cleaned', PART), d.execute("select v from kv where k='note'").fetchone(), d.execute('select count(*) from act').fetchone()), ([], ('"mine"',), (1,)))
    said = tidy.left_behind(D + '/aside'); want('one that cannot be opened stays as it was, and is told of', (len(said), broken in str(said), open(broken).read(), sorted(os.listdir(D + '/aside'))[-1]), (1, True, 'no database ' + PART.decode(), os.path.basename(broken)))
    # -- the program ends at any place while it puts the cleaned file into its place: one whole file with everything of the owner is always there
    seen = set()
    for stop in range(12):
        box = D + f'/kill{stop}'; os.makedirs(box); one = box + '/agentview.db.damaged-2026-01-01-000000'; s3 = Store(box + '/x.db'); codeview.C.Copies(s3); s3.db.execute('pragma wal_autocheckpoint=0'); s3.set('note', 'mine'); s3.rows('insert into body values(?,?)', 'h', PART); shutil.copy(box + '/x.db', one); shutil.copy(box + '/x.db-wal', one + '-wal')
        go = f"import sys, os; sys.path.insert(0, {ROOT!r}); from agentview import tidy; n = [0]; real = os.unlink, os.rename\ndef at(f):\n    def g(*a):\n        n[0] += 1\n        if n[0] > {stop}: os._exit(9)\n        return f(*a)\n    return g\nos.unlink, os.rename = map(at, real); tidy.cleaned({one!r})"
        code = subprocess.run([sys.executable, '-c', go]).returncode; seen.add(code)
        for p in tidy.put_aside(box + '/agentview.db'): tidy.cleaned(p)   # the next start
        left = [p for p in tidy.put_aside(box + '/agentview.db')]; d = sqlite3.connect(left[0]); want(f'ended at place {stop}', (len(left), d.execute("select v from kv where k='note'").fetchone(), d.execute('pragma quick_check').fetchone(), on_disk(left[0], PART), sorted(os.path.basename(x) for x in glob.glob(box + '/*damaged*')) == [os.path.basename(one) + '-cleaned']), (1, ('"mine"',), ('ok',), [], True)); d.close()
    want('some were ended and some were not', seen, {0, 9})
finally: shutil.rmtree(D)
print('store:', 'all right' if not bad else bad); sys.stdout.flush(); os._exit(bool(bad))
