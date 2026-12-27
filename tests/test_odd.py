#!/usr/bin/env python3
"""Records of a form that nobody expects. Sessions with random faults in their files (other types, missing fields, nesting, very long texts, half lines) stand beside a healthy one, which must stay live and show its new question.
python3 tests/test_odd.py [seconds] [seed]: runs until the time is over, 12 seconds without a number. One seed gives the same faults again."""
import contextlib, copy, io, json, os, random, shutil, sys, tempfile, time, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, iso, live
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
SECONDS, SEED = float((sys.argv[1:2] or [12])[0]), int((sys.argv[2:3] or [time.time() * 1000 % 1e6])[0]); R = random.Random(SEED); BESIDE = 40; Q = 'May I delete the old backups?'; bad = []; tmp = tempfile.mkdtemp(); os.environ['AGENTVIEW_STATE'] = tmp

def nested(b, n): return b.replace(b'"DEEP%d"' % n, b'[{"a":' * n + b'1' + b'}]' * n)
ODD = [None, True, False, 0, -1, 5, 2.5, 1e999, float('nan'), 10 ** 30, -10 ** 15, '', 'x', '5', '/x\0y', 'half \ud83d', [], [1], ['x'], [None], [[]], {}, {'a': 1}, {'text': 'x'}, {'type': 'text', 'text': 5}, [{'type': 'tool_use'}], [{'type': 'tool_result', 'content': 5}], '0001-01-01T00:00:00Z', '9999-12-31T23:59:59Z', '<task-notification><task-id>a1</task-id></task-notification>']
odd = lambda: copy.deepcopy(R.choice(ODD)) if R.random() < .93 else R.choice((lambda: 'long words ' * 30_000, lambda: 'y' * 300_000, lambda: 'DEEP30', lambda: 'DEEP450', lambda: '\n'.join(['# line'] * 20_000)))()

def places(x, at=()):
    """Every value in a record, as the way to it."""
    for k in x if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else (): yield (*at, k); yield from places(x[k], (*at, k))
def spoil(x):
    """One fault in a record."""
    ways = list(places(x))
    if not ways: return odd()
    way = R.choice(ways); box = x
    for k in way[:-1]: box = box[k]
    k = way[-1]; do = R.random()
    if do < .15: del box[k]
    elif do < .25: box[k] = [box[k]] if R.random() < .5 else {'text': box[k]}
    elif do < .32 and isinstance(box, dict): box[R.choice(['type', 'content', 'id', 'name', 'status', k + 'X'])] = box.pop(k)
    else: box[k] = odd()
    return x
def spoil_bytes(b):
    """One fault in the bytes: a half line, a hole, letters that are none, two records in one line."""
    i = R.randrange(len(b) + 1); return R.choice((lambda: b[:i], lambda: b[:i] + b'\n' + b[i:], lambda: b[:i] + bytes(R.randrange(256) for _ in range(9)) + b[i:], lambda: b[:i] + b[i + R.randrange(1, 60):], lambda: b.replace(b'\n', b'', 1), lambda: b'\xef\xbb\xbf' + b, lambda: b[:i] + b'\0' * 50 + b[i:], lambda: b + b'[' * 100_000 + b'\n', lambda: b.replace(b'\n', b'\r\n')))()

