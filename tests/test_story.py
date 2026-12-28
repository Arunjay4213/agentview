#!/usr/bin/env python3
"""The invented story of the demo, played in many orders of answers: at no moment two statements of the page contradict each other.

The real story runs (Story.play), only its clock is a quick one. After every change the whole picture is read, as the page gets it."""
import json, os, random, re, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import view
from agentview.demo import DemoApp
bad = {}; real, wait = time.time, time.sleep
def want(name, ok, got=''):
    if not ok:   # the same thing at the next moment is not said again
        play, second, rest = re.match(r'(.*?), (?:second (\d+)[,:] )?(.*)', name).groups(); bad.setdefault((play, rest, str(got)[:300]), []).append(second or '-')

VOUCHER, NAMES, LEVEL = 'How long should a gift voucher be valid?', 'Should the German shop get its English tea names back?', 'May it put level 7 on the test page?'
ASKS = re.compile(view.ASKS.pattern + r'|\byou have to choose\b|^It asks\b|\bIt asks to\b|\bIt needs to know\b', re.I)
GOES_ON = re.compile(r'\b(?:is|are) being\b|\bis looking\b|\btries\b|\bis checking\b|\bchecks it\b|\brounds are running\b', re.I)
OLD_NAMES = re.compile(r'\bhelpers?\b|\borchestrator|\bpieces? of work\b|\bthis work\b|\u2014', re.I)
LANGUAGES = 'Spanish', 'French', 'German', 'Dutch'

