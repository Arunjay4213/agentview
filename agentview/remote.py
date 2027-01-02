"""The optional link to a second machine.

There, a `Collector` reads the records with the same code as here and answers one question over HTTP:
"what is new after event N, and which pictures changed since version V?". It answers at once when something
is new, or after WAIT seconds. The caller cannot name a file or a command.
Sessions that rested for some days are not read there by themselves. The answer only lists them, and `POST /older` asks for some of them by their id.
What the owner presses for a session there goes through `POST /do`, with the fixed list in manage.py. The same code does it
there, with the same checks and the same log. Each press has an id, and `GET /state?id=` says what became of it.
Here, a `Remote` asks that question again and again, and copies the answers into the local store.

The numbers of events: each store numbers its own events (`seq`). A copied event gets a new local number, and
the place reached in the other store is remembered beside it, together with the `id` of both stores. When one
of the two stores was deleted, its id is new, and everything is copied again from the start. An event is known
by session, agent and its number in the conversation, so copying it twice changes nothing.
The session id gets the name of the machine in front (`NAME.id`): the same session can exist on both
machines when somebody copied the folder, and another machine can never replace events of this one.
"""
import gzip
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
import traceback
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from . import deep
from . import manage
from . import private
from . import state as S
from .codeview import CodeView
from .redact import MARK, redact
from .things import Things
from .sources import rules_of
from .store import AGAIN, FORGOTTEN, VERSION, trouble

FORMAT = f'{VERSION}.9'   # both machines must have the same. Change the last number when a picture gets other fields
PORT = 4518
WAIT = 10                 # seconds until an answer comes even when nothing is new. Short, so that a dead line is noticed soon
SCAN = 3                  # seconds between two looks at the records
NOBODY = 60               # after this many seconds without a question, the collector stops reading
PAGE = 1000               # events in one answer
LONGEST_PAUSE = 60
ANSWER = 12               # seconds for the answer to a press. The work itself goes on in the background there
READING = 45              # seconds for the code of a task. The first time, all changes of its project are read there

# How the other machine can be reached
HERE, OFF, NEVER_REACHED = 'HERE', 'OFF', 'NEVER_REACHED'
ASKING = 'ASKING'   # Agentview has just started and has no answer yet, but had some before. It ends with the first answer (HERE) or when none comes (OFF)
STARTING = 'STARTING'   # its program says that it opens its store, or takes its first look
BUSY = 'BUSY'   # its program takes the question and does not answer in time: it has too much to do, or too little memory
WAITS = {ASKING: 'is being asked', STARTING: 'is still starting', BUSY: 'answers too slowly now'}
def away(w):
    """Why nothing can be asked of the computer of this work now."""
    return f"{w.get('machine') or 'Its computer'} {WAITS.get(w.get('reach'), 'does not answer now')}"

# -- what may go out, and to whom ------------------------------------------

