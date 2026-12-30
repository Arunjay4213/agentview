"""The small model gets the last message of a session whole. A message that just stops reads like work that is not finished."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, NOW, Session, live
from agentview import projects as P, thinker
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, should):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
GAP = 'Agentview left out a part here'
class Model:
    state = 'on'; calls = tokens = failures = asked = 0; parallel = 2
    def __init__(self): self.got = {}
    def __call__(self, system, prompt, schema, **k):
        kind = next(n for n in ('threads', 'tasks', 'needs') if n in schema['properties']); self.got[kind] = prompt
        return dict(title='Bakeries', headline='', threads=[]) if kind == 'threads' else dict(needs=[]) if kind == 'needs' else dict(name='Bakeries', about='', now='The answer is given.', next='Agents check the last bakery.', tasks=[dict(name='Compare the bakeries', outcome='', state='STOPPED', needs='', items=['s1r1'], steps=[dict(name='Compare', state='DONE', result='', helpers=[])])])
def told(text, status='idle', before=None):
    """What the model reads about a session that said this at last: {kind of note: prompt}, and the page of the project."""
    with tempfile.TemporaryDirectory() as tmp:
        root, F = f'{tmp}/claude', f'{tmp}/town'; os.makedirs(F + '/.git'); s = Session(root, F); s.ask(NOW - 9 * MIN, 'Which bakeries are open on Sunday?')
        if before: s.say(NOW - 8 * MIN, before); s.ask(NOW - 7 * MIN, 'And on Monday?')
        s.say(NOW - 6 * MIN, text)
        if status == 'busy': s.ask(NOW - MIN, 'Look again.')
        live(root, s, status); store = Store(); store.set('small model', 'on'); store.set('looked', NOW); app = App(Home(root, store=store), store, '', opener=False); app.tick()
        while app.home.unread: app.tick()
        w = app.find(s.id); m = Model(); th = thinker.Thinker(store, m); th.works = [w]; key = w['project']['key']
        th.think('BOARD', w, NOW); th.need_key(w) and th.think('NEED', w, NOW); th.tasks(key, [w], [1, [w['id']], 0, 0, 0], NOW); return m.got, app.project(dict(pid=P.short_id(key)))
long = lambda n, end: 'Seven bakeries. ' + ' '.join(f'Bakery {i} is open.' for i in range(n)) + ' ' + end

got, page = told(long(110, 'The seventh one is closed.'))   # about 2300 letters
want('every note knows the end', {k: ('The seventh one is closed.' in p, 'Bakery 60 is open.' in p, GAP in p) for k, p in got.items()}, {k: (True, True, False) for k in ('threads', 'tasks', 'needs')})
want('when all rest, no agent does something next', page['next'], ''); want('while one works, it is told', told('Done.', 'busy')[1]['next'], 'Agents check the last bakery.')

got, _ = told(long(1000, 'The seventh one is closed.'))   # longer than what is stored
want('of a very long one the beginning and the end, and who left out the rest', {k: ('Seven bakeries.' in p, 'The seventh one is closed.' in p, GAP in p) for k, p in got.items()}, {k: (True, True, True) for k in ('threads', 'tasks', 'needs')})
got, _ = told(long(300, 'The seventh one is closed.'))   # the two parts that are stored overlap: nothing is missing, and nothing stands there twice
want('nothing is missing', {k: (all(f'Bakery {i} is open.' in p for i in range(300)), p.count('Bakery 280 is open.'), GAP in p) for k, p in got.items()}, {k: (True, 1, False) for k in ('threads', 'tasks', 'needs')})
got, _ = told('All are open.', before=long(200, 'The market is closed.'))   # an earlier message
want('an earlier one in short, with its end', ('Seven bakeries.' in got['threads'], 'The market is closed.' in got['threads'], GAP in got['threads'], 'Bakery 100 is open.' in got['threads']), (True, True, True, False))
print('\n'.join(bad) or 'last: all right'); sys.exit(bool(bad))
