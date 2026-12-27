"""Projects on two computers: the same repository is one project, wherever its sessions run. Everything is made up."""
import json, os, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = tempfile.mkdtemp(prefix='agentview-test-'); os.environ['AGENTVIEW_STATE'] = D + '/state'; os.makedirs(D + '/state')
from agentview import remote as L, sources, view
from agentview.app import App
from agentview.store import NotThere, Store
from agentview.thinker import Thinker, need_key
L.SCAN, L.WAIT, L.LONGEST_PAUSE = .2, 1, 2; TOKEN = 'made-up-token-for-this-test-only'; bad = []
def want(name, got, right=True):
    if got != right: bad.append(f'{name}: {str(got)[:400]}, should be {str(right)[:300]}')
def until(name, f, seconds=10):
    end = time.time() + seconds; got = None
    while time.time() < end:
        try:
            got = f()
            if got: return
        except (IndexError, KeyError, TypeError, StopIteration) as e: got = repr(e)
        time.sleep(.05)
    bad.append(f'{name}: did not happen in {seconds} seconds ({str(got)[:200]})')

pids = []
def session(root, folder, sid, words, alive=True):
    os.makedirs(root + '/projects/p', exist_ok=True); os.makedirs(root + '/sessions', exist_ok=True); at = time.time() - 300
    with open(f'{root}/projects/p/{sid}.jsonl', 'w') as f:
        for i, (kind, m) in enumerate([('user', dict(content=words)), ('assistant', dict(model='m', content=[dict(type='text', text='I did ' + words)], stop_reason='end_turn'))]):
            f.write(json.dumps(dict(type=kind, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(at + i)), cwd=folder, version='1', entrypoint='cli', message=m, **(dict(origin=dict(kind='human')) if kind == 'user' else {})), separators=(',', ':')) + '\n')
    if alive:
        p = subprocess.Popen(['sleep', '100']); pids.append(p); json.dump(dict(pid=p.pid, procStart=sources.process_start(p.pid), sessionId=sid, name='', status='idle', startedAt=1, cwd=folder), open(f'{root}/sessions/{p.pid}.json', 'w'))
def repo(folder, address):
    os.makedirs(folder + '/.git'); open(folder + '/.git/config', 'w').write(f'[remote "origin"]\n\turl = {address}\n'); return folder
S = lambda n: f'{n}1111111-2222-3333-4444-555555555555'
session(D + '/A', repo(D + '/laptop/shop', 'git@github.com:made/shop.git'), S(1), 'the shop on the laptop')
session(D + '/A', repo(D + '/laptop/old', 'git@github.com:made/old.git'), S(2), 'the old thing', alive=False)
session(D + '/B', repo(D + '/box/shop-copy', 'https://github.com/Made/shop'), S(3), 'the shop on the box')
session(D + '/B', repo(D + '/box/solo', 'https://github.com/made/solo'), S(4), 'the thing that is only there')
with open(f'{D}/B/projects/p/{S(4)}.jsonl', 'a') as f:   # and an agent there opened a picture
    for kind, i, x in (('assistant', 200, dict(type='tool_use', id='k', name='Read', input=dict(file_path='/x/shot.png'))), ('user', 201, dict(type='tool_result', tool_use_id='k', content=[dict(type='image', source=dict(type='base64', media_type='image/png', data='iVBORw0KGgo='))]))):
        f.write(json.dumps(dict(type=kind, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 300 + i)), cwd='/x', version='1', entrypoint='cli', message=dict(role=kind, model='m', content=[x]))) + '\n')

c = L.Collector(sources.Home(D + '/B', Store(D + '/there.db'))); s = L.CollectServer('127.0.0.1', 0, TOKEN, c)
for f in (c.run, lambda: s.serve_forever(.05)): threading.Thread(target=f, daemon=True).start()
store = Store(D + '/here.db'); app = App(home=sources.Home(D + '/A', store), store=store, opener=False)
r = L.Remote('box', '127.0.0.1', s.server_address[1], TOKEN, store, lambda: None); app.remotes.append(r); r.start()
def projects():
    app.tick(); return {p['name']: p for p in app.build()['projects']}
