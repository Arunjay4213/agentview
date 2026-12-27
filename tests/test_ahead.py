#!/usr/bin/env python3
"""What is ready before the owner opens a page: the tasks of the open projects, the one that needs the owner first, and the main pieces of their code. And how code is cut into pieces for that."""
import json, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import pieces as P, projects, records as R
from agentview.app import App
from agentview.codeview import sig_of
from agentview.sources import Home
from agentview.store import NotThere, Store
from agentview.thinker import AWAY_MS, Thinker
bad = []; now = lambda: int(time.time() * 1000)
def want(what, got, right=True): got == right or bad.append(f'WRONG {what}: {got!r}, not {right!r}')
def names(path, text): return [(n, i, j) for n, _, i, j in P.cut(path, text)]

# ---- pieces
PY = 'import os\n\nRATE = 2\n\nclass Till:\n    """Counts."""\n    open = 1\n\n    @property\n    def sum(self):\n        return 1\n\n    async def close(self):\n        return (\n            2)\n\ndef run():\n    return Till()\n'
want('python', names('a.py', PY), [('RATE', 2, 2), ('Till', 4, 7), ('Till.sum', 8, 10), ('Till.close', 12, 14), ('run', 16, 17)])
want('python that this version cannot read', names('a.py', PY.replace('RATE = 2', 'RATE = [secret removed]2)')), [('Till', 4, 7), ('Till.sum', 8, 10), ('Till.close', 12, 14), ('run', 16, 17)])
RS = 'use std::io;\n\n/// Counts.\npub struct Till { a: u8 }\n\nimpl<T: Copy> Read for Till<T> {\n    // one\n    fn sum(&self) -> u8 {\n        if self.a > 0 { 1 } else { 2 }\n    }\n\n    pub(crate) async fn close(\n        &self,\n        why: &str,\n    ) -> io::Result<()> {\n        Ok(())\n    }\n    fn a(&self) {}\n    fn b(&self) {}\n}\n\n#[inline]\nfn run() { print!("}"); }\n'
want('rust', names('a.rs', RS), [('Till', 2, 3), ('Till.sum', 6, 9), ('Till.close', 11, 16), ('Till.a', 17, 17), ('Till.b', 18, 18), ('run', 21, 22)])
JS = "import x from 'y';\nexport const tile = (p, q) => {\n  return `}${p}`;\n};\nexport async function load(a) {\n  await a;\n}\nclass Box {\n  constructor(a) {\n    this.a = a;\n  }\n\n  #open(b) {\n    return b;\n  }\n  get size() {\n    return 1;\n  }\n  c() { return 1; }\n  d() { return 2; }\n\n  e() { return 3; }\n}\n"
want('javascript', names('a.js', JS), [('tile', 1, 3), ('load', 4, 6), ('Box', 7, 7), ('Box.constructor', 8, 10), ('Box.#open', 12, 14), ('Box.size', 15, 17), ('Box.c', 18, 18), ('Box.d', 19, 19), ('Box.e', 21, 21)])
CU = '#include "a.h"\n\nnamespace loom {\n\ntemplate <typename T, int N>\n__launch_bounds__(256, 2)\n__global__ void add_rows(const T* in,\n                          T* out) {\n  if (N) { out[0] = in[0]; }\n}\n\nstatic inline int slots(int n) { return n; }\n\n}  // namespace loom\n'
want('cuda', [n for n, *_ in names('a.cu', CU)], ['add_rows', 'slots'])
want('a line for the compiler does not cut a function', names('b.cu', 'void sum(int* a) {\n#pragma unroll\n  for (int t = 0; t < 8; ++t) {\n    a[t] = t;\n  }\n}\n\n#define N 4\nvoid add() {\n  sum(0);\n}\n#endif\n'), [('sum', 0, 5), ('add', 8, 10)])
want('a short script is one piece', names('a.py', 'A = 1\nB = 2\nprint(A)\n' * 9), []); want('a document has its sections', names('a.md', '# One\n\n```\n# no\n```\n## Two\ntext\n'), [('One', 0, 4), ('Two', 5, 6)])
def file(name, before, after, came, went=(), t=1): return dict(name=name, path='/x/' + name, before=before, after=after, came=[[*c, 0] for c in came], went=[[*c, 0] for c in went], kind='CODE', steps=[dict(k=0, by=[dict(work='s', agent='', t=t)])], new=not before)
got = P.changed([file('a.py', PY.replace('return 1', 'return 0'), PY, [(10, 1)], [(10, 1)]), file('test_a.py', '', 'def test_a():\n' + '    assert 1\n' * 12, [(0, 13)]), file('b.py', '', PY, [(0, 17)])])
want('only what changed is a piece', [(x['name'], x['plus'], x['minus']) for x in got if x['file'] == 'a.py'], [('Till.sum', 1, 1)]); want('a test does not stand before the code', got[0]['file'], 'b.py')
# the empty end after the last line feed is no line, here and in the page
MD = '# Good\nfine\n'; want('new lines are counted as people do', [[(x['name'], x['plus']) for x in P.changed([file(n, '', t, [(0, t.count('\n') + 1)])])] for n, t in (('a.md', MD), ('a.sh', 'a\nb\n'), ('b.py', 'def a():\n    return 1\n'))], [[('Good', 2)], [('a.sh', 2)], [('a', 2)]])
if shutil.which('node'): want('the page cuts a document the same way', json.loads(subprocess.run(['node', '--input-type=module', '-e', "const { cut } = await import(process.argv[1]); console.log(JSON.stringify(cut(null, process.argv[2], 'a.md').pieces.map(p => [p.name, p.start, p.end])))", os.path.dirname(os.path.abspath(__file__)) + '/../page/code/cut.js', MD], capture_output=True, text=True).stdout or '0'), [['Good', 0, 1]])

