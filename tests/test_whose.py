#!/usr/bin/env python3
"""Whose question is it? Sessions that ask, sessions that only report a question, and an answer that must not reach the wrong one. No model is asked: its answers are given."""
import json, os, re, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from invented import MIN, NOW, Session, live
from agentview import deliver as D, manage as M, remote as L, state as S
from agentview.app import App
from agentview.mind import NEED_RULES
from agentview.sources import Home
from agentview.store import Store
from agentview.thinker import Thinker, answers, need_key
bad = []
BIN = tempfile.mkdtemp(); open(BIN + '/claude', 'w').write('#!/bin/sh\nexit 1\n'); os.chmod(BIN + '/claude', 0o755); os.environ['PATH'] = BIN + os.pathsep + os.environ['PATH']   # an invented one, so that the test also runs where Claude Code is not installed
def want(what, got, right=True):
    if got != right: bad.append(what); print('WRONG', what, str(got)[:400], 'should be', right)
class NoModel: calls = tokens = failures = asked = 0; state = 'on'; parallel = 2; dir = ''
def item(kind, title, standing='STOPS_HERE', session='', **k): return dict(dict(kind=kind, standing=standing, session=session, title=title, why='', open=[], decisions=[], options=[], recommends='', if_nothing='', copy='', src=[]), **k)
LONG = 'The recipe is measured: 20% less flour, the same taste after 300 loaves.\n\nThe full run needs about 9 oven hours. Three ways:\n1. Start the full run now.\n2. First one more short run with 6 trays.\n3. Stop here and write it up.\nI recommend 1. Which one do you want?'
REPORT = 'Update 3 is installed.\n\nLOOM waits for your answer: should it start the full baking now?'

class World:
    """Some sessions, each with what the owner (O) and the agent (A) said, as (who, minutes from now, words)."""
    def __init__(self, **sessions):
        self.tmp = tempfile.TemporaryDirectory(); d = self.tmp.name; self.root, self.s = d + '/claude', {}
        for n, turns in sessions.items():
            f = d + '/projects' + ('' if n == 'lead' else '/' + n); os.makedirs(f + '/.git' if n != 'lead' else f, exist_ok=True); s = self.s[n] = Session(self.root, f)
            for who, t, text in turns: (s.ask if who == 'O' else s.say)(NOW + t * MIN, text)
            live(self.root, s, 'idle', n)
        self.store = Store(); self.store.set('small model', 'on'); self.store.set('looked', NOW - 9000 * MIN); self.app = App(Home(self.root, store=self.store), self.store, '', opener=False); self.tick()
        while self.app.home.unread: self.app.tick()
        self.th = Thinker(self.store, NoModel()); self.th.works = self.app.works; self.app.thinker = self.th; self.th.consider = lambda works, page_open: setattr(self.th, 'works', works)
    def tick(self): self.app.tick(); return self
    def w(self, n): return self.app.find(self.s[n].id)
    def id(self, n): return self.s[n].id
    def note(self, n, *items, **k): self.store.set_need(self.id(n), need_key(self.w(n)), dict(dict(needs=list(items), rules=NEED_RULES, beside=[], made=NOW, later=0), **k)); return self
    def page(self): d = self.app.build(); return {n: next(w for w in d['works'] if w['id'] == s.id) for n, s in self.s.items()}
    def asks(self): return {n: [x['title'] for x in w['needs']] for n, w in self.page().items()}
    def first(self, n): return round((self.page()[n]['needs'][0]['first'] - NOW) / MIN)
    def dialog(self, n, t, question): s = self.s[n]; s.tool(NOW + t * MIN, None, 'AskUserQuestion', questions=[dict(question=question, header='Run', multiSelect=False, options=[dict(label='Now', description=''), dict(label='Later', description='')])]); live(self.root, s, 'waiting', n, waitingFor='input'); return self.tick()
def pair(report=REPORT, t=-30, ask=LONG, **more): return World(loom=[('O', -300, 'Measure the recipe.'), ('A', -299, ask)], lead=[('O', -400, 'Install the update.'), ('A', t, report)], **more)

# 1 two sessions ask the same words by chance
class Says:
    state = 'on'
    calls = tokens = failures = asked = 0; parallel = 2; dir = ''
    def __init__(self, *items): self.items = items
    def __call__(self, system, prompt, schema, timeout=90): self.prompt = prompt; return dict(needs=[dict(dict(words=x['title'], same_question='', settled_by=''), **x) for x in self.items])
