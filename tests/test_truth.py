#!/usr/bin/env python3
"""What the records say about who wrote, when work was done, and what a computer that is off still waits for."""
import json, os, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview import remote as L
from agentview.app import App
from agentview.mind import NEED_RULES
from agentview.sources import Home
from agentview.store import Store
from agentview.thinker import need_key
bad = []; tmp = tempfile.mkdtemp(); root = tmp + '/claude'
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
def session(name): os.makedirs(f'{tmp}/{name}'); s = Session(root, f'{tmp}/{name}'); s.title('custom-title', name); return s
def helper(s, id, meta=None):
    d = s.f.name[:-6] + '/subagents'; os.makedirs(d, exist_ok=True); h = Session.__new__(Session); h.id, h.head, h.sdk, h.f = s.id, dict(s.head, agentId=id, isSidechain=True), False, open(f'{d}/agent-{id}.jsonl', 'a')
    if meta: json.dump(meta, open(f'{d}/agent-{id}.meta.json', 'w'))
    return h
at = lambda m: NOW - m * MIN

# a timer of the session writes, and later the session is shortened while it rests
s = session('timer'); s.ask(at(300), 'Paint the fence.'); s.say(at(290), 'It dries. I look again later.')
s.w(at(200), 'queue-operation', operation='enqueue', content='Check on the fence.'); s.w(at(200), 'system', subtype='scheduled_task_fire', content='Claude resuming /loop wakeup'); s.w(at(200) + 5, 'user', isMeta=True, promptSource='system', wakeupSource='loop_wakeup', message=dict(role='user', content='Check on the fence.')); s.say(at(190), 'The fence is dry.'); s.w(at(190) + 50, 'system', subtype='turn_duration', durationMs=5)
s.w(at(130), 'system', subtype='compact_boundary', content='Conversation compacted'); s.w(at(131), 'user', isCompactSummary=True, message=dict(role='user', content='This session is being continued.')); s.w(at(130), 'attachment', attachment=dict(type='file', filename='/x')); s.w(at(130), 'system', subtype='informational', content='Compacted while idle')
# words that the owner typed while it worked stay theirs
o = session('owner'); o.ask(at(300), 'Paint the wall.'); o.w(at(200), 'queue-operation', operation='enqueue', content='Use green.'); o.w(at(200) + 5, 'user', origin=dict(kind='human'), promptSource='queued', message=dict(role='user', content='Use green.')); o.say(at(190), 'Green it is.')
# a subagent that had finished gets another order
h = helper(s, 'a1', dict(description='Look at the paint', toolUseId='t1')); h.ask(at(280), 'Look at the paint.'); h.say(at(273), 'It is wet.'); h.w(at(203), 'user', isMeta=True, origin=dict(kind='coordinator'), message=dict(role='user', content='The coordinator sent a message while you were working:\nLook again.')); h.say(at(200), 'It is dry.')
once = helper(s, 'a2', dict(description='Buy paint', toolUseId='t2')); once.ask(at(280), 'Buy paint.'); once.w(at(279), 'user', isMeta=True, origin=dict(kind='coordinator'), message=dict(role='user', content='Buy green paint.')); once.say(at(273), 'Bought.')
# a command in the shell of a session that rested, and what Claude says about it. The work began with the command
c1, c2 = session('shell'), session('menu')
for c, words in ((c1, '<bash-input>ls</bash-input>'), (c2, '<command-name>/model</command-name>\n<command-message>model</command-message>')): c.ask(at(300), 'Paint the door.'); c.say(at(290), 'Painted.'); c.w(at(190), 'user', message=dict(role='user', content=words))
c1.say(at(189), 'One file.')
# subagents that end by handing their result back, as newer ones do. The notice of their end can be a moment older than their last record, and after another order it has the same words
def hands(h, t, text): h.tool(t, t + 5, 'SubagentHandback', out='{"success":true}', message=text)
def notice(t, id, title): s.w(t, 'user', origin=dict(kind='task-notification'), message=dict(role='user', content=f'<task-notification>\n<task-id>{id}</task-id>\n<tool-use-id>{s.k}</tool-use-id>\n<status>completed</status>\n<summary>Agent "{title}" finished</summary>\n</task-notification>'))
s.tool(at(288), at(288) + 9, 'Agent', description='Oil the gate', prompt='x', run_in_background=True); g = helper(s, 'g1', dict(description='Oil the gate', toolUseId=s.k)); g.ask(at(287), 'Oil the gate.'); hands(g, at(286), 'It is oiled.'); notice(at(286), 'g1', 'Oil the gate')
s.tool(at(260), at(260) + 9, 'SendMessage', to='g1', message='Oil it again.'); g.w(at(260) + 20, 'user', isMeta=True, origin=dict(kind='coordinator'), message=dict(role='user', content='Oil it again.')); hands(g, at(255), 'Oiled twice.'); notice(at(255), 'g1', 'Oil the gate')
g2 = helper(s, 'g2', dict(description='Fix the lock', toolUseId='t9')); g2.ask(at(193), 'Fix the lock.'); hands(g2, at(192), 'One more thing.'); g2.tool(at(191), None, 'Bash', command='lock --test')   # it goes on after that
early = helper(s, 'g3', dict(description='Count the keys', toolUseId='t8')); early.ask(NOW - 30 * 60 * MIN, 'Count the keys.'); early.tool(NOW - 30 * 60 * MIN + 9, None, 'Bash', command='keys --count')   # the session was closed in the middle of it, and opened again
# subagents whose file about them is missing, or says little
for i, (id, title, meta) in enumerate([('b1', 'Sand the wood', None), ('b2', 'Count the nails', dict(agentType='general-purpose')), ('b3', None, None), ('b4', None, None)]):
    if title:
        s.tool(at(280), None, 'Agent', description=title, prompt='x', run_in_background=True)
        s.w(at(270), 'user', origin=dict(kind='task-notification'), message=dict(role='user', content=f'<task-notification>\n<task-id>{id}</task-id>\n<tool-use-id>{s.k}</tool-use-id>\n<status>completed</status>\n<summary>Agent "{title}" completed</summary>\n</task-notification>'))
        if id == 'b1': s.tool(at(269), None, 'SendMessage', to='b1', message='Sand it once more.'); s.w(at(268), 'user', origin=dict(kind='task-notification'), message=dict(role='user', content=f'<task-notification>\n<task-id>b1</task-id>\n<tool-use-id>{s.k}</tool-use-id>\n<status>completed</status>\n<summary>Agent completed</summary>\n</task-notification>'))   # its second end names the message and not the call that started it
    x = helper(s, id, meta); x.ask(at(280), f'Do {id}.'); x.say(at(275), 'Done.')
