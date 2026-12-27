"""Delivering answers, tried on a small stand-in for Claude Code in tmux servers of its own. No model is called.
The stand-in draws the same dialogs, keeps the same live file and writes the same records."""
import json, os, re, shutil, subprocess, sys, tempfile, time, uuid
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview.sources import Home, process_start
Q = dict(question='Which size?', header='Size', multiSelect=False, options=[dict(label='Small', description='less'), dict(label='Large', description='more')])
LINE = '─' * 60

def stand_in(root, sid, what, trick):
    """what: QUESTION, PERMISSION or IDLE. trick: what goes wrong."""
    import termios, tty
    log = f'{root}/projects/p/{sid}.jsonl'; os.makedirs(os.path.dirname(log), exist_ok=True); os.makedirs(root + '/sessions', exist_ok=True)
    def record(type, **k):
        with open(log, 'a') as f: f.write(json.dumps(dict(type=type, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), entrypoint='cli', version='0', cwd=os.getcwd(), **k)) + '\n')
    def live(status):
        d = dict(pid=os.getpid(), procStart=process_start(os.getpid()), sessionId=sid, status=status, statusUpdatedAt=int(time.time() * 1000), startedAt=0, entrypoint='cli', cwd=os.getcwd(), **(dict(tmux='s:@0.' + os.environ['TMUX_PANE']) if 'TMUX_PANE' in os.environ else {}))
        if status == 'waiting': d['waitingFor'] = 'permission prompt' if what == 'PERMISSION' else 'input needed'
        with open(f'{root}/sessions/{os.getpid()}.tmp', 'w') as f: json.dump(d, f)
        os.rename(f'{root}/sessions/{os.getpid()}.tmp', f'{root}/sessions/{os.getpid()}.json')
    def draw(own=None):
        shown = 'Which color?' if trick == 'other question' else Q['question']; command = 'rm -r other' if trick == 'other command' else 'touch a && echo b'
        hint = '\x1b[2mTry "fix it"\x1b[0m' if typed == '' else '[Pasted text #1]' if len(typed) > 800 else typed   # as Claude Code shows a long one
        body = {'QUESTION': [LINE, ' ☐ Size', shown, '', ('❯' if own is None else ' ') + ' 1. Small', '     less', '  2. Large', '     more', ('  3. ' if own is None else '❯ 3. ') + (own or 'Type something.'), LINE, '  4. Chat about this', 'Enter to select · Esc to cancel'],
                'PERMISSION': [LINE, ' Bash command', '╌' * 60, ' │ ' + command, '╌' * 60, ' Do you want to proceed?', ' ❯ 1. Yes', '   2. Yes, and always allow it', '   3. No', ' Esc to cancel'],
                'IDLE': ['● Hello', LINE, ('! ' if trick == 'shell mode' else '❯ ') + hint, LINE, '  esc to interrupt' if busy else '  ? for shortcuts']}[what]
        sys.stdout.write('\x1b[2J\x1b[H' + '\r\n'.join(body)); sys.stdout.flush()
    typed = {'draft': 'half a thou', 'lined draft': 'Why this?\n' + '─' * 20 + '\nTotal 3'}.get(trick, ''); busy = False
    record('user', message=dict(content='Do it'), origin=dict(kind='human'))
    call = dict(type='tool_use', id='c1', name='AskUserQuestion', input=dict(questions=[Q])) if what == 'QUESTION' else dict(type='tool_use', id='c1', name='Bash', input=dict(command='touch a && echo b')) if what == 'PERMISSION' else dict(type='text', text='Hello. Shall I go on?')
    if trick != 'not recorded': record('assistant', message=dict(content=[call], stop_reason='end_turn' if what == 'IDLE' else 'tool_use'))
    old = termios.tcgetattr(0); tty.setraw(0); sys.stdout.write('\x1b[?2004h'); draw(); live('idle' if what == 'IDLE' else 'waiting'); own = None
    def answer(**k):
        sys.stdout.write('\x1b[2J\x1b[H'); sys.stdout.flush()
        if trick == 'not recorded': record('assistant', message=dict(content=[call], stop_reason='tool_use'))
        if trick == 'silent': time.sleep(2.5)
        record('user', message=dict(content=[dict(type='tool_result', tool_use_id='c1', content='x')]), **k); live('busy')
    while True:
        key = os.read(0, 65536).decode()
        while key.startswith('\x1b[200~') and not key.endswith('\x1b[201~'): key += os.read(0, 65536).decode()   # a long paste comes in parts
        m = re.match('\x1b\\[200~(.*?)\x1b\\[201~$', key, re.S)
        with open(f'{root}/keys-{sid}', 'a') as f: f.write(key + '|')
        if what == 'IDLE':
            if busy and key == '\x1b': record('user', message=dict(content=[dict(type='text', text='[Request interrupted by user]')])); busy = False; live('idle')
            elif m: typed += m[1].replace('\r', '\n')
            elif key == '\x15': typed = typed.rpartition('\n')[0]
            elif key == '\r':
                if trick.startswith('late'): text, typed = typed, ''; draw(); time.sleep(float(trick[4:])); typed = text   # it writes the message down some seconds later
                record('user', message=dict(content=typed.strip()), origin=dict(kind='human')); busy = 'work long' in typed; live('busy' if busy else 'idle'); typed = ''
                if not busy: record('assistant', message=dict(content=[dict(type='text', text='Done.')], stop_reason='end_turn'))
                if trick == 'asks next':   # three seconds after a message it has a question
                    draw(); time.sleep(3); what = 'QUESTION'; call = dict(type='tool_use', id='c1', name='AskUserQuestion', input=dict(questions=[Q])); record('assistant', message=dict(content=[call], stop_reason='tool_use')); live('waiting')
            draw()
        elif what == 'QUESTION':
            if key in '12': answer(toolUseResult=dict(answers={Q['question']: 'Small' if trick == 'other answer' else Q['options'][int(key) - 1]['label']}))
            elif key == '3': own = ''; draw(own)
            elif m: own = m[1].replace('\r', '\n'); draw(own.replace('\n', '\r\n     '))
            elif key == '\r': answer(toolUseResult=dict(answers={Q['question']: own}))
            if trick == 'asks next' and key in '12': time.sleep(.3); what = 'IDLE'; record('assistant', message=dict(content=[dict(type='text', text='Done.')], stop_reason='end_turn')); draw(); live('idle')   # and then it rests again
        elif key == '1': answer(permissionDecision=dict(source='user_temporary'))
        elif key == '3': answer(toolDenialKind='user-rejected')

