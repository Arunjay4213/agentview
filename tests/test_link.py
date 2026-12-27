"""A file, a picture and a page on another computer, opened the way the browser does it: Server, App and Remote here, a collector there, all over HTTP.
And the page of a work that is read while its records grow. Everything is made up."""
import http.client, json, os, re, subprocess, sys, tempfile, threading, time
from urllib.parse import urlencode
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = tempfile.mkdtemp(prefix='agentview-test-'); os.environ['AGENTVIEW_STATE'] = D + '/state'; os.makedirs(D + '/state')
from invented import MIN, Session, live
from agentview import remote as L, sources
from agentview.app import App
from agentview.server import Server
from agentview.store import Store
L.SCAN, L.WAIT, L.LONGEST_PAUSE = .2, 1, 2; TOKEN = 'made-up-token-for-this-test-only'; bad = []; said = []
def want(name, got, right=True):
    if got != right: bad.append(f'WRONG {name}: {str(got)[:400]}, should be {str(right)[:300]}')

F = D + '/box/shop'; os.makedirs(F + '/out'); now = lambda: int(time.time() * 1000); t = now() - 30 * MIN; m = Session(D + '/B', F); m.ask(t, 'Make the page of the shop.')
files = {'NOTES.md': '# Notes\n\nSee out/shop.html and out/plan.png.\n', 'out/shop.html': '<!doctype html><title>Shop</title><h1>Shop</h1><img src="logo.svg">', 'out/logo.svg': '<svg xmlns="http://www.w3.org/2000/svg"/>'}
for f, x in files.items(): open(f'{F}/{f}', 'w').write(x); m.tool(t + 1000, t + 1050, 'Write', data=dict(type='create', filePath=f'{F}/{f}', content=x), file_path=f'{F}/{f}', content=x)
PNG = b'\x89PNG\r\n\x1a\n' + b'made up' * 20; open(F + '/out/plan.png', 'wb').write(PNG); m.tool(t + 2000, t + 2050, 'Read', file_path=F + '/out/plan.png')
m.say(now() - 10 * MIN, 'The page is finished: out/shop.html. The picture is out/plan.png, the notes are in NOTES.md.'); live(D + '/B', m, status='idle', name='shop')
here = Session(D + '/A', D + '/laptop'); os.makedirs(D + '/laptop'); here.ask(t, 'Work on the laptop.'); here.say(t + 1000, 'Working.'); live(D + '/A', here, status='busy', name='laptop')

c = L.Collector(sources.Home(D + '/B', Store(D + '/there.db'))); s = L.CollectServer('127.0.0.1', 0, TOKEN, c)
store = Store(D + '/here.db'); app = App(home=sources.Home(D + '/A', store), store=store, opener=False); server = Server(0, app, app.actions())
r = L.Remote('box', '127.0.0.1', s.server_address[1], TOKEN, store, lambda: None); app.remotes.append(r)
for f in (c.run, s.serve_forever, app.run, server.serve_forever): threading.Thread(target=f, daemon=True).start()
sys.stderr = type('Seen', (), dict(write=lambda self, t: said.append(t), flush=lambda self: None))()   # an error in a thread must not pass unseen
r.start()
def get(path, /, **q):
    x = http.client.HTTPConnection('127.0.0.1', server.port, timeout=15); x.request('GET', path + ('?' + urlencode(q) if q else ''), headers={'Host': f'127.0.0.1:{server.port}', 'X-Agentview-Token': server.token}); a = x.getresponse(); return a.status, a.read()
def thing(**q): a, b = get('/read/thing', **q); return a, json.loads(b)
try:
    end = time.time() + 15; W = 'box.' + m.id
    while time.time() < end and not any(w['id'] == W for w in app.works): time.sleep(.05)
    a, b = get('/read/work', id=W); links = app.links(app.find(W), [app.find(W)['last_say']['text']]); want('the page of a work there', a, 200); want('its names lead somewhere', {n: links.get(n, {}).get('path') for n in ('NOTES.md', 'out/shop.html', 'out/plan.png')}, {n: f'{F}/{n}' for n in ('NOTES.md', 'out/shop.html', 'out/plan.png')})
    a, d = thing(id=W, path=F + '/NOTES.md'); want('a file there', (a, d.get('kind'), d.get('text')), (200, 'MARKDOWN', files['NOTES.md']))
    a, d = thing(id=W, path=F + '/out/plan.png'); want('a picture there', (a, d.get('kind')), (200, 'PICTURE')); a, b = get('/file', id=W, path=F + '/out/plan.png'); want('and its bytes', (a, b == PNG), (200, True))
    a, b = get('/page', id=W, path=F + '/out/shop.html'); key = re.search(rb'/made/([0-9a-f]{24})/', b); want('a page there', (a, bool(key)), (200, True))
    if key: k = key[1].decode(); a, b = get(f'/made/{k}/'); want('what the page shows', (a, b'<h1>Shop</h1>' in b), (200, True)); a, b = get(f'/made/{k}/logo.svg'); want('the picture inside of it', (a, b.startswith(b'<svg')), (200, True))
    a, d = thing(id=W, path=F + '/out/'); want('a folder there', (a, sorted(x['name'] for x in d.get('items', []))), (200, ['logo.svg', 'plan.png', 'shop.html']))
    want('the text of a file for the notes', 'See out/shop.html' in app.files_named(app.find(W), 'Look at NOTES.md'))
    want('what no record names stays closed', thing(id=W, path='/etc/hostname')[0], 404)

    # the records grow while the page is read: every answer comes, and none is an error
    stop = threading.Event(); n = [0]; x = app.things.index(here.id)
    def grow():
        while not stop.wait(.005):
            for _ in range(20): n[0] += 1; store.put(here.id, dict(agent='', n=10_000 + n[0], t=now(), k='SAY', text=f'src/part{n[0]}/file{n[0]}.py and PLAN{n[0]}.md, commit {n[0]:07x}a https://github.com/made/shop{n[0]}/pull/{n[0]}'))
            app.things.index(here.id)
    g = threading.Thread(target=grow, daemon=True); g.start(); codes = []; text = ' '.join(f'src/part{i}/file{i}.py PLAN{i}.md #{i} NOTES{i}' for i in range(1, 60)); app.pages = 0
    def ask():
        for _ in range(12): codes.append(get('/read/work', id=here.id)[0]); app.things.links(app.find(here.id), [text])
    ts = [threading.Thread(target=ask) for _ in range(4)]; [y.start() for y in ts]; [y.join(60) for y in ts]; stop.set(); g.join(10)
    want('the page of a work that grows', (len(codes), set(codes)), (48, {200})); want('it really grew', n[0] > 200)

    # an error in the program is said, and does not look like a missing file
    real = app.things.open; app.things.open = lambda *a: None + 1; want('an error is an error', get('/read/thing', id=W, path=F + '/NOTES.md')[0], 500); app.things.open = real; want('and it was written down', 'TypeError' in ''.join(said)); said.clear()
    s.shutdown(); s.server_close(); c.stop(); end = time.time() + 10
    while time.time() < end and r.reach == 'HERE': time.sleep(.05)
    a, d = thing(id=W, path=F + '/NOTES.md'); want('the other computer is off', (a, d.get('kind')), (200, 'AWAY'))
except Exception:
    import traceback; bad.append(traceback.format_exc())
want('no error passed unseen', ''.join(said)[-1500:], ''); r.stop(); app.stopping = True
print('link: all right' if not bad else '\n'.join(bad), flush=True); os._exit(bool(bad))
