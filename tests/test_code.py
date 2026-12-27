#!/usr/bin/env python3
"""Which lines belong to which task. Invented sessions in a real folder with a real repository: edits, shell commands, a commit, two agents in one file."""
import json, os, random, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import code as C
bad = []
def check(what, ok, got=''):
    if not ok: bad.append(what); print('WRONG', what, got)

# -- weaving: any row of texts must come out whole, and all steps together must be the whole change
random.seed(4)
for _ in range(300):
    texts = ['\n'.join(random.choice('abcdef') for _ in range(random.randint(0, 9)))]
    for _ in range(random.randint(1, 6)):
        l = C.lines(texts[-1])
        for _ in range(random.randint(1, 3)):
            i = random.randint(0, len(l)); l[i:i + random.randint(0, 2)] = [random.choice('abcdefgh') for _ in range(random.randint(0, 2))]
        texts.append('\n'.join(l))
    cloth = C.weave(texts); every = set(range(len(texts) - 1)); b, a, came, went, later = C.part_of(cloth, every)
    check('all steps together are the whole change', '\n'.join(a) == texts[-1] and '\n'.join(b) == texts[0] or (not C.lines(texts[0]) and not b), (texts, b, a))
    b, a, *_ = C.part_of(cloth, set()); check('no step is no change', b == a == C.lines(texts[-1]), (texts, b, a))
    x = {random.randrange(len(texts) - 1)}; b, a, came, went, _ = C.part_of(cloth, x); check('one step owns its lines', all(c in x or c == -1 for c in came) and len(came) == len(a) and len(went) == len(b))
    if len(bad) > 3: break

# -- what a command writes whole
got = C.written_whole("cd app && cat > src/a.py <<'E'\nx = 1\n\nprint(\"$x\")\nE\ncat > /q/b.txt << EOF\nplain\nEOF\ncat > c.sh <<EOF\n$HOME\nEOF", '/p')
check('files written whole', got == [('/p/app/src/a.py', 'x = 1\n\nprint("$x")\n'), ('/q/b.txt', 'plain\n')], got)
for x, y in (('sed -i s/a/b/ f.py', 1), ('python3 - <<E\nopen("f","w").write(s)\nE', 1), ('rg x f.py | head -3', 0), ('cat f.py', 0), ('python3 t.py 2>&1 | tail -1', 0), ('git commit -m x', 0), ('cargo fmt', 1), ('echo a > f.py', 1), ('ls 2>/dev/null', 0), ('test $a -gt 3', 0)): check('does it write: ' + x, bool(C.WRITES.search(x)) == bool(y))
# -- one wide step, taken apart by the commands that hold its lines
old = 'def a():\n    return 1\n\ndef b():\n    return 2\n'; new = 'def a():\n    x = first(1)\n    return x\n\ndef b():\n    return second(2)\n\ndef c():\n    pass\n'
one, two = dict(text="s.replace('    return 1', '    x = first(1)\\n    return x')"), dict(text="cat >> f.py <<E\ndef c():\n    pass\nE\nsed -i 's/return 2/x/'; echo '    return second(2)'")
got = C.split(old, new, [one, two]); check('a wide step is taken apart', [k for _, k in got] == [0, 1] and got[0][0] == 'def a():\n    x = first(1)\n    return x\n\ndef b():\n    return 2\n' and got[1][0] == new, got)
check('nothing is made up when no command holds the lines', C.split(old, new, [dict(text='make'), dict(text='run')]) is None)

