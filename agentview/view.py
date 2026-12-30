"""One project as the page draws it: its tasks as lines of steps, its orchestrators, its subagents, and what needs the owner.

Names and sentences come from the note TASKS. Everything that can be right or wrong comes from the records: who worked, when,
in which state, and what is open. Where the note and the records disagree, the records win.
"""
import re

from . import kin
from . import projects as P
from . import state as S

DAY = 24 * 3600_000
AGENT = {S.RUNNING: 'NOW', S.WAITING: 'WAIT', S.FINISHED: 'DONE', S.FAILED: 'FAIL', S.STOPPED: 'HALTED', S.LOST: 'CUT'}
LEAD = {S.WORKING: 'NOW', S.WORKING_IN_BACKGROUND: 'WAIT', S.NEEDS_YOU: 'NEEDS', S.YOUR_TURN: 'REST', S.YOU_STOPPED: 'HALTED', S.QUIET_TOO_LONG: 'STILL', S.HIT_ERROR: 'LIMIT', S.ENDED: 'CLOSED', S.DIED: 'CUT', S.MACHINE_UNREACHABLE: 'AWAY'}
STEP = dict(DONE='DONE', DROPPED='LOST', NOW='NOW', STOPPED='PAUSED', LATER='NEXT')   # PAUSED: nobody works on it now. HALTED only when the records show that it was stopped
THREAD = dict(RUNNING='NOW', WAITS_FOR_OWNER='NOW', WAITS_FOR_OTHER='WAIT', STOPPED='PAUSED', DONE='DONE')
NEXT_COMES = ('NOW', 'WAIT', 'NEEDS', 'STILL', 'AWAY')   # the states of a session that goes on by itself or after an answer, or of which nobody knows
RESTS = ((S.QUIET_TOO_LONG, 'STILL'), (S.MACHINE_UNREACHABLE, 'AWAY'), (S.HIT_ERROR, 'LIMIT'), (S.YOU_STOPPED, 'HALTED'), (S.DIED, 'CUT'))   # what an open step is while its session is in this state
GOING = ('NOW', 'WAIT', 'NEEDS')

def plain_words(text, folder):
    """The words of a message without the signs for bold, code and headings, and without the long way to files of the folder it works in."""
    return re.sub(r'(?m)^#+\s*|\*\*|`', '', text).replace((folder or '/nowhere').rstrip('/') + '/', '')
def first(text, n=170):
    lines = [l for l in (text or '').split('\n') if len(l.strip(' #*`>-|')) > 3]; lines = [l for l in lines if l.lstrip()[:1] != '|'] or lines   # the row of a table is no sentence. A heading such as "The idea" says nothing, the line below it does
    line = next((l for l in lines if not re.match(r'\s*(?:#|\*\*[^*]+\*\*:?\s*$)', l) and len(l.strip(' #*`>-|:')) > 14), lines[0] if lines else '').strip(' #*`>-'); return line if len(line) <= n else line[:n].rsplit(' ', 1)[0] + ' ...'

RAW = re.compile(r'^\s*(cd|sed|cat|python\S*|node|rg|grep|ls|for|curl|sleep|echo|tail|head|timeout|\w+=)\b|[;|&]\s|/tmp/|<<')
def doing(h, going):
    """What an agent is doing, in words. A bare command tells the owner nothing, its last sentence does."""
    said = h.get('said') or ''; now = h.get('now') if going else None
    if said.lstrip()[:1] in ('{', '['): said = ' '.join(re.findall(r'"(?:title|name|summary|headline|verdict|result|text)"\s*:\s*"([^"\\]{8,})"', said)[:1])   # an answer for a program: its first words for a reader
    said = first(said); return said if said and (not now or RAW.search(now)) else None if now and RAW.search(now) else now

