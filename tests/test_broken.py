#!/usr/bin/env python3
"""One bad record, file, folder or database: everything else goes on, the page names the bad one, and nothing that was read is lost."""
import contextlib, glob, io, json, os, shutil, sqlite3, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview.app import App
from agentview.sources import Home
from agentview import store as ST
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = []; tmp = tempfile.mkdtemp(); os.environ['AGENTVIEW_STATE'] = tmp + '/state'; os.makedirs(tmp + '/state')
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
def tick(a):
    """One look as App.run() does it. Returns what the page says about the records."""
    with contextlib.redirect_stderr(io.StringIO()):
        try: a.tick(); a.problem = None
        except Exception as e: a.problem = ST.trouble(e, 'the db') if hasattr(ST, 'trouble') else str(e)
    return (a.troubles() if hasattr(a, 'troubles') else a.problem) or ''
class World:
    n = 0
    def __init__(self):
        World.n += 1; self.d = f'{tmp}/{World.n}'; self.root = self.d + '/claude'; self.good, self.ill = self.session('good', 'Which soap?'), self.session('ill', 'The walls are green.')
    def session(self, name, last):
        os.makedirs(f'{self.d}/{name}'); s = Session(self.root, f'{self.d}/{name}'); s.title('custom-title', name); s.ask(NOW - 60 * MIN, f'Work on {name}.'); s.say(NOW - 50 * MIN, last); live(self.root, s, name=name); return s
    def app(self, db=None): self.store = db or ST.Store(self.d + '/db'); a = App(Home(self.root, store=self.store), self.store, '', opener=False); a.may_open = False; return a
def names(a): return sorted(w['name'] for w in json.loads(a.body).get('works', []))
def asks(s, **i): s.tool(NOW - 2 * MIN, None, 'AskUserQuestion', **i)
GOOD = dict(questions=[dict(question='May I delete the old backups?', header='Backups', options=[dict(label='Yes', description=''), dict(label='No', description='')], multiSelect=False)])

# one bad thing beside a good session
def link(w): os.symlink('/nowhere/x.jsonl', os.path.dirname(w.ill.f.name) + '/11111111-1111-1111-1111-111111111111.jsonl')
def closed(w): os.chmod(w.ill.f.name, 0)
def no_pid(w): json.dump(dict(sessionId=w.ill.id, cwd='/x'), open(w.root + '/sessions/zz.json', 'w')); os.utime(w.root + '/sessions/zz.json', (1, 1))
def odd_live(w): [open(f'{w.root}/sessions/z{i}.json', 'w').write(x) for i, x in enumerate(['[1]', '{"sessionId": 5, "pid": 1}', '{"sessionId": {"a": 1}, "pid": 1}', '"x"', '{"sess'])]
def helper(meta):
    def do(w):
        d = w.ill.f.name[:-6] + '/subagents'; os.makedirs(d); shutil.copy(w.good.f.name, d + '/agent-a1.jsonl'); open(d + '/agent-a1.meta.json', 'w').write(meta)
    return do
def helper_closed(w): helper('{"description": "Paint"}')(w); os.chmod(w.ill.f.name[:-6] + '/subagents/agent-a1.jsonl', 0)
def cwd(v): return lambda w: w.ill.f.write(json.dumps(dict(w.ill.head, cwd=v, type='user', timestamp='2026-01-01T00:00:00Z', message=dict(role='user', content='x'))) + '\n') and w.ill.f.flush()
def deep(w): w.ill.f.write('[' * 200_000 + '\n'); w.ill.f.flush()
def odd_records(w):
    for x in (5, [], 'x', None, dict(type='assistant'), dict(type='assistant', message=5), dict(type='assistant', message=dict(content=[5, dict(type='tool_use'), dict(type='text', text=5)])), dict(type='user', message=dict(content=[dict(type='tool_result', content=5)])), dict(type='user', timestamp=5, message=dict(content='x')), dict(type='system', subtype=[1]), dict(type='attachment', attachment=5)): w.ill.f.write(json.dumps(dict(w.ill.head, **x) if isinstance(x, dict) else x) + '\n')
    w.ill.tool(NOW - 5 * MIN, NOW - 4 * MIN, 'Edit', file_path=dict(a=1)); w.ill.tool(NOW - 5 * MIN, NOW - 4 * MIN, 'Read', file_path='/x\0y'); w.ill.f.flush()
