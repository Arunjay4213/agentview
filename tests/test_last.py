"""The small model gets the last message of a session whole, and no result is cut off without a word. A message that just stops reads like work that is not finished."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, NOW, Session, live
from agentview import mind, projects as P, records as R, thinker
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

# everything that can hold a result or a wish: the model sees the end, and a gap says whose gap it is. Not one of them just stops
words = lambda n, end: ' '.join(f'word{i}' for i in range(n)) + ' ' + end; e = lambda k, **x: dict(dict(k=k, n=1, t=NOW, text=words(3000, 'THE END.')), **x)
for name, record in dict(request=e(R.ASK), message=e(R.SAY), program=e(R.PEER), command=e(R.NOTE, status='FINISHED', title='Bake'), helper=e(R.CALL, tool='Agent', title='Bake', detail='', status='OK')).items():
    l = mind.line(record, 'r1'); want(f'{name}: its beginning, its end and the gap', ('word3 ' in l, 'THE END.' in l, GAP in l), (True, True, True))
h = lambda i, said, **x: dict(dict(id=f'h{i}', title=f'Helper {i}', parent='', run=None, start=NOW - 9 * MIN + i, last=NOW, end=NOW, state='FINISHED', asked='Bake.', said=said), **x)
def seen(helpers): return mind.Notes(dict(helpers=helpers, workflows=[], last_say=None, last_ask=None), [])._helpers(0)
t = seen([h(1, words(700, 'THE END.'))]); want('the report of one helper is whole', ('word350 ' in t, 'THE END.' in t, GAP in t), (True, True, False))
t = seen([h(i, words(700, f'END {i}.')) for i in range(20)]); want('of twenty all are there, each with its end', ([i for i in range(20) if f'END {i}.' not in t], 'more helpers left out' in t), ([], False))
t = seen([h(1, words(900, 'and so…'), said_end='THE REAL END.')]); want('the end of a report that is too long to be stored', ('THE REAL END.' in t, GAP in t), (True, True))

# a workflow with phases: one that is finished does not look as if it went on while the next one runs
hs = [dict(h(i, ''), run='w1', phase='Explore') for i in range(30)] + [dict(h(i, '', state='RUNNING'), run='w1', phase='Discuss') for i in range(30, 36)]; f = dict(title='Ideas', start=NOW, state='RUNNING')
got = P.in_phases(f, hs, mind.short); want('each phase with its own helpers and its own state', [(len(ids), state, words_.split('"')[1]) for _, words_, state, ids, _ in got], [(30, '30 FINISHED', 'Explore'), (6, '6 RUNNING', 'Discuss')])
want('without phases it is one', [(state, len(ids)) for _, _, state, ids, _ in P.in_phases(f, [dict(x, phase=None) for x in hs], mind.short)], [('RUNNING', 36)])
print('\n'.join(bad) or 'last: all right'); sys.exit(bool(bad))
