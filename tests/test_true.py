"""Is what the page says about the tasks true: who did a step, in which task a subagent stands, when something ended, what is stopped? Where the records do not show it, nothing may be said."""
import copy, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, NOW, Session, live
from agentview import code, projects as P, thinker, view
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, should=True):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
step = lambda name, state='DONE', helpers=(), **k: dict(dict(name=name, state=state, result='', helpers=list(helpers)), **k)
task = lambda name, items, steps=(), state='WORKING', **k: dict(dict(name=name, outcome='', state=state, needs='', items=list(items), steps=list(steps)), **k)
names = lambda steps: [s['name'] for s in steps]

# -- the tasks of the subagents ------------------------------------------------------
# a finished task and one that goes on share a request. Its address leads to another task only when that one has what was asked for in it alone
ids = {'r1': dict(work='A', ask=1, t=1), 'r2': dict(work='A', ask=2, t=2), 'r3': dict(work='A', ask=3, t=3)}
old = dict(ids=ids, moved={'t9': 't1', 't1': 't2'}, tasks=[task('Draw the page', ['r1', 'r2'], state='DONE', id='t1'), task('Test the page', ['r2', 'r3'], id='t2')])
new = P.keep_ids(dict(tasks=[task('Test the page', ['r2', 'r3'])]), ids, old)
want('a finished task is not taken over through one shared request', sorted(t['id'] for t in new['tasks']), ['t1', 't2']); want('an address that is there leads nowhere else', new['moved'], {'t9': 't1'})
new = P.keep_ids(dict(tasks=[task('Draw the page', ['r1', 'r2'], state='DONE'), task('Test the page', ['r2']), task('Something new', ['r3'])]), ids, dict(old, tasks=old['tasks'][:1]))
want('an address is never given out again', all(t['id'] not in ('t2', 't9') for t in new['tasks'] if t['name'] != 'Draw the page'))
new = P.keep_ids(dict(tasks=[task('Draw the page', ['r1'], state='DONE'), task('Test the page', ['r3'])]), ids, dict(old, moved={})); want('a request that the list left out stays in its task', {t['id']: sorted(t['items']) for t in new['tasks']}, {'t1': ['r1', 'r2'], 't2': ['r2', 'r3']})

coarse = P.keep_ids(dict(tasks=[task('See everything on one page', ['r1', 'r2', 'r3'])]), ids, dict(old, moved={}, tasks=[task('See everything on one page', ['r1'], id='t1'), task('Test the page', ['r2'], id='t2'), task('Write the guide', ['r3'], id='t3')]))
want('one list cannot put several tasks into one', (sorted(t['id'] for t in coarse['tasks']), coarse['moved']), (['t1', 't2', 't3'], {})); want('the same task in slightly other words', P.keep_ids(dict(tasks=[task('Stop answers reaching the wrong session', ['r1'])]), ids, dict(old, moved={}, tasks=[task('Stop answers from reaching the wrong session', ['r3'], id='t5')]))['tasks'][0]['id'], 't5')

# a subagent of another session, and one from before the order. The words of the small model say otherwise
ids = {'a': dict(work='A', ask=1, t=100 * MIN), 'b': dict(work='B', ask=1, t=0), 'h1': dict(work='B', helpers=['other']), 'h2': dict(work='A', helpers=['before']), 'h3': dict(work='A', helpers=['right'])}; starts = dict(other=200 * MIN, before=50 * MIN, right=120 * MIN)
note = dict(ids=ids, homes=dict(other=['t1'], before=['t1'], right=['t1']), tasks=[task('One', ['a'], [step('Read', helpers=['h1', 'h2', 'h3'])], id='t1'), task('Two', ['b'], id='t2')])
want('only what can be true', P.timely(copy.deepcopy(note), starts)['homes'], {'right': ['t1']}); want('nor in a step', P.timely(copy.deepcopy(note), starts)['tasks'][0]['steps'][0]['helpers'], ['h3'])
want('one that has its task stays there, also when the requests are named in another way', P.timely(copy.deepcopy(note), starts, {}, {'before'})['homes'], {'before': ['t1'], 'right': ['t1']})
P.put_in(n := copy.deepcopy(dict(note, homes={}, nowhere=[])), {'x': dict(work='B', helpers=['other']), 'y': dict(work='A', helpers=['right'])}, {1: ['x', 'y']}, starts); want('sorted only where it fits', n['homes'], {'right': ['t1']})

