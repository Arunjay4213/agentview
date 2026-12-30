"""Level 2: one piece of work in depth, the records behind a sentence, diffs, and answers to questions."""
import json
import os
import re
import threading
import time

from . import records as R
from . import state as S
from .mind import LAST, VOICE, ModelError, Notes, _basis, _obj, _s, _src, clock, gist, line, newest, share, short
from .redact import MARK, redact, redact_all
from .private import closed

def sub(p, aid):
    """The picture of one leading helper as if it were a piece of work of its own, so that the same notes can be written about it."""
    hs = {h['id']: h for h in p['helpers']}; h = hs.get(aid)
    if not h: return None
    below, todo = [], [aid]
    while todo:
        i = todo.pop()
        for k in hs.values():
            if k['parent'] == i: below.append(dict(k, parent='' if i == aid else k['parent'])); todo.append(k['id'])
    st = {S.RUNNING: S.WORKING, S.WAITING: S.WORKING_IN_BACKGROUND}.get(h['state'], S.ENDED)
    return dict(p, id=f"{p['id']}/{aid}", helpers=below, workflows=[], commands=[], open=[], asking=None, last=h['last'], start=h['start'], tip=h['tip'], asks=1, last_ask=dict(t=h['start'], n=1, text=h['asked']), last_say=None, by_program=False, workers=[],
                decision=dict(p['decision'], state=st, why=f"This helper is {h['state']}.", need=None), test=None, files={})

def evidence(store, sid, src):
    """The records behind a sentence. `src` is what the notes stored: a record of the main agent, or a helper."""
    base, _, agent = sid.partition('/'); out = []
    for x in src[:12]:
        if 'n' in x:
            e = store.event(base, agent, x['n'])
            if e: out.append(show(e))
        else:
            says = store.events(base, agent=x['agent'], kinds=(R.SAY,), limit=1)
            out += [dict(show(e), helper=x['agent']) for e in says]
    return out

def show(e):
    """One record as the page shows it."""
    d = {k: e[k] for k in ('n', 't', 'k', 'agent', 'text', 'title', 'tool', 'detail', 'out', 'status', 'end', 'exit', 'file', 'add', 'rem', 'questions', 'answers', 'via', 'counts') if e.get(k) not in (None, '', [], {})}
    return d

def around(store, sid, n, agent, size=6):
    es = store.rows('select body from event where sid=? and agent=? and n between ? and ? order by n', sid, agent, n - size, n + size); return [show(json.loads(b)) for b, in es]

SHORT = 1500, 6000   # the lengths to which an order and a message are shortened when they are stored
def handed(i):
    """What a helper of a workflow gives back, as text: the names of the parts are the headings."""
    def say(v, deep=0, key=''):
        pad = '  ' * deep
        if isinstance(v, bool): return 'yes' if v else 'no'
        if isinstance(v, dict): return '\n'.join(f"{pad}- {redact(k).replace('_', ' ')}: {say(x, deep + 1, k).lstrip() if not isinstance(x, (dict, list)) else chr(10) + say(x, deep + 1, k)}" for k, x in v.items())
        if isinstance(v, list): return '\n'.join(f'{pad}- {say(x, deep + 1, key).lstrip()}' for x in v) or 'none'
        if v in (None, ''): return 'none'
        s = redact(str(v)); return MARK if key and MARK not in s and any(MARK in redact(t) for t in (json.dumps({key: s}, ensure_ascii=False), f'{key}={s}')) else s   # the name of a part says that its value is a secret, and here the two no longer stand together
    return '\n\n'.join(f"**{redact(k).replace('_', ' ').capitalize()}**\n\n{say(v, 0, k)}" for k, v in i.items()) if isinstance(i, dict) else say(i)
