"""The link to a second machine: two stores and a collector on 127.0.0.1. All sessions, tokens and secrets are made up."""
import http.client, json, os, socket, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import remote as L, sources
from agentview.state import MACHINE_UNREACHABLE, WORKING
from agentview.store import Store

L.SCAN, L.WAIT, L.PAGE, L.LONGEST_PAUSE = .2, 1, 7, 2
T0 = time.time(); D = tempfile.mkdtemp(prefix='agentview-test-'); ROOT = D + '/claude'; SID = '11111111-2222-3333-4444-555555555555'; TOKEN = 'made-up-token-for-this-test-only'
bad = []; os.makedirs(ROOT + '/projects/p'); os.makedirs(ROOT + '/sessions'); os.makedirs(D + '/work'); FILE = f'{ROOT}/projects/p/{SID}.jsonl'
def want(name, got, right=True):
    if got != right: bad.append(f'{name}: {str(got)[:300]}, should be {str(right)[:300]}')
def until(name, f, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return
        except (IndexError, KeyError, TypeError): pass
        time.sleep(.03)
    bad.append(f'{name}: did not happen in {seconds} seconds')

# -- a made-up session ------------------------------------------------------
clock = [time.time() - 600]
def add(kind, **f):
    clock[0] += .01; r = dict(type=kind, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(clock[0])) + f'.{int(clock[0] % 1 * 1000):03d}Z', cwd=D + '/work', version='1', entrypoint='cli', **f)
    with open(FILE, 'a') as x: x.write(json.dumps(r, separators=(',', ':')) + '\n')
def say(t): add('assistant', message=dict(model='m', content=[dict(type='text', text=t)]))
def owner(t): add('user', origin=dict(kind='human'), message=dict(content=t))
def call(i, name='Bash', **inp): add('assistant', message=dict(model='m', content=[dict(type='tool_use', id=i, name=name, input=inp)]))
def result(i, t): add('user', message=dict(content=[dict(type='tool_result', tool_use_id=i, content=t)]))
SECRET = 'ghp_' + 'Ab3' * 12
owner('Please build the made-up thing'); [say(f'Step {i} of the made-up work') for i in range(20)]
call('c1', command='sleep 100', description='A long command')
json.dump(dict(pid=os.getpid(), procStart=sources.process_start(os.getpid()), sessionId=SID, name=f'window {SECRET}', status='busy', startedAt=1, cwd=D + '/work'), open(f'{ROOT}/sessions/{os.getpid()}.json', 'w'))

class There:
    """The other machine."""
    def __init__(self, db, port=0):
        self.c = L.Collector(sources.Home(ROOT, Store(D + '/' + db))); self.s = L.CollectServer('127.0.0.1', port, TOKEN, self.c); self.port = self.s.server_address[1]
        threading.Thread(target=self.c.run, daemon=True).start(); threading.Thread(target=self.s.serve_forever, args=(.05,), daemon=True).start()
    def off(self): self.c.stop(); self.s.shutdown(); self.s.server_close(); self.c.store.flush()
def rows(store, sid): return [{k: v for k, v in e.items() if k != 'seq'} for e in store.events(sid)]
def same(): return rows(here, 'box.' + SID) == L.clean(rows(there.c.store, SID)) and len(rows(here, 'box.' + SID)) > 20

# -- first copy, in several parts ---------------------------------------------
there = There('there.db'); here = Store(D + '/here.db'); here.put(SID, dict(agent='', n=1, t=1, k='SAY', text='the same session id on this machine'))
r = L.Remote('box', '127.0.0.1', there.port, TOKEN, here); want('before the first answer', r.status(), dict(name='box', reach=L.NEVER_REACHED, last_seen=None, problem=None)); r.start()
until('first copy', lambda: r.pictures() and same()); p = r.pictures()[0]
want('fields of a picture', (p['id'], p['session'], p['machine'], p['local'], p['reach'], p['decision']['state']), ('box.' + SID, SID, 'box', False, L.HERE, WORKING))
want('nothing on this machine was replaced', [e['text'] for e in here.events(SID)], ['the same session id on this machine'])
seqs = [s for s, in here.rows('select seq from event')]; want('local numbers are unique', len(seqs), len(set(seqs)))

