#!/usr/bin/env python3
"""What a tile says: names that differ, a question that stands once, a taste that blocks nothing, the busiest session, a decision that fell elsewhere, and the step that waits. No model is asked: its answers are given."""
import os, re, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview import projects, view
from agentview.app import App
from agentview.mind import NEED_RULES, Notes
from agentview.sources import Home
from agentview.store import Store
from agentview.thinker import Thinker, need_key
bad = []
def want(what, got, right=True):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:300], 'should be', right)
class NoModel: calls = tokens = failures = asked = 0; state = 'on'; parallel = 2; dir = ''
def item(kind, title, standing='STOPS_HERE', session='', **k): return dict(dict(kind=kind, words='Should LOOM start the full baking now?', standing=standing, session=session, title=title, why='', open=[], decisions=[], options=[], recommends='', if_nothing='', copy='', src=[]), **k)

with tempfile.TemporaryDirectory() as tmp:
    root, P = tmp + '/claude', tmp + '/projects'; [os.makedirs(f'{P}/{n}/.git') for n in ('LOOM', 'shop', 'tool')]; os.makedirs(P + '/notes'); os.makedirs(tmp + '/play/loom-course'); T = NOW - 300 * MIN
    def session(folder, asks, status='idle', open_=None, name=''):
        s = Session(root, folder)
        for t, ask, say in asks: s.ask(t, ask); s.say(t + MIN, say) if say else None
        if open_: s.tool(NOW - 2 * MIN, None, 'Bash', command='make', description=open_)
        live(root, s, status, name); return s
    loom = session(P + '/LOOM', [(T, 'Measure the recipe, then run the full baking.', 'The recipe is measured. Should I start the full baking now?')], name='loom')
    course = session(tmp + '/play/loom-course', [(T, 'Build the course. Ask me before you publish it.', 'The course is finished. What is open is your decision whether to publish it.')], name='course')
    shop = session(P + '/shop', [(T, 'Give the page a header.', 'The header is dark blue. Do you like it?')], name='shop')
    done = session(P + '/tool', [(NOW - 90_000, 'Build the code view.', 'The code view is finished.')], name='code view')
    main = session(P + '/tool', [(T, 'Build the tool.', 'The first part is there.'), (NOW - 60 * MIN, 'Repair all points.', '')], 'busy', 'Walk all pages', 'main')
    lead = session(P, [(T, 'Lead the work on the tool.', 'It is installed.'), (NOW - 90 * MIN, 'Can I see the course?', 'Yes.\n\nI published the loom-course page, only you can open it.\n\nThe shop is untouched.'), (NOW - 50 * MIN, 'Install the update.', 'It is installed. LOOM waits for your answer: should it start the full baking now?')], name='lead')
    store = Store(); store.set('small model', 'on'); store.set('looked', NOW - 600 * MIN); home = Home(root, store=store); app = App(home, store, '', opener=False); app.tick()
    while home.unread: app.tick()
    th = Thinker(store, NoModel()); key = lambda s: app.find(s.id)['project']['key']; pid = lambda s: projects.short_id(key(s)); tile = lambda s: next(p for p in app.build()['projects'] if p['pid'] == pid(s))
    def note(s, name, now, tasks=(), **k): a = store.events(s.id, agent='', kinds=('ASK',))[0]; store.set_note(key(s), 'TASKS', NOW, 0, dict(dict(name=name, about='About it.', now=now, next='', ids={'r': dict(work=s.id, ask=a['n'], t=a['t'])}, tip=[], tasks=[dict(id=f't{i}', name=n, outcome='', state='WAITING', needs='', items=['r'], steps=[dict(name=x, state=st, result='', helpers=[]) for x, st in steps]) for i, (n, steps) in enumerate(tasks, 1)]), **k))
    def needs(s, *items): app.tick(); w = app.find(s.id); store.set_need(s.id, need_key(w), dict(needs=list(items), rules=NEED_RULES))
    titles = lambda s, ready=False: [n['title'] for n in tile(s)['needs'] if n['ready'] == ready]

    # names
    board = lambda s, title, headline='': store.set_note(s.id, 'BOARD', NOW, 0, dict(title=title, headline=headline, threads=[], tip=[0, 0, '']))
    note(done, 'Tool', 'The code view is finished.'); note(lead, 'Tool', ''); board(lead, 'Updates on the laptop'); want('a folder that only holds projects', (app.find(lead.id)['project']['holds'], app.find(loom.id)['project']['holds'], app.find(course.id)['project']['holds']), (True, False, False))
    want('its work is named after the session', (tile(lead)['name'], tile(done)['name']), ('Updates on the laptop', 'Tool')); board(lead, 'tool'); want('two names are never the same', (tile(lead)['name'], tile(done)['name']), ('tool (projects)', 'Tool'))
    want('also on the page of the project', app.project(dict(pid=pid(lead)))['name'], 'tool (projects)'); want('names that no folder has', projects.tell_apart([('~/a/x', 'Shop'), ('~/b/x', 'shop'), ('~/c', 'Other')]), {'~/a/x': 'Shop (a/x)', '~/b/x': 'shop (b/x)', '~/c': 'Other'}); board(lead, 'Updates on the laptop')

    # a question that another session only reports
    want('before the notes are there both ask', (titles(lead), titles(loom)), (['LOOM waits for your answer: should it start the full baking now?'], ['Should I start the full baking now?']))
    needs(lead, item('ANSWER', 'Should LOOM start the full baking now?', 'WAITS_ELSEWHERE', loom.id), item('READY', 'The update is installed')); p = tile(lead)
    want('it stands only at the session that waits', (titles(lead), titles(lead, True), titles(loom), p['leads'][lead.id]['state']), ([], ['The update is installed'], ['Should I start the full baking now?'], 'REST')); want('and not on the card of the result', next(w for w in app.build()['works'] if w['id'] == lead.id)['ready'][0].get('offer'), None)
    needs(lead, item('ANSWER', 'Should LOOM start the full baking now?')); want('what the notes call a question of this session is never lost, also when two ask the same words', titles(lead), ['Should LOOM start the full baking now?'])
    needs(lead, item('ANSWER', 'Should the garden be watered?', 'WAITS_ELSEWHERE')); want('it stays when the session that waits is not known here', titles(lead), ['Should the garden be watered?']); needs(lead, item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', course.id)); want('or when that one asks nothing', titles(lead), ['Should LOOM start?']); needs(lead, item('ANSWER', 'Should LOOM start the full baking now?', 'WAITS_ELSEWHERE', loom.id))
    app.find(loom.id)['led_by'] = lead.id; app.find(loom.id)['decision']['since'] = NOW; want('a led session may ask once its leader has told the owner', titles(loom), ['Should I start the full baking now?']); needs(lead, item('READY', 'The update is installed')); app.find(loom.id)['led_by'] = lead.id; app.find(loom.id)['decision']['since'] = NOW; want('before that its leader answers', titles(loom), []); app.tick()

    # who asked first, since when, and what is not read yet
    app.find(loom.id)['led_by'] = None; th.works = app.works; want('the model gets the questions of the others, but not of one that only told about a result', ([i for i, *_ in th.beside(app.find(loom.id)) if i == lead.id], [i for i, *_ in th.beside(app.find(lead.id)) if i == loom.id]), ([], [loom.id]))
    loom.say(NOW - 3 * MIN, 'The backup is finished. Should I start the full baking now? The recipe is still measured.'); app.tick(); th.works = app.works; want('an agent that was woken asks since the first time', th.first_asked(app.find(loom.id)), T + MIN)
    loom.ask(NOW - 150_000, 'update?'); loom.say(NOW - 145_000, 'Nothing new. Should I start the full baking now?'); app.tick(); th.works = app.works; want('a question how things stand is no answer', th.first_asked(app.find(loom.id)), T + MIN)
    lead.ask(NOW - 90_000, 'And now?'); lead.say(NOW - MIN, 'Should LOOM start the full baking now?'); app.tick(); th.works = app.works; app.thinker = th; doubt = lambda: [x['work'] for x in (next(w for w in app.build()['works'] if w['id'] == lead.id)['needs'][0].get('doubt') or {}).get('of', [])]; want('before it is read the card says whose question it perhaps is', (len(titles(lead)), doubt()), (1, [loom.id]))
    for s in (loom, course, shop): app.find(s.id)['alive'] = False
    want('the sentence stays when the other one is closed', (len(titles(lead)), doubt()), (1, [loom.id])); app.thinker = None; app.tick()
    needs(lead, item('ANSWER', 'Which cable is used?')); old = store.need(lead.id, need_key(app.find(lead.id))); th.works = app.works; want('a note that did not know the other question is made again', (th.new_beside(app.find(lead.id), old), th.new_beside(app.find(lead.id), dict(old, beside=[loom.id, course.id, shop.id]))), (True, False)); needs(lead, item('READY', 'The update is installed'))
    n = Notes(app.find(lead.id), store.events(lead.id, agent='')); d = n.need(lambda *a: dict(needs=[dict(item('ANSWER', 'Which option?', 'WAITS_ELSEWHERE'), words='start the full baking', same_question='[q1]', settled_by=''), dict(item('ANSWER', 'Delete the old logs?'), same_question='', settled_by=''), dict(item('ANSWER', 'Which cable?'), same_question='', settled_by=''), dict(item('READY', 'Done'), same_question='q1', settled_by=''), dict(item('ANSWER', 'Which?'), words='LOOM waits for your answer', same_question='q7', settled_by='')]), '', theirs=[(loom.id, 'LOOM: start?', re.compile('LOOM'), False)])
    want('the number that the model names says where a report points, and nothing more', [(x['standing'], x['session'], 'same_question' in x) for x in d['needs']], [('WAITS_ELSEWHERE', loom.id, False), ('STOPS_HERE', '', False), ('STOPS_HERE', '', False), ('STOPS_HERE', '', False), ('STOPS_HERE', '', False)])

    # a question of taste
    want('without notes it counts', titles(shop), ['Do you like it?']); needs(shop, item('ANSWER', 'Keep dark blue?', 'STOPS_NOTHING'), item('READY', 'The header is in')); want('taste blocks nothing', (titles(shop), tile(shop)['leads'][shop.id]['state']), ([], 'REST')); want('it is still said beside the result', next(w for w in app.build()['works'] if w['id'] == shop.id)['ready'][0]['offer'], 'Do you like it?')
    needs(shop); want('notes that say nothing about it hide nothing', titles(shop), ['Do you like it?'])

    # the busiest open session leads
    want('the busiest one', projects.leading([app.find(done.id), app.find(main.id)])['id'], main.id); board(main, 'Tool', 'It walks all pages after the repair.'); want('its sentence', tile(main)['now'], 'It walks all pages after the repair.'); note(done, 'Tool', 'All points are being repaired.', lead=main.id); want('that of the project when it was made about this one', tile(main)['now'], 'All points are being repaired.')
    texts, _ = projects.items(store, [app.find(done.id), app.find(main.id)], lambda w, b: w['id'], str, lambda s, n: (s or '')[:n]); want('the model knows which one leads', [('THIS ONE LEADS' in x, main.id in x) for x in sorted(texts, key=lambda x: main.id in x)], [(False, False), (True, True)])

    # a decision that fell elsewhere
    note(course, 'LOOM course', 'The course is finished. It waits for your decision to publish.'); needs(course, item('ANSWER', 'Publish the course?')); th.works = app.works; w = app.find(course.id); told = th.told([w]); want('what was said about it elsewhere', [(x['by'], x['text']) for x in told], [('AGENT', 'I published the loom-course page, only you can open it.')]); want('with the request before it', told[0]['asked'], 'Can I see the course?')
    due = lambda: 'NEED' in th.wants(app.find(course.id), NOW + 5 * MIN, True); n = need_key(w); want('the question is read again', due()); store.set_need(course.id, n, dict(store.need(course.id, n), later=told[0]['t'], made=NOW)); want('once', due(), False); store.set_need(course.id, n, dict(store.need(course.id, n), rules=1)); want('and when the rules are new', due())
    class Says:
        state = 'on'
        def __init__(self, **k): self.k = k
        def __call__(self, system, prompt, schema, timeout=90): self.prompt = prompt; return dict(needs=[dict(item('ANSWER', 'Publish the course?', 'SETTLED'), **dict(dict(words='your decision whether to publish it', settled_by=''), **self.k))])
    for by, right in (('o1', 'SETTLED'), ('', 'STOPS_HERE'), ('o7', 'STOPS_HERE')): want(f'settled by "{by}"', Notes(w, store.events(course.id, agent='')).need(Says(settled_by=by), '', heard=dict(o1=dict(work=lead.id, by='AGENT', said='It is published.', t=NOW)))['needs'][0]['standing'], right)
    th.model = Says(settled_by='o1'); th.model.calls = th.model.tokens = 0; th.think('NEED', w, NOW); want('the model reads the report', '[o1]' in th.model.prompt and 'I published the loom-course page' in th.model.prompt and 'The shop is untouched' not in th.model.prompt); p = tile(course); want('it does not say any more that it waits', ([n['title'] for n in p['needs'] if not n['put']], p['now']), ([], 'The course is finished.'))
    note(course, 'LOOM course', 'It waits for your decision to publish.'); want('a tile is never without a sentence', tile(course)['now'], 'The course is finished.')
    want('a short name counts too', th.told([app.find(shop.id)])[0]['text'], 'The shop is untouched.'); want('a place has no name to look for', th.told([app.find(lead.id)]), [])

    for x in ('You decide whether to publish it.', 'Your yes or no is needed on nine files.', 'Nothing runs until you answer.', 'It waits for your decision to publish.'): want('left out when nothing is asked: ' + x, view.settled('It is finished. ' + x), 'It is finished.')
    for x, y in (('PR #12 is still open. The baseline is ready.', 'The baseline is ready.'), ('#12 was merged. #15 is not merged.', '#12 was merged. #15 is not merged.'), ('#5460 is not merged.', '#5460 is not merged.')): want('a merged change is not called open', view.merged(x, {'#12'}), y)
    st = lambda *l: [x['title'] for x in view.once([view.step(x, '', s, [], {}, False) for x, s in l], {})]
    want('a step in other words is listed once', st(('Label every photo as day or night', 'DONE'), ('Count and cross-check the labels', 'DONE'), ('Label your photos as day or night', 'DONE'), ('Cross-check the labels and counts', 'DONE')), ['Label every photo as day or night', 'Count and cross-check the labels'])
    want('other rounds and open steps stay', len(st(('Measure round 2 candidates', 'DONE'), ('Measure round 3 candidates', 'DONE'), ('Write the report page', 'DONE'), ('Write the report page', 'NOW'))), 4)
    want('what the owner decided stays', view.settled('You decided to publish it.'), 'You decided to publish it.')

    # the yellow mark
    marks = lambda s: [[(x['title'], x['st']) for x in t['steps']] for t in tile(s)['tasks']]
    for steps, right in (([('Measure it', 'DONE'), ('Run the baking', 'LATER')], [('Measure it', 'DONE'), ('Run the baking', 'NEEDS')]), ([('Measure it', 'DONE'), ('Run the baking', 'STOPPED'), ('Write it up', 'LATER')], [('Measure it', 'DONE'), ('Run the baking', 'NEEDS'), ('Write it up', 'NEXT')]), ([('Measure it', 'DONE')], [('Measure it', 'DONE'), ('Your answer', 'NEEDS')]), ([('Measure it', 'NOW'), ('Run the baking', 'LATER')], [('Measure it', 'NEEDS'), ('Run the baking', 'NEXT')])):
        note(loom, 'LOOM', '', [('Speed up the oven', steps)]); want(f'the mark in {steps}', marks(loom), [right])
    want('the head of a table is no sentence', [view.first('| Part | Presses | Dead ends |\n|---|---|---|\n| A | 3 | 0 |\n\nI pressed every link of this part.'), view.first('| Part | Presses |')], ['I pressed every link of this part.', '| Part | Presses |'])
    want('what needs no owner has no mark', view.waiting([dict(st='DONE')]), None)
print('tiles: all right' if not bad else f'tiles: {len(bad)} wrong'); sys.exit(bool(bad))
