"""Which folders are one project.

A git repository is one project: with its subfolders, all its worktrees, and its copies on other computers (known by the address
of the repository). Without git the folder counts, seen from the home folder, so that ~/play/x is the same project on two computers.
A folder below another one belongs to it, unless the upper one is only a place where projects lie, such as ~/projects.
Work in such a place is named after its session, because the place says nothing about it.
"""
import os
import re
import time

_seen = {}

def _address(config):
    """host/owner/name of the origin. Names and passwords inside an address are dropped."""
    m = re.search(r'\[remote "origin"\][^\[]*?\burl\s*=\s*(\S+)', config)
    m = m and re.search(r'(?:@|//)?([\w.-]+\.[a-z]+)(?::\d+)?[:/]+(.+?)(?:\.git)?/?$', m[1].rpartition('@')[2]); return m and f'{m[1]}/{m[2]}'.lower()

def holds(folder):
    """Is this only a place where projects lie? The home folder is, and one in which most folders are repositories."""
    if folder in ('/', os.path.expanduser('~')): return True
    try: below = [d.path for d in os.scandir(folder) if not d.name.startswith('.') and d.is_dir()][:500]
    except OSError: return False
    repos = sum(os.path.exists(d + '/.git') for d in below); return repos >= 2 and 2 * repos > len(below)

def of_folder(folder):
    """dict(key, top, git, holds): computed on the computer of the folder. key is the same for all folders of one project."""
    if not folder: return None
    old = _seen.get(folder)
    if old and time.time() - old[0] < 300: return old[1]
    home = os.path.expanduser('~'); d, top, address = folder, None, None
    while d not in ('/', home, ''):
        g = d + '/.git'
        try:
            if os.path.isfile(g):      # a worktree or a submodule: the file says where the real one is
                with open(g) as f: real = os.path.normpath(os.path.join(d, f.read(4096).partition('gitdir:')[2].strip()))
                g = real.partition('/worktrees/')[0] if '/worktrees/' in real else real
                top = os.path.dirname(g) if g.endswith('/.git') else d
            elif os.path.isdir(g): top = d
            if top:
                with open(g + '/config', errors='replace') as f: address = _address(f.read(200_000))
                break
        except OSError: break
        d = os.path.dirname(d)
    top = top or folder; r = dict(key=address or ('~' + top[len(home):] if (top + '/').startswith(home + '/') else top), top=top, git=top != folder or bool(address) or os.path.exists(folder + '/.git')); r['holds'] = not r['git'] and holds(folder)
    if len(_seen) > 2000: _seen.clear()
    _seen[folder] = (time.time(), r); return r

def group(works):
    """[dict(key, folders, works, place)], the last active one first. `works` need the field `project` from of_folder(). place: the folder only holds other projects."""
    by = {}
    for w in works:
        p = w.get('project') or (dict(key=w['folder'], git=False) if w['folder'] else dict(key='?', git=False)); g = by.setdefault(p['key'], dict(key=p['key'], git=p['git'], works=[], folders=set())); g['works'].append(w); g['folders'].add(w['folder']); g['place'] = g.get('place') or bool(p.get('holds'))
    for k in sorted((k for k in by if k.startswith(('~/', '/'))), key=len, reverse=True):   # the deepest first
        up = [u for u in by if u != k and u.startswith(('~/', '/')) and k.startswith(u + '/')]
        if not up or by[k]['git']: continue
        u = max(up, key=len); below = [x for x in by if x.startswith(u + '/')]
        if len(below) >= 3 and not by[u]['git'] and u.count('/') < 2: by[u]['place'] = True   # ~/projects is a place, not a project
        if by[u]['place']: continue
        by[u]['works'] += by[k]['works']; by[u]['folders'] |= by[k]['folders']; del by[k]
    return sorted(by.values(), key=lambda g: -max(w['last'] or 0 for w in g['works']))