for what, do, says, there in [('a link that leads nowhere', link, 'The session 11111111 is left out: its file is a link that leads nowhere', 1), ('a file that may not be read', closed, 'may not read its file', 0), ('a running session without its program', no_pid, 'sessions/zz.json', 1), ('other things among the running sessions', odd_live, None, 1),
        ('a list as the facts of a subagent', helper('[1]'), '', 1), ('a list as its parent', helper('{"description": "Paint", "parentAgentId": [1]}'), '', 1), ('facts that are no JSON', helper('{'), '', 1), ('a subagent that may not be read', helper_closed, '1 subagent of the session "ill" cannot be read: your user may not read its file', 1),
        ('a folder name with a zero', cwd('/x\0y'), '', 1), ('an object as folder', cwd(dict(a=1)), '', 1), ('a record that is nested too deeply', deep, '', 1), ('records of other forms', odd_records, '', 1),
        ('half an emoji in a text', lambda w: w.ill.say(NOW - MIN, 'A cut emoji \ud83d'), '', 1), ('in a title', lambda w: w.ill.title('custom-title', 'ill\ud83d'), '', 1), ('in a result', lambda w: w.ill.tool(NOW - MIN, NOW - MIN + 9, 'Bash', 'out \udc4d', command='ls'), '', 1),
        ('a question that is a text', lambda w: asks(w.ill, questions='Which one?'), '', 1), ('a question with plain options', lambda w: asks(w.ill, questions=[dict(question='Which one?', options=['a', 'b'])]), '', 1), ('a question with other names', lambda w: asks(w.ill, questions=[dict(text='new', choices=['a'])]), '', 1)]:
    for when in ('from the start', 'later'):
        w = World(); a = w.app()
        if when == 'later': tick(a); tick(a)
        do(w); 'question' in what and live(w.root, w.ill, status='waiting', name='ill', waitingFor='input needed'); told = tick(a); told = tick(a) or told; asks(w.good, **GOOD); live(w.root, w.good, status='waiting', name='good', waitingFor='permission'); told = tick(a) or told; tick(a); body = json.loads(a.body)
        want(f'{what}, {when}: the good session asks', [n['title'] for x in body.get('works', []) if x['name'] == 'good' for n in x['needs']], ['May I delete the old backups?'])
        if there: want(f'{what}, {when}: its own session is there', sum(n.startswith('ill') for n in names(a)), 1)
        elif when == 'later': want(f'{what}, {when}: its last picture stays', 'ill' in names(a), True)
        if do is closed and when == 'later': says = ''   # nothing of it is missing
        if says is not None: want(f'{what}, {when}: the page says it', (says in told if says else told == '', told), (True, told))
        a.body.encode()
        if 'question' in what: want(f'{what}: the page sends to its window', [('window' in n['title'], n.get('questions') or []) for x in body.get('works', []) if x['name'] == 'ill' for n in x['needs']], [(True, [])])
        os.path.exists(w.ill.f.name) and os.chmod(w.ill.f.name, 0o600)
if True:   # what is repaired is not named any more
    w = World(); a = w.app(); closed(w); said = tick(a); os.chmod(w.ill.f.name, 0o600); want('after the repair', (said != '', tick(a), names(a)), (True, '', ['good', 'ill']))

# a folder of records that may not be opened is not an empty one
for what, place, start, later in (('of one project', lambda w: os.path.dirname(w.ill.f.name), ['good'], ['good', 'ill']), ('of all projects', lambda w: w.root + '/projects', [], ['good', 'ill']), ('of the open sessions', lambda w: w.root + '/sessions', ['good', 'ill'], ['good', 'ill'])):
    for when, there in (('from the start', start), ('later', later)):
        w = World(); asks(w.ill, **GOOD); live(w.root, w.ill, status='waiting', name='ill', waitingFor='permission'); a = w.app(); f = place(w)
        if when == 'later': tick(a)
        os.chmod(f, 0); told = tick(a); told = tick(a)
        want(f'the folder {what} is closed, {when}: the page names it', (f in told, 'your user may not open it' in told), (True, True)); want(f'the folder {what} is closed, {when}: what is known stays', names(a), there)
        if when == 'later': want(f'the folder {what} is closed: the question still waits', [n['title'] for x in json.loads(a.body)['works'] if x['name'] == 'ill' for n in x['needs']], ['May I delete the old backups?'])
        os.chmod(f, 0o700); want(f'the folder {what} is open again, {when}', (tick(a), names(a)), ('', ['good', 'ill']))
