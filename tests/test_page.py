#!/usr/bin/env python3
"""The page in a real browser, with invented records: nothing vanishes under a click, every named file opens, and a page made by an agent is cut off.
Needs node and the browser under tools/shot. Skipped, and it says so, when they are not there."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live, png
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('page: SKIPPED, there is no node or no browser here'); sys.exit(0)

with tempfile.TemporaryDirectory() as tmp:
    root, F = tmp + '/claude', tmp + '/shop'; os.makedirs(F + '/out'); os.makedirs(F + '/parts/small'); open(F + '/parts/small/a.txt', 'w').write('x'); open(F + '/parts/own.jsonc', 'w').write('x'); now = lambda: int(time.time() * 1000); t = now() - 30 * MIN; S = {}
    ask = lambda s, q: s.tool(now() - 2 * MIN, None, 'AskUserQuestion', questions=[dict(question=q, header='Size', multiSelect=False, options=[dict(label='Small', description='Fits a phone'), dict(label='Large', description='Fits a desk')])])
    for n in ('one', 'two', 'three', 'four', 'five'):
        s = S[n] = Session(root, F); s.title('custom-title', f'shop {n}'); s.ask(t, f'Build part {n} of the shop.'); ask(s, f'Which size for part {n}?'); live(root, s, 'waiting', f'shop {n}', 'user', waitingFor='input needed')
    m = S['made'] = Session(root, F); m.title('custom-title', 'shop page'); m.ask(t, 'Make the page of the shop.')
    files = {'NOTES.md': '# Notes\n\n' + 'Some words.\n\n' * 40 + '## Colours that contradict\n\nThe brief says red and the sign is blue. The rest is in parts/own.jsonc for now. See out/shop.html and `prices.py`. The pictures are in `parts/small`, and and/or is only a word.\n', 'prices.py': 'PRICE = 3\nAPI_KEY = "sk-ant-' 'api03-abcdefghijklmnopqrstuvwxyz0123456789"\n', '.env': 'SECRET=hunter2hunter2\n', 'private.key': 'x',
             'out/shop.html': '<!doctype html><html><head><title>Shop</title></head><body><h1 id="t">start</h1><img src="logo.svg"><a href="https://example.com/a">out</a><script>localStorage.setItem("a", "1"); const r = {key: "sk-ant-' 'api03-abcdefghijklmnopqrstuvwxyz0123456789", store: localStorage.getItem("a"), cookie: null, parent: null, actions: null, net: null}; try { r.cookie = document.cookie } catch (e) { r.cookie = "blocked" } try { r.parent = parent.document.title } catch (e) { r.parent = "blocked" } Promise.allSettled([fetch("/").then(x => x.text()).then(x => r.actions = "READ " + x.length, () => r.actions = "blocked"), fetch("https://example.com/").then(() => r.net = "REACHED", () => r.net = "blocked")]).then(() => { window.result = r; document.getElementById("t").textContent = "ready" })</script></body></html>', 'out/logo.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>'}
    for f, x in files.items(): open(f'{F}/{f}', 'w').write(x); m.tool(now() - 20 * MIN, now() - 20 * MIN + 50, 'Write', data=dict(type='create', filePath=f'{F}/{f}', content=x), file_path=f'{F}/{f}', content=x)
    for at, shade in ((25, 90), (15, 200)): m.tool(now() - at * MIN, now() - at * MIN + 50, 'Bash', command=f'chrome --headless --screenshot={F}/out/shop.png out/shop.html', description='Take a picture'); m.look(now() - at * MIN + 100, F + '/out/shop.png', png(1280, 800, shade))
    m.look(now() - 14 * MIN, F + '/out/crop.png', png(300, 200, 10))
    m.say(now() - 10 * MIN, 'The page is finished: out/shop.html. The colours that contradict are listed in NOTES.md. Never look at .env or private.key.\n\nShall I add a second page?'); live(root, m, status='idle', name='shop page', source='user')
    store = Store(tmp + '/db'); store.set('looked', now() - 60 * MIN); home = Home(root, store=store); app = App(home, store, '', opener=False); app.url = ''
    app.home.scan(); k = next(p for p in app.home.pictures() if p['id'] == m.id)['last_say']['n']
    store.set_need(m.id, k, dict(needs=[dict(kind='READY', title='The page of the shop is finished', why='The contradictions stand in NOTES.md, and .env is private.', open=[dict(name='out/shop.html', label='Open the shop'), dict(name='NOTES.md', label='Open the notes'), dict(name='nothere.md', label='Open nothing')], decisions=[], options=[], recommends='', if_nothing='', copy='', src=[])]))
    server = Server(0, app, app.actions()); threading.Thread(target=server.serve_forever, daemon=True).start(); threading.Thread(target=app.run, daemon=True).start()
    p = subprocess.Popen(['node', ROOT + '/tests/page.mjs', f'http://127.0.0.1:{server.port}/', *(sys.argv[1:2])], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    for line in p.stdout:   # the browser says when something has to happen in the sessions
        c = line.strip()
        if c == 'DO go on': S['one'].w(now(), 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=S['one'].k, content='Small')]), toolUseResult=dict(answers={'Which size for part one?': 'Small'})); S['one'].say(now() + 5, 'I build the small one.'); live(root, S['one'], 'idle', 'shop one', 'user')
        elif c == 'DO close': os.remove(f"{root}/sessions/{m.id[:8]}.json")
        elif c == 'DO five': S['five'].w(now(), 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=S['five'].k, content='Large')]), toolUseResult=dict(answers={'Which size for part five?': 'Large'})); S['five'].say(now() + 5, 'The large one.'); live(root, S['five'], 'idle', 'shop five', 'user')
        elif c == 'DO end': S['two'].say(now(), 'Bye.'); os.remove(f"{root}/sessions/{S['two'].id[:8]}.json")
        elif c == 'DO die': os.remove(f"{root}/sessions/{S['three'].id[:8]}.json")
        else: print(c)
    app.stopping = True; sys.exit(p.wait())
