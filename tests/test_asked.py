#!/usr/bin/env python3
"""A new install asks once before the small model gets anything. As long as nobody answers, `claude` is never started: not by the records, not by "Ask", not after a restart and not for the sessions of a second computer. Everything is made up."""
import http.client, json, os, shutil, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path[:0] = [ROOT, HERE]
from invented import MIN, Session, live
from agentview.store import Store
bad = []
def want(name, got, right=True):
    if got != right: bad.append(name); print(f'WRONG {name}: {str(got)[:400]}, should be {str(right)[:200]}')
def until(f, s=20):
    end = time.time() + s
    while time.time() < end:
        try:
            if f(): return True
        except (OSError, http.client.HTTPException, KeyError, IndexError, ValueError): pass
        time.sleep(.1)
    return False
def free(): s = socket.create_server(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p
now = int(time.time() * 1000); D = tempfile.mkdtemp(prefix='agentview-test-'); log = D + '/started'; open(log, 'w').close(); starts = lambda: len(open(log).readlines()); ran = []; port, far = free(), free()
os.makedirs(D + '/bin'); os.makedirs(D + '/run')
with open(D + '/bin/claude', 'w') as f: f.write(f'#!/bin/sh\necho x >> {log}\necho "Not logged in - Please run /login" >&2\nexit 1\n')   # stands in for the real one, and writes down every start
os.chmod(D + '/bin/claude', 0o755)
def env(name): return dict({k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'AGENTVIEW'))}, HOME=f'{D}/{name}', AGENTVIEW_STATE=f'{D}/{name}/state', CLAUDE_CONFIG_DIR=f'{D}/{name}/.claude', PATH=D + '/bin:' + os.environ['PATH'])
def run(name, *a): return subprocess.run([sys.executable, '-m', 'agentview', *a], cwd=ROOT, env=env(name), capture_output=True, text=True, timeout=60).stdout
def serve(*a):
    p = subprocess.Popen([sys.executable, '-m', 'agentview', 'serve', '--port', str(port), '--no-open', *a], cwd=ROOT, env=env('here'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); ran.append(p); return p
def get(path): c = http.client.HTTPConnection('127.0.0.1', port, timeout=20); c.request('GET', path); return c.getresponse().read().decode()
def picture():
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20); c.request('GET', '/live'); r = c.getresponse()
    while True:
        l = r.readline().decode()
        if l.startswith('data:') and '"works"' in l: c.close(); return json.loads(l[5:])
try:
    for name, words, work in (('here', 'Sell apples too.', 'shop'), ('there', 'Bake the bread.', 'bakery')):
        os.makedirs(f'{D}/{name}/{work}'); s = Session(f'{D}/{name}/.claude', f'{D}/{name}/{work}'); s.ask(now - 60 * MIN, words); s.tool(now - 50 * MIN, now - 49 * MIN, 'Write', file_path=f'{D}/{name}/{work}/a.py', content='def a():\n    return 1\n'); s.say(now - 40 * MIN, 'Done. Shall I add more?'); live(f'{D}/{name}/.claude', s, 'idle'); os.makedirs(f'{D}/{name}/state', mode=0o700)
    # the second computer is linked before the first start
    line = subprocess.Popen([sys.executable, '-m', 'agentview', 'collect', '--listen', '127.0.0.1', '--port', str(far)], cwd=ROOT, env=env('there'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); ran.append(line)
    until(lambda: os.path.exists(D + '/there/state/collect-token')); token = open(D + '/there/state/collect-token').read().strip()
    with open(D + '/here/state/machines.json', 'w') as f: json.dump(dict(box=dict(address='127.0.0.1', port=far, token=token)), f)
    os.chmod(D + '/here/state/machines.json', 0o600)
    p = serve(); want('the page has the sessions of both computers', until(lambda: len(picture()['works']) == 2)); d = picture(); want('nobody was asked yet, and the page knows it', (d['model']['state'], d['model']['calls'], d['model']['trouble']), ('not asked', 0, None))
    said = run('here', 'status', '--port', str(port)); want('the terminal says it', 'not asked yet' in said); want('and the setting', 'small-model: not asked yet' in run('here', 'set', 'small-model')); time.sleep(4); want('no text went out while a page looked at it', starts(), 0)
    if shutil.which('node') and os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'):
        def browse(part):
            r = subprocess.run(['node', HERE + '/asked.mjs', ROOT, str(port), part], capture_output=True, text=True, timeout=90); [bad.append(l) or print(l) for l in (r.stdout + r.stderr).split('\n') if l.startswith('WRONG') or r.returncode and l and not l.startswith('ok')]
        browse('open'); want('also not by opening every page, by "Ask" and by "Settings"', starts(), 0)
        p.terminate(); p.wait(20); p = serve(); want('after a restart it still waits for the answer', until(lambda: picture()['model']['state'] == 'not asked')); time.sleep(3); want('and nothing went out', starts(), 0)
        browse('no'); want('"No" is kept', picture()['model']['state'], 'off'); time.sleep(2); want('and after it nothing goes out', starts(), 0); want('the terminal knows it too', 'small-model: off' in run('here', 'set', 'small-model'))
        s2 = Store(D + '/here/state/agentview.db'); s2.set('small model', 'not asked'); s2.db.close(); until(lambda: picture()['model']['state'] == 'not asked'); browse('yes'); want('"Yes" is kept', picture()['model']['state'], 'on'); want('and now it begins', until(lambda: starts() > 0))
    else: print('asked: the part in the browser was SKIPPED')
    p.terminate(); p.wait(20)
    # the answer in the terminal
    run('new', 'set', 'small-model', 'on'); want('said in the terminal before the first start', 'small-model: on' in run('new', 'set', 'small-model'))
    # who had it before the question existed is not asked
    old = Store(D + '/old.db'); old.rows("delete from kv where k='small model'"); old.set('model', dict(calls=7, tokens=900)); old.db.close(); again = Store(D + '/old.db'); want('a store of an earlier version, where nothing was said', again.get('small model'), 'on'); again.set('small model', 'off'); again.db.close(); want('and one where it was switched off', Store(D + '/old.db').get('small model'), 'off')
    bare = Store(D + '/bare.db'); bare.rows("delete from kv where k='small model'"); bare.set('zone', 'America/Chicago'); bare.db.close(); bare = Store(D + '/bare.db'); want('one that holds only a setting, so the small model was never at work', bare.get('small model'), 'not asked')
    bare.db.execute('begin immediate'); want('the answer can be read while somebody else writes', until(lambda: Store(D + '/bare.db').get('small model') == 'not asked', 1)); bare.db.execute('rollback')
    # two programs open a new store at the same moment: none of them takes it for an old one
    out = [subprocess.Popen([sys.executable, '-c', f"import sys; sys.path.insert(0, {ROOT!r}); from agentview.store import Store; print(Store({D + '/both.db'!r}).get('small model'))"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for _ in range(6)]; got = [x.communicate()[0].strip() for x in out]; want('opened by six at once', (set(got) - {''}, Store(D + '/both.db').get('small model')), ({'not asked'}, 'not asked'))
finally:
    [x.kill() for x in ran if x.poll() is None]; [x.wait() for x in ran]; shutil.rmtree(D, ignore_errors=True)
print('asked:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