w = World(); shutil.rmtree(w.root + '/sessions'); want('a folder that is not there is no fault', tick(w.app()), '')

# the disk is full, or another program holds the database
texts = lambda s, sid: [e['text'] for e in s.events(sid) if e['k'] == 'SAY']
w = World(); a = w.app(); tick(a); n = w.store.rows('pragma page_count')[0][0]; w.store.db.execute(f'pragma max_page_count={n + 2}')
for i in range(60): w.good.say(NOW - 9 * MIN + i, f'{i} ' + 'x' * 3000)
w.good.say(NOW - 8 * MIN, 'IMPORTANT: written while the disk was full.'); said = [tick(a) for _ in range(3)]; want('a full disk is said until it is over', ['disk is full' in x for x in said], [True] * 3)
w.store.db.execute('pragma max_page_count=1000000'); want('there is room again', tick(a), ''); got = texts(w.store, w.good.id); want('nothing is lost', (len(got), got[-1]), (62, 'IMPORTANT: written while the disk was full.')); b = App(Home(w.root, store=ST.Store(w.d + '/db')), ST.Store(w.d + '/db'), '', opener=False); want('also in the file', len(texts(b.store, w.good.id)), 62)
w = World(); a = w.app(); tick(a); a.store.db.execute('pragma busy_timeout=50'); other = sqlite3.connect(w.d + '/db', isolation_level=None); other.execute('begin immediate'); w.good.say(NOW - MIN, 'While it was held.'); said = tick(a); want('another program is said', 'Another program holds' in said, True); other.execute('rollback'); other.close()
w.good.say(NOW - MIN + 5, 'And after.'); want('it goes on by itself', (tick(a), texts(a.store, w.good.id)[-2:]), ('', ['While it was held.', 'And after.']))

# a press on the page says the same reason, and not only that something went wrong
import http.client, threading
from agentview.server import Server
w = World(); a = w.app(); tick(a); web = Server(0, a, a.actions()); threading.Thread(target=web.serve_forever, daemon=True).start(); pid = json.loads(a.body)['projects'][0]['pid']
def press(do=None):
    if do: web.actions['do']['/do/project-put'] = do
    o = f'127.0.0.1:{web.port}'; c = http.client.HTTPConnection(o, timeout=9); c.request('POST', '/do/project-put', json.dumps(dict(pid=pid, on=True)), {'Content-Type': 'application/json', 'Origin': 'http://' + o, 'X-Agentview-Token': web.token})
    with contextlib.redirect_stderr(io.StringIO()): x = c.getresponse(); return x.status, json.loads(x.read()).get('why')
other = sqlite3.connect(w.d + '/db', isolation_level=None); other.execute('begin immediate'); a.store.db.execute('pragma busy_timeout=50'); want('a press while another program holds the database', press(), (500, 'another program holds the database of Agentview. Press again in a moment.')); other.execute('rollback'); other.close()
n = a.store.rows('pragma page_count')[0][0]; a.store.db.execute(f'pragma max_page_count={n}'); want('a press on a full disk', press(lambda b: a.store.set('much', 'x' * 900_000)), (500, 'the disk is full. Make room, then press again.')); want('a fault of the program is still called one', press(lambda b: 1 / 0), (500, 'an error in Agentview (ZeroDivisionError)')); web.shutdown()

# a damaged database
def rubbish(p): open(p, 'wb').write(os.urandom(40_000))
def overwritten(p):
    s = ST.Store(p); [s.set(f'k{i}', 'x' * 900) for i in range(200)]; s.db.execute('pragma wal_checkpoint(truncate)'); s.db.close()
    with open(p, 'r+b') as f: f.seek(4096 * 3); f.write(os.urandom(4096 * 12))
