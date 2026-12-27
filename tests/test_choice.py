#!/usr/bin/env python3
"""What the owner chose is what is sent, or nothing: the small model reads a message again and gives its questions and options in another order, or others. And a computer that does not answer for a while closes no question.
In a real browser, with stand-ins for Claude Code (see test_deliver.py), the notes written by hand, and a second computer behind a line that can be cut. Needs node, the browser under tools/shot, and tmux."""
import json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, '..'); sys.path[:0] = [ROOT, HERE]
from agentview import deliver as D, manage as M, remote as L
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
from agentview.mind import NEED_RULES
from agentview.thinker import need_key
if not shutil.which('tmux') or not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('choice: SKIPPED, there is no tmux, no node or no browser here'); sys.exit(0)
if not [a for a in sys.argv[1:] if not a.startswith('PICTURES=')]:   # all parts: two halves at once, each with its own server and sessions
    halves = [subprocess.Popen([sys.executable, __file__, f'HALF={i}', *sys.argv[1:]]) for i in (0, 1)]; signal.signal(signal.SIGTERM, lambda *_: [h.terminate() for h in halves]); sys.exit(any([h.wait() for h in halves]))

tmp = tempfile.mkdtemp(prefix='agentview-test-'); tmux, ids, bad, TOKEN = f'agentview-auto{os.getpid()}c', {}, [], 'x' * 40
env = {k: v for k, v in os.environ.items() if not k.startswith(('TMUX', 'CLAUDE'))}
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right, flush=True)
def tm(*a): return subprocess.run(['tmux', '-L', tmux, '-f', '/dev/null', *a], capture_output=True, text=True, env=env)
def session(name, what='IDLE', root='here'):
    sid = ids[name] = str(uuid.uuid4()); at = f'{tmp}/{name}'; os.makedirs(at); os.makedirs(f'{tmp}/{root}', exist_ok=True); tm('new-session', '-d', '-s', name, '-x', '90', '-y', '30', '-c', at, sys.executable, HERE + '/test_deliver.py', 'stand-in', f'{tmp}/{root}', sid, what, '')
    log = f'{tmp}/{root}/projects/p/{sid}.jsonl'
    while not os.path.exists(log): time.sleep(.05)
    with open(log, 'a') as f: f.write(json.dumps(dict(type='custom-title', sessionId=sid, customTitle=name)) + '\n')
def item(title, *options, **more): return dict(dict(kind='ANSWER', standing='STOPS_HERE', told=True, title=title, why='', options=[dict(label=o, leads_to='') for o in options], recommends='', if_nothing='', copy='', src=[], open=[], decisions=[], session=''), **more)
def noted(name, *items):
    """A reading of the last message of this session by the small model."""
    w = until(name, lambda: next((w for w in app.works if w['id'].endswith(ids[name]) and need_key(w)), None)); store.set_need(w['id'], need_key(w), dict(needs=list(items), beside={}, later=0, made=int(time.time() * 1000), rules=NEED_RULES)); app.wake.set(); return w
