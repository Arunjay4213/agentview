"""Projects that rest for days and lie on another computer: a name first, read when the owner opens them, and what is said when that computer is off. Everything is made up."""
import json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = tempfile.mkdtemp(prefix='agentview-older-', dir=os.path.expanduser('~/.cache') if os.path.isdir(os.path.expanduser('~/.cache')) else None); os.environ['AGENTVIEW_STATE'] = D + '/state'; os.makedirs(D + '/state')   # not in /tmp: a folder there is a scratch folder
from invented import MIN, NOW, Session, live
from agentview import projects, remote as L, sources, view
from agentview.app import App
from agentview.store import Store
L.SCAN, L.WAIT, L.LONGEST_PAUSE = .2, 1, 2; TOKEN = 'made-up-token-for-this-test-only'; bad = []; DAY = 1440 * MIN
def want(name, got, right=True):
    if got != right: bad.append(f'WRONG {name}: {str(got)[:400]}, should be {str(right)[:300]}')
def until(name, f, seconds=12):
    end = time.time() + seconds
    while time.time() < end:
        if f(): return
        time.sleep(.05)
    bad.append(f'WRONG {name}: did not happen in {seconds} seconds')

def repo(folder, name):
    os.makedirs(folder + '/.git', exist_ok=True); open(folder + '/.git/config', 'w').write(f'[remote "origin"]\n\turl = git@github.com:made/{name}.git\n'); return folder
def rested(root, folder, days, words, steps=0):
    """A session that ended some days ago."""
    s = Session(root, folder); t = NOW - int(days * DAY); s.ask(t, words); open(folder + '/plan.md', 'w').write('# Plan\n'); s.tool(t + 1000, t + 1100, 'Write', data=dict(type='create', filePath=folder + '/plan.md', content='# Plan\n'), file_path=folder + '/plan.md', content='# Plan\n')
    for i in range(steps): s.tool(t + 2000 + i, t + 2001 + i, 'Bash', out='ok' if i else 'wrote made.txt', command=f'make part{i}', description=f'Make part {i}')
    s.say(t + 60_000, 'I finished ' + words + ' It is in plan.md.'); os.utime(s.f.name, (t / 1000, t / 1000)); return s
A, B = D + '/A', D + '/B'; os.makedirs(A)
now_ = Session(B, repo(D + '/box/shop', 'shop')); now_.ask(NOW - 9 * MIN, 'Work on the shop.'); now_.tool(NOW - 8 * MIN, None, 'Bash', command='make shop', description='Make the shop'); live(B, now_, status='busy')
bread = rested(B, repo(D + '/box/bread', 'bread'), 9, 'the bread page.', 1500); cake = rested(B, repo(D + '/box/cake', 'cake'), 8, 'the cake page.'); boss = Session(B, D + '/box/shop'); worker = Session(B, D + '/box/shop', 'sdk-cli'); boss.ask(NOW - 50 * MIN, 'Have the lamps counted.'); boss.tool(NOW - 40 * MIN, NOW - 30 * MIN, 'Bash', command='claude -p "$(cat count.md)"', description='Start a worker'); worker.ask(NOW - 40 * MIN + 900, 'Count the lamps.'); worker.say(NOW - 31 * MIN, '12 lamps.'); boss.say(NOW - 29 * MIN, 'There are 12 lamps.')
tea = rested(B, repo(D + '/box/tea', 'tea'), 7, 'the tea page.')
both = rested(B, repo(D + '/box/both', 'both'), 6, 'the part on the box.'); mine = rested(A, repo(D + '/laptop/both', 'both'), 5, 'the part on the laptop.')

c = L.Collector(sources.Home(B, Store(D + '/there.db'))); s = L.CollectServer('127.0.0.1', 0, TOKEN, c); port = s.server_address[1]
def there(c, s):
    for f in (c.run, lambda: s.serve_forever(.05)): threading.Thread(target=f, daemon=True).start()
there(c, s)
def page():
    """The page server, as it is after a start."""
    store = Store(D + '/here.db'); app = App(home=sources.Home(A, store), store=store, opener=False); r = L.Remote('box', '127.0.0.1', port, TOKEN, store, app.wake.set); app.remotes.append(r); threading.Thread(target=app.run, daemon=True).start(); r.start(); return app, r
