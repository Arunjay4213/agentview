#!/usr/bin/env python3
"""The page and its owner, in a real browser with the invented projects of the demo: what comes in while a button has the focus, where a new question is shown, what was put away, where the focus goes, and what the page says while the server is away."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import demo
from agentview.server import Server
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('hold: SKIPPED, there is no node or no browser here'); sys.exit(0)
if sys.argv[1:2] == ['serve']:   # one demo of its own for each part. The story goes on only when the test says so
    demo.Story.BEATS = (); held, free = False, threading.Event(); app = demo.DemoApp(sys.argv[3]); acts = app.actions(); reads = acts['read']
    def slow(real): return lambda q: (held and free.wait(30), real(q))[1]
    for k in ('/read/work', '/read/talk'): reads[k] = slow(reads[k])
    server = Server(int(sys.argv[2]), app, acts)
    for f, *a in ((server.serve_forever,), (app.run,), (app.story.play, app)): threading.Thread(target=f, args=a, daemon=True).start()
    print(server.port, flush=True)
    for line in sys.stdin:
        word = line.strip()
        if word == 'hold': held = True
        elif word == 'free': held = False; free.set()
        elif word == 'halt_rides': app.story.halt(app.story.sessions['old-rides'], {})
        else: getattr(app.story, word)(); app.wake.set()
    sys.exit(0)

def part(name, tmp):
    try: run(name, tmp)
    except Exception as e: print('WRONG', name, repr(e)); bad.append(name)
def run(name, tmp):
    folder, port, a = f'{tmp}/{name}', 0, None   # the same folder after a new start, because the address of a project comes from it
    def start():
        nonlocal port, a
        os.mkdir(folder); a = subprocess.Popen([sys.executable, __file__, 'serve', str(port), folder], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); port = int(a.stdout.readline())
    def stop(): a.kill(); a.wait(); shutil.rmtree(folder)
    start(); p = subprocess.Popen(['node', ROOT + '/tests/hold.mjs', f'http://127.0.0.1:{port}/', name], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        line = line.strip()
        if line == 'DO stop': stop()
        elif line == 'DO start': start()
        elif line.startswith('DO '): a.stdin.write(line[3:] + '\n'); a.stdin.flush()
        else: print(line, flush=True); bad.append(line)
    if p.wait(): bad.append(name)
    stop()
bad = []; parts = sys.argv[1:] or ['focus', 'put', 'back', 'narrow', 'link', 'news', 'order', 'write', 'away', 'place', 'press', 'words']
with tempfile.TemporaryDirectory(prefix='agentview-test-') as tmp:
    for i in range(0, len(parts), 2):   # two at a time
        ts = [threading.Thread(target=part, args=(x, tmp)) for x in parts[i:i + 2]]
        for t in ts: t.start()
        for t in ts: t.join()
print(f'hold: {len(bad)} wrong' if bad else 'hold: all right'); sys.exit(1 if bad else 0)