class Play:
    """script: [(second, what, how)], in the order in which a person would do it."""
    def __init__(self, name, script, seconds=128):
        self.name, self.script, self.did, self.n = name, sorted(script, key=lambda x: x[0]), {}, 0; self.at = 0; self.end = seconds
        with tempfile.TemporaryDirectory(prefix='agentview-test-') as d:
            time.time = lambda: real() + self.at; time.sleep = self.step
            try: self.a = DemoApp(d); self.a.pages = 1; self.a.tick(); self.look(); self.a.story.play(self.a)
            finally: time.time, time.sleep = real, wait
        for _, what, how in script: want(f'{name}, {what}', what in self.did, 'it could not be done')
    def step(self, _):
        self.at += .5
        while self.script and self.script[0][0] <= self.at and self.act(*self.script[0][1:]): self.script.pop(0)
        if self.a.wake.is_set(): self.a.wake.clear(); self.a.tick(); self.look()
        if self.at > self.end: self.a.tick(); self.look(); self.last(); self.a.stopping = True
    def act(self, what, how):
        a = self.a; self.n += 1; id = f'x{self.n}'; needs = {x['title']: x for w in a.build()['works'] for x in w['needs']}
        if what == 'done':
            p, t = next((p, t) for p in a.build()['projects'] for t in p['tasks'] if t['works'] == [how]); a.close_task(p['pid'], t['id'], True)
        elif what == 'stop':
            if not next(w for w in a.build()['works'] if w['id'] == how)['send']['stop']['can']: return False
            a.stop_turn(dict(id=id, work=how))
        elif what == 'write': a.send(dict(id=id, work=how, kind='MESSAGE', text='How is it going?'))
        elif what == 'new': a.start(dict(id=id, folder=a.story.folder('ride-diary'), text=how))
        else:
            if what not in needs: return False   # it is asked later
            x = needs[what]; b = dict(id=id, work=x['work'], n=x['n'])
            if what == VOUCHER: options = [o['label'] for o in x['options']]; b.update(kind='OPTION', answers=[dict(options=[options.index(how) + 1], text=None)]) if how in options else b.update(kind='TEXT', answers=[dict(options=[], text=how)])
            elif what == LEVEL: b.update(kind='PERMISSION', allow=how)
            else: b.update(kind='MESSAGE', text=f'About "{what}": {how}')
            a.send(b)
        self.did.setdefault(what, []).append((how, a.home.now())); return True

    def last(self):
        """At the end every answer had its effect."""
        how = self.did.get(VOUCHER, [('', 0)])[0][0]; label = next((l for l in ('1 year', '3 years', 'No end') if how.lower().strip('. ') == l.lower()), None)
        got = self.a.prepared('What happened last night? Is it really proven?', set(self.a.story.sessions))['answer']; want(f'{self.name}, both parts of a question are answered', 'nobody has tried it' in got and got.count(': ') > 2 and (self.a.story.l['stage'] not in ('ENGLISH_NAMES', 'GERMAN_NAMES') or 'got translated tea names' not in got) and not re.search(r'(?:^|\. )(?!Kettle & Leaf: |Ride Diary: |Snail Mail: )', got), got)
        if 'vouchers' not in self.a.story.halted: want(f'{self.name}, the answer is built in at the end', self.a.story.valid == label, (how, self.a.story.valid))

    # -- what the page says at this moment ------------------------------------
    def look(self):
        d = self.a.build(); story = self.a.story; at = f'{self.name}, second {self.at:.0f}'; works = {w['id']: w for w in d['works']}; open_ = {x['title'] for w in d['works'] for x in w['needs']}
        want(f'{at}: every record is understood', not d['unread'])
        for p in d['projects']:
            words = [p['now'], p['next']] + [x for t in p['tasks'] for x in [t['title'], t['out'], *[s['out'] for s in t['steps']], *([t['code']['about'], *t['code']['says']] if t['code'] else [])]] + [a['name'] for a in p['agents'].values()]
            for x in words: want(f'{at}: old names', not OLD_NAMES.search(x or ''), x)
            want(f'{at}: the sentence of {p["name"]} is the one of a task', p['now'] in [t['out'] for t in p['tasks']] or any(k.startswith('new-') for k in p['leads']), p['now'])
            for t in p['tasks']: self.task(f'{at}, {t["title"]}', p, t, works[t['works'][0]], open_)
        for w in d['works']:   # the cards and the turning points
            for x in re.findall(r'"(?:title|why|leads_to|recommends|if_nothing|headline|did|now|asked)": "(.*?)"[,}]', json.dumps([w['needs'], w['moments']], ensure_ascii=False)): want(f'{at}: old names', not OLD_NAMES.search(x), x)
        for x in d['settled']: want(f'{at}: who answered', x['settled']['how'] != 'It was answered in its window.', x['settled'])
        for w in d['works']:
            for m in w['moments']: want(f'{at}: a warning that was settled', not (m['kind'] == 'BROKE_RULE' and story.l['stage'] in ('ENGLISH_NAMES', 'GERMAN_NAMES')), m['headline'])
    def task(self, at, p, t, w, open_):
        sid = w['id']; sts = [s['st'] for s in t['steps']]; lead = p['leads'][sid]['state']; stopped = sid in self.a.story.halted; mine = [t['out']] + [s['out'] for s in t['steps']]; asked = [x for x in w['needs'] if x.get('blocks')]
        want(f'{at}: no invented step', not any(s['title'] in ('Still at work', 'Your answer', 'Your part') for s in t['steps']), [s['title'] for s in t['steps']])
        if not t.get('closed'): want(f'{at}: finished means that every step is', (t['state'] == 'DONE') == (bool(sts) and all(x == 'DONE' for x in sts)), (t['state'], sts))
        if t['state'] == 'DONE' and not t.get('closed'): want(f'{at}: a finished task does not go on', not any(GOES_ON.search(x) for x in mine) and lead in ('REST', 'CLOSED'), (lead, mine))
        for s in t['steps']:
            if s['st'] == 'DONE': want(f'{at}: a finished step, {s["title"]}', s['out'] and not GOES_ON.search(s['out']) and not ASKS.search(s['out']), s['out'])
            if s['st'] == 'NEXT': want(f'{at}: a step that has not begun, {s["title"]}', not s['out'], s['out'])
            for i in s['agents']: who = p['agents'][i]['name']; want(f'{at}: whose step it is', s['title'] in who or who == 'Check the meters' and s['title'] == 'Climbed meters', (s['title'], who))
        want(f'{at}: it says that it asks as long as it asks', bool(asked) == any(ASKS.search(x) for x in mine), ([x['title'] for x in asked], mine))
        if asked: want(f'{at}: its state', t.get('closed') or t['state'] == 'NEEDS', t['state'])
        if stopped: want(f'{at}: stopped', any('You stopped it' in x for x in mine) and not any(GOES_ON.search(x) for x in mine) and lead in ('HALTED', 'REST') and 'NOW' not in sts, (lead, sts, mine))
        else: want(f'{at}: not stopped', not any('You stopped' in x for x in mine), mine)
        if sid == 'languages': self.languages(at, t, mine)
        if sid == 'vouchers': self.vouchers(at, p, t, mine)
        if sid == 'level-7' and LEVEL in self.did and not asked and (how := self.did[LEVEL][0][0]) is not None and not t.get('closed'): want(f'{at}: after a no it is not finished', how or t['state'] != 'DONE' and any(x['title'] == 'Test page' and x['st'] == 'PAUSED' for x in t['steps']), (t['state'], sts))
        if sid == 'level-7' and LEVEL in self.did and not asked and (how := self.did[LEVEL][0][0]) is not None and t['state'] == 'DONE': want(f'{at}: the test page', any(re.search(r'\bon the test page', x) and 'not' not in x for x in mine) == how, mine)
        if sid.startswith('new-'): want(f'{at}: a new session has the name of its request', p['leads'][sid]['name'] == t['title'] and t['title'] in self.did['new'][0][0], (p['leads'][sid]['name'], t['title']))
    def languages(self, at, t, mine):
        done = [s['title'] for s in t['steps'] if s['title'] in LANGUAGES and s['st'] == 'DONE']; head = t['out']
        said = 4 if re.search(r'All four languages are translated and checked', head) else {'two': 2, 'three': 3}[m[1]] if (m := re.search(r'(two|three) are checked', head)) else 2 if 'Spanish and French are complete' in head else None
        if 'You stopped' not in head: want(f'{at}: how many languages are checked', said == len(done), (head, done))
        how = self.did.get(NAMES, [(None, 0)])[0][0]; stage = self.a.story.l['stage']
        if stage == 'ENGLISH_NAMES': want(f'{at}: the names', how == 'Yes, English names' and 'English tea names everywhere' in head and not any('not in English' in x or 'own names' in x for x in mine), mine)
        if stage == 'GERMAN_NAMES': want(f'{at}: the names', how.startswith('No') and 'as you decided' in head and not any('not in English' in x for x in mine), mine)
    def vouchers(self, at, p, t, mine):
        how, when = self.did.get(VOUCHER, [(None, 0)])[0]; label = next((l for l in ('1 year', '3 years', 'No end') if how and how.lower().strip('. ') == l.lower()), None); ends = [m for x in mine for m in re.findall(r'valid for (\d years?)', x)] + ['No end' for x in mine if re.search(r'are without an end date', x)]
        want(f'{at}: how long', set(ends) <= {label}, (how, mine)); built = self.a.story.valid; want(f'{at}: the sentence about the code is renewed with it', set(re.findall(r'valid for (\d years?)|(no end date)', t['code']['about'])) == ({(built, '')} if built and built != 'No end' else {('', 'no end date')} if built else set()), (built, t['code']['about'])) if t['code'] else None
        read = lambda: self.a.code(dict(pid=p['pid'], task=t['id'])); d = read(); d = read()
        for _ in range(200):   # the files are read beside the page, which asks again as soon as they are there. Not d['renewing']: that also stands for a renewal that is only due some seconds later
            if not self.a.codes.renewing: break
            wait(.01); d = read()
        d = read(); text = {f['name']: f['after'] for f in d['files']}; says = d['about'] + ' '.join(m['say'] for m in d['main'])
        code = re.findall(r'end: yearsFromNow\((\d)\)', text.get('src/vouchers/create.js', '')); told = re.findall(r'(\d) years?\b', says)
        want(f'{at}: the code and what is said about it', built == (None if not built else label) and set(code) == set(told) == ({built[0]} if built and built != 'No end' else set()), (built, code, told))
        if t['state'] == 'DONE' and not t.get('closed'):
            want(f'{at}: finished with the answer', label and ends and built == label, (how, ends)); mail = open(f"{self.a.story.folder('kettle-and-leaf')}/mails/voucher.html").read(); want(f'{at}: the mail', ('Valid until' in mail) == (label != 'No end'), mail)
            if label != 'No end': want(f'{at}: the first piece is the newest change', [m['say'] for m in d['main']][0].startswith('Gives each voucher an end date') and max(l['t'] for l in self.edits('vouchers')) >= when, d['main'])
        if how and not label and 'answered' not in self.did: want(f'{at}: own words are not called built', not built and t['state'] != 'DONE', t['state'])
    def edits(self, sid): return [e for e in self.a.store.events(sid, kinds=('CALL',)) if 'add' in e]

