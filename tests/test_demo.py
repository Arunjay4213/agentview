"""`agentview demo` without `claude`, in an empty home folder. An audit hook inside the program reports every file it writes, every program it starts and every connection it opens."""
import http.client, json, os, signal, subprocess, sys, tempfile, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, ROOT)
bad = []
def want(name, got, right=True):
    if got != right: bad.append(f'{name}: {str(got)[:300]}, should be {str(right)[:300]}')

WATCH = r'''
import os, sys
TMP = os.path.realpath(os.environ["TMPDIR"]); real = os.path.realpath
def watch(event, args):
    path = None
    if event == "open" and isinstance(args[0], (str, bytes)) and ((args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) or set(args[1] or "") & set("wax+")): path = args[0]
    elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.symlink", "os.truncate"): path = args[0]
    elif event == "sqlite3.connect" and args[0] != ":memory:": path = args[0]
    elif event == "subprocess.Popen" and sys.platform != "linux" and args[0] == "ps": pass   # without /proc it asks ps which sessions run
    elif event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "socket.connect", "socket.getaddrinfo"): os.write(2, f"FORBIDDEN {event} {args!r}\n".encode())
    if path is not None and os.fsdecode(path) != os.devnull and not isinstance(path, int):
        path = os.fsdecode(path)
        if os.path.isabs(path) and not real(path).startswith(TMP + os.sep): os.write(2, f"FORBIDDEN {event} {path}\n".encode())
sys.addaudithook(watch)
sys.path.insert(0, sys.argv.pop(1)); from agentview.__main__ import main; sys.exit(main())
'''

def get(port, path): c = http.client.HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET', path); r = c.getresponse(); return r.status, r.read().decode()
class Page:
    """Reads /live as a browser does."""
    def __init__(self, port): self.port = port; c = http.client.HTTPConnection('127.0.0.1', port, timeout=20); c.request('GET', '/live'); self.lines = c.getresponse(); self.token = get(port, '/')[1].split('name="token" content="')[1].split('"')[0]
    def picture(self):
        while True:
            l = self.lines.readline().decode()
            if l.startswith('data: {'): return json.loads(l[6:])
    def until(self, name, test, seconds):
        end = time.time() + seconds
        while time.time() < end:
            p = self.picture()
            if test(p): return p
        bad.append(f'{name}: did not happen in {seconds} seconds'); return p
    def do(self, path, body):
        o = f'127.0.0.1:{self.port}'; c = http.client.HTTPConnection(o, timeout=5); c.request('POST', path, json.dumps(body), {'Content-Type': 'application/json', 'Origin': 'http://' + o, 'X-Agentview-Token': self.token}); return json.loads(c.getresponse().read())
def needs(p): return {n['title']: n for w in p['works'] for n in w['needs']}
def state(p, id): return next(w['decision']['state'] for w in p['works'] if w['id'] == id)