def own_changes(store, w, limit=110):
    """The changes that the main agent of a session made itself, in groups: [dict(first, last, titles, files)]. A new request, a pause of six minutes, other files or six changes begin a new group. Files outside of the projects, such as scratch files, do not count."""
    from . import records as R
    from .code import WRITES
    out, asked, after, said = [], 0, '', ''
    for e in store.events(w['id'], agent='', kinds=(R.CALL, R.ASK, R.SAY)):
        if e['k'] == R.SAY: said = e['text']; continue
        if e['k'] == R.ASK: asked += e.get('via') != 'AUTO'; m = re.search(r'<summary>(.*?)</summary>', e['text'], re.S); after, said = m[1] if m else e['text'], ''; continue
        if e.get('status') in (R.REJECTED, R.BLOCKED) or not ('add' in e or e.get('tool') == 'Bash' and (e['writes'] if 'writes' in e else WRITES.search(e.get('detail') or ''))): continue
        at = next((m[1] for m in [re.match(r'cd (\S+?)/?(?: |;|&|$)', e.get('detail') or '')] if m), e.get('cwd') or w['folder'] or '')
        files = [place(e['file'], w['folder'], '')] if e.get('file') else [place(f, w['folder'], at) for f in (e['writes'] if 'writes' in e else R.code_named(e['detail']))]
        if not files: continue
        g = out[-1] if out else None
        if not g or g['asked'] != asked or e['t'] - g['last'] > 360_000 or g['n'] >= 6 or not set(files) <= set(g['files']): g = dict(asked=asked, first=e['t'], last=e['t'], n=0, titles=[], files=[], after=after); out.append(g)
        g['said'] = said; g['last'] = e['t']; g['n'] += 1; g['titles'].append(e['title'] + begins(e)); g['files'] = list(dict.fromkeys(g['files'] + files))
    out = sorted(out + orders(store, w), key=lambda g: g['first']); return out[-limit:] if limit else out
def begins(e):
    """What a file that a command writes whole says about itself in its first line."""
    m = re.search(r'<<-?\s*[\'"]?\w+[\'"]?[^\n]*\n(?:#!.*\n|<!\S.*\n)?\s*(?://|#|\"\"\"|/\*+|<!--)\s*(\S[^\n]{12,160})', e.get('detail') or ''); return f" (it begins: {m[1].strip()})" if m else ''
def place(path, folder, at):
    """The path from the folder of the session on. The same name can stand in two versions of a project, such as page/app.js and next/page/app.js."""
    p = os.path.normpath(path if path.startswith('/') else os.path.join(at if at.startswith('/') else os.path.join(folder or '/', at), path)); f = (folder or '/').rstrip('/') + '/'
    return '/'.join((p[len(f):] if p.startswith(f) else p).split('/')[-4:])
def orders(store, w):
    """A subagent that had finished can get a new order. What it changes from then on can belong to another task: [dict(first, last, titles, files, agent)]."""
    from . import records as R
    out, who = [], {h['id']: h for h in w['helpers']}
    for e in store.events(w['id'], agent='', kinds=(R.CALL,)):
        if e.get('tool') != 'SendMessage' or not (m := re.search(r'"resumedAgentId"\s*:\s*"(\w+)"', e.get('out') or '')) or m[1] not in who: continue
        for g in out:
            if g['agent'] == m[1] and g['last'] is None: g['last'] = e['t'] - 1
        out.append(dict(asked=0, first=e['t'], last=None, n=1, titles=[re.sub(r'^Tell another agent: ', '', e['title']), re.sub(r'\s+', ' ', e.get('detail') or '')[:260]], files=[f"new order to the helper \"{who[m[1]]['title']}\""], agent=m[1]))
    for g in out: g['last'] = g['last'] or 1 << 60
    return out
def kept(w, g):
    """What the list of ids keeps of a group of changes."""
    return dict(work=w['id'], changes=[g['first'], g['last']], t=g['first'] if g.get('agent') else g['last'], **({'agent': g['agent']} if g.get('agent') else {}))

SORT = 110   # so many helpers and groups of changes in one question
def asked_in(note, t, work):
    """When the owner first asked for this task in this session, 0 when the session only has a part in it, None when it has nothing to do with it."""
    mine = [r for i in t['items'] if (r := note['ids'].get(i)) and r['work'] == work and ('ask' in r or 'thread' in r)]; return min((r['t'] for r in mine if 'ask' in r), default=0) if mine else None
def goals(note, work):
    """The places in the list of the tasks that a change of this session can belong to. The records say it: the owner asked for them there. Or nobody asked for them anywhere: an agent began them itself, and nothing in them is of another session."""
    asked = [i for i, t in enumerate(note['tasks']) if asked_in(note, t, work) is not None]
    return sorted(asked + [i for i, t in enumerate(note['tasks']) if all(r['work'] == work and 'ask' not in r and 'thread' not in r for x in t['items'] if (r := note['ids'].get(x)))]) if asked else list(range(len(note['tasks'])))
def fits(note, t, r, start=None):
    """No change and no subagent belongs to a task that its session has nothing to do with, or that nobody had asked for yet. start: when the subagent began."""
    return note['tasks'].index(t) in goals(note, r['work']) and (r['changes'][1] if start is None else start) >= (asked_in(note, t, r['work']) or 0) - 60_000

