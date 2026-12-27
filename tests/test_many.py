"""Many sessions: what was read for each of them is kept, and between two looks Agentview rests. 41 were enough to keep one processor core busy without end."""
import os, sys, tempfile, threading, time
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
from invented import MIN, NOW, Session, live
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
from agentview.things import Things
bad = []
def want(what, ok, got=''):
    if not ok: bad.append(what); print('WRONG', what, got)
root = tempfile.mkdtemp(); os.environ['AGENTVIEW_STATE'] = root + '/state'; os.makedirs(root + '/state'); N = 50
for i in range(N): s = Session(root + '/claude', f'/home/you/row-{i % 9}'); s.title('custom-title', f'row {i}'); s.ask(NOW - 60 * MIN, f'Plant row {i}.'); s.say(NOW - (50 - i % 40) * MIN, f'Row {i} is planted.'); live(root + '/claude', s, name=f'row {i}', pid=os.getpid()); s.f.close()
store = Store(); app = App(Home(root + '/claude', store=store), store, '', opener=False); app.tick()
while app.home.unread: app.tick()
for w in app.works: app.things.index(w['id'])
want('what was read of every session is still there', all(app.things.ready(w['id']) for w in app.works), sum(app.things.ready(w['id']) for w in app.works)); app.unnamed = []; app.tick(); want('nothing has to be read again', (len(app.works), app.unnamed) == (N, []), len(app.unnamed))
shown = {str(i) for i in range(100)}; t = Things(store, lambda i: dict(folder='/x') if i in shown else {})
for i in range(100): t.index(str(i))
shown = {str(i) for i in range(100, 130)}
for i in range(100, 220): t.index(str(i))
want('what no picture needs goes away', len(t.indexes) < 75 and shown <= set(t.indexes), len(t.indexes))
# whatever is always missing: reading ahead does not take the pause away
app.things.ready = lambda sid: False; app.build = lambda b=app.build: (time.sleep(.1), b())[1]; looks = app.looks; threading.Thread(target=app.run, daemon=True).start(); time.sleep(6); looks = app.looks - looks; app.stopping = True; app.wake.set()
want('it rests between two looks', looks <= 12, looks)
print('many:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