# -- live -----------------------------------------------------------------
t = time.time(); say('A new sentence'); until('a new event arrives', lambda: r.pictures()[0]['last_say']['text'] == 'A new sentence' and same()); want('fast', time.time() - t < 2)
result('c1', 'done'); until('a finished command replaces the running one', lambda: [e['status'] for e in here.events('box.' + SID, kinds=('CALL',))] == ['OK'])
time.sleep(.6); t = time.time(); d = L.ask('127.0.0.1', there.port, TOKEN, store=r.at['store'], after=r.at['seq'], run=r.run_id, version=r.version)
want('nothing new: the answer waits and is empty', (d['events'], d['pictures'], .8 < time.time() - t < 2), ([], [], True))

# -- nothing else is possible ---------------------------------------------------
def raw(method, path, **h):
    c = http.client.HTTPConnection('127.0.0.1', there.port, timeout=5); c.request(method, path, headers=h); a = c.getresponse(); return a.status, a.read()
import gzip
want('no token', (raw('GET', '/changes')[0], gzip.decompress(raw('GET', '/changes')[1])), (403, b'{"error": "NOT_ALLOWED"}'))
want('wrong token', raw('GET', '/changes', Authorization='Bearer wrong')[0], 403); want('strange token', raw('GET', '/changes', Authorization='Bearer \xe9')[0], 403)
good = dict(Authorization='Bearer ' + TOKEN)
for x in ('/', '/../../etc/passwd', '/changes/x', '//changes/..'): want('path ' + x, raw('GET', x, **good)[0], 404)
for x in ('PUT', 'DELETE', 'PATCH', 'OPTIONS'): want('method ' + x, raw(x, '/changes', **good)[0], 501)
want('POST goes to one place only', (raw('POST', '/changes', **good)[0], raw('POST', '/do')[0]), (404, 403))
want('bad number', raw('GET', '/changes?after=x', **good)[0], 400)
w = L.Remote('other', '127.0.0.1', there.port, 'wrong', here); w.start(); until('wrong token is said', lambda: w.status() == dict(name='other', reach=L.NEVER_REACHED, last_seen=None, problem='It does not accept the token.')); w.stop()
for a in ('0.0.0.0', '::', '::ffff:0.0.0.0', '8.8.8.8', '224.0.0.1', 'localhost', '', '10.0.0.0/8'):
    try: L.private_address(a); bad.append(f'address {a!r} was accepted')
    except ValueError: pass
want('good addresses', [L.private_address(a) for a in ('100.64.0.5', '10.1.2.3', '127.0.0.1', 'fd7a:115c:a1e0::1')], ['100.64.0.5', '10.1.2.3', '127.0.0.1', 'fd7a:115c:a1e0::1'])
tf = D + '/token'; want('token file is made once', L.read_token(tf, create=True), L.read_token(tf, create=True)); want('mode', os.stat(tf).st_mode & 0o777, 0o600); os.chmod(tf, 0o644)
try: L.read_token(tf); bad.append('a token file that others can read was accepted')
except PermissionError: pass

# -- secrets --------------------------------------------------------------------
os.makedirs(f'{FILE[:-6]}/subagents'); open(D + '/work/CLAUDE.md', 'w').write(f'Rule one. The key is {SECRET}\n')
with open(f'{FILE[:-6]}/subagents/agent-a1.jsonl', 'w') as f: f.write(json.dumps(dict(type='user', timestamp='2026-01-01T00:00:00.000Z', message=dict(content=f'help {SECRET}'))) + '\n')
json.dump(dict(description=f'helper {SECRET}'), open(f'{FILE[:-6]}/subagents/agent-a1.meta.json', 'w'))
add('custom-title', customTitle=f'title {SECRET}'); call('c2', 'TodoWrite', todos=[dict(content='x', activeForm=f'todo {SECRET}', status='in_progress')]); result('c2', 'ok')
call('c3', 'Write', file_path=f'/x/{SECRET}/f', content='a'); add('user', toolUseResult=dict(filePath=f'/x/{SECRET}/f', type='create', content='a'), message=dict(content=[dict(type='tool_result', tool_use_id='c3', content='ok')]))
call('c4', 'Bash', command=f'curl --token {SECRET} --password hunter2hunter2', description=f'use {SECRET}'); result('c4', f'{SECRET} password=hunter2hunter2'); say(f'I used {SECRET}'); say('last one')
until('all of it arrived', lambda: r.pictures()[0]['last_say']['text'] == 'last one' and r.pictures()[0]['helpers'] and same())
d = L.ask('127.0.0.1', there.port, TOKEN, store='', after=0); all_text = json.dumps(d)
while d['more']: d = L.ask('127.0.0.1', there.port, TOKEN, store=d['store'], after=d['seq'], run=d['run'], version=d['version']); all_text += json.dumps(d)
want('no secret goes out', (SECRET in all_text, 'hunter2' in all_text), (False, False)); want('but the text around it does', all(x in all_text for x in ('helper [secret', 'title [secret', 'todo [secret', 'window [secret', 'Rule one.')))
want('marks stay whole', 'removed] removed]' in all_text, False)