def unsorted(store, works, note, name, clock, short):
    """Of one session, the one with the newest: helpers without a task, and older groups of changes that no list has shown to the model yet, the newest first: ([line], {id: what it is}). Asked about once: what fits no task stays without one."""
    had = {(r['work'], r['changes'][0]) for r in note['ids'].values() if 'changes' in r} | {tuple(x[:2]) for x in note.get('nowhere', []) if len(x) != 3}; out = []   # a group that fitted nowhere is asked about a second time, when the list of tasks may be a better one
    for w in works:
        for g in own_changes(store, w, None):
            if (w['id'], g['first']) not in had: out.append((min(g['last'], w['last'] or 0), w, g))
    lines, ids = [], {}; homes = note.setdefault('homes', {})
    free = sorted(((h['start'] or 0, h['id'], w, h) for w in works for h in w['helpers'] if not h['parent'] and h['id'] not in homes and (w['id'], h['id']) not in had), key=lambda x: x[:2], reverse=True)
    first = max([(x[0], x[2]['id']) for x in free] + [(x[0], x[1]['id']) for x in out], default=(0, None))[1]; free = [x for x in free if x[2]['id'] == first][:SORT]; out = [x for x in out if x[1]['id'] == first]
    for j, (t, _, w, h) in enumerate(free): k = f'a{j + 1}'; ids[k] = dict(work=w['id'], helpers=[h['id']]); lines.append(f"[{k}] {clock(t)} helper \"{h['title']}\": {'its order: ' + short(h['asked'], 260) if h.get('asked') else ''}{' Its result: ' + short(h['said'], 120) if h.get('said') else ''}")
    out = sorted(out, key=lambda x: -x[0])[:SORT - len(free)]
    for j, (_, w, g) in enumerate(out): k = f'g{j + 1}'; ids[k] = kept(w, g); lines.append(f"[{k}] {clock(g['first'])} {', '.join(g['files'][:7])}: {'; '.join(short(t, 80) for t in dict.fromkeys(g['titles'][:2] + g['titles'][-2:]))}{'. After: ' + short(g['after'], 110) if g.get('after') else ''}{'. It said: ' + short(g['said'], 170) if g.get('said') else ''}")
    return lines, ids
def put_in(note, ids, places, starts={}):
    """Puts sorted groups into their tasks. places: {number of the task: [id]}. starts: {subagent: when it began}"""
    placed = set()
    for n, ks in places.items():
        if not 0 < n <= len(note['tasks']): continue
        for k in ks:
            if k in ids and 'helpers' in ids[k]:
                if fits(note, note['tasks'][n - 1], ids[k], starts.get(ids[k]['helpers'][0], 1 << 60)): note['homes'].setdefault(ids[k]['helpers'][0], []).append(note['tasks'][n - 1]['id']); placed.add(k)
            elif k in ids and fits(note, note['tasks'][n - 1], ids[k]): new = 'o' + str(len(note['ids']) + 1); note['ids'][new] = ids[k]; note['tasks'][n - 1]['items'].append(new); placed.add(k)
    asked = {(r['work'], r['changes'][0]) for r in ids.values() if 'changes' in r}; old = note.get('nowhere', []); twice = {tuple(x[:2]) for x in old if len(x) == 3}
    note['nowhere'] = [x for x in old if tuple(x[:2]) not in asked] + [[r['work'], *(r['changes'] if 'changes' in r else r['helpers'][:1]), *(['TWICE'] if 'changes' in r and (r['work'], r['changes'][0]) in twice else [])] for k, r in ids.items() if k not in placed]

def in_phases(f, helpers, short):
    """A workflow, as one unit for each of its phases: (start, words, state, ids, ''). As one unit, a phase that is finished would look as if it went on while the next one runs."""
    by = {}
    for h in helpers: by.setdefault(h.get('phase') or '', []).append(h)
    def state(hs): n = {}; [n.__setitem__(h['state'], n.get(h['state'], 0) + 1) for h in hs]; return f['state'] if len(by) == 1 else ', '.join(f'{k} {s}' for s, k in n.items())
    return [(f['start'] or 0 if len(by) == 1 else hs[0]['start'] or 0, (f"phase \"{p}\" of the " if len(by) > 1 else '') + f"group \"{f['title']}\": {len(hs)} helpers ({'; '.join(short(h['title'], 40) for h in hs[:8])})", state(hs), [h['id'] for h in hs], '') for p, hs in by.items()]
