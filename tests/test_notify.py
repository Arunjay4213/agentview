#!/usr/bin/env python3
"""One notification for each thing that is in the way, never one for each try, and never for something that was answered soon."""
import base64, json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import notify as N
M = 60_000; bad = []
def want(name, got, right):
    if got != right: bad.append(f'{name}: {got}, should be {right}')
a, b = dict(project='Shop', title='Which size?'), dict(project='Tea', title='May it run this?')
n = N.Notifier(); told = [t for t in range(0, 4) if n.step(t * M, {'a': a})]; want('answered after 4 minutes', told, [])
n.step(5 * M, {}); want('nothing left to tell', n.step(30 * M, {}), []); want('it is forgotten', n.seen, {})
n = N.Notifier(); told = [t for t in range(0, 180) if n.step(t * M, {'a': a})]; want('three hours without an answer: told once', told, [5])
# eight days signed out, a try every 30 minutes that takes a minute: one reason, many errors
n = N.Notifier(); told = [t for t in range(0, 8 * 1440) if n.step(t * M, {} if t % 30 == 29 else {'signed out': a})]; want('eight days signed out: told once', told, [5])
n = N.Notifier(); got = [(t, len(l)) for t in range(0, 60) if (l := n.step(t * M, {'a': a, **({'b': b} if t >= 1 else {})}))]; want('a second one waits for the gap', got, [(5, 1), (15, 1)])
n = N.Notifier(); got = n.step(0, {'a': a, 'b': b}) or n.step(5 * M, {'a': a, 'b': b}); want('two at once are one notification', N.wording(got), ('Shop cannot go on without you', 'Which size? 1 other waits for you too.'))
n = N.Notifier(on=False); want('switched off', [t for t in range(30) if n.step(t * M, {'a': a})], [])
n = N.Notifier(); n.step(0, {'a': a}); n.step(5 * M, {'a': a}); n = N.Notifier(**json.loads(json.dumps(n.saved()))); want('a restart does not repeat it', n.step(20 * M, {'a': a}), [])
n = N.Notifier(); n.step(0, {'a': a}); n.step(5 * M, {'a': a}); n.step(20 * M, {}); n.step(21 * M, {'a': a}); want('the same thing later is new', len(n.step(26 * M, {'a': a})), 1)
n = N.Notifier(); told = []; far = lambda k: k == 'a'   # its computer does not answer for 16 minutes, then the same question is there again
for t in range(0, 60): told += [t] if n.step(t * M, {} if 10 <= t < 26 else {'a': a}, far if 10 <= t < 26 else lambda k: False) else []
want('a computer that was away: told once', told, [5])
n = N.Notifier(); n.step(0, {'a': a}); n.step(5 * M, {'a': a}); n = N.Notifier(**json.loads(json.dumps(n.saved()))); want('eight hours switched off: told once', [t for t in range(485, 530) if n.step(t * M, {'a': a})], [])
want('no character that a program cannot take', N.wording([dict(project='A', title='a\0b\nc')])[1], 'a b c')
evil = "'; Remove-Item C:\\ -Recurse; $(calc) `whoami` </text><x>\n\"&"
with tempfile.TemporaryDirectory() as d:
    N.POWERSHELL = d + '/powershell.exe'; open(N.POWERSHELL, 'w').write(f'#!/bin/sh\nprintf "%s" "$4" > {d}/got\n'); os.chmod(N.POWERSHELL, 0o755)
    want('it is shown', N.notify('T', evil, 'http://127.0.0.1:1/'), dict(state='SHOWN')); script = base64.b64decode(open(d + '/got').read()).decode('utf-16-le')
    want('nothing of a text is a part of the command', [w for w in ('Remove-Item', 'calc', 'whoami', '<x>') if w in script], [])
    say = script.split("FromBase64String('")[1].split("'")[0]; want('the text arrives whole', json.loads(base64.b64decode(say))['text'], evil)
    open(N.POWERSHELL, 'w').write('#!/bin/sh\necho no access >&2\nexit 1\n'); want('a failure is said', N.notify('T', 'x', 'u'), dict(state='FAILED', why='no access'))
