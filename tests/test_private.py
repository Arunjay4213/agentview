#!/usr/bin/env python3
"""What must stay closed: files that no agent read or wrote, files with secrets, and other branches. Tried the way they were once open: over the code of a task, over the change of one step, and over the link. Everything is invented."""
import gzip, http.client, json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
os.makedirs(os.path.expanduser('~/.cache'), exist_ok=True)
D = os.path.realpath(tempfile.mkdtemp(prefix='agentview-private-', dir=os.path.expanduser('~/.cache')))   # not in /tmp: a folder there is a scratch folder
os.environ.update(AGENTVIEW_STATE=D + '/state', HOME=D + '/home', CLAUDE_CONFIG_DIR=D + '/none'); H = D + '/home'; [os.makedirs(x) for x in (D + '/state', H)]
from invented import MIN, NOW, Session
from agentview import code, codeview, remote as L, sources
from agentview.store import Store
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f: f.write(t)
def git(d, *a, t=NOW - 5 * MIN): s = f'{t // 1000} +0000'; subprocess.run(['git', '-C', d, '-c', 'user.name=A', '-c', 'user.email=a@example.invalid', *a], check=True, capture_output=True, env=dict(os.environ, GIT_COMMITTER_DATE=s, GIT_AUTHOR_DATE=s))
def repo(d, name, old, new): put(f'{d}/{name}', old); git(d, 'init', '-q', '-b', 'main'); git(d, 'add', '-A'); git(d, 'commit', '-qm', 'one', t=NOW - 600 * MIN); put(f'{d}/{name}', new); git(d, 'commit', '-qam', 'two')
def bash(command): return lambda s, t: s.tool(t, t + 1000, 'Bash', out='ok', command=command, description='x')
def refused(tool, **q):
    def go(s, t):
        k = f'toolu_{t}'; s.w(t, 'assistant', message=dict(role='assistant', model='m', stop_reason='tool_use', content=[dict(type='tool_use', id=k, name=tool, input=q)]))
        s.w(t + 900, 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=k, is_error=True, content="The user doesn't want to proceed with this tool use.")]), toolUseResult='Error', toolDenialKind='user-rejected')
    return go
def served(*steps):
    """The files of other repositories that the code of a task shows after these steps of an agent."""
    n = served.n = getattr(served, 'n', 0) + 1; root, work = f'{D}/A{n}', f'{H}/work{n}'; os.makedirs(root + '/sessions'); put(work + '/app.py', 'x = 1\n'); s = Session(root, work); s.ask(NOW - 60 * MIN, 'Work on the app.')
    for i, step in enumerate(steps): step(s, NOW - (50 - i) * MIN)
    s.say(NOW - 2 * MIN, 'Done.'); store = Store(f'{D}/{n}.db'); home = sources.Home(root, store); home.scan(); store.flush(); ws = [dict(p, local=True, machine='') for p in home.pictures()]
    claims = [dict(id='t1', title='', agents=[], spans=[(ws[0]['id'], 0, 1 << 60)], placed=[], lost=[], steps=[])]; return [f['path'].replace(H, '~') for f in codeview.CodeView(store, home).task('k', ws, claims, 't1')['files']]
