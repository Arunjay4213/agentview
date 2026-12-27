"""Faults that were found by looking for them, each as the steps that showed it."""
import json, os, socket, sqlite3, sys, tempfile, threading, time
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
from invented import MIN, NOW, Session, live
from agentview import records as R
from agentview.app import App
from agentview.server import owner_of
from agentview.sources import Home
from agentview.store import Store
from agentview.thinker import Thinker
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print(f'WRONG {what}: {got!r}, and it should be {right!r}')

# whose program is it: every way to reach this computer has an owner
if os.path.exists('/proc/net/tcp'):
    s = socket.create_server(('127.0.0.1', 0)); port = s.getsockname()[1]
    for name, family, source, to in (('the usual way', socket.AF_INET, None, '127.0.0.1'), ('another address of this computer', socket.AF_INET, '127.0.0.2', '127.0.0.1'), ('an IPv6 socket', socket.AF_INET6, None, '::ffff:127.0.0.1'), ('both', socket.AF_INET6, '::ffff:127.5.5.5', '::ffff:127.0.0.1')):
        try: c = socket.socket(family)
        except OSError: continue   # no IPv6 here
        if source: c.bind((source, 0))
        c.connect((to, port)); a, client = s.accept(); want(f'{name}: the owner is known', owner_of(client, s.getsockname()), os.getuid()); a.close(); c.close()
    s.close()

# messages of a person that begin alike are all theirs, and what a timer repeats stands there as such
root = tempfile.mkdtemp(); w = Session(root, '/home/you/lamp-shop'); texts = [f'Please go on with the next step: the {x}.' for x in ('lamps', 'moths', 'sounds')]; again = 'Look whether the lamps of the shop are still on.'
for i, x in enumerate(texts + [again] * 3): w.ask(NOW - (60 - 5 * i) * MIN, x); w.say(NOW - (58 - 5 * i) * MIN, f'Done, number {i}.')
def run(i, command, out):
    b = w.tool(NOW - (20 - i) * MIN, NOW - (19 - i) * MIN, 'Bash', out=out, command=command, description='Run the tests')
for i, (c, out) in enumerate((('sh tests/run.sh', 'ok lamps\nFAIL moths\nFAIL sounds'), ('sh tests/run.sh', 'moths: 3 wrong'), ('pytest', '4 passed'), ('sh tests/run.sh', 'Failed to find the old list, made a new one\nall right'))): run(i, c, out)
live(root, w, 'idle', pid=os.getpid()); store = Store(); app = App(Home(root, store=store), store, '', opener=False); app.tick()
talk = [(e['text'], e.get('via')) for e in app.talk(dict(id=w.id))['talk'] if e['k'] == R.ASK]; want('nothing that was written is missing', [x for x, _ in talk], texts + [again] * 3); want('and only the repeated one is automatic', [v == 'AUTO' for _, v in talk], [False] * 3 + [True] * 3)
work = next(x for x in app.works if x['id'] == w.id); want('the last request is one of the person', work['last_ask']['text'], texts[2])
runs = [e for e in store.events(w.id, agent='', kinds=(R.CALL,)) if e.get('check') == 'TEST']; want('failed tests are failed, whatever the exit code says', [e['status'] for e in runs], [R.FAILED, R.FAILED, R.OK, R.OK]); want('and without a number nothing is said about the result', [app.check_said(e)['kind'] for e in runs], ['TESTS_FAILED', 'TESTS_FAILED', 'TESTS_PASSED', 'TESTS_RAN'])

