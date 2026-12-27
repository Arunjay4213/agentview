#!/usr/bin/env python3
"""The switch for the small model: while it is off, the command `claude` is never started, whatever the page asks for."""
import json, os, stat, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invented import MIN, Session, live
from agentview.app import App
from agentview.mind import Model, ModelError
from agentview.sources import Home
from agentview.store import Store
from agentview.thinker import Thinker
bad = []
def want(name, got, right=True):
    if got != right: bad.append(name); print(f'WRONG {name}: {str(got)[:400]}, should be {str(right)[:200]}')
def until(f, s=8):
    end = time.time() + s
    while time.time() < end and not f(): time.sleep(.05)
    return bool(f())
now = int(time.time() * 1000)
with tempfile.TemporaryDirectory() as tmp:
    root, W, log, cmd = tmp + '/claude', tmp + '/shop', tmp + '/started', tmp + '/claude-stand-in'; os.makedirs(W); open(log, 'w').close(); starts = lambda: len(open(log).readlines())
    with open(cmd, 'w') as f: f.write(f'#!/bin/sh\necho x >> {log}\necho "Not logged in - Please run /login" >&2\nexit 1\n')
    os.chmod(cmd, 0o755)
    s = Session(root, W); s.ask(now - 60 * MIN, 'Sell apples too.'); s.tool(now - 50 * MIN, now - 49 * MIN, 'Write', file_path=W + '/a.py', content='def apples():\n    return 1\n'); s.say(now - 40 * MIN, 'Apples are sold. Shall I add pears?'); live(root, s, 'idle')
    def start():
        store = Store(f'{tmp}/db'); app = App(Home(root, store=store), store, '', Thinker(store, Model(cmd)), opener=False); app.pages = 1; return app
    store = Store(f'{tmp}/db'); store.set('looked', now - 90 * MIN); store.set('small model', 'off'); store.db.close() if hasattr(store, 'db') else None
    app = start(); want('it is off before the first look at the records', app.thinker.model.state, 'off')
    for _ in range(6): app.tick(); time.sleep(.1)
    page = json.loads(app.body); p = page['projects'][0]; want('the picture is there without it', (len(page['works']), page['model']['state'], page['model']['trouble'], bool(p['needs'])), (1, 'off', None, True))
    app.focus = (s.id, time.time()); app.tick(); do = app.actions()['do']
    if p['tasks']: app.code(dict(pid=p['pid'], task=p['tasks'][0]['id']))
    i = do['/do/ask'](dict(question='What waits for me?'))['ask']; want('a question gets the reason', until(lambda: app.answers[i]['state'] == 'FAILED') and 'switched off' in app.answers[i]['why'])
    try: app.thinker.model('a', 'b', {}); want('the model itself refuses', False)
    except ModelError: pass
    time.sleep(.5); want('nothing was started', starts(), 0)
    do['/do/small-model'](dict(on=True)); app.tick(); want('the notes begin again', until(lambda: (app.tick(), starts())[1] > 0)); want('and a Claude that is signed out says what to do', until(lambda: 'sign in there' in str((app.tick(), json.loads(app.body)['model']['trouble'])[1])))
    do['/do/small-model'](dict(on=False)); time.sleep(.6); n = starts(); [(app.tick(), time.sleep(.1)) for _ in range(5)]; want('off again, also in the middle of the work', (starts(), json.loads(app.body)['model']['trouble']), (n, None)); want('it is kept over a restart', start().thinker.model.state, 'off')
    # what cannot wait, what nobody can know any more, and what the page says about it
    app = start(); app.read.clear(); do = app.actions()['do']; t0 = time.time(); do['/do/small-model'](dict(on=False)); want('the switch does not wait for the first reading', time.time() - t0 < 1)
    app = start(); app.tick(); g = app.groups()[0][0]; app.codes.busy[(g['key'], 'x')] = 'ModelError: it is off'; want('nothing is called a failure while it is off', app.said(g, dict(id='x'), [])['why'], None)
    from agentview.store import open_store
    for end in ('', '-wal', '-shm'):
        if os.path.exists(f'{tmp}/db{end}'): os.replace(f'{tmp}/db{end}', f'{tmp}/hurt{end}')
    hurt = open(f'{tmp}/hurt', 'rb').read(); open(f'{tmp}/hurt.db', 'wb').write(hurt[:100] + b'x' * 9000 + hurt[9100:]); s2 = open_store(f'{tmp}/hurt.db'); want('after a damaged database nothing is sent before the owner says so', (bool(s2.get('put aside')), s2.get('small model')), (True, 'not asked'))
    a2 = App(Home(root, store=s2), s2, '', Thinker(s2, Model(cmd)), opener=False); off = a2.troubles(); a2.store.set('small model', 'on'); want('the page says that it waits for an answer, and only while it does', ('gets nothing before' in off, 'gets nothing before' in a2.troubles(), 'was damaged' in a2.troubles()), (True, False, True))
    env = dict(os.environ, AGENTVIEW_STATE=tmp + '/state'); run = lambda *a: subprocess.run([sys.executable, '-m', 'agentview', *a], cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'), env=env, capture_output=True, text=True).stdout
    os.makedirs(tmp + '/state'); want('in the terminal', ('small-model: off' in run('set', 'small-model', 'off'), 'small-model: off' in run('set'), 'Give on or off' in run('set', 'small-model', 'no')), (True, True, True)); want('the version', run('--version').startswith('agentview 0.'))
print('switch:', f'{len(bad)} wrong' if bad else 'all right'); sys.exit(bool(bad))