def is_short(text): return len(text or '') in SHORT
def whole(home, store, sid, n, agent=''):
    """All words of one message, or with n=0 of the order that a subagent got, read again from the session's own file. The store keeps only the beginning. None when they are not there any more."""
    w = home.works.get(sid); a = w.agents.get(agent) if w and agent else None
    if not w or agent and not a: return None
    known = (store.event(sid, agent, n) or {}) if n else dict(text=a['tail'].fold.s['prompt'] if a else None)
    if n and known.get('tool') == 'StructuredOutput':
        with open(a['tail'].path if a else w.path, 'rb') as f: f.seek(known['ref'][0]); c = R.record(f.read(known['ref'][1]))['message']['content']
        i = next((b.get('input') for b in c if isinstance(b, dict) and b.get('id') == known.get('id')), None); return dict(text=redact(handed(i)[:300_000]).strip()) if i else None
    if not known.get('text') or n and known['k'] not in (R.SAY, R.ASK): return None
    begin = known['text'][:300].rstrip('…')
    with open(a['tail'].path if a else w.path, 'rb') as f:
        if n: f.seek(known['ref'][0]); lines = [f.read(known['ref'][1])]
        else: lines = [f.readline(4_000_000) for _ in range(40)]
    for l in lines:
        try: c = R.record(l)['message']['content']
        except (ValueError, KeyError, TypeError): continue
        parts = [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []
        for t in (R.text_of(c), *(b.get('text') or (b.get('input') or {}).get('message') for b in parts)):
            for x in (t, R.order_of(t)) if isinstance(t, str) else ():
                if (x := redact(x[:300_000]).strip()).startswith(begin): return dict(text=x)
    return None

def diff(home, store, sid, n, agent=''):
    """The change made by one edit, read again from the session's own file. Only the record that was read before can be named."""
    e = store.event(sid, agent, n); w = home.works.get(sid)
    if not e or not w or not e.get('rref'): return None
    path = w.path if not agent else w.agents[agent]['tail'].path if agent in w.agents else None
    if not path: return None
    if e.get('shut') or closed(e.get('file') or ''): return dict(file=e['file'], t=e['t'], lines=['This file can hold secrets or lies in a folder that is left out, so its text stays closed.'], cut=False)
    def at(ref):
        with open(path, 'rb') as f: f.seek(ref[0]); return R.record(f.read(ref[1]))
    r = at(e['rref']); u = r.get('toolUseResult'); lines = []
    if isinstance(u, dict) and u.get('structuredPatch'):
        for h in u['structuredPatch']: lines += [f"@@ line {h.get('newStart')}"] + h.get('lines', [])
    else:
        i = next((b.get('input') for b in at(e['ref'])['message']['content'] if b.get('id') == e.get('id')), None) or {}
        lines = ['-' + l for l in (i.get('old_string') or '').split('\n') if i.get('old_string')] + ['+' + l for l in (i.get('new_string') or i.get('content') or '').split('\n')]
    env = bool(re.search(r'(^|/)\.env', e.get('file') or ''))
    return dict(file=e.get('file'), t=e['t'], lines=redact('\n'.join(lines[:600]), env).split('\n'), cut=len(lines) > 600)

# -- questions -------------------------------------------------------------

LOOK = _obj(['words', 'from_hours_ago', 'answerable'], words={'type': 'array', 'items': {'type': 'string'}, 'description': '4 to 10 single words or file names that would stand in the records that answer this, also other words for the same thing'},
            from_hours_ago={'type': 'number', 'description': 'how far back to look, in hours. 0 means everything'}, answerable={'type': 'boolean', 'description': 'false when the question has nothing to do with this work'})
ANSWER = _obj(['answer', 'basis', 'src', 'not_known'],
    answer=_s('the answer in 1 to 5 short sentences. The first sentence answers the question directly. For a "why" question give the reason that the agent gave at that time, and say if none was given'),
    basis=_basis, src=_src, not_known=_s('what the records do not show about this, in one sentence. Empty when the answer is complete'))
STOP = set('a an and are as at be been but by can could did do does for from had has have how i if in into is it its me my no not of on or so some than that the their them then there these they this to up was we were what when where which who why will with would you your about just more any all'.split())

def search(store, sid, words, since, limit=60):
    """Records that hold the rarest of the words. Plain counting, no index: a day of work is read in well under a second."""
    base, _, agent = sid.partition('/'); words = [w.lower() for w in words if len(w) > 2 and w.lower() not in STOP][:14]
    if not words: return []
    rows = store.rows('select agent, n, k, t, lower(body) from event where sid=? and t>=?' + (' and agent=?' if agent else ''), *([base, since] + ([agent] if agent else []))); n = max(1, len(rows))
    seen = {w: sum(w in r[4] for r in rows) for w in words}; weight = {R.ASK: 2.2, R.SAY: 1.6, R.NOTE: 1.5, R.THINK: 1.2}; best = []
    for a, i, k, t, body in rows:
        s = sum(1 / (1 + 40 * seen[w] / n) for w in words if w in body)
        if s: best.append((s * weight.get(k, 1) * (1 if not a else .8), a, i))
    best.sort(reverse=True); return [e for e in (store.event(base, a, i) for _, a, i in best[:limit]) if e]

def page_now(projects, sid=None, pid=None):
    """What the page shows at this moment, for the answer to a question: it must not say something else than the page."""
    out = []; span = lambda s: f"{clock(s['start'])} to {clock(s['end'])}, {(s['end'] - s['start']) // 60_000} min" if s['start'] and s['end'] and s['agents'] else f"ended {clock(s['end'])}" if s['end'] else ''
    for p in projects:
        if 'tasks' not in p or sid and sid.partition('/')[0] not in p['works'] or pid and p['pid'] != pid: continue
        out.append(f"PROJECT {p['name']} ({'has an open session' if p['open'] else 'no session is open'}): {p['now']} Next: {p['next'] or '-'}\n  waits for the owner: " + ('; '.join(f"{'READY' if n['ready'] else 'QUESTION'} \"{n['title']}\"" for n in p['needs'] if not n.get('put')) or 'nothing'))
        out += [f"  - task \"{t['title']}\", {t['state']}: {t['out']}" + ''.join(f"\n      step \"{s['title']}\", {s['st']}, {len(s['agents'])} subagents, {span(s)}: {s['out']}" for s in t['steps']) for t in p['tasks'][:9]]
    return '\n'.join(out)[:24_000]

def ask(store, model, works, question, sid=None, habits='', page=''):
    """Answers from the records. Never touches the session itself. `page`: see page_now()."""
    question = question.strip()[:1000]; picks = [w for w in works if not sid or w['id'] == sid.partition('/')[0]]
    heads = []
    for w in picks[:12]:
        b = store.note(w['id'], 'BOARD'); l = store.note(w['id'], 'LEDGER')
        heads.append(f"WORK {b['title'] if b else w['title']} (folder {w['folder']}, state {w['decision']['state']}, last active {clock(w['last'])}): {b['headline'] if b else ''}\n" + ''.join(f"  - {x['name']}: {x['status']}. {x['settled']['text']} Now: {x['now']['text']}\n" for x in (b or {}).get('threads', []))
                     + ''.join(f"  - asked: {x['ask']}: {x['status']}. {x['result']}\n" for x in (l or {}).get('requests', [])))
    heads = (f"THE PAGE SHOWS NOW. What waits for the owner is exactly what stands here, nothing else:\n{page}\n\n" if page else '') + '\n'.join(heads)[:14_000]
    look = model(VOICE, redact(f'{heads}\n\nThe owner asks: {question}\n\nWhat should be looked up in the records?'), LOOK)
    words = look['words'] + re.findall(r'[\w./-]{3,}', question); last = max([w['last'] for w in picks] or [0]); since = last - look['from_hours_ago'] * 3600_000 if look['from_hours_ago'] else 0
    keys, parts = {}, []
    for w in picks:
        s = sid if sid else w['id']; found = search(store, s, words, since, 50 if sid else max(8, 70 // len(picks)))
        if sid: found += store.events(w['id'], agent=sid.partition('/')[2], limit=15)
        new = {(e['agent'], e['n']): e for e in found}
        whole = newest(w); room = share(40_000, len(new) * len(picks), 1500)
        for e in sorted(new.values(), key=lambda e: e['t']):
            k = f'e{len(keys) + 1}'; t = line(e, k, {} if e['agent'] else whole)
            if t: keys[k] = (w['id'], e); parts.append((e['t'], (f"({short(next((h['title'] for h in w['helpers'] if h['id'] == e['agent']), 'helper'), 40)}) " if e['agent'] else '') + gist(t, room if e['agent'] or e['n'] not in whole else LAST + 100)))
        for m in store.moments(s, 60): k = f'm{m["id"]}'; keys[k] = (s, m); parts.append((m['t'], f"[{k}] {clock(m['t'])} NOTED: {m['headline']} {m['did']}"))
    text = ''; parts.sort()
    for _, t in parts: text += t + '\n'
    d = model(VOICE, redact(f'{heads}\n\nRECORDS THAT MAY HELP:\n{text[-60_000:]}\n\nThe owner asks: {question}'), ANSWER)
    src = []
    for k in dict.fromkeys(k.strip('[] ') for k in d['src']):
        if k not in keys: continue
        s, x = keys[k]
        src += [dict(show(x), work=s)] if k[0] == 'e' else [dict(e, work=s) for e in evidence(store, s, x['src'])[:3]]
    return dict(answer=d['answer'], basis=d['basis'] if src else 'SAID', src=src[:10], not_known=d['not_known'])

# -- one subagent, from its request to what became of its result -------------

def used_in(store, w, h):
    """The first words after its end that speak about it. When no other helper ended before the next words, these are about it. Otherwise they must name what it was for."""
    end = h['end'] or h['last']; says = [e for e in store.events(w['id'], since=end, agent=h['parent'] or '', kinds=(R.SAY,), limit_first=8) if end < e['t'] < end + 2 * 3600_000]
    if not says: return None
    if not any(x['id'] != h['id'] and x['parent'] == h['parent'] and x['end'] and abs(x['end'] - end) < 600_000 or x['id'] != h['id'] and x['end'] and end < x['end'] < says[0]['t'] for x in w['helpers']) and says[0]['t'] - end < 600_000: return says[0]
    words = {x for x in re.findall(r'\w{4,}', h['title'].lower()) if x not in ('with', 'from', 'that', 'this', 'agent', 'check', 'review')}
    return next((e for e in says if words and len(words & set(re.findall(r'\w{4,}', e['text'].lower()))) >= min(2, len(words))), None)

def agent(store, w, h, worker=False):
    """w: the work that it belongs to. h: the helper. A worker is a session of its own, so its records have its own number."""
    sid, who = (h['id'], '') if worker else (w['id'], h['id']); es = store.events(sid, agent=who); files = {}; talk = []
    for e in es:
        if e['k'] == R.CALL and 'add' in e:
            f = files.setdefault(os.path.normpath(e['file'] or '?'), dict(add=0, rem=0, created=False, edits=[])); f['add'] += e['add']; f['rem'] += e['rem']; f['created'] |= bool(e.get('created')); f['edits'].append(dict(n=e['n'], agent=who, t=e['t'], add=e['add'], rem=e['rem']))
        if e['k'] in (R.SAY, R.CALL, R.ASK, R.ERROR, R.STOP, R.COMPACT): talk.append({k: v for k, v in show(e).items() if k in ('n', 't', 'k', 'text', 'title', 'status', 'file', 'add', 'rem', 'tool')} | ({'text': e['text'][:6000]} if e.get('text') else {}))
    asked = next((e['text'] for e in es if e['k'] == R.ASK), None) or h['asked']; says = [e for e in es if e['k'] == R.SAY]; done = h['state'] not in (S.RUNNING, S.WAITING); said = says[-1] if says else None
    bad = [e for e in es if e['k'] == R.CALL and e['status'] == R.FAILED]; gave = next((e['n'] for e in reversed(es) if e['k'] == R.CALL and e.get('tool') == 'StructuredOutput' and e['status'] == R.OK), None) if done else None   # a helper of a workflow gives its result back with this tool, and not in a last message
    for x in talk: x.update(title='It gave its result back') if x.get('tool') == 'StructuredOutput' else None
    after = used_in(store, w, h) if done and not h.get('run') else None   # the result of one in a group goes to the group
    return dict(id=h['id'], sid=sid, agent=who, asked=asked, asked_n=next((e['n'] for e in es if e['k'] == R.ASK), 0), said_n=said and said['n'], gave=gave, said=said['text'] if said and done else None, says_now=said['text'] if said and not done else None, now=h.get('now'), talk=talk[:12] + talk[max(12, len(talk) - 260):], left=max(0, len(talk) - 272),
                files=sorted(({'file': f, **x} for f, x in files.items()), key=lambda x: -x['edits'][-1]['t']), failed=len(bad), last_failed=show(bad[-1]) if bad else None, used=after and dict(t=after['t'], text=after['text'], n=after['n']))