def there(): p = projects(); return len(p['shop']['leads']) == 2 and p['solo']['open'] and p
try:
    until('all projects are there', there); p = projects(); names = sorted(p)
    want('the same repository on two computers is one project', names, ['old', 'shop', 'solo'])
    want('both computers are named', sum(l['machine'] == 'box' for l in p['shop']['leads'].values()), 1); want('open is what has a living process', {n: p[n]['open'] for n in names}, dict(old=False, shop=True, solo=True))
    here, box = S(1), 'box.' + S(4); q = lambda title, standing, session='': dict(needs=[dict(kind='ANSWER', standing=standing, session=session, title=title, why='', options=[], recommends='', if_nothing='', copy='', src=[])]); n = lambda i: need_key(app.find(i))   # a session here reports what one on the other computer waits for
    store.set_need(here, n(here), q('Should solo go on?', 'WAITS_ELSEWHERE', box)); want('a report of a question that nobody asks there stays', [x['title'] for x in projects()['shop']['needs']], ['Should solo go on?'])
    store.set_need(box, n(box), q('Shall I go on?', 'STOPS_HERE')); p = projects(); want('a question from the other computer stands there only', ([x['title'] for x in p['shop']['needs']], [x['title'] for x in p['solo']['needs']]), ([], ['Shall I go on?']))
    th = Thinker(store, type('M', (), dict(calls=0, tokens=0))()); th.works = app.works; app.find(here)['last_say']['t'] += 60_000; store.put(here, dict(k='SAY', n=9000, agent='', t=int(time.time() * 1000), text='I published solo for you.')); store.flush(); want('a report here about work there is found', [x['text'] for x in th.told([app.find(box)])], ['I published solo for you.'])
    pids[0].kill(); pids[0].wait(); until('the session here ends', lambda: not next(l for l in projects()['shop']['leads'].values() if l['machine'] != 'box')['alive']); want('one session of it lives on the other computer', projects()['shop']['open'])
    d = app.project(dict(pid=p['solo']['pid'])); want('the page of a project that is only there', [w['machine'] for w in d['shown']], ['box'])
    q = dict(pid=p['solo']['pid']); w = d['shown'][0]['id']; t = d['tasks'][0]['id'] if d['tasks'] else None   # every page of a project of which this computer has nothing itself
    want('its loose changes', app.changed(q)['files'], []); want('its session', app.detail(dict(id=w))['said']['text'], 'I did the thing that is only there')
    if t: want('its task', [sorted(app.task(dict(q, task=t))), app.code(dict(q, task=t))['files']], [['files', 'links', 'look', 'moments', 'papers'], []]); l = app.task(dict(q, task=t))['look']; want('its picture lies there', (l['state'], l['away'], l['shown']), ('ELSEWHERE', {'box': 1}, []))
    try: app.shot(dict(id=w, n=2)); bad.append('a picture from the other computer was given out')
    except NotThere: pass
    want('it has a task', bool(t))
    for f in (app.task, app.code):
        try: f(dict(q, task='t99')); bad.append(f'{f.__name__}: a task that is not there is answered')
        except KeyError: pass
    pids[-1].kill(); pids[-1].wait(); until('its last session ends there', lambda: not projects()['solo']['open'])
    c.stop(); s.shutdown(); s.server_close(); until('the computer is off', lambda: app.build()['machines'][1]['reach'] != 'HERE'); p = projects(); m = app.build()['machines'][1]
    want('its last picture stays', (len(p['shop']['leads']), sorted(p)), (2, names)); want('it says since when', bool(m['last_seen']))
    want('nobody can say that its session is still open', [(l['machine'], l['state']) for l in p['shop']['leads'].values() if l['machine'] == 'box'], [('box', 'AWAY')]); want('a short break of the line closes nothing', p['shop']['open'])
    view.AWAY_MS = 0; want('a computer that is off has no open session', [n for n, x in projects().items() if x['open']], [])
finally:
    for x in pids: x.kill()
    r.stop()
print('two: all right' if not bad else '\n'.join(bad), flush=True); os._exit(bool(bad))
