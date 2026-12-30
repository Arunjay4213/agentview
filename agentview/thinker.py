"""Decides when the small model is asked, and about what. Never more than about once a minute for one piece of work."""
import json
import re
import sqlite3
import threading
import time

from . import records as R
from . import state as S
from .kin import name, near, short_folder
from . import projects
from .codeview import FORM
from . import recaps
from .mind import LAST, NEED_RULES, STOPS_HERE, WAITS_ELSEWHERE, ModelError, Notes, clock, gist, likeness, long_words, short, told_by, sort_changes, standing, tasks, waits, whole, WARNINGS

RECENT_MS = 24 * 3600_000

OPEN_MS = 180_000   # the owner opened this piece of work within this time
AWAY_MS = 1_800_000   # while no page is open, what is known about work in progress is made newer this often. So the page is ready when the owner opens it

def closed(p): return p['decision']['state'] in (S.ENDED, S.DIED)
def own(p): return not p['by_program']   # the others report to the program that started them. See kin.py

def facts(p):
    """What code knows for certain, for the model."""
    d, hs = p['decision'], p['helpers']; n = lambda st: sum(h['state'] == st for h in hs); out = [f"state {d['state']}: {d['why']}"]
    if hs: out.append(f"helper agents: {len(hs)} started, {n(S.RUNNING) + n(S.WAITING)} not finished, {n(S.FINISHED)} finished, {n(S.FAILED)} failed, {n(S.STOPPED)} stopped")
    ws = p.get('workers') or []; run = [w for w in ws if w['state'] == S.RUNNING]
    if ws: out.append(f"separate headless Claude runs that this session started: {len(ws)}, {len(run)} still running, {sum(w['state'] == S.FINISHED for w in ws)} finished" + (': ' + ', '.join(short(w['title'], 60) for w in run[:8]) if run else ''))
    out += [f"command still running in the background since {clock(c['t'])}: {c['title']}" for c in p['commands'][:5]] + [f"open now since {clock(c['t'])}: {c['tool']} {c['title']}" for c in p['open'][:4]]
    if p['test']: out.append(f"last test run {clock(p['test']['t'])}: {'passed' if p['test']['ok'] else 'FAILED'} {p['test']['counts'] or ''}")
    r = p['refused']
    if r['n'] > 1: out.append(f"{r['n']} of its {r['of']} steps in this turn were refused by a permission rule, last at {clock(r['t'])}: {r['title']}" + ('. It may not be able to finish' if S.hindered(r) else ''))
    if d['state'] in (S.YOUR_TURN, S.YOU_STOPPED) and not p['commands']: out.append('nothing runs that could wake it: no helper, no command. If it says that it waits for something, it waits for nothing, and only the owner can tell it to go on')
    out.append(f"files changed with the edit tools: {len(p['files'])}"); return '; '.join(out)

def questions_of(store, v):
    """What an open session asks the owner itself, in words."""
    d = v['decision']; note = store.need(v['id'], k) if (k := need_key(v, store.note(v['id'], 'BOARD'))) else None; own_ = [x['title'] for x in (note or {}).get('needs', []) if waits(x)]
    if d['state'] != S.NEEDS_YOU: return own_ if not v['led_by'] else []
    return own_ or ([S.asked_at_end(v['last_say']) or d['why']] if not note or d['need'] != S.ASKED_IN_TEXT else [])
def answers(text):
    """Does the owner decide or order something in this message? One that only asks how things stand leaves the question open."""
    return not recaps.asks(text) or any(re.search(r'\w', x) and not x.rstrip().endswith('?') and not recaps.asks(x) for x in re.split(r'(?<=[.!?])\s+|\n+', text))
def with_result(d, before):
    """A second reading can settle a question. A result stays a result until the owner has seen it, whatever else was started since."""
    return d if not before or any(x['kind'] == 'READY' for x in d['needs']) else dict(d, needs=d['needs'] + [before])
def need_key(p, board=None):
    """What may wait for the owner: the number of the open call, or of the last message of a session that rests.
    A busy session can also be blocked, for example when every command is refused. Only its board can tell."""
    st = p['decision']['state']
    if p['asking']: return p['asking']['t'] if p['asking']['agent'] else p['asking']['n']   # the numbers of helpers start at 1 again, a time is never the same
    if st == S.NEEDS_YOU and p['decision']['need'] in (S.PERMISSION, S.UNKNOWN_INPUT): return None   # the window asks for something that is not in the records yet. The last message is about something else
    if st in (S.YOUR_TURN, S.YOU_STOPPED) and p['last_say'] and p['last_ask'] and p['last_ask']['t'] > p['last_say']['t']: return None   # its turn was stopped before it said anything. What it said before that was answered by the new request
    if st in (S.NEEDS_YOU, S.YOUR_TURN, S.YOU_STOPPED, S.ENDED, S.WORKING_IN_BACKGROUND) and p['last_say']: return p['last_say']['n']
    if p['last_say'] and S.hindered(p['refused']): return p['last_say']['n']
    if p['last_say'] and any(x['status'] == 'WAITS_FOR_OWNER' for x in (board or {}).get('threads', [])): return p['last_say']['n']
    return None