def until(what, ok, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if x := ok(): return x
        time.sleep(.05)
    want('never came: ' + what, False, True)
class Line(threading.Thread):
    """The way to the second computer. While it is cut, every connection is refused."""
    def __init__(self, port): super().__init__(daemon=True); self.to, self.cut, self.open = port, False, []; self.s = socket.create_server(('127.0.0.1', 0)); self.port = self.s.getsockname()[1]
    def run(self):
        while True:
            a, _ = self.s.accept()
            if self.cut: a.close(); continue
            b = socket.create_connection(('127.0.0.1', self.to)); self.open += [a, b]; [threading.Thread(target=self.copy, args=x, daemon=True).start() for x in ((a, b), (b, a))]
    def copy(self, a, b):
        try:
            while d := a.recv(65536): b.sendall(d)
        except OSError: pass
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
    def set(self, cut):
        self.cut = cut
        for s in self.open if cut else []:
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass

KEEP, DROP = 'Keep the old one', 'Delete the old one'; OLD, DB, COLOUR = 'What about the old data?', 'Which database should it use?', 'Which colour for the header?'
two = lambda: [item(DB, 'SQLite', 'Postgres'), item(COLOUR, 'Green', 'Blue')]
STEPS = {   # what the page asks for by "DO word name"
    'old': lambda n: noted(n, item(OLD, KEEP, DROP)), 'turned': lambda n: noted(n, item(OLD, DROP, KEEP)), 'others': lambda n: noted(n, item(OLD, DROP, 'Move the old one')), 'one': lambda n: noted(n, item(OLD, DROP)),
    'two': lambda n: noted(n, *two()), 'two-turned': lambda n: noted(n, *two()[::-1]), 'colour': lambda n: noted(n, two()[1]), 'reworded': lambda n: noted(n, item('Should the shop go online today?', 'Yes', 'No')),
    'decided': lambda n: noted(n, item(DB, 'SQLite', 'Postgres', standing='SETTLED', decided=dict(work=ids['pair'], by='OWNER', said='Postgres', t=1))),
    'named': lambda n: named(n, 't1'), 'merged': lambda n: named(n, 't2', moved=dict(t1='t2')),
    'cut': lambda n: line.set(True), 'starting': lambda n: starting(), 'mend': lambda n: (r.__dict__.pop('lost', None), line.set(False))}
def named(name, id, **k):
    """The notes give the only task of this project its name, or another one."""
    w = until(name, lambda: next((w for w in app.works if w['id'] == ids[name]), None)); a = store.events(w['id'], agent='', kinds=('ASK',))[0]
    store.set_note(w['project']['key'], 'TASKS', int(time.time() * 1000), 0, dict(name=name, about='', now='', next='', tip=[], ids={'r': dict(work=w['id'], ask=a['n'], t=a['t'])}, tasks=[dict(id=id, name=f'Look at the old folder ({id})', outcome='', state='WAITING', needs='', items=['r'], steps=[dict(name='Look', state='NOW', result='', helpers=[])])], **k)); app.wake.set()
def starting():
    """The program there was started again and still reads old records."""
    line.set(True); r.lost = lambda problem: (setattr(r, 'reach', 'STARTING'), app.wake.set()); r.lost(None)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
try:
    for n in ('turns', 'changes', 'keys', 'pair', 'away', 'words', 'held', 'direct', 'names', 'told', 'gone', 'again'): session(n)
    for n, what in dict(kindle='QUESTION', harbour='QUESTION', lamp='IDLE').items(): session(n, what, 'there')
    c = L.Collector(Home(tmp + '/there', store=Store())); far = L.CollectServer('127.0.0.1', 0, TOKEN, c); [threading.Thread(target=f, daemon=True).start() for f in (far.serve_forever, c.run)]; line = Line(far.server_address[1]); line.start()
    store = Store(); app = App(Home(tmp + '/here', store=store), store, '', opener=False); r = L.Remote('studio', '127.0.0.1', line.port, TOKEN, store, app.wake.set); app.remotes.append(r); r.start(); D.PROOF_SECONDS = 5
    s = Server(0, app, app.actions()); [threading.Thread(target=f, daemon=True).start() for f in (s.serve_forever, app.run)]
    # the server looks at the words of a choice again, whatever the page believes
    if 'HALF=1' not in sys.argv:
        w = noted('direct', item(OLD, KEEP, DROP)); card = until('the card', lambda: next((x for x in app.needs(app.find(w['id']), set(), None) if x['options']), None)); chosen = lambda q, all_, one: [dict(question=q, options=all_, chosen=[one])]
        def send(**k):
            i = uuid.uuid4().hex; a = D.send(app, dict(id=i, work=w['id'], kind='MESSAGE', pid=w['pid'], procStart=w['proc'], n=card['n'], question=OLD, text=f'About "{OLD}": {KEEP}', **k)); until('an end', lambda: D.status(app, i)['state'] != D.SENDING); return D.status(app, i)
        for what, k in dict(options=chosen(OLD, [KEEP, 'Move the old one'], KEEP), question=chosen('What about the new data?', [KEEP, DROP], KEEP)).items(): a = send(chosen=k); want(f'other {what} than now: nothing is sent', (a['state'], 'has changed' in (a['why'] or '')), (D.REFUSED, True))
        noted('direct', item(OLD, DROP, KEEP)); want('another order is no other choice', send(chosen=chosen(OLD, [KEEP, DROP], KEEP))['state'], D.DELIVERED)
    p = subprocess.Popen(['node', HERE + '/choice.mjs', f'http://127.0.0.1:{s.port}/', tmp, json.dumps(ids), *sys.argv[1:]], stdout=subprocess.PIPE, text=True)
    for l in p.stdout:
        do = l.split()
        if do[:1] == ['DO']: STEPS[do[1]](do[2] if do[2:] else None)
        else: print(l.strip(), flush=True)
    p.wait()
finally:
    sock = tm('display-message', '-p', '#{socket_path}').stdout.strip(); tm('kill-server')
    if sock and os.path.exists(sock): os.remove(sock)
    shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush(); os._exit(bool(bad or p.returncode))
