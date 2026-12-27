"""Who a session belongs to.

A session that a program started (`claude -p`, the SDK) reports to that program and not to the owner. It is a worker of the
work that started it. How the parent is found, the surest way first:
- PROCESS: while the worker runs, its process stands below the process of another session. sources.py sees that.
- COMMAND: another session ran a command at that moment that starts `claude`, or any command in the same folder.
Without a parent, the workers of one folder are shown together as one thing that a program did.
"""
import json
import re

from . import records as R
from . import state as S

STARTS = re.compile(r'(?:^|[\s;&|("\'/])claude\b[^|;&]*?\s(?:-p|--print)\b|claude[-_](?:agent|code)[-_]sdk')
STATES = {S.ENDED: S.FINISHED, S.YOUR_TURN: S.FINISHED, S.YOU_STOPPED: S.STOPPED, S.DIED: S.LOST, S.HIT_ERROR: S.FAILED}   # as a helper would be called

def near(a, b):
    """One folder holds the other."""
    a, b = (a or '').rstrip('/') + '/', (b or '').rstrip('/') + '/'; return len(a) > 1 and len(b) > 1 and (a.startswith(b) or b.startswith(a))

def by_command(store, w, works):
    """The session whose command was running when this worker began."""
    t = w['start'] or 0; best = None
    for sid, body in store.rows("select sid, body from event where t between ? and ? and k='CALL' and sid<>? and body like '%\"tool\": \"Bash\"%'", t - 12 * 3600_000, t + 2000, w['id']):
        e = json.loads(body); p = works.get(sid)
        if not p or p['machine'] != w['machine'] or (e['status'] not in (R.BACKGROUND, R.RUNNING) and (e.get('end') or 0) < t - 1000): continue
        if e['status'] == R.BACKGROUND and (n := store.notes(sid).get(e.get('task'))) and n['t'] < t: continue   # it had ended before
        sure = 2 * bool(STARTS.search(e['detail'])) + near(p['folder'], w['folder'])
        if sure and (best is None or (sure, e['t']) > best[:2]): best = (sure, e['t'], sid)
    return best and best[2]

TYPES = re.compile(r'\btmux\b[^\n]*?\b(?:new-session|send-keys|paste-buffer|load-buffer|respawn-pane)\b')