def agents_of(works, now):
    out = {}
    for w in works:
        limit = w['decision']['state'] == S.HIT_ERROR; reached = up(w, now)
        for h in w['helpers'] + w['workers']:
            st = AGENT[h['state']]; asks = w['asking'] and w['asking']['agent'] == h['id']
            st = 'NEEDS' if asks else 'LIMIT' if limit and st == 'NOW' else st
            if st in GOING and not reached: st = 'AWAY'   # nobody can say whether it still runs
            out[h['id']] = dict(id=h['id'], name=h['title'], run=h.get('run'), kind='headless worker' if h.get('program') or h in w['workers'] else 'subagent', st=st, start=h['start'], since=h.get('since') or h['start'], orders=h.get('orders', 1), end=h['end'], last=h['last'], calls=h['calls'], lead=w['id'], parent=h['parent'] or None,
                                line=doing(h, st in ('NOW', 'WAIT')))
    return out

def below(agents, ids):
    """These agents and all that they started, in the order in which they began."""
    kids = {}; out, todo = set(), [i for i in ids if i in agents]
    for a in agents.values(): kids.setdefault(a['parent'], []).append(a['id'])
    while todo:
        i = todo.pop()
        if i not in out: out.add(i); todo += kids.get(i, [])
    return sorted(out, key=lambda i: (agents[i]['start'] or 0, i))

def rests(works):
    """(the state of an open step on which nobody works, since when): from the sessions that worked on it."""
    return next(((st, w['decision']['since']) for d, st in RESTS for w in works if w['decision']['state'] == d), ('PAUSED', None))

def step(title, out, st, ids, agents, working, by=None, t=None, rest=('PAUSED', None)):
    """The state of a step: running agents make it NOW, and nothing is NOW when nobody works. rest: what it is then, see rests(). STILL is trouble: its session should work and is silent. t: when it began, if no agent says it. Its end is only known from its agents or from the stop of its session."""
    sts = {agents[i]['st'] for i in ids}; over = max([agents[i]['end'] or agents[i]['last'] for i in ids], default=None)
    if sts & set(GOING): st = 'NEEDS' if 'NEEDS' in sts else 'NOW' if 'NOW' in sts else 'WAIT'
    elif 'AWAY' in sts: st = 'AWAY'
    elif st in ('NOW', 'WAIT'):
        st = 'LIMIT' if 'LIMIT' in sts else rest[0] if rest[0] == 'STILL' or not working else st
        if st == rest[0] != 'AWAY' and rest[1]: over = max(over or 0, rest[1])
    elif st == 'NEXT' and ids: st = 'DONE'
    return dict(title=title, out=out, st=st, agents=ids, by=by, start=min([agents[i]['start'] for i in ids], default=t), end=over if st in ('DONE', 'LOST', 'STILL', 'LIMIT', 'HALTED', 'CUT', 'PAUSED') else None)

def beside(a, b, now):
    """Did these two steps run at the same time? Only the times of their agents can say it."""
    if not a['agents'] or not b['agents'] or 'NEXT' in (a['st'], b['st']): return False
    x, y = [(s['start'], s['end'] or now) for s in (a, b)]; both = min(x[1], y[1]) - max(x[0], y[0]); return both > .4 * max(60_000, min(x[1] - x[0], y[1] - y[0]))

def mostly(tasks, work):
    """The tasks that are the business of this session. One to which it only added a little, beside a task of its own, is not."""
    mine = [t for t in tasks if work in t['works']]; most = max([t.get('share', {}).get(work, 1) for t in mine], default=0); return [t for t in mine if t.get('share', {}).get(work, 1) >= most / 2]

def once(steps, agents):
    """The notes sometimes list a finished step again in slightly other words."""
    out = []
    for s in steps:
        twin = next((x for x in out if x['st'] == s['st'] == 'DONE' and P.same_step(x['title'], s['title'])), None)
        if not twin: out.append(s); continue
        ids = below(agents, twin['agents'] + s['agents']); twin.update(step(twin['title'], s['out'] or twin['out'], 'DONE', ids, agents, False, twin['by']), seen=twin.get('seen') or s.get('seen')); twin['end'] = twin['end'] or s['end']
    return out

def in_time(steps):
    """The oldest first. A step whose beginning is not known stays behind the one before it, and what comes later stays last."""
    at, last = {}, 0
    for s in steps: last = at[id(s)] = s['start'] or last
    return sorted(steps, key=lambda s: (s['st'] == 'NEXT', at[id(s)]))