cl = [dict(id='t1', agents=['h'], spans=[], placed=[], steps=[]), dict(id='t2', agents=[], spans=[], placed=[('h', 100, 200)], steps=[])]; own_ = lambda t: C.owners(dict(agent='h', work='A', t=t), cl)
check('a later order to a helper', (own_(50), own_(150), own_(250)) == (['t1'], ['t2'], ['t1']), (own_(50), own_(150), own_(250)))
got = C.expand("D=/a/b; F=~/x\ncat > $D/c.py <<'E'\ncost = $D\nE\ncp ${D}/c.py $F/$G\nD=/z; rm $D/q"); check('its own variables', got == "D=/a/b; F=~/x\ncat > /a/b/c.py <<'E'\ncost = $D\nE\ncp /a/b/c.py ~/x/$G\nD=/z; rm /z/q", got)
# -- a line that no command holds is not given to a neighbour when the beginning of a file is not known
got = C.split('', 'a = first()\nold = nobody_knows()\n\nb = second()\n', [dict(text='a = first()'), dict(text='b = second()')], fill=False); check('unknown lines stay unknown', got[0] == ('old = nobody_knows()\n', None) or got[0][1] is None and 'nobody_knows' in got[0][0] and 'first' not in got[0][0], got)
for x, y in (('cat page/app.js | head', 1), ('sed -n 1,9p app.js', 1), ("sed -i 's/a/b/' app.js", 0), ('cp app.js old.js', 1), ('cp new.js app.js', 0), ('python3 - <<E\nopen("app.js","w")\nE', 0), ('rg x app.js > y.txt; echo z > app.js', 0), ('node --check app.js && rm x', 1), ('prettier --write app.js', 0)): check('only reads: ' + x, C.only_reads(x, 'app.js') == bool(y))

# -- a copied program: only what was changed after the copy is work. Invented records
class Rows:
    def __init__(self, calls): self.calls = calls
    def through(self, *_): return [('', e['n'], 0, json.dumps(e)) for e in self.calls]
old_text = 'def shop():\n    open_the_door()\n    greet_the_guest()\n    sell_a_loaf()\n    count_the_money()\n    close_the_door()\n'; new_text = old_text.replace('    sell_a_loaf()\n', '    sell_a_loaf()\n    say_thank_you()\n    wave_goodbye()\n')
calls = [dict(n=1, t=3000, end=3100, k='CALL', tool='Bash', status='OK', detail='cp -r app copy', title='copy'), dict(n=2, t=5000, end=5100, k='CALL', tool='Bash', status='OK', detail="python3 - <<'E'\np = 'copy/shop.py'; s = open(p).read()\ns = s.replace('sell_a_loaf()', 'sell_a_loaf()\\n    say_thank_you()')\nopen(p, 'w').write(s)\nE", title='thank you'), dict(n=3, t=6000, end=6100, k='CALL', tool='Bash', status='OK', detail="cat copy/shop.py | head -3", title='look')]
snap = lambda t, text, how: dict(t=t, text=text, how=how, by=None)
known = {'/p/app/shop.py': [snap(1000, old_text, 'COMMIT')], '/p/copy/shop.py': [snap(900_000, new_text, 'COPY')], '/p/more/shop.py': [snap(950_000, old_text, 'COPY')], '/p/late/desk.py': [snap(990_000, 'nobody_knows_who_wrote_this()\nand_this_neither()\n', 'COPY')]}
p = C.Project(Rows(calls), [dict(id='W', folder='/p')], lambda w, path, since: known[path], lambda *a: None, 0); p.learn(None, sorted(known)); ts, who, _ = p.known['/p/copy/shop.py']; ts = [p.lines.text(t) for t in ts]
check('a copy begins with the text that it was copied from', ts[0] == old_text and ts[-1] == new_text and all([b['n'] for b in by] == [2] for by, _ in who), (ts, who)); check('an unchanged copy is no work', len(p.known['/p/more/shop.py'][0]) == 1, p.known['/p/more/shop.py']); check('a file of which nothing is known gets no name', p.known['/p/late/desk.py'][1] == [], p.known['/p/late/desk.py'])
three = [dict(id=f't{i}', title='', agents=[f'a{i}'], spans=[], placed=[], steps=[]) for i in range(3)]; by = [dict(work='W', agent=f'a{i}', t=1) for i in range(3)]
check('who it was is not known: no task gets it', C.tasks_of((by, False), three) == [] and C.tasks_of((by[:2], False), three) == [] and C.tasks_of(([by[0], by[0]], False), three) == ['t0'] and C.tasks_of((by, False), three[:1]) == ['t0'] and C.tasks_of((by, True), three) == ['t0', 't1', 't2'])