Q = 'May I delete the old logs on studio?'; w = World(backup=[('O', -100, 'Clean up the backup.'), ('A', -60, 'The disk is full. ' + Q)], crawler=[('O', -90, 'Why does it stop?'), ('A', -50, 'The disk is full. ' + Q)])
w.note('backup', item('ANSWER', Q)); w.th.model = Says(dict(item('ANSWER', Q), same_question='q1', settled_by='')); w.th.think('NEED', w.w('crawler'), NOW); want('the same words in two sessions are two questions', w.asks(), dict(backup=[Q], crawler=[Q]))

w.note('crawler').th.model = Says(item('ANSWER', Q, 'WAITS_ELSEWHERE', same_question='q1')); w.th.think('NEED', w.w('crawler'), NOW); want('also when the model takes one for a report of the other', w.asks()['crawler'], [Q])
w.th.model = Says(item('ANSWER', 'May the crawler delete them?', words=Q), item('ANSWER', 'May the backup delete them?', 'WAITS_ELSEWHERE', words=Q, same_question='q1'), item('ANSWER', 'And who?', words=Q, same_question='q1')); w.th.think('NEED', w.w('crawler'), NOW); want('the same words are not two questions of one session', w.asks()['crawler'], ['May the crawler delete them?'])

# 2 the report comes first, then the question
w = pair(t=-310); w.note('lead', item('ANSWER', 'Start the full baking of LOOM?')); w.th.model = Says(dict(item('ANSWER', 'Start the full run?'), same_question='q1', settled_by='')); w.th.think('NEED', w.w('loom'), NOW); want('the session that asks keeps its question', w.asks()['loom'], ['Start the full run?'])
w.th.model = Says(dict(item('ANSWER', 'Start LOOM?', 'WAITS_ELSEWHERE'), same_question='q1', settled_by='')); w.th.think('NEED', w.w('lead'), NOW); want('the report knows a question that came after it', (w.asks()['lead'], 'Start the full run?' in w.th.model.prompt), ([], True))

# a question needs words of the agent. The small model once made one up: the report of another question was read as "tell it whether to go on"
read = lambda text, *items, of='LOOM': (w := World(loom=[('O', -300, 'Measure.'), ('A', -299, LONG)], lead=[('O', -400, 'Install it.'), ('A', -399, 'The first part is installed.'), ('O', -30, 'Go on, and tell me what is open.'), ('A', -29, text)]), w.note('loom', item('ANSWER', 'Start the full run?')), setattr(w.th, 'model', Says(*items)), w.th.think('NEED', w.w('lead'), NOW), w.tick()) and (w, w.asks()['lead'])
own = item('ANSWER', 'Go on after the first part?', words=''); told = 'The LOOM orchestrator finished its measurement and stopped with a question for you.'
want('nobody asked that', read(told, own)[1], []); want('nor when the words are those of the owner', read(told, dict(own, words='Go on, and tell me what is open.'))[1], []); want('what the agent did ask stays', read('Installed. I need your yes before I switch it on.', dict(own, words='I need your **yes** before I switch it on'))[1], ['Go on after the first part?'])
want('also when the model does not find the words of the question at the end', read('Installed. Shall I switch it on?', own)[1], ['Go on after the first part?'])
want('a report that names the project is one, whatever the model says waits for it', read(told, item('ANSWER', 'Start it?', same_question='q1', words='stopped with a question for you'))[1], []); want('few words count only as they stand there', read('Which of the logos do you want, the round one or the square one? Say it when you know.', item('ANSWER', 'Start it?', same_question='q1', words='Which one do you want?'), item('ANSWER', 'Which logo?', words='Which of the logos do you want'))[1], ['Which logo?']); want('and one that has its words only from the other session', read('The $25 run is open.', item('ANSWER', 'Start it?', same_question='q1', words='Which one do you want?'))[1], [])
w, _ = read('Installed.', item('ANSWER', 'Start LOOM?', 'WAITS_ELSEWHERE', same_question='q1', words='Which one do you want?')); w.w('loom')['alive'] = False; want('what this session never spoke of does not come to it when the other one is closed', w.asks()['lead'], [])
w, got = read('The course about LOOM is ready. Should I publish it?', item('ANSWER', 'Publish the course?', 'WAITS_ELSEWHERE', session='w1', words='Should I publish it?')); want('a question of its own that only names the project of the other one', got, ['Publish the course?'])
told_ = lambda w, n: [y['name'] for y in (w.page()[n]['needs'][0].get('doubt') or {}).get('of', [])]; name = lambda w, n: w.page()[n]['name']   # as everywhere in the view
def doubtful(what, text, *items, title='Start it?'):
    """The card stays, and says which other session perhaps asks this."""
    w, got = read(text, *items); want(what, (got, told_(w, 'lead'), told_(w, 'loom')), ([title], ['loom'], [])); return w
