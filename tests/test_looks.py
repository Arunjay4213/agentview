#!/usr/bin/env python3
"""The pictures of a task: which one is shown, its word, and what the address of a picture never gives out. Everything is invented."""
import http.client, json, os, shutil, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = os.path.realpath(tempfile.mkdtemp(prefix='agentview-looks-', dir=os.path.expanduser('~/.cache') if os.path.isdir(os.path.expanduser('~/.cache')) else None))   # not in /tmp: a folder there is a scratch folder
os.environ['AGENTVIEW_STATE'] = D + '/state'; os.makedirs(D + '/state')
from invented import MIN, NOW, Session, png
from agentview import looks
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
full, crop, phone = (1400, 900), (400, 300), (390, 800)
pic = lambda file, t, size=full: dict(file=file, t=t, size=size)
choose = lambda pics, fits=True, made=True: looks.choose(pics, lambda x: fits, lambda x: made)

# -- "before" needs proof
for c, may in {"python3 - <<'E'\np = 'app.py'; open(p, 'w').write(s)\nE": 1, "sed -i 's/a/b/' x.py": 1, 'cat > x.py <<E': 1, 'node build.js >> log.txt': 1, 'git checkout -b x': 1, 'a script \u2026 of which the middle is not kept': 1, 'ls -la 2>/dev/null; cat app.py | head -5': 0, "chrome --headless --screenshot=/tmp/a.png 'http://127.0.0.1/' > /tmp/log 2>&1": 0, "rg -n 'x => y' src; git status; git log": 0}.items(): want('may change a file: ' + c, not looks.only_reads(c), bool(may))
for c in ('rm a.py', 'cargo fmt', 'black .', 'ruff check --fix', 'python3 fix.py', './setup.sh', 'git revert HEAD', 'git rebase main', 'ls $(./make.sh)', 'ls; make', 'echo x > a.py', 'uniq a.txt b.txt', 'git diff --output=src/app.css', 'git log --output x', 'tree -o README.txt', 'cat <(python3 fix.py)', "cat a.py # it's old\npython3 fix.py # it's new", 'curl -s -O http://x/a', 'curl -s --output a http://x', 'rg --pre ./x.sh a', 'git -C . -c a=b status', 'X=1 make', 'cat a > /tmp/../b'): want('may change a file: ' + c, looks.only_reads(c), False)

