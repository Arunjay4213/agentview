"""A start that takes long: the page and the other computer say so at once, and go on by themselves. Real programs, with a store that opens only when the test lets it. python3 tests/test_start.py [PATH of pictures]"""
import http.client, json, os, shutil, signal, socket, sqlite3, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
if sys.argv[1:2] == ['program']:   # hold, and what the owner types
    hold = sys.argv[2]; sys.argv = ['agentview', *sys.argv[3:]]
    from agentview import __main__ as main, remote, store
    load = store._load
    def slow(path):
        while os.path.exists(hold): time.sleep(.05)
        load(path)
    store._load = slow; remote.WAIT = 1; sys.exit(main.main())
from invented import MIN, NOW, Session, live
from agentview import remote as L
from agentview.store import Store
bad = []
def want(name, got, right=True):
    if got != right: bad.append(f'{name}: {str(got)[:300]}, should be {str(right)[:300]}')
def until(name, f, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return True
        except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError): pass
        time.sleep(.05)
    bad.append(f'{name}: did not happen in {seconds} seconds')
def free():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]

tmp = tempfile.mkdtemp(prefix='agentview-start-'); ports = {'here': free(), 'far': free()}; running = {}
for x in ports: os.makedirs(f'{tmp}/{x}'); os.makedirs(f'{tmp}/{x}-claude/projects'); os.makedirs(f'{tmp}/{x}-claude/sessions')
hold = lambda x: open(f'{tmp}/{x}.hold', 'w').close()
def let(x): os.path.exists(f'{tmp}/{x}.hold') and os.remove(f'{tmp}/{x}.hold')
def env(x): return dict(os.environ, AGENTVIEW_STATE=f'{tmp}/{x}', CLAUDE_CONFIG_DIR=f'{tmp}/{x}-claude')
def start(x): running[x] = subprocess.Popen([sys.executable, __file__, 'program', f'{tmp}/{x}.hold', *(['serve', '--no-open'] if x == 'here' else ['collect', '--listen', '127.0.0.1']), '--port', str(ports[x])], env=env(x), stdout=subprocess.DEVNULL, stderr=open(f'{tmp}/{x}.err', 'a'))
def end(x): running[x].send_signal(signal.SIGCONT); running[x].terminate(); running[x].wait(20)
s = Session(f'{tmp}/far-claude', tmp + '/soap'); s.title('custom-title', 'soap'); s.ask(NOW - 30 * MIN, 'Make a shop for soap.'); 
os.makedirs(tmp + '/soap'); f, text = tmp + '/soap/bubbles.py', 'size = 3\nfor i in range(size):\n    print(i)\n'; open(f, 'w').write(text); s.tool(NOW - 20 * MIN, NOW - 19 * MIN, 'Write', data=dict(type='create', filePath=f, content=text, structuredPatch=[], originalFile=None), file_path=f, content=text)
s.say(NOW - 5 * MIN, 'Which colour should the soap have?'); live(f'{tmp}/far-claude', s, name='soap', pid=os.getpid())
token = L.read_token(f'{tmp}/far/collect-token', create=True); L.save_machines(f'{tmp}/here/machines.json', {'box': dict(address='127.0.0.1', port=ports['far'], token=token)})
for x in ports: st = Store(f'{tmp}/{x}/' + ('agentview.db' if x == 'here' else 'collect.db')); st.set('small model', 'off'); st.db.close()
def get(x, path, method='GET', body=None, **h):
    c = http.client.HTTPConnection('127.0.0.1', ports[x], timeout=5); c.request(method, path, body, h); r = c.getresponse(); return r.status, r.read()
status = lambda: json.loads(get('here', '/status')[1]); reach = lambda: status()['machines'][0]['reach']; me = dict(Authorization='Bearer ' + token)
def far():
    try: L.ask('127.0.0.1', ports['far'], token, after=2 ** 60); return 'ANSWERS'
    except L.NotUsable as e: return str(e)