CSS = ':root { --a: 1; }\n' * 300; sheet = file('style.css', CSS.replace('1', '2'), CSS, [(0, 300)], [(0, 300)])
LONG = 'def a():\n' + '    x = 1\n' * 12 + 'def b():\n' + '    x = 1\n' * 12 + 'def c():\n' + '    x = 1\n' * 12
want('a style sheet does not stand for a task about code', 'style.css' in [x['file'] for x in P.changed([sheet, file('c.py', '', LONG, [(0, 39)])])], False); want('but it does when nearly only it changed', [x['file'] for x in P.changed([sheet])], ['style.css'])

# ---- ahead of the owner
class Model:
    """Answers in the form that is asked for, and remembers what it was asked."""
    calls = tokens = asked = 0; parallel = 1
    def __init__(self): self.log = []
    def __call__(self, system, text, schema, *a, **k):
        self.log.append(next(iter(schema['properties']))); self.calls += 1
        if 'main' in schema['properties']: return dict(about='It counts.', main=[dict(id='p1', say='It adds the tax.', lines=[])])
        if 'parts' in schema['properties']: return dict(parts=[])
        raise RuntimeError('not asked for here')
with tempfile.TemporaryDirectory() as tmp:
    root = f'{tmp}/claude'; ss = {}
    for i, n in enumerate(('rests', 'works', 'asks')):
        F = f'{tmp}/{n}'; os.makedirs(F + '/.git'); s = ss[n] = Session(root, F); t0 = now() - (30 + i) * MIN; s.ask(t0, f'Count the {n}.'); s.tool(t0 + 1000, t0 + 1500, 'Write', 'ok', dict(filePath=F + '/till.py', type='create', content=PY), file_path=F + '/till.py', content=PY); open(F + '/till.py', 'w').write(PY)
        if n == 'asks': s.say(t0 + MIN, 'Shall I count twice?')
        elif n == 'rests': s.say(t0 + MIN, 'It counts.')
        live(root, s, status='busy' if n == 'works' else 'idle', name=n)
    store = Store(f'{tmp}/db'); store.set('small model', 'on'); store.set('looked', now() - 5 * MIN); model = Model(); th = Thinker(store, model, looked=lambda: 0); app = App(Home(root, store=store), store, '', th, opener=False)
    th.consider = lambda *a, **k: None
    while not app.works or app.home.unread: app.tick()
    keys = {os.path.basename(g['works'][0]['folder']): g['key'] for g in projects.group(app.works)}; name = {v: k for k, v in keys.items()}
    for w in app.works:
        if os.path.basename(w['folder']) == 'asks': w['decision'] = dict(w['decision'], state='NEEDS_YOU')
        store.set_note(w['id'], 'BOARD', now(), w['tip'], dict(tip=[w['tip'], 0, w['decision']['state']], title='Counting', headline='It counts', goal='', now='', next='', threads=[]))
    due = [name[k] for k, *_ in th.projects_due(app.works, now(), page_open=False)]
    want('all open projects get their tasks without a page, the one that needs the owner first', due, ['asks', 'works', 'rests'])
    busy = next(w for w in app.works if w['folder'].endswith('works')); busy['tip'] += 9; busy['last'] += 9
    want('work in progress is not read again at once while nobody looks', th.wants(busy, now() + 2 * MIN, False), []); want('but after a while', th.wants(busy, now() + AWAY_MS + MIN, False), ['BOARD'])
    want('no code is described before the tasks are named', list(th.code_due(app.works, now(), False)), [])
    for n, k in keys.items():
        w = next(w for w in app.works if w['folder'].endswith(n)); e = store.events(w['id'], agent='', kinds=(R.ASK,))[0]
        store.set_note(k, 'TASKS', now(), 0, dict(name=n, about='', now='', next='', ids=dict(a=dict(work=w['id'], ask=e['n'], t=e['t'])), tip=[], tasks=[dict(id='t1', name='Count', outcome='It counts', state='DONE', needs='', items=['a'], steps=[dict(name='Count', result='Done.', state='DONE', helpers=[])])]))
    want('then all of them, in the same order', [name[k] for k, *_ in th.code_due(app.works, now(), False)], ['asks', 'works', 'rests'])
    k = keys['asks']; th.code(k, 5, now()); q = dict(pid=projects.short_id(k), task='t1'); asked = len(model.log); d = app.code(q)
    want('the main piece is there when the task is opened', (d['chosen'], d['writing'], d['main'][0]['say'], d['about']), (True, False, 'It adds the tax.', 'It counts.')); want('nothing is asked again', len(model.log), asked)
    want('it says where the piece stands', (d['main'][0]['file'], d['files'][0]['after'].split('\n')[d['main'][0]['now'][0]][:3]), ('till.py', '   ' if '.' in d['main'][0]['name'] else d['files'][0]['after'].split('\n')[d['main'][0]['now'][0]][:3]))
    want('the same version is not sent twice', 'files' in app.code(dict(q, have=d['rev'])), False); want('another one is', 'files' in app.code(dict(q, have='old'))); want('the version is that of its files', d['rev'], sig_of(d['files']))
    part = app.code(dict(q, part='1')); want('the first part has the text of the files with a main piece', [bool(f['after']) != bool(f.get('unread')) for f in part['files']], [True] * len(part['files']))
    try: app.code(dict(q, task='t99')); bad.append('a task that is not there is answered')
    except NotThere: pass
print('ahead: all right' if not bad else '\n'.join(bad)); sys.exit(bool(bad))
