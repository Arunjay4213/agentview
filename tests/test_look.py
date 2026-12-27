#!/usr/bin/env python3
"""How it looks, measured in a real browser: every kind of page of the demo and of hostile records, at five window sizes. look.mjs says what is measured. All records are invented."""
import http.client, json, os, shutil, signal, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import projects, records as R
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); now = lambda: int(time.time() * 1000)
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('look: SKIPPED, there is no node or no browser here'); sys.exit(0)

def first(port):
    """The first picture of a server, as the page gets it."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20); c.request('GET', '/live'); r = c.getresponse()
    while True:
        l = r.readline().decode()
        if l.startswith('data: {') and (d := json.loads(l[6:])).get('works') and any(p.get('tasks') for p in d['projects']): c.close(); return d
def page(name, hash=None, **more): return dict(name=name, **({} if hash is None else dict(hash=hash)), **more)

def demo(port):
    ps = {p['name']: p for p in first(port)['projects']}; k, r, s = (ps[n] for n in ('Kettle & Leaf', 'Ride Diary', 'Snail Mail')); task = lambda p, word: next(t['id'] for t in p['tasks'] if word in t['title']); K, V, L = k['pid'], task(k, 'voucher'), task(k, 'languages')
    code = 'wait:#picture .ln'; return dict(name='demo', url=f'http://127.0.0.1:{port}/', pages=[
        page('all projects', ''), page('project', f'#{K}', tabs='k'), page('its code', f'#{K}/code', tabs='k'), page('its sessions', f'#{K}/team', tabs='k'), page('names of subagents', None, press=['.grp [data-open]']), page('ride diary', f'#{r["pid"]}', tabs='r'), page('ride diary code', f'#{r["pid"]}/code', tabs='r'), page('snail mail sessions', f'#{s["pid"]}/team'),
        page('task with a question', f'#{K}/{V}', press=[code], tabs='v'), page('its code alone', f'#{K}/{V}/code', press=[code], tabs='v'), page('task with subagents', f'#{K}/{L}', press=[code]), page('task without a question', f'#{s["pid"]}/{s["tasks"][0]["id"]}'), page('beside a subagent', f'#{K}/{L}~agent:check-french', press=['wait:#side .down']),
        page('a session', f'#{K}~lead:vouchers', press=['wait:#side .chat']), page('new session', f'#{K}~new'), page('ask about a project', f'#{K}~ask'), page('ask', '#~ask', press=['.sugg button', 'wait:#side [data-forget]']), page('settings', '#~set'), page('what is new', '#~news'),
        page('this is wrong', f'#{K}/{V}', press=[code, '[data-wrong]'], look=True, after=['#choose .btn']), page('kept as wrong', None, press=['[data-wrong]', '.title h1', 'wait:#toast [data-undo]'], look=True), page('settings with a wrong one', f'#{K}/{V}~set', press=['wait:.wrongs li']),
        page('marked as done', f'#{K}/{V}', press=["js:import('/common.js').then(m => m.toast('Marked as done. Its question went with it. It now stands under Finished.', () => {}))", 'wait:#toast [data-undo]'], look=True, after=['#toast [data-undo]']),
        page('no answer from the server', '#~set', press=["js:{ const n = document.getElementById('notice'); n.textContent = 'The local server does not answer. This is the picture from 2:00 PM. The page connects again by itself.'; n.hidden = false; }"], look=True),
        page('an hour ago, from the settings', '#~set', press=['[data-do=back]', 'wait:.pastbar', "js:if (!document.getElementById('side').hidden) throw Error('the settings lie on the earlier picture')"], after=['[data-do=now]'])])

def hostile(tmp):
    """Names and texts that are far too long, a finished project with and without names for its tasks, sixty tasks, and an earlier picture."""
    root = tmp + '/claude'; os.makedirs(root + '/projects'); S = {}; long = 'A very long name that somebody pasted by mistake ' * 5 + 'WithoutAnySpace' * 6
    def session(folder, title, ask, say, start, question=None, state='idle'):
        f = f'{tmp}/work/{folder}'; os.makedirs(f, exist_ok=True); s = S[title] = Session(root, f); s.title('custom-title', title); s.ask(now() - start * MIN, ask)
        if say: s.say(now() - 5 * MIN, say)
        if question: s.tool(now() - 3 * MIN, None, 'AskUserQuestion', questions=[dict(question=question[0], header='Choice', multiSelect=False, options=[dict(label=a, description=b) for a, b in question[1]])])
        live(root, s, 'waiting' if question else state, title, 'user', **(dict(waitingFor='input needed') if question else {})); return s
    def write(s, t, path, text): p = f'{s.head["cwd"]}/{path}'; os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').write(text); s.tool(now() - t * MIN, now() - t * MIN + 50, 'Write', data=dict(type='create', filePath=p, content=text), file_path=p, content=text)
    a = session('long', long, long + '\n' + 'x' * 900, long, 80, (long, [(long[:300], long), ('Short', 'Two words'), (long[:150], 'It stands beside a long one')])); write(a, 30, 'deep/' * 12 + 'n' * 120 + '.py', 'def f():\n    return "' + 'y' * 900 + '"\n')
    evil = '<img src=x onerror="window.HACKED=1"><script>window.HACKED=2</script>'; session('markup', evil, f'Build {evil}.', f'Done {evil}.', 70, ('Which <b>one</b>?', [('</button><h1>Big', '" onmouseover="window.HACKED=4'), ('No', 'Nothing')]))
    c = session('unnamed', 'finished, without names', 'Go.', 'Everything is done.', 60); write(c, 40, 'table.py', ''.join(f'row_{i} = {i}\n' for i in range(300))); session('スクリプト 🐌 مرحبا', '名前 🐌 مرحبا', 'Ünïcode, 日本語', 'Fertig 🐌. مرحبا', 50)
    d = session('bakery', 'bread', 'Bake the bread.', 'The bread is baked.', 90); write(d, 60, 'bread.py', 'def bake():\n    """Bakes the bread."""\n    return "bread"\n'); g = session('garden', 'sixty rows', 'Task 1: plant row 1.', None, 900, state='busy'); session('garden', 'the other one of the garden, which waits for something', 'Look at it.', None, 30, ('Which colour?', [('Red', 'Warm'), ('Blue', 'Cold')]))
    for k in range(2, 61): g.ask(now() - (900 - 9 * k) * MIN, f'Task {k}: plant row {k}.'); g.say(now() - (899 - 9 * k) * MIN, f'Row {k} is planted.')
    store = Store(tmp + '/db'); store.set('looked', now() - 300 * MIN); app = App(Home(root, store=store), store, '', opener=False); server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    while not app.works or app.home.unread: time.sleep(.1)
    def note(s, name, tasks): key = next(g['key'] for g in projects.group(app.works) if any(w['id'] == s.id for w in g['works'])); asks = store.events(s.id, agent='', kinds=(R.ASK,), limit=400); store.set_note(key, 'TASKS', now(), 0, dict(name=name, about='It is there to look at the page.', now='It rests.', next='', tip=[], homes={}, nowhere=[], ids={f'r{i}': dict(work=s.id, ask=e['n'], t=e['t']) for i, e in enumerate(asks)}, tasks=tasks)); return projects.short_id(key)
    task = lambda i, name, steps, state: dict(id=f't{i}', name=name, outcome=f'{name}: done.', state=state, needs='', items=[f'r{i - 1}'], steps=[dict(name=n, state=st, result='', helpers=[]) for n, st in steps])
    G = note(g, 'garden', [task(i, f'Plant row {i}', [('Dig', 'DONE'), ('Plant', 'DONE' if i % 3 else 'NOW'), ('Water', 'DONE' if i % 3 else 'LATER')], 'DONE' if i % 3 else 'WORKING') for i in range(1, 61)]); B = note(d, 'bakery', [task(1, 'Bake the bread', [('Mix', 'DONE'), ('Bake', 'DONE')], 'DONE')]); app.wake.set(); time.sleep(1.2)
    ps = {p['pid']: p for p in first(server.port)['projects']}; by = lambda s: next((p['pid'], p['tasks'][0]['id']) for p in ps.values() if s.id in p['works']); (Lp, Lt), (Mp, Mt), (Cp, Ct), (Up, _) = by(S[long]), by(S[evil]), by(c), by(S['名前 🐌 مرحبا'])
    past = "js:(async () => { const { S } = await import('/common.js'), { page } = await import('/state.js'); page.past = { times: [S.P.now - 36e5], i: 0 }; S.P = { ...S.P, now: S.P.now - 36e5 }; document.dispatchEvent(new Event('again')); })()"
    return app, dict(name='hostile', url=f'http://127.0.0.1:{server.port}/', pages=[
        page('all projects', ''), page('long names', f'#{Lp}', tabs='l'), page('long names code', f'#{Lp}/code', tabs='l'), page('long names sessions', f'#{Lp}/team', tabs='l'), page('long names task', f'#{Lp}/{Lt}'), page('long names, its code', f'#{Lp}/{Lt}/code', press=['wait:#picture .ln']), page('long names session', f'#{Lp}~lead:{S[long].id}', press=['wait:#side .chat']), page('long names new session', f'#{Lp}~new'),
        page('markup', f'#{Mp}/{Mt}'), page('finished without names', f'#{Cp}', tabs='c'), page('finished without names, code', f'#{Cp}/code', tabs='c'), page('its task', f'#{Cp}/{Ct}', press=['wait:#picture .ln']), page('other letters', f'#{Up}'), page('finished with names', f'#{B}', tabs='b'), page('finished with names, sessions', f'#{B}/team', tabs='b'),
        page('sixty tasks', f'#{G}', tabs='g'), page('sixty tasks, sessions', f'#{G}/team', tabs='g'), page('one of sixty', f'#{G}/t3'), page('settings', '#~set'), page('no such task', f'#{G}/t999'), page('an earlier picture', '', press=[past])])

with tempfile.TemporaryDirectory(prefix='agentview-look-') as tmp:
    p = subprocess.Popen([sys.executable, '-m', 'agentview', 'demo', '--port', '0', '--no-open'], cwd=ROOT, env=dict(os.environ, TMPDIR=tmp), stdout=subprocess.PIPE, text=True)
    try:
        port = int(p.stdout.readline().split('127.0.0.1:')[1].rstrip('/\n')); app, bad_names = hostile(tmp); r = subprocess.run(['node', ROOT + '/tests/look.mjs', json.dumps([demo(port), bad_names]), *sys.argv[1:2]], stdout=subprocess.PIPE, text=True, timeout=160); app.stopping = True
    finally: p.send_signal(signal.SIGINT); p.wait(10)
print(r.stdout, end=''); bad = r.stdout.count('WRONG'); print(f'look: {bad} wrong' if bad else 'look: all right'); sys.exit(1 if bad or r.returncode else 0)