# old notes become right by themselves, also before the next list. One project after the other gets a new list
was = dict(copy.deepcopy(note), homes=dict(other=['t1'], before=['t2'], right=['t1'], unknown=['t2']), moved={'t1': 't2', 't5': 't2'}); now_ = P.renewed(was, starts)
want('an old note', (now_['homes'], now_['moved']), ({'right': ['t1']}, {'t5': 't2'})); want('the old note itself is untouched', was['homes']['before'], ['t2']); want('a new note stays', P.renewed(n := dict(was, rules=P.RULES), starts) is n)

# ten lists in a row, and each time the small model names, groups and orders the tasks in another way
def ten():
    base = {'r1': dict(work='A', ask=1, t=0), 'r2': dict(work='A', ask=2, t=100 * MIN), 'r3': dict(work='B', ask=1, t=0)}; who = {f'a{i}': ('A', i * 20 * MIN) for i in range(1, 11)} | {f'b{i}': ('B', i * 20 * MIN) for i in range(1, 6)}
    ids = dict(base, **{'h' + a: dict(work=w, helpers=[a]) for a, (w, _) in who.items()}); starts = {a: t for a, (_, t) in who.items()}; note, seen = None, {}
    for k in range(10):
        h = ['h' + a for a in who]; h = h[k:] + h[:k]; three = [task(f'Build the shop {k}', ['r1'] + (['r2'] if k % 3 == 1 else []), [step('Build', helpers=h[:5])], 'DONE' if k % 2 else 'WORKING'), task('Test the shop', [] if k % 4 == 2 else ['r2'], [step('Test', 'NOW', h[5:10])]), task('Guide', ['r3'], [step('Write', 'NOW', h[10:])])]
        if k % 5 == 3: three.pop(0)
        settled = set((note or {}).get('homes') or {}); note = P.timely(dict(P.keep_ids(dict(tasks=three[k % 3:] + three[:k % 3]), ids, note, k + 1), ids=ids), starts, {}, settled)
        for a, ts in note['homes'].items(): seen.setdefault(a, []).append(ts)
    return seen, starts, note
seen, starts, note = ten(); want('they stay at their task', {a: ts for a, ts in seen.items() if any(x != ts[0] for x in ts)}, {}); want('and they have one', len(seen) >= 10); want('of their own session', {t for a, ts in note['homes'].items() if a[0] == 'b' for t in ts} & {t for a, ts in note['homes'].items() if a[0] == 'a' for t in ts}, set())

# -- steps ---------------------------------------------------------------------------
want('the same step in other words', (P.same_step('Apply the first repairs', 'Apply the first repairs for points 1, 2 and 4'), P.same_step('Test round 2', 'Test round 3'), P.same_step('Read all', 'Ship it')), (True, False, False))
want('no step twice', names(P.keep_steps([step('Reproduce the double question', 'NOW')], [step('Reproduce the double question on the model', 'NOW'), step('Apply fixes')], {})), ['Reproduce the double question on the model', 'Apply fixes'])
want('nor when an older list had it twice', names(P.keep_steps([], [step('Reproduce the question'), step('Reproduced the question')], {})), ['Reproduce the question'])
want('finished between two lists', [s.get('seen') for s in P.keep_steps([step('Read'), step('Build')], [step('Read'), step('Build', 'NOW')], {}, made=7)], [None, 7]); want('and it keeps that time', P.keep_steps([step('Build')], [step('Build', seen=7)], {}, made=9)[0]['seen'], 7)
want('a step that is finished when it is first seen is new too', [(s['name'], s.get('seen')) for s in P.keep_steps([step('Read'), step('Draw')], [step('Read'), step('Build', 'NOW')], {}, made=7)], [('Read', None), ('Draw', 7)])
short = dict(ids=dict(r1=dict(work='A', ask=1, t=1)), moved={}, tasks=[task('Draw the page', ['r1'], [step('Draw')], state='DONE', id='t1')]); more = dict(r1=dict(work='A', ask=1, t=1), r2=dict(work='A', ask=2, t=2)); at = lambda *ts: [(s['name'], s.get('seen')) for t in P.keep_ids(dict(tasks=list(ts)), more, short, 7)['tasks'] for s in t['steps']]
want('asked for and finished between two lists', at(task('Draw the page', ['r1'], [step('Draw')], state='DONE'), task('Write the guide', ['r2'], [step('Write')], state='DONE')), [('Draw', None), ('Write', 7)]); want('an old request in a new task is nothing new', at(task('Something else', ['r1'], [step('Draw')], state='DONE')), [('Draw', None)])
short['tasks'][0]['steps'] = [step('Draw', seen=5), step('Colour', 'NOW')]; want('a new request does not take the time away', at(task('Draw the page', ['r1', 'r2'], [step('Draw'), step('Colour'), step('Print')])), [('Draw', 5), ('Colour', 7), ('Print', None)])

