#!/usr/bin/env python3
"""The owner marks a task as done: it stays done over a restart, comes back with Undo, and opens again when the owner asks for more or the task has a new question."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import projects, records as R, state
from agentview.app import App, NotThere
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, should):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
now = lambda: int(time.time() * 1000)

with tempfile.TemporaryDirectory() as tmp:
    root, F = f'{tmp}/claude', f'{tmp}/garden'; os.makedirs(F); s = Session(root, F); s.title('custom-title', 'garden work'); s.ask(now() - 60 * MIN, 'Plant the roses.'); s.say(now() - 50 * MIN, 'The roses are planted.\n\nShall I water them each day?'); live(root, s, status='idle', name='garden')
    def start(): store = Store(f'{tmp}/db'); store.set('looked', now() - 90 * MIN); a = App(Home(root, store=store), store, '', opener=False); a.may_open = False; a.tick(); return a
    def garden(a): a.tick(); return next(p for p in a.build()['projects'] if p['open'])
    def task(a): return garden(a)['tasks'][0]
    def note(a, state_='WORKING'):   # what the small model would have written about this project
        g = projects.group(a.works)[0]; asks = a.store.events(s.id, agent='', kinds=(R.ASK,)); ids = {f'r{i}': dict(work=s.id, ask=e['n'], t=e['t']) for i, e in enumerate(asks)}
        a.store.set_note(g['key'], 'TASKS', now(), 0, dict(name='garden', about='', now='', next='', tip=[], ids=ids, homes={}, nowhere=[], tasks=[dict(id='t1', name='Plant the roses', outcome='', state=state_, needs='', items=list(ids), steps=[])]))
    a = start(); note(a); p = garden(a); pid = p['pid']; asked = lambda a: [(n['task'], n['put']) for n in garden(a)['needs']]
    want('open at first', (task(a)['state'] != 'DONE', task(a).get('closed')), (True, None)); want('its question counts', asked(a), [('t1', False)]); want('and is told', len(a.stuck()), 1)
    a.close_task(pid, 't1', True); want('done', (task(a)['state'], bool(task(a).get('closed'))), ('DONE', True)); want('its question went with it', asked(a), [('t1', True)]); want('nobody is called for it', len(a.stuck()), 0)
    a.stopping = True; b = start(); want('done after a restart', (task(b)['state'], bool(task(b).get('closed'))), ('DONE', True)); note(b); want('and after new notes', task(b)['state'], 'DONE')
    b.close_task(pid, 't1', False); want('taken back', (task(b)['state'] != 'DONE', task(b).get('closed')), (True, None)); want('with its question', asked(b), [('t1', False)])
    b.close_task(pid, 't1', True); time.sleep(.01); s.ask(now(), 'Plant tulips beside the roses too.'); live(root, s, status='busy', name='garden'); b.tick(); note(b); want('open again when the owner asks for more', (task(b)['state'] != 'DONE', task(b).get('closed')), (True, None))
    b.close_task(pid, 't1', True); want('done a second time', task(b)['state'], 'DONE'); time.sleep(.01); s.say(now(), 'The tulips are here.\n\nShould they stand on the left or on the right?'); live(root, s, status='idle', name='garden'); time.sleep(.01); b.tick()
    want('open again with a new question', task(b)['state'] != 'DONE', True); want('and the question counts', [x for _, x in asked(b)], [False])
    try: b.close_task('nothing-0000', 't1', True); want('an unknown project is refused', 'taken', 'refused')
    except NotThere: pass
    talk = b.talk(dict(id=s.id))['talk']; want('the conversation in its order', [(e['k'], e['text'].split('\n')[0]) for e in talk], [('ASK', 'Plant the roses.'), ('SAY', 'The roses are planted.'), ('ASK', 'Plant tulips beside the roses too.'), ('SAY', 'The tulips are here.')]); want('written by the owner, not by a program', {e.get('via') for e in talk if e['k'] == 'ASK'} & {'PROGRAM', 'AUTO'}, set())
    # a turn that the owner stopped is over at once. Without a stop a session is idle for a second between two turns, and nothing blinks
    def of(by, ago=0): t = now(); return state.decide(t, dict(status='idle', statusUpdatedAt=t - ago), True, dict(turn_ended=t - ago, ended_by=by, last_say=None, turn=t - 9000, open={}, asks=1), 0, 0, t - ago, settle=True)['state']
    want('stopped by the owner: at once', of('OWNER'), state.YOU_STOPPED); want('between two turns', (of('AGENT'), of('AGENT', 5000)), (state.WORKING, state.YOUR_TURN))
print('\n'.join(bad) if bad else 'closed: all right'); sys.exit(1 if bad else 0)
