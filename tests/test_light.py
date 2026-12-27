#!/usr/bin/env python3
"""Little work: only what changed goes over the line, a task is worked out once, the first picture does not wait for the names, and a page that nobody looks at asks for nothing."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview import remote as L
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = []; tmp = tempfile.mkdtemp(); root = tmp + '/claude'
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:300], 'should be', str(right)[:300])
os.makedirs(tmp + '/garden'); s = Session(root, tmp + '/garden'); s.title('custom-title', 'garden'); s.ask(NOW - 90 * MIN, 'Plant all beds.'); D = s.f.name[:-6] + '/subagents'; os.makedirs(D); now = lambda: int(time.time() * 1000)
def helper(i):
    h = Session.__new__(Session); h.id, h.head, h.sdk, h.f = s.id, dict(s.head, agentId=f'a{i}', isSidechain=True), False, open(f'{D}/agent-a{i}.jsonl', 'a'); json.dump(dict(description=f'Bed {i}'), open(f'{D}/agent-a{i}.meta.json', 'w')); return h
hs = [helper(i) for i in range(40)]
for i, h in enumerate(hs): h.ask(NOW - 80 * MIN + i, f'Plant bed {i}. ' + 'Take care of the roots. ' * 20); h.say(NOW - 70 * MIN + i, f'Bed {i} is planted.'); os.makedirs(f'{tmp}/garden', exist_ok=True); h.tool(NOW - 69 * MIN, NOW - 68 * MIN, 'Edit', data=dict(structuredPatch=[dict(lines=['+a'])]), file_path=f'{tmp}/garden/bed{i}.md', old_string='', new_string='a')
s.say(NOW - 60 * MIN, 'All beds are planted.'); live(root, s, name='garden')

# only what changed goes to the other computer
c = L.Collector(Home(root, store=Store())); c.scan(); there = Store(); r = L.Remote('box', '127.0.0.1', 1, 'x' * 40, there)
def ask():
    c.read_at = time.monotonic(); d = json.dumps(c.answer(r.at["store"], r.at["seq"], r.run_id, r.version)); r.take(json.loads(d)); return json.loads(d)
def look(): [w.__setattr__('next_read', 0) for w in c.home.works.values()]; c.scan()
same = lambda: r.last == json.loads(json.dumps({i: getattr(x, 'p', None) or x[1] for i, x in c.pictures.items()}))
first = ask()
while first['more']: first = ask()
want('the first answer brings all', (len(first['pictures'][0]['helpers']), same()), (40, True)); hs[7].say(now(), 'Bed 7 has a new rose.'); look(); d = ask(); want('then only what changed', ([h['id'] for h in d['pictures'][0]['helpers']], len(json.dumps(d['pictures'])) < len(json.dumps(first['pictures'])) / 5, same()), (['a7'], True, True))
hs.append(helper(40)); hs[40].ask(now(), 'Plant one more.'); look(); ask(); want('a new subagent', (len(r.last[s.id]['helpers']), same()), (41, True))
hs[3].say(now(), 'Bed 3 too.'); look(); keep = r.last; r.last = {}; ask(); want('without the picture before, nothing is made up', r.last, {}); r.last = keep if r.version != -1 else {}; ask(); want('and the next answer brings all', same(), True)
again = L.Remote('box', '127.0.0.1', 1, 'x' * 40, there); again.at['seq'] = c.store.seq; r = again; hs[4].say(now(), 'Bed 4 too.'); look(); d = ask(); want('after a new start all comes once', (len(d['pictures'][0]['helpers']), same()), (41, True))
lines = open(s.f.name).read().split('\n'); open(s.f.name, 'w').write('\n'.join(lines[:2]) + '\n'); look(); d = ask(); want('a file that became shorter there', [e.get('text') for e in there.events('box.' + s.id, agent='')], ['Plant all beds.']); s.f = open(s.f.name, 'a'); s.say(NOW - 60 * MIN, 'All beds are planted.')

# a task is worked out once, until something changes
def tick(app): app.wake.clear(); [w.__setattr__('next_read', 0) for w in app.home.works.values()]; app.tick()
store = Store(tmp + '/db'); store.set('looked', NOW - 900 * MIN); app = App(Home(root, store=store), store, '', opener=False); tick(app); tick(app); p = next(p for p in json.loads(app.body)['projects']); q = dict(pid=p['pid'], task=p['tasks'][0]['id']); runs = []
real = app.claims; app.claims = lambda *a: runs.append(1) or real(*a); one = app.task(q); app.task(q); app.code_of(q); want('worked out once', (len(runs), len(one['files'])), (1, 41 - 1))
hs[5].tool(now(), now() + 5, 'Edit', data=dict(structuredPatch=[dict(lines=['+b'])]), file_path=f'{tmp}/garden/new.md', old_string='', new_string='b'); tick(app); two = app.task(q); want('something changed', (len(runs), len(two['files'])), (2, 41)); rev = lambda: next(p for p in json.loads(app.body)['projects'])['tasks'][0]['rev']; old = rev(); tick(app); want('the page is told when', (old == rev(), hs[6].say(now() + 50, 'Bed 6 again.'), tick(app), old == rev()), (True, None, None, False))
want('a file that is gone is not kept', any(f['file'].endswith('bed1.md') for f in one['papers']), False)

# the first picture does not wait for the names in a large session
import agentview.app as A
for i in range(3000): s.say(NOW - 55 * MIN + i, f'See bed{i}.md')
s.say(NOW - 50 * MIN, 'Look at bed1.md.'); open(tmp + '/garden/bed1.md', 'w').write('x'); store = Store(tmp + '/db2'); store.set('looked', NOW - 900 * MIN); app = App(Home(root, store=store), store, '', opener=False); index = app.things.index; gate = threading.Event()
def slow(sid):
    if not gate.is_set() and sid not in app.things.indexes or not gate.is_set(): gate.wait(20)
    return index(sid)
app.things.index = slow; t = time.time(); tick(app); body = json.loads(app.body); want('the first picture is there at once', (time.time() - t < 5, len(body['works'])), (True, 1)); tick(app); want('and the next one', time.time() - t < 8, True); gate.set()
for _ in range(100):
    if app.things.ready(s.id): break
    time.sleep(.1)
tick(app); want('the names come later', app.things.ready(s.id), True)

# a page that nobody looks at
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('light: the page was SKIPPED, there is no node or no browser here')
else:
    server = Server(0, app, app.actions()); asked = []; reads = server.actions['read']; task = reads['/read/task']; reads['/read/task'] = lambda q: asked.append(1) or task(q); [threading.Thread(target=f, daemon=True).start() for f in (server.serve_forever, app.run)]
    n = subprocess.Popen(['node', ROOT + '/tests/light.mjs', f'http://127.0.0.1:{server.port}/', f'#{q["pid"]}/{q["task"]}'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    for line in n.stdout:
        w = line.split()
        if w[:1] == ['DO']:
            if w[1] == 'asks': s.tool(now(), None, 'AskUserQuestion', questions=[dict(question='Which rose?', header='Rose', options=[dict(label='Red', description=''), dict(label='White', description='')], multiSelect=False)]); live(root, s, status='waiting', name='garden', waitingFor='input needed')
            elif w[1] == 'work': hs[int(w[2])].say(now(), f'More work {time.time()}.')
            [x.__setattr__('next_read', 0) for x in app.home.works.values()]; app.wake.set(); n.stdin.write(f'{len(asked)}\n'); n.stdin.flush()
        else: bad.append(line); print(line, end='')
    n.wait(); app.stopping = True; app.wake.set()
    if n.returncode: bad.append('page')
shutil.rmtree(tmp, ignore_errors=True); print('light:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
