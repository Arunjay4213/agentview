"""The window of a session on the page, and the keys of the owner in it, with a small program that shows one screen after the other. Nothing may be pressed in a dialog that the owner has not seen."""
import json, os, subprocess, sys, tempfile, threading, time, uuid
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview.sources import Home, process_start
L = '─' * 60

def fake(root, sid, file):
    """Enter, a digit and Shift+Tab lead to the next screen. Each key is written down with the screen on which it landed."""
    import tty
    screens = json.load(open(file)); i = 0; log = f'{root}/projects/p/{sid}.jsonl'; os.makedirs(os.path.dirname(log), exist_ok=True); os.makedirs(root + '/sessions', exist_ok=True)
    def rec(type, **k):
        with open(log, 'a') as f: f.write(json.dumps(dict(type=type, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), entrypoint='cli', version='0', cwd=os.getcwd(), **k)) + '\n')
    def show():
        sys.stdout.write('\x1b[2J\x1b[H' + screens[i]['text'].replace('\n', '\r\n')); sys.stdout.flush(); at = f'{root}/sessions/{os.getpid()}'
        with open(at + '.new', 'w') as f: json.dump(dict(pid=os.getpid(), procStart=process_start(os.getpid()), sessionId=sid, status=screens[i].get('status', 'waiting'), statusUpdatedAt=int(time.time() * 1000), startedAt=0, entrypoint='cli', cwd=os.getcwd(), tmux='s:@0.' + os.environ['TMUX_PANE']), f)
        os.rename(at + '.new', at + '.json')
    rec('user', message=dict(content='Do it'), origin=dict(kind='human')); rec('assistant', message=dict(content=[dict(type='text', text='Hello')], stop_reason='end_turn')); tty.setraw(0); sys.stdout.write('\x1b[?2004h'); show()
    while True:
        k = os.read(0, 65536).decode()
        with open(f'{root}/keys-{sid}', 'a') as f: f.write(json.dumps([screens[i]['name'], k]) + '\n')
        if i + 1 < len(screens) and (k[-1] in '\r123' or k == '\x1b[Z' or screens[i].get('any')): i += 1; show()