def items(store, works, name, clock, short, limit=24, told=''):
    """What the owner asked for in all sessions of a project, and the parts of the living work, each with an id. Returns (texts for the model, {id: what it is}). The leading session is marked, when there are several. told: what was said about the project elsewhere. It stands behind the last words that it can settle."""
    from . import records as R
    from .mind import LAST, final_words, gist, report, share
    texts, ids = [], {}; lead = leading(works) if len(works) > 1 else None; newest = {w['id'] for w in sorted(works, key=lambda w: w['last'])[-3:]}   # what they said last is shown whole. Of the older ones the parts of their work tell the result
    works = sorted(works, key=lambda w: w['last'])[-limit:]; most = share(20_000, sum(min(45, w['asks']) for w in works), 420); room = share(16_000, sum(len(w['helpers']) for w in works), 160)   # one long list for all sessions: a few requests and reports are shown whole, many in short
    for i, w in enumerate(works):
        b = store.note(w['id'], 'BOARD'); out = []
        asks = [e for e in store.events(w['id'], agent='', kinds=(R.ASK,)) if e.get('via') != 'AUTO' and len(e['text'].strip()) > 3]
        shown = asks if len(asks) <= 45 else asks[:5] + asks[-40:]
        for j, e in enumerate(shown):
            k = f's{i + 1}r{j + 1}'; ids[k] = dict(work=w['id'], ask=e['n'], t=e['t']); out.append(f"[{k}] {clock(e['t'])} asked: {gist(e['text'], most)}")
        if w['goal']: out.insert(1, f"   (that file says: {gist(w['goal']['text'], 1800)})")
        for j, t in enumerate(b['threads'] if b else []):
            k = f's{i + 1}p{j + 1}'; ids[k] = dict(work=w['id'], thread=t['name'], helpers=t['helpers']); out.append(f"[{k}] part \"{t['name']}\", {t['status']}: {t['you_get']}. So far: {t['settled']['text'] or '-'} Now: {t['now']['text']}")
        flows = {f['id']: f for f in w['workflows']}; alone = [h for h in w['helpers'] if not h['parent'] and h.get('run') not in flows]; mine = {f: [h for h in w['helpers'] if h.get('run') == f and not h['parent']] for f in flows}
        units = sorted([u for i2, f in flows.items() if mine[i2] for u in in_phases(f, mine[i2], short)] + [(h['start'], f"\"{h['title']}\"", h['state'], [h['id']], report(h, room)) for h in alone] + [(h['start'], f"\"{h['title']}\" of the group \"{flows[f]['title']}\"", h['state'], [h['id']], report(h, room)) for f, hs in mine.items() if 1 < len(hs) <= 24 for h in hs], key=lambda u: u[0])
        for j, (t, what, state, who, said) in enumerate(units[-110:]): k = f's{i + 1}h{j + 1}'; ids[k] = dict(work=w['id'], helpers=who); out.append(f"[{k}] {clock(t)} helper {what}: {state}. {said if len(units) < 40 or j >= min(len(units), 110) - 30 else ''}")
        for j, g in enumerate(own_changes(store, w)): k = f's{i + 1}c{j + 1}'; ids[k] = kept(w, g); out.append(f"[{k}] {clock(g['first'])} {'' if g.get('agent') else 'it changed '}{', '.join(g['files'][:7])}: {'; '.join(short(t, 260 if g.get('agent') else 70) for t in dict.fromkeys(g['titles'][:1] + g['titles'][-2:]))}")
        say = final_words(w['last_say'], LAST if w['id'] in newest else 700)
        if out: texts.append(f"SESSION \"{name(w, b)}\", {clock(w['start'])} to {clock(w['last'])}, {w['decision']['state']}{', THIS ONE LEADS' if w is lead else ''}\n" + '\n'.join(out) + (f"\nits last words: {say}" if say else '') + ''.join(f"\nCHECKED: \"{x['title']}\" waits in a session of another project. It is no goal and no step of this one." for x in (say and store.need(w['id'], w['last_say']['n']) or {}).get('needs', []) if x.get('standing') == 'WAITS_ELSEWHERE'))
    if texts and told: texts[-1] += f"\nSINCE THEN, in sessions of other projects. This session does not know it, and it counts more than its last words. What was done, decided or published there is DONE here too, and no step may still wait for it:\n{told}"
    return texts, ids