def main():
    from agentview import deliver as D
    from agentview.app import App
    from agentview.store import Store
    D.PROOF_SECONDS = 1.5; D.SCREEN_SECONDS = 2
    folder = tempfile.mkdtemp(); bad = []; servers = [f'agentview-auto{os.getpid()}{x}' for x in 'ab']; store = Store(); app = App(home=Home(folder, store), store=store, opener=False)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('TMUX', 'CLAUDE'))}
    def tm(server, *a): return subprocess.run(['tmux', '-L', server, '-f', '/dev/null', *a], capture_output=True, text=True, env=env)
    def want(name, got, right):
        if got != right: bad.append(f'{name}: {got}, should be {right}')
    def start(what, trick='', server=servers[0], sid=None):
        sid = sid or str(uuid.uuid4()); before = set(os.listdir(folder + '/sessions')) if os.path.isdir(folder + '/sessions') else set()
        tm(server, 'new-session', '-d', '-s', 's' + uuid.uuid4().hex[:6], '-x', '90', '-y', '30', '-c', folder, sys.executable, os.path.abspath(__file__), 'stand-in', folder, sid, what, trick)
        for _ in range(100):
            new = [f for f in os.listdir(folder + '/sessions') if f.endswith('.json') and f not in before] if os.path.isdir(folder + '/sessions') else []
            if new: break
            time.sleep(.05)
        l = json.load(open(f'{folder}/sessions/{new[0]}')); app.tick(); w = next(w for w in app.works if w['id'] == sid)
        n = w['open'][0]['n'] if w['open'] else w['last_say']['n'] if w['last_say'] else None
        return dict(work=sid, pid=l['pid'], procStart=l['procStart'], n=n)
    def send(b, kind, **k):
        b = dict(dict(b, id=uuid.uuid4().hex, kind=kind), **k); r = D.send(app, b); until = time.time() + 12
        while r['state'] == D.SENDING and time.time() < until: time.sleep(.05); r = D.status(app, b['id'])
        return r
    def keys(b):
        try: return open(f'{folder}/keys-{b["work"]}', newline='').read()
        except OSError: return ''
    large, small = dict(answers=[dict(options=[2])]), dict(answers=[dict(options=[1])]); words = 'No $(date) `id`\n1. !x\x1b[201~\x03'
    try:
        b = start('QUESTION'); want('ways', D.ways(next(w for w in app.works if w['id'] == b['work']))['kinds'], [D.OPTION, D.TEXT])
        want('option', (send(b, D.OPTION, id='same-press', **large)['state'], keys(b)), (D.DELIVERED, '2|'))
        want('double press', (send(b, D.OPTION, id='same-press', **large)['state'], keys(b)), (D.DELIVERED, '2|'))
        want('answered already', (send(b, D.OPTION, **small)['state'], keys(b)), (D.REFUSED, '2|'))
        b = start('QUESTION'); want('own words', (send(b, D.TEXT, answers=[dict(text=words)])['state'], keys(b)), (D.DELIVERED, '3|\x1b[200~No $(date) `id`\n1. !x[201~\x1b[201~|\r|'))
        b = start('PERMISSION'); want('allow', (send(b, D.PERMISSION, allow=True)['state'], keys(b)), (D.DELIVERED, '1|'))
        b = start('PERMISSION'); want('deny', (send(b, D.PERMISSION, allow=False)['state'], keys(b)), (D.DELIVERED, '3|'))
        b = start('IDLE'); want('message', (send(b, D.MESSAGE, text='!rm x\nnow')['state'], keys(b)), (D.DELIVERED, '\x1b[200~Message: !rm x\nnow \x1b[201~|\r|'))
        want('answer to an old message', send(b, D.MESSAGE, text='yes')['state'], D.REFUSED)
        want('message without a question', send(b, D.MESSAGE, text='/clear', n=None)['state'], D.DELIVERED)
        for what, trick, kind, k in (('QUESTION', 'other question', D.OPTION, large), ('PERMISSION', 'other command', D.PERMISSION, dict(allow=True)), ('IDLE', 'draft', D.MESSAGE, dict(text='hi')), ('IDLE', 'shell mode', D.MESSAGE, dict(text='hi'))):
            b = start(what, trick); want(trick, (send(b, kind, **k)['state'], keys(b)), (D.REFUSED, ''))
        b = start('IDLE', 'draft'); held = send(b, D.MESSAGE, text='hi', n=None); want('the text in the way is shown', (held['state'], held['held']['text']), (D.REFUSED, 'half a thou')); want('the press was for another text', (send(b, D.MESSAGE, text='hi', n=None, replace='0' * 24)['state'], keys(b)), (D.REFUSED, ''))
        want('it goes away on a press for exactly this text', send(b, D.MESSAGE, text='hi', n=None, replace=held['held']['mark'])['state'], D.DELIVERED)
        lined = 'Why this?\n' + '─' * 20 + '\nTotal 3'; b = start('IDLE'); want('a message with a line of its own', (send(b, D.MESSAGE, text=lined, n=None)['state'], send(b, D.MESSAGE, text='and now', n=None)['state']), (D.DELIVERED, D.DELIVERED))
        b = start('IDLE', 'lined draft'); held = send(b, D.MESSAGE, text='hi', n=None); want('a line in the text that is in the way', (held['state'], D.norm((held.get('held') or {}).get('text') or '')), (D.REFUSED, D.norm(lined))); want('that text can go too', held.get('held') and send(b, D.MESSAGE, text='hi', n=None, replace=held['held']['mark'])['state'], D.DELIVERED)
        b = start('QUESTION'); want('another process', send(b, D.OPTION, pid=b['pid'] + 1, **large)['state'], D.REFUSED); want('another start time', send(b, D.OPTION, procStart='1', **large)['state'], D.REFUSED)
        want('option that is not offered', send(b, D.OPTION, answers=[dict(options=[3])])['state'], D.REFUSED); want('message while a question is open', send(b, D.MESSAGE, text='hi')['state'], D.REFUSED); want('nothing pressed', keys(b), '')
        pane = next(l.split()[0] for l in tm(servers[0], 'list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').stdout.split('\n') if l.endswith(f' {b["pid"]}'))
        tm(servers[0], 'copy-mode', '-t', pane); want('copy mode', (send(b, D.OPTION, **large)['state'], keys(b)), (D.REFUSED, '')); tm(servers[0], 'send-keys', '-t', pane, '-X', 'cancel')
        twin = start('QUESTION', sid=b['work'], server=servers[1]); want('two programs', (send(b, D.OPTION, **large)['state'], keys(b)), (D.REFUSED, ''))
        os.kill(twin['pid'], 9); os.kill(b['pid'], 9); time.sleep(.3); want('program gone', send(b, D.OPTION, **large)['state'], D.REFUSED)
        b = start('QUESTION', server=servers[1]); first = keys(b); want('a second tmux server', (send(b, D.OPTION, **large)['state'], first, keys(b)), (D.DELIVERED, '', '2|'))
        b = start('QUESTION', 'other answer'); want('records show another answer', send(b, D.OPTION, **large)['state'], D.FAILED)
        b = start('QUESTION', 'not recorded'); s = D.on_screen(app, b['work']); want('read from the window', (s['text'], [o['label'] for o in s['questions'][0]['options']]), ('Which size?', ['Small', 'Large']))
        want('wrong mark', send(b, D.OPTION, n=None, mark='x', **large)['state'], D.REFUSED); want('answer by mark', send(b, D.OPTION, n=None, mark=s['mark'], **large)['state'], D.DELIVERED)
        b = start('QUESTION', 'silent'); r = send(b, D.OPTION, **large); want('no proof yet', r['state'], D.UNKNOWN); time.sleep(1.6); want('proof later', D.status(app, r['id'])['state'], D.DELIVERED)
        log = [json.loads(x)['act']['state'] for x, in store.rows("select body from act where kind='SEND'") if json.loads(x)['act']['id'] == r['id']]; want('log', log, [D.SENDING, D.SENDING, D.UNKNOWN, D.DELIVERED])
        # a long request runs out of its window at the top: it is read whole, and the window gets its size back
        draw = """import os, shutil, signal, time
def show(*_):
    high = shutil.get_terminal_size().lines; ls = ['-' * 3, '\u2500' * 40, ' Create file', ' tea.txt', '\u254c' * 40] + [f' {i} tea line {i}' for i in range(1, 71)] + ['\u254c' * 40, ' Do you want to create tea.txt?', ' \u276f 1. Yes', '   2. No', '']
    print('\\033[?1049h\\033[2J\\033[H' + '\\n'.join(ls[-high + 1:]), end='', flush=True)
signal.signal(signal.SIGWINCH, show); show()
while True: time.sleep(1)
"""
        with open(folder + '/draw.py', 'w') as f: f.write(draw)
        tm(servers[0], 'new-session', '-d', '-s', 'long', '-x', '100', '-y', '30', sys.executable + ' ' + folder + '/draw.py'); time.sleep(.8)
        sock, pane_id = tm(servers[0], 'display-message', '-p', '-t', '=long:', '#{socket_path} #{pane_id}').stdout.split(); long = D.Pane(sock, pane_id); seen = long.screen(); full = long.whole(seen)
        want('a long request', (seen.whole(), full.whole(), 'tealine1' in full.permission()[0], tm(servers[0], 'display-message', '-p', '-t', '=long:', '#{window_height}').stdout.strip(), tm(servers[0], 'show-options', '-wv', '-t', '=long:', 'window-size').stdout.strip()), (False, True, True, '30', ''))
        app.works[0]['tmux'] = None; app.works[0]['decision'] = dict(state='WORKING', need=None); want('ordinary window', D.ways(app.works[0])['way'], D.COPY_ONLY)
    finally:
        for s in servers:
            socket = tm(s, 'display-message', '-p', '#{socket_path}').stdout.strip(); tm(s, 'kill-server')
            if socket and os.path.exists(socket): os.remove(socket)
        shutil.rmtree(folder, ignore_errors=True)
    print('deliver:', 'all right' if not bad else '\n  '.join(['', *bad])); sys.exit(bool(bad))

if __name__ == '__main__': stand_in(*sys.argv[2:]) if sys.argv[1:2] == ['stand-in'] else main()