E_, G, OWN = 'Yes, English names', 'No, keep the German ones', 'Please ask my sister'
PLAYS = {
    'nothing is answered': [],
    'as advised': [(8, VOUCHER, '3 years'), (52, LEVEL, True), (112, NAMES, E_)],
    'late': [(118, VOUCHER, '1 year'), (112, LEVEL, False), (114, NAMES, G), (121, 'new', 'Write a small manual')],
    'the other answers': [(50, VOUCHER, 'No end'), (50, LEVEL, False), (110, NAMES, G)],
    'own words': [(20, VOUCHER, 'Two weeks'), (109, NAMES, OWN), (115, 'write', 'languages')],
    'an option typed as own words': [(60, VOUCHER, '3 Years.'), (100, LEVEL, True)],
    'messages between': [(3, 'write', 'vouchers-not'), (30, 'write', 'level-7'), (70, 'write', 'languages'), (72, 'write', 'old-rides'), (80, VOUCHER, '3 years'), (84, 'write', 'vouchers'), (112, NAMES, E_)][1:],
    'stopped before the question': [(20, 'stop', 'level-7'), (22, 'stop', 'old-rides'), (40, 'write', 'level-7'), (110, NAMES, E_)],
    'stopped early': [(2, 'stop', 'saved-games'), (4, VOUCHER, '3 years'), (7, 'stop', 'vouchers')],
    'marked done': [(5, 'done', 'languages'), (6, 'done', 'level-7'), (10, VOUCHER, '1 year'), (12, 'done', 'old-rides'), (40, 'done', 'climb')],
    'a new session': [(5, 'new', 'Write a small manual'), (30, 'write', 'new-1')]}
if len(sys.argv) > 1: PLAYS = {k: v for k, v in PLAYS.items() if sys.argv[1] in k}
rnd = random.Random(17)   # and some orders that nobody thought of
if len(sys.argv) < 2:
    for i in range(3): PLAYS[f'by chance {i + 1}'] = [(rnd.randint(3, 120), VOUCHER, rnd.choice(['1 year', '3 years', 'No end', 'Two weeks'])), (rnd.randint(50, 122), LEVEL, rnd.random() < .5), (rnd.randint(108, 122), NAMES, rnd.choice([E_, G, OWN])), (rnd.randint(3, 100), 'write', rnd.choice(['languages', 'old-rides', 'climb']))]
for k, script in PLAYS.items(): Play(k, script)
if bad: print('\n'.join(f'{play}, second {at[0]} to {at[-1]}, {rest}: {got}' for (play, rest, got), at in list(bad.items())[:60])); print(f'story: {len(bad)} wrong'); sys.exit(1)
print(f'story: all right, {len(PLAYS)} orders')