def complete(new, ids):
    """The model sometimes names a goal without saying which request it comes from. When a session has requests that stand in no task, they are the ones it meant. A goal behind which nothing stands is left out."""
    for t in new['tasks']: t['items'] = [i for i in dict.fromkeys(i.strip('[] ') for i in t['items']) if i in ids]
    empty = [t for t in new['tasks'] if not t['items']]; put = {i for t in new['tasks'] for i in t['items']}; loose = {}
    for i, r in ids.items(): loose.setdefault(r['work'], []).append(i)
    free = sorted((rs for rs in ([i for i in l if 'ask' in ids[i] or 'thread' in ids[i]] for l in loose.values()) if rs and not put & set(rs)), key=lambda rs: -max(ids[i].get('t') or 0 for i in rs))
    for t, rs in zip(empty, free): t['items'] = rs
    if any(t['items'] for t in new['tasks']): new['tasks'] = [t for t in new['tasks'] if t['items']]

def keep_ids(new, ids, old, made=0):
    """A task keeps its address while its goal is the same, also when it gets a new name or a new place in the list. made: the time of the new list."""
    complete(new, ids)
    what = lambda note, known: [{(r['work'], r.get('ask') or r.get('thread')) for i in t['items'] if (r := known.get(i))} for t in note['tasks']]
    a, b = what(new, ids), what(old, old['ids']) if old else []; free = dict(enumerate(b)); top = max([int(i[1:]) for i in [*(t['id'] for t in old['tasks']), *(old.get('moved') or {})]] + [old.get('used', 0)] if old else [0])   # an address that was used is never given out again
    pairs = sorted(((new['tasks'][i]['name'] == old['tasks'][j]['name'], same_step(new['tasks'][i]['name'], old['tasks'][j]['name']), len(x & y) / (len(x | y) or 1), -i, -j) for i, x in enumerate(a) for j, y in free.items()), reverse=True) if old else []
    for _, same, share, i, j in pairs:
        if (same or share >= .3) and -j in free and 'id' not in new['tasks'][-i]: new['tasks'][-i]['id'] = old['tasks'][-j]['id']; del free[-j]
    for t in new['tasks']:
        if 'id' not in t: top += 1; t['id'] = f't{top}'
    if not old: return dict(new, moved={}, homes=homes_of(new, ids), used=top)
    new['name'] = old.get('name') or new.get('name')   # a project does not get another name while the owner looks at it
    same = lambda r: (r['work'], 'ask', r['ask']) if 'ask' in r else (r['work'], 'changes', r['changes'][0]) if 'changes' in r else (r['work'], 'part', r['thread']) if 'thread' in r else (r['work'], 'who', tuple(r.get('helpers', [])))
    now_ = {}; by = {t['id']: t for t in new['tasks']}; before = {t['id']: t for t in old['tasks']}
    for i, r in ids.items(): now_.setdefault(same(r), i)
    def here(i):   # the id that something from the last list has now
        r = old['ids'].get(i)
        if not r: return None
        if same(r) not in now_: k = f'k{len(ids) + 1}'; ids[k] = r; now_[same(r)] = k
        return now_[same(r)]
    was = {t['id']: [k for i in t['items'] if (k := here(i))] for t in old['tasks']}; put = {i for t in old['tasks'] for i in was[t['id']] if 'changes' in ids[i]}
    first = {t['id']: set(t['items']) for t in new['tasks']}
    # a group of changes stays where it was put, so that the code of a task does not change by itself
    for t in new['tasks']: t['items'] = [i for i in t['items'] if i not in put or i in was.get(t['id'], [])]
    for k, items_ in was.items():
        if k in by: by[k]['items'] += [i for i in items_ if i in put and i not in by[k]['items']]
    # a task that is not in the new list: another one took it over, or it stays
    helped = {t for ts in homes_of(old, old['ids']).values() for t in ts}
    asks = lambda t: {i for i in t['items'] if 'ask' in ids.get(i, {})}; into = {}
    for k, o in before.items():
        if k in by: continue
        best = max((t for t in new['tasks'] if t['id'] in first), key=lambda t: len(first[t['id']] & set(was[k])), default=None)
        theirs = {i for i in was[k] if i not in put}; own = {i for i in theirs if sum(i in x for x in was.values()) == 1}   # one request can stand in several tasks. A finished task is only taken over by the one that has what was asked for in it alone: the model leaves out old ones
        if best and o['state'] == 'DONE' and best['id'] in before and not same_step(o['name'], before[best['id']]['name']): best['items'] = [i for i in best['items'] if i not in own]; continue   # both stood in the list as two tasks: a finished one does not vanish into its neighbour
        if best and (2 * len(first[best['id']] & own) > len(own) if o['state'] == 'DONE' else first[best['id']] & theirs): into.setdefault(best['id'], []).append(k)
    moved = {ks[0]: t for t, ks in into.items() if len(ks) == 1}   # one list that puts several tasks into one is too coarse: they stay
    for k, o in before.items():
        if k in moved: by[moved[k]]['items'] += [i for i in was[k] if i in put and i not in by[moved[k]]['items']]
        elif k not in by and (was[k] or k in helped): new['tasks'].append(dict(o, items=was[k], steps=[dict(s, helpers=[h for x in s['helpers'] if (h := here(x))]) for s in o['steps']]))
    named = {i for t in new['tasks'] for i in t['items']}   # a request that the model left out this time stays where it was: it says since when the task was asked for
    for k, l in was.items(): t = next((t for t in new['tasks'] if t['id'] == moved.get(k, k)), None); t and t['items'].extend(i for i in l if 'ask' in ids[i] and i not in named)
    told = {same(r) for r in old['ids'].values()}
    # a task keeps its name while more than half of what the owner asked for in it is the same, and its steps while nothing new was asked for
    for t in new['tasks']:
        o = before.get(t['id']); asked = asks(t)
        if not o and asked and not any(same(ids[i]) in told for i in asked): t['steps'] = [ended(s, None, made) for s in t['steps']]   # asked for and finished between two lists
        if not o or not o['name']: continue
        new_ = asked - set(was[t['id']])
        if not new_ or 2 * len(new_) < len(asked): t['name'] = o['name']
        if not new_: t['steps'] = keep_steps(t['steps'], [dict(s, helpers=[h for x in s['helpers'] if (h := here(x))]) for s in o['steps']], ids, made=made)
        else: t['steps'] = [next((ended(n, s, made) for s in o['steps'] if same_step(n['name'], s['name'])), n) for n in t['steps']]   # the list of a new request begins anew. What was finished before stays finished since then
    # a finished task opens again when something new stands in it: a request, a subagent or a change. Other words of the small model are nothing new
    parts = lambda rs: {x for r in rs for x in [*[(r['work'], k, r[k][0] if k == 'changes' else r[k]) for k in ('ask', 'changes') if k in r], *[(r['work'], 'who', h) for h in r.get('helpers', [])]]}; had = parts(old['ids'].values())
    for t in new['tasks']:
        o = before.get(t['id'])
        if not o or o['state'] != 'DONE' or t['state'] == 'DONE' and all(s['state'] in ENDED for s in t['steps']) or parts(ids[i] for i in [*t['items'], *(h for s in t['steps'] for h in s['helpers'])] if i in ids) - had: continue
        t.update(state='DONE', outcome=o['outcome'], needs=o['needs'], steps=[dict(s, helpers=[h for x in s['helpers'] if (h := here(x))]) for s in o['steps']])
    for a, b in (old.get('moved') or {}).items(): moved.setdefault(a, moved.get(b, b))
    moved = {a: b for a, b in moved.items() if a not in {t['id'] for t in new['tasks']}}   # it is there again
    stay(new, ids, homes_of(old, old['ids']), moved)
    return dict(new, moved=moved, homes=homes_of(dict(new, homes={a: [moved.get(t, t) for t in ts] for a, ts in homes_of(old, old['ids']).items()}), ids), nowhere=old.get('nowhere', []), used=top)