# -- a task whose lines were all replaced later: nothing of it is in the code, and the page says in which file it was
class Known: known = {}; between = staticmethod(lambda a, b: C.changes(C.lines(a), C.lines(b)))
Known.known = {n: [ts, [([by[0]], True), ([], False)], C.weave(ts)] for n, ts in {'/p/a.py': ['x\n', 'x\none\ntwo\n', 'x\nother\n'], '/p/b.py': ['x\n', 'x\none\n', 'x\none\ny\n']}.items()}
Known.cloth = staticmethod(lambda path: Known.known[path][2]); got = C.replaced(Known, sorted(Known.known), three, 't0'); check('lines that were replaced later', got == [dict(path='/p/a.py', work='W', n=2)] and C.replaced(Known, sorted(Known.known), three, 't1') == [], got)

# -- a file that is no code is shown when an agent wrote it itself, and one with a secret in its name never
edits = [('/p/texts/de.json', '{}\n'), ('/p/.env', 'KEY=1\n'), ('/p/deploy.pem', 'x\n'), ('/p/picture.png\n', 'x\n'), ('/tmp/try.py', 'x = 1\n'), ('/p/shop.py', 'x = 1\n')]
wrote = [dict(n=i, t=1000 * i + 1000, end=1000 * i + 1100, k='CALL', tool='Write', status='OK', file=f, add=1, rem=0, detail='', title='') for i, (f, _) in enumerate(edits)]
p = C.Project(Rows(wrote), [dict(id='W', folder='/p')], lambda w, path, since: [], lambda w, a, e, ref: dict(toolUseResult=dict(filePath=edits[e['n']][0], content=edits[e['n']][1])), 0)
got = p.files(None, ['/p']); check('data that an agent wrote is among the changed files', got == ['/p/shop.py', '/p/texts/de.json'], got); check('and it is marked as no code', (C.kind('/p/texts/de.json', [], ['{}']), C.kind('/p/shop.py', [], ['x = 1'])) == ('DATA', 'CODE'))
mine = [dict(id='t0', title='', agents=['W'], spans=[], placed=[], steps=[])]; check('a script in /tmp is only counted', C.outside(p, ['/p'], mine, 't0') == 1 and C.outside(p, ['/p'], three, 't0') == 0, C.outside(p, ['/p'], mine, 't0'))

# -- how one piece came to be: each step of this task with its lines, and no step of another task
ts = ['top\n', 'top\ndef use():\n    look()\n    mark()\nend\n', 'top\ndef use():\n    look()\n    mark_once()\nend\n', 'new top\ndef use():\n    look()\n    mark_once()\nend\n', 'new top\ndef use():\n    look()\n    mark_once()\n    tell()\nend\n']
Known.known = {'/p/a.py': [ts, [([by[0]], True), ([by[0]], True), ([by[0]], True), ([by[1]], True)], C.weave(ts)]}; Known.lines = type('L', (), dict(of=staticmethod(C.lines), text=staticmethod(lambda t: t)))
got = C.grown(Known, '/p/a.py', three, 't0', 'n', 1, 4); change = [[(sign, text.strip()) for sign, text, *_ in s['rows'] if sign != ' '] for s in got]
check('two steps made the piece', [s['k'] for s in got] == [0, 1] and change[1] == [('-', 'mark()'), ('+', 'mark_once()')] and ('+', 'mark()') in change[0], got); check('the step of the other task is its own', [s['k'] for s in C.grown(Known, '/p/a.py', three, 't1', 'n', 1, 4)] == [3])

