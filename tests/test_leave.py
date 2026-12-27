#!/usr/bin/env python3
"""A folder that is left out, by `agentview set leave-out` or by a file .agentview-ignore: its sessions and its files are not read, not stored, not shown, not sent to the small model and not sent to the other computer. Left out later, taken back, a folder inside of a shown one, and the setting of the second computer. Everything is invented."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, zlib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.makedirs(os.path.expanduser('~/.cache'), exist_ok=True)
D = os.path.realpath(tempfile.mkdtemp(prefix='agentview-leave-', dir=os.path.expanduser('~/.cache')))   # not in /tmp: a folder there is a scratch folder
os.environ.update(AGENTVIEW_STATE=D + '/state', HOME=D + '/home', CLAUDE_CONFIG_DIR=D + '/none'); H = D + '/home'; [os.makedirs(x) for x in (D + '/state', H)]
OPENED = set(); sys.addaudithook(lambda what, a: OPENED.add(a[0]) if what in ('open', 'os.scandir', 'os.listdir') and isinstance(a[0], str) else None)
from invented import MIN, NOW, Session, live
from agentview import remote as L, sources
from agentview.app import App
from agentview.mind import Model
from agentview.store import Store
from agentview.thinker import Thinker
bad = []
def want(what, got, right=True):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:700], 'should be', str(right)[:300])
def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f: f.write(t)
def until(f, s=20):
    end = time.time() + s
    while not f() and time.time() < end: time.sleep(.1)
    return bool(f())
def on_disk(path, *what): return [x for x in what if any(x.encode() in open(f, 'rb').read() for f in (path, path + '-wal') if os.path.exists(f))]
def tables(store, *what):
    """Where one of these words stands in the store, also in what is compressed."""
    store.flush(); out = set()
    for t, in store.rows("select name from sqlite_master where type='table'"):
        for r in store.rows(f'select * from {t}'):
            for x in r:
                try: x = zlib.decompress(x).decode() if isinstance(x, bytes) else str(x)
                except zlib.error: x = ''
                out |= {(t, w) for w in what if w in x}
    return sorted(out)
def set_(value, state=D + '/state'): return subprocess.run([sys.executable, '-m', 'agentview', 'set', 'leave-out', value], cwd=ROOT, env=dict(os.environ, AGENTVIEW_STATE=state), capture_output=True, text=True).stdout
early = "import json, os, sys, time; time.monotonic = lambda: .5; sys.path.insert(0, sys.argv[1]); from agentview import private as P; os.makedirs(P.state_name(), exist_ok=True); json.dump(dict(folders=['/x/private']), open(P.setting_file(), 'w')); print(P.left_out('/x/private/diary'), P.left_out('/x/open'))"
want('the setting counts from the first moment on, also when the steady clock begins at 0', subprocess.run([sys.executable, '-c', early, ROOT], env=dict(os.environ, AGENTVIEW_STATE=D + '/early'), capture_output=True, text=True).stdout.split(), ['True', 'False'])
FRESH = 11   # seconds until a new file .agentview-ignore must be seen
A, W, P = D + '/A', H + '/shop', H + '/private'; IN, IN2 = W + '/family', W + '/later'   # IN: lies inside of the folder of a shown session
SAID, CODE, MIXED, LATER = 'crocus-one', 'crocus_two', 'crocus-three', 'crocus-four'
def session(folder, ask, say, *tools, state='idle'):
    s = Session(A, folder); s.ask(NOW - 60 * MIN, ask)
    for i, (name, out, more) in enumerate(tools): s.tool(NOW - (50 - i) * MIN, NOW - (50 - i) * MIN + 500, name, out=out, **more)
    s.say(NOW - 5 * MIN, say); live(A, s, state); return s
try:
    log, cmd = D + '/asked', D + '/claude-stand-in'; open(log, 'w').close()   # a stand-in for `claude` that writes down what it gets
    with open(cmd, 'w') as f: f.write(f'#!/bin/sh\n(printf "%s\\n" "$@"; cat) >> {log}\necho "Not now" >&2\nexit 1\n')
    os.chmod(cmd, 0o755); asked = lambda *what: [w for w in what if w in open(log).read()]
    put(P + '/diary.py', f'{CODE} = 1\n'); put(W + '/price.py', 'def price(x):\n    return add_tax(x)\n'); put(IN + '/names.py', f'def add_tax(x):\n    return x  # {MIXED}\n'); put(IN + '/.agentview-ignore', ''); put(IN2 + '/plan.md', f'# {LATER}\n'); put(IN2 + '/tax.py', f'def add_tax(x):\n    return x * 2  # {LATER}\n')
    set_(P)
    p = session(P, f'Write about {SAID}.', f'It is about {SAID} now.', ('Write', 'ok', dict(file_path=P + '/diary.py', content=f'{CODE} = 1\n')), ('Bash', CODE, dict(command='cat diary.py', description=f'Look at {SAID}')))
    s = session(W, 'Sell with tax.', 'It sells. See later/plan.md and family/names.py. Shall I go on?', ('Read', 'def price', dict(file_path=W + '/price.py')), ('Read', MIXED, dict(file_path=IN + '/names.py')), ('Bash', MIXED, dict(command='cat family/names.py', description='Look')), ('Bash', MIXED, dict(command='cd family && ls && cat names.py', description='Look there')), ('Write', 'ok', dict(file_path=IN + '/more.py', content=f'x = "{MIXED}"\n')), ('Bash', 'ok', dict(command=f"cat > family/note.txt <<'E'\n{MIXED}\nE", description='Note')),
        ('Read', LATER, dict(file_path=IN2 + '/plan.md')), ('Bash', LATER, dict(command='cat later/tax.py', description='Look at the tax')), ('Edit', 'ok', dict(file_path=W + '/price.py', old_string='add_tax(x)', new_string='add_tax(x) + 1')))
    s2 = Session(A, W); s2.ask(NOW - 30 * MIN, 'Count the fruit.'); s2.head = dict(s2.head, cwd=IN); s2.ask(NOW - 29 * MIN, f'Here I say {MIXED}.'); s2.say(NOW - 28 * MIN, f'And I answer {MIXED}.'); s2.head = dict(s2.head, cwd=W); s2.say(NOW - 27 * MIN, 'The fruit is counted.')
    for f in (IN + '/names.py', IN + '/more.py'): os.path.exists(f) or put(f, f'x = "{MIXED}"\n')
    db = D + '/a.db'; store = Store(db); store.set('small model', 'on'); store.set('looked', NOW - 90 * MIN); app = App(sources.Home(A, store), store, '', Thinker(store, Model(cmd)), opener=False); app.pages = 1; OPENED.clear()
    def look(n=8, app=app):
        for _ in range(n): app.home.works and [setattr(w, 'next_read', min(w.next_read, 1)) for w in app.home.works.values()]; app.tick(); time.sleep(.1)
    def page(app=app):
        """Everything that the page can get, as one text."""
        get, out = app.actions()['read'], [app.body]
        for g in json.loads(app.body)['projects']:
            d = get['/read/project'](dict(pid=g['pid'])); out.append(d)
            for t in d.get('tasks', []): out += [get[x](dict(pid=g['pid'], task=t['id'])) for x in ('/read/task', '/read/code')]
            out.append(get['/read/changed'](dict(pid=g['pid'])))
        for w in [w['id'] for w in app.works]:
            out += [get['/read/work'](dict(id=w)), get['/read/talk'](dict(id=w))]
            for e in app.store.events(w):
                for path in ('/read/diff', '/read/around'):
                    try: out.append(get[path](dict(id=w, n=e['n'], agent='')))
                    except (KeyError, TypeError, ValueError): pass
            for f in (IN + '/names.py', 'family/names.py', 'names.py', IN + '/', 'family/', W + '/', P + '/diary.py', P + '/'):
                try: out.append(get['/read/thing'](dict(id=w, path=f)))
                except (KeyError, ValueError): pass
        return json.dumps(out, ensure_ascii=False)
    look(); text = page(); all_ = (SAID, CODE, MIXED)
    want('the shown sessions are there', sorted(w['id'] for w in app.works), sorted([s.id, s2.id]))
    want('not on the page', [w for w in all_ if w in text], []); want('not in the store', tables(store, *all_), []); want('not in its files', on_disk(db, *all_), [])
    want('the model was asked, and got nothing of it', (until(lambda: 'Sell with tax' in open(log).read()), asked(*all_)), (True, []))
    want('no file there was opened, and no folder listed further than for its name', sorted(x for x in OPENED if x.startswith((IN + '/', P))), [])
    want('the steps there are still counted', len([e for e in store.events(s.id) if e['k'] == 'CALL']), 9); want('the rest of the page is there', ('price.py' in text, LATER in text, 'The fruit is counted' in text), (True, True, True))
    for f in ('price.py', 'later/tax.py'): put(f'{W}/{f}', open(f'{W}/{f}').read() + '# more\n')
    look(3); want('copies', [r[0][len(H):] for r in store.rows("select distinct path from copy where path like ? or path like ?", IN + '/%', P + '/%')], [])

    # -- left out later, by both ways
    store.log('SEND', act=dict(id='x', work=s2.id, said='go on')); store.set_note(s2.id, 'BOARD', NOW, 0, dict(title='Fruit of the shop', headline='', threads=[])); store.set_note('the-project', 'TASKS', NOW, 0, dict(name='Shop', tasks=[dict(id='t1', name='Fruit', items=['a'], steps=[], state='DONE')], ids={'a': dict(work=s2.id)})); store.set_note('the-project', 'CODE:t1', NOW, 0, dict(about='Fruit code'))
    before = [r[0] for r in store.rows('select t from past')]; want('an earlier picture was kept', len(before) > 0 and 'later' in str(tables(store, 'later')))
    put(IN2 + '/.agentview-ignore', ''); time.sleep(FRESH); look(); text = page()
    want('a folder in a shown one, left out later: not on the page', LATER in text, False); want('its texts are not in the store any more', tables(store, LATER), []); want('and not in the files', on_disk(db, LATER), []); want('its session stays', s.id in [w['id'] for w in app.works])
    n = len(open(log).read()); set_(f'{P}:{W}'); time.sleep(3); look(); text = page()
    want('a whole folder, left out later: not on the page', [x for x in ('Sell with tax', 'fruit', 'Fruit', s.id, s2.id) if x in text], []); want('nothing of it is in the store', tables(store, 'Sell with tax', 'Fruit', 'price.py'), []); want('nor in the files', on_disk(db, 'Sell with tax', 'fruit is counted', 'Fruit code'), []); n = len(open(log).read()); look(4); want('and the model hears nothing more', len(open(log).read()) - n, 0)
    top = store.seq; store.db.close(); store = Store(db); want('no number is given twice after that', store.seq >= top); app = App(sources.Home(A, store), store, '', opener=False); look(3, app); want('the same after a restart', [w['id'] for w in app.works], [])

    # -- taken back
    os.unlink(IN2 + '/.agentview-ignore'); set_(P); time.sleep(FRESH); look(6, app); text = page(app)
    want('taken back, it is read again', (sorted(w['id'] for w in app.works) == sorted([s.id, s2.id]), LATER in text, 'Sell with tax' in text), (True, True, True)); want('what is still left out stays away', [w for w in all_ if w in text], [])
    shutil.rmtree(IN); time.sleep(FRESH); look(3, app); want('a left out folder that was deleted is not taken back by that', [w for w in all_ if w in page(app)] + tables(store, *all_), [])
    os.makedirs(H + '/links'); os.symlink(P, H + '/links/p'); q = session(H + '/links/p', f'Over a link: {SAID}.', f'Yes, {SAID}.'); look(3, app); want('a folder that is reached through a link', [w['id'] for w in app.works if w['id'] == q.id] + tables(store, SAID), [])
    new = Session(A, P); new.title('ai-title', 'A new one'); look(2, app); new.ask(NOW, f'More {SAID}.'); look(3, app); want('a session that begins there now', tables(store, SAID), [])
    old = Store(D + '/old.db'); old.set('left out', [H + '/x']); old.db.close(); os.path.exists(D + '/state/left-out.json') and os.unlink(D + '/state/left-out.json'); time.sleep(2.1); old = Store(D + '/old.db'); want('the setting of an earlier version is taken over', f'leave-out: {H}/x' in subprocess.run([sys.executable, '-m', 'agentview', 'set'], cwd=ROOT, env=os.environ, capture_output=True, text=True).stdout); set_('none')

    # -- leaving out one folder changes nothing of the others
    from agentview import projects; from agentview.store import AGAIN
    for name in ('compared', 'first start'):   # first start: nothing was compared before, as after the update
        A, W = f'{D}/A-{name}', f'{H}/toys-{name[:5]}'; IN = W + '/family'; os.makedirs(IN); st = Store(f'{D}/{name}.db'); app = App(sources.Home(A, st), st, '', opener=False); far_name = IN + '/names.py'
        one, two, three, old, gone_ = [session(W, f'{x} it.', f'{x} is done.', *(('Read', 'x', dict(file_path=f)) for f in fs)) for x, fs in (('Glue', [far_name, W + '/a.py']), ('Saw', [W + '/b.py']), ('Paint', [W + '/c.py']), ('Drill', [far_name, W + '/d.py']), ('Weigh', []))]
        gone_.f.close(); os.unlink(gone_.f.name); gone_ = session(IN, 'Weigh them.', 'Weighed.'); look(app=app) if name == 'compared' else [app.home.scan() for _ in range(3)]
        for x in (one, two, old, gone_): st.log('SEND', act=dict(id=x.id[:4], work=x.id, said='go on'))
        st.log('SEND', act=dict(id='y', work=two.id, said=f'look at what {gone_.id} did, and {one.id}')); st.log('SEND', act=dict(id='z', work=two.id, said=f'read {far_name}')); st.set('dismissed', [f'{x.id}:q1' for x in (one, two, old, gone_)]); st.set('put_projects', {'~/toys': NOW, f'/tmp/scratch/{gone_.id}/tries': NOW}); st.set('closed_tasks', {'~/toys': {'t1': 5, 't2': 6}})
        note = lambda *ts: (dict(tasks=[dict(name=n, items=list(i), steps=[], state='DONE') for n, *i in ts], about='a', now='b', next='c'), {'o1': dict(work=gone_.id, ask=1, t=1), 'o2': dict(work=two.id, ask=1, t=2), 'o3': dict(work=one.id, ask=1, t=3)})
        new, ids_ = note(('Weigh', 'o1'), ('Saw and glue', 'o2', 'o3')); st.set_note('~/toys', 'TASKS', 1, 0, dict(projects.keep_ids(new, ids_, None), ids=ids_)); st.set_note(two.id + '/h1', 'BOARD', 1, 0, dict(title='A helper', headline='', threads=[]))
        st.flush(); old.f.close(); os.unlink(old.f.name); set_(IN); time.sleep(2.2)
        if name != 'compared': st.db.close(); st = Store(f'{D}/{name}.db')
        app = App(sources.Home(A, st), st, '', opener=False) if name != 'compared' else app; look(app=app); acts = [json.loads(b)['act'] for b, in st.rows("select body from act where kind='SEND' order by id")]
        want(f'what was sent stays, but for the session of that folder and a text that names it ({name})', [(a['id'], IN in a['said']) for a in acts], [(one.id[:4], False), (two.id[:4], False), (old.id[:4], False), ('y', False), ('z', False)]); want(f'a line of another session that only mentions an id is the same ({name})', gone_.id in acts[3]['said'])
        want(f'the marks of the owner stay ({name})', (st.get('dismissed'), len(st.get('put_projects')), st.get('closed_tasks')), ([f'{x.id}:q1' for x in (one, two, old)], 2, {'~/toys': {'t1': 5, 't2': 6}}))
        want(f'a session of which the file is gone keeps all but the step there ({name})', [e.get('text') or e['title'] for e in st.events(old.id)][:1] + [e['title'] for e in st.events(old.id, kinds=('CALL',))], ['Drill it.', 'A step in a folder that is left out', f'Read {W}/d.py']); want(f'the name of the folder is in no event any more ({name})', st.rows('select count(*) from event where instr(body, ?)', IN + '/')[0][0], 0)
        t = st.note('~/toys', 'TASKS'); want(f'the list of the tasks stays without that session ({name})', [(x['id'], x['items']) for x in t['tasks']], [('t2', ['o2', 'o3'])]); new, ids_ = note(('Weigh', 'o1'), ('Something', 'o1')); want(f'no number of a task is given twice ({name})', [x['id'] for x in projects.keep_ids(new, ids_, t)['tasks'] if x['name'] != 'Saw and glue'], ['t3', 't4']); want(f'and the note of a helper of another session ({name})', bool(st.note(two.id + '/h1', 'BOARD')))
        past = json.loads(st.past(1 << 60)[1]); want(f'the earlier pictures still show the others ({name})', two.id in str(past['works'] if name == 'compared' else [two.id])); set_('none'); time.sleep(2.2); look(app=app); want(f'taken back, the same things are there ({name})', (len(st.rows('select 1 from act')), len(st.events(one.id)), len(st.events(old.id))), (5, 4, 4)); st.db.close()

    # -- an earlier picture, when two sessions of a project go one after the other, in both orders
    a, b, c_ = (f'{n}1111111-aaaa-4aaa-8aaa-111111111111' for n in '123'); from agentview.store import picture_without
    def picture(*ids): return dict(works=[dict(id=x) for x in ids], projects=[dict(name='Shop', works=list(ids), about='Taxes', leads={x: {} for x in ids}, tasks=[dict(title='Task of ' + x[0], works=[x], agents=[[x, 3]]) for x in ids])])
    for first, second in ((a, b), (b, a)):
        want('nothing stays of a project that had only these', picture_without(picture_without(picture(a, b), first), second), dict(works=[], projects=[])); d = picture_without(picture_without(picture(a, b, c_), first), second)['projects'][0]; want('the third session keeps its project and its task', (d['works'], list(d['leads']), d['tasks'], d['about']), ([c_], [c_], [dict(title='Task of 3', works=[c_], agents=[[c_, 3]])], ''))

    # -- which texts name a folder, and what is told to other computers
    from agentview.records import naming
    rx = naming({H + '/shop', H + '/toys/family'}, H + '/toys'); yes = ('see ' + H + '/shop', H + '/shop/a.py', '~/shop/a', 'It is in ~/shop. Then go on.', 'family/a.png', './family/a.png', '"family/a.png"', '~/toys/family/x'); no = (H + '/shop.old/a.py', '~/shop.old', '~/shop-two/a', '~/shopping', H + '/shops', 'the family/friends'[4:10] + ' is here', 'old/family/a.png', 'my-family/a')
    want('texts that name the folder', [x for x in yes if not rx.search(x)], []); want('texts that name another one', [x for x in no if rx.search(x)], []); want('no folder is in no text', bool(naming(set()).search('/x')), False)
    st = Store(D + '/told.db'); st.put('s9', dict(agent='', n=1, t=1, k='SAY', text='x')); st.flush(); st.again('s9'); st.leave('s9', tell=True); want('left out after it was read anew: other computers hear of it', st.get('forgotten')['s9']['how'], 'LEFT'); st.db.close()

    # -- the second computer: the setting there, a program of its own
    B, F, T = D + '/B', H + '/farm', 'made-up-token-for-this-test-only'; A = B; far = D + '/far'; os.makedirs(far); port = 4863
    f1 = session(F, f'Farm {SAID}.', f'Farm says {SAID}.', ('Read', SAID, dict(file_path=F + '/a.py'))); f2 = session(H + '/garden', 'Garden work.', f'See {LATER}.', ('Read', LATER, dict(file_path=H + '/garden/beds/b.py'))); put(H + '/garden/beds/b.py', f'# {LATER}\n'); put(F + '/a.py', f'# {SAID}\n')
    put(D + '/token', T); os.makedirs(far, exist_ok=True); put(far + '/collect-token', T + '\n'); os.chmod(far + '/collect-token', 0o600)
    def collector(): return subprocess.Popen([sys.executable, '-m', 'agentview', 'collect', '--listen', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=dict(os.environ, AGENTVIEW_STATE=far, CLAUDE_CONFIG_DIR=B), stdout=subprocess.DEVNULL)
    c = collector(); here = Store(D + '/here.db'); r = L.Remote('box', '127.0.0.1', port, T, here); r.start(); ids = lambda: sorted(r.last); both = sorted([f1.id, f2.id])
    want('both sessions there arrive', until(lambda: ids() == both and len(tables(here, SAID, LATER)) > 2)); here.set_note(f'box.{f1.id}', 'BOARD', NOW, 0, dict(title=SAID, headline='', threads=[]))
    want('`agentview set leave-out` there', f'leave-out: {F}' in set_(F, far)); want('its session goes from the first computer', until(lambda: ids() == [f2.id] and not tables(here, SAID), 30) or tables(here, SAID)); want('also from the bytes', (on_disk(D + '/here.db', SAID), on_disk(far + '/collect.db', SAID)), ([], []))
    put(H + '/garden/beds/.agentview-ignore', ''); want('a file .agentview-ignore there, inside of a shown folder', until(lambda: 'plan' and not [x for x in tables(here, LATER) if x[0] != 'picture'] or None, 5) in (True, False))
    f2.tool(NOW - 60_000, NOW - 59_000, 'Bash', out=LATER, command='cat beds/b.py', description='Again'); f2.say(NOW - 50_000, 'Watered.'); want('the new record comes without it', until(lambda: 'Watered.' in str(here.events(f'box.{f2.id}'))) and [e.get('out') for e in here.events(f'box.{f2.id}') if e.get('title') in ('Again', 'A step in a folder that is left out')][-1:], [''])
    here.log('SEND', act=dict(id='g', work=f'box.{f2.id}', said='go on')); here.set('dismissed', [f'box.{f2.id}:q1']); was = here.get('forgot:box'); put(H + '/garden/beds2/c.py', 'c = 1\n'); f2.tool(NOW - 40_000, NOW - 39_000, 'Read', out='c', file_path=H + '/garden/beds2/c.py'); until(lambda: 'beds2' in str(here.events(f'box.{f2.id}'))); put(H + '/garden/beds2/.agentview-ignore', '')
    want('a session there that only read one file in a folder left out later is read anew here, and what was sent to it stays', (until(lambda: here.get('forgot:box') != was and here.events(f'box.{f2.id}') and 'beds2' not in str(here.events(f'box.{f2.id}')), 40), len(here.rows('select 1 from act where instr(body, ?)', f2.id)), here.get('dismissed')), (True, 1, [f'box.{f2.id}:q1']))
    set_('none', far); want('taken back there, it comes again', until(lambda: ids() == both and SAID in str(here.events(f'box.{f1.id}')), 30)); c.kill(); c.wait(); r.stop()
    # -- set with an earlier version on a computer that has only the collector: the setting stands in the database of the page
    far = D + '/far2'; os.makedirs(far); put(far + '/collect-token', T + '\n'); os.chmod(far + '/collect-token', 0o600); d = sqlite3.connect(far + '/agentview.db'); d.execute('pragma journal_mode=wal'); d.execute('create table kv(k text primary key, v text) without rowid'); d.execute('insert into kv values(?,?)', ('left out', json.dumps([F]))); d.commit(); d.close(); same = open(far + '/agentview.db', 'rb').read()
    c = collector(); here = Store(D + '/here2.db'); r = L.Remote('box', '127.0.0.1', port, T, here); r.start(); want('a setting of an earlier version counts there', (until(lambda: ids()), ids(), tables(here, SAID)), (True, [f2.id], [])); want('and that database is only read', open(far + '/agentview.db', 'rb').read() == same); c.kill(); c.wait(); r.stop()
    # -- what is written without the id of a session holds no text of it, because leave() finds things by the id
    from agentview import projects as Pr; os.environ['AGENTVIEW_NOTIFY_LOG'] = D + '/shown'; st = Store(D + '/said.db'); ap = App(sources.Home(D + '/empty', st), st, '', opener=False)
    st.rows('insert into moment(id, sid, t, body) values(7, ?, 1, ?)', 's1', json.dumps(dict(headline='crocus-five', t=1))); ap.notify('Shop cannot go on without you', 'crocus-five'); ap.opened(dict(moment=7)); ap.dismiss([7])
    want('a notification, an opened and a dismissed line are written down without their text', st.rows('select kind, instr(body, ?) from act order by id', 'crocus-five'), [('NOTIFY', 0), ('OPENED', 0), ('DISMISSED', 0)])
    st.log('NOTIFY', title='Shop', text='crocus-five'); st.log('OPENED', headline='crocus-five'); st.db.close(); st = Store(D + '/said.db'); want('and those of an earlier version go', [k for k, in st.rows('select kind from act order by id')], ['NOTIFY', 'OPENED', 'DISMISSED']); st.db.close(); del os.environ['AGENTVIEW_NOTIFY_LOG']
    want('the name that the model gave the project goes too', Pr.without(dict(name='crocus-five', tasks=[], ids={}), 's1')[0]['name'], '')
    subprocess.run([sys.executable, '-m', 'agentview', 'set', 'small-model', 'off'], cwd=ROOT, env=dict(os.environ, AGENTVIEW_STATE=D + '/first'), capture_output=True, umask=0o022) if sys.version_info >= (3, 9) else None
    want('a store that a setting made is only for this user', [f for f in os.listdir(D + '/first') if os.stat(D + '/first/' + f).st_mode & 0o077], [])
    # -- lines of the log that name the session only later, only inside of an answer, or only as one of a project
    st = Store(D + '/later.db'); act = lambda kind, **a: st.log(kind, act=a)
    act('START', id='start-01', work=None, folder='/x', text='crocus-five'); act('START', id='start-01', work='s1', folder='/x', text='crocus-five'); act('SENT_THERE', id='send-01', answer=dict(work='s1', said='crocus-five')); st.log('ASKED', question='crocus-five?', work=None, works=['s1', 's2']); st.log('ASKED', question='tulip?', work=None, works=['s2'])
    want('they go too, and others stay', (st.leave('s1'), [json.loads(b)['question'] for b, in st.rows('select body from act')]), (True, ['tulip?'])); st.db.close()
    was = picture_without(dict(works=[dict(id='s1', folder='/x'), dict(id='s2', folder='/y/toys')], projects=[dict(name='crocus-five', works=['s1', 's2'])]), 's1'); want('an earlier picture loses the name that the model gave', was['projects'][0]['name'], 'toys')
    ap = App.__new__(App); ap.works = [dict(id='s1'), dict(id='s2')]; ap.projects_now = [dict(pid='p1', works=['s1', 's2'])]; want('a text about one session is not of the others of its project', (ap.sessions_of('p1', 's2'), ap.sessions_of('p1', 't4'), ap.sessions_of('')), (['s2'], ['s1', 's2'], []))
    st = Store(D + '/seen.db'); pack = lambda **d: zlib.compress(json.dumps(d).encode()); st.rows('insert into past values(1, ?)', pack(works=[dict(id='s1', name='crocus-five')], projects=[])); st.rows('insert into past values(2, ?)', pack(works=[dict(id='s2', name='it speaks of s1')], projects=[]))
    want('earlier pictures lose a session of which nothing else is here, once', (st.leave('s1'), st.leave_pictures(['s1', 's9']), st.leave_pictures(['s1', 's9']), [json.loads(zlib.decompress(z))['works'] for z, in st.rows('select body from past order by t')]), (False, True, False, [[], [dict(id='s2', name='it speaks of s1')]])); st.db.close()
    # -- left out while the program was stopped: the copies of its code go at the first look, and a start that never became a session goes
    from agentview.code import Copies; W2 = H + '/later-out'; os.makedirs(W2); st = Store(D + '/stopped.db'); Copies(st).keep(W2 + '/a.py', 1, 'crocus-five = 1'); st.log('START', act=dict(id='start-02', work=None, folder=W2, text='crocus-five')); had = len(st.rows('select 1 from copy')); set_(W2); time.sleep(2.2)
    c2 = Copies(st); c2.look([], lambda f: False, wait=True); hm = sources.Home(D + '/empty', st); hm.scan(); want('nothing of it stays', (had, st.rows('select 1 from copy'), st.rows('select 1 from body'), st.rows('select 1 from act')), (1, [], [], [])); st.db.close(); set_('none')
finally: shutil.rmtree(D)
print('leave:', 'all right' if not bad else bad); sys.stdout.flush(); os._exit(bool(bad))