def without(note, work):
    """The list of the tasks after one session of the project was left out, and the tasks that had something of it. used: the highest number that a task ever had here, because the mark "done" of the owner hangs on the number."""
    ids = note.get('ids', {}); gone = {i for i, r in ids.items() if r['work'] == work}; agents = {a for i in gone for a in ids[i].get('helpers', [])}; tasks, touched = [], []
    for t in note['tasks']:
        items, steps = [i for i in t['items'] if i not in gone], [dict(s, helpers=[i for i in s['helpers'] if i not in gone]) for s in t['steps'] if not s['helpers'] or set(s['helpers']) - gone]
        if items == t['items'] and steps == t['steps']: tasks.append(t); continue
        touched.append(t['id'])
        if items: tasks.append(dict(t, items=items, steps=steps))
    used = max([note.get('used', 0)] + [int(i[1:]) for i in [*(t['id'] for t in note['tasks']), *(note.get('moved') or {})]]); tip = note.get('tip')
    return dict(note, tasks=tasks, ids={i: r for i, r in ids.items() if i not in gone}, homes={a: ts for a, ts in (note.get('homes') or {}).items() if a not in agents}, nowhere=[x for x in note.get('nowhere', []) if x[0] != work], lead=None if note.get('lead') == work else note.get('lead'),
                tip=[tip[0], [i for i in tip[1] if i != work], *tip[2:]] if tip else tip, name='', about='', now='', next='', used=used), touched   # name, about, now, next: they can speak of it. The next list brings them anew