def typed_by(store, w, works, ask):
    """The other session that typed this message, seen by its tmux command at the same moment. None when the owner typed it."""
    folder = short_folder(w); pane = (w['tmux'] or '').split(':')[0]; words = ' '.join(ask['text'].split())[:40]; names = [n for n in (pane, folder) if len(n) > 3]
    for sid, body in store.rows("select sid, body from event where t between ? and ? and k='CALL' and sid<>? and body like '%tmux%' order by t desc", ask['t'] - 90_000, ask['t'] + 3000, w['id']):
        e = json.loads(body); c = ' '.join((e.get('detail') or '').split())
        if sid in works and TYPES.search(c) and (words in c or any(re.search(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', c) for n in names)): return sid

def join(works, store):
    """Gives every worker its `host`, the work of the owner that it belongs to, or '' when none is known. Every host gets its `workers`."""
    by = {w['id']: w for w in works}; known = store.get('kin') or {}; led = store.get('led') or {}; new = False
    for w in works:
        w['workers'] = []; w['led_by'] = None
        if not w['by_program'] and w['last_ask']:   # the owner takes over with one message of their own
            k = f"{w['id']}:{w['last_ask']['n']}"
            if k not in led: led[k] = typed_by(store, w, by, w['last_ask']) or ''; new = True
            w['led_by'] = led[k] if led[k] in by else None
        if not w['by_program']: continue
        if w['started_by']: known[w['id']] = w['started_by']
        elif w['id'] not in known:
            p = by_command(store, w, by)
            if p or w['decision']['state'] not in S.ACTIVE: known[w['id']] = p or ''; new = True
    for w in works:   # the same first order again in the same folder, or a session that says itself where it went on: the newer one took over
        d = w['decision']; w['replaced_by'] = None
        if w['by_program'] or d['state'] not in (S.ENDED, S.DIED): continue
        order = lambda x: (x['goal'] or {}).get('file') or ' '.join(((x['first_ask'] or {}).get('text') or '').split())[:300]; mine = order(w)
        next_one = by.get(w.get('continued')) or next((x for x in works if x['id'] != w['id'] and x['folder'] == w['folder'] and not x['by_program'] and (x['start'] or 0) >= w['last'] - 60_000 and len(mine) > 7 and order(x) == mine), None)
        if next_one: w['replaced_by'] = next_one['id']; w['decision'] = dict(d, state=S.ENDED, why='A newer session took over its work.')
    if new: store.set('kin', dict(list(known.items())[-3000:])); store.set('led', dict(list(led.items())[-3000:]))
    for w in works:
        top, seen = w, set()
        while top and top['by_program'] and top['id'] not in seen: seen.add(top['id']); top = by.get(known.get(top['id']))
        w['host'] = w['id'] if not w['by_program'] else top['id'] if top and not top['by_program'] else ''
        if w['by_program'] and w['host']: top['workers'].append(worker(w))
    return works

def worker(w):
    """A worker in the form of a helper."""
    st = STATES.get(w['decision']['state'], S.RUNNING); says = (w['last_say'] or {}).get('text')
    return dict(id=w['id'], title=job(w), start=w['start'], last=w['last'], end=None if st == S.RUNNING else w['last'], state=st, said=(says or '')[:1500], asked=((w['first_ask'] or w['last_ask'] or {}).get('text') or '')[:1500], calls=w['calls'], failed=w['failed'], parent='', run=None, now=w['open'][-1]['title'] if w['open'] else None)

# -- names --------------------------------------------------------------------

def heading(text):
    m = re.search(r'^#{1,3} +(.+)$', text or '', re.M) or re.search(r'^(.{4,90})$', (text or '').strip(), re.M)
    return re.sub(r'^(?:brief|task|plan|prompt|goal)\s*[:.-]\s*', '', m.group(1).strip(' #*`'), flags=re.I)[:90] if m else None

def job(w):
    """What the work is for, from the records alone."""
    if w['goal']: return heading(w['goal']['text']) or w['folder']
    first = (w['first_ask'] or w['last_ask'] or {}).get('text') or ''; text = re.sub(r'https?://\S+', '', first)
    line = next((l.strip(' #*`>-') for l in text.split('\n') if len(l.strip(' #*`>-')) > 3), '')
    parts = re.split(r'(?<=[a-z0-9)])([.!?:])(?:\s|$)', line); line = parts[0] if len(parts[0].split()) > 2 or len(parts) < 3 else f'{parts[0]}{parts[1]} {parts[2]}'.strip()   # "Read first: ..." names nothing
    return line if len(line) <= 70 else line[:70].rsplit(' ', 1)[0] + ' ...'

def short_folder(w): return (w['folder'] or '').rstrip('/').rsplit('/', 1)[-1] or 'this computer'

def brief(name):
    """A title is short. "Agentview: understand what all my coding agents are doing" is called Agentview."""
    if len(name or '') <= 48: return name
    head = re.split(r':\s|\s-\s', name)[0].strip()
    return head if 3 <= len(head) <= 48 else name[:48].rsplit(' ', 1)[0].rstrip(' ,;:-') + ' ...'

def name(w, board): return w['named'] or brief(_name(w, board))
def _name(w, board):
    """The name of a piece of work. A name that the owner gave always wins."""
    if board: return board['title']
    if w['goal'] or w['by_program']: return job(w) or short_folder(w)
    title = w['title'] if w['title'] and not R.FILE.search(w['title']) else None
    return title or job(w) or short_folder(w)

def distinct(rows):
    """Two pieces of work never have the same name on the page. rows: [(key, name, folder, start text)] -> {key: name}"""
    n = {}
    for r in rows: n.setdefault(r[1], []).append(r)
    out = {}
    for name, same in n.items():
        for key, _, folder, since in same: out[key] = name if len(same) == 1 else f'{name} ({folder})' if len({r[2] for r in same}) == len(same) else f'{name} ({since})'
    return out