def family(a):
    """The word before the colon: 'audit' of 'audit:look'. Agents with the same one were started for the same thing."""
    m = re.match(r'([\w-]+):\S', a['name']); return m and m[1].lower()

def from_note(note, works, agents):
    by = {w['id']: w for w in works}; out = []; taken = set(); homes = note.get('homes') or {}
    for t in note['tasks']:
        refs = [note['ids'][i] for i in t['items'] if i in note['ids']]; sids = [r['work'] for r in refs if r['work'] in by] or [i for i in [note.get('lead')] if i in by]; steps = []   # a task whose requests are not known belongs to the session that leads
        times = sorted(r['t'] for r in refs if r.get('t')); on = [by[i] for i in dict.fromkeys(sids)]; working = any(w['decision']['state'] in S.ACTIVE for w in on) and t['state'] in ('WORKING', 'WAITING'); rest = rests(on)
        alone = {r['helpers'][0] for s in t['steps'] for i in s['helpers'] if len((r := note['ids'].get(i, {})).get('helpers', [])) == 1}   # one step names the whole group, another one a single helper of it: that one worked on the second
        for s in t['steps']:
            hs = [note['ids'][i] for i in s['helpers'] if i in note['ids']]; ids = [i for i in below(agents, [h for r in hs for h in r.get('helpers', []) if (len(r['helpers']) == 1 or h not in alone) and t['id'] in homes.get(h, [t['id']])]) if i not in taken]; taken |= set(ids); sids += [r['work'] for r in hs if r['work'] in by]
            steps.append(dict(step(s['name'], s['result'], STEP[s['state']], ids, agents, working, by=max(sids, key=sids.count) if sids else None, rest=rest), seen=s.get('seen')))
        steps = in_time(once(steps, agents)); touched = {i: max((r.get('t') or 0 for r in refs if r['work'] == i), default=0) for i in sids}
        out.append(dict(id=t['id'], title=t['name'], edits=any('changes' in r for r in refs), out=t['outcome'], said=t['state'], touched=touched, needs=t['needs'], steps=steps, others=[], asked=max((r['t'] for r in refs if 'ask' in r), default=0), works=list(dict.fromkeys(sids)), share={i: sids.count(i) / len(sids) for i in sids}, last=max([times[-1] if times else 0] + [s['end'] or 0 for s in steps])))
    for t in out:   # agents that belong to the task, and of which no step speaks
        t['others'] = [i for i in below(agents, [a for a, ts in homes.items() if t['id'] in ts]) if i not in taken]; taken |= set(t['others'])
    # An agent that began after the note was written stands beside those of the same group. Without one, its task is not known until the next note
    for a in sorted(agents.values(), key=lambda a: a['start'] or 0):
        if a['id'] in taken or a['parent'] in agents or (a['start'] or 0) < note['made'] - 60_000: continue
        same = lambda i: agents[i]['lead'] == a['lead'] and (a['run'] and agents[i]['run'] == a['run'] and family(agents[i]) == family(a) or not a['run'] and family(a) and family(agents[i]) == family(a))
        t, s = next(((t, s) for t in out for s in reversed(t['steps']) if any(map(same, s['agents']))), None) or next(((t, None) for t in out if any(map(same, t['others']))), (None, None))
        if not t: continue
        ids = below(agents, [a['id']]); taken |= set(ids)
        if s: s.update(step(s['title'], s['out'], s['st'], s['agents'] + ids, agents, True, s['by'], s['start']))
        else: t['others'] += ids
    return out

