#!/usr/bin/env python3
"""The first page: tiles only for projects with an open session. With one, two, three and eight of them, one idle for two days, closed ones, and one that closes while the owner looks."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import projects, records as R
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = 0
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('home: SKIPPED, there is no node or no browser here'); sys.exit(0)
def check(what, ok, got=''):
    global bad
    if not ok: bad += 1; print('WRONG', what, got)
now = lambda: int(time.time() * 1000); NAMES = ['bakery', 'garden', 'harbour', 'library', 'museum', 'orchard', 'pottery', 'railway']; running = []

def case(tmp, n):
    """n projects with an open session, three closed ones. The closed ones are newer than the oldest open one, and one of them holds a question."""
    root = f'{tmp}/c{n}'; os.makedirs(root); S = {}; F = f'{tmp}/f{n}'
    for i, name in enumerate(NAMES[:n]):
        os.makedirs(f'{F}/{name}'); idle = i == 0; t = now() - (2 * 24 * 60 + 30 if idle else 40 + i) * MIN; s = S[name] = Session(root, f'{F}/{name}'); s.title('custom-title', f'{name} work'); s.ask(t, f'Build the {name}.')
        if i == 1: s.tool(now() - 2 * MIN, None, 'AskUserQuestion', questions=[dict(question='Which plants first?', header='Plants', multiSelect=False, options=[dict(label='Roses', description='Red'), dict(label='Herbs', description='Green')])]); live(root, s, 'waiting', name, 'user', waitingFor='input needed')
        else: s.say(t + MIN, f'The {name} stands. Everything is done.'); live(root, s, status='idle', name=name)
    for name in ('attic', 'cellar', 'tower'):
        os.makedirs(f'{F}/{name}'); s = S[name] = Session(root, f'{F}/{name}'); s.title('custom-title', f'{name} work'); s.ask(now() - 90 * MIN, f'Clean the {name}.'); s.say(now() - 80 * MIN, 'Shall I throw the old chairs away?' if name == 'attic' else 'Clean.')
    store = Store(f'{tmp}/db{n}'); store.set('looked', now() - 60 * MIN); app = App(Home(root, store=store), store, '', opener=False); server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    while not app.works: time.sleep(.1)
    d = app.build(); full = [p for p in d['projects'] if p['open']]
    check(f'{n}: open projects', sorted(p['name'] for p in full) == sorted(NAMES[:n]), [p['name'] for p in full]); check(f'{n}: closed ones are only names', all('tasks' not in p for p in d['projects'] if not p['open']))
    running.append(app); return dict(url=f'http://127.0.0.1:{server.port}/', n=n), S, root, app

def note(app, S, name, mine):
    """The notes of a project with one task. mine: do they know already that the request of the session belongs to it?"""
    s = S[name]; g = next(g for g in projects.group(app.works) if any(w['id'] == s.id for w in g['works'])); ask = app.store.events(s.id, agent='', kinds=(R.ASK,))[0]
    app.store.set_note(g['key'], 'TASKS', now(), 0, dict(name=name, about='', now='', next='', tip=[], ids={'s1r1': dict(work=s.id, ask=ask['n'], t=ask['t'])}, tasks=[dict(id='t1', name='Plant it', outcome='', state='WORKING', needs='', items=['s1r1'] if mine else [], steps=[dict(name='Plant', result='', state='NOW', helpers=[])]), dict(id='t2', name='Water it', outcome='', state='WAITING', needs='', items=[], steps=[dict(name='Water', result='', state='LATER', helpers=[])])])); app.wake.set()
with tempfile.TemporaryDirectory() as tmp:
    cases = [case(tmp, n) for n in (1, 2, 3, 8, 0)]
    p = subprocess.Popen(['node', ROOT + '/tests/home.mjs', json.dumps([c[0] for c in cases]), *sys.argv[1:2]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); _, S, root, app = cases[2]
    for line in p.stdout:
        if line.strip() in ('DO name', 'DO sort'): note(cases[1][3], cases[1][1], 'garden', line.strip() == 'DO sort')
        elif line.strip() == 'DO close': os.remove(f"{root}/sessions/{S['harbour'].id[:8]}.json")
        else: print(line.strip()); bad += line.startswith('WRONG')
    p.wait()
    for a in running: a.stopping = True
print(f'home: {bad} wrong' if bad else 'home: all right'); sys.exit(1 if bad or p.returncode else 0)