def begun_again(helpers):
    """{helper that did not finish: the later one with the same name}. It was started again for the same job."""
    out, last = {}, {}
    for h in sorted(helpers, key=lambda h: -(h['start'] or 0)):
        k = (h['parent'], h['title'])
        if k in last and h['state'] != 'FINISHED': out[h['id']] = last[k]
        else: last[k] = h['id']
    return out
def settled(old, note):
    """The subagents that stand in the same task as in the last list. One whose task was taken over by another one is not settled: did it work for that one too?"""
    return {a for a, ts in ((old or {}).get('homes') or {}).items() if set(ts) & set((note.get('homes') or {}).get(a, []))}
def timely(note, starts, again={}, settled=()):
    """A subagent of a session that has nothing to do with a task, or that began before the owner asked for it, did not work for it, whatever the words say. Then nobody knows its task, until it is sorted by its order. starts: {subagent: when it began}. settled: those that got their task before. They stay there, also when the model names other requests this time."""
    ids = note['ids']; by = {t['id']: t for t in note['tasks']}; lead = {a: r['work'] for r in ids.values() for a in r.get('helpers', [])}
    wrong = lambda a, t: a in starts and a in lead and a not in again and a not in settled and t in by and not fits(note, by[t], dict(work=lead[a]), starts[a])
    for a, ts in list((note.get('homes') or {}).items()):
        left = [t for t in ts if t in by and not wrong(a, t)]
        if left: note['homes'][a] = left
        else: del note['homes'][a]
    for a, b in again.items():
        if (note.get('homes') or {}).get(b): note['homes'][a] = list(note['homes'][b])
    for t, i in [(t, i) for t in note['tasks'] for i in t['items'] if 'changes' in ids.get(i, {}) and not fits(note, t, ids[i])]: t['items'].remove(i); ids.pop(i) if not any(i in x['items'] for x in note['tasks']) else None   # it is asked about again
    homes = note.get('homes') or {}
    for t in note['tasks']:
        for s in list(t['steps']):
            old = [i for i in s['helpers'] if (hs := ids.get(i, {}).get('helpers')) and all(wrong(a, t['id']) for a in hs)]
            if not old: continue
            s['helpers'] = [i for i in s['helpers'] if i not in old]
            if not s['helpers'] and len(t['steps']) > 1: t['steps'].remove(s)   # the step told of that work only
        for s in t['steps']: s['helpers'] = [i for i in s['helpers'] if not (hs := ids.get(i, {}).get('helpers')) or any(t['id'] in homes.get(a, [t['id']]) for a in hs)]   # a helper of another task
    return note
def homes_of(note, ids):
    """{subagent: [its tasks]}. The first list that named it decides. Where it stands among the things of a task counts more than a step that names it: a step can name a helper of another task by mistake."""
    out, told, step = dict(note.get('homes') or {}), {}, {}
    for t in note['tasks']:
        for i in t['items']:
            if 'thread' not in ids.get(i, {}):
                for a in ids.get(i, {}).get('helpers', []): told.setdefault(a, []).append(t['id'])
        for s in t['steps']:
            for i in s['helpers']:
                for a in ids.get(i, {}).get('helpers', []): step.setdefault(a, []).append(t['id'])
    for a, ts in {**step, **told}.items(): out.setdefault(a, list(dict.fromkeys(ts)))
    return out
def stay(new, ids, homes, moved):
    """A subagent stays in its task, because its code goes with it."""
    by = {t['id']: t for t in new['tasks']}
    for t in new['tasks']:
        for s in t['steps']:
            for i in list(s['helpers']):
                its = [{moved.get(h, h) for h in homes[a]} & set(by) for a in ids.get(i, {}).get('helpers', []) if a in homes]
                if not its or any(not x or t['id'] in x for x in its): continue
                s['helpers'].remove(i)   # at which step of its own task it worked is not known

RULES = 2   # a change here means that the tasks of the subagents in older notes are not sure
def renewed(note, starts):
    """A list from before RULES: its subagents could stand in tasks of other sessions, and move with each new list. Only what its own steps and things name is taken over, and only where it can be true. The others are sorted again, once, with the next list."""
    if not note or note.get('rules') == RULES: return note
    here = {t['id'] for t in note['tasks']}; return timely(dict(note, moved={a: b for a, b in (note.get('moved') or {}).items() if a not in here}, homes=homes_of(dict(note, homes={}), note['ids'])), starts)