# -- the rule
row = [pic('/p/shots/10-team.png', 1), pic('/p/shots/2-task.png', 2), pic('/p/shots/3-crop.png', 3, crop)]
want('the first view of the last kept row', choose(row), '/p/shots/2-task.png')
want('a kept one goes before a later one in a scratch folder', choose([pic(f'/p/shots/{i}.png', i) for i in range(20)] + [pic('/tmp/x.png', 21)]), '/p/shots/0.png')
want('not when the work went on for long after it', choose([pic('/p/shots/1.png', 1)] + [pic(f'/tmp/{i}.png', 2 + i) for i in range(40)]), None)
want('an old picture never goes before a newer one', choose([pic('/p/shots/1-home.png', 1), pic('/p/shots/2-home-new.png', 500_000)]), '/p/shots/2-home-new.png')
want('an edit ends the row', looks.choose([pic('/p/shots/1-home.png', 1000), pic('/p/shots/2-home-new.png', 37_000)], lambda x: True, lambda x: True, 0, lambda a, b: a < 9000 <= b), '/p/shots/2-home-new.png')
said = dict(a={'home', 'design'}, b={'warnings'}); want('whose picture it is', [looks.belongs({'home'}, said, 'a', 'Home design 2'), looks.belongs({'home'}, said, 'b', 'Home design 2'), looks.belongs({'shots'}, said, 'b', 'Look at it'), looks.belongs({'shots'}, said, 'b', '')], [True, False, False, True])
want('a design', choose([pic('/p/design/home-v2.png', 5)]), None); want('a project that is only named like one', choose([dict(pic('/x/mock-server/shots/a.png', 5), inside='/shots/a.png')]), '/x/mock-server/shots/a.png')
want('steps that may change a file', [looks.may_change(dict(tool=t, detail='ls')) for t in ('mcp__files__write', 'Workflow', 'Bash', 'Read', 'Write')], [True, True, False, False, False])
want('in the last row the one that was also opened early', choose([pic('/p/shots/section-07.png', 1), pic('/p/shots/section-03.png', 400_000), pic('/p/shots/section-07.png', 410_000)]), '/p/shots/section-07.png')
want('a picture of what it should become', choose([pic('/p/design/target.png', 5)]), None)
want('kept before the first file of the task was written', looks.choose([pic('/p/shots/a.png', 5)], lambda x: True, lambda x: False, 9), None)
want('a height of 0', looks.size(png(1280, 800, 3)[:20] + bytes(4)), None)
want('no words of this task', choose(row, fits=False, made=False), None)
want('few pictures: the last window', choose([pic('/tmp/a.png', 1), pic('/tmp/b.png', 2), pic('/tmp/c.png', 3, crop)]), '/tmp/b.png')
want('a picture that no command made', choose([pic('/tmp/a.png', 1)], made=False), None)
want('only details and phones', choose([pic('/p/a.png', 1, crop), pic('/p/b.png', 2, phone), pic('/p/c.png', 3, None)]), None)
want('none', choose([]), None)
want('sizes', [looks.size(png(1280, 800, 3)), looks.size(b'\xff\xd8\xff\xe0\0\x04ab\xff\xc0\0\x11\x08\x03\x20\x05\x00\x03'), looks.size(b'<svg')], [(1280, 800), (1280, 800), None])
try:
    root, F = D + '/claude', D + '/shop'; os.makedirs(root + '/sessions'); os.makedirs(F); at = lambda n: NOW - n * MIN; shots = F + '/shots/'
    s = Session(root, F); s.title('custom-title', 'The shop'); s.ask(at(60), 'Build the shop.')
    s.look(at(55), shots + 'first.png', png(1300, 800, 1)); s.tool(at(50), at(50) + 9, 'Write', data=dict(type='create', filePath=F + '/shop.py', content='x = 1\n'), file_path=F + '/shop.py', content='x = 1\n')
    s.look(at(40), shots + 'first.png', png(1300, 800, 2)); s.look(at(30), shots + 'first.png', png(1300, 800, 3)); last = s.k; s.look(at(29), shots + 'z.svg', b'<svg onload="x"/>', 'image/svg+xml'); s.look(at(28), F + '/fake.png', b'<svg onload="x"/>', 'image/png'); s.look(at(27), F + '/.env.png', png(20, 20, 1)); s.tool(at(26), at(26) + 9, 'Read', 'only text', file_path=F + '/text.png'); s.say(at(20), 'Done.')
    e = Session(root, D + '/early'); e.title('custom-title', 'The box'); e.ask(at(60), 'Build the box.'); e.tool(at(58), at(58) + 9, 'Write', data=dict(type='create', filePath=D + '/early/a.py', content='x\n'), file_path=D + '/early/a.py', content='x\n')
    for i, shade in ((50, 1), (45, 2)): e.look(at(i), D + '/early/a.png', png(1300, 800, shade))
    e.say(at(20), 'Done.')
    v = Session(root, D + '/hand'); v.title('custom-title', 'The van'); v.ask(at(60), 'Build the van.'); v.tool(at(58), at(58) + 9, 'Bash', command="python3 - <<'E'\np = 'a.py'; s = open(p).read(); open(p, 'w').write(s)\nE", description='Change it')
    for i, shade in ((50, 1), (45, 2)): v.look(at(i), D + '/hand/a.png', png(1300, 800, shade))
    v.tool(at(40), at(40) + 9, 'Write', data=dict(type='create', filePath=D + '/hand/b.py', content='x\n'), file_path=D + '/hand/b.py', content='x\n'); v.say(at(20), 'Done.')
    os.makedirs(D + '/hidden'); open(D + '/hidden/.agentview-ignore', 'w').close(); h = Session(root, D + '/hidden'); h.ask(at(60), 'A folder that the owner keeps out.'); h.look(at(50), D + '/hidden/a.png', png(1300, 800, 9)); h.say(at(20), 'Done.')
    store = Store(D + '/db'); home = Home(root, store=store); app = App(home, store, '', opener=False); app.url = ''; app.tick()
    while home.unread: app.tick()
    app.build(); store.flush()
    pages = {}
    for p in app.projects_now:
        for t in app.project(dict(pid=p['pid']))['tasks']: pages[t['works'][0]] = (p['pid'], t['id'])
    of = lambda w: app.task(dict(pid=pages[w.id][0], task=pages[w.id][1]))['look']
    l = of(s); want('before the first edit, and the latest', [(x['word'], x['t'] // MIN, x['name'], list(x['size'])) for x in l['shown']], [('BEFORE', at(55) // MIN, 'first.png', [1300, 800]), ('LATEST', at(30) // MIN, 'first.png', [1300, 800])]); want('the page gets no path', F in json.dumps(l), False)
    want('after the first edit it is only early', [x['word'] for x in of(e)['shown']], ['EARLY', 'LATEST']); want('a script that may have changed a file came first', [x['word'] for x in of(v)['shown']], ['EARLY', 'LATEST'])
    w = next(w for w in app.works if w['id'] == e.id); w.update(local=False, machine='the laptop'); l = of(e); want('on another computer: words and no picture', (l['state'], l['shown'], l['away']), ('ELSEWHERE', [], {'the laptop': 2}))

    os.rename(home.works[s.id].path, D + '/away'); app.sizes.clear(); want('the file of the session is gone: the task still opens', of(s)['shown'], []); os.rename(D + '/away', home.works[s.id].path); app.sizes.clear()
    # -- the address of a picture
    server = Server(0, app, app.actions()); threading.Thread(target=server.serve_forever, daemon=True).start(); steps = {x['id'] + str(i): x for i, x in enumerate(store.events(s.id)) if x['k'] == 'CALL'}; n = lambda name: [x['n'] for x in steps.values() if (x.get('file') or '').endswith(name)][-1]
    def get(q, **head): c = http.client.HTTPConnection('127.0.0.1', server.port, timeout=9); c.request('GET', '/shot?' + q, headers=head); r = c.getresponse(); return r.status, r.getheader('Content-Type'), r.read(), r.getheader('Content-Security-Policy')
    r = get(f'id={s.id}&n={n("first.png")}'); want('the picture of the record, the file is not there', (r[:3], os.path.exists(shots)), ((200, 'image/png', png(1300, 800, 3)), False)); want('it can run nothing', r[3], "default-src 'none'; sandbox")
    want('never SVG, also under another name, no private file, no step with text or a change', [get(f'id={s.id}&n={n(f)}')[0] for f in ('z.svg', 'fake.png', '.env.png', 'text.png', 'shop.py')], [404] * 5)
    want('no path, no wrong number, no unknown agent', [get(q)[0] for q in (f'id={s.id}&path=/etc/passwd', f'id={s.id}&n=../../x', f'id={s.id}&n=99999', f'id={s.id}&n={n("first.png")}&agent=../x', 'n=1', f'id=../../x&n=1')], [404] * 6)
    store.put(h.id, dict(store.event(s.id, '', n('first.png')))); store.flush(); want('a session that the page does not show', get(f'id={h.id}&n={n("first.png")}')[0], 404)
    want('one on another computer', get(f'id={e.id}&n={[x["n"] for x in store.events(e.id) if (x.get("file") or "").endswith("a.png")][0]}')[0], 404)
    want('another page in the browser', get(f'id={s.id}&n={n("first.png")}', **{'Sec-Fetch-Site': 'cross-site'})[0] != 200, True)
    was, looks.FILE_MAX = looks.FILE_MAX, 500; want('too large', get(f'id={s.id}&n={n("first.png")}')[0], 404); looks.FILE_MAX = was
finally: shutil.rmtree(D)
print('looks:', 'all right' if not bad else bad); sys.stdout.flush(); os._exit(bool(bad))
