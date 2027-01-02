#!/usr/bin/env python3
"""Writing to sessions from the page, in a real browser, with the real sending into stand-ins for Claude Code (see test_deliver.py) and a server that is killed and started again.
No text may be lost, sent twice or sent in place of another one, and the page says only what is known. Needs node, the browser under tools/shot, and tmux."""
import json, os, pty, shutil, signal, subprocess, sys, tempfile, threading, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, '..'); sys.path[:0] = [ROOT, HERE]
from agentview import deliver as D, manage as M, server
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store

if sys.argv[1:2] == ['serve']:   # Agentview as a process of its own, so that a stop is a real one
    root, db, port, M.SERVER, version = sys.argv[2:]; D.PROOF_SECONDS = 5
    if version: server.VERSION = version
    store = Store(db); app = App(Home(root, store=store), store, '', opener=False); s = server.Server(int(port), app, app.actions())
    threading.Thread(target=s.serve_forever, daemon=True).start(); print(s.port, flush=True); app.run()
if not shutil.which('tmux') or not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('send: SKIPPED, there is no tmux, no node or no browser here'); sys.exit(0)
if not [a for a in sys.argv[1:] if not a.startswith('PICTURES=')]:   # all parts: two halves at once, each with its own server and sessions
    halves = [subprocess.Popen([sys.executable, __file__, f'HALF={i}', *sys.argv[1:]]) for i in (0, 1)]; signal.signal(signal.SIGTERM, lambda *_: [h.terminate() for h in halves]); sys.exit(any([h.wait() for h in halves]))

tmp = tempfile.mkdtemp(prefix='agentview-test-'); root, tmux, ids, windows = tmp + '/claude', f'agentview-auto{os.getpid()}p', {}, []; os.makedirs(root); os.makedirs(tmp + '/bin'); open(root + '/trick', 'w').close()
with open(tmp + '/bin/claude', 'w') as f: f.write(f'#!/bin/sh\nexec {sys.executable} {HERE}/test_manage.py claude {root} "$@"\n')
os.chmod(tmp + '/bin/claude', 0o755); env = {k: v for k, v in os.environ.items() if not k.startswith(('TMUX', 'CLAUDE'))} | dict(TMUX_TMPDIR=tmp, PATH=tmp + '/bin:' + os.environ['PATH'])
def tm(*a): return subprocess.run(['tmux', '-L', tmux, '-f', '/dev/null', *a], capture_output=True, text=True, env=env)
def session(name, what='IDLE', trick='', folder=None, window=False):
    sid = ids[name] = str(uuid.uuid4()); at = f'{tmp}/{folder or name}'; os.makedirs(at, exist_ok=True); cmd = [sys.executable, HERE + '/test_deliver.py', 'stand-in', root, sid, what, trick]
    if window:   # an ordinary terminal window, in which a turn runs
        master, slave = pty.openpty(); windows.append(subprocess.Popen(cmd, cwd=at, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)); os.close(slave); threading.Thread(target=lambda: [None for _ in iter(lambda: read(master), b'')], daemon=True).start()
    else: tm('new-session', '-d', '-s', name, '-x', '90', '-y', '30', '-c', at, *cmd)
    log = f'{root}/projects/p/{sid}.jsonl'
    while not os.path.exists(log): time.sleep(.05)
    with open(log, 'a') as f: f.write(json.dumps(dict(type='custom-title', sessionId=sid, customTitle=name)) + '\n')
    if window: time.sleep(1); os.write(master, b'\x1b[200~work long\x1b[201~'); time.sleep(.3); os.write(master, b'\r')
def read(fd):
    try: return os.read(fd, 65536)
    except OSError: return b''
def pid_of(name): return next(int(f[:-5]) for f in os.listdir(root + '/sessions') if f.endswith('.json') and json.load(open(f'{root}/sessions/{f}'))['sessionId'] == ids[name])
def start(port=0, version=''):
    p = subprocess.Popen([sys.executable, __file__, 'serve', root, tmp + '/db', str(port), tmux, version], stdout=subprocess.PIPE, text=True, env=env); return p, int(p.stdout.readline())

signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # what was started here ends with this program
try:
    for name, more in dict(works_here={}, cleared=dict(trick=str(uuid.uuid4())), plans=dict(what='PLAN'), trusts={}, shows=dict(trick='picture'), rests={}, quick=dict(trick='late .4'), back={}, unsure={}, first=dict(trick='asks next'), slow=dict(trick='late 2'), slower=dict(trick='late 8'), held=dict(trick='draft'), next=dict(trick='asks next'), closes={}, asks=dict(what='QUESTION'), window=dict(window=True), one=dict(folder='pair'), two=dict(folder='pair'), begins={}, types={}, asker=dict(trick='asks next'), quits={}, three=dict(folder='trio'), four=dict(folder='trio'), hidden=dict(what='PERMISSION', trick='not recorded'), apart={}).items(): session(name, **more)
    a, port = start(); p = subprocess.Popen(['node', HERE + '/send.mjs', f'http://127.0.0.1:{port}/', root, json.dumps(ids), *sys.argv[1:]], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:   # the browser says when something has to happen
        line = line.strip(); do, _, what = line.removeprefix('DO ').partition(' ')
        if not line.startswith('DO '): print(line, flush=True)
        elif do == 'stop': a.kill(); a.wait()
        elif do == 'start': a, _ = start(port, what)
        elif do == 'close': os.kill(pid_of(what), 9)
        elif do == 'trick': open(root + '/trick', 'w').write(what)
    p.wait(); a.kill(); a.wait()
finally:
    socket = tm('display-message', '-p', '#{socket_path}').stdout.strip(); tm('kill-server')
    if socket and os.path.exists(socket): os.remove(socket)
    for w in windows: w.poll() is None and w.kill()
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(p.returncode)
