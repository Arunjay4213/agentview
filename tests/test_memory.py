"""What stays in memory: a collector runs for weeks beside other programs, so what is held for the same answer counts. Invented records."""
import gc, gzip, json, os, sys, tempfile, time, tracemalloc, weakref
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import code as C, codeview, remote
from agentview.store import Store
from agentview.things import Index
bad = []; check = lambda what, ok, got='': ok or bad.append(f'WRONG {what}: {str(got)[:600]}')

# -- a long session is read in parts
s = Store(); word = lambda i: f'{i:05d} ' + 'some words of a long answer ' * 70
for i in range(2500): s.put('W', dict(agent='' if i % 3 else 'a1', n=i, t=1000 + i // 3, k='CALL' if i % 2 else 'SAY', text=word(i)))
s.put('OTHER', dict(agent='', n=1, t=1500, k='CALL', text='not of this session')); s.flush()
want = [(a, n, q, b) for a, n, q, b in s.rows("select agent, n, seq, body from event where sid='W' and seq>=? order by seq", 900)]; check('all events after a number, in their order', [*s.through('W', 'seq', 900)] == want)
want = s.rows("select agent, n, seq, body from event where sid='W' and k='CALL' and t>=? order by t", 1200); check('all calls after a moment, in their order', [*s.through('W', 't', 1200, "and k='CALL'")] == want and len(want) == 950, len(want))
check('nothing is there', [*s.through('W', 'seq', 1 << 40)] == [] == [*s.through('NONE', 't', 0)]); del want
tracemalloc.start(); Index(s, 'W', '/p').read(); most = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
check('a long session is never in memory as a whole', most < 2_500_000, f'{most / 1e6:.1f} MB for 5 MB of events')

# -- the files that a session names: its commands are read one after the other
s = Store(); call = lambda i, name: dict(agent='', n=i, t=i, k='CALL', tool='Bash', status='OK', cwd='/p', detail=f'python3 {name} # ' + word(i))
for i in range(1000): s.put('W', call(i, f'src/bake{i % 50}.py'))
s.flush(); named = C.Named(s, dict(id='W', folder='/p'), lambda *a: None); tracemalloc.start(); named.read(time.time() - 1); check('it stops at its time', not named.told and len(named.todo) == 1000, len(named.todo))
s.put('W', call(7, 'src/late.py')); s.flush()   # written again while it waits
named.read(); most = tracemalloc.get_traced_memory()[1]; tracemalloc.stop(); check('all files are known, also of a command that was written again', all(named.names(f'/p/src/{x}.py') for x in ('bake0', 'bake49', 'late')) and not named.names('/p/src/other.py') and not named.todo, [*named.told])
check('the commands of a session are never in memory as a whole', most < 1_000_000, f'{most / 1e6:.1f} MB for 2 MB of commands')

# -- an answer goes out part by part
d = dict(files=[dict(name='a.py', after='x = "\u2713 \U0001f950"\n' * 20_000) for _ in range(20)], none=[], around=[1, 'two'], cut=False, steps=dict(t1=[1])); same = json.dumps(d, ensure_ascii=False).encode()
for x in (d, {}, None, dict(bad='\ud83c')): check('the answer is the same JSON', gzip.decompress(remote.zipped(x)) == json.dumps(x, ensure_ascii=False).encode('utf-8', 'replace'), str(x)[:100])
tracemalloc.start(); remote.zipped(d); most = tracemalloc.get_traced_memory()[1]; tracemalloc.stop(); check('a large answer is never one text', most < .5 * len(same), f'{most / 1e6:.1f} MB for {len(same) / 1e6:.1f} MB')

# -- the lines in one piece, and the lines that a file ever had as numbers
texts = ['a\n\nb', 'a\nbread \u2713\n\nb', 'cut \ud83c\nbread \u2713\nb\nb', '', 'b']; ls = C.Lines(); kept = [*map(ls.keep, texts)]; between = lambda a, b: C.changes(ls.marks(a), ls.marks(b)); rows = C.fold(C.weave(kept, between, ls.marks)); ls.close()
check('a text comes back from its lines', [*map(ls.text, kept)] == texts, [*map(ls.text, kept)]); want = [tuple(x) for x in C.weave(texts)]; check('all lines that a file ever had come back', C.unfold(rows, ls.all) == want, (C.unfold(rows, ls.all), want))

# -- a project whose files were read: each text is held once, as the lines that all of its files share
FOLDERS, FILES = 8, 12
class Rows:
    def __init__(self, calls): self.calls = [('', c['n'], 0, json.dumps(c)) for c in calls]
    def through(self, *_): return self.calls
    def rows(self, q, *_): return [(a, n, b) for a, n, _, b in self.calls] if 'from event' in q else []
body = lambda d, f, v: ''.join(f'def job_{f}_{i}(oven, flour):\n    return bake(oven, flour * {i + v}, name="loaf {i} of {f}")\n' for i in range(40))
def write(n, d, f, v): return dict(n=n, t=n * 1000, end=n * 1000 + 10, k='CALL', tool='Bash', status='OK', title='write', detail=f"cat > /p/tree{d}/file{f}.py <<'E'\n{body(d, f, v)}E\necho done")
calls = [write(1 + v * 1000 + d * 50 + f, d, f, v) for v in range(3) for d in range(FOLDERS) for f in range(FILES)]; paths = sorted(f'/p/tree{d}/file{f}.py' for d in range(FOLDERS) for f in range(FILES)); size = sum(len(c['detail']) for c in calls); claim = dict(id='t1', title='Bake', agents=[], spans=[], placed=[], steps=[], lost=[], papers=[]); rows = Rows(calls)
with tempfile.TemporaryDirectory() as tmp:
    codes = codeview.CodeView(Store(tmp + '/db'), None); codes.around = lambda *a: ([], []); C.git = lambda *a, **k: None
    def read():
        p = C.Project(rows, [dict(id='W', folder='/p')], lambda w, path, since: p and [], lambda *a: None, 0); return p, ['/p'], paths   # `p and`: as in CodeView.build(), the function names its own project
    first = codes.task_of(read(), [claim], 't1'); tracemalloc.start(); made = read(); d = codes.task_of(made, [claim], 't1'); again = codes.task_of(made, [claim], 't1'); check('the same answer, also a second time', first == d == again and len(d['files']) == len(paths), len(d['files']))
    gc.disable(); gone = weakref.ref(made[0]); other = read(); codes.task_of(other, [claim], 't1'); made = other; del other; check('an older reading of a project goes at once when a newer one is there', gone() is None); gc.enable()
    del first, d, again; held = tracemalloc.get_traced_memory()[0]; tracemalloc.stop()
    check('what is held for a project that was read', held < 3.5 * size, f'{held / 1e6:.2f} MB, and its commands have {size / 1e6:.2f} MB')

    # -- the words of the files around
    os.makedirs(tmp + '/p'); text = '\n'.join(f'word_{i} = other_{i}' for i in range(1500)); tracemalloc.start(); had = tracemalloc.get_traced_memory()[0]
    for i in range(40): open(f'{tmp}/p/f{i}.py', 'w').write(text)
    for path, st in C.walk(tmp + '/p'): codes.words_of(path, st)
    held = tracemalloc.get_traced_memory()[0] - had; tracemalloc.stop(); check('the words of a file take little more room than the file', len(codes.names) == 40 and held < 1.3 * 40 * len(text), f'{held / 1e6:.2f} MB, and the files have {40 * len(text) / 1e6:.2f} MB')

    # -- a new session makes a new key for the same project
    now = time.time() * 1000; old, new, other = ('/p', 'one'), ('/p', 'one', 'two'), ('/q', 'three')
    codes.held = {old: (now - 200_000, None, [], []), other: (now - 200_000, None, [], []), new: (now - 100_000, None, [], [])}; codes.asked = {old: now - 30_000, new: now}; codes.wanted = {old: [1], new: [2]}
    codes.look([]); check('somebody still asks for the older one', set(codes.held) == {old, new, other}, codes.held)
    codes.asked[old] = now - 90_000; codes.look([]); check('the older one goes a minute after the last question', set(codes.held) == {new, other} and set(codes.wanted) == {new}, codes.held)
    codes.names['x'] = 1; codes.held = {k: (now - codeview.UNUSED_MS - 1, *x[1:]) for k, x in codes.held.items()}; codes.look([]); check('memory is given back', not codes.held and not codes.names, codes.held)

    # -- the lists of commits: the time in their names moves on with the work
    codes.copies.gits = {('/p', 1, 'HEAD'): (time.time() - 100, []), ('/p', 2, 'HEAD'): (time.time(), [])}; codes.copies.squeeze(); check('an old list of commits goes', [*codes.copies.gits] == [('/p', 2, 'HEAD')], codes.copies.gits)
if bad: print('\n'.join(bad)); sys.exit(1)
print('memory: all right')