s.w(at(189), 'system', subtype='turn_duration', durationMs=5)
for x in (s, o, c1, c2): live(root, x, name='', source='auto')
store = Store(); store.set('looked', at(900)); app = App(Home(root, store=store), store, '', opener=False); app.tick(); app.tick(); by = {w['id']: w for w in app.works}; w, v = by[s.id], by[o.id]
talk = lambda x: [(e['via'], e['text']) for e in store.events(x.id) if e['k'] == 'ASK']
want('the timer is not the owner', (talk(s), w['last_ask']['text']), ([('TYPED', 'Paint the fence.'), ('AUTO', 'Check on the fence.')], 'Paint the fence.')); want('the owner is', (talk(o), v['last_ask']['text']), ([('TYPED', 'Paint the wall.'), ('QUEUED', 'Use green.')], 'Use green.'))
want('shortened while it rests is no work', w['last'], at(189)); hs = {h['id']: h for h in w['helpers']}
want('work on a command begins with it', [(by[c.id]['turn'], by[c.id]['decision']['state']) for c in (c1, c2)], [(at(190), 'YOUR_TURN'), (at(300), 'YOUR_TURN')]); want('the end of subagents', [(i, hs[i]['state'], hs[i]['orders']) for i in ('g1', 'g2', 'g3')], [('g1', 'FINISHED', 2), ('g2', 'RUNNING', 1), ('g3', 'LOST', 1)]); want('a second order', [(h['start'], h['since'], h['orders'], h['end']) for h in (hs['a1'], hs['a2'])], [(at(280), at(203), 2, at(200)), (at(280), at(280), 1, at(273))])
want('names from the call, and none that is made up', [hs[i]['title'] for i in ('b1', 'b2', 'b3', 'b4')], ['Sand the wood', 'Count the nails', 'Subagent without a name', 'Subagent without a name'])
page = next(p for p in json.loads(app.body)['projects'] if s.id in p['works']); page = app.project(dict(pid=page['pid'])); want('the page gets it', [(page['agents'][i]['since'], page['agents'][i]['orders']) for i in page['agents'] if i.endswith('a1')], [(at(203), 2)])