# -- sentences -----------------------------------------------------------------------
want('a decision of the owner has its own place', view.settled('The course is finished and no agent is running. Publishing the page is still open for you to decide.'), 'The course is finished and no agent is running.')
want('what goes on stays', view.settled('The agent decides which picture is open first. Six pages are open.'), 'The agent decides which picture is open first. Six pages are open.')
want('nothing about gaps in the records', (view.seen('Four testers ran; their results are not in the records seen.'), view.seen('The records do not show whether it was kept.'), view.seen('It was repeated on the real records.')), ('', '', 'It was repeated on the real records.'))

want('letter by letter as it was written', [view.settled(x + ' The choice between red and blue waits for your answer.') for x in ('src/app.py is written and tested.', 'npm test passes on both computers.', 'v0.1.5 is released, e.g. for the shop.')], ['src/app.py is written and tested.', 'npm test passes on both computers.', 'v0.1.5 is released, e.g. for the shop.'])
want('what comes after a sentence that goes can speak about it', view.settled('The study has finished and nothing is running. The report and five drafts wait for your decision. None were applied.'), 'The study has finished and nothing is running.'); want('nothing is mended', (view.settled('It is built, e.g. with your approval. More follows.'), view.settled('Your decision is needed on red or blue. Then it goes on.')), ('', ''))

want('the page counts the subagents', [view.counted(x) for x in ('Four blind tasters liked the rye. Four fresh testers tried it.', 'It was read by three reviewers.', 'Four of ten auditors finished: a burnt crust. The oven is hot.', 'The list shows 3 agents at once.', 'One helper found the leak.', 'Three loaves and two pies.')],
    ['Four blind tasters liked the rye. Fresh testers tried it.', 'It was read by reviewers.', 'The oven is hot.', 'The list shows 3 agents at once.', 'One helper found the leak.', 'Three loaves and two pies.'])
want('a moment that has passed', [view.overtaken(x) for x in ('The oven door is repaired in a copy. It closes.', 'It is ready to merge.', 'The tests run in a copy of the shop.')], ['It closes.', '', 'The tests run in a copy of the shop.'])

# -- a task that an agent began itself ---------------------------------------------------
ids = {'r': dict(work='A', ask=1, t=0), 'c': dict(work='A', changes=[5 * MIN, 6 * MIN], t=6 * MIN), 'h': dict(work='A', helpers=['one']), 'd': dict(work='B', changes=[5 * MIN, 6 * MIN], t=6 * MIN)}; starts = dict(one=4 * MIN)
note = dict(ids=ids, homes=dict(one=['t2']), tasks=[task('Asked for', ['r'], id='t1'), task('Repair the tabs', ['c'], [step('Repair', helpers=['h'])], 'DONE', id='t2'), task('Of another session', ['d'], id='t3')])
n = P.timely(copy.deepcopy(note), starts); want('it keeps its changes and its subagent', (n['tasks'][1]['items'], n['tasks'][1]['steps'][0]['helpers'], n['homes']), (['c'], ['h'], {'one': ['t2']})); want('nothing of this session belongs to a task of another one', P.goals(note, 'A'), [0, 1])
new = P.keep_ids(dict(tasks=[task('Asked for', ['r'])]), ids, dict(n, moved={})); want('and it stays when the next list leaves it out', [(t['id'], names(t['steps'])) for t in new['tasks'] if t['id'] == 't2'], [('t2', ['Repair'])])
new = P.keep_ids(dict(tasks=[task('Asked for', ['r'])]), ids, dict(n, moved={}, tasks=[n['tasks'][0], dict(n['tasks'][1], items=[])])); want('also with subagents only', [t['id'] for t in new['tasks']], ['t1', 't2'])