doubtful('a report that names nobody, whatever the model says', 'Open decision for you: the $25 run. Say 1, 2 or 3.', item('ANSWER', 'Start it?', 'WAITS_ELSEWHERE', same_question='q1', words='Open decision for you: the $25 run'))
w = doubtful('also when the model takes it for its own', 'Open decision for you: the $25 run. Say 1, 2 or 3.', item('ANSWER', 'Start it?', same_question='q1', words='Say 1, 2 or 3')); x = w.page()['lead']['needs'][0]; want('the sentence says where the answer goes, and the answer goes there', (x['doubt']['here'], x['doubt']['of'][0]['work'], w.app.not_asked(w.id('lead'), 'Start it?', x['n'])), (name(w, 'lead'), w.id('loom'), None))
w.w('loom')['alive'] = False; want('also when the other one is closed', told_(w, 'lead'), ['loom'])
OWN = 'The rye bread is measured. I used the bread list of LOOM for it. Should I start the full baking run now?'
for how, k in (('for its own', {}), ('for a report', dict(standing='WAITS_ELSEWHERE')), ('for a report, without the other question', dict(standing='WAITS_ELSEWHERE', session='w1', same_question=''))): doubtful(f'a question of its own after a sentence that names the project, when the model takes it {how}', OWN, dict(item('ANSWER', 'Start it?', words='Should I start the full baking run now?', same_question='q1'), **k))
doubtful('the question at the end has other words than the model quotes', 'I used the bread list of LOOM. Two ways: all at once, or in parts. Which one do you want?', item('ANSWER', 'Start it?', 'WAITS_ELSEWHERE', same_question='q1', words='Two ways: all at once, or in parts'))

