#!/usr/bin/env python3
"""What the cards say and offer, in a real browser with invented records: a plan, an error of Claude, a command for the owner, two questions, and sessions that this page cannot type into. Nothing is sent."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, iso, live
from agentview import manage as M, projects, records as R, state
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = []
def want(name, got, right=True):
    if got != right: bad.append(f'{name}: {got}, should be {right}')

# -- what can be stopped: only a turn of the session itself
of = lambda s, need=None: M.stopping(dict(decision=dict(state=s, need=need)))
want('at work', (of(state.WORKING)['can'], of(state.WORKING)['tell']), (True, None)); want('at rest', (of(state.YOUR_TURN)['can'], of(state.YOUR_TURN)['tell']), (False, None))
rest = of(state.WORKING_IN_BACKGROUND); want('only its subagents run', (rest['can'], 'subagents' in rest['why'], 'subagents' in rest['tell']), (False, True, True)); want('a question is open', of(state.NEEDS_YOU, state.QUESTION)['can'], False)

if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('cards: SKIPPED, there is no node or no browser here'); sys.exit(bool(bad))
with tempfile.TemporaryDirectory() as tmp:
    root = tmp + '/claude'; now = lambda: int(time.time() * 1000); S = {}; pids = {}; t = now() - 30 * MIN
    def session(name, ask, status='waiting', tmux=False, **more):
        F = f'{tmp}/{name}'; os.makedirs(F); s = S[name] = Session(root, F); s.title('custom-title', f'{name} work'); s.ask(t, ask); s.status = (status, dict(more, **(dict(tmux='s:@0.%0') if tmux else {}))); return s
    q = lambda text, *os_: dict(question=text, header='X', multiSelect=False, options=[dict(label=o, description='') for o in os_])
    session('plan', 'Move the shop.', tmux=True, waitingFor='permission prompt').tool(now() - 2 * MIN, None, 'ExitPlanMode', plan='1. Move the files.\n2. Test them.')
    session('two', 'Paint it.', tmux=True, waitingFor='input needed').tool(now() - 2 * MIN, None, 'AskUserQuestion', questions=[q('Which colour?', 'Red', 'Blue'), q('Which sizes?', 'Small', 'Large')])
    session('window', 'Clean up.', waitingFor='permission prompt').tool(now() - 4 * MIN, None, 'Bash', command='rm -r build', description='Remove the build')
    for name, error, text in (('login', 'authentication_failed', 'Login expired. Please run /login'), ('limit', 'rate_limit', 'You have reached your limit. It resets at 11am.'), ('error', 'server_error', 'API Error: 500')):
        session(name, 'Go on with it.', 'idle', tmux=True).w(now() - 5 * MIN, 'assistant', isApiErrorMessage=True, error=error, message=dict(role='assistant', model='<synthetic>', stop_reason='stop_sequence', content=[dict(type='text', text=text)]))
    c = session('command', 'Import the rides.', 'idle', tmux=True); c.say(now() - 5 * MIN, 'I cannot start the database. Please start it yourself.')
    for s in S.values(): live(root, s, s.status[0], s.id[:4], **s.status[1])
    store = Store(tmp + '/db'); app = App(Home(root, store=store), store, '', opener=False); app.home.scan(); k = next(p for p in app.home.pictures() if p['id'] == c.id)['last_say']['n']
    store.set_need(c.id, k, dict(needs=[dict(kind='DO', title='Start the test database', why='It may not use Docker.', standing='STOPS_HERE', session='', open=[], decisions=[], options=[], recommends='', if_nothing='', copy='docker compose up -d test-db', src=[])]))
    # two closed sessions with a task: one that ended in the middle of its second step, and one whose task has no steps and two subagents
    for name, steps in (('cut', [('Read', 'DONE'), ('Build', 'NOW'), ('Test', 'LATER')]), ('bare', [])):
        x = session(name, f'Do the {name} work.'); x.tool(now() - 9 * MIN, None if name == 'cut' else now() - 8 * MIN, 'Bash', command='make', description='Build it'); name == 'bare' and x.say(now() - 7 * MIN, 'It is done.')
        for i in (1, 2) if name == 'bare' else ():
            f = f'{x.f.name[:-6]}/subagents/agent-a{i}'; os.makedirs(os.path.dirname(f), exist_ok=True); json.dump(dict(description=f'Paint wall {i}'), open(f + '.meta.json', 'w'))
            with open(f + '.jsonl', 'w') as h: [h.write(json.dumps(dict(x.head, type=k, isSidechain=True, agentId=f'a{i}', timestamp=iso(now() - (20 - j) * MIN), message=m)) + '\n') for j, (k, m) in enumerate((('user', dict(role='user', content='Paint it.')), ('assistant', dict(role='assistant', model='claude-opus-5-6', stop_reason='end_turn', content=[dict(type='text', text='Painted.')]))))]
        app.home.scan(); app.tick(); g = next(g for g in projects.group(app.works) if any(w['id'] == x.id for w in g['works'])); ask = store.events(x.id, agent='', kinds=(R.ASK,))[0]; pids[name] = projects.short_id(g['key'])
        store.set_note(g['key'], 'TASKS', now(), 0, dict(name=name, about='', now='', next='', tip=[], ids={'s1r1': dict(work=x.id, ask=ask['n'], t=ask['t'])}, tasks=[dict(id='t1', name=f'The {name} task', outcome='', state='WORKING', needs='', items=['s1r1'], steps=[dict(name=n, result='', state=st, helpers=['s1r1'] if st == 'NOW' else []) for n, st in steps])], homes=dict(a1=['t1'], a2=['t1']) if name == 'bare' else {}, rules=projects.RULES))
    server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    p = subprocess.run(['node', ROOT + '/tests/cards.mjs', f'http://127.0.0.1:{server.port}/', json.dumps(pids), *sys.argv[1:2]]); app.stopping = True
if bad: print('\n'.join(bad))
sys.exit(p.returncode or bool(bad))