def main():
    from agentview import deliver as D, window as W
    from agentview.app import App
    from agentview.store import Store
    folder, server, bad, store = tempfile.mkdtemp(), f'agentview-auto{os.getpid()}w', [], Store(); app = App(home=Home(folder, store), store=store, opener=False); os.makedirs(folder + '/sessions'); D.PROOF_SECONDS = 1.5; D.SCREEN_SECONDS = 1
    env = {k: v for k, v in os.environ.items() if not k.startswith(('TMUX', 'CLAUDE'))}
    def tm(*a): return subprocess.run(['tmux', '-L', server, '-f', '/dev/null', *a], capture_output=True, text=True, env=env).stdout.strip()
    def want(name, got, right=True):
        if got != right: bad.append(f'{name}: {got}, should be {right}')
    def start(*screens, wide=120):
        sid = str(uuid.uuid4()); file = f'{folder}/{sid}.screens'; before = set(os.listdir(folder + '/sessions'))
        with open(file, 'w') as f: json.dump(screens, f)
        tm('new-session', '-d', '-s', 's' + sid[:6], '-x', str(wide), '-y', '40', '-c', folder, sys.executable, os.path.abspath(__file__), 'fake', folder, sid, file); new = []; until = time.time() + 8
        while not new and time.time() < until: time.sleep(.05); new = [n for n in os.listdir(folder + '/sessions') if n.endswith('.json') and n not in before]
        time.sleep(.15); l = json.load(open(f'{folder}/sessions/{new[0]}')); app.tick(); return dict(work=sid, pid=l['pid'], procStart=l['procStart'])
    def press(b, keys, mark): r = W.press(app, dict(b, id=uuid.uuid4().hex, keys=keys, mark=mark)); time.sleep(.1); return r
    def keys(b):
        try: return [json.loads(l) for l in open(f'{folder}/keys-{b["work"]}')]
        except OSError: return []
    def shown(p): return [''.join(t for t, _ in l) for l in p['lines'] or []]
    def question(name, ask, a, b): return dict(name=name, text='\n'.join([L, ' ☐ ' + name, '', ask, '', '❯ 1. ' + a, '  2. ' + b, '  3. Type something.', L, '  4. Chat about this', '', 'Enter to select · Esc to cancel']))
    def request(name, *cmd, yes2='2. No', below=''): return dict(name=name, text='\n'.join([L, ' Bash command', '', *('   ' + c for c in cmd), '', ' Do you want to proceed?', ' ❯ 1. Yes', '   ' + yes2, '', ' Esc to cancel', below]))
    rests = dict(name='rests', status='idle', text='\n'.join(['● Hello', L, '❯ ', L, '  ? for shortcuts'])); end, enter = dict(rests, name='end'), [dict(k='Enter')]
    try:
        # the next question is another one, whatever it looks like
        for name, one, two in (('another question', question('Colour', 'Which colour for the button?', 'Blue', 'Green'), question('Delete', 'Delete the old shop?', 'Yes, delete it', 'No')), ('the same words again', request('first', 'make'), request('second', 'make'))):
            b = start(one, two, end); seen = W.look(app, b)['mark']; r = press(b, enter, seen); want(f'{name}: the first Enter', r.get('refused'), None); r = press(b, enter, seen); want(f'{name}: the second one is not pressed', (bool(r.get('refused')), len(keys(b))), (True, 1)); want(f'{name}: after a look it is', (press(b, enter, r['mark']).get('refused'), len(keys(b))), (None, 2))
        live = dict(pid=1, statusUpdatedAt=5); mark = lambda s, l=live: W.mark(D.Screen(s['text']), l)
        want('a line inside a command', mark(request('', 'echo a', '─' * 12, 'ls')) == mark(request('', 'rm -rf old', '─' * 12, 'ls')), False); block = 'Claude Code will automatically block this request in {}, to avoid holding up a session'; want('a countdown is no other dialog', mark(request('', 'make', below=block.format('1:23'))), mark(request('', 'make', below=block.format('0:09')))); want('but another process is one', mark(request('', 'make')) == mark(request('', 'make'), dict(live, pid=2)), False)
        menu = lambda row: dict(text='\n'.join([L, '  Select', *(f"  {'❯' if i == row else ' '} {i}. {w}" for i, w in enumerate(('Small', 'Large'), 1))])); want('the chosen row is no other dialog', mark(menu(1)), mark(menu(2))); typed = lambda w: W._dialog(mark(dict(text=question('', 'Which?', 'a', 'b')['text'].replace('Type something.', w)))); want('nor what is typed in it', typed('My own'), typed('My own words'))
        # every key that can change something needs the mark, also in the middle of many keys
        b = start(rests, request('edit', 'edit', yes2='2. Yes, allow all edits (shift+tab)'), end); tm('send-keys', '-t', 's' + b['work'][:6], 'Enter'); time.sleep(.3); want('no other key goes into a dialog that was not seen', [bool(press(b, [x], 'INPUT').get('refused')) for x in (dict(k='BTab'), dict(k='Tab'), dict(k='C-u'), dict(k='BSpace'), dict(t='1'))] + [len(keys(b))], [True] * 5 + [1])
        b = start(rests, request('removes', 'rm -rf build'), end); threading.Timer(.25, lambda: tm('send-keys', '-t', 's' + b['work'][:6], 'Enter')).start(); r = press(b, [dict(k='Right')] * 40 + enter, 'INPUT'); want('a dialog that opens in between', (bool(r.get('refused')), [k for k in keys(b) if k[0] == 'removes' and k[1] == '\r']), (True, []))
        # every letter arrives
        b = start(rests); [press(b, [dict(t=t)], 'INPUT') for t in ('echo a;', ';', 'x;;', 'rm b\\;', '-l', 'Enter')]; want('letters as they were typed', [k for _, k in keys(b)], ['echo a;', ';', 'x;;', 'rm b\\;', '-l', 'Enter'])
        # a secret that goes over several lines
        key = 'sk-ant-' + 'Ab3dEf6hIj9kLm2nOp5q' * 5; pem = ['-----BEGIN OPENSSH PRIVATE KEY-----', *['b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW'] * 3, '-----END OPENSSH PRIVATE KEY-----']; wide = '● This line is as wide as the window and goes on in the next one, and nothing in it is a secret, so it stays as it is now'
        b = start(dict(rests, text='\n'.join(['● Bash(env)', '  ⎿  ' + 'x ' * 35 + 'ANTHROPIC_API_KEY=' + key, 'Good.', *pem, wide, 'This too.', L, '❯ ', L])), wide=120); all_ = shown(W.look(app, b)); text = '\n'.join(all_); want('no part of a key', [p for p in ('Ef6hIj9k', 'b3Blbn', 'END OPENSSH') if p in text], []); want('and all the rest', [p for p in ('Bash(env)', 'Good.', 'so it stays as it is', 'This too.', '❯') if p not in text], [])
        for cut in (80, 88, 93, 96): line = 'export ANTHROPIC_API_KEY=' + key + key[7:]; b = start(dict(rests, text='\n'.join(['● x', *('     ' + line[i:i + cut - 5] for i in range(0, len(line), cut - 5)), '', 'Good.', L, '❯ ', L])), wide=100); text = '\n'.join(shown(W.look(app, b))); want(f'a key that is broken at {cut} of 100', ('Ef6hIj9k' in text, 'Good.' in text), (False, True))
        # the start of a key does not hide what waits below it
        half = ['  ⎿  -----BEGIN PRIVATE KEY-----', '     ' + pem[1], '     ' + pem[1][:20], '', '● Now I remove it.']; b = start(dict(rests, text='\n'.join(['● Bash(head -3 key.pem)', *half, request('', 'rm -rf build')['text']]), status='waiting')); text = '\n'.join(shown(W.look(app, b))); want('half a key above a request', ('b3Blbn' in text, [p for p in ('Now I remove it.', 'rm -rf build', 'Do you want to proceed?', '1. Yes') if p not in text]), (False, []))
        safe = lambda *ls: '\n'.join(W._safe(list(ls), 120)); want('words about a key', safe('● It looks for "-----BEGIN PRIVATE KEY-----" in each file.', '● All is well.', '❯ ').split('\n')[1:], ['● All is well.', '❯'])
        for name, ls in (('a key with numbers of lines', [f'  {i} {t}' for i, t in enumerate(pem, 1)]), ('a key with a head', [pem[0], 'Proc-Type: 4,ENCRYPTED', 'DEK-Info: AES-128-CBC,0011', '', *pem[1:]]), ('the end of a key', pem[2:]), ('two keys', [*pem, 'between', *pem])): t = safe(*ls, 'After it.'); want(name, ('b3Blbn' in t, 'After it.' in t, 'between' in t), (False, True, name == 'two keys'))
        # words for a plan, and a program that does not take Enter
        plan = lambda row3, on, steps=1: '\n'.join([L, ' Ready to code?', '╌' * 60, *(f' {i}. Move the files' for i in range(1, steps + 1)), '╌' * 60, ' Would you like to proceed?', (' ❯' if not on else '  ') + ' 1. Yes, and use auto mode', '   2. Yes, manually approve edits', (' ❯' if on else '  ') + ' 3. ' + row3]); change = 'Tell Claude what to change'
        real = D._live; D._live = lambda *a: dict(real(*a), statusUpdatedAt=1); real2 = D.live_of; D.live_of = lambda *a: dict(real2(*a), statusUpdatedAt=1)   # in Claude Code this time stays the same while one dialog is open
        for name, words, steps in (('the words stand there and were not taken', 'Keep the old files', 1), ('the same with a long plan and several lines', 'Keep the old files.\nWrite a test.\nThen ask me.', 50)):
          b = start(dict(name='plan', text=plan(change, 0, steps)), dict(name='row 3', text=plan(change, 1, steps), any=True), dict(name='words', text=plan(words.replace('\n', '\n      '), 1, steps)))
          s = D.on_screen(app, b['work']); i = uuid.uuid4().hex; r = D.send(app, dict(b, id=i, kind=D.CHOICE, choice=3, mark=s['mark'], text=words)); until = time.time() + 8
          while r['state'] == D.SENDING and time.time() < until: time.sleep(.05); r = D.status(app, i)
          want(name, r['state'] in (D.FAILED, D.UNKNOWN), True)
        D._live, D.live_of = real, real2
        # a command that is a prompt begins a turn, and one that only sets something does not
        for words, begins in (('<command-message>ship</command-message>\n<command-name>/ship</command-name>\n<command-args>it</command-args>', True), ('<command-name>/model</command-name>\n<command-message>model</command-message>', False)):
            sid = str(uuid.uuid4()); at = lambda ago: time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago)); rows = [dict(type='user', timestamp=at(300), message=dict(content='Build it'), origin=dict(kind='human')), dict(type='system', timestamp=at(200), subtype='turn_duration', durationMs=100_000), dict(type='user', timestamp=at(60), isMeta=True, message=dict(content=words))]
            with open(f'{folder}/projects/p/{sid}.jsonl', 'w') as f: f.writelines(json.dumps(dict(r, entrypoint='cli', version='0', cwd=folder, sessionId=sid)) + '\n' for r in rows)
            app.tick(); w = next(w for w in app.works if w['id'] == sid); want(f'a turn from {words[:18]}', time.time() - w['turn'] / 1000 < 100, begins)
    finally: tm('kill-server'); subprocess.run(['rm', '-rf', folder])
    print('window:', 'all right' if not bad else '\n  '.join(['', *bad])); sys.exit(bool(bad))

if __name__ == '__main__': fake(*sys.argv[2:]) if sys.argv[1:2] == ['fake'] else main()
