"""An update waits for the end of the old program and for the first answer of the new one. Both have to come, and a reading that was cut off goes on where it was."""
import json, os, shutil, signal, socket, sqlite3, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, ROOT + '/tests']
from invented import MIN, NOW, Session, live
from agentview.store import Store
from agentview.sources import Home
bad = []; tmp = tempfile.mkdtemp()
if sys.platform != 'linux': os.symlink(shutil.which('ps'), tmp + '/ps')   # the program asks it there, because /proc is missing
def want(what, got, right):
    if got != right: bad.append(what); print(f'WRONG {what}: {got!r}, and it should be {right!r}')
def free():
    k = socket.socket(); k.bind(('127.0.0.1', 0)); p = k.getsockname()[1]; k.close(); return p
def texts(path): d = sqlite3.connect(path); r = d.execute('select count(*), count(distinct n) from event').fetchone(); d.close(); return r

# a session that takes many seconds to read
root = tmp + '/claude'; s = Session(root, tmp + '/shop'); s.ask(NOW - 90 * MIN, 'Count the pears.'); s.say(NOW - 89 * MIN, 'Pear number 0 is counted.'); s.f.flush()
line = [l for l in open(s.f.name) if 'Pear number 0' in l][-1]; N = 60_000
with open(s.f.name, 'a') as f:
    for i in range(1, N): f.write(line.replace('Pear number 0', f'Pear number {i}').replace('"uuid":"', f'"uuid":"{i}-').replace('"uuid": "', f'"uuid": "{i}-'))
live(root, s, 'idle', pid=os.getpid())
def ended(role, after):
    st = f'{tmp}/{role}'; os.makedirs(st, exist_ok=True); port = free(); db = st + ('/collect.db' if role == 'collect' else '/agentview.db')
    p = subprocess.Popen([sys.executable, '-m', 'agentview', role, '--port', str(port)] + (['--listen', '127.0.0.1'] if role == 'collect' else ['--no-open']), cwd=ROOT, env=dict(os.environ, CLAUDE_CONFIG_DIR=root, AGENTVIEW_STATE=st, PATH=tmp), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(after); p.send_signal(signal.SIGTERM); t = time.time()
    try: code = p.wait(20)
    except subprocess.TimeoutExpired: p.kill(); code = 'KILLED'
    took = time.time() - t; got = texts(db); store = Store(db); home = Home(root, store=store); home.scan()
    while home.unread: home.scan()
    store.flush(); whole = texts(db); store.db.close(); out[role] = (code, took < 5.5, 0 < got[0] < whole[0], whole == full); print('ending:', role, 'took', round(took, 1), 's, read before', got, 'of', full, 'which takes', round(reads, 1), 's')
store = Store(tmp + '/full.db'); home = Home(root, store=store); t0 = time.time(); home.scan()
while home.unread: home.scan()   # a long session is read in parts
store.flush(); full = texts(tmp + '/full.db'); reads = time.time() - t0
out = {}; ts = [threading.Thread(target=ended, args=(r, 1.2 + reads * .3)) for r in ('collect', 'serve')]; [t.start() for t in ts]; [t.join() for t in ts]
for role in ('collect', 'serve'): want(f'{role}: ends in time, in the middle of the reading, and the next start has everything once', out.get(role), (0, True, True, True))
store.ending = True; more = Session(root, tmp + '/shop'); more.ask(NOW - MIN, 'And the plums.'); more.f.flush(); home.scan(); want('a reading that was cut off is not taken for a finished one', home.unread > 0, True); store.db.close()

# the install waits as long as the program lives, and says what a broken one wrote. ssh is only a stand-in: it runs the same words in another home
os.makedirs(tmp + '/bin'); [os.symlink(shutil.which(x), f'{tmp}/bin/{x}') for x in ('sh', 'python3', 'id', 'dirname', 'mktemp', 'tar', 'gzip', 'rm', 'uname', 'cat', 'env', 'nice', 'ps', 'sleep') if shutil.which(x)]
open(tmp + '/bin/ssh', 'w').write(f'#!/bin/sh\nexec env -i HOME={tmp}/$FAR PATH={tmp}/bin AGENTVIEW_STATE={tmp}/$FAR/state sh -c "$3"\n'); os.chmod(tmp + '/bin/ssh', 0o755)
def added(name, first):
    t = f'{tmp}/tree-{name}'; [shutil.copytree(f'{ROOT}/{d}', f'{t}/{d}', ignore=shutil.ignore_patterns('__pycache__')) for d in ('agentview', 'page')]; os.makedirs(t + '/ship'); os.makedirs(f'{tmp}/{name}')
    for x in ('install.sh', 'uninstall.sh'): shutil.copy(SHIP + x, t + '/ship/')
    f = t + '/agentview/store.py'; a = 'def open_store(path):\n'; b = open(f).read(); assert b.count(a) == 1; open(f, 'w').write(b.replace(a, a + f'    {first}\n'))
    r = subprocess.run([sys.executable, '-m', 'agentview', 'add-machine', 'studio', '--address', '127.0.0.1', '--port', str(free())], cwd=t, env=dict(HOME=tmp, FAR=name, PATH=tmp + '/bin', AGENTVIEW_STATE=f'{tmp}/near-{name}'), capture_output=True, text=True, timeout=60)
    said[name] = r.returncode, r.stdout
    try: os.kill(int(open(f'{tmp}/{name}/state/collect.pid').read()), signal.SIGTERM)
    except OSError: pass
SHIP = next((d for d in (ROOT + '/ship/', os.path.dirname(ROOT) + '/ship/') if os.path.exists(d + 'install.sh')), None); said = {}
if SHIP:
    ts = [threading.Thread(target=added, args=x) for x in (('slow', 'time.sleep(24)'), ('broken', 'raise RuntimeError("the pears are rotten")'))]; [t.start() for t in ts]; [t.join() for t in ts]
    want('a slow start is waited for', (said['slow'][0], 'still starting' in said['slow'][1], 'Checked: it answers.' in said['slow'][1]), (0, True, True))
    want('a broken one says why', (said['broken'][0], 'the pears are rotten' in said['broken'][1], 'It did not work' in said['broken'][1]), (1, True, True))
else: print('ending: the install was not tried, because the folder ship is missing')
shutil.rmtree(tmp); print('ending:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