# 3 when an answer box may stand at the report
w = pair(); w.app.pages = 1; w.tick(); x = w.page(); want('before it is read the card has its place for an answer, and says whose question it perhaps is', ([y['title'] for y in x['lead']['needs']], told_(w, 'lead'), told_(w, 'loom')), (['LOOM waits for your answer: should it start the full baking now?'], ['loom'], []))
w.note('loom', item('ANSWER', 'Start?')).note('lead', item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', w.id('loom'))); want('then it goes, and nothing is told about it', (w.asks()['lead'], w.store.get('settled') or []), ([], []))
w = pair(); w.note('lead', item('ANSWER', 'Start?'), rules=NEED_RULES - 1); want('a note with old rules is no certainty', told_(w, 'lead'), ['loom'])
class Pair(World):
    """Two sessions of one project."""
    def __init__(self, names, *turns): super().__init__(); f = self.tmp.name + '/projects/net'; os.makedirs(f + '/.git'); [self.add(n, f, t) for n, t in zip(names, turns)]; self.tick()
    def add(self, n, f, turns): s = self.s[n] = Session(self.root, f); [(s.ask if who == 'O' else s.say)(NOW + t * MIN, text) for who, t, text in turns]; live(self.root, s, 'idle', n)
report = 'The course is written.\n\nThe session that measures the recipe waits for you: should it start the full baking run now, or first the short one with 6 trays?'
w = Pair(['new recipe', 'course'], [('O', -300, 'Measure.'), ('A', -299, LONG)], [('O', -400, 'Write the course.'), ('A', -30, report)]); want('two sessions of one project: the card says so before it is read', told_(w, 'course'), ['new recipe']); w.note('new recipe', item('ANSWER', 'Start?')).th.model = Says(item('ANSWER', 'Start it?', same_question='q1', words='should it start the full baking run now')); w.th.think('NEED', w.w('course'), NOW); w.tick(); want('and after it', told_(w, 'course'), ['new recipe'])
w = Pair(['new recipe', 'course'], [('O', -300, 'Measure.'), ('A', -299, LONG)], [('O', -400, 'Write the course.'), ('A', -30, 'Written. The new recipe waits for you: should it start?')]); w.note('new recipe', item('ANSWER', 'Start?')).th.model = Says(item('ANSWER', 'Start it?', same_question='q1', words='should it start?')); w.th.think('NEED', w.w('course'), NOW); w.tick(); want('the name of the session is as good as the name of a project', w.asks()['course'], [])

P = 'Should I publish it on your website, or keep it private?'; want('of two items with the same words the one stays that they tell about', read('The course about LOOM is ready. ' + P, *(item('ANSWER', t, 'WAITS_ELSEWHERE', session='w1', words=P) for t in ('How does the recipe go on?', 'Publish the course on your website, or keep it private?')))[1], ['Publish the course on your website, or keep it private?'])

w = World(shop=[('O', -100, 'Give the page a header.'), ('A', -60, 'The header is dark blue. Should I commit and push it?')], parser=[('O', -90, 'Repair the date parser.'), ('A', -30, 'The date parser is fixed. Should I commit and push it?')]); w.note('shop', item('ANSWER', 'Commit and push the page header?')); own_ = item('ANSWER', 'Commit and push the date parser?', words='Should I commit and push it?')
w.th.model = Says(own_, item('ANSWER', 'Commit and push the page header?', words='Should I commit and push it?')); w.th.think('NEED', w.w('parser'), NOW); w.tick(); want('the question of the other session is not written down here with the words of this one', w.asks(), dict(shop=['Commit and push the page header?'], parser=['Commit and push the date parser?']))
w.th.model = Says(own_, item('ANSWER', 'Another session waits for an answer about its header', 'WAITS_ELSEWHERE', words='The header is dark blue. Should I commit and push it?')); w.th.think('NEED', w.w('parser'), NOW); w.tick(); want('nor with the words of the other one', w.asks()['parser'], ['Commit and push the date parser?'])
w.th.model = Says(own_, item('ANSWER', 'Commit and push the tests of the date parser?', words='Should I commit and push it?')); w.th.think('NEED', w.w('parser'), NOW); w.tick(); want('two questions of its own stay two', len(w.asks()['parser']), 2)

SAYS = 'The recipe is measured. Three ways: full run, 6 trays, stop. Say 1, 2 or 3 and I go on.'; BOTH = 'The update is ready.\n\nLOOM wants to know which oven run you want: full run now, 6 trays first, or stop.\n\nWhich laptop should get the update first?'
w = pair(BOTH, ask=SAYS); w.th.model = Says(item('ANSWER', 'Which oven run should LOOM start?', words='LOOM wants to know which oven run you want'), item('ANSWER', 'Which laptop first?', words='Which laptop should get the update first?')); w.th.think('NEED', w.w('lead'), NOW); w.tick(); each = lambda: [[y['name'] for y in (x.get('doubt') or {}).get('of', [])] for x in w.page()['lead']['needs']]
want('the reporter was read before the one that asks', each(), [['loom'], []]); w.note('loom', item('ANSWER', 'Which oven run next?')); want('and is not read again yet', each(), [['loom'], []]); w.note('lead', item('ANSWER', 'Publish the course about LOOM?'), beside=[w.id('loom')]); want('a note that knew the question of the other one is believed', each(), [[]])

# the one that is told about is the one that asks
for quote in ('Say 1, 2 or 3 and I go on.', 'LOOM wants to know which oven run you want'):
    for st in ('STOPS_HERE', 'WAITS_ELSEWHERE'): w = pair(BOTH, ask=SAYS); w.th.model = Says(item('ANSWER', 'Which oven run?', st, same_question='q1', words=quote)); w.th.think('NEED', w.w('loom'), NOW); w.tick(); want(f'the question of LOOM stays at LOOM without a doubt: {quote} {st}', (w.asks()['loom'], told_(w, 'loom')), (['Which oven run?'], []))
w.th.model = Says(item('ANSWER', 'Which laptop first?', words='Which laptop should get the update first?'), item('ANSWER', 'Which oven run for LOOM?', same_question='q1', words='LOOM wants to know which oven run you want')); w.th.think('NEED', w.w('lead'), NOW); w.tick(); want('and the reporter keeps its other question', w.asks(), dict(loom=['Which oven run?'], lead=['Which laptop first?']))
w.th.model = Says(item('ANSWER', 'Go on after the first part?', words='')); w.th.think('NEED', w.w('loom'), NOW); w.tick(); want('but nothing is made up for it', w.asks()['loom'], [])
w.note('loom', item('ANSWER', 'Which oven run?', perhaps=w.id('lead'))); want('an older doubt ends when the note of the other one points here', told_(w, 'loom'), [])
w = pair(); w.th.trouble = dict(why='no answer', until=NOW * 2); want('the same while the model is down', (len(w.asks()['lead']), told_(w, 'lead'), told_(w, 'loom')), (1, ['loom'], []))
w = World(backup=[('O', -100, 'Clean up.'), ('A', -60, Q)], crawler=[('O', -90, 'Look.'), ('A', -50, Q)], shop=[('O', -90, 'Look.'), ('A', -50, 'The header is dark blue. Do you like it?')]); want('the same words: both say so, and nobody else', [told_(w, n) for n in w.s], [['crawler'], ['backup'], []])
w = World(shop=[('O', -90, 'Paint.'), ('A', -60, 'The header has two versions. Which one do you want?')], garden=[('O', -80, 'Plan.'), ('A', -50, 'There are two fences. Which fence do you want?')]); want('words that every question has make no two questions alike', [told_(w, n) for n in w.s], [[], []])
w = World(loom=[('O', -2000, 'Measure.'), ('A', -1900, LONG)], lead=[('O', -1600, 'Install.'), ('A', -1500, 'Installed.\n\nOne thing is open: decide on the LOOM run.')]); w.app.pages = 1; w.note('lead', item('ANSWER', 'Which LOOM run?'), rules=NEED_RULES - 1); want('an old note is made again with new rules, however long its session rests', w.th.wants(w.w('lead'), NOW, True), ['NEED']); w.note('lead', item('ANSWER', 'Which LOOM run?')); want('once', w.th.wants(w.w('lead'), NOW, True), [])
w = World(loom=[('O', -300, 'Measure.')], lead=[('O', -400, 'Install.'), ('A', -12, 'Installed.\n\nLOOM wants to know: full run now, or later?')], shop=[('O', -100, 'Paint it.'), ('A', -90, 'Shall I paint the door green?')]); [w.note(n, item('ANSWER', t), beside=[w.id('shop')]) for n, t in (('lead', 'Full run now, or later?'), ('shop', 'Paint the door green?'))]; w.dialog('loom', -5, 'Which run do you want?'); w.th.works = w.app.works
want('the report is read again when the dialog opens after it, and nobody else is', [w.th.new_beside(w.w(n), w.app.note_of(w.w(n))) for n in ('lead', 'shop')], [True, False]); w.note('lead', item('ANSWER', 'Full run now, or later?', 'WAITS_ELSEWHERE', w.id('loom'))); want('then it stands in the dialog only', (w.asks()['lead'], len(w.asks()['loom'])), ([], 1))
w = pair(third=[('O', -100, 'What is open?'), ('A', -20, 'LOOM waits for you: should it start?')]); w.note('loom', item('ANSWER', 'Start the full run?')).note('lead', item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', w.id('loom'))).note('third', item('ANSWER', 'Should LOOM start the run?', 'WAITS_ELSEWHERE', w.id('lead'))); want('a report of a report', w.asks(), dict(loom=['Start the full run?'], lead=[], third=[]))

# 7 notes that name each other
w = pair(); w.note('loom', item('ANSWER', 'Start it?', 'WAITS_ELSEWHERE', w.id('lead'))).note('lead', item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', w.id('loom'))); want('rather twice than never, and each names the other', (w.asks(), told_(w, 'loom'), told_(w, 'lead')), (dict(loom=['Start it?'], lead=['Should LOOM start?']), [name(w, 'lead')], ['loom']))

# 5 what stands on the card of a result
w = pair('The course is finished. If you do not like the colour, tell me.\n\nShould LOOM start the full baking now?'); w.note('loom', item('ANSWER', 'Start?')); offer = lambda *x: (w.note('lead', item('READY', 'The course is finished'), *x), w.page()['lead']['ready'][0]['offer'])[1]
want('the question of another session is not offered', offer(item('ANSWER', 'Another colour?', 'STOPS_NOTHING'), item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', w.id('loom'))), 'Another colour?'); want('nor when it is the only one', offer(item('ANSWER', 'Should LOOM start?', 'WAITS_ELSEWHERE', w.id('loom'))), None)

w = pair('It is installed. Shall I also move the tests to studio?'); w.note('loom', item('ANSWER', 'Start?')).note('lead', item('ANSWER', 'Move the tests?', 'STOPS_NOTHING')); x = w.page()['lead']; want('an offer without a result can wait, but is not lost', ([(y['title'], y.get('blocks')) for y in x['needs']], x['ready']), ([('Move the tests?', None)], []))

# 6 since when it asks
one = lambda *turns: World(loom=[('O', -300, 'Build the course.'), *turns]).first('loom')
want('a plan is no question', one(('A', -290, 'I build the course first. Later we can decide where to publish the course.'), ('A', -4, 'Everything is ready. Should I publish the course now?')), -4)
want('an answer with a question in it is an answer', one(('A', -290, 'Should I publish the course page now?'), ('O', -200, 'Yes, publish it. Any updates on the tests?'), ('A', -4, 'Should I publish the course page now, with the new chapter?')), -4)
want('a question how things stand is none', one(('A', -290, 'Should I publish the course page now?'), ('O', -200, 'Any updates on the tests?'), ('A', -4, 'They pass. Should I publish the course page now?')), -290)
want('few words are told by the text before them', one(('A', -299, LONG), ('A', -4, 'The backup is finished.\n\n' + LONG)), -299); want('and do not make two questions one', one(('A', -299, 'The logo has two colours. Which one do you want?'), ('A', -4, LONG)), -4)
w = World(loom=[('O', -300, 'Measure it.'), ('A', -299, LONG), ('A', -4, 'The backup is finished, 12 GB.')]); w.note('loom', item('ANSWER', 'Choose how the measurement goes on')); want('an agent that was woken and does not repeat its question', w.first('loom'), -299)
w = World(loom=[('O', -300, 'Measure it.'), ('A', -299, LONG), ('A', -4, 'The backup needs you: log in to the mail service with your password.')]); w.note('loom', item('DO', 'Log in to the mail service')); want('something new is new', w.first('loom'), -4)
w = World(loom=[('O', -300, 'Measure it.'), ('A', -299, LONG), ('A', -3, 'The backup is finished.\n\n' + LONG)]); w.note('loom', item('ANSWER', 'Choose how the recipe goes on')); want('the same text again, and the note has other words for it', w.first('loom'), -299)
w = World(loom=[('O', -300, 'Measure it.'), ('A', -299, SAYS), ('A', -3, SAYS)]); w.note('loom', item('ANSWER', 'Choose how the bread goes on')); want('also without a question mark', w.first('loom'), -299)
want('answers', [answers(x) for x in ('update?', 'Yes. Any updates?', 'Any updates? Is it done?', '1', 'what is left?')], [False, True, False, True, False])

# a long session. Every new message is looked at once, and a long line without a question costs nothing
t = time.time(); [S.question_in(x * 20_000) for x in ('It goes on and ', 'a?b ', 'Is it? No. ', 'word')]; want('question_in reads a long text once', time.time() - t < 1)
want('question_in', [S.question_in(x) for x in ('It is v2.1. Is v2.2 better? I think so.', '1. **Which one?**', 'See http://a.b/c?d=1 now.', 'One! Two? Three (or four?)', 'No.', None)], ['Is v2.2 better?', 'Which one?', None, 'Three (or four?', None, None])
w = World(loom=[('O', -300, 'Go on with everything.'), ('A', -299, 'Should I paint the garden fence green?')]); s = w.s['loom']; [s.say(NOW - 200 * MIN + j * 1000, f'Step {j} is done, the fence is measured here, and I go on with the next part of the garden. ' * 5) for j in range(5000)]; s.say(NOW - 5 * MIN, 'All is done. Should I paint the garden fence green?'); w.tick()
while w.app.home.unread: w.tick()
t = time.time(); want('5,000 messages', w.first('loom'), -299); first = time.time() - t; read_, get = [], w.store.events
s.say(NOW - 4 * MIN, 'The backup is done. Should I paint the garden fence green?'); w.store.events = lambda *a, **k: read_.append(len(r := get(*a, **k))) or r; t = time.time(); w.tick(); want('and one more', w.first('loom'), -299); want('it is fast, and reads only what is new', (first < 3, time.time() - t < 1, max(read_) < 50), (True, True, True)); w.store.events = get

# 4 a card that is older than the notes
class Pane:
    pressed = False; t = ''; log = []
    def screen(self): return type('S', (), dict(input=lambda s, t=self.t: t))()
    def paste(self, t): self.log.append(t.strip()); self.t = t.strip()
    def wait(self, test, why): assert test(self.screen()), why
    def press(self, k): self.pressed = True; self.t = ''; w.s['lead'].ask(NOW, self.log[-1])
def never(*a): raise D.Refused('It would be ended now.')   # nothing real is ended or started, whatever the program does
M._end_old = M._launch = never; D._find_pane = lambda live: Pane(); D.ways = lambda work: dict(way='TMUX', why=''); number = [0]
def send(x, text=None, do=M.send, **k):
    number[0] += 1; l = json.load(open(f"{w.root}/sessions/{w.id('lead')[:8]}.json")); b = dict(dict(id=f'invented-{number[0]:04}', work=w.id('lead'), kind='MESSAGE', n=x and x['n'], pid=l['pid'], procStart=l['procStart'], text=text or 'yes, start it'), **k); before = len(Pane.log); r = do(w.app, b); until = time.time() + 5
    while r['state'] in ('SENDING', 'STARTING') and time.time() < until: time.sleep(.02); r = M.status(w.app, b['id'])
    return r['state'], len(Pane.log) - before, r['why']
def drawn():
    global w; w = pair(); return w.page()['lead']['needs'][0]
other = lambda: w.note('loom', item('ANSWER', 'Start the full baking?')).note('lead', item('READY', 'The update is installed'), item('ANSWER', 'Should LOOM start the full baking?', 'WAITS_ELSEWHERE', w.id('loom')))
x = drawn(); want('the answer to a question of this session arrives', send(x, question=x['title'])[:2], ('DELIVERED', 1))
x = drawn(); other(); r = send(x, question=x['title']); want('not to a session that only reported it', r[:2], ('REFUSED', 0)); want('and it says why', 'another session' in r[2]); want('also from a page that was opened before the update', send(x, f'About "{x["title"]}": yes')[:2], ('REFUSED', 0))
want('nor when the conversation is opened again for it', send(x, do=M.carry_on, answer=dict(text='yes'), question=x['title'])[2], r[2]); want('a free message is not touched', send(None, 'Please also update the guide.')[:2], ('DELIVERED', 1))
x = drawn(); w.note('lead', item('ANSWER', 'Which laptop gets the update first?'), item('ANSWER', 'Should LOOM start the full baking?', 'WAITS_ELSEWHERE', w.id('loom'))); w.note('loom', item('ANSWER', 'Start?')); want('another question of its own does not let it through', send(x, question=x['title'])[0], 'REFUSED'); want('and is answered itself', send(x, question='Which laptop gets the update first?')[0], 'DELIVERED')
LAPTOP = 'Which laptop should get the update first?'
x = drawn(); w.note('loom', item('ANSWER', 'Which oven run next?')); w.note('lead', item('ANSWER', LAPTOP)); r = send(x, question='Should LOOM start the full run?'); want('only what is certainly wrong is refused: the card named the receiver', r[:2], ('DELIVERED', 1))
for new in ('Pick the computer for the rollout', 'Choose where the update goes first'): x = drawn(); w.note('loom', item('ANSWER', 'Which oven run next?')); w.note('lead', item('ANSWER', new), item('ANSWER', 'Which oven run should LOOM do?', 'WAITS_ELSEWHERE', w.id('loom'))); want('its own question in new words goes through: ' + new, send(x, question=LAPTOP)[0], 'DELIVERED')
x = drawn(); other(); th_, w.app.thinker = w.app.thinker, None; want('also without a model', send(x, question=x['title'])[0], 'REFUSED'); w.app.thinker = th_
x = drawn(); other(); w.w('loom')['alive'] = False; want('nobody else asks it any more', send(x, question=x['title'])[0], 'DELIVERED')
x = drawn(); w.note('lead', item('ANSWER', 'Another colour?', 'STOPS_NOTHING'), item('READY', 'Done')); want('an answer that nothing waits for still belongs here', send(x, question='Another colour?')[0], 'DELIVERED')
x = drawn(); want('while nobody has read it the card has said where the answer goes, so it goes there', (told_(w, 'lead'), send(x, question=x['title'])[:2]), (['loom'], ('DELIVERED', 1)))
x = drawn(); other(); there = type('R', (), dict(machine='far', reach='HERE'))(); w.app.remotes = [there]; L.press, pressed = (lambda there, action, body: pressed.append(body) or dict(id=body['id'], state='DELIVERED', why=None, work=body['work'], kind='MESSAGE')), []; w.w('lead')['id'] = far = 'far.' + w.id('lead')
w.store.set_need(far, x['n'], w.store.need(w.id('lead'), x['n'])); want('a session on another computer: this one knows the notes', (send(x, question=x['title'], work=far)[0], len(pressed)), ('REFUSED', 0)); want('one that is gone', send(x, question='Start?', work='far.gone')[0], 'REFUSED'); send(None, 'Hello.', work=far); want('and tells the other one that it has looked', [b.get('checked') for b in pressed], [True])
# the other session is answered. The card that perhaps was its question stays, and keeps its sentence: with a note, without one, and when two sessions really ask alike
box = lambda n: [(x['title'], bool(x['put']), [(o['name'], o.get('asks', True)) for o in (x['doubt'] or {}).get('of', [])] if x.get('doubt') else []) for x in w.page()[n]['needs']]
for noted in (True, False):
    w = pair(); w.note('loom', item('ANSWER', 'Start the full baking?')); noted and w.note('lead', item('ANSWER', 'Should LOOM start the full baking?', perhaps=w.id('loom')), beside={w.id('loom'): w.w('loom')['tip']}); t = box('lead')[0][0]
    want('the sentence, while the other one asks', box('lead'), [(t, False, [('loom', True)])]); w.s['loom'].ask(NOW - 5 * MIN, 'Start it now please.'); live(w.root, w.s['loom'], 'busy', 'loom'); w.tick(); want('and after it was answered', (box('lead'), box('loom')), ([(t, False, [('loom', False)])], []))
    w.s['loom'].say(NOW - 2 * MIN, 'It runs.'); live(w.root, w.s['loom'], 'idle', 'loom'); w.tick(); want('and when it is done', box('lead'), [(t, False, [('loom', False)])]); w.w('loom')['alive'] = False; want('and when it is closed', box('lead'), [(t, False, [('loom', False)])])

# the owner said it in another session. The session that asks has not heard it: one quiet line, and the way back
w = World(rolls=[('O', -300, 'Compare the doughs.'), ('A', -200, 'Both are measured. Which one should I bake tomorrow?')], helper=[('O', -390, 'Plan the garden.'), ('A', -389, 'Done.'), ('O', -20, 'For the rolls take the small oven.'), ('A', -19, 'Noted. It does not know that yet.')]); w.th.model = Says(item('ANSWER', 'Which dough?', 'SETTLED', words='Which one should I bake tomorrow?', settled_by='o1')); w.th.think('NEED', w.w('rolls'), NOW)
x = w.page()['rolls']['needs']; want('it is put away and not lost', [(y['title'], y['put'], y['decided']['by'], y['decided']['said'], y['decided']['name'], y['options'][0]['label']) for y in x], [('Which dough?', True, 'OWNER', 'For the rolls take the small oven.', 'helper', 'For the rolls take the small oven.')]); w.app.undismiss([x[0]['id']]) if x else None; want('"Show it" brings it back', [y['put'] for y in w.page()['rolls']['needs']], [False])

for said in ('For the rolls take the small oven. ' * 12, 'For the rolls take the small oven, password=hunter2hunter2 for it.'): w = World(rolls=[('O', -300, 'Compare the doughs.'), ('A', -200, 'Both are measured. Which one should I bake tomorrow?')], helper=[('O', -390, 'Plan the garden.'), ('A', -389, 'Done.'), ('O', -20, said), ('A', -19, 'Noted.')]); w.th.model = Says(item('ANSWER', 'Which dough?', 'SETTLED', words='Which one should I bake tomorrow?', settled_by='o1')); w.th.think('NEED', w.w('rolls'), NOW); x = w.page()['rolls']['needs']; want('words that are not whole are shown and not offered for sending', [(y['put'], y['options'], 'hunter2' in str(y)) for y in x], [(True, [], False)])

# answered and carried out. The last message is newer than the answer, and the question is older
w = World(atlas=[('O', -300, 'Build the page.'), ('A', -200, 'It works. Host the tiles on studio?'), ('O', -50, 'Yes, on studio.'), ('A', -10, 'The tiles are on studio now.')]); m = w.th.model = Says(); w.th.think('NEED', w.w('atlas'), NOW); yes = re.search(r'\[(r\d+)\][^\n]*Yes, on studio', m.prompt)[1]; m.items = [item('ANSWER', 'Where do the tiles go?', 'SETTLED', words='Host the tiles on studio?', settled_by=yes)]; w.th.think('NEED', w.w('atlas'), NOW); want('an answered question does not come back', w.asks()['atlas'], [])

# a question in the middle of a report, for which nothing waits
w = World(night=[('O', -300, 'Report each morning.'), ('A', -200, 'The backup ran. Should it also copy the pictures? The mail server was restarted.')]); w.note('night', item('ANSWER', 'Copy the pictures too?', 'STOPS_NOTHING')); want('it has a place, and can wait', [(x['title'], bool(x.get('blocks')), x['put']) for x in w.page()['night']['needs']], [('Copy the pictures too?', False, False)])

print('whose: all right' if not bad else f'whose: {len(bad)} wrong'); sys.exit(bool(bad))