def from_boards(works, agents, name):
    """Before the note is there: one task for each session, with the parts of its board as steps."""
    out = []
    for w in works:
        b = w.get('board'); st = w['decision']['state']; going, away, rest = st in S.ACTIVE, st == S.MACHINE_UNREACHABLE, rests([w]); taken = set(); steps = []
        for t in (b or {}).get('threads', []): ids = [i for i in below(agents, t['helpers']) if i not in taken]; taken |= set(ids); steps.append(step(t['name'], t['now']['text'] if t['status'] != 'DONE' else t['settled']['text'] or t['now']['text'], THREAD[t['status']], ids, agents, going, w['id'], w['start'], rest))
        left = [i for i in below(agents, [a['id'] for a in agents.values() if a['lead'] == w['id']]) if i not in taken]; done = st in (S.YOUR_TURN, S.ENDED)
        if not steps and not w['last_ask'] and not left: steps.append(step('Nothing asked yet', '', 'NEXT', [], agents, False, w['id']))
        elif not steps or left:
            s = step('Its work so far' if not steps else 'Other work', '', 'DONE' if done else 'NOW', left, agents, going, w['id'], w['start'], rest); steps.append(s)
            if done and not left: s['end'] = w['decision']['since']
        steps.sort(key=lambda s: ('DONE', 'LOST', 'HALTED', 'CUT', 'PAUSED', 'STILL', 'LIMIT', 'AWAY', 'NEEDS', 'NOW', 'WAIT', 'NEXT').index(s['st']))
        out.append(dict(id='s' + w['id'][:w['id'].rfind('.') + 9], title=name(w), out=(b or {}).get('headline') or first((w['last_say'] or {}).get('text')), said='WORKING' if going or away else 'DONE' if done and steps[0]['st'] != 'NEXT' else 'STOPPED', needs='', touched={w['id']: w['last']}, steps=steps, works=[w['id']], last=w['last']))
    return out

STRANGE = 5   # so many records in a row that this version cannot read are no accident
AWAY_MS = 600_000
ASKS = re.compile(r"\b(?:needs?|waits?|waiting) (?:for |on )?(?:you\b|your\b|the owner\b|an? (?:permission|approval|answer)\b|permission\b|approval\b)|\b(?:is|are|it's) (?:for you|yours|up to you)\b(?: to \w+)?|\byour (?:decision|call|yes or no|go-ahead|go or no-go)\b|\byou (?:still )?(?:have to |need to |must |can )?decide\b|\b(?:open|pending|left|up) (?:for|to|with) you\b|\b(?:for|on|to) you to (?:decide|choose|pick|approve|answer|confirm|allow)\b|\b(?:decision|choice)\b[^.;!?]*\b(?:is|are|stays?|remains?) (?:still )?(?:open|pending|yours)\b|\b(?:until|once|when|after) (?:you|the owner) (?:answers?|decides?|says?|repl(?:y|ies)|chooses?|approves?)\b|\b(?:after|with|without) your (?:answer|yes|approval|reply)\b", re.I)
def without(text, wrong):
    """The sentences before the first one that is wrong now, letter by letter as they were written. What comes after it can speak about it: "None were applied." So it goes too."""
    if not text or not any(wrong(x) for x in re.split(r'(?<=[.!?;])\s+', text)): return text
    end = 0
    for m in re.finditer(r'(?<=[^\s.]{2}[.!?])\s+(?=[^\sa-z])|$', text):   # "e.g. " ends no sentence, and neither does a point before a small letter
        if any(wrong(x) for x in re.split(r'(?<=[.!?;])\s+', text[end:m.start()])): return text[:end].rstrip()
        end = m.end()
    return text
def settled(text):
    """Sentences are a little older than the records. What they say about waiting for the owner is left out when nothing is asked any more."""
    return without(text, ASKS.search)
UNSEEN = re.compile(r"\b(?:not|no|none|nothing|never)\b[^.;]*\b(?:in|from|by|per) (?:the |these |its |any |your |latest |newest )*records\b(?=(?: (?:seen|shown|yet|now|here|so far|I see))*\W*$)|\brecords?\b[^.;]{0,24}\b(?:do|does|did) ?(?:not|n't)\b|\brecords\b[^.;]{0,24}\b(?:show|hold|name|say|contain|mention)s? (?:no|none|nothing|neither|it not)\b|\bnot (?:yet )?seen\b|\bno (?:\w+ ){1,3}(?:is |was |were |are )?seen\b", re.I)
def seen(text):
    """The small model gets a part of the records. What it calls missing in them is often there, so such a sentence says nothing about the work."""
    return without(text, UNSEEN.search)