# -- the code of a task there -----------------------------------------------------
APP = D + '/work/app.py'; one = 'def add(a, b):\n    return a + b\n'; two = one + f'\ndef twice(a):\n    key = "{SECRET}"\n    return add(a, a)\n'
open(D + '/work/.env', 'w').write(f'KEY={SECRET}\n'); open(D + '/work/other.py', 'w').write('from app import add\nprint(add(1, 2))  # nobody opened it\n'); os.symlink(D + '/work/.env', D + '/work/link.py')
def write(i, path, text, before=None):
    call(i, 'Write', file_path=path, content=text); open(path, 'w').write(text); add('user', toolUseResult=dict(filePath=path, type='update' if before else 'create', content=text, originalFile=before), message=dict(content=[dict(type='tool_result', tool_use_id=i, content='ok')]))
write('c5', APP, one); clock[0] += 5; t1 = clock[0]; write('c6', APP, two, one); write('c7', D + '/work/.env', f'KEY={SECRET}9\n', f'KEY={SECRET}\n'); say('code written'); until('the code is recorded', lambda: r.pictures()[0]['last_say']['text'] == 'code written')
claim = lambda a, b, lost=(): [dict(id='t1', title='Add twice', agents=[], placed=[], steps=[], lost=lost, spans=[[SID, int(a * 1000), int(b * 1000)]]), dict(id='t2', title='Something else', agents=[], placed=[], steps=[], lost=[], spans=[])]
q = dict(project='~/work', sessions=[SID], claims=claim(t1, t1 + 60)); d = L.code_of(r, task='t1', **q); f = {x['name']: x for x in d['files']}
want('only the change of this task', (list(f), f['app.py']['before'].strip() == one.strip(), 'def twice' in f['app.py']['after'], f['app.py']['steps'][0]['by'][0]['work']), (['app.py'], True, True, SID))
want('no secret in the code', (SECRET in json.dumps(d), 'secret removed' in f['app.py']['after']), (False, True)); want('a file that nobody opened is only named', ([x['name'] for x in d['around']], [x[0] for x in d['unseen']]), ([], ['other.py']))
want('a change that was looked at and fits no task', L.code_of(r, task='t1', **dict(q, claims=claim(t1, t1 + 60, [[SID, int(t1 * 1000), int(t1 * 1000) + 60_000]])))['files'], [])
s = L.code_of(r, task='t1', piece=dict(path=APP, side='n', first=3, last=5), **q)['steps']; want('how a piece came to be', ([b['work'] for x in s for b in x['by']], ['def twice' in ''.join(l[1] for l in x['rows'] if l[0] == '+') for x in s], SECRET in json.dumps(s)), ([SID], [True], False)); want('and nothing of a file that the task does not show', L.code_of(r, task='t1', piece=dict(path=D + '/work/.env', side='n', first=0, last=0), **q)['steps'], [])
o = L.code_of(r, task=None, **q); want('a change of no task is said', o['files'], [dict(name='app.py', path=APP, work=SID)]); want('all changed files, by task and without their text', {t: [(f['name'], sorted(f)) for f in fs] for t, fs in o['tasks'].items()}, dict(t1=[('app.py', ['add', 'gone', 'kind', 'name', 'new', 'path', 'rem'])], t2=[])); want('another session is not answered', L.code_of(r, task='t1', **dict(q, sessions=['x']))['files'], [])
def post(body, **h):
    c = http.client.HTTPConnection('127.0.0.1', there.port, timeout=5); c.request('POST', '/code', body, h); return c.getresponse().status
want('code: no token, no sense, too much', (post('{}'), post('{}', **good), post(json.dumps(dict(format=L.FORMAT, sessions=[SID], project='', task='t1', claims=[dict(id=1)])), **good)), (403, 400, 400))

