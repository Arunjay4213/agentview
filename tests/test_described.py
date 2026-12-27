"""The Code page describes the code of a task only while the task has that code."""
import json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, NOW, Session, live
from agentview import codeview, projects as P, thinker
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, should):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
asked = []
class Model:
    state = 'on'
    calls = tokens = failures = asked = 0; parallel = 2
    def __call__(self, system, prompt, schema, **k):
        asked.append(prompt); ids = [w.split(']')[0] for w in prompt.split('[') if w[:1] == 'p' and w[1:2].isdigit()]
        return dict(way=[], main=[dict(part='x', id=ids[0])]) if 'way' in schema['properties'] else dict(about='It adds numbers.', main=[dict(id='p1', say='Adds two numbers.', lines=[])])
with tempfile.TemporaryDirectory() as tmp:
    root, F = f'{tmp}/claude', f'{tmp}/calc'; os.makedirs(F + '/.git'); s = Session(root, F); at = lambda m: NOW - m * MIN
    def write(t, name, text, before=None): s.tool(t, t + 500, 'Write', 'ok', dict(filePath=f'{F}/{name}', type='update' if before else 'create', content=text, originalFile=before), file_path=f'{F}/{name}', content=text); open(f'{F}/{name}', 'w').write(text)
    s.ask(at(60), 'Add numbers.'); write(at(59), 'add.py', 'def add(a, b):\n    return a + b\n'); s.ask(at(40), 'Take numbers away.'); write(at(39), 'minus.py', 'def minus(a, b):\n    return a - b\n'); s.say(at(38), 'Done.'); live(root, s)
    store = Store(); store.set('small model', 'on'); store.set('looked', NOW); app = App(Home(root, store=store), store, '', opener=False); app.tick()
    while app.home.unread: app.tick()
    key = app.find(s.id)['project']['key']; asks = store.events(s.id, agent='', kinds=('ASK',)); ids = {f'r{i + 1}': dict(work=s.id, ask=e['n'], t=e['t']) for i, e in enumerate(asks)}; ids.update(c1=dict(work=s.id, changes=[at(59), at(59)], t=at(59)), c2=dict(work=s.id, changes=[at(39), at(39)], t=at(39)))
    def note(one, two, state='DONE'):
        task = lambda i, name, items: dict(id=i, name=name, outcome='', state=state, needs='', items=items, steps=[dict(name='Write it', state='DONE' if state == 'DONE' else 'NOW', result='', helpers=[])])
        store.set_note(key, 'TASKS', NOW, 0, dict(name='Calc', about='', now='', next='', ids=ids, tip=[1, [s.id]], rules=P.RULES, moved={}, homes={}, tasks=[task('t1', 'Add numbers', one), task('t2', 'Take away', two)])); app.codes.held.clear(); app.coded.clear(); app.tick()
    def describe(): app.thinker = types.SimpleNamespace(model=Model()); app.describe(key); app.thinker = None
    page = lambda: {t['id']: (bool(t['code']), t['edits']) for t in app.project(dict(pid=P.short_id(key)))['tasks']}; about = lambda i: [m['id'] for m in store.note(key, 'CODE:' + i)['main']]
    note(['r1', 'c1'], ['r2', 'c2']); describe(); want('each task has its code', (about('t1'), about('t2')), (['add.py#add'], ['minus.py#minus'])); want('and the page says it', {i: c for i, (c, _) in page().items()}, dict(t1=True, t2=True))
    # the next list sorts all of it into the first task
    note(['r1', 'r2', 'c1', 'c2'], []); describe(); want('a task without code is not described', page()['t2'], (False, False)); n = len(asked); describe(); want('and nobody asks again', len(asked), n)
    # a computer that does not answer: nobody knows whether the code is gone
    note(['r1', 'c1'], ['r2', 'c2']); describe(); want('it has code again', page()['t2'][0], True); real = app.task_code; app.task_code = lambda *a: dict(real(*a), files=[], away=['laptop']); describe(); want('a computer that is off changes nothing', page()['t2'][0], True); app.task_code = real
    # while it works a sentence can be five minutes old, but not one about code that went to another task
    note(['r2', 'c2'], ['r1', 'c1'], 'WORKING'); describe(); want('the code of the two was mixed up', (about('t1'), about('t2')), (['minus.py#minus'], ['add.py#add']))
    # a sentence from an older version of the program is not shown
    store.set_note(key, 'CODE:t1', NOW, 0, dict(store.note(key, 'CODE:t1'), form=codeview.FORM - 1)); want('an older form is left out until it is written again', page()['t1'][0], False); describe(); want('then it is there', page()['t1'][0], True)
    # a new list alone is a reason to look again
    th = thinker.Thinker(store, Model()); th.describe = lambda k: None; due = lambda t: [k for k, *_ in th.code_due(app.works, t, True)]
    store.set('described:' + key, dict(tip=NOW, t=NOW, form=codeview.FORM)); want('nothing new', due(NOW + 6 * MIN), []); store.set_note(key, 'TASKS', NOW + MIN, 0, store.note(key, 'TASKS')); want('a new list', due(NOW + 6 * MIN), [key])
print('\n'.join(bad) or 'described: all right'); sys.exit(bool(bad))
