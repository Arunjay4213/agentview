"""Starting, continuing and stopping sessions, here and on a linked computer. The stand-in from test_deliver.py takes the place of `claude`,
in a tmux server of its own. No model is called."""
import json, os, pty, shutil, signal, socket, subprocess, sys, tempfile, threading, time, uuid
from types import SimpleNamespace
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..'), HERE]
import test_deliver
TOKEN = 'made-up-token-for-this-test-only'

def claude(root, *args):
    trick = open(root + '/trick').read()
    with open(root + '/started', 'a') as f: f.write(json.dumps(dict(args=args, cwd=os.getcwd())) + '\n')
    if trick == 'dies': print('No conversation found'); sys.exit(3)
    if trick == 'trust':   # it goes on after Enter, as with the folder that is trusted
        print('Trust this folder?\n\n\u276f Yes, I trust this folder\n\nenter to confirm', flush=True); input()
    if trick == 'asks': print('Do you trust this folder?', flush=True); time.sleep(60)
    if trick == 'slow': time.sleep(5)
    if trick == 'deaf': signal.signal(signal.SIGTERM, signal.SIG_IGN)
    test_deliver.stand_in(root, args[1] if args else str(uuid.uuid4()), trick if trick in ('QUESTION', 'PERMISSION') else 'IDLE', '')