# -- a large project: twenty working folders of one repository, and two questions at the same moment
import collections, threading, time, tracemalloc
asked, slow = collections.Counter(), C.changes
def counted(a, b): asked[tuple(a), tuple(b)] += 1; return slow(a, b)
row = [''.join(f'line {i} of step {max(k, 0) if i % 3 == k % 3 else 0}\n' for i in range(9)) for k in range(6)]
known = {f'/p/tree{n}/shop.py': [snap(1000 * k + 1000, ''.join(t), 'COMMIT') for k, t in enumerate(row)] for n in range(20)}; calls = [dict(n=k, t=1000 * k + 500 + j, end=1000 * k + 600 + j, k='CALL', tool='Bash', status='OK', detail=f"sed -i 's/{j}/x/' /p/tree{n}/shop.py", title='') for k in range(1, 6) for n in range(20) for j in range(2)]
p = C.Project(Rows(calls), [dict(id='W', folder='/p')], lambda w, path, since: [dict(x) for x in known[path]], lambda *a: None, 0); C.changes = counted; merged = p.merged; times = []
def once(paths): times.append(1); time.sleep(.2); return merged(paths)
p.merged = once; two = [threading.Thread(target=C.of_task, args=(p, sorted(known), None, three[:1], 't0')) for _ in range(2)]
for x in two: x.start()
for x in two: x.join()
C.changes = slow; check('two questions at once merge the histories once', len(times) == 1, times); check('two texts are compared once, however many folders have them', asked and max(asked.values()) == 1, asked.most_common(1))
check('equal texts are held once', len({id(t) for ts, *_ in p.known.values() for t in ts}) == len({t for ts, *_ in p.known.values() for t in ts}) > 5)

# -- the texts of a file are kept as the numbers of their lines: they come out as they went in, and hundreds of versions of a long file take little memory
some = ['', '\n', 'a', 'a\n', '\na', 'a\r\nb\u2028c\x0c', 'ü \U0001f35e\n\n', '\ud800 half a letter', 'b\na']; kept = C.Lines(); got = [kept.keep(t) for t in some]
check('a kept text comes out as it went in', [kept.text(k) for k in got] == some and [kept.of(k) for k in got] == [C.lines(t) for t in some] and len(set(got)) == len(some), got)
check('the same text is kept once', all(kept.keep(''.join(list(t))) is k for t, k in zip(some, got)))
kept.kept[hash('one\ntwo')] = got[2]; check('two texts with the same hash stay two texts', kept.text(kept.keep('one\ntwo')) == 'one\ntwo' and kept.text(got[2]) == 'a')
kept = C.Lines(); page = [f'line {i} of a long page, with some words so that it is as long as lines are' for i in range(1000)]; versions = ['\n'.join(page[:k] + [f'changed in version {k}'] + page[k + 1:]) for k in range(300)]
tracemalloc.start(); held = [kept.keep(t) for t in versions]; size = tracemalloc.get_traced_memory()[0]; tracemalloc.stop(); check('many versions of a long file take little memory', size < sum(map(len, versions)) / 10, (size, sum(map(len, versions))))
between = lambda a, b: C.changes(C.Lines.marks(a), C.Lines.marks(b)); check('the lines are followed in kept texts as in the texts themselves', C.weave(held[:20], between, kept.of) == C.weave(versions[:20]))
there = C.blobs; C.blobs = lambda top, names: asked.update(names) or [n + '!' for n in names]; asked.clear(); keep = C.Copies.__new__(C.Copies); keep.blobs, keep.gits, keep.much = {}, {}, 0
got = [(keep.committed('/r', ['aa:shop.py', 'HEAD:shop.py']), keep.squeeze())[0] for _ in range(3)]; check('a file of a commit is read once, and the newest one again', asked['aa:shop.py'] == 1 and asked['HEAD:shop.py'] == 3 and got == [['aa:shop.py!', 'HEAD:shop.py!']] * 3, (asked, got))
check('between two readings it is held compressed', [type(t) for t in keep.blobs.values()] == [bytes] and keep.much == len('aa:shop.py!'), keep.blobs)
most, C.GIT_MAX = C.GIT_MAX, 4; keep.committed('/r', ['bb:shop.py']); check('too much of it is forgotten', keep.blobs == {} and keep.much == 0, (keep.blobs, keep.much)); C.GIT_MAX = most; C.blobs = there