IDLE = re.compile(r'\b(?:nothing|no one|nobody|no question)\b[^.!?]*\b(?:waits?|waiting|needs?|open)\b[^.!?]*\b(?:you|your|answer)\b', re.I)
def pressing(text):
    """The other way round: something is asked now, and the older sentence says that nothing is."""
    return ' '.join(s for s in re.split(r'(?<=[.!?])\s+', text) if not IDLE.search(s)) if text else text
NOT_IN = re.compile(r"\b(?:not (?:yet |been )*merged|unmerged|(?:is|are|still|stays?|remains?) open\b|waits? (?:to be merged|for (?:the |its |a )?merge))\b", re.I)
def merged(text, done):
    """done: the pull requests that the records show as merged. A sentence that still calls one of them open is left out."""
    return ' '.join(s for s in re.split(r'(?<=[.!?])\s+', text) if not (NOT_IN.search(s) and done & set(re.findall(r'#\d+', s)))) if text and done and NOT_IN.search(text) else text
WHO, MANY = r"(?:sub-?agents|agents|helpers|testers|auditors|checkers|reviewers|readers)\b", r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+)"
PART = re.compile(rf"\b(?:one|{MANY}) of (?:the |its |their )?{MANY} (?:[\w-]+ )?{WHO}", re.I)
COUNT = re.compile(rf"(^|[.!?:;,]\s+|\b(?:by|the|all|and|with)\s+)(?:all )?{MANY} (?=(?:[\w-]+ )?{WHO})", re.I)
def counted(text):
    """How many subagents there are is counted by the page. The small model counts wrong, and its number is soon old. How far a group is goes as a whole sentence, any other number goes alone."""
    if not text: return text
    text = ' '.join(s for s in re.split(r'(?<=[.!?])\s+', text) if not PART.search(s))
    return re.sub(r'(?:^|(?<=[.!?] ))[a-z](?=[a-z-]* )', lambda m: m[0].upper(), COUNT.sub(r'\1', text)) if COUNT.search(text) else text
SHIPPED = re.compile(r"^(?:ship|release|publish|install|merge)\b|(?<!not )(?<!n't )(?<!not yet )(?<!n't yet )(?<!never )\b(?:shipped|released|installed|published|merged)\b", re.I)
MOMENT = re.compile(r"\bin (?:a|its own|their own|(?:a )?separate) cop(?:y|ies)\b(?! of\b)|\bready to (?:be )?merged?\b|\bnot (?:yet )?(?:been )?(?:shipped|released|installed|published|merged)\b|\bnot yet confirmed\b", re.I)
def overtaken(text):
    """Finished work was "ready to merge" for a moment only. When other work of the project was shipped after it, nobody knows whether that is still so, and the sentence is left out."""
    return ' '.join(s for s in re.split(r'(?<=[.!?])\s+', text) if not MOMENT.search(s)) if text and MOMENT.search(text) else text
def up(w, now):
    """Can the session still be open? A computer that is off has no open sessions. A short break of the line changes nothing."""
    return w.get('reach', 'HERE') == 'HERE' or now - (w.get('seen') or 0) < AWAY_MS

def task_of(need, tasks, agents):
    """The task that a question belongs to: the one of the subagent that asks, or the one that the session works on."""
    w = need['work']; who = need.get('agent'); mine = mostly(tasks, w)
    return next((t for t in tasks if who and any(who in s['agents'] for s in t['steps'])), None) or next((t for t in mine if t['needs'] and not need.get('blocks')), None) or next((t for t in mine if t['said'] == 'WORKING'), None) or next((t for t in mine if t['needs']), None) or (mine or [None])[0]

def waiting(steps):
    """The step that a question stops when no step is going on: the first one after the last finished one, or else one that stands still. Never a finished one. None: everything that is known is finished."""
    ends = [i for i, s in enumerate(steps) if s['st'] in ('DONE', 'LOST')]; return next(iter(steps[ends[-1] + 1 if ends else 0:]), None) or next((s for s in reversed(steps) if s['st'] not in ('DONE', 'LOST')), None)

