"""The local web server: static files, one stream of updates, and a short fixed list of actions."""
import hashlib
import json
import mimetypes
import os
import re
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
from urllib.parse import parse_qs, unquote, urlsplit

from .store import NotThere, reason_of

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'page')
FILES = {'/' + os.path.relpath(os.path.join(d, f), PAGE).replace(os.sep, '/') for d, _, fs in os.walk(PAGE) for f in fs}   # only these names can be asked for
def _version():
    """The page as it was when this program started. A page that is open and has another one is from before an update."""
    all_ = hashlib.sha256()
    for name in sorted(FILES):
        with open(PAGE + name, 'rb') as f: all_.update(name.encode() + hashlib.sha256(f.read()).digest())
    return all_.hexdigest()[:16]
VERSION = _version()

def owner_of(client, server):
    """The user whose program made this connection. On a computer with several users 127.0.0.1 is open to all of them.
    None where the system does not tell (macOS). Root is let in: in WSL the Windows browser arrives through a program of root."""
    a, b = (f'{int.from_bytes(socket.inet_aton(p[0]), sys.byteorder):08X}:{p[1]:04X}' for p in (client, server))   # every address from 127.0.0.1 to 127.255.255.254 is this computer
    for name, before in (('tcp', ''), ('tcp6', f"{0:016X}{int.from_bytes(bytes(2) + bytes([255] * 2), sys.byteorder):08X}")):   # an IPv6 socket can come here too, and only stands in the second list
        try:
            with open('/proc/net/' + name) as f:
                next(f)
                for l in f:
                    x = l.split()
                    if x[1] == before + a and x[2] == before + b: return int(x[7])
        except (OSError, ValueError, IndexError, StopIteration): pass
    return None

STILL_STARTING = {'error': 'STARTING', 'why': 'Agentview is still starting. Try again in a moment.'}

class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, port, app, actions):
        super().__init__(('127.0.0.1', port), Handler)
        self.app, self.actions = app, actions; self.ready = threading.Event(); app and self.ready.set(); self.token = secrets.token_urlsafe(24)
        self.port = self.server_address[1]; self.hosts = {f'127.0.0.1:{self.port}', f'localhost:{self.port}'}
    def begin(self, app, actions):
        """Until this is called with the app, it has only the page itself and says that Agentview is starting."""
        self.app, self.actions = app, actions; self.ready.set()
    def verify_request(self, request, client):
        """Another user of this computer gets no thread and no open file, however many connections they make."""
        if self.lets_in(client): return True
        try: request.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n{"error": "NOT_ALLOWED", "why": "This page belongs to another user of this computer."}')
        except OSError: pass
        return False
    def lets_in(self, client): return owner_of(client, self.server_address) in (None, 0, os.getuid())
    def handle_error(self, request, client):   # a closed browser tab is no error, everything else must be seen
        import sys, traceback
        if not isinstance(sys.exc_info()[1], ConnectionError): traceback.print_exc()

