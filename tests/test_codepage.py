#!/usr/bin/env python3
"""The code of a task in a real browser: only its own changes, before and after, the page of one piece, a change that arrives while the owner reads, and no secret."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, Session, live
from agentview import projects
from agentview import records as R
from agentview.app import App
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = 0; now = lambda: int(time.time() * 1000); SECRET = 'ghp_' + 'Zq7' * 12
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('codepage: SKIPPED, there is no node or no browser here'); sys.exit(0)
def check(what, ok, got=''):
    global bad
    if not ok: bad += 1; print('WRONG', what, got)

SHOP = 'RATE = 0.2\n\ndef total(prices):\n    return sum(prices)\n'
TAX = SHOP.replace('    return sum(prices)\n', '    return round(sum(prices) * (1 + RATE), 2)\n')
BOTH = TAX + '\ndef receipt(prices):\n    """The lines of a receipt."""\n    key = "' + SECRET + '"\n    return [str(p) for p in prices] + [f"total {total(prices)}"]\n'
LATER = BOTH.replace('["total', '["Total').replace('f"total', 'f"Sum').replace('(1 + RATE)', '(1.0 + RATE)')
TEST = 'from shop import total\n\ndef test_total():\n    assert total([1, 2]) == 3.6\n'
TILL = 'from shop import total\n\ndef close(prices, paid):\n    """What the customer gets back."""\n    return paid - total(prices)\n'
TILL2 = TILL.replace('    return paid', '    if paid < total(prices):\n        raise ValueError("not enough")\n    return paid')
RATES = '{\n  "food": 0.07,\n  "books": 0.07\n}\n'
DESK = 'from shop import total\n\ndef ring(prices):\n    print(total(prices))\n'

with tempfile.TemporaryDirectory() as tmp:
    F = f'{tmp}/corner-shop'; root = f'{tmp}/claude'; os.makedirs(F); s = Session(root, F); t0 = now() - 60 * MIN; s.title('custom-title', 'Shop work')
    open(F + '/desk.py', 'w').write(DESK); open(F + '/secret_plan.py', 'w').write('from shop import total\nPLAN = total([1])\n'); open(F + '/.env', 'w').write(f'KEY={SECRET}\n')
    def write(t, path, text, before=None): s.tool(t, t + 500, 'Write', 'ok', dict(filePath=f'{F}/{path}', type='update' if before else 'create', content=text, originalFile=before), file_path=f'{F}/{path}', content=text); open(f'{F}/{path}', 'w').write(text)
    s.ask(t0, 'Add the tax to the total.'); s.tool(t0 + 1000, t0 + 1500, 'Read', DESK, file_path=F + '/desk.py'); write(t0 + 2000, 'shop.py', SHOP); 
    s.ask(t0 + 5 * MIN, 'The total must hold the tax, with a test.'); write(t0 + 6 * MIN, 'shop.py', TAX, SHOP); write(t0 + 7 * MIN, 'test_shop.py', TEST); write(t0 + 7 * MIN + 30_000, 'rates.json', RATES); write(t0 + 8 * MIN, 'till.py', TILL); write(t0 + 19 * MIN, 'till.py', TILL2, TILL); s.say(t0 + 19 * MIN + 30_000, 'The total holds the tax.')
    s.ask(t0 + 20 * MIN, 'Print a receipt.'); write(t0 + 21 * MIN, 'shop.py', BOTH, TAX); s.say(t0 + 22 * MIN, 'It prints a receipt.'); live(root, s, status='idle', name='shop')
    store = Store(f'{tmp}/db'); store.set('looked', now() - 5 * MIN); app = App(Home(root, store=store), store, '', opener=False); server = Server(0, app, app.actions())
    for f in (server.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
    while not app.works: time.sleep(.1)
    g = projects.group(app.works)[0]; asks = [e for e in store.events(s.id, agent='', kinds=(R.ASK,))]; ids = {f's1r{i}': dict(work=s.id, ask=e['n'], t=e['t']) for i, e in enumerate(asks)}
    task = lambda i, name, items, step: dict(id=i, name=name, outcome=step, state='DONE', needs='', items=items, steps=[dict(name=step, result=step + '.', state='DONE', helpers=[])])
    store.set_note(g['key'], 'TASKS', now(), 0, dict(name='Corner shop', about='A shop.', now='It rests.', next='', ids=ids, tip=[], tasks=[task('t1', 'Add tax to the total', ['s1r1'], 'The total holds the tax'), task('t2', 'Print a receipt', ['s1r2'], 'A receipt is printed')])); app.wake.set()
    pid = projects.short_id(g['key']); q = lambda t: app.code(dict(pid=pid, task=t)); a, b = q('t1'), q('t2'); fa, fb = ({f['name']: f for f in x['files']} for x in (a, b))
    check('the first task has its files, the one of data too', sorted((n, f['kind']) for n, f in fa.items()) == [('rates.json', 'DATA'), ('shop.py', 'CODE'), ('test_shop.py', 'CODE'), ('till.py', 'CODE')], sorted(fa)); check('a file of data is no main piece', all(m['file'] != 'rates.json' for m in a['main']) and a['main'], a['main']); check('and only its own lines count as changed', (fa['shop.py']['came'], fa['shop.py']['went'], 'RATE)' in fa['shop.py']['after'], 'RATE)' in fa['shop.py']['before']) == ([[3, 1, 1]], [[3, 1, 1]], True, False), fa['shop.py'])
    check('the second task has its own', list(fb) == ['shop.py'] and 'RATE)' in fb['shop.py']['before'] and 'def receipt' in fb['shop.py']['after'], fb); out = json.dumps([a, b])
    check('no secret', SECRET not in out and 'secret removed' in out); check('what was opened is shown, the rest only named', [x['name'] for x in a['around']] == ['desk.py'] and 'PLAN' not in out, (a['around'], a['unseen']))
    c = app.changed(dict(pid=pid)); check('all changed files of the project, task by task', {t: sorted(f['name'] for f in fs) for t, fs in c['tasks'].items()} == dict(t1=['rates.json', 'shop.py', 'test_shop.py', 'till.py'], t2=['shop.py']), c); check('the change before both tasks is said', [f['name'] for f in c['files']] == ['shop.py'], c); check('lines are counted as people do', [(f['new'], f['add'], f['rem']) for f in c['tasks']['t1'] if f['name'] == 'rates.json'] == [(True, 4, 0)], c)
    n = fa['till.py']; steps = lambda **k: app.steps(dict(dict(pid=pid, task='t1', file='till.py', side='n', first='2', last='6', have=n['sig']), **k)); g2 = steps(); marks = [[''.join(r[0] for r in x['rows']).count(m) for m in '+-'] for x in g2['steps']]
    check('a piece written in two steps shows both', g2['state'] == 'READY' and marks[0][1] == 0 and marks[1] == [2, 0] and all(x['by'][0]['work'] == s.id for x in g2['steps']), g2); check('the file is another one by now', steps(have='x') == dict(state='CHANGED', steps=[]), steps(have='x'))
    def come(f, end=time.time() + 90):
        while not (x := f()) and time.time() < end: app.wake.set(); time.sleep(.1)
        return x
    p = subprocess.Popen(['node', ROOT + '/tests/codepage.mjs', f'http://127.0.0.1:{server.port}/#{pid}', *sys.argv[1:2]], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        if line.strip() == 'DO change': s.ask(now(), 'The receipt says Sum.'); live(root, s, status='busy', name='shop'); write(now(), 'shop.py', LATER, BOTH); e = come(lambda: next((e for e in store.events(s.id, agent='', kinds=(R.ASK,)) if 'says Sum' in e['text']), None)); time.sleep(1); n = store.note(g['key'], 'TASKS'); n['ids']['s1r9'] = dict(work=s.id, ask=e['n'], t=e['t']); n['tasks'][1]['items'].append('s1r9'); n['tasks'][1]['state'] = 'WORKING'; n['tasks'][1]['steps'].append(dict(name='Say Sum', result='', state='NOW', helpers=[])); store.set_note(g['key'], 'TASKS', now(), 0, n); app.wake.set()
        else: print(line.strip()); bad += line.startswith('WRONG')
    p.wait(); app.codes.held.clear(); q('t2'); last = app.works[0]['last']; write(now(), 'shop.py', LATER + '\n# The end.\n', LATER); come(lambda: app.works[0]['last'] > last); d = q('t2')
    check('an answer without the last change says that a newer one comes', d['renewing'] or 'The end.' in json.dumps(d['files']), d['rev']); app.stopping = True
print(f'codepage: {bad} wrong' if bad else 'codepage: all right'); sys.exit(1 if bad or p.returncode else 0)