def asked_at(note, sid):
    """The last record of another session when this note was made, or None when the note did not know its question."""
    b = (note or {}).get('beside'); return b.get(sid) if isinstance(b, dict) else None
def after(x): return f'(the owner had written there: "{x["asked"]}") ' if x['asked'] else ''
def about(text, named):
    """The paragraphs of a message that name a project. A heading brings the one after it."""
    ps = [x for x in re.split(r'\n\s*\n', text) if x.strip()]; return '\n'.join(x for i, x in enumerate(ps) if named.search(x) or i and re.match(r'\s*(?:#|[^\n]*:\**\s*$|\*\*[^*\n]+\*\*\s*$)', ps[i - 1]) and named.search(ps[i - 1]))

def word(*names): return re.compile(r'(?<![\w-])(?:' + '|'.join(r'[\s_-]+'.join(map(re.escape, re.split(r'[\s_-]+', n))) for n in names) + r')(?![\w-])', re.I)   # a name as a whole word

def finds(store, p):
    """Finds the name of the project of a session in a text. None when it has none: a folder that only holds projects."""
    g = p.get('project') or {}; key = g.get('key') or p['folder']; names = [] if g.get('holds') else [n for n in {(p['folder'] or '').rstrip('/').rsplit('/', 1)[-1], projects.short_name(dict(key=key or '')), store.project_name(key) or ''} if len(n) > 2]
    return word(*names) if names else None
def around(store, works):
    """{id: what one has to know of a session to tell whether it asks the same as another one, and what became of its question}. Read again only when a session or a note has changed, because every pair of sessions is compared."""
    key = store.noted_at, [(q['id'], q['tip'], q['alive'], q['decision']['state'], q['led_by']) for q in works]
    if store.around[0] != key:
        out = {}
        for q in works:
            if not own(q) or closed(q): continue
            board = store.note(q['id'], 'BOARD'); k = need_key(q, board); note = store.need(q['id'], k) if k else None; needs = [x for x in (note or {}).get('needs', []) if x['kind'] != 'READY']; asks = questions_of(store, q) if q['alive'] else []; text = whole(q['last_say']); me = name(q, board)
            out[q['id']] = dict(q=q, key=(q.get('project') or {}).get('key') or q['folder'], project=finds(store, q), name=me.lower(), word=word(me) if len(me) > 2 else None, text=text, end=text[-600:], asks=asks, about=[told_by(y, q['last_say']) | long_words(text[-600:]) for y in asks],
                                unread=q['alive'] and bool(k) and not note, waits=[x for x in needs if waits(x)], reports=[(x.get('session'), x['title']) for x in needs if standing(x) == WAITS_ELSEWHERE])
        store.around = key, out
    return store.around[1]
def called(a, b):
    """Finds the name by which one session would call another one: its project, or in the same project the name of the session. None when it has none."""
    return None if not a or not b else b['project'] if a['key'] != b['key'] else b['word'] if a['name'] != b['name'] else None
def back(a, b):
    """Does the session b tell the owner about a? Then the question of a is its own."""
    return bool((n := called(b, a)) and n.search(b['text'])) or bool(a) and any(to == a['q']['id'] for to, _ in b['reports'])

