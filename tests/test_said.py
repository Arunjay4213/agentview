#!/usr/bin/env python3
"""Does the page say only what is true, in a real browser: who gets a message, what a stop does, where a question went that was put away, and what a closed session is called."""
import os, shutil, subprocess, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
HERE = os.path.dirname(os.path.abspath(__file__))
if not shutil.which('node') or not os.path.isdir(HERE + '/../tools/shot/node_modules/playwright-core'): print('said: SKIPPED, there is no node or no browser here'); sys.exit(0)
bad = []
def drive(port, part, do=lambda word: None):
    p = subprocess.Popen(['node', HERE + '/said.mjs', f'http://127.0.0.1:{port}/', part], stdout=subprocess.PIPE, text=True)
    for line in map(str.strip, p.stdout):
        if line.startswith('DO '): do(line[3:])
        else: print(line, flush=True); bad.append(line)
    if p.wait(): bad.append(part)
with tempfile.TemporaryDirectory(prefix='agentview-test-') as tmp:
    a = subprocess.Popen([sys.executable, HERE + '/test_hold.py', 'serve', '0', tmp], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def do(word): a.stdin.write(word + '\n'); a.stdin.flush()
    try: drive(int(a.stdout.readline()), 'demo', do)
    finally: a.kill(); a.wait()
with tempfile.TemporaryDirectory(prefix='agentview-test-') as tmp:
    os.makedirs(tmp + '/bread'); s = Session(tmp + '/claude', tmp + '/bread'); s.ask(NOW - 60 * MIN, 'Write the bread book.'); s.say(NOW - 50 * MIN, 'The draft is written. The choice of the cover is still open.')
    store = Store(); store.set('looked', NOW - 90 * MIN); app = App(Home(tmp + '/claude', store=store), store, '', opener=False); server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    drive(server.port, 'closed')
print(f'said: {len(bad)} wrong' if bad else 'said: all right'); sys.exit(1 if bad else 0)