HELPERS = 'a1', 'a2'
def records(s):
    """A session with one record of every kind that Agentview reads: (its records, {subagent: its records}, {subagent: the facts about it}, its live file)."""
    at = lambda m: iso(NOW - int(m * MIN)); n = [0]
    def rec(m, type, **k): n[0] += 1; return dict(s.head, type=type, uuid=f'u{n[0]}', timestamp=at(m), **k)
    def say(m, text): return rec(m, 'assistant', message=dict(role='assistant', model='claude-opus-5-6', stop_reason='end_turn', content=[dict(type='thinking', thinking='I think about the colour of the fence.'), dict(type='text', text=text)]))
    def tool(m, name, out='ok', data=None, **i):
        n[0] += 1; k = f'toolu_{n[0]}'; got = rec(m - .1, 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=k, content=out, is_error=False)]), toolUseResult=data or dict(stdout='ok', interrupted=False))
        return [rec(m, 'assistant', message=dict(role='assistant', model='claude-opus-5-6', stop_reason='tool_use', content=[dict(type='tool_use', id=k, name=name, input=i)])), got]
    F = s.head['cwd']; patch = [dict(oldStart=1, oldLines=1, newStart=1, newLines=2, lines=['-a', '+b', '+c'])]; note = lambda k, a: f'<task-notification>\n<task-id>{a}</task-id>\n<tool-use-id>{k}</tool-use-id>\n<status>completed</status>\n<summary>Agent "x" completed (exit code 0)</summary>\n<result>Done</result>\n</task-notification>'
    ask = lambda m, text, **k: rec(m, 'user', message=dict(role='user', content=text), **(k or dict(origin=dict(kind='human'), promptSource='typed', permissionMode='default')))
    rs = [dict(type='custom-title', sessionId=s.id, customTitle='odd'), dict(type='ai-title', sessionId=s.id, aiTitle='Paint the fence'), ask(60, 'Read BRIEF.md and paint the fence.'), *tool(59, 'Read', '1\t# Paint the fence\nIt must be green and it must last.', dict(type='text', file=dict(filePath=F + '/BRIEF.md', content='# Paint the fence\nIt must be green and it must last.')), file_path=F + '/BRIEF.md'),
          *tool(58, 'Write', data=dict(type='create', filePath=F + '/fence.py', content='a = 1\n', structuredPatch=[], originalFile=None), file_path=F + '/fence.py', content='a = 1\n'), *tool(57, 'Edit', data=dict(filePath=F + '/fence.py', oldString='a', newString='b', originalFile='a = 1\n', structuredPatch=patch), file_path=F + '/fence.py', old_string='a', new_string='b'),
          *tool(56, 'Bash', '3 passed, 1 failed', command='pytest -q | tail -3', description='Run the tests'), *tool(55, 'Bash', 'started', dict(backgroundTaskId='b1'), command='sleep 900', description='Wait', run_in_background=True), *tool(54, 'TodoWrite', todos=[dict(content='Paint', activeForm='Painting', status='in_progress')]), *tool(53, 'TaskCreate', 'Task #1 created', dict(task=dict(id='1', subject='Paint')), subject='Paint'), *tool(52, 'TaskUpdate', 'Updated', dict(taskId='1', statusChange={'from': 'pending', 'to': 'completed'}), taskId='1', status='completed'),
          *(a := tool(50, 'Agent', 'It is dry.', dict(agentId='a1', status='completed', content=[dict(type='text', text='It is dry.')]), description='Look at the paint', prompt='Look at the paint.')), *(b := tool(49, 'Task', 'started', dict(agentId='a2', status='async_launched'), description='Buy paint', prompt='Buy paint.')), *tool(48, 'Workflow', 'started', dict(runId='wf_1', taskId='w1', status='async_launched'), script='export const meta = {\n  name: "paint",\n  description: "Paint all",\n}'),
          rec(47, 'user', origin=dict(kind='task-notification'), message=dict(role='user', content=note(b[0]['message']['content'][0]['id'], 'a2'))), rec(46, 'attachment', attachment=dict(type='queued_command', prompt='Use green.', origin=dict(kind='human'), commandMode='prompt')), rec(45, 'queue-operation', operation='enqueue', content='And blue.'), ask(44, 'And blue.', origin=dict(kind='human'), promptSource='queued'), rec(43, 'user', origin=dict(kind='peer'), message=dict(role='user', content='Another Claude session sent a message: hello')),
          *tool(42, 'AskUserQuestion', 'answered', dict(answers={'Which colour?': 'Green'}), questions=[dict(question='Which colour?', header='Colour', options=[dict(label='Green', description='Like grass'), dict(label='Blue', description='')], multiSelect=False)]), *tool(41, 'ExitPlanMode', 'approved', plan='# Plan\nPaint.'), *tool(40, 'mcp__x__make_it', dict=dict(a=1), content=['x'], edits=['y']), *tool(39, 'SendMessage', to='a2', summary='go on', message='Buy more.'), *tool(38, 'TaskStop', data=dict(task_id='b1'), task_id='b1'), *tool(37, 'Read', [dict(type='image', source=dict(type='base64', media_type='image/png', data='aGk='))], file_path=F + '/x.png'),
          rec(36, 'user', isCompactSummary=True, message=dict(role='user', content='This session is being continued.')), rec(35, 'system', subtype='away_summary', content='It paints.'), rec(34, 'system', subtype='api_error', error=dict(message='Overloaded'), retryAttempt=1), rec(33, 'assistant', isApiErrorMessage=True, error='rate_limit', message=dict(role='assistant', model='<synthetic>', content=[dict(type='text', text='Limit reached')])), rec(32, 'user', message=dict(role='user', content='[Request interrupted by user]')), dict(type='file-history-delta', trackingPath=F + '/fence.py', backup=dict(backupFileName='x@v1', backupTime=at(57))),
          ask(31, 'Go on.'), say(30, 'The fence is green.\n\nShall I paint the gate too?'), rec(29.9, 'system', subtype='turn_duration', durationMs=5, pendingBackgroundAgentCount=0, pendingWorkflowCount=0), *([] if R.random() < .5 else tool(28, 'Bash', command='rm -rf old', description='Clean')[:1])]
    helper = lambda m, id: [dict(x, isSidechain=True, agentId=id) for x in (rec(m, 'user', message=dict(role='user', content=f'Do {id}.')), *tool(m - 1, 'Bash', command='ls'), say(m - 2, 'It is done.'))]
    meta = {x: dict(agentType='general-purpose', description=f'Do {x}', toolUseId=y[0]['message']['content'][0]['id'], spawnDepth=1, isBuiltIn=True) for x, y in zip(HELPERS, (a, b))}; meta['a2']['parentAgentId'] = R.choice(['a1', 'a2', 'nobody'])
    if R.random() < .3: meta['a1']['parentAgentId'] = 'a2'
    return rs, {'a1': helper(50, 'a1'), 'a2': helper(49, 'a2')}, meta
