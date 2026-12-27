#!/usr/bin/env python3
"""What the owner puts away: a question with "Not now" or together with its task, and a whole project. It counts nowhere, also after a restart, it is never lost, and something new brings the project back. Also: who answered in the demo, a question about a whole project, and what stands behind a sentence."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import projects, records as R
from agentview.app import App, NotThere
from agentview.demo import DemoApp
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, should=True):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
now = lambda: int(time.time() * 1000)

with tempfile.TemporaryDirectory() as tmp:
    root, F = f'{tmp}/claude', f'{tmp}/garden'; os.makedirs(F); s = Session(root, F); s.title('custom-title', 'garden work'); s.ask(now() - 60 * MIN, 'Plant the roses.'); s.say(now() - 50 * MIN, 'The roses are planted.\n\nShall I water them each day?'); live(root, s, status='idle', name='garden')
    def start(): store = Store(f'{tmp}/db'); store.set('looked', now() - 90 * MIN); a = App(Home(root, store=store), store, '', opener=False); a.may_open = False; a.tick(); return a
    def garden(a): a.tick(); return next(p for p in a.build()['projects'] if p['open'])
    def note(a):
        g = projects.group(a.works)[0]; ids = {f'r{i}': dict(work=s.id, ask=e['n'], t=e['t']) for i, e in enumerate(a.store.events(s.id, agent='', kinds=(R.ASK,)))}
        a.store.set_note(g['key'], 'TASKS', now(), 0, dict(name='garden', about='', now='', next='', tip=[], ids=ids, homes={}, nowhere=[], tasks=[dict(id='t1', name='Plant the roses', outcome='', state='WORKING', needs='', items=list(ids), steps=[dict(name='Water them', result='', state='NOW', helpers=[])])]))
    asked = lambda a: [(n['title'], n['put']) for n in garden(a)['needs']]; closed = lambda a: bool(garden(a)['tasks'][0].get('closed')); step = lambda a: garden(a)['tasks'][0]['steps'][0]['st']; Q = 'Shall I water them each day?'
    a = start(); note(a); p = garden(a); pid, i = p['pid'], p['needs'][0]['id']; want('asked', asked(a), [(Q, False)]); want('its step needs the owner', step(a), 'NEEDS')
    a.dismiss([i]); want('put away: still in the picture', asked(a), [(Q, True)]); want('nobody is called', len(a.stuck()), 0); want('it did not leave by itself', a.store.get('settled') or [], [])
    a.stopping = True; b = start(); want('put away after a restart', asked(b), [(Q, True)]); b.undismiss([i]); want('shown again', asked(b), [(Q, False)]); want('and counted', len(b.stuck()), 1)
    # together with its task
    b.close_task(pid, 't1', True); want('it went with its task', (asked(b), closed(b)), ([(Q, True)], True)); want('the step only waits', step(b), 'WAIT'); b.undismiss([i]); want('shown again, so its task is open again', (asked(b), closed(b), step(b)), ([(Q, False)], False, 'NEEDS'))
    b.close_task(pid, 't1', True); b.close_task(pid, 't1', False); want('the task was opened again, with its question', asked(b), [(Q, False)])
    # a new question of the same session comes by itself
    b.close_task(pid, 't1', True); b.tick(); time.sleep(.01); s.ask(now(), 'Yes. Plant tulips too.'); s.say(now(), 'The tulips are here.\n\nShould they stand on the left or on the right?'); live(root, s, status='idle', name='garden'); b.tick(); want('a new question of the same session counts', [x for _, x in asked(b)], [False]); want('the one that was put away is no news', b.store.get('settled') or [], [])

    # the whole project
    put = lambda a: garden(a)['put']; b.dismiss([garden(b)['needs'][0]['id']]); want('not put away by itself', put(b), False); b.put_project(pid, True); want('put away', put(b), True); b.stopping = True; c = start(); want('after a restart', put(c), True)
    c.put_project(pid, False); want('taken back', put(c), False); c.put_project(pid, True); time.sleep(.01); s.ask(now(), 'And now the hedge.'); live(root, s, status='busy', name='garden'); want('something new to do brings it back', put(c), False)
    s.say(now(), 'The hedge is cut.'); live(root, s, status='idle', name='garden'); want('and it stays when that is done', put(c), False); c.put_project(pid, True); want('put away a second time', put(c), True); time.sleep(.01); s.say(now(), 'One thing is open.\n\nShall I burn the old branches?'); live(root, s, status='idle', name='garden'); want('a question brings it back', (put(c), asked(c)[-1][1]), (False, False))
    s.ask(now(), 'Yes.'); s.say(now(), 'Burnt.'); live(root, s, status='idle', name='garden'); c.tick(); c.put_project(pid, True); want('put away a third time', put(c), True); time.sleep(.01); live(root, s, status='busy', name='garden'); s.tool(now(), None, 'Bash', command='sleep 5', description='Wait'); want('it works by itself, so it is back', put(c), False); s.say(now(), 'Nothing is open.'); live(root, s, status='idle', name='garden'); want('and stays when it rests again', put(c), False)
    try: c.put_project('nothing-0000', True); want('an unknown project is refused', 'taken', 'refused')
    except NotThere: pass

    # what stands behind a sentence
    E = {}
    def put_event(name, k='CALL', **e): E[name] = n = 900 + len(E); c.store.put(s.id, dict(dict(n=n, t=now() + n, k=k, agent='', tool='Bash', title=name, status=R.OK), **e))
    put_event('good', check='TEST', counts=dict(passed=72)); put_event('wrong', check='TEST', counts=dict(passed=23, failed=1), status=R.FAILED); put_event('edit', add=4, rem=1); put_event('look'); put_event('words', k='SAY', text='All is tested.')
    c.store.flush(); w = c.works[0]; of = lambda *names: c.behind(w, [dict(n=E[x]) for x in names])
    want('tests that passed', of('good', 'words'), dict(kind='TESTS_PASSED', n=72)); want('a test that failed', of('good', 'wrong', 'edit'), dict(kind='TESTS_FAILED', n=1)); want('a failure that something repaired later', of('wrong', 'edit', 'look')['kind'], 'COMMAND'); want('only words', of('words')['kind'], 'WORDS')
    put_event('later', check='TEST', counts=dict(passed=74)); c.store.flush(); c.tests.clear(); at = c.store.event(s.id, '', E['later'])['t']; want('the tests that ran after the repair, before it was said', c.behind(w, [dict(n=E['wrong']), dict(n=E['edit'])], at + 1), dict(kind='TESTS_PASSED', n=74)); want('not the ones that ran after it was said', of('wrong', 'edit', 'look')['kind'], 'COMMAND'); want('nor for something else', c.behind(w, [dict(n=E['look'])], at + 1)['kind'], 'COMMAND')

# -- the demo: who answered, and a question about a whole project ---------------------
with tempfile.TemporaryDirectory(prefix='agentview-test-') as d:
    a = DemoApp(d); a.tick(); a.build(); q = next(n for w in a.build()['works'] for n in w['needs'] if n['work'] == 'vouchers'); sent = dict(id='test-1', state='SENDING')
    a.receive(dict(id='test-1', work='vouchers', kind='OPTION', n=q['n'], answers=[dict(options=[2], text=None)]), sent); a.tick(); x = next(x for x in a.build()['settled'] if x['work'] == 'vouchers'); want('the owner answered on the page', (x['settled']['here'], x['settled']['how'], x['settled'].get('said')), (True, 'You answered it here.', '3 years'))
    pid = {p['name']: p['pid'] for p in a.build()['projects']}; ask = lambda **b: a.answers[a.ask(dict(question='What is not proven yet?', **b))['ask']]['answer']; want('a project is asked with all its sessions', ('internet' in ask(project=pid['Ride Diary']), 'internet' in ask(project=pid['Snail Mail']), 'internet' in ask()), (True, False, True))
    given = {}; thinker = a.thinker; a.thinker = type('T', (), dict(model=type('M', (), dict(asked=0))()))()
    from agentview import app as A
    was = A.deep.ask
    A.deep.ask = lambda store, model, works, question, sid, page='': given.update(works={w['id'] for w in works}, page=page) or dict(answer='', src=[], basis='SAID', not_known='')
    try:
        App.ask(a, dict(question='What is open?', project=pid['Ride Diary'])); end = time.time() + 5
        while not given and time.time() < end: time.sleep(.02)
        while a.answers[str(len(a.answers))]['state'] == 'LOOKING' and time.time() < end: time.sleep(.02)
    finally: A.deep.ask, a.thinker = was, thinker
    want('the model gets all sessions of this project and no other', given.get('works'), {'old-rides', 'climb'}); want('and only this project as the page shows it', ('Ride Diary' in given.get('page', ''), 'Snail Mail' in given.get('page', '')), (True, False))
    # a stopped session is stopped, with its subagents
    sent = {}; a.story.halt(a.story.sessions['languages'], sent); a.tick(); p = next(p for p in a.build()['projects'] if p['name'] == 'Kettle & Leaf'); want('stopped', p['leads']['languages']['state'], 'HALTED'); want('its subagents do not go on', [x['name'] for x in p['agents'].values() if x['lead'] == 'languages' and x['st'] in ('NOW', 'WAIT')], [])
    a.story.halt(a.story.sessions['old-rides'], {}); a.story.rides_try(); a.tick(); want('a stopped session tries nothing more', next(w['decision']['state'] for w in a.build()['works'] if w['id'] == 'old-rides'), 'YOU_STOPPED')
print('\n'.join(bad) if bad else 'putaway: all right'); sys.exit(1 if bad else 0)