try:
    diary, safe, lib = H + '/diary', H + '/secrets', H + '/lib'; repo(diary, 'diary.md', 'old day\n', 'old day\nI will leave my job in March.\n'); repo(safe, 'config.yaml', 'mode: a\n', 'mode: a\npin of the safe is 4711\n'); repo(lib, 'lib.py', 'a = 1\n', 'a = 2\n')
    git(lib, 'checkout', '-q', '-b', 'private'); put(lib + '/lib.py', 'a = 2\n# only on my private branch\n'); git(lib, 'commit', '-qam', 'private', t=NOW - 4 * MIN); git(lib, 'checkout', '-q', 'main'); page = diary + '/diary.md'
    want('a file that a command only lists', [served(bash(c)) for c in (f'ls -l {page}', f'ls -l {page} > {H}/list.txt; rm -f {H}/list.txt')], [[], []])
    want('a file that the owner refused', [served(refused('Bash', command=f'cat {page}', description='x')), served(refused('Read', file_path=page)), served(refused('Read', file_path=page), bash(f'ls {diary}/readme.md'))], [[], [], []])
    want('a folder with secrets under another name', [served(refused('Bash', command=f'git -C {safe} worktree add {H}/wt/x -b x', description='x'), refused('Bash', command=f'cat {H}/wt/x/config.yaml', description='x')), served(bash(f'git -C {safe} worktree add {H}/wt/y -b main'), bash(f'cat {H}/wt/y/config.yaml'))], [[], []])
    want('a private branch through a removed folder of a branch that is not known', served(bash(f'git -C {lib} worktree add {H}/wt/z -b gone'), bash(f'cat {H}/wt/z/lib.py')), [])
    want('a file that an agent read or changed is there', [served(bash(f'cat {page}')), served(bash(f"cd {diary} && python3 - <<'E'\nopen('diary.md', 'a').write('x')\nE"))], [['~/diary/diary.md']] * 2)

    # -- over the link
    L.SCAN, L.WAIT = .2, 1; T = 'made-up-token-for-this-test-only'; B, W = D + '/B', H + '/shop'; os.makedirs(B + '/sessions'); put(W + '/notes/salary.md', 'Bob earns 5100.\n'); put(W + '/plan.md', '# Plan\n'); s = Session(B, W); s.ask(NOW - 9 * MIN, 'Set it up.')
    for i, f in enumerate(('.env', 'prod.env', 'secrets.yaml', 'credentials.json', 'plan.md')): s.tool(NOW - (8 - i) * MIN, NOW - (8 - i) * MIN + 100, 'Edit', data=dict(filePath=f'{W}/{f}', oldString='a', newString='violet99', structuredPatch=[dict(oldStart=1, newStart=1, oldLines=1, newLines=2, lines=[' a', '+violet99'])]), file_path=f'{W}/{f}', old_string='a', new_string='violet99')
    s.say(NOW - MIN, 'Done.'); c = L.Collector(sources.Home(B, Store(D + '/b.db'))); srv = L.CollectServer('127.0.0.1', 0, T, c); [threading.Thread(target=f, daemon=True).start() for f in (c.run, srv.serve_forever)]
    def ask(path, /, token=T, **q):
        h = http.client.HTTPConnection('127.0.0.1', srv.server_address[1], timeout=9); h.request('POST', path, json.dumps(dict(q, format=L.FORMAT)), {'Authorization': 'Bearer ' + token}); r = h.getresponse(); b = gzip.decompress(r.read()); return json.loads(b) if r.status == 200 else r.status
    end = time.time() + 9
    while s.id not in c.pictures and time.time() < end: time.sleep(.1)
    c.store.flush(); shown = {os.path.basename(e['file']): 'violet99' in json.dumps(ask('/diff', id=s.id, n=e['n'])) for e in c.store.events(s.id) if e['k'] == 'CALL'}
    want('the change of a file with secrets', shown, {'.env': False, 'prod.env': False, 'secrets.yaml': False, 'credentials.json': False, 'plan.md': True})
    L_ = Session(B, W); key2 = 'sk-ant-' + 'c3D4' * 8; L_.ask(NOW - 9 * MIN, 'x' * 7000 + ' ' + key2 + ' to the end'); L_.say(NOW - 8 * MIN, 'y ' * 4000 + key2 + ' fin'); end = time.time() + 9
    while L_.id not in c.pictures and time.time() < end: time.sleep(.1)
    c.store.flush(); long = {e['k']: ask('/whole', id=L_.id, n=e['n']) for e in c.store.events(L_.id) if e['k'] in ('ASK', 'SAY')}
    want('a long message comes whole, without the secret in it', {k: (x['text'][-4:], key2 in x['text']) for k, x in long.items()}, {'ASK': (' end', False), 'SAY': (' fin', False)}); want('and nothing else than a message', [ask('/whole', id=s.id, n=e['n']) for e in c.store.events(s.id) if e['k'] == 'CALL'][:1] + [ask('/whole', id=s.id, n=99999), ask('/whole', id='nobody-here', n=1)], [404] * 3)
    want('a question that names a file does not open it', [ask('/links', id=s.id, texts=['see notes/salary.md and .env'])['links'], ask('/file', id=s.id, path=W + '/notes/salary.md')['kind'], ask('/file', id=s.id, path=W + '/.env')['kind']], [{}, 'UNKNOWN', 'UNKNOWN'])
    want('nobody can ask whether a file is there: one that exists and one that does not get the same answer', [ask('/where', id=s.id, name=W + '/notes/salary.md') == ask('/where', id=s.id, name=W + '/notes/nothing.md'), 'lies' in str(ask('/where', id=s.id, name=W + '/notes/salary.md')), ask('/where', id=s.id, name='/etc/passwd'), ask('/where', id=s.id, name='x')], [True, False, 404, 404])
    # a short hash of digits only cannot be told from a number, and one commit in 70 has one: such a commit is made again
    sha = lambda d, what='HEAD': subprocess.run(['git', '-C', d, 'rev-parse', '--short=9', what], capture_output=True, text=True).stdout.strip(); key = 'sk-ant-' + 'a1B2' * 8; put(f'{W}/{key}.txt', 'n'); git(W, 'init', '-q'); code._tops.clear(); git(W, 'add', f'{key}.txt', 'plan.md'); git(W, 'commit', '-qm', 'one'); [git(d, 'commit', '--amend', '--no-edit', '-q', f'--date=@{1700000000 + i}') for d in (diary, W) for i in range(3000) if not any(c in 'abcdef' for c in sha(d))]; names = f'Look at {sha(diary)}, {sha(W)} and {sha(W, "HEAD:plan.md")}.'; R = Session(B, W); R.ask(NOW - 9 * MIN, names)
    refused('Read', file_path=page)(R, NOW - 8 * MIN); refused('Edit', file_path=lib + '/lib.py', old_string='a', new_string='b')(R, NOW - 7 * MIN); refused('Bash', command=f'cat {safe}/config.yaml', description='x')(R, NOW - 6 * MIN); R.tool(NOW - 5 * MIN, NOW - 5 * MIN + 9, 'Read', file_path=W + '/plan.md'); R.say(NOW - 3 * MIN, 'Done.'); end = time.time() + 25
    while time.time() < end and (R.id not in c.pictures or not any(e['k'] == 'SAY' for e in (c.store.flush(), c.store.events(R.id))[1])): c.pressed(); time.sleep(.1)   # until its last line is read. A closed session is looked at once in 20 seconds, and nothing is read while nobody asks
    want('a file whose reading or changing was refused', [ask('/file', id=R.id, path=p)['kind'] for p in (page, lib + '/lib.py', safe + '/config.yaml')], ['UNKNOWN'] * 3)
    want('the commits of a repository in which every step was refused', ask('/commit', id=R.id, name=sha(diary)), None); one = ask('/commit', id=R.id, name=sha(W)); want('a commit of its own, without the secret in a name', (one['title'], one['n'], key in json.dumps(one)), ('one', 2, False)); want('the id of a file is no commit', ask('/commit', id=R.id, name=sha(W, 'HEAD:plan.md')), None)
    want('without the token', {ask(p, token='wrong', id=s.id, n=1, sessions=[], texts=[], paths=[]) for p in ('/diff', '/whole', '/links', '/older', '/code', '/documents', '/exists', '/file')}, {403})
finally: shutil.rmtree(D)
print('private:', 'all right' if not bad else bad); sys.stdout.flush(); os._exit(bool(bad))