want('before the first look nobody knows what is there', App(home=sources.Home(A, Store(D + '/x.db')), store=Store(D + '/x.db'), opener=False).build()['reading'], 1)
app, r = page()
def app_groups(app): return projects.group(app.works)
def names(): return {p['name']: p for p in app.build()['projects']}
def opened(name, seconds=12):
    """Asks for the project until it is there, as the page does."""
    end = time.time() + seconds; seen = []; pid = names()[name]['pid']
    while time.time() < end:
        d = app.project(dict(pid=pid)); seen.append(d['state'])
        if d['state'] != 'READING' and not d.get('reading'): break
        time.sleep(.1)
    return d, seen
try:
    until('the names come', lambda: {'shop', 'bread', 'cake', 'tea', 'both'} <= set(names())); p = names()
    want('each project is there once', sorted(x['name'] for x in app.build()['projects']), ['both', 'bread', 'cake', 'shop', 'tea']); want('only one is open', [n for n, x in p.items() if x['open']], ['shop'])
    time.sleep(1); want('the other computer reads no old session by itself', (sorted(c.home.works), sorted(c.store.rows('select distinct sid from event'))), (sorted([now_.id, boss.id, worker.id]), sorted([(now_.id,), (boss.id,), (worker.id,)])))

    d, seen = opened('bread'); W = 'box.' + bread.id; want('an old project opens', (d['state'], d['away'], [w['id'] for w in d['shown']], len(d['tasks'])), ('READ', [], [W], 1)); want('with all its records', len(app.store.events(W)) > 1500)
    want('its last words', app.detail(dict(id=W))['said']['text'], 'I finished the bread page. It is in plan.md.'); want('and no other one was read', sorted(c.home.works), sorted([now_.id, boss.id, worker.id, bread.id])); want('a worker there belongs to the session that started it', [x['id'] for x in app.find('box.' + boss.id)['workers']], ['box.' + worker.id])
    k = r.last[worker.id]; r.last[worker.id] = dict(k, started_by=boss.id); want('names of sessions there carry the name of the computer', next(p for p in r.pictures() if p['session'] == worker.id)['started_by'], 'box.' + boss.id); r.last[worker.id] = k; want('its file opens', app.things.open(app.find(W), D + '/box/bread/plan.md')['text'], '# Plan\n')
    want('it is not listed twice', len(app.build()['projects']), 5); want('only what is listed can be asked for', c.read_older(dict(sessions=['../../etc/passwd', 'made-up']))['reading'], 0)
    want('its task has a name of its own', [t['id'] for t in d['tasks']], ['sbox.' + bread.id[:8]])
    want('its papers have the time of the file', [abs(x['t'] - os.stat(D + '/box/bread/plan.md').st_mtime * 1000) < 2000 for x in app.task(dict(pid=d['pid'], task=d['tasks'][0]['id']))['papers']], [True])
    n = next(e['n'] for e in app.store.events(W) if e.get('tool') == 'Write'); want('the change of one step is asked there', 'Plan' in str(app.diff(dict(id=W, n=n))['lines'])); want('a step that is not there', app.diff(dict(id=W, n=10**6))['lines'], [])
    open(D + '/box/bread/made.txt', 'w').write('Made by a program.'); want('a file that only a command made leads there', {k: v['path'] for k, v in app.things.links(app.find(W), ['Look at made.txt and nothing.txt']).items()}, {'made.txt': D + '/box/bread/made.txt'})
    app.store.prune(NOW + 90 * DAY); want('records of another computer are not thrown away while they are shown', len(app.store.events(W)) > 1500)
    d, seen = opened('both'); want('a project on both computers has the sessions of both', sorted(w['id'] for w in d['shown']), sorted(['box.' + both.id, mine.id]))

    # the other computer goes off
    c.stop(); s.shutdown(); s.server_close(); until('the computer is off', lambda: r.reach == L.OFF)
    want('the names stay', set(names()), {'shop', 'bread', 'cake', 'tea', 'both'}); t = time.time(); d = app.project(dict(pid=names()['cake']['pid'])); want('one that was never read says where it is', (d['state'], d['away'], time.time() - t < 3), ('AWAY', ['box'], True))
    want('and since when', bool(app.build()['machines'][1]['last_seen'])); want('one that was read is still there', opened('bread')[0]['state'], 'READ')
    t = time.time(); x = app.things.open(app.find(W), D + '/box/bread/plan.md'); want('its file says that the computer is off', (x['kind'], time.time() - t < 3), ('AWAY', True))
    p = names()['shop']; want('work on a computer that does not answer', ([t['state'] for t in p['tasks'] if 'box.' + now_.id in t['works']], p['running']), (['AWAY'], False))
    w = dict(app.find('box.' + now_.id)); w['helpers'] = [dict(id=i, title=i, state=s, parent='', start=1, end=None, last=2, calls=1, now=None, said='') for i, s in (('h1', 'RUNNING'), ('h2', 'FINISHED'))]; at = w['seen']
    want('its subagents: a short break changes nothing, after ten minutes nobody can say', [[a['st'] for a in view.agents_of([w], at + n * MIN).values()] for n in (5, 11)], [['NOW', 'DONE'], ['AWAY', 'DONE']])
    a = view.agents_of([w], at + 11 * MIN); want('and the step that they work on', (view.step('Make it', '', 'NOW', ['h1', 'h2'], a, True)['st'], view.step('Make it', '', 'NOW', ['h2'], a, False)['st']), ('AWAY', 'PAUSED'))
    app.stopping = True; r.stop(); r.join(5); app, r = page(); until('after a start the names are still there', lambda: {'shop', 'bread', 'cake', 'tea', 'both'} <= set(names())); until('and it is off', lambda: r.reach == L.OFF); want('also after a start', (app.project(dict(pid=names()['cake']['pid']))['state'], opened('bread')[0]['state']), ('AWAY', 'READ'))

    # it comes back, and knows nothing of what was asked before
    for _ in range(50):
        try: c = L.Collector(sources.Home(B, Store(D + '/there.db'))); s = L.CollectServer('127.0.0.1', port, TOKEN, c); break
        except OSError: time.sleep(.1)
    there(c, s); until('it answers again', lambda: r.reach == L.HERE); d, seen = opened('cake'); want('now the project opens', (d['state'], [w['id'] for w in d['shown']]), ('READ', ['box.' + cake.id]))

    # a new page beside a collector that has read much: the names do not wait for the records
    L.PAGE, page_ = 50, L.PAGE; a = c.answer('', 0, '', -1); L.PAGE = page_; want('the names go first', (a['more'], a.get('works'), sorted(x['project'].rsplit('/', 1)[-1] for x in a.get('older', []))), (True, None, ['both', 'bread', 'tea']))
    # it starts again while the page is open
    d, seen = opened('both'); want('both parts are there', len(d['shown']), 2); c.stop(); s.shutdown(); s.server_close(); old = r.run_id
    for _ in range(50):
        try: c = L.Collector(sources.Home(B, Store(D + '/there.db'))); s = L.CollectServer('127.0.0.1', port, TOKEN, c); break
        except OSError: time.sleep(.1)
    there(c, s); until('it answers with a new number', lambda: r.run_id != old); until('what was open comes again by itself', lambda: r.run_id != old and app.home.works and len(app.project(dict(pid=names()['both']['pid']))['shown']) == 2); want('and nothing else is read', bread.id in c.home.works, False)
    # what the other computer is told about a task: its own sessions with the names that they have there, and the subagents as they are
    got = []; real = c.code; c.code = lambda d: got.append(d) or real(d); g = next(g for g in app_groups(app) if g['key'].endswith('cake')); x = 'box.' + cake.id
    app.far_code(g, [dict(id='t1', title='Cake', agents=['a1', x], spans=[(x, 1, 2)], placed=[('a1', 3, 4)], lost=[(x, 5, 6)], steps=[])], 't1'); k = got[0]['claims'][0]; want('what says which change belongs to a task', (k['agents'], k['spans'], k['placed'], k['lost']), (['a1', cake.id], [[cake.id, 1, 2]], [['a1', 3, 4]], [[cake.id, 5, 6]])); c.code = real; app.far.clear()
    # a computer that answers too late still reads. It is not off
    real, L.READING = c.code, .3; c.code = lambda d: time.sleep(1) or real(d); q = dict(pid=d['pid'], task=d['tasks'][0]['id']); x = app.code(q); want('the code is still being read', (x['reading'], x['away'], app.changed(q)['reading']), (['box'], [], ['box'])); c.code, L.READING = real, 45; app.far.clear(); x = app.code(q); want('and then it is there', (x['reading'], x['away'], [f['name'] for f in x['files']]), ([], [], ['plan.md']))
finally:
    app.stopping = True; r.stop(); c.stop(); shutil.rmtree(D, ignore_errors=True)
print('older: all right' if not bad else '\n'.join(bad), flush=True); os._exit(bool(bad))