ENDED = ('DONE', 'DROPPED')
def same_step(a, b):
    """Do two names tell of the same step in slightly other words? With other numbers, such as round 2 and round 3, never."""
    (x, n), (y, m) = [({re.sub(r'(?:e|e?s|ed|ing)$', '', w) for w in re.findall(r'[a-z]{4,}', t.lower())}, set(re.findall(r'\d+', t))) for t in (a, b)]; return a.lower() == b.lower() or not (n and m and n != m) and len(x & y) >= .6 * len(x | y) > 0
def ended(new, old, made):
    """The step with `seen`: the time of the list in which it was finished for the first time. old: the same step in the list before, or None when it was not there."""
    seen = (old or {}).get('seen') or (made if new['state'] in ENDED and (not old or old['state'] not in ENDED) else 0); return dict(new, seen=seen) if seen else new
def keep_steps(new, old, ids, most=7, made=0):
    """A step that was shown changes its state and its result. One that ended never goes away. New steps come after the ones that were there. seen: see ended()."""
    who = lambda s: {h for i in s['helpers'] for h in ids.get(i, {}).get('helpers', [])}; left, out = list(new), []
    for s in old:
        if any(same_step(o['name'], s['name']) for o in out): continue   # it stood there twice
        n = next((x for x in left if x['name'].lower() == s['name'].lower()), None) or max((x for x in left if len(who(x) & who(s)) * 2 > len(who(s)) > 0), key=lambda x: len(who(x) & who(s)), default=None) or next((x for x in left if same_step(x['name'], s['name'])), None)
        if n: left.remove(n); out.append(ended(dict(n, name=s['name'], helpers=list(dict.fromkeys(s['helpers'] + n['helpers']))), s, made))
        elif s['state'] in ENDED: out.append(s)
    had = set().union(*map(who, out)) if out else set(); open_ = any(s['state'] not in ENDED for s in old if not any(o['name'] == s['name'] for o in out))
    out += [ended(n, None, made if old else 0) for n in left if (n['state'] not in ENDED or who(n) - had or open_ or not old) and not any(same_step(n['name'], o['name']) for o in out)]   # an ended step without anything new in it is an old one in other words
    out = [s for s in out if s['state'] != 'LATER'] + [s for s in out if s['state'] == 'LATER']
    while len(out) > most: out.remove(next((s for s in out if s['state'] in ENDED and not s['helpers']), None) or next((s for s in out if s['state'] in ENDED), out[0]))
    return out

def short_id(key):
    """The name of a project in an address."""
    import hashlib
    return re.sub(r'[^a-z0-9]+', '-', key.rstrip('/').rsplit('/', 1)[-1].lower()).strip('-')[:30] + '-' + hashlib.sha256(key.encode()).hexdigest()[:4]
def short_name(g): return g['key'].rstrip('/').rsplit('/', 1)[-1] or 'This computer'

BUSY = ('WORKING', 'WORKING_IN_BACKGROUND', 'NEEDS_YOU', 'QUIET_TOO_LONG', 'HIT_ERROR')
def leading(works):
    """The session that says what goes on in a project: the busiest open one, or else the one that was active last. Of two equally busy ones the older, so that the page does not jump between them."""
    def rank(w):
        st = w['decision']['state']; run = sum(h['state'] in ('RUNNING', 'WAITING') for h in w['helpers'] + w.get('workers', []))
        return (not w['alive'], BUSY.index(st), -run, w['start'] or 0) if st in BUSY else (not w['alive'], len(BUSY), -(w['last'] or 0), 0)
    return min(works, key=rank, default=None)
def session_of_place(works):
    """The session that gives its name to the work in a place: the oldest open one, so that the name stays while others come and go."""
    return min(works, key=lambda w: (not w['alive'], (w['start'] or 0) if w['alive'] else -(w['last'] or 0)))
def tell_apart(rows):
    """No two projects have the same name on the page. rows: [(key, name)] -> {key: name}. The project whose folder has that name keeps it, the others get their folder behind it."""
    plain = lambda s: re.sub(r'[\W_]+', '', s).lower(); same, out = {}, {}
    for k, n in rows: same.setdefault(plain(n), []).append((k, n))
    for word, l in same.items():
        own = [k for k, _ in l if plain(short_name(dict(key=k))) == word]; parts = 1; last = lambda k: '/'.join(k.rstrip('/').split('/')[-parts:])
        while len({last(k) for k, _ in l}) < len(l): parts += 1
        for k, n in l: out[k] = n if len(l) == 1 or own == [k] else f'{n} ({last(k)})'
    return out