# -- what never leaves this computer: links, pipes, files that no record names. Found by a security review
import os, shutil, tempfile, time
from agentview import things
from agentview.redact import redact
top = tempfile.mkdtemp(); os.makedirs(top + '/p/sub'); os.makedirs(top + '/away')
os.makedirs(top + '/u', exist_ok=True); open(top + '/u/fix.patch', 'w').write('--- u1/app/a.py\tx\n+++ /home/x/app/a.py\tx\n@@ -1 +1 @@\n-old\n+the_new_line()\n'); got = C.patched('cd u && patch -p1 < fix.patch', top)
check('what a patch puts in counts as written by its command', 'app/a.py' in got.split('\n') and 'the_new_line()' in got.split('\n') and 'old' not in got.split('\n') and C.patched('patch -p1 < ../.env', top + '/u') == '', got)
def put(p, t): open(top + '/' + p, 'w').write(t)
put('away/x.txt', 'outside'); put('p/a.py', 'a = 1\n'); put('p/sub/a.py', 'a = 2\n'); os.symlink(top + '/away/x.txt', top + '/p/notes.txt'); os.symlink(top + '/away', top + '/p/conf'); os.mkfifo(top + '/p/log.txt')
t0 = time.time(); check('a link is not read', C.read(top + '/p/notes.txt') is None); check('a pipe does not stop the program', C.read(top + '/p/log.txt') is None and time.time() - t0 < 1)
check('a linked folder is not the project', not C.plain(top + '/p/conf/x.txt', [top + '/p']) and C.plain(top + '/p/a.py', [top + '/p']))
check('the walk leaves both out', sorted(os.path.basename(p) for p, _ in C.walk(top + '/p')) == ['a.py', 'a.py'], list(C.walk(top + '/p')))
check('a line end in a name', not C.is_code('conf/x.txt\ny.py')); t0 = time.time(); C.changes(['a', 'b'] * 2000, ['b', 'a'] * 2000); check('many equal lines', time.time() - t0 < 2)
got = dict(C.paths_in('cd sub && sed -i s/1/2/ a.py && cat /q/b.py', top + '/p')); check('a path counts from the folder of its command', got.get('a.py') == top + '/p/sub/a.py' and got.get('/q/b.py') == '/q/b.py', got)
shutil.rmtree(top); long = 'x' * 400_000 + '-----END PRIVATE KEY-----'; t0 = time.time(); redact(long); check('one long line is cleaned fast', time.time() - t0 < 1)

