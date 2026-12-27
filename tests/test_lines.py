#!/usr/bin/env python3
"""The tasks in a real browser, from invented records: what a session does that the notes do not know yet, a subagent that no step names, a stop that is older than the notes, one error in one line."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, NOW, Session, live
from agentview import projects as P
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('lines: SKIPPED, there is no node or no browser here'); sys.exit(0)
at = lambda m: NOW - m * MIN
step = lambda name, state='DONE', result='', helpers=(): dict(name=name, state=state, result=result, helpers=list(helpers))
task = lambda name, steps=(), state='WORKING', outcome='', items=('r',): dict(name=name, outcome=outcome, state=state, needs='', items=list(items), steps=list(steps))
with tempfile.TemporaryDirectory() as tmp:
    root = f'{tmp}/claude'; store = Store(f'{tmp}/db'); store.set('looked', at(600)); all_ = {}
    def session(folder, name, words, t, status='idle'):
        os.makedirs(f'{tmp}/{folder}/.git', exist_ok=True); s = all_[name] = Session(root, f'{tmp}/{folder}'); s.title('custom-title', name); s.ask(t, words); return s
    def open_(s, status='idle', **k): live(root, s, status, s.head['cwd'].rsplit('/', 1)[-1], 'derived', **k)
    # a finished task in the notes, and a second session that was asked two minutes ago
    s = session('shop', 'old shop', 'Build the shop.', at(300)); s.say(at(280), 'The shop is built.'); open_(s)
    s = session('shop', 'x-7', 'Write a small manual for this app. Two pages are enough.', at(2)); s.tool(at(2) + 5000, None, 'Bash', command='make manual'); open_(s, 'busy')
    # two subagents that belong to the task, and no step names them
    for name in ('grove', 'orchard'):
        s = session(name, name + ' work', 'Plant the trees.', at(120)); d = f'{s.f.name[:-6]}/subagents'; os.makedirs(d)
        for id, title, t, end in ((name + '1', 'Dig the holes', 100, 90), (name + '2', 'Water the trees', 45, None)):
            s.tool(at(t), at(t) + 50, 'Agent', 'Async agent launched', dict(isAsync=True, agentId=id, status='async_launched', description=title), description=title, prompt=title, run_in_background=True)
            h = Session.__new__(Session); h.id, h.head, h.sdk, h.f = s.id, dict(s.head, agentId=id, isSidechain=True), False, open(f'{d}/agent-{id}.jsonl', 'a'); json.dump(dict(agentType='general-purpose', description=title, toolUseId=s.k), open(f'{d}/agent-{id}.meta.json', 'w')); h.ask(at(t), title + '.')
            if end: h.say(at(end), 'Done.'); s.w(at(end), 'user', origin=dict(kind='task-notification'), message=dict(role='user', content=f'<task-notification>\n<task-id>{id}</task-id>\n<tool-use-id>{s.k}</tool-use-id>\n<status>completed</status>\n<summary>Agent "{title}" completed</summary>\n</task-notification>'))
            else: h.tool(at(1), None, 'Bash', command='water')
        s.say(at(44), 'I wait for the subagent that waters the trees.'); open_(s)
    # stopped by the owner, and then the notes were made
    s = session('pier', 'pier work', 'Paint the pier.', at(60)); s.tool(at(50), at(49), 'Bash', command='paint'); s.w(at(40), 'user', message=dict(role='user', content=[dict(type='text', text='[Request interrupted by user]')])); open_(s)
    # signed out
    s = session('bakery', 'bakery work', 'Bake bread.', at(30)); s.w(at(20), 'assistant', isApiErrorMessage=True, error='authentication_failed', message=dict(id='e1', role='assistant', model='<synthetic>', stop_reason='stop_sequence', content=[dict(type='text', text='Login expired. Please run /login')])); open_(s)
    app = App(Home(root, store=store), store, '', opener=False); app.tick()
    while app.home.unread: app.tick()
    def note(name, *tasks, **k):
        s = all_[name]; e = store.events(s.id, agent='', kinds=('ASK',))[0]; key = app.find(s.id)['project']['key']
        store.set_note(key, 'TASKS', NOW, 0, dict(dict(name=s.head['cwd'].rsplit('/', 1)[-1], about='', now='', next='', ids={'r': dict(work=s.id, ask=e['n'], t=e['t'])}, tip=[1, [s.id]], rules=P.RULES, moved={}, homes={}, tasks=[dict(t, id=f't{i}') for i, t in enumerate(tasks, 1)]), **k)); return P.short_id(key)
    pids = dict(shop=note('old shop', task('Build the shop', [step('Build it')], 'DONE')), grove=note('grove work', task('Plant the trees'), homes=dict(grove1=['t1'], grove2=['t1'])), orchard=note('orchard work', task('Plant the trees', [step('Dig')]), homes=dict(orchard1=['t1'], orchard2=['t1'])),
        pier=note('pier work', task('Paint the pier', [step('Buy paint'), step('Paint it', 'STOPPED'), step('Clean up', 'LATER')], 'STOPPED')), bakery=P.short_id(app.find(all_['bakery work'].id)['project']['key']))
    def moment(name, kind, headline, t, k='SAY'): s = all_[name]; e = store.events(s.id, agent='', kinds=(k,))[0]; store.add_moments(s.id, e['n'], e['n'], [dict(by_hand=True, kind=kind, matters=4, headline=headline, asked='', did='', effect='', src=[dict(n=e['n'], t=e['t'], k=k)], t=t)])
    moment('grove work', 'FINISHED', 'The big trees stand in a row', at(44)); moment('old shop', 'CHANGED_PLAN', 'You rejected the first shop and asked for a patch', at(290), 'ASK')
    s = session('grove', 'fence work', 'Build a fence.', at(60)); s.say(at(42), 'The fence is built.'); open_(s); app.tick(); moment('fence work', 'FINISHED', 'The fence is painted green', at(42))
    server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    app.wake.set(); time.sleep(1); p = subprocess.run(['node', ROOT + '/tests/lines.mjs', f'http://127.0.0.1:{server.port}/', json.dumps(pids), *sys.argv[1:2]], timeout=100); app.stopping = True; app.wake.set(); time.sleep(.3)
print('lines:', 'wrong' if p.returncode else 'all right'); sys.exit(1 if p.returncode else 0)