def write(root, i):
    """Writes one session with one to three faults. Returns what was done, to see it again."""
    d = f'{tmp}/f{i % 7}'; s = Session(root, d, R.choice(['cli', 'cli', 'cli', 'sdk-py'])); rs, helpers, metas = records(s); live(root, s, status=R.choice(['idle', 'busy', 'waiting']), name='odd', source=R.choice(['user', 'derived', 'auto']), waitingFor='permission prompt', tmux='x:0.0 %9', updatedAt=NOW)
    base = s.f.name[:-6] + '/subagents'; os.makedirs(base); lf = f'{root}/sessions/{s.id[:8]}.json'; files = {s.f.name: rs, lf: [json.load(open(lf))]}
    for a in HELPERS: files[f'{base}/agent-{a}.jsonl'] = helpers[a]; files[f'{base}/agent-{a}.meta.json'] = [metas[a]]
    for _ in range(R.choice((1, 1, 2, 3))):
        f = R.choice([s.f.name] * 5 + [lf] * 3 + list(files)); l = files[f]; j = R.randrange(len(l))
        for _ in range(R.choice((1, 1, 1, 3))): l[j] = spoil(l[j])
        if R.random() < .1: l.insert(R.randrange(len(l) + 1), odd())
        if R.random() < .1: R.shuffle(l)
    for f, l in files.items():
        b = b''.join(json.dumps(x).encode() + b'\n' for x in l)
        b = nested(nested(b, 30), 450)
        with open(f, 'wb') as h: h.write(spoil_bytes(b) if R.random() < .06 else b)
    if R.random() < .1: os.unlink(lf); os.utime(s.f.name, (NOW / 1000 - 5 * 86400,) * 2)   # an older session, of which only the beginning is read
