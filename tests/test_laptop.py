"""What can go wrong on a laptop: names, orders of helpers, sessions that took over, and warnings that were over. Everything is made up."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import deliver, kin, mind, sources, state as S, thinker
from agentview.app import App
from agentview.store import Store
bad = []
def want(name, got, right=True):
    if got != right: bad.append(f'WRONG {name}: {str(got)[:500]}, should be {str(right)[:300]}')
now = lambda: int(time.time() * 1000)

with tempfile.TemporaryDirectory() as tmp:
    root, F = tmp + '/claude', tmp + '/loom'; os.makedirs(F); t = now() - 60 * MIN
    a = Session(root, F); a.ask(t, 'Read BRIEF.md in this folder and carry it out to the end.'); a.tool(t + 1000, None, 'Bash', command='sleep 1')   # cut off in the middle
    b = Session(root, F); b.ask(t + 5 * MIN, 'Read BRIEF.md in this folder and carry it out to the end.'); b.say(t + 6 * MIN, 'I work on it.'); live(root, b, 'busy')
    c = Session(root, F); c.ask(t + 7 * MIN, 'Something else entirely, please.'); c.tool(t + 8 * MIN, None, 'Bash', command='sleep 2')
    # helpers whose orders begin with the same rules
    d = root + '/projects/' + F.replace('/', '-') + f'/{b.id}/subagents'; os.makedirs(d); rules = 'Repository rules\nNever push. Never delete a branch.\n'
    def helper(aid, first, title='Repository rules'):
        with open(f'{d}/agent-{aid}.jsonl', 'w') as f:
            for i, text in enumerate(first): f.write(json.dumps(dict(type='user', isSidechain=True, agentId=aid, sessionId=b.id, cwd=F, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime((t + 10 * MIN) / 1000 + i)), message=dict(role='user', content=text))) + '\n')
        json.dump(dict(description=title), open(f'{d}/agent-{aid}.meta.json', 'w'))
    helper('a1', [rules + 'Make the price list smaller.\nUse 12 rows.']); helper('a2', [rules + '## Measure the speed on the oven\nUse 12 rows.']); helper('a3', ['Look at the logs.'], 'Look at the logs')
    H = '[Workflow harness \u2014 '; helper('a4', [H + 'user request] The harness relays, verbatim, the request.\n  Make it better.', H + 'computed task] The text was computed. The computed task text follows:\n  You write the page.\n  It is short.'], 'page')
    helper('a5', ['Draw it large.'], 'home-3'); helper('a6', ['Look at what is there.', 'x', 'y'], 'home-3')
    with open(f'{d}/agent-a4.jsonl', 'a') as f: f.write(json.dumps(dict(type='assistant', isSidechain=True, agentId='a4', sessionId=b.id, cwd=F, timestamp=time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime((t + 40 * MIN) / 1000)), message=dict(id='m1', role='assistant', content=[dict(type='text', text='I begin.')]))) + '\n')
    store = Store(tmp + '/db'); home = sources.Home(root, store=store); app = App(home, store, '', opener=False); app.url = ''
    for _ in range(50):
        app.tick()
        if not home.unread: break
    w = {x['id']: x for x in app.works}; hs = {h['id']: h for h in w[b.id]['helpers']}
    want('a session that a newer one replaced', (w[a.id]['replaced_by'], w[a.id]['decision']['state']), (b.id, S.ENDED)); want('another one is not replaced', (w[c.id]['replaced_by'], w[c.id]['decision']['state']), (None, S.DIED))
    want('names of helpers', [hs[k]['title'] for k in ('a1', 'a2', 'a3')], ['Make the price list smaller', 'Measure the speed on the oven', 'Look at the logs']); want('the order from a workflow', hs['a4']['asked'], 'You write the page.\nIt is short.')
    want('a name that was given stays', sorted(hs[k]['title'] for k in ('a5', 'a6')), ['home-3', 'home-3, run 2']); want('a helper of a workflow begins with its own first record', round((hs['a4']['start'] - t) / MIN), 40)
    want('titles are short', all(len(x['name']) < 70 for x in app.build()['works']))

    # a warning is shown only after it was held against what came later
    M = lambda kind, headline, n: dict(kind=kind, matters=4, headline=headline, asked='', did='', effect='', t=now() - MIN, src=[dict(n=n, t=now() - MIN, k='SAY')])
    store.add_moments(b.id, 1, 1, [M('FAILED', 'Test lines may still sit in the settings file.', 1), M('FINISHED', 'The page is ready.', 1), M('HARD_TO_UNDO', 'The old branch was deleted.', 1)]); ms = lambda: {m['headline'][:9]: m for m in store.moments(b.id)}
    want('before it was checked', [m['headline'][:9] for m in store.moments(b.id) if mind.news(m)], ['The page '])
    class Model:
        state = 'on'
        parallel = 2; asked = 0; calls = tokens = 0; seen = ''
        def __call__(self, voice, text, schema):
            Model.seen = text
            return dict(warnings=[dict(id=f"w{ms()['Test line']['id']}", verdict='SETTLED'), dict(id=f"[w{ms()['The old b']['id']}]", verdict='OPEN')])
    th = thinker.Thinker(store, Model(), looked=lambda: 0); th.behind = lambda p: 0; th.works = app.works; p = w[b.id]; want('both warnings are due', len(th.warnings(p, now())), 2)
    th.think('AGAIN', p, now()); want('after it', sorted(m['headline'][:9] for m in store.moments(b.id) if mind.news(m)), ['The old b', 'The page ']); want('it saw the later records', 'I work on it.' in Model.seen); want('and is not asked again at once', th.warnings(p, now()), [])
    real = Model.__call__; Model.__call__ = lambda *a: {}['x']; store.add_moments(b.id, 2, 2, [M('FAILED', 'Another one.', 2)]); err, sys.stderr = sys.stderr, open(os.devnull, 'w'); th.think('AGAIN', p, now()); sys.stderr = err
    want('an error in one note stops nothing else', (th.trouble, th.busy, bool(th.broken.get((b.id, 'AGAIN')))), (None, set(), True)); Model.__call__ = real

    # the window counts down
    shown = {}; deliver.locate = lambda live: ('s', '%1', None, 'x'); deliver._tmux = lambda *a, **k: shown['x']; line = '  \u23f1 Claude Code will automatically block this request in {}, to avoid holding up an\n  unattended session\n'
    for text, s in (('0:53', 53), ('2:05', 125), ('about 1 minute', 60), ('about 40 seconds', 40)): shown['x'] = line.format(text); got = deliver.blocks_itself({}); want(f'the timer {text}', got and abs(got - now() - s * 1000) < 1500)
    shown['x'] = 'Do you want to proceed?'; want('no timer', deliver.blocks_itself({}), None)
    want('short titles', [kin.brief(x) for x in ('Agentview: understand what all my coding agents are doing', 'Fix the shop', 'Make the very long list of all the things that were ever wished for')], ['Agentview', 'Fix the shop', 'Make the very long list of all the things that ...'])
print('laptop: all right' if not bad else '\n'.join(bad)); sys.exit(bool(bad))