import subprocess, tempfile   # a data file that is committed again and again: its first and its newest versions are read, and never all of them at once
with tempfile.TemporaryDirectory() as top:
    run = lambda *a: subprocess.run(['git', '-C', top, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', *a], check=True, capture_output=True, text=True).stdout
    run('init', '-q'); most, C.GIT_MAX = C.GIT_MAX, 1_000_000
    for i in range(12): open(top + '/data.json', 'w').write(f'{i}\n' + 'x' * 199_990); open(top + '/big.json', 'w').write('y' * (C.TEXT_MAX + 1)); open(top + '/a.py', 'w').write(f'a = {i}\n'); run('add', '-A'); run('commit', '-qm', str(i))
    hs = run('log', '--reverse', '--format=%H').split(); got = C.blobs(top, [h + ':data.json' for h in hs]); check('the first and the newest versions of a file', [i for i, x in enumerate(got) if x] == [0, 8, 9, 10, 11] and all(x.startswith(f'{i}\n') for i, x in enumerate(got) if x), [x and x[:3] for x in got])
    check('what is too large or not there is left out', C.blobs(top, [hs[0] + ':a.py', hs[3] + ':big.json', hs[5] + ':none.py', hs[7] + ':a.py']) == ['a = 0\n', None, None, 'a = 7\n']); C.GIT_MAX = most
# an agent changes files through links: the page shows them under the name that git knows. One that leads out of the project is only counted
from invented import MIN, NOW, Session, live
from agentview.app import App; from agentview.projects import short_id; from agentview.sources import Home; from agentview import store as ST
for repo in (False, True):
    with tempfile.TemporaryDirectory() as top:
        F = top + '/soap'; os.makedirs(F + '/lib'); s = Session(top + '/claude', F); s.ask(NOW - 30 * MIN, 'Change the settings.')
        for f, t in (('AGENTS.md', 'Be kind.\n'), ('real_config.py', 'A = 1\n'), ('lib/box.py', 'b = 1\n'), ('../away.py', 'c = 1\n'), ('.env', 'KEY=1\n')): open(f'{F}/{f}', 'w').write(t)
        for f, t in (('CLAUDE.md', 'AGENTS.md'), ('config.py', 'real_config.py'), ('src', 'lib'), ('out.py', '../away.py'), ('keys.py', '.env')): os.symlink(t, f'{F}/{f}')
        if repo: git = lambda *a: subprocess.run(['git', '-C', F, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false', *a], check=True, capture_output=True); git('init', '-q'); git('add', '-A'); git('commit', '-qm', 'first')
        for f in ('CLAUDE.md', 'config.py', 'src/box.py', 'out.py', 'keys.py'):
            old = open(f'{F}/{f}').read(); new = old + 'More = 2\n'; open(f'{F}/{f}', 'w').write(new); s.tool(NOW - 20 * MIN, NOW - 19 * MIN, 'Edit', data=dict(filePath=f'{F}/{f}', oldString=old, newString=new, originalFile=old), file_path=f'{F}/{f}', old_string=old, new_string=new)
        s.say(NOW - 10 * MIN, 'Done.'); live(top + '/claude', s); store = ST.Store(); app = App(Home(top + '/claude', store=store), store, '', opener=False); app.tick(); q = dict(pid=short_id(app.works[0]['project']['key'])); d = app.changed(q)
        got = sorted((os.path.basename(f['path']), f['add'], f['rem']) for f in [*d['files'], *(f for t in d['tasks'].values() for f in t)]); check(f'files that were changed through a link, repository: {repo}', got == [('AGENTS.md', 1, 0), ('box.py', 1, 0), ('real_config.py', 1, 0)], got)
        t = app.project(q)['tasks'][0]['id']; c = app.code(dict(q, task=t)); check('and in the code of the task', (sorted(f['name'] for f in c['files']), c['outside']) == (['AGENTS.md', 'lib/box.py', 'real_config.py'], 1), (sorted(f['name'] for f in c['files']), c['outside']))
        l = app.codes.loose(app.works[0]['project']['key'], app.works, [], app.things); check('without a task it stands there too, and it opens', [(f['name'], app.thing(dict(id=f['work'], path=f['path']))['kind']) for f in sorted(l, key=lambda f: f['name'])] == [('AGENTS.md', 'MARKDOWN'), ('lib/box.py', 'TEXT'), ('real_config.py', 'TEXT')], l); store.db.close()
# nobody looks at the code any more: what was kept in memory for it goes
import tempfile; from agentview import codeview; from agentview.store import Store
with tempfile.TemporaryDirectory() as tmp:
    codes = codeview.CodeView(Store(tmp + '/db'), None); codes.names['x'] = 1; codes.look([]); check('memory is given back', not codes.names)
if bad: print('\n'.join(dict.fromkeys(bad))); sys.exit(1)
print('code: all right')