class There: address, port, machine = '127.0.0.1', ports['far'], 'box'
There.token = token
def press():
    try: return L.press(There, 'send', dict(work=s.id, id='x', text='x'))
    except (L.NotSent, L.LineLost) as e: return type(e).__name__, str(e)

node = None
def page(step):
    """Has the browser look for this step. It says when it saw it."""
    if node: node.stdin.write(step + '\n'); node.stdin.flush(); a = node.stdout.readline().strip(); a == 'ok' or bad.append(f'{step}: {a or "the browser ended"}')
try:
    # the page, before its store is open
    hold('here'); start('here')
    if until('the page listens before its store is open', lambda: get('here', '/')[0] == 200, 8):
        want('it says that it is starting', status(), dict(agentview=True, state=f'{tmp}/here', starting=True)); want('another website gets nothing', get('here', '/status', Host='example.com')[0], 403)
        want('a question about a session', (get('here', '/read/work?id=' + s.id)[0], json.loads(get('here', '/read/work?id=' + s.id)[1])['why']), (503, 'Agentview is still starting. Try again in a moment.'))
        want('agentview status', 'Agentview is still starting' in subprocess.run([sys.executable, '-m', 'agentview', 'status', '--port', str(ports['here'])], cwd=ROOT, env=env('here'), capture_output=True, text=True).stdout)
        if shutil.which('node') and os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): node = subprocess.Popen(['node', ROOT + '/tests/start.mjs', f'http://127.0.0.1:{ports["here"]}/', *sys.argv[1:2]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        page('the page starts')
    let('here'); until('the page server is there', lambda: 'machines' in status()); until('the computer was never reached', lambda: reach() == 'NEVER_REACHED')
    # the other computer, before its store is open
    from agentview import installer as I
    hold('far'); start('far')
    if until('the collector listens before its store is open', lambda: get('far', '/changes', **me)[0] == 503, 8):
        import gzip
        want('no data', gzip.decompress(get('far', '/changes', **me)[1]), b'{"error": "STARTING"}'); want('no token, no word', (get('far', '/changes')[0], get('far', '/do', 'POST', '{}')[0], get('far', '/state?id=12345678')[0]), (403, 403, 403)); want('a press', press(), ('NotSent', 'box is still starting.'))
        want('the install waits on', I.collector_state('127.0.0.1', ports['far'], f'{tmp}/far'), 'STARTING')
        until('the page server knows', lambda: reach() == 'STARTING', 70); page('box starts for the first time')
    let('far'); until('it goes on by itself', lambda: reach() == 'HERE', 70); want('the install is content', I.collector_state('127.0.0.1', ports['far'], f'{tmp}/far'), 'ANSWERS'); page('soap is there')
    # once more, with a picture from before
    hold('far'); end('far'); start('far'); until('STARTING after an answer', lambda: reach() == 'STARTING'); page('box starts again'); page('its code waits'); let('far'); until('HERE again', lambda: reach() == 'HERE'); page('its code comes'); page('soap is there')
    # it takes the question and is too busy to answer
    running['far'].send_signal(signal.SIGSTOP); until('BUSY', lambda: reach() == 'BUSY', 30); page('box is busy'); running['far'].send_signal(signal.SIGCONT); until('HERE after BUSY', lambda: reach() == 'HERE'); page('soap is there')
    page('the owner writes'); end('far'); until('nobody listens there', lambda: reach() == 'OFF'); page('box is off, and the words stay'); start('far'); until('HERE after OFF', lambda: reach() == 'HERE', 70); page('box is back, and the words stay')
    # the page server starts while box has not answered yet: nobody knows whether something is open there
    running['far'].send_signal(signal.SIGSTOP); end('here'); start('here'); until('the page server listens', lambda: get('here', '/')[0] == 200); page('box is being asked'); running['far'].send_signal(signal.SIGCONT); page('soap is there')
    # the page server starts again under an open page
    hold('here'); end('here'); start('here'); page('the page starts again'); let('here'); page('soap is there')
finally:
    for x in ports: let(x); running.get(x) and running[x].poll() is None and end(x)
    if node: node.stdin.close(); node.wait(20)
# many writes as one
st = Store(tmp + '/one.db')
try:
    with st.together(): st.set('a', 1); st.write(('insert or replace into kv values(?,?)', [('b', '2')])); raise KeyError
except KeyError: pass
want('after an error nothing of it stands', (st.get('a'), st.get('b')), (None, None))
with st.together(): st.set('a', 1); st.write(('insert or replace into kv values(?,?)', [('b', '2')]))
want('and else all of it', (st.get('a'), st.get('b'), st.db.in_transaction), (1, 2, False))
# a very long session is read in parts: the others are there meanwhile, and in the end it is the same as read at once
from agentview import sources
root = tmp + '/long'; a, b_ = Session(root, tmp + '/soap'), Session(root, tmp + '/soap'); a.ask(NOW - 60 * MIN, 'Count to a thousand.'); [a.say(NOW - 50 * MIN + i, f'Number {i}.') for i in range(2600)]; b_.ask(NOW - 9 * MIN, 'Paint the door.'); b_.say(NOW - 8 * MIN, 'It is painted.')
ids = lambda h: {p['id'] for p in h.pictures()}; whole = sources.Home(root, Store()); whole.scan(); want('read at once', (ids(whole), whole.unread), ({a.id, b_.id}, 0)); was = getattr(sources, 'PART', 0); sources.PART = 0; home = sources.Home(root, Store()); home.scan(); want('the short one is there first', (ids(home), home.unread), ({b_.id}, 1)); n = 1
while home.unread and n < 9: home.scan(); n += 1
texts = lambda h: [(e['n'], e['k'], e['text']) for e in h.store.events(a.id)]; strip = lambda h: [{k: v for k, v in p.items() if k not in ('version', 'rev')} for p in h.pictures() if p['id'] == a.id]
want('then the long one, in parts', (ids(home), n), ({a.id, b_.id}, 3)); want('with the same words', texts(home) == texts(whole) and len(texts(home)) > 2600); want('and the same picture', strip(home) == strip(whole)); sources.PART = was
# meanwhile the page keeps the last picture of it, and says that it is not a new one
r = L.Remote('far', '127.0.0.1', 1, 'x' * 30, st); pics = L.clean(whole.pictures()); say = lambda works, pictures, unread, v: r.take(dict(events=[], pictures=pictures, works=works, more=False, store='s', seq=1, run='r', version=v, problem=None, trouble=[], unread=unread, unread_open=0))
seen = lambda: {p['session']: p['reach'] for p in r.pictures()}; say([a.id, b_.id], [dict(p, helpers=p['helpers']) for p in pics], 0, 1); say([b_.id], [], 1, 2); want('it is still there', seen(), {a.id: 'STARTING', b_.id: 'HERE'}); say([a.id, b_.id], [], 0, 3); want('and is back', seen(), {a.id: 'HERE', b_.id: 'HERE'}); say([b_.id], [], 0, 4); want('one that is gone there goes', seen(), {b_.id: 'HERE'})
# an answer that only says what was deleted there is an answer too. After an update many of these come before the first picture
r = L.Remote('box', '127.0.0.1', 1, 'x' * 30, st); r.take(dict(left_out={s.id: dict(t=1, how='LEFT')}, events=[], problem=None)); want('what is gone there', r.reach, L.HERE)
errors = [l for x in ports for l in open(f'{tmp}/{x}.err') if 'Error' in l]; want('no errors', errors, [])
shutil.rmtree(tmp); print('start:', 'all right' if not bad else 'WRONG\n  ' + '\n  '.join(bad)); sys.exit(bool(bad))