# a full disk in the moment when a note is finished
class Quiet: calls = tokens = 0; state = 'on'; busy = 0; parallel = 2
t = Thinker(store, Quiet()); was = store.set
def full(k, v): raise sqlite3.OperationalError('database or disk is full')
t.busy.add(('x', 'TASKS')); store.set = full
try: t.guarded(lambda: None, ('x', 'TASKS'))
except sqlite3.Error: pass
store.set = was; want('the place of a note is given back, also when the disk is full', ('x', 'TASKS') in t.busy, False)
# the same after Agentview was started again, also with a state that an earlier version stored under the first 30 letters
W = 'Look at the state of the work and tell me what is next'; sent = []; R.Fold.ref = None; fold = R.Fold(sink=sent.append); [fold.ask(W, NOW + i, 'TYPED') for i in range(2)]; fold = R.Fold(state=json.loads(json.dumps(fold.s)), sink=sent.append); want('the same words for the third time after a restart come from a script', fold.ask(W, NOW + 5, 'TYPED')['via'], 'AUTO')
fold = R.Fold(sink=sent.append); [fold.ask(W + x, NOW + i, 'TYPED') for i, x in enumerate((' in A', ' in B'))]; s_ = json.loads(json.dumps(fold.s)); s_['heads'] = {W[:30]: [q for x in s_['heads'].values() for q in x]}; fold = R.Fold(state=s_, sink=sent.append); want('other words with the same beginning do not', [fold.ask(W + x, NOW + 9, 'TYPED')['via'] for x in (' in C', ' in A')], ['TYPED', 'TYPED']); want('but these do', fold.ask(W + ' in A', NOW + 10, 'TYPED')['via'], 'AUTO')
# on a busy computer a look takes long because it has to wait. Then the next one comes soon, and only one that computes much is followed by a long rest
def looks(work, seconds):
    app = App(Home(tempfile.mkdtemp(), store=Store()), Store(), '', opener=False); app.pages, app.home.unread = 1, 0; at = []; app.tick = lambda: (at.append(time.time()), work())
    threading.Thread(target=app.run, daemon=True).start(); time.sleep(seconds); app.stopping = True; app.wake.set(); return len(at)
def compute(s, t=None):
    t = time.thread_time()
    while time.thread_time() - t < s: pass
want('looks in 4.5 seconds when each waits for one', looks(lambda: time.sleep(1), 4.5) >= 2, True); want('and when each computes for one', looks(lambda: compute(1), 4.5), 1)
# a session that began long ago and is read in parts keeps its beginning
from agentview import sources
root = tempfile.mkdtemp(); a = Session(root, '/home/you/lamp-shop'); DAY = 24 * 60 * MIN; a.ask(NOW - 45 * DAY, 'Count the lamps.'); [a.say(NOW - 45 * DAY + i * MIN, f'Lamp {i}.') for i in range(1, 2500)]; a.say(NOW - 9 * MIN, 'All are counted.'); live(root, a)
part, sources.PART = sources.PART, 0; store = Store(); app = App(Home(root, store=store), store, '', opener=False); app.tick(); parts = app.home.unread
for _ in range(9): app.tick()
sources.PART = part; got = store.events(a.id); want('it is read in parts, and all of it stays', (parts, app.home.unread, len(got), got[0]['text']), (1, 0, 2501, 'Count the lamps.'))
# an old session that the owner opened stays whole: when the first reading ends, a day later, and when it goes on
root = tempfile.mkdtemp(); old = Session(root, '/home/you/shed'); old.ask(NOW - 40 * DAY, 'Paint the old shed.'); old.say(NOW - 40 * DAY + MIN, 'It is painted.'); os.utime(old.f.name, (NOW / 1000 - 40 * 86400,) * 2)
b = Session(root, '/home/you/lamp-shop'); b.ask(NOW - 2 * DAY, 'Count.'); [b.say(NOW - 2 * DAY + i * 1000, f'Number {i}.') for i in range(1, 2500)]
sources.PART = 0; store = Store(); app = App(Home(root, store=store), store, '', opener=False); app.tick(); app.home.wanted.add(old.id); first = lambda: [e['text'] for e in store.events(old.id, kinds=('ASK',))]
for _ in range(9): app.tick()
sources.PART = part; want('all is read, and the old one is whole', (app.home.unread, first()), (0, ['Paint the old shed.'])); app.pruned -= 2 * 86400; app.tick(); want('a day later too', first(), ['Paint the old shed.'])
old.ask(NOW - MIN, 'Now the door.'); old.f.flush(); app.home.works[old.id].next_read = 0; app.tick(); app.tick(); want('and when it goes on', first(), ['Paint the old shed.', 'Now the door.'])
print('audit2:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