# -- the command, as a stranger starts it -----------------------------------------
box = tempfile.mkdtemp(prefix='agentview-test-'); home, tmp, empty = (os.path.join(box, x) for x in ('home', 'tmp', 'bin'))
for d in (home, tmp, empty): os.mkdir(d)
if sys.platform != 'linux': os.symlink('/bin/ps', empty + '/ps')
p = subprocess.Popen([sys.executable, '-B', '-c', WATCH, ROOT, 'demo', '--port', '0', '--no-open'], cwd=home, env=dict(HOME=home, TMPDIR=tmp, PATH=empty), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
    port = int(p.stdout.readline().split('127.0.0.1:')[1].rstrip('/\n')); code, html = get(port, '/'); want('the page', (code, 'app.js' in html), (200, True)); want('one folder', len(os.listdir(tmp)), 1)
    page = Page(port); first = page.until('all invented work is read', lambda p: len(p['works']) == 7, 20); n = needs(first)
    want('each finished step has a time', [s['title'] for p in first['projects'] for t in p.get('tasks', []) for s in t['steps'] if s['st'] == 'DONE' and not (s['end'] or s['seen'])], [])
    want('needs at the start', set(n), {'How long should a gift voucher be valid?', 'Start the test database for your old rides'})
    want('states', [state(first, x) for x in ('vouchers', 'languages', 'old-rides', 'climb', 'level-7', 'saved-games', 'planets')], ['NEEDS_YOU', 'WORKING_IN_BACKGROUND', 'WORKING', 'YOUR_TURN', 'WORKING', 'WORKING', 'WORKING'])
    want('refused steps', next(w['refused']['hinders'] for w in first['works'] if w['id'] == 'old-rides')); want('projects', len(first['projects']), 4); want('says that it is a demo', 'demo' in first['demo']); want('records not understood', first['unread'], 0)
    for w in first['works']:   # every sentence has records behind it
        code, d = get(port, '/read/work?id=' + w['id']); d = json.loads(d); want('work ' + w['id'], (code, bool(d['ledger'])), (200, True))
        for m in d['moments']: want('proof of ' + m['headline'], len(json.loads(get(port, '/read/evidence?' + __import__('urllib.parse').parse.urlencode(dict(id=w['id'], src=json.dumps(m['src']))))[1])) >= 1)
    want('an unprepared question', 'demo' in json.loads(get(port, '/read/answer?ask=' + page.do('/do/ask', dict(question='How is the weather?'))['ask'])[1])['why'])
    want('a prepared question', 'German' in json.loads(get(port, '/read/answer?ask=' + page.do('/do/ask', dict(question='What did you decide without asking me?'))['ask'])[1])['answer'])
    page.do('/do/send', dict(id='test-send-0', work='vouchers', kind='MESSAGE', text='One more thing')); time.sleep(1.5); s = json.loads(get(port, '/read/sending?id=test-send-0')[1]); want('a message while it asks', (s['state'], 'Answer that first' in s['why']), ('REFUSED', True))
    q = n['How long should a gift voucher be valid?']; send = dict(id='test-send-1', work='vouchers', kind='OPTION', answers=[dict(options=[2], text=None)], n=q['n']); want('sending', page.do('/do/send', send)['state'], 'SENDING')
    page.until('the answer goes on', lambda x: state(x, 'vouchers') == 'WORKING', 5); s = json.loads(get(port, '/read/sending?id=test-send-1')[1]); want('delivered', (s['state'], 'demo' in s['why']), ('DELIVERED', True))
    page.do('/do/send', dict(send, id='test-send-2')); time.sleep(1.5); want('a second answer', json.loads(get(port, '/read/sending?id=test-send-2')[1])['state'], 'REFUSED')
    want('a sending that never came', get(port, '/read/sending?id=nothing-sent')[0], 404)
    page.until('one session finishes by itself', lambda x: state(x, 'saved-games') == 'YOUR_TURN', 45)
finally: p.send_signal(signal.SIGTERM)
err = p.communicate(timeout=15)[1]
want('messages', err, ''); want('end', p.returncode, 0); want('left in the temporary folder', os.listdir(tmp), []); want('left in the home folder', os.listdir(home), [])
if sys.platform != 'linux': os.unlink(empty + '/ps')
for d in (home, tmp, empty): os.rmdir(d)
os.rmdir(box)

# -- the session rests and only its subagents run: Escape cannot stop them, a message can
from agentview import manage as M
from agentview.demo import DemoApp
with tempfile.TemporaryDirectory(prefix='agentview-test-') as d:
    a = DemoApp(d); a.tick(); of = lambda: next(w for w in a.build()['works'] if w['id'] == 'languages'); w = of(); stop = w['send']['stop'] if 'stop' in w['send'] else w['stop']
    a.story.receive(dict(work='languages', kind='MESSAGE', text='Stop the subagent "Translate into Dutch".'), {}); time.sleep(4); a.tick(); want('one subagent is stopped, the other goes on', ([h.title for h in a.story.sessions['languages'].team.values() if h.fold.s['turn_ended'] is None], of()['decision']['state']), (['Check the German texts'], 'WORKING_IN_BACKGROUND'))
    want('nothing to interrupt', (stop['can'], stop['tell']), (False, M.TELL)); sent = {}; a.story.receive(dict(work='languages', kind='MESSAGE', text=stop['tell']), sent); time.sleep(4); a.tick()   # a pause of 3 seconds is not yet a rest
    want('the message stops them', (sent.get('state'), of()['decision']['state'], [h.agent for h in a.story.sessions['languages'].team.values() if h.fold.s['turn_ended'] is None], a.build()['unread']), ('DELIVERED', 'YOUR_TURN', [], 0))

# -- the whole story, without waiting ------------------------------------------------
with tempfile.TemporaryDirectory(prefix='agentview-test-') as d:
    a = DemoApp(d); a.tick()
    for _, act in a.story.BEATS: getattr(a.story, act)(); a.tick()
    n = needs(a.build()); want('needs at the end', len(n), 4)
    def answer(title, **b): sent = {}; x = n[title]; a.story.receive(dict(b, work=x['work'], n=x['n']), sent); a.tick(); want('answer to ' + title, sent.get('state'), 'DELIVERED')
    answer('May it put level 7 on the test page?', kind='PERMISSION', allow=False); answer('Should the German shop get its English tea names back?', kind='MESSAGE', text='Yes, English names'); answer('How long should a gift voucher be valid?', kind='TEXT', answers=[dict(options=[], text='Two weeks')])
    long = 'START ' + 'word ' * 1000 + 'END'; sent = {}; a.story.receive(dict(work='old-rides', kind='MESSAGE', text=long), sent); a.tick(); want('a long message arrives whole', (sent.get('state'), [e['text'][-7:] for e in a.store.events('old-rides', agent='', kinds=('ASK',))][-1]), ('DELIVERED', 'ord END'))
    a.story.receive(dict(work='old-rides', kind='MESSAGE', text='x' * 50_001), sent); want('one that is too long is refused, as in a real sending', (sent['state'], sent['why']), ('REFUSED', 'The text is longer than 50000 characters.'))
    try: a.start(dict(id='too-long', folder=a.story.folder('ride-diary'), text='x' * 50_001)); want('so is the first message of a new session', 'started', 'refused')
    except ValueError as e: want('so is the first message of a new session', str(e), 'The text is longer than 50000 characters.')
    for id in a.story.sessions: a.story.sessions[id].tmux and a.story.receive(dict(work=id, kind='MESSAGE', text='Hello'), {})
    a.tick(); want('needs after all answers', set(needs(a.build())), set()); want('records not understood', a.build()['unread'], 0)
if bad: print('\n'.join(bad)); sys.exit(1)
print('The demo works.')