def said_now(note, lead, open_):
    """What goes on in the project, in words of its leading session. The notes about all sessions hold it only when they were made while the same session led. Otherwise its own notes, or its last message."""
    if note.get('now') and (not lead or note.get('lead', lead['id'] if open_ < 2 else None) == lead['id']): return note['now']
    return ((lead or {}).get('board') or {}).get('headline') or note.get('now') or last_words(lead)   # one that has no notes yet has just begun: its words say nothing about the project
def last_words(w): return first(plain_words(((w or {}).get('last_say') or {}).get('text') or '', (w or {}).get('folder')))

def small(g, note, now):
    """A project without an open session: a name in the last line of the first page. It says when agents still run there."""
    ws = [w for w in g['works'] if not w['by_program']] or g['works']
    return dict(pid=P.short_id(g['key']), works=[w['id'] for w in g['works']], name=g['name'], open=False, running=any(h['state'] in (S.RUNNING, S.WAITING) for w in g['works'] if up(w, now) for h in w['helpers'] + w['workers']), last=max(w['last'] or 0 for w in ws))

def still_put(works, p, put):
    """Is a project that the owner put away at this time still at rest? A new request, a new session, new work or an open question brings it back."""
    return not any(l['alive'] and (l['state'] in ('NOW', 'WAIT', 'STILL', 'LIMIT') or l['state'] == 'NEEDS' and l['since'] > put) for l in p['leads'].values()) \
        and not any(max(w['start'] or 0, (w['last_ask'] or {}).get('t') or 0) > put for w in works if not w['by_program']) and not any(not n['ready'] and not n['put'] for n in p['needs'])

