#!/usr/bin/env python3
"""Many open pages at once: they share one connection, all get the news, and the last one goes on when the others close and when Agentview starts again."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('tabs: SKIPPED, there is no node or no browser here'); sys.exit(0)
now = lambda: int(time.time() * 1000)
if sys.argv[1:2] == ['serve']:   # Agentview as a process of its own, so that a stop is a real one. It says how many connections it holds.
    root, db, port = sys.argv[2:]; store = Store(db); store.set('looked', now() - 90 * MIN); app = App(Home(root, store=store), store, '', opener=False); server = Server(int(port), app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    print(server.port, flush=True)
    while True: time.sleep(.1); print(app.pages, flush=True)

with tempfile.TemporaryDirectory() as tmp:
    root, F = f'{tmp}/claude', f'{tmp}/garden'; os.makedirs(F); s = Session(root, F); s.title('custom-title', 'garden work'); s.ask(now() - 60 * MIN, 'Plant the roses.'); s.say(now() - 50 * MIN, 'The roses are planted.'); live(root, s, status='idle', name='garden'); held = [0]
    def start(port=0):
        a = subprocess.Popen([sys.executable, __file__, 'serve', root, f'{tmp}/db', str(port)], stdout=subprocess.PIPE, text=True); port = int(a.stdout.readline())
        threading.Thread(target=lambda: [held.append(int(n)) for n in a.stdout], daemon=True).start(); return a, port
    a, port = start(); p = subprocess.Popen(['node', ROOT + '/tests/tabs.mjs', f'http://127.0.0.1:{port}/'], stdout=subprocess.PIPE, text=True)
    def said(words): s.ask(now(), words); s.say(now() + 5, f'Done: {words}'); live(root, s, status='idle', name='garden')
    for line in p.stdout:
        line = line.strip()
        if line == 'DO change': said('Plant tulips.')
        elif line == 'DO again': said('Plant lilies.')
        elif line == 'DO stop': a.kill(); a.wait()
        elif line == 'DO start': said('Water the roses again.'); a, _ = start(port)
        else: print(line)
    p.wait(); a.kill(); a.wait()
    if max(held) != 1: print(f'WRONG connections for eight pages: {max(held)}, should be 1')
sys.exit(1 if p.returncode or max(held) != 1 else 0)