def strict(x): raise ValueError(f'{x} is no JSON')
def look(a, what):
    err = io.StringIO(); t = time.time()
    with contextlib.redirect_stderr(err):
        try: a.tick(); a.problem = None
        except Exception as e: bad.append(f'{what}: the page stands still, {type(e).__name__}: {e}'[:200]); said.append(traceback.format_exc()[-900:])
    if err.getvalue(): said.append(err.getvalue()[-900:])
    slow.append(time.time() - t)

begun, n, slow, said, left = time.time(), 0, [], [], []
while time.time() - begun < SECONDS and len(bad) < 5:
    root = f'{tmp}/c{n}'; good = Session(root, f'{tmp}/good'); good.title('custom-title', 'good'); good.ask(NOW - 60 * MIN, 'Keep the house in order.'); good.say(NOW - 50 * MIN, 'It is in order.'); live(root, good, name='good', source='user'); [write(root, i) for i in range(BESIDE // 2)]
    store = Store(); store.set('looked', NOW - 90 * MIN); a = App(Home(root, store=store), store, '', opener=False); a.may_open = False; what = f'seed {SEED}, round {n}'; look(a, what)
    while a.home.unread and len(slow) < 9999: look(a, what)
    [write(root, i) for i in range(BESIDE // 2)]; good.tool(NOW - 2 * MIN, None, 'AskUserQuestion', questions=[dict(question=Q, header='Backups', options=[dict(label='Yes', description=''), dict(label='No', description='')], multiSelect=False)]); live(root, good, status='waiting', name='good', source='user', waitingFor='input needed'); look(a, what)
    while a.home.unread and len(slow) < 9999: look(a, what)
    try: d = json.loads(a.body.encode(), parse_constant=strict)
    except ValueError as e: bad.append(f'{what}: the browser cannot read the picture, {e}'); d = json.loads(a.body)
    if [x['title'] for w in d.get('works', []) if w['id'] == good.id for x in w['needs']] != [Q]: bad.append(f'{what}: the healthy session does not ask')
    if a.failed: bad.append(f'{what}: a part of the page is missing: {[*a.failed][:3]}')
    left += [x for x in a.home.trouble()]; ill = {w['id'] for w in d.get('works', [])}
    for f, q in [(a.detail, dict(id=i)) for i in ill] + [(a.talk, dict(id=i)) for i in ill] + [(a.subagent, dict(id=w['id'], agent=h['id'])) for w in a.works if w['id'] in ill for h in w['helpers']] + [(a.changed, dict(pid=p['pid'])) for p in d.get('projects', []) if p['works']] + [(a.project, dict(pid=p['pid'])) for p in d.get('projects', []) if p['works']]:   # what the owner can open
        try: json.dumps(f(q), allow_nan=False)
        except Exception as e: bad.append(f'{what}: {f.__name__} of {q} does not open, {type(e).__name__}: {e}'[:200]); said.append(traceback.format_exc()[-900:])
    a.stopping = True; shutil.rmtree(root); n += 1
if max(slow) > 5: bad.append(f'one look took {max(slow):.1f} seconds')
if bad: print(*dict.fromkeys(said[:4]), sep='\n')
print(*bad[:12], sep='\n'); shutil.rmtree(tmp, ignore_errors=True)
print(f'odd: {"wrong" if bad else "all right"}, {n * BESIDE} spoiled sessions beside a healthy one, the longest look took {max(slow):.1f} s, {len(left)} sessions or subagents were left out, seed {SEED}'); [print('  left out:', x[:170]) for x in dict.fromkeys(l.split(': ', 1)[-1] for l in left)] if '-v' in sys.argv else None; sys.exit(bool(bad))
