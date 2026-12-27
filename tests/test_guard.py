#!/usr/bin/env python3
"""The server with callers that do not behave, and files and folders that cannot be read or are hard to read."""
import json, os, shutil, socket, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview import server as SV, things
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
bad = []; tmp = tempfile.mkdtemp(); root = tmp + '/claude'; F = tmp + '/shop'
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:300], 'should be', str(right)[:300])
os.makedirs(F + '/odd'); os.makedirs(F + '/plans'); s = Session(root, F); s.title('custom-title', 'shop'); s.ask(NOW - 60 * MIN, 'Clean up.')
def put(p, text): open(f'{F}/{p}', 'w').write(text); s.tool(NOW - 50 * MIN, NOW - 49 * MIN, 'Write', data=dict(type='create'), file_path=f'{F}/{p}', content=text[:200])
put('odd/good.md', '# Good\n'); put('closed.md', 'x'); os.chmod(F + '/closed.md', 0); put('blob.txt', '0123456789abcdef' * 25_000)
try: open(os.fsencode(F + '/odd/') + b'caf\xe9.txt', 'w').write('x'); odd = ['caf?.txt']
except OSError: odd = []   # macOS refuses a name that is not UTF-8
put('plans/README.md', '# Plans\n' + 'Some words.\n' * 40 + '## Five drafts for the report\nThe report has five drafts.\n' + 'More words.\n' * 40); s.say(NOW - 40 * MIN, f'The five drafts of the report are ready in plans/, and see odd/ and closed.md.'); live(root, s, name='shop')
store = Store(); app = App(Home(root, store=store), store, '', opener=False); app.tick(); server = SV.Server(0, app, app.actions()); threading.Thread(target=server.serve_forever, daemon=True).start(); w = app.works[0]
def talk(lines, body=b'', wait=4):
    """What the server says to these bytes, or SILENT."""
    k = socket.create_connection(('127.0.0.1', server.port)); k.settimeout(wait); lines and k.sendall('\r\n'.join(lines).encode() + b'\r\n\r\n' + body); got = b''
    try:
        while x := k.recv(65536): got += x
    except TimeoutError: got = got or b'SILENT'
    k.close(); return got
H = f'Host: 127.0.0.1:{server.port}'; post = lambda size, body=b'{"until": 1}': talk(['POST /do/none-such HTTP/1.1' if size == 'OTHER' else 'POST /do/got-it HTTP/1.1', H, f'Origin: http://127.0.0.1:{server.port}', f'X-Agentview-Token: {server.token}', 'Content-Type: application/json', 'Connection: close', f'Content-Length: {size}'], body)
import contextlib, io
with contextlib.redirect_stderr(io.StringIO()) as err: got = [post(x)[:12] for x in ('abc', '-1', '1000000', '٣', '12')]
want('a size that is no number', (got, err.getvalue()), ([b'HTTP/1.1 404'] * 4 + [b'HTTP/1.1 200'], ''))
want('a silent connection does not stay', SV.Handler.timeout, 30); SV.Handler.timeout = .5; want('it is closed', talk([], wait=3), b'')
real = SV.owner_of; SV.owner_of = lambda *a: os.getuid() + 1; n = threading.active_count(); ks = [socket.create_connection(('127.0.0.1', server.port)) for _ in range(20)]; time.sleep(.3); want('another user gets no thread', threading.active_count() - n < 5, True); want('and a no', b'403' in talk([])[:20], True); [k.close() for k in ks]
for owner, ok in ((None, True), (0, True), (os.getuid(), True)): SV.owner_of = lambda *a: owner; want(f'user {owner}', b' 200 ' in talk(['GET / HTTP/1.1', H, 'Connection: close'])[:20], ok)
SV.owner_of = real; SV.Handler.timeout = 30
t = app.things; d = t.open(w, F + '/odd/'); want('a name that is no text', ([i['name'] for i in d['items']], d.get('odd')), (['good.md'], odd)); json.dumps(d).encode()
want('a file that may not be read', t.open(w, F + '/closed.md').get('why'), 'Your user may not read this file.'); os.chmod(F + '/odd', 0); want('nor a folder', t.open(w, F + '/odd/').get('why'), 'Your user may not read this folder.'); os.chmod(F + '/odd', 0o700)
d = t.open(w, F + '/plans/', 'The five drafts of the report are ready'); want('a folder opens at its top', (d['line'], 'five drafts' in d['text']), (0, True)); want('a file opens at the place', t.open(w, F + '/plans/README.md', 'The five drafts of the report are ready')['line'], 41)
for x in ('0123456789abcdef' * 25_000, 'aZ_-' * 100_000): t0 = time.time(); list(things.tokens(x)); want('one very long word', time.time() - t0 < 1, True)
want('names with a number', [m['repo'] for m in things.tokens('see made/pie#12, #13 and (a.b/c-d#14)') if m['number']], ['made/pie', None, 'a.b/c-d'])
# a press right after a start waits until the sessions are read
got = []; app.read.clear(); th = threading.Thread(target=lambda: got.append(app.actions()['do']['/do/undismiss'](dict(ids=[])) or 'done')); th.start(); time.sleep(.3); early = list(got); app.tick(); th.join(3); want('a press waits for the first reading, and then it is done', (early, len(got)), ([], 1))
os.chmod(F + '/closed.md', 0o600); shutil.rmtree(tmp); print('guard:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
