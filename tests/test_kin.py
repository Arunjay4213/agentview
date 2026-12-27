#!/usr/bin/env python3
"""Who a session belongs to, names, time zones and which notes are asked for. Invented records: one orchestrator with 25 headless workers in the same folder."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import kin, times
from agentview.app import App
from agentview.sources import Home, process_start
from agentview.store import Store
from agentview.thinker import Thinker

from invented import MIN, NOW, Session, iso, live
bad = []
def check(what, ok, got=''):
    if not ok: bad.append(what); print('WRONG', what, got)
class NoModel:
    state = 'on'
    calls = tokens = failures = asked = 0; parallel = 2; dir = ''

with tempfile.TemporaryDirectory() as tmp:
    root = tmp + '/claude'; F = tmp + '/tea-shop'; os.makedirs(F)
    boss = Session(root, F); t = NOW - 180 * MIN
    boss.ask(t, 'Read BRIEF.md in this folder and carry it out to the end.'); boss.tool(t + 1000, t + 2000, 'Read', '     1\t# Brief: Faster checkout for the tea shop\n     2\t\n     3\tMake the checkout take one second.', file_path=F + '/BRIEF.md')
    workers = []
    for i in range(25):
        b = t + (5 + i * 4) * MIN; x = Session(root, F, 'sdk-cli'); workers.append(x)
        boss.tool(b, b + 3 * MIN, 'Bash', 'VERDICT: DONE', command=f'claude -p "$(cat w/{i}.md)" --model opus', description=f'Start worker {i}')
        x.ask(b + 1500, f'Measure step {i} of the checkout. Report the time.' + (' word' * 2000 + ' last word') * (i == 4)); x.tool(b + 2000, b + 4000, 'Bash', command='./time.sh', description='Measure'); i == 3 and x.tool(b + 5000, b + 6000, 'Edit', data=dict(filePath=F + '/w/../time.md', structuredPatch=[dict(oldStart=1, oldLines=1, newStart=1, newLines=1, lines=['-a', '+b'])]), file_path=F + '/w/../time.md'); x.say(b + 2 * MIN, 'VERDICT: DONE. KEY NUMBERS: 1.54. Should I also measure the next step?' + (' line' * 2000 + ' last line') * (i == 4))
    workers[6].tool(t + 29 * MIN + 2 * MIN + 5000, t + 29 * MIN + 2 * MIN + 6000, 'StructuredOutput', pr_url='https://example.com/9', tests='11 of 12 ' + 'pass ' * 900 + 'to the end', open_problems=['The door is stuck', 'No salt'], frozen=True, password='Blue-horse-42x', login=dict(api_key='Green-cow-77y', user='anna'))
    boss.say(NOW - 40 * MIN, 'All 25 parts are measured. Shall I remove the slow step?'); live(root, boss)
    named = Session(root, F); named.title('custom-title', 'main tea'); named.ask(NOW - 90 * MIN, 'read BRIEF.md'); named.title('ai-title', 'Email threads of a supplier'); named.say(NOW - 80 * MIN, 'Done.'); live(root, named, name='main tea', source='user')
    gone = Session(root, F); gone.title('custom-title', 'voucher look'); gone.title('ai-title', 'Page review'); gone.ask(NOW - 100 * MIN, 'Look at the voucher page.'); gone.say(NOW - 95 * MIN, 'It looks fine. Do you want a darker button?')
    other = Session(root, tmp + '/till'); other.ask(NOW - 50 * MIN, 'https://example.com/docs Make the till print two receipts.'); other.say(NOW - 45 * MIN, 'It prints two. ' + 'It is slow. ' * 700 + 'Should it also mail one, or is this the end?')
    script = [Session(root, tmp + '/nightly', 'sdk-cli') for _ in range(4)]
    for i, x in enumerate(script): x.ask(NOW - (70 - i) * MIN, f'Check the backup of day {i}.'); x.tool(NOW - 69 * MIN, NOW - 68 * MIN, 'Bash', command='ls', description='List'); x.say(NOW - 60 * MIN, 'Fine. Do you want a list?')
    run = Session(root, '/tmp/agentview-model-abc', 'sdk-cli'); run.ask(NOW - MIN, 'x'); run.tool(NOW - MIN, None, 'Bash', command='x')
    os.makedirs(tmp + '/scratch/one'); open(tmp + '/scratch/.agentview-ignore', 'w').close(); hidden = Session(root, tmp + '/scratch/one'); hidden.ask(NOW - 5 * MIN, 'Try it'); hidden.say(NOW - 4 * MIN, 'Which one?')

    store = Store(); store.set('small model', 'on'); store.set('looked', NOW - 200 * MIN); home = Home(root, store=store); th = Thinker(store, NoModel(), looked=lambda: NOW - 200 * MIN); app = App(home, store, '', th, opener=False)
    asked = []; th.think = lambda what, p, now, part=None: asked.append((what, p['id'])); app.pages = 1
    app.tick()
    while home.unread: app.tick()
    time.sleep(.2); d = json.loads(app.body); W = {w['id']: w for w in d['works']}

    check('only sessions of the owner are pieces of work', set(W) == {boss.id, named.id, gone.id, other.id}, [w['name'] for w in d['works']])
    a = dict(id='x', start=t + 5 * MIN + 1500, folder=F); w = {boss.id: dict(folder=F, machine='')}; check('a command here starts no worker on another computer', kin.by_command(store, dict(a, machine=''), w) == boss.id and kin.by_command(store, dict(a, machine='box'), w) is None)
    check('the 25 workers belong to the one that started them', W[boss.id]['workers'] == 25 and W[boss.id]['team']['count'] == {'FINISHED': 25}, W[boss.id]['workers'])
    check('they are not shown a second time', not {x.id for x in workers} & {i for p in d['projects'] for i in p['works']}, d['projects'])
    check('only the living session needs the owner', [n['work'] for w in d['works'] for n in w['needs']] in ([], [boss.id]), [n['title'] for w in d['works'] for n in w['needs']])
    check('the name says what the work is for', W[boss.id]['name'] == 'Faster checkout for the tea shop', W[boss.id]['name'])
    one = app.subagent(dict(id=boss.id, agent=workers[3].id)); check('the page of a worker opens, and a file has one name only', (one['asked'][:14], 'KEY NUMBERS' in one['said'], [(f['file'], f['add']) for f in one['files']]) == ('Measure step 3', True, [(F + '/time.md', 1)]), one)
    one = app.subagent(dict(id=boss.id, agent=workers[4].id)); check('a long order and a long answer are there to the last word', (one['asked'][-9:], one['said'][-9:]) == ('last word', 'last line'), (one['asked'][-60:], one['said'][-60:]))
    one = app.subagent(dict(id=boss.id, agent=workers[6].id)); check('a helper that gives back a structured result: all of it, with its parts as headings', one['said'].startswith('**Pr url**\n\nhttps://example.com/9\n\n**Tests**\n\n11 of 12') and 'to the end\n\n**Open problems**\n\n- The door is stuck\n- No salt\n\n**Frozen**\n\nyes' in one['said'] and 'Blue-horse' not in str(one) and 'Green-cow' not in str(one) and 'anna' in one['said'], one['said'][:90] + one['said'][-160:])
    check('and the last message of an orchestrator', app.detail(dict(id=other.id))['said']['text'][-8:] == 'the end?', app.detail(dict(id=other.id))['said']['text'][-40:])
    check('also in a closed session', W[gone.id]['name'] == 'voucher look', W[gone.id]['name'])
    k = app.find(gone.id)['last_say']['n']; store.set_need(gone.id, k, dict(needs=[dict(kind='ANSWER', title='A darker button?', why='', options=[], recommends='', if_nothing='', copy='', src=[])]))
    check('a closed session never needs the owner, also with an old note', app.needs(app.find(gone.id), set(), None) == [])
    check('a name of the owner wins over a later generated one', W[named.id]['name'] == 'main tea', W[named.id]['name'])
    check('a web address is not a name', W[other.id]['name'].startswith('Make the till'), W[other.id]['name'])
    check('names differ', len({w['name'] for w in d['works']}) == 4)
    check('a question is settled by later words in the project', app.open_end(app.find(gone.id)) is None)
    check('an open end of a closed session is kept', app.open_end(app.find(other.id)) == 'Should it also mail one, or is this the end?', app.open_end(app.find(other.id)))
    check('a worker can be opened', app.detail(dict(id=workers[3].id))['work']['name'].startswith('Measure step 3'))
    check('notes are asked only for living sessions of the owner', {i for _, i in asked} <= {boss.id, named.id}, asked)
    check('never more than two model processes at once', len(asked) <= 2 and len(th.busy) <= 2, asked)
    check('the workers are told to the model', '25' in __import__('agentview.thinker', fromlist=['facts']).facts(app.find(boss.id)))
    th.busy.clear(); th.claimed.clear(); asked.clear(); app.tick(); time.sleep(.1); app.focus = (gone.id, time.time()); th.busy.clear(); asked.clear(); app.tick(); time.sleep(.1)
    check('an opened closed session gets its notes', gone.id in {i for _, i in asked}, asked)

    for z, hour in (('America/Chicago', '6'), ('Asia/Kathmandu', '5')):   # noon in UTC on Dec 26
        app.set_zone(dict(zone=z)); check('times follow the setting ' + z, times.at(1798286400000, '%-I') == hour and json.loads(app.body)['zone'] == z, times.at(1798286400000, '%-I %p'))
    try: app.set_zone(dict(zone='Mars/One')); check('an unknown zone is refused', False)
    except ValueError: pass
    app.set_zone(dict(zone='')); check('without a choice the zone of the system counts', store.get('zone') is None and app.zone == times.of_system())
# -- which command waits for a permission: the one that began right before the wait, also when it is the one of a helper
with tempfile.TemporaryDirectory() as tmp:
    root = tmp + '/claude'; F = tmp + '/tea'; os.makedirs(F); lead = Session(root, F); t = NOW - 10 * MIN; since = NOW - 3 * MIN
    lead.ask(t, 'Make the tea page.'); lead.tool(t + 1000, None, 'Agent', description='Paint the sign', prompt='Paint it.', subagent_type='general-purpose'); d = f'{root}/projects/' + F.replace('/', '-') + f'/{lead.id}/subagents'; os.makedirs(d)
    json.dump(dict(agentType='general-purpose', description='Paint the sign', toolUseId=lead.k), open(d + '/agent-a77.meta.json', 'w'))
    def helper(t, i, end=False): return dict(type='user' if end else 'assistant', isSidechain=True, agentId='a77', sessionId=lead.id, timestamp=iso(t), message=dict(role='user', content=[dict(type='tool_result', tool_use_id=i, content='ok')]) if end else dict(role='assistant', content=[dict(type='tool_use', id=i, name='Bash', input=dict(command='rm old-sign.svg', description='Remove the old sign'))]))
    f = open(d + '/agent-a77.jsonl', 'w'); f.write(json.dumps(dict(type='user', isSidechain=True, agentId='a77', sessionId=lead.id, timestamp=iso(t + 1500), message=dict(role='user', content='Paint it.'))) + '\n' + json.dumps(helper(since - 22, 'h1')) + '\n'); f.flush()
    lead.tool(since + 8000, None, 'Bash', command='make tea', description='Make the tea'); live(root, lead, 'waiting', waitingFor='permission prompt')
    store = Store(tmp + '/db'); home = Home(root, store=store); look = lambda: (home.scan(), next(p for p in home.pictures() if p['id'] == lead.id)['asking'])[1]; a = look()
    check('a wait belongs to the call right before it', a and a['agent'] == 'a77' and a['title'] == 'Remove the old sign', a); f.write(json.dumps(helper(since + 20_000, 'h1', True)) + '\n'); f.flush(); a = look(); check('a later call is not blamed for it', a is None, a)
    app = App(home, store, '', opener=False); app.tick(); n = next(w for w in app.build()['works'] if w['id'] == lead.id)['needs']; check('then the card names no command', n and 'window shows' in n[0]['title'] and 'tea' not in n[0]['title'], n)

# -- a helper that had finished, and whose file got only a notice when its session opened again
with tempfile.TemporaryDirectory() as tmp:
    root = tmp + '/claude'; F = tmp + '/tea'; os.makedirs(F); lead = Session(root, F); t = NOW - 60 * MIN; lead.ask(t, 'Make the tea page.'); d = f'{root}/projects/' + F.replace('/', '-') + f'/{lead.id}/subagents'; os.makedirs(d)
    row = lambda type, at, **k: json.dumps(dict(type=type, isSidechain=True, sessionId=lead.id, timestamp=iso(at), **k)) + '\n'; told = lambda at: row('user', at, isMeta=True, origin=dict(kind='task-notification'), message=dict(role='user', content='<task-notification><task-id>b1</task-id><status>stopped</status></task-notification>'))
    say = lambda at, text, stop: row('assistant', at, message=dict(role='assistant', stop_reason=stop, content=[dict(type='text', text=text)])); call = lambda at: row('assistant', at, message=dict(role='assistant', stop_reason='tool_use', content=[dict(type='tool_use', id='c1', name='Bash', input=dict(command='make'))]))
    for name, rest in (('a1', say(t + 9000, 'The page is done.', 'end_turn') + told(t + 30 * MIN)), ('a2', say(t + 9000, 'I build it now.', 'tool_use') + call(t + 9100) + told(t + 30 * MIN))):
        open(f'{d}/agent-{name}.jsonl', 'w').write(row('user', t + 1000, message=dict(role='user', content='Paint it.')) + rest); json.dump(dict(agentType='general-purpose', description=name), open(f'{d}/agent-{name}.meta.json', 'w'))
    store = Store(tmp + '/db'); home = Home(root, store=store); home.scan(); store.flush(); hs = {h['id']: h for h in next(p for p in home.pictures() if p['id'] == lead.id)['helpers']}
    check('a notice after its last words does not make a finished helper a lost one', hs['a1']['state'] == 'FINISHED' and hs['a1']['end'] == t + 9000, hs['a1']); check('one that was in the middle of a step is lost', hs['a2']['state'] == 'LOST', hs['a2']['state'])

print('kin: all right' if not bad else f'kin: {len(bad)} wrong'); sys.exit(bool(bad))