if hasattr(ST, 'open_store'):
    for i, spoil in enumerate((rubbish, overwritten)):
        w = World(); p = w.d + '/db'; spoil(p); before = open(p, 'rb').read(); a = w.app(ST.open_store(p)); aside = glob.glob(p + '.damaged-*'); aside = [x for x in aside if not x.endswith(('-wal', '-shm'))]; want('a damaged file is put aside as it was', [open(x, 'rb').read() == before for x in aside], [True]); said = tick(a); want('the page says where it is, and shows the sessions', (aside[0] in said, names(a)), (True, ['good', 'ill']))
        a.pages = 1; tick(a); told = a.store.get('put aside'); a.store.set('put aside', dict(told, told=told['told'] - 700)); want('it is said once', tick(a), ''); a.store.db.close(); want('the new one stays', (tick(w.app(ST.open_store(p))), len(glob.glob(p + '.damaged-*'))), ('', len(aside)))
    w = World(); p = w.d + '/db'; ST.Store(p).db.close(); other = sqlite3.connect(p, isolation_level=None); other.execute('pragma locking_mode=exclusive'); other.execute('begin exclusive')
    try: ST.open_store(p); got = 'OPEN'
    except sqlite3.OperationalError: got = 'LOCKED'
    want('a database that is only held is not put aside', (got, glob.glob(p + '.damaged-*')), ('LOCKED', []))
else: bad.append('no open_store')

# a newer Claude Code writes records that nobody here can read: it still writes, and the page says that it cannot read them
w = World(); s = w.ill; w.good.ask(NOW - 30 * MIN, 'And the roof.'); s.ask(NOW - 30 * MIN, 'Paint the door.'); s.say(NOW - 25 * MIN, 'I begin.'); s.ask(NOW - 20 * MIN, 'Go on.')
for x in (w.good, s): live(w.root, x, 'busy', name='good' if x is w.good else 'ill')
turn = lambda i: s.f.write(json.dumps(dict(sessionId=s.id, type='turn', when=i, words='A part is painted.')) + '\n') and s.f.flush()
def seen(a):
    """What the page knows of this session: how it is, does it name the unknown records, and when it was active last."""
    for x in a.home.works.values(): x.next_read = 0
    tick(a); l = next(l for p in json.loads(a.body)['projects'] for i, l in p.get('leads', {}).items() if i == s.id); return l['state'], l.get('strange'), NOW - l['last'] < MIN
a = w.app(); os.utime(s.f.name, (time.time() - 1200,) * 2); want('silent for a long time', seen(a), ('STILL', False, False)); turn(0); want('one record is no reason to say something', seen(a), ('NOW', False, True))
for i in range(6): turn(i)
want('many are', seen(a), ('NOW', True, True)); want('the other one is silent', next(l['state'] for p in json.loads(a.body)['projects'] for i, l in p.get('leads', {}).items() if i == w.good.id), 'STILL')
b = App(Home(w.root, store=a.store), a.store, '', opener=False); want('also after a restart', seen(b), ('NOW', True, True)); s.say(NOW - MIN // 2, 'The door is red.'); want('until a message can be read again', seen(a)[1], False)

# the file of a session becomes shorter while it is followed
w = World(); a = w.app(); s = w.good
for i, x in enumerate(('First', 'Second', 'Third')): s.ask(NOW - (40 - 10 * i) * MIN, x + ' task'); s.say(NOW - (35 - 10 * i) * MIN, x + ' done')
asks(s, **GOOD); tick(a); had = [(e['n'], e.get('text') or e.get('title')) for e in a.store.events(s.id)]; lines = open(s.f.name).read().split('\n')[:7]; open(s.f.name, 'w').write('\n'.join(lines) + '\n'); tick(a)
x = next(x for x in a.works if x['id'] == s.id); want('only what is in the file now, once', ([(e['n'], e.get('text') or e.get('title')) for e in a.store.events(s.id)], x['tip'], x['asking'], x['last_say']['text']), (had[:6], had[5][0], None, 'Second done'))

# a server in a process of its own starts with a damaged database and says it
shutil.rmtree(tmp + '/state'); os.makedirs(tmp + '/state'); rubbish(tmp + '/state/agentview.db'); w = World(); import socket; k = socket.socket(); k.bind(('127.0.0.1', 0)); port = k.getsockname()[1]; k.close()
p = subprocess.Popen([sys.executable, '-m', 'agentview', 'serve', '--port', str(port), '--no-open'], cwd=ROOT, env=dict(os.environ, CLAUDE_CONFIG_DIR=w.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); first = p.stdout.readline() + p.stdout.readline(); want('it starts and says it', ('was damaged' in first, 'Agentview runs' in first), (True, True)); p.terminate(); p.wait()
for d, ds, fs in os.walk(tmp): [os.chmod(os.path.join(d, f), 0o600) for f in fs if not os.path.islink(os.path.join(d, f))]
shutil.rmtree(tmp); print('broken:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
