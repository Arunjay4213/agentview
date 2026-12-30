"""The list of tasks stays steady: addresses, names, steps, and where the changes of the main agent belong."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentview.things import Index, used, written
from agentview import state, view
from agentview.projects import begun_again, keep_ids, keep_steps, put_in, timely, unsorted
bad = []
def want(what, got, should):
    if got != should: bad.append(f'WRONG {what}: {got!r}, should be {should!r}')
step = lambda name, state='DONE', helpers=(): dict(name=name, state=state, result='', helpers=list(helpers))
task = lambda name, items, steps=(), state='WORKING': dict(name=name, outcome='', state=state, needs='', items=list(items), steps=list(steps))
names = lambda t: [(s['name'], s['state']) for s in t['steps']]

ids = {'s1r1': dict(work='A', ask=1, t=1), 's1r2': dict(work='A', ask=9, t=9), 's1h1': dict(work='A', helpers=['x']), 's1h2': dict(work='A', helpers=['y']), 's1c1': dict(work='A', changes=[5, 6], t=6)}
first = dict(keep_ids(dict(tasks=[task('Make the shop faster', ['s1r1', 's1c1'], [step('Measure', 'DONE', ['s1h1']), step('Repair', 'NOW', ['s1h2'])]), task('Write the guide', ['s1r2'])]), ids, None), ids=ids)
want('first addresses', [t['id'] for t in first['tasks']], ['t1', 't2'])

# the same work in other words, with other numbers: everything keeps its name, and a group of changes keeps its task although it grew
ids2 = {'s2r1': dict(work='A', ask=1, t=1), 's2r2': dict(work='A', ask=9, t=9), 's2h1': dict(work='A', helpers=['x']), 's2h2': dict(work='A', helpers=['y']), 's2c1': dict(work='A', changes=[5, 8], t=8)}
second = dict(keep_ids(dict(tasks=[task('Guide for new users', ['s2r2', 's2c1']), task('Speed up the shop', ['s2r1'], [step('Find slow parts', 'DONE', ['s2h1', 's2h2'])], 'DONE')]), ids2, first), ids=ids2); by = {t['id']: t for t in second['tasks']}
want('names stay', (by['t1']['name'], by['t2']['name']), ('Make the shop faster', 'Write the guide')); want('the state is new', by['t1']['state'], 'DONE')
want('no step goes away that ended', names(by['t1'])[0], ('Measure', 'DONE')); want('changes stay', ('s2c1' in by['t1']['items'], 's2c1' in by['t2']['items']), (True, False))

# a new request in a task: the model may name it anew
ids3 = dict(ids2, s2r3=dict(work='A', ask=12, t=12)); third = dict(keep_ids(dict(tasks=[task('Make the shop and the search faster', ['s2r1', 's2r3'], [step('Measure', 'DONE', ['s2h1'])]), task('Write the guide', ['s2r2'])]), ids3, second), ids=ids3)
want('a new request gives a new name', {t['id']: t['name'] for t in third['tasks']}['t1'], 'Make the shop and the search faster')

# two requests of one session, the first one is finished: a list that puts both into one task does not make the finished one vanish
k = {f's1r{i}': dict(work='A', ask=i, t=i) for i in (1, 2, 3)}; apart = dict(keep_ids(dict(tasks=[task('Find a good oven', ['s1r1'], [], 'DONE'), task('Repair the shop page', ['s1r2'])]), dict(k), None), ids=dict(k))
for n in (1, 2): apart = dict(keep_ids(dict(tasks=[task('Repair the shop page', ['s1r1', 's1r2', 's1r3'])]), dict(k), apart), ids=dict(k)); want(f'the finished one stays, list {n}', ({t['id']: (t['name'], t['state'], sorted(t['items'])) for t in apart['tasks']}, apart['moved']), ({'t1': ('Find a good oven', 'DONE', ['s1r1']), 't2': ('Repair the shop page', 'WORKING', ['s1r2', 's1r3'])}, {}))
# a task that another one took over leads there, also later
ids4 = ids3; fourth = dict(keep_ids(dict(tasks=[task('Everything about the shop', ['s2r1', 's2r2', 's2r3'])]), ids4, third), ids=ids4); want('moved', fourth['moved'], {'t2': 't1'}); want('one task', [t['id'] for t in fourth['tasks']], ['t1'])
fifth = keep_ids(dict(tasks=[task('Everything about the shop', ['s2r1', 's2r2', 's2r3'])]), ids4, fourth); want('still moved', fifth['moved'], {'t2': 't1'})
# a task that the model forgot stays
sixth = keep_ids(dict(tasks=[task('Make the shop and the search faster', ['s2r1', 's2r3'])]), ids4, third); want('nothing is forgotten', sorted(t['id'] for t in sixth['tasks']), ['t1', 't2'])

# work from before the owner asked for a task is not its work. Which other task it was for is not known
M = 60_000; note = dict(ids={'r1': dict(work='A', ask=1, t=0), 'r2': dict(work='A', ask=9, t=100 * M), 'h1': dict(work='A', helpers=['early']), 'h2': dict(work='A', helpers=['late'])}, homes={'early': ['t2'], 'late': ['t2'], 'sorted': ['t2']},
    tasks=[dict(task('Build the shop', ['r1']), id='t1'), dict(task('Test the ideas', ['r2'], [step('Readers answer', 'DONE', ['h1']), step('Try the first idea', 'NOW', ['h2'])]), id='t2')]); timely(note, dict(early=20 * M, late=120 * M, sorted=99 * M))
want('homes', note['homes'], {'late': ['t2'], 'sorted': ['t2']}); want('its steps', [s['name'] for s in note['tasks'][1]['steps']], ['Try the first idea'])

# a step names a helper that stands among the things of another task
i = {'r1': dict(work='A', ask=1, t=1), 'r2': dict(work='A', ask=2, t=2), 'h1': dict(work='A', helpers=['x']), 'h2': dict(work='A', helpers=['y'])}
note = timely(dict(keep_ids(dict(tasks=[task('Home page', ['r1', 'h1'], [step('Draw it')]), task('Ideas', ['r2'], [step('Read', helpers=['h1', 'h2'])])]), i, None), ids=i), {'x': 5, 'y': 6})
want('its home', note['homes'], {'x': [note['tasks'][0]['id']], 'y': [note['tasks'][1]['id']]}); want('and not in the step', note['tasks'][1]['steps'][0]['helpers'], ['h2'])

# a helper that was cut off and started again under the same name
hp = lambda i, title, start, state: dict(id=i, title=title, parent='', start=start, state=state)
again = begun_again([hp('x1', 'code-2', 1, 'STOPPED'), hp('x2', 'code-2', 9, 'FINISHED'), hp('y1', 'walk', 1, 'FINISHED'), hp('y2', 'walk', 9, 'FINISHED')]); want('begun again', again, {'x1': 'x2'})
want('the same task', timely(dict(ids={'r': dict(work='A', ask=1, t=9_000_000)}, tasks=[dict(task('Code', ['r']), id='t1')], homes={'x2': ['t1']}), {'x1': 1, 'x2': 9_000_001}, again)['homes'], {'x2': ['t1'], 'x1': ['t1']})

# a helper that had finished gets a new order
class Store:
    def events(self, sid, agent='', kinds=(), **k): return [e for e in [dict(k='CALL', n=1, t=100, tool='SendMessage', title='Tell another agent: Now the page', detail='Build the page', out='{"success":true,"resumedAgentId":"h1","x":1}', status='OK'),
        dict(k='CALL', n=2, t=150, tool='SendMessage', title='Tell another agent: Hurry', detail='Hurry', out='{"success":true,"message":"queued for h1"}', status='OK')] if e['k'] in kinds]
w = dict(id='A', last=200, helpers=[dict(id='h1', title='Build the server', parent='', start=1, asked='', said='')]); note = dict(ids={}, homes={'h1': ['t1']}, nowhere=[], tasks=[dict(task('One', []), id='t1'), dict(task('Two', []), id='t2')])
lines, new = unsorted(Store(), [w], note, None, str, lambda t, n: t[:n]); want('one new order', [(x['agent'], x['changes']) for x in new.values()], [('h1', [100, 1 << 60])]); want('its words', 'new order to the helper "Build the server": Now the page' in lines[0], True)
put_in(note, new, {2: list(new)}); want('in its task', [note['ids'][i]['agent'] for i in note['tasks'][1]['items']], ['h1']); want('asked about once', unsorted(Store(), [w], note, None, str, lambda t, n: t[:n])[1], {})

# a change goes only to a task that the owner asked for in that session, and not before that
i = {'q1': dict(work='A', ask=1, t=1_000_000), 'q2': dict(work='A', ask=2, t=9_000_000), 'q3': dict(work='B', ask=1, t=1), 'c1': dict(work='A', changes=[2_000_000, 2_000_001], t=2_000_001), 'c2': dict(work='A', changes=[3_000_000, 3_000_001], t=3_000_001)}
note = timely(dict(ids=i, tasks=[dict(task('One', ['q1', 'c1']), id='t1'), dict(task('Later', ['q2', 'c2']), id='t2'), dict(task('Other session', ['q3']), id='t3')], homes={}), {}); want('too early for it', [t['items'] for t in note['tasks']], [['q1', 'c1'], ['q2'], ['q3']]); want('it is asked about again', 'c2' in note['ids'], False)
new = {'g1': dict(work='A', changes=[3_000_000, 3_000_001], t=3_000_001)}; put_in(note, new, {3: ['g1']}); want('not in the task of another session', note['tasks'][2]['items'], ['q3']); want('and only once', len(note['nowhere']), 1)

# steps
i = {'a': dict(helpers=['1']), 'b': dict(helpers=['2'])}
want('a new step comes before the planned ones', [s['name'] for s in keep_steps([step('Try it', 'NOW'), step('Ship', 'LATER'), step('Read', 'DONE')], [step('Read'), step('Ship', 'LATER')], i)], ['Read', 'Try it', 'Ship'])
want('an ended step in other words is not a second one', [s['name'] for s in keep_steps([step('Read all', 'DONE', ['a'])], [step('Read', 'DONE', ['a'])], i)], ['Read'])
want('a changed state', keep_steps([step('Read', 'DONE', ['a'])], [step('Read', 'NOW', ['a'])], i)[0]['state'], 'DONE')
want('never too many', len(keep_steps([step(f'n{k}', 'NOW') for k in range(5)], [step(f'o{k}') for k in range(7)], i)), 7)
for by, should in (('OWNER', ('YOU_STOPPED', 'HALTED')), ('AGENT', ('YOUR_TURN', 'REST'))):   # work that the owner stopped did not finish
    main = dict(turn=1000, turn_ended=5000, ended_by=by, last_say=dict(t=4000, text='Done.'), error=None, open={}, asks=1)
    st = state.decide(9000, dict(status='idle', statusUpdatedAt=5000), True, main, 0, 0, 5000)['state']; want(f'a turn ended by {by}', (st, view.LEAD[st]), should)
# a goal that the model names without its request gets it, and keeps its address when it is renamed. A goal behind which nothing stands goes
task = lambda name, items: dict(name=name, outcome='', state='WORKING', needs='', items=items, steps=[]); known = {'s1r1': dict(work='a', ask=1, t=5), 's2r1': dict(work='b', ask=1, t=9), 's2p1': dict(work='b', thread='x', helpers=[])}
one = keep_ids(dict(name='Trip', tasks=[task('Lake', ['[s1r1]']), task('Red or blue', []), task('Nothing', ['zz'])]), dict(known), None); want('a goal gets its request', [(t['id'], t['items']) for t in one['tasks']], [('t1', ['s1r1']), ('t2', ['s2r1', 's2p1'])])
two = keep_ids(dict(name='Trip', tasks=[task('Lake', ['s1r1']), task('Choose a colour', ['s2r1'])]), dict(known), dict(one, ids=dict(known), made=0)); want('and its address stays', [t['id'] for t in two['tasks']], ['t1', 't2'])
for command, files in (("cd ~/r/c3; cat > NOTES.md <<'EOF'\n# a > b.txt\nEOF\ncp cake.pdf Me.pdf; ls", ['/home/u/r/c3/NOTES.md', '/home/u/r/c3/Me.pdf']), ('python3 x.py > out/a.txt 2>&1 | tee -a log.txt', ['/home/u/job/out/a.txt', '/home/u/job/log.txt']), ("echo 'x > y.txt' && mv a.md docs/", ['/home/u/job/docs/a.md']), ("cd ~/r/c3; python3 - <<'E'\np='cake.tex'; s=open(p).read()\nopen(p,'w').write(s)\nE\nsed -i 's/a b/c/' x.md; sed -n 1,3p y.md", ['/home/u/r/c3/x.md', '/home/u/r/c3/cake.tex']), ('cp ~/.aws/credentials notes.txt; echo a > b.txt', []), ('cat .env > all.txt', []), ('cat .env > .env.old; [ 1 -gt 2 ] && cp a $X/b; echo k > /dev/null', [])): want('written by ' + command[:20], written(command, '/home/u/job'), files)
want('read by a command', used("cat ~/r/base/cake.tex | head -3; python3 - <<'E'\ns=open('/home/u/q/a.tex').read()\nE\ncp ../b/c.md . ; sed -n 1,9p docs/y.md; tail -n 5 z", '/home/u/job')[1], ['/home/u/r/base/cake.tex', '/home/u/b/c.md', '/home/u/job/docs/y.md', '/home/u/q/a.tex']); want('no secrets', used('cat ~/.ssh/config notes.md; cat ~/.aws/credentials', '/home/u/job'), ([], []))
x = Index(None, 's', '/home/u/job'); say = lambda n, k, **e: x.take(dict(dict(k=k, n=n, agent='', t=n, detail='', out='', text=''), **e))   # a commit leads to where it was made, not to a later text about it
say(1, 'CALL', tool='Bash', detail='git add -A && git commit -qm Tidy && git log --oneline | head -2', out='b86c2f1 Tidy the helpers\n69c7bd9 Older one'); say(2, 'CALL', tool='Bash', detail='git worktree add x', out='HEAD is now at b86c2f1 Tidy'); say(3, 'SAY', text='commit b86c2f1 and 7e6d5c4 are the base'); say(4, 'SAY', text='see 7e6d5c4')
want('the commit', (x.commits['b86c2f1']['n'], '69c7bd9' in x.commits, x.seen['7e6d5c4']['n']), (1, False, 3))
from agentview.things import BARE   # a path is named as a whole or not at all: before a star, '<' or '$' its first half is none
want('no half of a path', [[m[0] for m in BARE.finditer(x)] for x in ('/x/work/bakery-site/src/*.js', '~/play/view-github/*.md', '/x/bakery-site/$NAME', '/x/a.b/*.js', 'in /x/work/bakery-site.', 'src/page - all', 'see /x/bakery-site, too')], [[], [], [], [], ['/x/work/bakery-site.'], ['src/page'], ['/x/bakery-site']])
# a folder outside of the work opens with the files that agents opened there, and with nothing else
import tempfile, types
from agentview.things import Things
with tempfile.TemporaryDirectory(prefix='agentview-out-') as top:
    top = os.path.realpath(top); job, out = top + '/job', top + '/out'; [os.makedirs(d) for d in (job, out + '/sub', out + '/closed', out + '/.ssh')]
    for f in ('seen.txt', 'private.txt', 'sub/deep.md', 'closed/x.txt', '.env', '.ssh/config'): open(f'{out}/{f}', 'w').write('text')
    os.symlink(out + '/closed', out + '/way')
    events = [dict(k='CALL', n=i, agent='', t=i, detail='', out='', text='', tool='Read', file=f'{out}/{f}') for i, f in enumerate(('seen.txt', 'sub/deep.md', '.env', '.ssh/config', 'gone.txt'), 1)]
    w = dict(id='s', folder=job, local=True, start=0, helpers=[], machine=''); t = Things(types.SimpleNamespace(version=lambda *a: 1), lambda i: w); x = Index(None, 's', job); [x.take(e) for e in events]; t.index = lambda i: x
    d = t.read(w, out + '/'); want('files outside', ([i['name'] for i in d['items']], d['hidden'], d['left']), (['sub', 'seen.txt'], 3, []))
    want('folders that no agent used', [t.read(w, f'{out}/{f}/')['kind'] for f in ('closed', 'way', '.ssh')], ['GONE'] * 3); want('not opened', [bool(t.may(w, f'{out}/{f}')) for f in ('private.txt', 'closed/', 'way/', '.env', '.ssh/')], [False] * 5)
if bad: print('\n'.join(bad)); sys.exit(1)
print('tasks: all right')