# why a result is not open any more
l = session('library'); l.ask(at(60), 'Write the catalogue.'); l.say(at(50), 'The catalogue is finished and can be read.'); live(root, l, status='idle', name='library'); app.tick(); w = app.find(l.id)
def result(): return dict(work=l.id, kind='READY', n=n, since=at(50))
n = need_key(w); store.set_need(l.id, n, dict(needs=[dict(kind='READY', title='The catalogue is finished and can be read', why='', open=[], decisions=[], options=[], recommends='', if_nothing='', copy='', src=[])], rules=NEED_RULES)); how = lambda: app.how_settled(result(), NOW)['how']
want('nothing newer is known', how(), 'The records do not show why it is no result any more.')
l.ask(at(10), 'Add the maps too.'); app.tick(); want('the owner wrote, and not the session', how(), 'You asked it for something new after this.')
l.say(at(5), 'The maps are in it.'); app.tick(); want('the session wrote', how(), 'The session wrote something newer after this.')

# a computer that goes off while a question waits there
root = tmp + '/far'; b = session('bakery'); b.ask(at(60), 'Bake bread.'); b.tool(at(50), None, 'AskUserQuestion', questions=[dict(question='Which flour for the bread?', header='Flour', options=[dict(label='Rye', description=''), dict(label='Wheat', description='')], multiSelect=False)]); live(root, b, status='waiting', name='bakery', waitingFor='input needed')
TOKEN = 'x' * 40; c = L.Collector(Home(root, store=Store())); srv = L.CollectServer('127.0.0.1', 0, TOKEN, c); [threading.Thread(target=f, daemon=True).start() for f in (srv.serve_forever, c.run)]
def until(what, ok):
    for _ in range(100):
        app.tick()
        if ok(): return
        time.sleep(.1)
    bad.append(what); print('WRONG never came:', what)
r = L.Remote('studio', '127.0.0.1', srv.server_address[1], TOKEN, store, app.wake.set); app.remotes.append(r); r.start(); body = lambda: json.loads(app.body); asks = lambda: [n['title'] for w in body()['works'] for n in w['needs']]
until('the question is there', lambda: asks() == ['Which flour for the bread?']); r.lost('off'); app.tick(); app.tick(); want('nobody says that it was settled', (r.reach, body()['settled'], store.get('settled') or []), (L.OFF, [], [])); want('its question stays in sight, and is not counted', ([x['title'] for x in body()['waited']], asks()), (['Which flour for the bread?'], []))
again = App(app.home, store=store, opener=False); want('also after a restart here', [*again.shown], [x['id'] for x in body()['waited']])
r.reach = L.HERE; until('it is back', lambda: asks() == ['Which flour for the bread?']); app.tick(); want('and still nothing is said', (body()['settled'], body()['waited']), ([], []))
store.set('settled', [dict(next(iter(app.shown.values())), settled=dict(t=NOW, how='The agent went on without an answer.'))]); app.tick(); app.tick(); want('what is open again was not settled', store.get('settled'), [])
r.ended.set(); c.stopping = True; app.stopping = True; shutil.rmtree(tmp); print('truth:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