def clean(x):
    """The last gate before text leaves the machine. Almost all of it was cleaned when it was read.
    Text that is already marked is cleaned between the marks, because a second pass would damage the marks."""
    if isinstance(x, str): return redact(x) if MARK not in x else MARK.join(redact(p) for p in x.split(MARK))
    if isinstance(x, dict): return {clean(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [clean(v) for v in x]
    return x

def private_address(text):
    """One exact private address. "All addresses", a name, and a public address are refused."""
    try: a = ipaddress.ip_address(text)
    except ValueError: raise ValueError(f'{text} is not an address. Give the private address of this machine, for example 100.64.0.5')
    a = getattr(a, 'ipv4_mapped', None) or a
    tailscale = a.version == 4 and a in ipaddress.ip_network('100.64.0.0/10')
    if a.is_unspecified or a.is_multicast or a.is_reserved or not (a.is_private or tailscale): raise ValueError(f'{text} is not a private address of one machine.')
    return str(a)

def read_token(path, create=False):
    if create and not os.path.exists(path):
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f: f.write(secrets.token_urlsafe(32) + '\n')
    only_owner(path)
    with open(path) as f: token = f.read().strip()
    if len(token) < 20: raise ValueError(f'The token in {path} is too short. Delete the file, and a new one is made.')
    return token

def only_owner(path):
    if os.stat(path).st_mode & 0o077: raise PermissionError(f'Other users can read {path}. Run: chmod 600 {path}')

# -- on the other machine --------------------------------------------------

class Sent:
    """The picture of one session, and at which version it came and each part of it changed. A session with many subagents is large, and nearly all of it stays the same from one look to the next."""
    def __init__(self, p, version, old=None):
        if old and old.p.keys() != p.keys(): old = None
        self.p, self.version, self.born = p, version, old.born if old else version; was = {h['id']: h for h in old.p['helpers']} if old else {}
        self.fields = {k: old.fields[k] if old and old.p[k] == v else version for k, v in p.items() if k != 'helpers'}
        self.helpers = {h['id']: old.helpers[h['id']] if was.get(h['id']) == h else version for h in p['helpers']}
    def since(self, version):
        """All of it for somebody who does not have it yet, otherwise only what changed after this version. join() puts it together again."""
        if self.born > version: return self.p
        return dict(id=self.p['id'], changed={k: self.p[k] for k, v in self.fields.items() if v > version}, helpers=[h for h in self.p['helpers'] if self.helpers[h['id']] > version], all_helpers=list(self.helpers))
def join(old, d):
    if 'changed' not in d: return d
    hs = {h['id']: h for h in old['helpers'] + d['helpers']}; return dict(old, **d['changed'], helpers=[hs[i] for i in d['all_helpers']])

class Collector:
    """Reads the records while somebody asks, and remembers which picture changed at which version."""
    def __init__(self, home):
        self.home, self.store = home, home.store
        self.store.db.execute('pragma synchronous=full')   # a number that was sent out must still be there after a power cut
        self.run_id = secrets.token_hex(8); self.version = 0; self.pictures = {}; self.raw = {}
        self.things = Things(self.store, self.work); self.codes = CodeView(self.store, home)
        home.timer, home.asks = manage.D.blocks_itself, manage.D.asks; self.ahead = set()
        self.news = threading.Condition(); self.asked = time.monotonic(); self.read_at = float('-inf'); self.stopping = False; self.problem = None; self.trouble = []   # trouble: what of the records could not be read, one sentence for each
        self.to_come = 0, 0; self.leaves = 0; self.tidied = False; self.older = (0, []); self.due = self.scanning = False   # the sessions that are only listed, and since which version. due: somebody asked for some of them, so the next look comes at once

    def work(self, sid): return self.pictures[sid].p | dict(machine='', local=True)

    # With these it can be used where manage.py and deliver.py want an App
    remotes = ()
    @property
    def works(self):
        now = self.pictures; return [dict(p, local=True) for sid, p in list(self.raw.items()) if sid in now]
    def pressed(self):
        with self.news: self.asked = time.monotonic(); self.news.notify_all()

    def run(self):
        while not self.stopping:
            t = time.monotonic(); self.due = False
            with self.news: self.scanning = True; self.news.notify_all()
            try: self.scan(); self.problem = None
            except Exception as e:   # the last net, like in App.run()
                if not self.problem: traceback.print_exc()
                self.problem = trouble(e, self.store.path)
            with self.news:
                self.scanning = False
                if not self.home.unread or self.problem: self.news.wait_for(lambda: self.stopping or self.due, min(8, max(SCAN, (time.monotonic() - t) * 10)))   # little work, and still never later than 15 seconds
                self.news.wait_for(lambda: self.stopping or time.monotonic() - self.asked < NOBODY)   # nobody asks: read nothing, use nothing
    @property
    def starting(self): return self.read_at == float('-inf') and not self.problem   # nothing was looked at yet. After an update the first look goes through all that is stored, which can take minutes
    def stop(self):
        self.store.ending = True
        with self.news: self.stopping = True; self.news.notify_all()

    def scan(self):
        private.take_over(); self.home.scan(); manage.D.old_pictures(self.store); fresh = {}
        if self.stopping: return
        for p in self.home.pictures():
            old = self.pictures.get(p['id'])
            if old and self.raw.get(p['id']) is p: fresh[p['id']] = old; continue
            q = self.home.works[p['id']].attempt('SENT', lambda: clean(dict(p, rules=rules_of(p['folder'], self.home.root), ways=manage.ways(dict(p, local=True)))))
            if q: self.raw[p['id']] = p; fresh[p['id']] = old if old and old.p == q else Sent(q, self.version + 1, old)
            elif old: fresh[p['id']] = old
        older = clean(self.home.older()); bad = clean(self.home.trouble())
        with self.news:
            if fresh.keys() != self.pictures.keys() or older != self.older[1] or bad != self.trouble or any(x.version > self.version for x in fresh.values()): self.version += 1
            if older != self.older[1]: self.older = (self.version, older)
            self.to_come = self.home.unread, self.home.unread_open; self.trouble = bad; self.pictures, self.read_at = fresh, time.monotonic(); self.news.notify_all()
        if self.leaves != self.store.leaves: self.leaves = self.store.leaves; self.codes.forget(); self.things.forget()   # something was deleted because its folder is left out
        if self.home.unread: return
        if not self.tidied: from . import tidy; self.tidied = True; tidy.begin(self.store, lambda: self.stopping, self.codes.raw)
        new = [i for i, p in self.raw.items() if p['alive'] and not p['by_program'] and i not in self.ahead]; self.ahead.update(new)
        if new: threading.Thread(target=lambda: [self.things.index(i) for i in new], daemon=True).start()   # before the owner opens one
        self.codes.look(self.works)
    def read_older(self, d):
        """Reads old sessions because the owner opened their project. Only sessions of the list can be named."""
        ids = {x['id'] for x in self.home.older()} & set(map(str, d['sessions']))
        with self.news: self.home.wanted |= ids; self.due = True
        self.pressed(); return dict(reading=len(ids))
    def diff(self, d):
        """The change that one edit made. The caller names a record and never a file."""
        made = deep.diff(self.home, self.store, self.work(str(d['id']))['id'], int(d['n']), str(d.get('agent') or ''))
        if not made: raise KeyError(d['n'])
        return clean(made)
    def whole(self, d):
        """All words of a message of which only the beginning is stored. The caller names a record and never a file."""
        made = deep.whole(self.home, self.store, self.work(str(d['id']))['id'], int(d['n']), str(d.get('agent') or ''))
        if not made: raise KeyError(d['n'])
        return clean(made)
    def code(self, d):
        """The code of one task, or with no task only the names of all changed files. piece: how one piece of a file of that task came to be. The caller names sessions and says which of their agents and times belong to a task. The only file it can name is one that the task shows."""
        ids = set(map(str, d['sessions'])); works = [w for w in self.works if w['id'] in ids]; claims = [dict(id=str(c['id']), title=str(c['title']), agents=[str(a) for a in c['agents']],
            **{k: [(str(w), int(a), int(b)) for w, a, b in c[k]] for k in ('spans', 'placed', 'lost')}, steps=[(int(a), int(b)) for a, b in c['steps']], papers=[str(f) for f in c.get('papers', [])]) for c in d['claims']]
        self.pressed(); key = (str(d['project']), *sorted(w['id'] for w in works)); x = d.get('piece')
        if x: return dict(files=[], steps=self.codes.steps(key, works, claims, str(d['task']), str(x['path']), str(x['side']), int(x['first']), int(x['last'])))
        return self.codes.task(key, works, claims, str(d['task'])) if d.get('task') else self.codes.overview(key, works, claims, self.things)

    def answer(self, store, after, run, version):
        now = time.monotonic(); ready = lambda: self.stopping or self.store.seq > after or self.read_at >= now - WAIT and self.version > version   # events that were just read go out while the rest is still being read
        with self.news:
            self.asked = now; self.news.notify_all()
            if store != self.store.id or after > self.store.seq: after = 0
            if run != self.run_id: version = -1
            while not ready() and (left := now + WAIT - time.monotonic()) > 0: self.news.wait(min(left, .3) if self.scanning else left)
            fresh, pictures, new_version, problem, (listed, older), to_come = self.read_at >= now - WAIT, self.pictures, self.version, self.problem, self.older, self.to_come
        with self.store.lock: gone = self.store.get(FORGOTTEN); found = self.store.after(after, PAGE)   # at the same moment: what is read anew after a deletion comes only together with the word of it
        events = [[x['sid'], clean(x['e'])] for x in found]
        out = dict(format=FORMAT, store=self.store.id, seq=events[-1][1]['seq'] if events else after, more=len(events) == PAGE, events=events, run=self.run_id, version=version, problem=clean(problem), trouble=self.trouble, unread=to_come[0], unread_open=to_come[1])
        # Pictures go last, so that a picture never speaks of an event that has not arrived.
        if fresh and not out['more']: out.update(version=new_version, works=list(pictures), pictures=[x.since(version) for x in pictures.values() if x.version > version])
        if fresh and listed > version: out['older'] = older   # it speaks of no event. A new page has to copy many of them, and shows the names meanwhile
        if gone: out['left_out'] = gone   # an older Agentview there does not look at it
        return out

def zipped(d):
    """An answer as compressed JSON, made part by part. With one picture sign in it, a text takes four bytes for each letter: the code of a large task was 50 MB as one text, and is 3 MB here."""
    z = zlib.compressobj(4, zlib.DEFLATED, 31); put = lambda text: z.compress(text.encode('utf-8', 'replace')); say = lambda x: put(json.dumps(x, ensure_ascii=False))   # 31: with the head of gzip
    if not isinstance(d, dict): return say(d) + z.flush()   # nothing was found
    out = [put('{')]
    for i, (k, v) in enumerate(d.items()):
        out += [put(', ' * bool(i) + json.dumps(k) + ': ')]
        if isinstance(v, list): out += [put('['), *(part for n, x in enumerate(v) for part in (put(', ' * bool(n)), say(x))), put(']')]
        else: out.append(say(v))
    return b''.join([*out, put('}'), z.flush()])

class CollectServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, port, token, collector=None):   # None: its store is still being opened. It answers already, and says that it is starting
        address = private_address(address); self.address_family = socket.AF_INET6 if ':' in address else socket.AF_INET
        self.token, self.collector = token, collector; super().__init__((address, port), Asked)
    def server_bind(self):   # the standard one also looks up the name of the address, which can take long
        socketserver.TCPServer.server_bind(self); self.server_name, self.server_port = self.server_address[:2]
    def handle_error(self, request, client):   # a caller that went away is no error, everything else must be seen
        if not isinstance(sys.exc_info()[1], ConnectionError): traceback.print_exc()

THINGS = ('/exists', '/links', '/where', '/documents', '/commit', '/file', '/picture', '/part')   # what a text names. things.py decides what may be opened

STILL_STARTING = 503, {'error': 'STARTING'}   # the whole answer until the first look is done. A page from before version 0.3.0 takes it for an error

class Asked(BaseHTTPRequestHandler):
    server_version = 'Agentview'; sys_version = ''; timeout = 30
    def log_message(self, *a): pass
    def allowed(self):
        given = (self.headers.get('Authorization') or '').encode('utf-8', 'replace'); ok = secrets.compare_digest(given, f'Bearer {self.server.token}'.encode())
        if not ok: self.send(403, {'error': 'NOT_ALLOWED'})
        return ok
    def do_POST(self):
        """One press of the owner. The body names one of the fixed actions and never a command or a file."""
        if not self.allowed(): return
        size = self.headers.get('Content-Length') or ''
        if self.path not in ('/do', '/code', '/older', '/diff', '/whole', *THINGS) or not size.isdigit() or int(size) > (12_000_000 if self.path == '/do' else 3_000_000): return self.send(404, {'error': 'NOT_FOUND'})
        c = self.server.collector; sent = self.rfile.read(int(size))   # read in any case: an answer to somebody who is still sending can get lost
        if not c or c.starting: return self.send(*STILL_STARTING)
        try:
            d = json.loads(sent)
            if d['format'] != FORMAT: return self.send(409, {'error': 'OTHER_VERSION'})
            if self.path == '/code': return self.send(200, c.code(d))   # its texts were cleaned where they were read
            if self.path == '/older': return self.send(200, c.read_older(d))
            if self.path in THINGS or self.path in ('/diff', '/whole'):
                try: return self.send(200, c.things.answer(self.path, d) if self.path in THINGS else c.diff(d) if self.path == '/diff' else c.whole(d))
                except (KeyError, ValueError, OSError): return self.send(404, {'error': 'NOT_FOUND'})
            do, body = manage.HERE[d['action']], d['body']
            if not isinstance(body, dict): raise ValueError('no body')
            c.pressed()
            with c.news: c.news.wait_for(lambda: c.read_at > float('-inf') and not c.home.unread, 8)   # right after a start no session is known
            answer = do(c, body)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError): return self.send(400, {'error': 'BAD_REQUEST'})
        self.send(200, dict(clean(answer), **{k: answer[k] for k in ('id', 'mark') if k in answer}))
    def do_GET(self):
        if not self.allowed(): return
        u = urlsplit(self.path); c = self.server.collector
        if not c or c.starting: return self.send(*STILL_STARTING)
        if u.path == '/state':
            id = parse_qs(u.query).get('id', [''])[0]
            if not re.fullmatch(r'[\w-]{8,64}', id): return self.send(400, {'error': 'BAD_REQUEST'})
            c.pressed(); return self.send(200, dict(clean(manage.state_here(c, id, close=True)), id=id))
        if u.path != '/changes': return self.send(404, {'error': 'NOT_FOUND'})
        try: q = {k: v[0] for k, v in parse_qs(u.query).items()}; ask = q.get('store', ''), max(0, int(q.get('after', 0))), q.get('run', ''), int(q.get('version', -1))
        except ValueError: return self.send(400, {'error': 'BAD_REQUEST'})
        self.send(200, c.answer(*ask))
    def send(self, code, d):
        body = gzip.compress(d, 4) if isinstance(d, bytes) else zipped(d)
        self.send_response(code); self.send_header('Content-Type', 'application/octet-stream' if isinstance(d, bytes) else 'application/json'); self.send_header('Content-Encoding', 'gzip'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

# -- on the owner's machine ------------------------------------------------

class NotUsable(Exception):
    """Something answers, but it cannot be used. The text is for the owner."""

class NoConnection(OSError):
    """Nobody listens there, or the computer is off or cannot be reached."""
class Starting(NotUsable):
    """The program there runs, and opens its store or takes its first look. It says so by itself, see STILL_STARTING."""
    def __init__(self): super().__init__('It is still starting.')
def says_starting(r, body):
    try: return r.status == 503 and json.loads(gzip.decompress(body)) == STILL_STARTING[1]
    except (OSError, EOFError, ValueError): return False

def ask(address, port, token, **q):
    """One question. It is one plain connection to the address: it cannot start a machine, and it opens no login there."""
    c = http.client.HTTPConnection(address, port, timeout=5)   # not urllib: that would send the token through a proxy
    try:
        try: c.connect()
        except OSError as e: raise NoConnection(str(e)) from e
        c.sock.settimeout(WAIT + 4)
        c.request('GET', '/changes?' + urlencode(q), headers={'Authorization': f'Bearer {token}'}); r = c.getresponse(); body = r.read()
        if not (r.getheader('Server') or '').startswith('Agentview'): raise NotUsable(f'Another program answers at {address} port {port}.')
        if r.status == 403: raise NotUsable('It does not accept the token.')
        if says_starting(r, body): raise Starting
        if r.status != 200: raise NotUsable(f'It answered with error {r.status}.')
        d = json.loads(gzip.decompress(body))
        if d.get('format') != FORMAT: raise NotUsable('It runs another version of Agentview.')
        return d
    finally: c.close()

class NotSent(Exception):
    """The press did not reach the other computer, or was not accepted there."""
class LineLost(Exception):
    """The connection broke after something had been sent. It may have arrived."""
class StillReading(LineLost):
    """The other computer has the question and works on it, but longer than we wait."""

def press(there, action, body): return _talk(there, 'POST', '/do', json.dumps(dict(format=FORMAT, action=action, body=body)).encode())
def state_of(there, id): return _talk(there, 'GET', '/state?' + urlencode(dict(id=id)))

def code_of(there, **q): return _talk(there, 'POST', '/code', json.dumps(dict(format=FORMAT, **q)).encode(), READING)

def read_older(there, ids): return _talk(there, 'POST', '/older', json.dumps(dict(format=FORMAT, sessions=ids)).encode())

def _talk(there, method, path, body=None, wait=None):
    """One try, on one new connection. Nothing here is ever repeated."""
    c = http.client.HTTPConnection(there.address, there.port, timeout=5); c.auto_open = 0; name = there.machine
    try:
        try: c.connect(); c.sock.settimeout(wait or ANSWER)
        except OSError: raise NotSent(f'{name} does not answer.')
        try: c.request(method, path, body, {'Authorization': f'Bearer {there.token}'}); r = c.getresponse(); got = r.read()
        except (TimeoutError, socket.timeout): raise StillReading(f'{name} did not answer in time.')   # two classes before Python 3.10
        except (OSError, http.client.HTTPException): raise LineLost(f'The connection to {name} was lost.')
        if not (r.getheader('Server') or '').startswith('Agentview'): raise NotSent(f'Another program answers for {name}.')
        if says_starting(r, got): raise NotSent(f'{name} is still starting.')
        if r.status in (404, 409, 501): raise NotSent(f'{name} runs another version of Agentview. Update it there.')
        if r.status != 200: raise NotSent(f'{name} does not accept the token.' if r.status == 403 else f'{name} did not accept this press.')
        try: return json.loads(gzip.decompress(got))
        except (OSError, EOFError, ValueError): raise LineLost(f'The answer of {name} could not be read.')
    finally: c.close()

class Remote(threading.Thread):
    """Follows one other machine. `changed` is called when there is something new to show."""
    def __init__(self, name, address, port, token, store, changed=lambda: None):
        super().__init__(daemon=True, name=f'agentview {name}')
        self.machine, self.address, self.port, self.token, self.store, self.changed = name, address, port, token, store, changed
        self.key = f'remote:{name}'; at = store.get(self.key) or {}
        if at.get('into') != store.id: at = dict(last_seen=at.get('last_seen'), into=store.id, store='', seq=0)   # our own store was emptied
        self.at = at; self.run_id, self.version = '', -1
        self.last = {sid: json.loads(b) for sid, b in store.rows('select sid, body from picture where machine=?', name)}
        self.listed = store.get(f'older:{name}') or []; self.asked = set()   # the old sessions there that are only listed, and those that this machine asked for
        self.behind = set()   # sessions that are read anew there and are not ready yet. Their last picture stays
        self.silent_until = 0; self.unread, self.unread_open = int(not self.last), 0   # how many sessions are still to come, like in Home. At the start nobody knows, so it is not said that there are none
        self.reach = ASKING if at['last_seen'] else NEVER_REACHED; self.problem = None; self.trouble = []; self.ended = threading.Event()

    def run(self):
        pause, misses = 1, 0
        while not self.ended.is_set():
            try:
                d = ask(self.address, self.port, self.token, store=self.at['store'], after=self.at['seq'], run=self.run_id, version=self.version)
                began = d['run'] != self.run_id; self.take(d); pause, misses = 1, 0
                if began and self.asked: ids, self.asked = self.asked, set(); self.read_older([f'{self.machine}.{i}' for i in ids])   # it started again, and knows nothing of what was asked before
                if not d['more']: self.ended.wait(.5)
                continue
            except Starting: pause = 1; misses = 0; self.waits(STARTING)
            except NotUsable as e: self.lost(str(e))
            except (TimeoutError, socket.timeout):   # it took the question, see ask(). A computer that is off does not even do that
                misses += 1
                if misses > 1 and self.at['last_seen']: pause = 1; self.waits(BUSY)
                elif misses > 1: self.lost(None)   # perhaps it never was an Agentview
            except (OSError, http.client.HTTPException, ValueError):   # one miss is normal: the program there starts again, or this machine slept
                misses += 1
                if misses > 1: self.lost(None)
            except Exception as e: traceback.print_exc(); self.lost(f'{type(e).__name__}: {e}'[:300])
            self.rest(pause); pause = min(LONGEST_PAUSE, pause * 2)
    def rest(self, seconds):
        """By the clock on the wall: after sleep and wake of this machine the pause is over at once."""
        until = time.time() + seconds
        for _ in range(seconds // 5 + 1):
            if time.time() >= until or self.ended.wait(min(5, max(0, until - time.time()))): return
    def stop(self): self.ended.set()
    def get(self, path, /, **q):
        """One question about a file or a record there. Returns JSON or bytes, None when it is not there."""
        if time.monotonic() < self.silent_until: raise ConnectionError(f'{self.machine} did not answer a moment ago')   # one page asks many questions, and must not wait for each of them
        c = http.client.HTTPConnection(self.address, self.port, timeout=4)
        try:
            try: c.connect(); c.sock.settimeout(20); c.request('POST', path, json.dumps(dict(q, format=FORMAT)).encode('utf-8', 'replace'), {'Authorization': f'Bearer {self.token}'}); r = c.getresponse(); body = r.read()
            except OSError: self.silent_until = time.monotonic() + 10; raise
            if r.status != 200: return None
            body = gzip.decompress(body); return json.loads(body) if r.getheader('Content-Type') == 'application/json' else body
        finally: c.close()

    def lost(self, problem):
        news = (self.reach, self.problem, self.unread); self.reach = OFF if self.at['last_seen'] else NEVER_REACHED; self.problem = problem; self.unread = self.unread_open = 0
        if news != (self.reach, self.problem, self.unread): self.changed()

    def waits(self, reach):
        """Its program runs, but gives no picture now. The last one stays, and it is asked again soon."""
        news = (self.reach, self.problem, self.unread); self.reach = reach; self.problem = None; self.unread = self.unread_open = 0
        if news != (self.reach, self.problem, self.unread): self.changed()

    def take(self, d):
        """Events first, then the place reached. When it breaks in between, the same events come again, which changes nothing."""
        with self.store.lock:   # held until the end, so that no other thread takes our events into a write of its own that fails
            if self.ended.is_set(): return   # the owner removed this machine in the meantime
            self.store.flush()   # what could not be written the last time goes first. When that is still so, nothing more is taken
            forgot = self.store.get(f'forgot:{self.machine}') or {}; new = {sid: t for sid, t in (d.get('left_out') or {}).items() if forgot.get(sid) != t}   # their folder is left out there, or a part of what they hold
            for sid, x in new.items(): (self.store.again if x['how'] == AGAIN else self.store.leave)(f'{self.machine}.{sid}'); self.last.pop(sid, None); self.store.rows('delete from picture where machine=? and sid=?', self.machine, sid)
            if new: self.store.set(f'forgot:{self.machine}', {**forgot, **new}); self.store.empty_log(); self.version = -1; self.reach, self.problem = HERE, d['problem']; self.changed(); return   # the next answer brings all that is still to be shown
            if any('changed' in p and p['id'] not in self.last for p in d.get('pictures') or []): self.version = -1; return   # we do not have the rest of it: the next answer brings all
            for sid, e in d['events']: self.store.put(f'{self.machine}.{sid}', e)
            self.store.flush()
            seq = d['seq']; named = False; behind = self.behind
            if d.get('works') is not None:
                d['pictures'] = [join(self.last.get(p['id']), p) for p in d['pictures']]
                for p in d['pictures']: self.shorten(p); self.store.gone.discard(f"{self.machine}.{p['id']}")
                if any(p['id'] not in self.last and p['tip'] and not self.store.event(f"{self.machine}.{p['id']}", '', 1) for p in d['pictures']): seq = 0   # an old session that was here before. Its events were deleted here since then, so all are copied again
                behind = self.last.keys() - set(d['works']) if d['unread'] else set()
                stay = set(d['works']) | behind | self.asked & {x['id'] for x in (self.listed if d.get('older') is None else d['older'])}   # when the program there starts again, it only lists an old session until we ask for it again. The owner can have it open
                last = {sid: p for sid, p in self.last.items() if sid in stay}; last.update((p['id'], p) for p in d['pictures'])
                for sid in self.last.keys() - last.keys(): self.store.rows('delete from picture where machine=? and sid=?', self.machine, sid)
                for p in d['pictures']: self.store.rows('insert or replace into picture values(?,?,?)', self.machine, p['id'], json.dumps(p, ensure_ascii=False))
                self.last = last
            if (older := d.get('older')) is not None and d.get('works') is None:   # it was read there and is on its way, so it is not in their list any more and not here either. Until it comes, it is still being read
                ids = {x['id'] for x in older}; older = older + [x for x in self.listed if x['id'] in self.asked and x['id'] not in ids and x['id'] not in self.last]
            if older is not None and older != self.listed: self.listed = older; self.store.set(f'older:{self.machine}', self.listed); named = True
            at = dict(into=self.store.id, store=d['store'], seq=seq, last_seen=int(time.time() * 1000)); self.store.set(self.key, at)
        unread = d['unread'] or int(d['more'] and not self.last); news = d['events'] or d.get('pictures') or named or behind != self.behind or self.reach != HERE or (self.problem, self.trouble) != (d['problem'], d['trouble']) or self.unread != unread
        self.behind = behind; self.at, self.run_id, self.version, self.reach, self.problem = at, d['run'], d['version'], HERE, d['problem']; self.trouble = d['trouble']; self.unread, self.unread_open = unread, d['unread_open']
        if news: self.changed()

    def shorten(self, p):
        """The file of a conversation was replaced there by a shorter one. What it does not hold any more goes here too."""
        old = self.last.get(p['id']); tips = lambda p: {'': p['tip'], **{h['id']: h['tip'] for h in p['helpers']}}
        if not old: return
        was = tips(old)
        for agent, tip in tips(p).items():
            if tip < was.get(agent, 0): self.store.forget(f"{self.machine}.{p['id']}", agent, tip)

    def pictures(self):
        """Like Home.pictures(). When the machine does not answer, work that was going on has the state MACHINE_UNREACHABLE, and all else stays as last seen."""
        out, last_seen = [], self.at['last_seen']
        for sid, p in self.last.items():
            reach = STARTING if self.reach == HERE and sid in self.behind else self.reach
            p = dict(p, id=f'{self.machine}.{sid}', session=sid, **{k: f'{self.machine}.{p[k]}' for k in ('started_by', 'continued') if p.get(k)}, machine=self.machine, local=False, reach=reach, seen=last_seen); d = p['decision']
            if reach != HERE and d['state'] in S.ACTIVE:
                p['decision'] = dict(state=S.MACHINE_UNREACHABLE, why=f'{self.machine} {WAITS.get(reach, "does not answer")}. This is the last known picture.', since=last_seen, need=None, before=d)
            out.append(p)
        return out
    def older(self): return [dict(x, id=f'{self.machine}.{x["id"]}', machine=self.machine) for x in self.listed]
    def read_older(self, ids):
        """Has old sessions read there. They arrive like all others, see take(). False when the machine cannot be asked now."""
        if self.reach != HERE: return False
        new = [i for i in (i[len(self.machine) + 1:] for i in ids) if i not in self.asked]
        try:
            if new: read_older(self, new); self.asked |= set(new)
        except (NotSent, LineLost): return False
        return True
    def status(self): return dict(name=self.machine, reach=self.reach, last_seen=self.at['last_seen'], problem=self.problem)

# -- the list of other machines --------------------------------------------

NAME = re.compile(r'[A-Za-z0-9][\w-]{0,39}', re.A)

def load_machines(path):
    """{name: {address, port, token}}. The file holds tokens, so only the owner may read it."""
    if not os.path.exists(path): return {}
    only_owner(path)
    with open(path) as f: return json.load(f)

def save_machines(path, machines):
    fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(machines, f, indent=1)
    os.replace(path + '.new', path)

def forget(store, name):
    """Removes everything that was copied from a machine."""
    with store.lock:
        store.flush(); store.rows('delete from picture where machine=?', name); store.rows('delete from kv where k in (?,?,?) or substr(k, 1, ?)=?', f'remote:{name}', f'older:{name}', f'forgot:{name}', len(name) + 7, f'floor:{name}.')
        store.rows('delete from past')   # they show this machine too
        for t in ('event', 'moment', 'noted', 'need', 'note'): store.rows(f'delete from {t} where substr(sid, 1, ?)=?', len(name) + 1, name + '.')

class Links:
    """Keeps `remotes` (the list that App reads) equal to the file, so that a new machine shows up without a restart.
    What was copied from a machine that is no longer in the file is deleted."""
    def __init__(self, path, store, remotes, changed): self.path, self.store, self.remotes, self.changed, self.seen, self.problem = path, store, remotes, changed, None, None
    def look(self):
        try: now = load_machines(self.path); self.problem = None
        except (OSError, ValueError) as e:
            if str(e) != self.problem: self.problem = str(e); print(f'Other machines are not read: {e}', file=sys.stderr, flush=True)
            return
        if now == self.seen: return
        for r in list(self.remotes):
            if now.get(r.machine) != (self.seen or {}).get(r.machine): r.stop(); self.remotes.remove(r)
        for name, m in now.items():
            if m != (self.seen or {}).get(name): r = Remote(name, m['address'], m['port'], m['token'], self.store, self.changed); self.remotes.append(r); r.start()
        for k, in self.store.rows("select k from kv where k like 'remote:%'"):
            if k[7:] not in now: forget(self.store, k[7:])
        self.seen = now; self.changed()