MOST = {'/do/picture': 12_000_000}   # bytes in one press. A picture is a third longer as text
class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'; server_version = 'Agentview'; sys_version = ''; timeout = 30   # a silent connection does not stay
    def log_message(self, *a): pass
    def send(self, code, body, kind='application/json', **headers):
        body = body if isinstance(body, bytes) else body.encode('utf-8', 'replace')
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff'); self.send_header('Referrer-Policy', 'no-referrer'); headers.setdefault('Cross_Origin_Resource_Policy', 'same-origin')
        for k, v in headers.items(): self.send_header(k.replace('_', '-'), v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def json(self, d, code=200): self.send(code, json.dumps(d, ensure_ascii=False))

    def allowed(self, action=False):
        """Another website open in the browser can send requests to this port. Its Host or Origin is different, and it cannot know the token."""
        origin = self.headers.get('Origin'); site = self.headers.get('Sec-Fetch-Site')
        ok = self.headers.get('Host') in self.server.hosts and (origin is None or origin in {f'http://{h}' for h in self.server.hosts}) and site in (None, 'same-origin', 'none')
        if ok and action: ok = origin is not None and secrets.compare_digest(self.headers.get('X-Agentview-Token') or '', self.server.token) and (self.headers.get('Content-Type') or '').startswith('application/json')
        if not ok: self.close_connection = True; self.json({'error': 'NOT_ALLOWED'}, 403)
        return ok

    def do_GET(self):
        u = urlsplit(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.server.ready.is_set() and not (u.path in ('/', '/live', '/status') or u.path.startswith('/work/') or u.path in FILES): return self.allowed() and self.json(STILL_STARTING, 503)
        if (m := re.fullmatch(r'/made/([0-9a-f]{24})/(.*)', u.path)): return self.made(m[1], unquote(m[2]))
        if not self.allowed(): return
        if u.path == '/file': return self.picture(q)
        if u.path == '/shot': return self.shot(q)
        if u.path == '/page': return self.frame(q)
        if u.path == '/' or re.fullmatch(r'/work/[\w.-]+(/[\w.-]+)?', u.path): return self.page()
        if u.path == '/live': return self.live()
        read = self.server.actions['read'].get(u.path)
        if read:
            try: return self.json(read(q))
            except NotThere: return self.json({'error': 'NOT_FOUND'}, 404)
            except Exception as e:
                if isinstance(e, ConnectionError): raise
                import traceback; traceback.print_exc(); return self.json({'error': 'FAILED', 'why': type(e).__name__}, 500)   # the page says it and offers to try again
        if u.path in FILES and not u.path.endswith('.html'):
            with open(PAGE + u.path, 'rb') as f: return self.send(200, f.read(), mimetypes.guess_type(u.path)[0] or 'application/octet-stream')
        self.json({'error': 'NOT_FOUND'}, 404)
    do_HEAD = do_GET

    def page(self):
        with open(PAGE + '/index.html') as f: html = f.read()
        self.send(200, html.replace('{{token}}', self.server.token).replace('{{version}}', VERSION), 'text/html; charset=utf-8',
                  Content_Security_Policy="default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    def picture(self, q):
        t = self.server.app.things
        try: body, kind = t.picture(t.work_of(q['id']), q['path'])
        except (KeyError, OSError): return self.json({'error': 'NOT_FOUND'}, 404)
        if body is None: return self.json({'error': 'NOT_FOUND'}, 404)
        self.send(200, body, kind, Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox")

    def shot(self, q):
        """A picture that a record holds. The browser names the session, the agent and the number of the step, and never a path."""
        try: body, kind = self.server.app.shot(q)
        except (KeyError, ValueError, TypeError, OSError): return self.json({'error': 'NOT_FOUND'}, 404)
        self.send(200, body, kind, Content_Security_Policy="default-src 'none'; sandbox")

    # A page that an agent made runs in a frame with an origin of its own (sandbox). It cannot reach this page, its token or
    # its actions, and it has no network. It can only show the files next to it that it names itself: pictures, styles, fonts and
    # programs. Its programs cannot read any of them, so that nothing of them can go away with a trick that the browser does not know.
    def frame(self, q):
        t = self.server.app.things
        try: k = t.page(t.work_of(q['id']), q['path'])
        except KeyError: return self.json({'error': 'NOT_FOUND'}, 404)
        name = escape(q['path'].rsplit('/', 1)[-1]); nonce = secrets.token_urlsafe(12)
        self.send(200, f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{name}</title><link rel="stylesheet" href="/style.css">
<style>body {{ display: flex; flex-direction: column; height: 100vh; }} iframe {{ flex: 1; border: 0; width: 100%; }} .strip {{ display: flex; flex-wrap: wrap; gap: 4px 18px; align-items: baseline; padding: 7px 20px; border-bottom: 1px solid var(--line); }} .strip span:nth-child(2) {{ flex: 1 1 240px; }}</style></head>
<body><div class="strip"><span class="strong">{name}</span><span class="fact">Made by an agent. It cannot reach Agentview or read other files, and its way to the internet is closed as far as the browser allows.</span><span id="out" role="status"></span></div>
<script nonce="{nonce}">addEventListener('message', e => {{ const w = e.data && e.data.agentviewWanted, u = e.data && e.data.agentviewLink; if (typeof w === 'string') document.getElementById('out').textContent = 'It wanted to read ' + w.slice(0, 80) + ', which is not allowed here. So a part of it can be missing.'; if (typeof u !== 'string' || !/^https?:[/][/]/.test(u)) return; const a = document.createElement('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = 'Open ' + u.slice(0, 80); document.getElementById('out').replaceChildren(a); }});</script>
<iframe src="/made/{k}/" sandbox="allow-scripts allow-modals allow-forms" title="{name}"></iframe></body></html>""",
                  'text/html; charset=utf-8', Content_Security_Policy=f"default-src 'none'; frame-src http://{self.headers.get('Host')}/made/; style-src 'self' 'unsafe-inline'; font-src 'self'; script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    def made(self, key, rel):
        """Asked by the frame, whose origin is nothing. The long random key in the address is what lets it in."""
        here = f"http://{self.headers.get('Host')}/made/{key}/"
        if self.headers.get('Host') not in self.server.hosts: self.close_connection = True; return self.json({'error': 'NOT_ALLOWED'}, 403)
        try: body, kind = self.server.app.things.part(key, rel)
        except (KeyError, OSError): return self.json({'error': 'NOT_FOUND'}, 404)
        open_ = dict(Access_Control_Allow_Origin='*') if kind.startswith('font/') or kind == 'text/javascript' else {}   # a browser loads fonts and modules only with this
        self.send(200, body, kind + ('; charset=utf-8' if kind.startswith('text/') else ''), Cross_Origin_Resource_Policy='cross-origin', X_DNS_Prefetch_Control='off', **open_,
                  Content_Security_Policy="sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:" if kind != 'text/html' else f"sandbox allow-scripts allow-modals allow-forms; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob: data: {here}; worker-src blob:; style-src 'unsafe-inline' data: {here}; img-src data: blob: {here}; media-src data: blob: {here}; font-src data: {here}; connect-src data: blob:; frame-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")

    def live(self):
        """Sends the whole picture at once, then again each time it changes. A line every 10 seconds shows that the link is alive."""
        self.close_connection = True
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
        try:
            while not self.server.ready.is_set(): self.wfile.write(b'event: picture\ndata: {"starting": true}\n\n'); self.wfile.flush(); self.server.ready.wait(5)
        except OSError: return
        app = self.server.app; app.pages += 1; app.wake.set(); seen = -1
        try:
            while not app.stopping:
                with app.news:
                    if app.version == seen: app.news.wait(10)
                    fresh, seen, body = app.version != seen, app.version, app.body
                self.wfile.write((f'event: picture\ndata: {body}\n\n' if fresh else f'event: alive\ndata: {app.home.now()}\n\n').encode('utf-8', 'replace')); self.wfile.flush()
                if fresh: time.sleep(.4)   # many changes in one moment become one update
        except OSError: pass
        finally: app.pages -= 1; app.pages_left = time.time()

    def do_POST(self):
        if not self.allowed(action=True): return
        if not self.server.ready.is_set(): self.close_connection = True; return self.json(STILL_STARTING, 503)
        do = self.server.actions['do'].get(urlsplit(self.path).path); size = self.headers.get('Content-Length') or '0'
        if not do or not re.fullmatch('[0-9]{1,8}', size) or int(size) > MOST.get(do and urlsplit(self.path).path, 400_000): self.close_connection = True; return self.json({'error': 'NOT_FOUND'}, 404)
        sent = self.rfile.read(int(size))
        try: body = json.loads(sent or b'{}'); self.json(do(body if isinstance(body, dict) else {}) or {'ok': True})
        except (KeyError, ValueError) as e: self.json({'error': 'BAD_REQUEST', 'why': str(e)[:200]}, 400)
        except Exception as e:
            if isinstance(e, ConnectionError): raise
            import traceback; traceback.print_exc(); self.json({'error': 'FAILED', 'why': reason_of(e)}, 500)