# -- the machine goes away -------------------------------------------------------
n = len(rows(here, 'box.' + SID)); port = there.port; there.off(); until('unreachable', lambda: r.reach == L.OFF); p = r.pictures()[0]
want('state', (p['decision']['state'], p['decision']['before']['state'], p['reach'], p['last_say']['text']), (MACHINE_UNREACHABLE, WORKING, L.OFF, 'code written'))
want('its work can still be read', len(here.events('box.' + SID)), n); want('last seen', 0 < time.time() * 1000 - r.status()['last_seen'] < 10_000)
r2 = L.Remote('box', '127.0.0.1', port, TOKEN, here); want('after a restart here: the last picture', (r2.pictures()[0]['decision']['state'], r2.reach), (MACHINE_UNREACHABLE, L.ASKING))
say('said while the line was cut'); before = here.seq; there = There('there.db', port); until('back with the same store', lambda: r.reach == L.HERE and r.pictures()[0]['decision']['state'] == WORKING and same())
want('only the new event was copied', here.seq - before, 1)

# -- one of the stores is deleted ----------------------------------------------
there.off(); say('one more'); before = here.seq; there = There('there2.db', port); until('back with an empty store', lambda: same() and r.pictures()[0]['last_say']['text'] == 'one more')
want('all was copied again, nothing is double', (here.seq - before >= n, len(rows(here, 'box.' + SID))), (True, n + 2))
r.stop(); here2 = Store(D + '/here2.db'); here, r = here2, L.Remote('box', '127.0.0.1', port, TOKEN, here2); r.start(); until('an empty store here is filled again', lambda: same() and len(r.pictures()) == 1)

# -- a line that is dead without saying so (sleep, power cut), and a port where nobody listens ---------------
dead = socket.socket(); dead.bind(('127.0.0.1', 0)); dead.listen(5); L.WAIT = -3   # so that the caller waits 1 second for an answer
q = L.Remote('dead', '127.0.0.1', dead.getsockname()[1], TOKEN, here); pauses = []; q.rest = lambda s, real=q.rest: (pauses.append(s), real(0)); q.start()
until('a silent line is given up, with growing pauses', lambda: pauses[:4] == [1, 2, 2, 2]); want('never reached', (q.reach, q.pictures()), (L.NEVER_REACHED, [])); q.stop(); L.WAIT = 1
t = time.time(); L.LONGEST_PAUSE = 60; real, jump = time.time, [0]; L.time = type('Clock', (), dict(time=lambda: real() + jump[0], monotonic=time.monotonic)); jumped = threading.Timer(.2, lambda: jump.__setitem__(0, 3600)); jumped.start(); q = L.Remote('x', '127.0.0.1', 1, TOKEN, here); q.rest(60); want('after sleep the pause is over soon', time.time() - t < 6); L.time = time

# -- the list of machines, while the program runs ----------------------------------
path = D + '/machines.json'; remotes = []; links = L.Links(path, here, remotes, lambda: None); links.look(); want('no file', remotes, [])
L.save_machines(path, dict(box=dict(address='127.0.0.1', port=port, token=TOKEN))); r.stop(); links.look(); until('a new machine is followed', lambda: remotes[0].reach == L.HERE); want('mode of the list', os.stat(path).st_mode & 0o777, 0o600)
L.save_machines(path, {}); links.look(); want('and forgotten', remotes, []); time.sleep(1.5); want('nothing is left', (here.events('box.' + SID), here.get('remote:box'), here.rows('select 1 from picture')), ([], None, []))

# -- two threads write into one store -------------------------------------------------
s = Store(D + '/threads.db'); ts = [threading.Thread(target=lambda k=k: [s.put(f's{k}', dict(agent='', n=i, t=i, k='SAY')) or (i % 50 or s.flush()) for i in range(3000)]) for k in range(4)]; [x.start() for x in ts]; [x.join() for x in ts]; s.flush()
want('nothing is lost and no number is double', s.rows('select count(*), count(distinct seq), max(seq) from event'), [(12000, 12000, 12000)])

there.off(); __import__('shutil').rmtree(D, ignore_errors=True)
print(f'remote ({time.time() - T0:.0f} s):', 'all right' if not bad else '\n  ' + '\n  '.join(bad)); sys.exit(bool(bad))