class Thinker:
    def __init__(self, store, model, rules=lambda p: '', looked=lambda: 0):
        self.store, self.model, self.rules, self.looked = store, model, rules, looked
        self.held = {}   # work -> when its warnings were last held against later records
        self.broken = {}   # (work, kind of note): after an error in the program this one note waits, longer each time, and all others go on
        self.busy, self.claimed, self.fails, self.lock, self.trouble, self.done, self.project = set(), [], 0, threading.Lock(), None, threading.Event(), ('', 0)   # project: the one whose page is open, and since when
        self.files = lambda p, text: ''; self.describe = None; self.works, self.focus = [], ('', 0)   # what the owner has open, and since when
        self.firsts = {}  # (work, question) -> (its last message, when it was first asked)
        self.open = {}    # work -> its messages since the owner last answered it. See unanswered()
        self.words = {}   # work -> what its owner and its agent said in it. See said()
        self.kept = {}    # (work, its last message) -> {(when its note was made, question): {id: record}}. See others()
        old = store.get('model') or {}; model.calls, model.tokens = old.get('calls', 0), old.get('tokens', 0)

    def wants(self, p, now, page_open):
        """The notes that are due for this piece of work, the most useful first."""
        sid, st = p['id'], p['decision']['state']; active = st in S.ACTIVE; out = []; opened = '/' in sid or self.opened(p)
        if p.get('reach', 'HERE') != 'HERE' or not (p['asks'] or p['by_program']): return out
        if active and not page_open: return ['BOARD'] if own(p) and (not (old := self.store.note(sid, 'BOARD')) or p['tip'] > old['tip'][0] and now - old['made'] > AWAY_MS) else out
        k = self.need_key(p) if '/' not in sid and own(p) and not closed(p) else None; old = self.store.need(sid, k) if k else None
        if not opened and (not own(p) or (closed(p) and not self.store.note(sid, 'BOARD')) or (not active and p['last'] < now - RECENT_MS)): return ['NEED'] if old and old['needs'] and old.get('rules') != NEED_RULES else out   # closed sessions and workers only when the owner opens them. What an open one asks stays on the page however long it rests, so that has to follow the rules of today
        if k and (not old or old.get('rules') != NEED_RULES or not (p['decision']['state'] == S.NEEDS_YOU and p['decision']['need'] != S.ASKED_IN_TEXT) and now - old.get('made', 0) > (60_000 if any(x['kind'] != 'READY' for x in old['needs']) else 900_000) and (old.get('later', 0) < self.later(p) or self.new_beside(p, old))): out.append('NEED')   # what is open in its window waits, whatever others say
        tip = [p['tip'], sum(h['state'] in (S.FINISHED, S.FAILED, S.STOPPED) for h in p['helpers']), st]
        if self.warnings(p, now) and now - self.held.get(sid, 0) > (60_000 if not active else 600_000): out.append('AGAIN')
        for kind, every, enough in (('BOARD', 60_000, 1), ('LEDGER', 120_000 if opened else 900_000, 40)) if '/' not in sid else ():
            old = self.store.note(sid, kind)
            if kind == 'LEDGER' and not old and self.behind(p): continue   # without the older notes it would call finished requests "not started"
            if not old: out.append(kind); continue
            new = p['tip'] - old['tip'][0] + 5 * (tip[1] - old['tip'][1]); age = now - old['made']; turned = st != old['tip'][2] or (p['last_ask'] or {}).get('n', 0) > old['tip'][0]
            if (new >= enough and age >= every) or (turned and age > 15_000) or (new > 0 and not active and age > 15_000): out.append(kind)
        if self.behind(p): out += ['MOMENTS'] * self.model.parallel   # catching up: several stretches at once
        elif (g := self.gaps(p)) and (g[-1][1] - g[-1][0] >= 40 or not active or now - p['last'] > 120_000): out.append('MOMENTS')
        return out
    def opened(self, p): return p['id'] == self.focus[0].partition('/')[0] and time.time() * 1000 - self.focus[1] < OPEN_MS
    def later(self, p):
        """When something was last said in another session that can settle what this one waits for, or 0."""
        return max([x['t'] for x in self.told([p])], default=0)
    def said(self, q):
        """[dict(t, by, text, asked)]: what the owner wrote in a session, and what its agent said at the end of each turn, with the request before it. In between it speaks about work that can still change."""
        m = self.words.setdefault(q['id'], dict(tip=-1, n=-1, out=[], last=None, asked=''))
        if m['tip'] != q['tip']:
            for e in self.store.events(q['id'], agent='', after=m['n'], kinds=(R.ASK, R.SAY, R.TURN_END)):
                if e['k'] != R.SAY and m['last']: m['out'].append(m['last']); m['last'] = None   # a turn also begins without the owner, when a command or a helper is finished
                if e['k'] == R.ASK:
                    if e.get('via') != 'AUTO': m['asked'] = short(e['text'], 200); m['out'].append(dict(t=e['t'], by='OWNER', text=e['text'], asked=''))
                elif e['k'] == R.SAY: m['last'] = dict(t=e['t'], by='AGENT', text=e['text'], asked=m['asked'])
                m['n'] = e['n']
            m['tip'] = q['tip']; m['out'] = m['out'][-400:]
        return m['out'] + ([m['last']] if m['last'] and q['turn_ended'] else [])
    def told(self, ps):
        """What was said elsewhere that these sessions of one project may not know: in its other sessions after their last word, and in sessions of other projects wherever its name was used. [dict(t, by, text, work, same)], the oldest first. When nobody names the project, nothing can be known."""
        g = ps[0].get('project') or {}; key = lambda q: (q.get('project') or {}).get('key') or q['folder']; mine = {p['id'] for p in ps}; began = min(p['start'] or 0 for p in ps); since = max((p['last_say'] or {}).get('t', began) for p in ps); out = []
        named = finds(self.store, ps[0])
        for q in self.works:
            if q['id'] in mine or not own(q) or (q['last'] or 0) <= began: continue
            same = not g.get('holds') and (key(q) == key(ps[0]) or not (q.get('project') or {}).get('holds') and near(q['folder'], ps[0]['folder']))   # a folder inside of the project is the same project, as on the page
            for x in self.said(q):
                if x['t'] > since if same else x['t'] > began and named and named.search(x['text']): out.append(dict(x, work=q['id'], same=same, text=x['text'] if same else about(x['text'], named)))
        return sorted(out, key=lambda x: x['t'])
    def warnings(self, p, now):
        """Warnings that have to be held against later records: once when all records so far were read, and again when more was done."""
        if self.behind(p): return []
        rests = p['decision']['state'] not in S.ACTIVE
        return [m for m in self.store.moments(p['id'], 80) if m['kind'] in WARNINGS and m['matters'] >= 3 and not m.get('by_hand') and m['t'] > now - 2 * RECENT_MS
                and (m.get('verdict') is None or m['verdict'] == 'OPEN' and p['tip'] - m['upto'] >= (1 if rests else 40))][-14:]
    def need_key(self, p): return need_key(p, self.store.note(p['id'], 'BOARD'))
    def beside(self, p):
        """[(session, its question in words, how the last message of this one would name it, does it tell about this one)]: what the other open sessions ask the owner now."""
        l = self.around(); a = l.get(p['id']); return [(q['id'], f"{name(q, self.store.note(q['id'], 'BOARD'))}, project {self.store.project_name((q.get('project') or {}).get('key') or '') or short_folder(q)}: {short(x, 300)} Its last message ends with: {short(whole(q['last_say'])[-600:], 600)}", called(a, b), back(a, b)) for i, b in l.items() if i != p['id'] for q in [b['q']] for x in b['asks']][:12]
    def around(self): return around(self.store, self.works)
    def perhaps(self, p, title, alone, known=()):
        """{id: its last record}: the open sessions that perhaps ask what stands on this card, without those whose question its note knew. This one names the other one, or both ask nearly the same and the other one does not tell about this one. alone: the card is the only one, so all of the end of the last message is about it."""
        l = self.around(); a = l.get(p['id']); out = {}
        if not a: return out   # a session that is new here, or that is closed
        text = a['end'] if alone else title; mine = told_by(title, p['last_say']) if alone else long_words(title)
        for i, b in l.items():
            if i == p['id'] or i in known or not (b['asks'] or b['unread']): continue
            n = called(a, b)
            if n and n.search(text if b['asks'] else title) or any(len(c := mine & w) > 1 and len(c) >= .5 * min(len(mine), len(w)) for w in b['about']) and not back(a, b): out[i] = b['q']['tip']
        return out
    def others(self, p, x, note, alone):
        """{id: its last record when this began}: the sessions whose question this card may be. One that was found stays on it until the note is made again, whatever becomes of that session: see stands() in app.py. A card without a note has what earlier notes about the same message had."""
        kept = self.kept.setdefault((p['id'], x['n']), {}); mine = kept.setdefault((note and note.get('made'), x['title']), {})
        if of := x.get('session') if standing(x) == WAITS_ELSEWHERE else x.get('perhaps'): mine.setdefault(of, asked_at(note, of))
        if not note: [mine.setdefault(i, at) for d in list(kept.values()) for i, at in d.items()]
        if not of or standing(x) != WAITS_ELSEWHERE: [mine.setdefault(i, at) for i, at in self.perhaps(p, x['title'], alone, (note or {}).get('beside') or ()).items()]
        while len(self.kept) > 500: self.kept.pop(next(iter(self.kept)))
        return {i: at for i, at in mine.items() if standing(x) == WAITS_ELSEWHERE or not any(to == p['id'] and (alone or likeness(t, x['title']) > .5) for to, t in self.around().get(i, {}).get('reports', ()))}   # the note of the other one says that this one asks it
    def before(self, p, k, theirs):
        """[(id, question, name, False)], {id: record}: the sessions that stood on the cards of this message and ask nothing now. Without them the new note would take a report for a question of its own."""
        note = self.store.need(p['id'], k) or {}; had = {}; now = {i for i, *_ in theirs}
        for x in note.get('needs', []):
            if of := x.get('perhaps') or standing(x) == WAITS_ELSEWHERE and x.get('session'): had[of] = x['title'], asked_at(note, of)
        for (_, title), d in self.kept.get((p['id'], k), {}).items(): had |= {i: (title, at) for i, at in d.items() if i not in had}
        by = {q['id']: q for q in self.works}; l = self.around(); had = {i: v for i, v in had.items() if i not in now and i in by}
        return [(i, f"{name(by[i], self.store.note(i, 'BOARD'))}, project {short_folder(by[i])}: {short(t, 300)} It has had its answer since then, or was closed.", called(l.get(p['id']), l.get(i)), False) for i, (t, _) in had.items()], {i: at for i, (_, at) in had.items()}
    def unanswered(self, p):
        """[dict(n, t, asks, words, end)]: the messages of a session since the owner last answered it. Only what is new is read. asks: the question at its end. words: what tells about it."""
        m = self.open.setdefault(p['id'], dict(tip=-1, n=-1, out=[]))
        if m['tip'] != p['tip']:
            for e in self.store.events(p['id'], agent='', after=m['n'], kinds=(R.ASK, R.SAY)):
                if e['k'] == R.SAY: q = S.asked_at_end(e); m['out'].append(dict(n=e['n'], t=e['t'], asks=q, words=long_words(e['text']) if q else None, end=e['text'][-300:]))
                elif e.get('via') != 'AUTO' and answers(e['text']): m['out'] = []
                m['n'] = e['n']
            m['tip'] = p['tip']
        return m['out']
    def first_asked(self, p, title=''):
        """When this session first asked what it asks now. An agent that is woken by a finished command, or that is only asked how things stand, asks again, or does not repeat its question at all. title: the question in the words of the notes."""
        say = p['last_say']; d = p['decision']
        if not say or p['asking'] or d['need'] in (S.PERMISSION, S.UNKNOWN_INPUT, S.QUESTION, S.PLAN): return d['since']
        if (old := self.firsts.get((p['id'], title))) and old[0] == say['n']: return old[1]
        noted = {n for n, b in self.store.rows('select n, body from need where sid=?', p['id']) if any(y['kind'] != 'READY' and standing(y) == STOPS_HERE for y in json.loads(b)['needs'])}
        words = lambda x: x['words'] if x['words'] is not None else long_words((self.store.event(p['id'], '', x['n']) or {}).get('text')); holds = lambda w, x: len(w & words(x)) >= .6 * len(w)
        end = whole(say)[-300:]; run = [x for x in self.unanswered(p) if x['t'] < say['t'] and (x['asks'] or x['n'] in noted or x['end'] == end)]   # those that ask
        if S.asked_at_end(say) or title and len((w := long_words(title)) & long_words(whole(say))) >= .6 * len(w) or not run: last = say
        else: last = dict(self.store.event(p['id'], '', run[-1]['n']) or say)   # it said something else since then, and its question is still open
        about = [w for w in (told_by(S.asked_at_end(last), last), long_words(title)) if len(w) > 2]
        t = min([last['t']] + [x['t'] for x in run if x['t'] < last['t'] and (x['end'] == whole(last)[-300:] or any(holds(w, x) for w in about))])
        if len(self.firsts) > 500: self.firsts.clear()
        self.firsts[(p['id'], title)] = (say['n'], t); return t
    def new_beside(self, p, old):
        """Did another session begin to ask after this note was made, and may the question in the note be the one of that session?"""
        return any(self.around()[i]['asks'] for x in old['needs'] if waits(x) or x['kind'] != 'READY' and standing(x) == WAITS_ELSEWHERE and not x.get('session') for i in self.perhaps(p, x['title'], True, old.get('beside') or ()))
    def gaps(self, p):
        """Records in which nobody has looked for turning points yet, as (first, last). The first time, only the last day counts."""
        whole = '/' in p['id'] or self.opened(p); out, key = [], ('floor:' if whole else 'floor-new:') + p['id']; at = self.store.get(key) or (None if whole else self.store.get('floor:' + p['id']))
        if at is None:
            since = p['last'] - RECENT_MS if whole else max(p['last'] - RECENT_MS, self.looked())   # the page shows what is new. The whole day is read when the owner opens it
            at = next((e['n'] for e in self.store.events(p['id'].partition('/')[0], since=since, agent=p['id'].partition('/')[2], limit_first=1)), p['tip'] + 1); self.store.set(key, at)
        for a, b in sorted(self.store.noted(p['id']) + [(x[1], x[2]) for x in self.claimed if x[0] == p['id']]):
            if a > at: out.append((at, a - 1))
            at = max(at, b + 1)
        return out + ([(at, p['tip'])] if p['tip'] >= at else [])
    def behind(self, p): return bool(self.gaps(p)) and (not self.store.noted(p['id']) or len(self.gaps(p)) > 1) or any(x[0] == p['id'] and x[3] for x in self.claimed)

    def consider(self, works, page_open, now=None):
        now = now or int(time.time() * 1000); self.works = works
        if self.model.state != S.ON: self.trouble = None; return
        if self.model.asked: return   # a question of the owner goes first
        if self.trouble and now < self.trouble['until']: return
        todo = []; rank = dict(NEED=0, BOARD=1, AGAIN=2, MOMENTS=3, LEDGER=6)   # and the tasks of a project: 2
        for i, p in enumerate(sorted(works, key=lambda p: ('/' not in p['id'], not self.opened(p), p['decision']['state'] != S.NEEDS_YOU, p['decision']['state'] not in S.ACTIVE, -p['last']))):
            todo += [(rank[w] - 3 * self.opened(p) if w == 'MOMENTS' or w == 'LEDGER' else rank[w], i, w, p) for w in self.wants(p, now, page_open) if w == 'MOMENTS' or (p['id'], w) not in self.busy]
        due = [g for g in self.projects_due(works, now, page_open) if (g[0], 'TASKS') not in self.busy]
        waited = lambda w, g: w == 'TASKS' and g[0] == self.project[0] and now - self.project[1] < OPEN_MS and not self.store.note(g[0], 'TASKS')   # the owner has this project open and sees no named tasks yet
        todo += [(-9 if waited('TASKS', g) else 2 if self.store.note(g[0], 'TASKS') else 1, i, 'TASKS', g) for i, g in enumerate(due)]   # a project without named tasks goes before all that is only made newer
        if self.describe and not any(w == 'CODE' for _, w, *_ in self.busy): todo += [(5 if new else 7, i, 'CODE', (key, tip)) for i, (key, tip, new) in enumerate(self.code_due(works, now, page_open))]
        todo = [x for x in todo if self.broken.get((x[3]['id'] if isinstance(x[3], dict) else x[3][0] if isinstance(x[3][0], str) else x[3][0]['folder'], x[2]), {}).get('until', 0) <= now]
        for _, _, w, p in sorted(todo, key=lambda x: x[:2])[:max(any(waited(w, p) for _, _, w, p in todo), self.model.parallel - len(self.busy))]:
            part = None
            if w == 'TASKS':
                with self.lock: self.busy.add((p[0], w))
                threading.Thread(target=self.tasks, args=(*p, now), daemon=True).start(); continue
            if w == 'CODE':
                with self.lock: self.busy.add((p[0], w))
                threading.Thread(target=self.code, args=(*p, now), daemon=True).start(); continue
            if w == 'MOMENTS':
                part = self.claim(p)
                if not part: continue
            with self.lock: self.busy.add((p['id'], w, part and part[0]) if part else (p['id'], w))
            threading.Thread(target=self.think, args=(w, p, now, part), daemon=True).start()
    @staticmethod
    def by_need(gs):
        """First the project that needs the owner, then those at work. The others stay in their order."""
        first = lambda p: (not p['alive'], p['decision']['state'] != S.NEEDS_YOU, p['decision']['state'] not in S.ACTIVE)
        return sorted(gs, key=lambda g: min(map(first, g['works'])))
    def code_due(self, works, now, page_open):
        """Open projects in which something was done, or whose list of tasks was made anew, since the code of their tasks was last described: (key, how far it was read, is it the first time)."""
        for g in self.by_need(projects.group([p for p in works if '/' not in p['id'] and own(p)])):
            if not (note := self.store.note(g['key'], 'TASKS')) or not any(p['alive'] and p.get('reach', 'HERE') == 'HERE' for p in g['works']): continue
            old = self.store.get('described:' + g['key']) or {}; tip = max([note['made']] + [p['last'] or 0 for p in g['works']])
            if old.get('form') != FORM or tip > old['tip'] and now - old['t'] > (300_000 if page_open else AWAY_MS): yield g['key'], tip, not old
    def code(self, key, tip, now):
        def go(): self.describe(key); self.store.set('described:' + key, dict(tip=tip, t=now, form=FORM))
        self.guarded(go, (key, 'CODE'))
    def projects_due(self, works, now, page_open=True):
        """Projects whose list of tasks is older than what is known about them. Only those with an open session, or whose page the owner has open."""
        renewing = any(w == 'TASKS' for _, w, *_ in self.busy)
        for g in self.by_need(projects.group([p for p in works if '/' not in p['id'] and own(p)])):
            ps = [p for p in g['works'] if p['asks'] or p['last_ask']]; here = self.project[0] == g['key'] and now - self.project[1] < OPEN_MS or any(self.opened(p) for p in ps)
            if not ps or not here and not any(p['alive'] for p in ps) or any(p.get('reach', 'HERE') != 'HERE' and p['alive'] for p in ps): continue
            old = self.store.note(g['key'], 'TASKS'); age = now - old['made'] if old else 0; tip = [sum(p['asks'] for p in ps), sorted(p['id'] for p in ps), max([b['made'] for p in ps if (b := self.store.note(p['id'], 'BOARD'))] or [0]), sum(h['state'] not in (S.RUNNING, S.WAITING) for p in ps for h in p['helpers']), max([x['t'] for x in self.told(ps) if not x['same']], default=0)]
            if any(p['alive'] and not self.store.note(p['id'], 'BOARD') and now - (p['start'] or 0) < 120_000 for p in ps): continue   # its parts come first, the tasks are made from them
            asked = old and tip[:2] != old['tip'][:2]; rests = not any(p['decision']['state'] in S.ACTIVE for p in ps); told = old and tip[:4] == old['tip'][:4]   # only another project spoke of it
            older = old and old.get('rules') != projects.RULES and not renewing; renewing = renewing or older   # after an update one project after the other, not all at once
            if not old or older or asked and age > 20_000 or tip != old['tip'] and age > (45_000 if rests and not told else 240_000 if page_open else AWAY_MS): yield g['key'], ps, tip
    def tasks(self, key, ps, tip, now):
        def go():
            old = self.store.note(key, 'TASKS'); lead = projects.leading(ps)['id']; told = '\n'.join(f"- {clock(x['t'])} {'the owner wrote' if x['by'] == 'OWNER' else 'an agent reported'}: {after(x)}{gist(x['text'], 2000)}" for x in self.told(ps) if not x['same'])[-12_000:]; texts, ids = projects.items(self.store, ps, name, clock, short, told=told); starts = {h['id']: h['start'] or 0 for p in ps for h in p['helpers']}; again = {a: b for p in ps for a, b in projects.begun_again(p['helpers']).items()}; old = projects.renewed(old, starts)
            note = projects.keep_ids(tasks(self.model, old, texts, self.rules(ps[-1])), ids, old, now); note = projects.timely(dict(note, ids=ids, tip=tip, lead=lead, rules=projects.RULES), starts, again, projects.settled(old, note)); self.store.set_note(key, 'TASKS', now, 0, note)
            for _ in range(6):   # the older changes, once, one session after the other
                lines, more = projects.unsorted(self.store, ps, note, name, clock, short)
                if not lines: break
                projects.put_in(note, more, sort_changes(self.model, note, lines, of := projects.goals(note, w := next(iter(more.values()))['work']), [projects.asked_in(note, note['tasks'][i], w) for i in of]), starts); projects.timely(note, starts, again, set(note['homes'])); self.store.set_note(key, 'TASKS', now, 0, note)
        self.guarded(go, (key, 'TASKS'))
    def claim(self, p):
        """Takes the newest stretch that nobody reads yet."""
        g = self.gaps(p)
        if not g: return None
        a, b = g[-1]; n = Notes(dict(p, helpers=[]), self.store.events(p['id'].partition('/')[0], agent=p['id'].partition('/')[2])); part = n.stretches([x for x in n.main if a <= x[0]['n'] <= b])
        first = part[-1][0][0]['n'] if len(part) > 1 else a; self.claimed.append((p['id'], first, b, self.behind(p))); return first, b

    def think(self, what, p, now, part=None):
        sid = p['id']
        def go():
            n = Notes(p, self.store.events(sid.partition('/')[0], agent=sid.partition('/')[2]), self.rules(p)); noted = self.store.moments(sid)
            if what == 'NEED':
                k = self.need_key(p); c = p['asking']; told = self.told([p]); later = max([x['t'] for x in told], default=0)
                # of the reports the last ones, and those that speak of the same things
                said = [x for x in told if x['by'] == 'OWNER'][-12:]; ends = [x for x in told if x['by'] == 'AGENT']; mine = set(re.findall(r'\w{5,}', ((p['last_say'] or {}).get('text') or '').lower())); near_ = sorted(ends, key=lambda x: -len(mine & set(re.findall(r'\w{5,}', x['text'].lower()))))[:4]; ends = [x for x in ends if x in near_ or x in ends[-3:]]; ref = {id(x): f'[o{i + 1}] ' for i, x in enumerate(said + ends)}
                other = 'WHAT YOU, THE OWNER, SAID IN OTHER SESSIONS. A question that these words answer is settled:\n' + '\n'.join(f"{ref[id(x)]}{clock(x['t'])} {gist(x['text'], 1500)}" for x in said) + '\n\n' if said else ''
                if ends: other += 'WHAT THE AGENTS OF OTHER SESSIONS REPORTED. This session may not know it. What they show as done, made or published is not waited for any more. A question that stands only here is not a question of this session, so write no item about it:\n' + '\n'.join(f"{ref[id(x)]}{clock(x['t'])} {after(x)}{gist(x['text'], 2500)}" for x in ends) + '\n\n'
                l = self.around(); others = [(q['id'], f"\"{name(q, self.store.note(q['id'], 'BOARD'))}\", folder {short_folder(q)}, project {self.store.project_name((q.get('project') or {}).get('key') or '') or short_folder(q)}", called(l.get(sid), l.get(q['id']))) for q in self.works if q['id'] != sid and own(q) and q['alive']]
                words = set(re.findall(r'\w{4,}', ((p['last_say'] or {}).get('text') or '').lower())); others = [x for x in others if words & set(re.findall(r'\w{4,}', x[1].lower()))][:12]
                theirs = self.beside(p); gone, tips = self.before(p, k, theirs); tips |= {q['id']: q['tip'] for q in self.works if any(q['id'] == i for i, *_ in theirs)}; heard = {ref[id(x)].strip('[] '): dict(work=x['work'], by=x['by'], said=short(x['text'], 300), t=x['t']) for x in said + ends}; before = next((x for x in (self.store.need(sid, k) or {}).get('needs', []) if x['kind'] == 'READY'), None)
                self.store.set_need(sid, k, with_result(n.need(self.model, f"{p['decision']['need'] or ''} " + facts(p) + '. ' + (f"{'The helper ' + chr(34) + c['by'] + chr(34) + ' asks for: ' if c['agent'] else ''}{c['tool']}: {c['title']} {c['detail'][:1500]} {c.get('questions') or ''} {gist(c.get('plan'), LAST)}" if c else 'Nothing is open in the terminal. Judge from the last messages.' + (f' The last message is long, and it ends with this question to the owner: "{q}"' if len((p['last_say'] or {}).get('text') or '') > 1700 and (q := S.asked_at_end(p['last_say'])) else '')), other, '' if c else (lambda f: f'WHAT THE FILES SAY THAT THE LAST MESSAGE NAMES:\n{f}\n\n' if f else '')(self.files(p, (p['last_say'] or {}).get('text') or '')), others, theirs + gone, heard), before) | dict(beside=tips, later=later, made=now, rules=NEED_RULES))
            elif what == 'AGAIN':
                self.held[sid] = now; old = self.warnings(p, now); found = n.again(self.model, old) if old else {}
                for m in old: self.store.judge_moment(m['id'], found.get(m['id'], 'OPEN'), p['tip'])
            elif what == 'MOMENTS':
                new = [x for x in n.main if part[0] <= x[0]['n'] <= part[1]]
                self.store.add_moments(sid, *part, n.stretch(self.model, new, [m for m in noted if m['t'] >= new[0][0]['t'] - 3600_000][:20]) if new else [])
            else:
                old = self.store.note(sid, what); d = (n.board if what == 'BOARD' else n.ledger)(self.model, old, noted, facts(p))
                d['tip'] = [p['tip'], sum(h['state'] in (S.FINISHED, S.FAILED, S.STOPPED) for h in p['helpers']), p['decision']['state']]
                self.store.set_note(sid, what, now, p['tip'], d)
        self.guarded(go, (sid, what, part[0]) if part else (sid, what), part)
    def forget(self):
        for x in (self.held, self.firsts, self.open, self.words, self.kept): x.clear()
    def why(self):
        """What the page has to know when notes are missing."""
        return None if self.model.state != S.ON else self.trouble['why'] if self.trouble else 'one of the notes could not be made because of an error in Agentview, and it is tried again' if any(x['n'] > 1 for x in self.broken.values()) else None
    def guarded(self, go, name, part=None):
        try: self.store.begun.at = self.store.leaves; go(); self.fails, self.trouble = 0, None; self.broken.pop(name[:2], None)
        except ModelError as e:
            self.fails += 1; self.trouble = dict(why=str(e)[:200], until=int(time.time() * 1000) + min(30, 2 ** self.fails) * 30_000)
        except Exception as e:
            import traceback; traceback.print_exc(); n = self.broken.get(name[:2], {}).get('n', 0) + 1; self.broken[name[:2]] = dict(n=n, until=int(time.time() * 1000) + min(60, 2 ** n) * 30_000)
        finally:   # its place first: with a full disk the last line fails, and a place that is not given back is lost until the next start
            with self.lock:
                self.busy.discard(name)
                if part: self.claimed = [x for x in self.claimed if x[:2] != (name[0], part[0])]
            self.done.set()
            try: self.store.set('model', dict(calls=self.model.calls, tokens=self.model.tokens))
            except sqlite3.Error: pass   # written again after the next call