def main():
    from agentview import deliver as D, manage as M, remote as L
    from agentview.app import App
    from agentview.sources import Home
    from agentview.store import Store
    t0 = time.time(); D.PROOF_SECONDS = 2; D.SCREEN_SECONDS = 2; M.START_SECONDS = 3; M.END_SECONDS = 1.5; M.SERVER = f'agentview-auto{os.getpid()}m'
    short_tmp = lambda x: dict(x, command=x['command'].replace('/private/tmp/', '/tmp/'))   # on macOS both are the same folder
    root = os.path.realpath(tempfile.mkdtemp()); work_in = root + '/my work $(x) C#Samples #(touch ran-by-name) #[b]'; os.makedirs(work_in); os.makedirs(root + '/bin'); os.makedirs(root + '/sessions'); bad = []; windows = []
    with open(root + '/bin/claude', 'w') as f: f.write(f'#!/bin/sh\nexec {sys.executable} {os.path.abspath(__file__)} claude {root} "$@"\n')
    os.chmod(root + '/bin/claude', 0o755); os.environ['PATH'] = root + '/bin:' + os.environ['PATH']
    store = Store(); app = App(home=Home(root, store), store=store, opener=False)
    def want(name, got, right=True):
        if got != right: bad.append(f'{name}: {got}, should be {right}')
    def trick(t=''):
        with open(root + '/trick', 'w') as f: f.write(t)
    def started(): return [json.loads(l) for l in open(root + '/started')]
    def look(sid, a=app):
        for p in windows: p.poll()   # until then an ended program still counts as running in sources.py
        for w in a.home.works.values(): w.next_read = min(w.next_read or 0, 1)
        a.tick(); return next(w for w in a.works if w['id'] == sid)
    def go(do, a=app, **b):
        b.setdefault('id', uuid.uuid4().hex); r = do(a, b); until = time.time() + 12
        while time.time() < until and (r['state'] in (D.SENDING, M.STARTING) or (r.get('message') or {}).get('state') == D.SENDING): time.sleep(.05); r = M.status(a, b['id'])
        return r
    def text_of(sid): return [json.loads(l)['message']['content'] for l in open(f'{root}/projects/p/{sid}.jsonl') if '"human"' in l]
    def window(sid):
        """An ordinary terminal window without tmux."""
        master, slave = pty.openpty(); env = {k: v for k, v in os.environ.items() if not k.startswith('TMUX')}; before = set(os.listdir(root + '/sessions'))
        p = subprocess.Popen(['claude', '--resume', sid], cwd=work_in, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True); windows.append(p); os.close(slave)
        for _ in range(100):
            if any(f.endswith('.json') for f in set(os.listdir(root + '/sessions')) - before): break
            time.sleep(.05)
        w = look(sid); return p, w, dict(work=sid, pid=w['pid'], procStart=w['proc'])
    def end(w):
        os.kill(w['pid'], 9); time.sleep(.3)
    try:
        # -- a new session
        trick(); want('folder that no work names', go(M.start, folder=work_in)['state'], M.REFUSED); want('nothing was started', os.path.exists(root + '/started'), False)
        app.works = [dict(id='x', folder=work_in, local=True)]; want('almost the same folder', go(M.start, folder=work_in + '/.')['state'], M.REFUSED)
        r = go(M.start, id='same-press', folder=work_in, text='!first\ntext'); sid = r['work']; want('start', (r['state'], r['message'], r['why']), (M.RUNNING, dict(state=D.DELIVERED, why='The agent has it.'), 'A new session runs in tmux.'))
        want('arguments and folder', started(), [dict(args=[], cwd=work_in)]); want('its command', r['open']['command'].endswith('attach -t my-work-x-C-Samples-touch-ran-by-name-b')); want('first text', text_of(sid)[-1], 'Message: !first\ntext')
        want('double press', (go(M.start, id='same-press', folder=work_in)['work'], len(started())), (sid, 1))
        time.sleep(3.2); w = look(sid); b = dict(work=sid, pid=w['pid'], procStart=w['proc']); y = M.ways(w)   # state.py waits 3 seconds before it says idle
        want('ways in tmux', (y['way'], y['stop']['can'], y['carry_on']['can'], short_tmp(y['open'])), (D.TMUX, False, False, short_tmp(r['open'])))
        want('carry on in tmux', go(M.carry_on, **b)['state'], M.REFUSED); want('stop at rest', go(M.stop_turn, **b)['state'], D.REFUSED)
        # -- stop its turn
        go(M.send, kind=D.MESSAGE, text='work long', **b); want('can be stopped', M.ways(look(sid))['stop']['can']); want('stop', go(M.stop_turn, **b)['why'], 'Its turn was stopped.')
        try: M.send(app, dict(b, id=uuid.uuid4().hex, kind=D.STOP)); want('stop has its own door', False)
        except ValueError: pass
        # -- closed, then continued
        end(w); w = look(sid); y = M.ways(w); want('ways of a closed one', (y['way'], y['carry_on']['can'], y['open']['command']), (D.COPY_ONLY, True, f"cd '{work_in}' && claude --resume {sid}"))
        r = go(M.carry_on, work=sid, text='go on'); want('carry on', (r['state'], r['work'], r['message']['state'], started()[-1]['args'], text_of(sid)[-1]), (M.RUNNING, sid, D.DELIVERED, ['--resume', sid], 'go on')); end(look(sid))
        trick('dies'); r = go(M.carry_on, work=sid); want('resume fails', (r['state'], 'No conversation found' in r['why'], 'still in its file' in r['why'], r['open']), (M.FAILED, True, True, None))
        trick('asks'); r = go(M.start, folder=work_in, text='hi'); want('asks first', (r['state'], 'Do you trust this folder?' in r['why'], 'Then your text is sent' in r['why']), (M.ASKS_FIRST, True, True))
        # the owner writes the folder, answers in the window on the page, and then the first text goes out
        from agentview import window as W
        new = root + '/a new one'; os.makedirs(new); want('a folder that no session knows', go(M.start, folder=new, text='hi')['state'], M.REFUSED); want('a folder that is not there', go(M.start, folder=new + 'x', typed=True, text='hi')['state'], M.REFUSED); want('a folder without its beginning', go(M.start, folder='a new one', typed=True, text='hi')['state'], M.REFUSED)
        def trusted(pause=0):
            trick('trust'); r = go(M.start, folder=new, typed=True, text='hello there'); seen = W.look(app, dict(start=r['id'])); M._held[r['id']] = (*M._held[r['id']][:2], time.time() - pause); W.press(app, dict(id=uuid.uuid4().hex, start=r['id'], keys=[dict(k='Enter')], mark=seen['mark'])); until = time.time() + 12
            while time.time() < until and (r['state'] == M.ASKS_FIRST or (r.get('message') or {}).get('state') == D.SENDING): time.sleep(.05); r = M.status(app, r['id'])
            return r, [''.join(t for t, _ in l) for l in seen['lines']]
        of, seen = trusted(); want('the question in its window', 'I trust this folder' in ''.join(seen)); want('the first text goes out after the answer', (of['state'], (of['message'] or {}).get('state')), (M.RUNNING, D.DELIVERED))
        of, _ = trusted(pause=99); want('not when nobody looked for long', (of['state'], of['message'], 'not sent' in of['why']), (M.RUNNING, None, True)); trick('asks')
        subprocess.run(['tmux', '-L', M.SERVER, 'kill-server']); time.sleep(.3); want('closed before it began', M.status(app, r['id'])['state'], M.FAILED)
        threading.Timer(1, lambda: subprocess.run(['tmux', '-L', M.SERVER, 'kill-server'])).start(); r = go(M.carry_on, work=sid); want('tmux ends', (r['state'], 'still in its file' in r['why'], r['open']), (M.FAILED, True, None))
        # -- from an ordinary window
        trick(); p, w, b = window(sid); y = M.ways(w); want('ordinary window', (y['way'], y['carry_on']['can'], y['open']), (D.COPY_ONLY, True, None))
        want('other process', go(M.carry_on, **dict(b, procStart='1'))['state'], M.REFUSED); want('without its number', go(M.carry_on, work=sid)['state'], M.REFUSED)
        w['commands'] = [dict(state='RUNNING')]; r = go(M.carry_on, **b); want('a command runs', (r['state'], '1 command' in r['why'], p.poll()), (M.REFUSED, True, None))
        r = go(M.carry_on, even_if_running=True, **b); want('even if it runs', (r['state'], p.wait(2)), (M.RUNNING, -signal.SIGTERM)); end(look(sid))
        trick('QUESTION'); p, w, b = window(sid); trick(); r = go(M.carry_on, answer=dict(n=w['open'][0]['n'], answers=[dict(options=[2], text='soon')]), text='thanks', **b)
        want('question in words', (r['state'], text_of(sid)[-1]), (M.RUNNING, 'This session was started again while a question of yours was open.\nYou asked: Which size?\nMy answer: Large, soon\n\nthanks')); end(look(sid))
        trick('PERMISSION'); p, w, b = window(sid); trick(); n = w['open'][-1]['n']; r = go(M.carry_on, answer=dict(n=n, allow=False), **b); want('permission in words', (r['state'], text_of(sid)[-1].split('\n')[1:]), (M.RUNNING, ['touch a && echo b', 'My answer: no, do not do it.'])); end(look(sid))
        trick('deaf'); p, w, b = window(sid); n = len(started()); r = go(M.carry_on, **b); want('does not end', (r['state'], 'nothing was forced' in r['why'], p.poll(), len(started())), (M.FAILED, True, None, n)); p.kill(); p.wait(); trick()

        # -- on a linked computer, over a line that can break
        far = Store(); c = L.Collector(Home(root, far)); server = L.CollectServer('127.0.0.1', 0, TOKEN, c); port = server.server_address[1]; threading.Thread(target=server.serve_forever, args=(.05,), daemon=True).start()
        line = socket.create_server(('127.0.0.1', 0)); breaks = ['']; posts = []
        def pass_on(s):
            with s:
                q = b''
                while b'\r\n\r\n' not in q or q[:4] == b'POST' and not q.endswith(b'}}'): q += s.recv(65536)
                if q[:4] == b'POST':
                    posts.append(q)
                    if breaks[0] == 'before': return
                a = through(q)
                if q[:4] != b'POST' or breaks[0] != 'after': s.sendall(a)
        def through(q):
            with socket.create_connection(('127.0.0.1', port)) as up:
                up.sendall(q); a = b''
                while x := up.recv(65536): a += x
                return a
        def listen():
            while True:
                try: threading.Thread(target=pass_on, args=(line.accept()[0],), daemon=True).start()
                except OSError: return
        threading.Thread(target=listen, daemon=True).start()
        box = SimpleNamespace(machine='box', address='127.0.0.1', port=line.getsockname()[1], token=TOKEN); near = Store(); me = App(home=Home(root + '/empty', near), store=near, opener=False); me.remotes = [box]
        def there():
            for x in c.home.works.values(): x.next_read = min(x.next_read or 0, 1)
            c.scan(); return dict(c.pictures[sid].p, id='box.' + sid, machine='box', local=False, reach=L.HERE)
        w = there(); y = M.ways(w); want('ways of a linked one', (y['carry_on']['can'], y['open']['where']), (True, 'box')); want('it is off', M.ways(dict(w, reach=L.OFF))['carry_on']['can'], False)
        r = go(M.carry_on, me, work='box.' + sid, text='from far'); want('carry on there', (r['state'], r['work'], r['open']['where'], r['message']['state'], text_of(sid)[-1]), (M.RUNNING, 'box.' + sid, 'box', D.DELIVERED, 'from far'))
        w = there(); b = dict(work='box.' + sid, pid=w['pid'], procStart=w['proc'], kind=D.MESSAGE)
        breaks[0] = 'after'; posts.clear(); r = go(M.send, me, text='pear', **b); want('the answer was lost', (r['state'], len(posts), text_of(sid).count('pear')), (D.DELIVERED, 1, 1))
        breaks[0] = 'before'; posts.clear(); r = go(M.send, me, text='apple', **b); want('it never arrived', (r['state'], len(posts)), (D.REFUSED, 1)); through(posts[0]); time.sleep(.5); want('a late copy does nothing', text_of(sid).count('apple'), 0); breaks[0] = ''
        want('a new folder there', go(M.start, me, machine='box', folder='/etc')['state'], M.REFUSED); r = go(M.start, me, machine='box', folder=work_in); want('start there', (r['state'], r['work'].startswith('box.'), r['open']['where']), (M.RUNNING, True, 'box'))
        go(M.send, me, **dict(b, text='work long')); want('stop there', go(M.stop_turn, me, **b)['why'], 'Its turn was stopped.'); want('nothing on its screen', M.on_screen(me, 'box.' + sid)['why'], 'It does not wait for an answer.')
        def raw(body, token=TOKEN): return int(through(f'POST /do HTTP/1.0\r\nAuthorization: Bearer {token}\r\nContent-Length: {len(body)}\r\n\r\n{body}'.encode()).split()[1])
        # commands, the window and its keys, and a picture work there too
        w = there(); me.works = [w]; of = dict(work='box.' + sid, pid=w['pid'], procStart=w['proc']); far.path = root + '/far/store.db'; os.makedirs(root + '/far')
        want('a command there', go(M.send, me, **of, kind=D.COMMAND, text='/effort high')['state'], D.DELIVERED); seen = M.at_window(me, 'window', of); want('its window', (seen['mark'], seen['session']), ('INPUT', 'box.' + sid))
        after = M.at_window(me, 'keys', dict(of, id=uuid.uuid4().hex, keys=[dict(t='by hand')], mark=seen['mark'])); want('letters there', any('by hand' in ''.join(t for t, _ in l) for l in after['lines'])); M.at_window(me, 'keys', dict(of, id=uuid.uuid4().hex, keys=[dict(k='C-u')], mark=after['mark']))
        name = M.at_window(me, 'picture', dict(work='box.' + sid, data='iVBORw0KGgo='))['picture']; want('a picture is kept there', os.path.isfile(f'{root}/far/pictures/{name}'))
        try: M.at_window(me, 'picture', dict(work='box.' + sid, data='bm8=')); want('what is no picture there', 'kept', 'refused')
        except ValueError: pass
        ok = dict(format=L.FORMAT, action='on_screen', body=dict(work=sid)); want('what else can be asked', [raw(json.dumps(x)) for x in (ok, dict(ok, action='status_'), dict(ok, action='__class__'), dict(ok, body=[]), dict(ok, format='old'))] + [raw('{'), raw(json.dumps(ok), 'wrong')], [200, 400, 400, 400, 409, 400, 403])
        asked = c.asked; there(); want('a look there is no activity', c.asked, asked)
        server.shutdown(); server.server_close()
        try: line.shutdown(socket.SHUT_RDWR)
        except OSError: pass   # macOS: the other end is gone already
        line.close(); want('nobody could look at its screen', M.on_screen(me, 'box.' + sid).get('state'), 'NO_ANSWER'); r = go(M.send, me, text='x', **b); want('the computer is off', (r['state'], r['why']), (D.REFUSED, 'box does not answer.'))
    except Exception as e: import traceback; traceback.print_exc(); bad.append(repr(e))
    finally:
        s = subprocess.run(['tmux', '-L', M.SERVER, 'display-message', '-p', '#{socket_path}'], capture_output=True, text=True).stdout.strip() or os.path.join(D.tmux_folder(), M.SERVER); subprocess.run(['tmux', '-L', M.SERVER, 'kill-server'], capture_output=True)
        for p in windows:
            if p.poll() is None: p.kill()
        if os.path.exists(s): os.remove(s)
        shutil.rmtree(root, ignore_errors=True)
    print(f'manage ({time.time() - t0:.0f} s):', 'all right' if not bad else '\n  '.join(['', *bad])); sys.exit(bool(bad))

if __name__ == '__main__': claude(*sys.argv[2:]) if sys.argv[1:2] == ['claude'] else main()