# -- the page, from invented records ---------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    root = tmp + '/claude'; T = NOW - 180 * MIN
    def session(name, status='idle', asks=True, **k):
        os.makedirs(f'{tmp}/projects/{name}/.git', exist_ok=True); s = Session(root, f'{tmp}/projects/{name}')
        if asks: s.ask(T, 'Give the page a header.')
        live(root, s, status, 'x-1', k.pop('source', 'derived'), **k); return s
    halted = session('halted'); halted.tool(T + MIN, T + 2 * MIN, 'Bash', command='make'); halted.w(T + 50 * MIN, 'user', message=dict(role='user', content=[dict(type='text', text='[Request interrupted by user]')]))
    dead = session('dead', pid=999_999_9); dead.tool(T + 20 * MIN, None, 'Bash', command='make')
    never = session('never', asks=False); never.w(T, 'user', message=dict(role='user', content='<command-name>/clear</command-name>'))
    silent = session('silent', 'busy'); silent.tool(T + MIN, T + 2 * MIN, 'Bash', command='make')
    done = session('done'); done.say(T + 30 * MIN, 'The header is dark blue.')
    new = session('fresh'); new.say(T + MIN, 'Now I read the files.')
    store = Store(); store.set('small model', 'on'); store.set('looked', NOW - 600 * MIN); home = Home(root, store=store); app = App(home, store, '', opener=False); app.tick()
    while home.unread: app.tick()
    key = lambda s: app.find(s.id)['project']['key']; tile = lambda s: app.project(dict(pid=P.short_id(key(s)))); one = lambda s: [(x['state'], [(y['st'], y['end']) for y in x['steps']]) for x in tile(s)['tasks']]
    # without notes
    want('stopped by the owner', one(halted), [('HALTED', [('HALTED', T + 50 * MIN)])]); want('finished: its last words', one(done), [('DONE', [('DONE', T + 30 * MIN)])]); want('silent is not working', one(silent)[0][0], 'STILL')
    want('cut off is not finished', [[st for st, _ in l] for _, l in one(dead)], [['CUT']]); want('never asked is not finished', [[st for st, _ in l] for _, l in one(never)], [['NEXT']])
    want('a new session is called by its words', app.find(new.id)['title'] in (None, '') and next(l['name'] for l in tile(new)['leads'].values()), 'Give the page a header')

    # with notes: a step that its session did itself, one that nobody knows, the time of the end
    a = lambda s: store.events(s.id, agent='', kinds=('ASK',))[0]
    def note(s, *tasks, **k): e = a(s); store.set_note(key(s), 'TASKS', NOW, 0, dict(dict(name='P', about='', now='It goes on.', next='', ids={'r': dict(work=s.id, ask=e['n'], t=e['t'])}, tip=[], rules=P.RULES, homes={}, tasks=[dict(t, id=f't{i}') for i, t in enumerate(tasks, 1)]), **k)); app.tick()
    note(done, task('Draw the header', ['r'], [step('Draw it'), step('Check it')], 'DONE')); t = tile(done)['tasks'][0]
    want('no time that nobody knows', [s['end'] for s in t['steps']], [None, None]); want('without subagents it was the session itself', [s['itself'] for s in t['steps']], [True, True])
    note(done, task('Draw the header', ['r', 'c'], [step('Draw it'), step('Check it')], 'DONE'), ids={'r': dict(work=done.id, ask=a(done)['n'], t=T), 'c': dict(work=done.id, changes=[T + 5 * MIN, T + 9 * MIN], t=T + 9 * MIN)}); want('nor from a change that was only sorted into the task', [s['end'] for s in tile(done)['tasks'][0]['steps']], [None, None])
    note(halted, task('Draw the header', ['r'], [step('Draw it', 'NOW')])); t = tile(halted)['tasks'][0]; want('stopped, with notes', (t['state'], t['steps'][0]['st'], t['steps'][0]['end']), ('HALTED', 'HALTED', T + 50 * MIN))
    note(done, task('Draw the header', ['r'], [step('Draw it', 'NOW')])); want('nobody works, but nobody stopped it', tile(done)['tasks'][0]['steps'][0]['st'], 'PAUSED')
    note(done, task('Draw the header', ['r'], [step('Merge it', 'STOPPED')])); want('a word of the notes is no stop', tile(done)['tasks'][0]['steps'][0]['st'], 'PAUSED')

    note(halted, task('Draw the header', ['r'], [step('Draw it', 'STOPPED')], 'STOPPED')); t = tile(halted)['tasks'][0]; want('stopped, and the notes were made after it', (t['state'], t['steps'][0]['st'], t['steps'][0]['end']), ('HALTED', 'HALTED', T + 50 * MIN))
    note(halted, task('Draw the header', ['r'], [step('Draw it'), step('Check it', 'LATER')], 'STOPPED'), task('Old work', ['x'], [step('Try it', 'STOPPED')], 'STOPPED'), ids={'r': dict(work=halted.id, ask=a(halted)['n'], t=T), 'x': dict(work=halted.id, changes=[T - 9 * MIN, T - 8 * MIN], t=T - 8 * MIN)}); want('only the task on which it worked last', [t['state'] for t in tile(halted)['tasks']], ['HALTED', 'PAUSED'])
    note(halted, task('Draw the header', ['r'], [step('Draw it')], 'DONE'), task('Old work', ['x'], [step('Try it', 'STOPPED')], 'STOPPED'), ids={'r': dict(work=halted.id, ask=a(halted)['n'], t=T), 'x': dict(work=halted.id, changes=[T - 9 * MIN, T - 8 * MIN], t=T - 8 * MIN)}); want('an older task was not stopped by it', [t['state'] for t in tile(halted)['tasks']], ['DONE', 'PAUSED'])
    note(halted, task('Draw the header', ['r'], [step('Draw it')], 'DONE')); want('what was finished stays finished', tile(halted)['tasks'][0]['state'], 'DONE')

    # who did it: with a subagent whose step is not known, nothing is said. A newer one goes to its own group only
    w = copy.deepcopy(app.find(done.id)); h = lambda i, title, start, state='FINISHED', run=None: dict(id=i, title=title, parent='', start=start, end=start + MIN if state == 'FINISHED' else None, last=start + MIN, calls=3, state=state, asked='', said='', run=run)
    def page(w, note): return view.project(dict(key='k', name='P', works=[w]), note, {w['id']: dict(decision=w['decision'], needs=[], ready=[], name='x')}, lambda w: 'x', NOW, 0)
    base = dict(name='P', about='', now='', next='', ids={'r': dict(work=w['id'], ask=1, t=T), 'h1': dict(work=w['id'], helpers=['one'])}, tip=[], made=T + 30 * MIN, rules=P.RULES, homes={'one': ['t2']}, tasks=[task('Build it', ['r'], [step('Build', 'NOW')], id='t1'), task('Audit it', ['r'], [step('Prepare'), step('Run the audits', 'NOW', ['h1'])], id='t2')])
    p = page(dict(w, helpers=[h('one', 'audit:look', T + 5 * MIN)]), base)
    want('nothing about who did it', [s['itself'] for t in p['tasks'] for s in t['steps']], [False] * 3)
    busy = dict(w, decision=dict(w['decision'], state='WORKING_IN_BACKGROUND')); p = page(dict(busy, helpers=[h('one', 'audit:look', T + 5 * MIN), h('two', 'audit:keyboard', T + 40 * MIN, 'RUNNING'), h('three', 'repair the shop', T + 41 * MIN, 'RUNNING')]), base); at = {i: s['title'] for t in p['tasks'] for s in t['steps'] for i in s['agents']}
    want('a new subagent stands beside its group, or nowhere', at, {'one': 'Run the audits', 'two': 'Run the audits'})
    p = page(dict(w, replaced_by='other', helpers=[]), dict(base, tasks=base['tasks'][:1])); want('a newer session took over', (p['tasks'][0]['state'], p['tasks'][0]['out']), ('DONE', 'A newer session took over this work.'))
    p = view.project(dict(key='k', name='P', works=[dict(w, helpers=[], alive=True, decision=dict(w['decision'], state='WORKING'))]), dict(base, tasks=[task('Build it', ['r'], [step('Build')], 'DONE', id='t1')]), {}, lambda w: 'x', NOW, 0, {'t1': NOW}); want('a task that the owner closed gets no new step', [s['title'] for s in p['tasks'][0]['steps']], ['Build'])
    p = page(dict(w, helpers=[h(i, i, T + MIN) for i in ('one', 'two', 'three')]), dict(base, homes={}, ids=dict(base['ids'], h2=dict(work=w['id'], helpers=['one', 'two', 'three']), h3=dict(work=w['id'], helpers=['three'])), tasks=[task('Label it', ['r'], [step('Label all', 'DONE', ['h2']), step('Check the labels', 'DONE', ['h3'])], id='t1')])); want('one of a group that another step names alone', [s['agents'] for s in p['tasks'][0]['steps']], [['one', 'two'], ['three']])
    # subagents of a task that no step names
    two = dict(busy, helpers=[h('one', 'dig', T + 5 * MIN), h('two', 'water', T + 6 * MIN, 'RUNNING')]); of = dict(base, homes=dict(one=['t1'], two=['t1'])); seen_ = lambda p: [(t['state'], [(s['title'], s['st'], s['agents']) for s in t['steps']], t['others']) for t in p['tasks']]
    want('one at work makes a step', seen_(page(two, dict(of, tasks=[task('Plant', ['r'], [step('Dig'), step('Sell', 'LATER')], id='t1')]))), [('WORKING', [('Dig', 'DONE', []), ('Still at work', 'NOW', ['two']), ('Sell', 'NEXT', [])], ['one'])]); want('a task that the owner closed stays closed', [(t['state'], names([dict(name=s['title']) for s in t['steps']])) for t in view.project(dict(key='k', name='P', works=[two]), dict(of, tasks=[task('Plant', ['r'], [step('Dig')], id='t1')]), {}, lambda w: 'x', NOW, 0, {'t1': NOW})['tasks']], [('DONE', ['Dig'])])
    # a session that the notes do not know, or that works on something else
    other = lambda state, id='B': dict(w, id=id, helpers=[], alive=True, first_ask=dict(text='Write a manual.', t=T), last_ask=dict(text='Write a manual.', t=T), decision=dict(w['decision'], state=state)); lines = lambda x, tip: [(t['title'], t['state']) for t in view.project(dict(key='k', name='P', works=[dict(w, helpers=[]), x]), dict(base, tip=[2, tip], tasks=[task('Build it', ['r'], [step('Build')], 'DONE', id='t1')]), {}, lambda w: 'x', NOW, 0)['tasks'][1:]]
    want('new and at work', lines(other('WORKING'), [w['id']]), [('Write a manual', 'WORKING')]); want('new and finished', lines(other('YOUR_TURN'), [w['id']]), [('Write a manual', 'DONE')]); want('known, and in no task, and it rests', lines(other('YOUR_TURN'), [w['id'], 'B']), []); want('one that asks has its question there', lines(other('NEEDS_YOU'), [w['id']]), []); want('one of the task has no second line', lines(other('WORKING', w['id']), [w['id']]), [])
    # one renewal at a time
    class Quiet: calls = tokens = failures = asked = 0; parallel = 2; dir = ''
    th = thinker.Thinker(store, Quiet()); th.works = app.works
    for s in (done, halted, silent): note(s, task('Draw the header', ['r'], [step('Draw it', 'NOW')]), rules=None)
    for s in (done, halted, silent, new): store.set_note(s.id, 'BOARD', NOW, 0, dict(title='x', headline='', threads=[], tip=[0, 0, '']))
    n = {k: store.note(k, 'TASKS') for k in map(key, (done, halted, silent))}
    for k, x in n.items(): x.update(tip=next(t for g, _, t in [(g, p, t) for g, p, t in th.projects_due(app.works, NOW + 9e9)] if g == k) if any(g == k for g, *_ in th.projects_due(app.works, NOW + 9e9)) else x['tip']); store.set_note(k, 'TASKS', NOW, 0, x)
    want('after an update one project after the other', len([g for g, *_ in th.projects_due(app.works, NOW + 1000) if g in n]), 1)

# -- whose code it is ------------------------------------------------------------------
c = lambda id, spans, **k: dict(dict(id=id, name=id, spans=spans, placed=[], steps=[], agents=set(), papers=()), **k); by = lambda t: dict(work='A', agent='', t=t)
want('two tasks of one request: not known which', code.tasks_at('x.py', ([by(50)], True), [c('t1', [('A', 0, 100)]), c('t2', [('A', 0, 100)])]), []); want('the only one', code.tasks_at('x.py', ([by(50)], True), [c('t1', [('A', 0, 100)]), c('t2', [('A', 100, 200)])]), ['t1'])
want('a document from before the order', (code.asked_by(dict(work='A', t=1), c('t1', [('A', 5 * MIN, 9 * MIN)])), code.asked_by(dict(work='B', t=6 * MIN), c('t1', [('A', 5 * MIN, 9 * MIN)])), code.asked_by(dict(work='A', t=6 * MIN), c('t1', [('A', 5 * MIN, 9 * MIN)]))), (False, False, True))
print('\n'.join(bad) or 'true: all right'); sys.exit(bool(bad))