# the whole way: a session on the disk that waits, and one that is signed out
from invented import Session, live
from agentview.app import App
from agentview.sources import Home
from agentview.store import Store
import time
with tempfile.TemporaryDirectory() as d:
    now = int(time.time() * 1000); root = d + '/claude'; os.makedirs(d + '/shop'); os.environ['AGENTVIEW_NOTIFY_LOG'] = d + '/log'
    s = Session(root, d + '/shop'); s.title('custom-title', 'shop'); s.ask(now - 9 * M, 'Build the shop.'); s.tool(now - 8 * M, None, 'AskUserQuestion', questions=[dict(question='Which size?', header='Size', multiSelect=False, options=[dict(label='Small', description=''), dict(label='Large', description='')])])
    live(root, s, 'waiting', 'shop', 'user', waitingFor='input needed'); store = Store(d + '/db'); app = App(Home(root, store=store), store, 'http://127.0.0.1:1/'); app.tick(); app.tick()
    want('a waiting session is in the way', [x['title'] for x in app.stuck().values()], ['Which size?'])
    for x in app.notifier.seen.values(): x['since'] -= 5 * M
    app.tick(); time.sleep(.3); app.tick(); time.sleep(.3); lines = [json.loads(l) for l in open(d + '/log')] if os.path.exists(d + '/log') else []
    want('one notification with the question and the address', [(l[1], l[2]) for l in lines], [('Which size?', 'http://127.0.0.1:1/')])
    want('Show one now works', (app.actions()['do']['/do/notify-try']({}), len(open(d + '/log').readlines())), (dict(state='SHOWN'), 2)); app.actions()['do']['/do/notifier'](dict(on=False)); want('the switch is kept', App(Home(root, store=store), store, '').notifier.on, False)
    # signed out, and a loop tries again and again: each try makes a new card on the page, but it is one reason
    o = Session(root, d + '/shop'); o.title('custom-title', 'night run'); live(root, o, 'idle', 'night run', 'user'); keys = set(); titles = set()
    for i in range(3):
        o.ask(now - (3 - i) * M, 'Go on.'); o.w(now - (3 - i) * M + 900, 'assistant', isApiErrorMessage=True, error='authentication_failed', message=dict(id=f'e{i}', role='assistant', model='<synthetic>', content=[dict(type='text', text='Login reached its time limit. Please run /login')])); app.tick(); app.tick()
        l = {k: x['title'] for k, x in app.stuck().items() if 'signed out' in k}; keys |= set(l); titles |= set(l.values())
    want('three tries are one reason', (len(keys), ['signed out on' in x for x in titles]), (1, [True]))
    # two subagents that ask at the same step are two, and a question that is asked again in the same words is one
    w = next(w for w in app.works if w['id'] == s.id); need = lambda **k: dict(dict(id='x', blocks=True, work=s.id, title='x', n=1, since=now), **k); was = app.shown
    app.shown = {i: need(agent=i) for i in ('one', 'two')}; want('two subagents at their first step', len(app.stuck()), 2)
    app.shown = {i: need(n=None, since=now + i) for i in (1, 2)}; want('two that the records do not show', len(app.stuck()), 2)
    kept = w['decision'], w['last_say']; w['decision'] = dict(kept[0], need='ASKED_IN_TEXT'); ks = []
    for i in (1, 2): w['last_say'] = dict(text='The checks pass. Should I merge it?', end='The checks pass. Should I merge it?', t=now, n=i); app.shown = {1: need(n=i)}; ks += app.stuck()
    want('asked again before the owner wrote', len(set(ks)), 1); la = w['last_ask']; w['last_ask'] = dict(la, t=la['t'] + 5); want('the same words after an answer are a new wait', len(set(ks) | set(app.stuck())), 2); w['last_ask'] = la
    w['decision'] = dict(kept[0], need='UNKNOWN_INPUT'); ks = set(); la = w['last']
    for i in (1, 2): w['last'] = now + i; app.shown = {1: need(n=None, since=now + i)}; ks |= set(app.stuck())
    want('a wait without a time stays one', len(ks), 1); w['last'] = la; (w['decision'], w['last_say']), app.shown = kept, was
    naps, real, nap = [], N.notify, time.sleep; N.notify, time.sleep = lambda *a: dict(state='FAILED', why='no access'), naps.append; app.notify('T', 'x'); want('a failure is tried once more and then said', (naps, app.notify_trouble), ([20], 'no access')); N.notify, time.sleep = real, nap
    quiet = App(Home(root, store=store), store, '', opener=False); quiet.notifier = N.Notifier(); quiet.tick(); [x.update(since=0) for x in quiet.notifier.seen.values()]; quiet.tick(); time.sleep(.3); want('a test server never notifies', len(open(d + '/log').readlines()), 2)
print('notify:', 'all right' if not bad else bad); sys.exit(bool(bad))