def project(g, note, shown, name, now, looked, closed={}):
    """g: a group from App.groups(). shown: {work id: what the page gets for it}. Only works of the owner are orchestrators."""
    works = sorted([w for w in g['works'] if not w['by_program']], key=lambda w: w['start'] or 0); agents = agents_of(works, now); alive = [w for w in works if w['alive'] and up(w, now)]
    note = P.renewed(note, {h['id']: h['start'] or 0 for w in works for h in w['helpers']}); full = [dict(w, board=(shown.get(w['id']) or {}).get('board'), decision=(shown.get(w['id']) or w)['decision']) for w in works]; lead = P.leading(full); tasks = from_note(note, full, agents) if note else from_boards(full, agents, lambda w: (shown.get(w['id']) or {}).get('name') or name(w))
    if note:   # an open session that the notes do not know yet, or that works on something of which they do not speak: a line with the words that the owner wrote to it. One that asks something has its question there
        known = (note.get('tip') or [0, []])[1]; tasks += from_boards([w for w in full if w['alive'] and w['last_ask'] and w['decision']['state'] != S.NEEDS_YOU and (w['id'] not in known or w['decision']['state'] in S.ACTIVE) and not any(w['id'] in t['works'] for t in tasks)], agents, lambda w: kin.job(w) or name(w))
    needs = []; asked = [(w, x, task_of(x, tasks, agents), x.get('first') or x['since']) for w in works for v in [shown.get(w['id'])] if v for x in v['needs'] + v['ready']]
    # The owner said that these are done. A task opens again when the owner asks for more of it, or when it asks something new.
    shut = {t['id']: closed[t['id']] for t in tasks if closed.get(t['id'], 0) > max([t.pop('asked', 0)] + [since for _, x, of, since in asked if of is t and x['kind'] != 'READY'])}
    for t in tasks:   # its subagents work, and no step names them
        run = [i for i in t.get('others', []) if agents[i]['st'] in GOING]
        if run and t['id'] not in shut and not any(s['st'] in GOING for s in t['steps']): t['others'] = [i for i in t['others'] if i not in run]; t['steps'].insert(next((i for i, s in enumerate(t['steps']) if s['st'] == 'NEXT'), len(t['steps'])), step('Still at work', '', 'NOW', run, agents, True, agents[run[0]]['lead']))
    for w, x, t, since in asked:
        put = x['put'] = bool(x.get('put')) or bool(t) and since < shut.get(t['id'], 0); needs.append(dict(id=x['id'], work=w['id'], task=t and t['id'], who=x.get('agent') or None, urgent=bool(x.get('blocks')), ready=x['kind'] == 'READY', kind=x['kind'], title=x['title'], since=since, put=put))   # put: the owner put it away, by itself or together with its task
        if t and x.get('blocks') and not any(s['st'] == 'NEEDS' for s in t['steps']):   # the question stands at the step that it stops
            going = [s for s in t['steps'] if s['st'] in GOING + ('STILL',)]; s = next((s for s in going if x.get('agent') in s['agents']), None) or next((s for s in going if not x.get('agent') and not any(agents[i]['st'] in GOING for i in s['agents'])), None) or (going or [None])[-1] or (None if put else waiting(t['steps']))
            if put: s and s.update(st='WAIT', end=None); continue   # its session still waits, but nothing calls for the owner
            if not s: s = step('Your part' if x['kind'] == 'DO' else 'Your answer', '', 'NEEDS', [], agents, True, w['id'], x['since']); t['steps'].append(s)
            s.update(st='NEEDS', end=None)
    for w in alive:   # a lead that works in its own conversation works on something: on the task that it touched last, when the notes are a few minutes behind
        if (shown.get(w['id']) or w)['decision']['state'] not in (S.WORKING, S.WORKING_IN_BACKGROUND) or any(s['st'] in GOING + ('NEEDS',) for t in tasks if w['id'] in t['works'] for s in t['steps']): continue
        if any(a['lead'] == w['id'] and a['st'] in GOING and not any(a['id'] in s['agents'] for t in tasks for s in t['steps']) for a in agents.values()): continue   # its subagents work, and it is not known yet for which task
        t = max((t for t in tasks if w['id'] in t['works'] and t['id'] not in shut), key=lambda t: t['touched'].get(w['id'], 0), default=None); s = t and (next((s for s in reversed(t['steps']) if s['st'] in ('PAUSED', 'HALTED', 'CUT')), None) or next((s for s in t['steps'] if s['st'] == 'NEXT'), None))
        if s: s.update(st='NOW', end=None)
        elif t: t['steps'].append(step('Still at work', '', 'NOW', [], agents, True, w['id'], w['last']))
    halted = set()   # the tasks on which a session worked last before the owner stopped it. Notes that were made after the stop only say that nobody works there
    for w in works:
        d = (shown.get(w['id']) or w)['decision']; mine = [t for t in tasks if w['id'] in t['works']]
        if d['state'] != S.YOU_STOPPED or not mine or any(s['st'] == 'HALTED' for t in mine for s in t['steps']): continue
        t = max(mine, key=lambda t: (t['touched'].get(w['id'], 0), t['said'] != 'DONE'))
        if t['said'] == 'DONE' or t['id'] in shut: continue
        halted.add(t['id']); s = next((s for s in reversed(t['steps']) if s['st'] == 'PAUSED'), None)
        if s: s.update(st='HALTED', end=d['since'])
    of = {w['id']: w for w in works}; say = {w['id']: (shown.get(w['id']) or w)['decision']['state'] for w in works}
    for t in tasks:   # the first session of a folder was replaced by a newer one, which went on with the same order. Nobody will work on what the old one left
        if t['said'] != 'DONE' and t['works'] and all(of[i].get('replaced_by') for i in t['works']) and not any(n['task'] == t['id'] for n in needs): t.update(said='DONE', out='A newer session took over this work.')
    for t in tasks:
        sts = [s['st'] for s in t['steps']]; asks = any(n['task'] == t['id'] and not n['ready'] and not n['put'] for n in needs)   # the same order as for the tile of a project, see stateOf in state.js: one state, one word
        t['state'] = 'NEEDS' if 'NEEDS' in sts else 'LIMIT' if 'LIMIT' in sts else 'WORKING' if 'NOW' in sts else 'HALTED' if t['id'] in halted or 'HALTED' in sts and t['said'] != 'DONE' and any(say[i] == S.YOU_STOPPED for i in t['works']) else 'ASKS' if asks else 'WAITING' if 'WAIT' in sts else 'STILL' if 'STILL' in sts else 'AWAY' if 'AWAY' in sts else 'DONE' if t['said'] == 'DONE' or sts and all(x in ('DONE', 'LOST') for x in sts) else 'WAITING' if t['said'] == 'WAITING' and any(say[i] in S.ACTIVE for i in t['works']) else 'PAUSED'   # nothing goes on by itself in a session that rests
        if t['id'] in shut:
            t['state'], t['closed'] = 'DONE', shut[t['id']]
            for s in t['steps']: s['st'] = 'WAIT' if s['st'] == 'NEEDS' else s['st']   # the owner put the question away, so nothing calls for them. Its session still waits
        t['agents'] = [i for s in t['steps'] for i in s['agents']] + t.setdefault('others', [])
        theirs = any(a['lead'] in t['works'] for a in agents.values())   # the session did a step itself: known only when its sessions never had a subagent
        for s in t['steps']: s['itself'] = not s['agents'] and s['st'] != 'NEXT' and bool(t['works']) and not theirs
        for a, b in zip(t['steps'], t['steps'][1:]): b['beside'] = beside(a, b, now)
    shipped = max((t['last'] for t in tasks if t['state'] == 'DONE' and SHIPPED.search(f"{t['title']}. {t['out']}")), default=0)
    for t in tasks:
        for x in (t, *t['steps']):
            x['out'] = counted(seen(x['out']))
            if t['last'] < shipped and 'DONE' in (t['state'], x.get('st')): x['out'] = overtaken(x['out'])
    calm = lambda task=None: bool(alive) and not any(not n['ready'] and not n['put'] and (task is None or n['task'] in (task, None)) for n in needs)
    for t in tasks:
        if calm(t['id']):
            t['out'] = settled(t['out'])
            for s in t['steps']: s['out'] = settled(s['out'])
    recent = {t['id'] for t in sorted(tasks, key=lambda t: -t['last'])[:3]}   # a project that rests for days still shows what it was about
    for t in tasks:   # rev: changes when something happened in this task, and not in another one of the project. The page reads what belongs to the task again only then
        t['rev'] = f"{max([agents[i]['last'] or 0 for i in t['agents'] if i in agents] + [w.get('own_last') or w['last'] for w in works if w['id'] in t['works'] and (t['state'] != 'DONE' or sum(w['id'] in x['works'] for x in tasks) == 1)], default=0)}:{len(t['agents'])}:{(note or {}).get('made', 0)}"
    for t in tasks: t['old'] = t['state'] == 'DONE' and now - max(t['last'], t.get('closed', 0)) > 2 * DAY and t['id'] not in recent; del t['said'], t['needs'], t['touched']
    leads = {w['id']: dict(name=(shown.get(w['id']) or {}).get('name') or name(w), folder=w['folder'], machine=w['machine'], alive=w['alive'], state='AWAY' if w['alive'] and w.get('reach', 'HERE') != 'HERE' else LEAD[d['state']], why=d['why'], start=w['start'], last=w['last'], since=d['since'], strange=w.get('strange', 0) >= STRANGE) for w in works for d in [(shown.get(w['id']) or w)['decision']]}
    places = list(dict.fromkeys((w['folder'], w['machine']) for w in sorted(works, key=lambda w: (not w['alive'], -w['last'])) if w['folder']))
    running = [a for a in agents.values() if a['st'] in GOING]
    says, then = counted(seen(said_now(note or {}, lead, len(alive)))), seen((note or {}).get('next') or '')
    if not running and not any(l['alive'] and l['state'] in NEXT_COMES for l in leads.values()): then = ''   # it tells what the agents do next. When all of them rest, nobody does it
    if any(not n['ready'] and not n['put'] for n in needs): says = pressing(says)
    if calm(): says, then = settled(says) or settled(last_words(lead)), settled(then)
    return dict(pid=P.short_id(g['key']), works=[w['id'] for w in g['works']], name=g['name'], moved=(note or {}).get('moved') or {}, about=(note or {}).get('about', ''), now=says, next=then, folder=(alive or works)[-1]['folder'] if works else None, machine=(alive or works)[-1]['machine'] if works else None,
                open=bool(alive), running=bool(running) and not alive, last=max([w['last'] for w in works], default=0), noted=bool(note), places=[dict(folder=f, machine=m) for f, m in places[:12]], leads=leads, agents=agents, tasks=tasks, needs=needs, loose=[])
