"""`agentview demo`: the real reader, server and page on invented work, so that a stranger can see what Agentview is for.

Everything here is made up: the person, the four projects, the sessions, the numbers. No model is asked, and your own sessions are not read.
Records in the format of Claude Code go into a temporary folder, which is deleted at the end. The sentences that the small model
would write from them are written here by hand. A clock then adds new records while the page is open.
"""
import json
import os
import re
import sched
import signal
import tempfile
import threading
import time
from datetime import datetime, timezone

from . import deliver as D
from . import manage as M
from . import demo_code as C
from . import projects
from . import records as R
from . import state as S
from .app import App
from .codeview import FORM
from .installer import say
from .sources import Home, process_start
from .store import NotThere, Store

PORT = 4527
MIN = 60_000
SHOP, RIDES, GAME, SKY = 'kettle-and-leaf', 'ride-diary', 'snail-mail', 'night-sky'   # the folders of the invented projects, inside of the folder of the demo

def now(): return int(time.time() * 1000)
def iso(t): return datetime.fromtimestamp(t // 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + f'{t % 1000:03d}Z'

# -- writing records ---------------------------------------------------------

class Records:
    """One conversation file. The real parser reads each line as it is written, so the number of every event is known for the notes."""
    def __init__(self, path, folder, sid, agent=''):
        self.path, self.agent, self.events = path, agent, {}; os.makedirs(os.path.dirname(path), exist_ok=True)
        self.head = dict(sessionId=sid, cwd=folder, version='2.1.358', gitBranch='main', entrypoint='cli', **(dict(agentId=agent, isSidechain=True) if agent else {}))
        self.fold = R.Fold(agent, None, lambda e: self.events.__setitem__(e['n'], e))
    def write(self, t, type, **r):
        line = json.dumps({'parentUuid': None, 'type': type, 'timestamp': iso(t), **self.head, **r}, ensure_ascii=False, separators=(',', ':')).encode() + b'\n'
        with open(self.path, 'ab') as f: f.write(line)
        self.fold.feed_line(line); return self.fold.s['n']
    def src(self, *ns): return [dict(n=n, t=self.events[n].get('end') or self.events[n]['t'], k=self.events[n]['k']) for n in ns]
    def reply(self, t, block, stop): return self.write(t, 'assistant', message=dict(role='assistant', model='claude-opus-5-6', content=[block], stop_reason=stop))
    def ask(self, t, text): return self.write(t, 'user', message=dict(role='user', content=text), origin=dict(kind='human'), promptSource='typed')
    def say(self, t, text, end=False): return self.reply(t, dict(type='text', text=text), 'end_turn' if end else 'tool_use')
    def interrupted(self, t): return self.write(t, 'user', message=dict(role='user', content=[dict(type='text', text='[Request interrupted by user]')]))
    def rest(self, t): return self.write(t, 'system', subtype='turn_duration', durationMs=60_000)
    def call(self, t, tool, **input): return self.reply(t, dict(type='tool_use', id=f'toolu_{len(self.events) + 1}', name=tool, input=input), 'tool_use')
    def result(self, t, n, out, error=False, data=None, **more):
        self.write(t, 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=self.events[n]['id'], content=out, is_error=error)]), toolUseResult=data or {}, **more); return n
    def run(self, t, seconds, title, command, out, error=False): return self.result(t + seconds * 1000, self.call(t, 'Bash', command=command, description=title), out, error)
    def refused(self, t, title, command):
        return self.result(t + 300, self.call(t, 'Bash', command=command, description=title), f'Permission to use Bash with command {command} has been denied.', True, toolDenialKind='user-rejected', permissionDecision=dict(source='config'))
    def edit(self, t, file, old, new):
        file = f"{self.head['cwd']}/{file}"
        with open(file, encoding='utf-8') as f: text = f.read()
        before, found, after = text.partition(old)
        if not found: raise ValueError(f'{file} does not hold {old!r}')
        with open(file, 'w', encoding='utf-8') as f: f.write(before + new + after)
        line = before.count('\n') + 1; a, b = old.rstrip('\n').split('\n'), new.rstrip('\n').split('\n')
        return self.result(t + 400, self.call(t, 'Edit', file_path=file, old_string=old, new_string=new), 'The file was updated.', data=dict(filePath=file, structuredPatch=[dict(oldStart=line, oldLines=len(a), newStart=line, newLines=len(b), lines=['-' + l for l in a] + ['+' + l for l in b])]))
    def create(self, t, file, text):
        file = f"{self.head['cwd']}/{file}"; os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, 'w', encoding='utf-8') as f: f.write(text)
        return self.result(t + 400, self.call(t, 'Write', file_path=file, content=text), 'The file was created.', data=dict(type='create', filePath=file, content=text, structuredPatch=[]))

class Session(Records):
    """A main conversation with its helpers and its live state. The demo itself is the process behind every session, so all of them end with it."""
    def __init__(self, root, sid, folder, start, tmux=True):
        super().__init__(f"{root}/projects/{folder.replace('/', '-')}/{sid}.jsonl", folder, sid)
        self.id, self.root, self.folder, self.start, self.tmux, self.waits, self.team, self.reads = sid, root, folder, start, tmux, None, {}, ()
    def write(self, t, type, **r):
        """A real agent reads files all the time. Without these steps, its time line would show long pauses."""
        last, s = self.fold.s['last'], self.fold.s
        if self.reads and last and s['turn_ended'] is None and not s['open'] and t - last > 3 * MIN:
            file = self.reads[s['calls'] % len(self.reads)]; at = last + 3 * MIN; self.result(at + 200, self.call(at, 'Read', file_path=f"{self.head['cwd']}/{file}"), '(the file)')
            return self.write(t, type, **r)
        return super().write(t, type, **r)
    def live(self, t, status, waits=None):
        """`waits` is the number of the open question or permission request."""
        self.waits = waits; pid = os.getpid(); path = f'{self.root}/sessions/{self.id}.json'; os.makedirs(os.path.dirname(path), exist_ok=True)
        d = dict(pid=pid, procStart=process_start(pid), sessionId=self.id, cwd=self.head['cwd'], kind='interactive', entrypoint='cli', startedAt=self.start, status=status, statusUpdatedAt=t - 5000 * (status == 'idle'), updatedAt=t)   # the program waits 3 seconds before it believes that a session rests. The notes of the demo are there at once
        if self.tmux: d['tmux'] = f'{self.id}:0.%1'
        if waits: d['waitingFor'] = 'input needed' if self.events[waits]['tool'] == 'AskUserQuestion' else 'permission prompt'
        with open(path + '.new', 'w') as f: json.dump(d, f)
        os.replace(path + '.new', path)
    def helper(self, t, id, title, prompt):
        n = self.call(t, 'Agent', description=title, prompt=prompt); self.result(t + 200, n, 'The agent was started.', data=dict(status='async_launched', agentId=id))
        h = self.team[id] = Records(f'{self.path[:-6]}/subagents/agent-{id}.jsonl', self.head['cwd'], self.id, id); h.write(t + 500, 'user', message=dict(role='user', content=prompt)); h.title = title
        with open(h.path[:-6] + '.meta.json', 'w') as f: json.dump(dict(agentType='general-purpose', description=title, toolUseId=self.events[n]['id']), f)
        return h
    def report(self, t, h, words):
        """The helper ends with these words, and the main agent is told."""
        h.say(t, words, end=True)
        return self.write(t + 500, 'user', message=dict(role='user', content=f'<task-notification><task-id>{h.agent}</task-id><status>completed</status><summary>Agent "{h.title}" finished</summary><result>{words}</result></task-notification>'), origin=dict(kind='task-notification'), promptSource='system')

# -- the story -----------------------------------------------------------------

def thread(name, you_get, status, settled, now, next='', risk=('', ()), steps=(), helpers=()):
    """settled: (text, basis, sources). now: (text, sources). steps: (name, state, time, result, helpers that did it)."""
    return dict(name=name, you_get=you_get, status=status, settled=dict(zip(('text', 'basis', 'src'), settled)), now=dict(zip(('text', 'src'), now)), next=next, risk=dict(zip(('text', 'src'), risk)),
                steps=[dict(name=n, state=s, began=t, result=more[0] if more else '', helpers=list(more[1]) if more[1:] else []) for n, s, t, *more in steps], helpers=list(helpers))
def need(kind, title, why, options=(), recommends='', if_nothing='', copy='', src=()):
    return dict(kind=kind, title=title, why=why, options=[dict(label=a, leads_to=b) for a, b in options], recommends=recommends, if_nothing=if_nothing, copy=copy, src=list(src))
def listed(words): return ', '.join(words[:-1]) + ' and ' + words[-1] if len(words) > 1 else ''.join(words)

NOT_BUILT = 'Your own words arrived, but this demo has no agent that builds them in.'
NO_MODEL = 'This is a demo, so no agent reads this. In a real session your words arrive in the same way, and the agent goes on with them.'

class Story:
    def __init__(self, root, store):
        self.root, self.store, self.t0, self.sessions, self.stand = root, store, now(), {}, []; self.clock = sched.scheduler(time.time, lambda s: None); self.wake = lambda: None
        self.valid = None   # how long a voucher is valid, as soon as the code holds it
        self.halted = set(); self.well, self.waiting = {}, {}   # session -> its words in the sentence about all work
        store.set('looked', self.m(95))
        for project, files in C.BEFORE.items():
            for name, text in files.items():
                path = f'{self.folder(project)}/{name}'; os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'w', encoding='utf-8') as f: f.write(text)
        for tell in (self.vouchers, self.languages, self.rides, self.climb, self.level, self.saves, self.planets): tell()
        self.overview()

    def m(self, minutes): return int(self.t0 - minutes * MIN)
    def folder(self, project): return f'{self.root}/code/{project}'
    def session(self, sid, folder, minutes, reads=(), tmux=True): s = self.sessions[sid] = Session(self.root, sid, self.folder(folder), self.m(minutes), tmux); s.reads = reads; return s
    def later(self, seconds, act): self.clock.enter(seconds, 0, act)
    def goes_on(self, sid, seconds, act): self.later(seconds, lambda: sid in self.halted or act())   # not after the session was stopped
    def changed(self):
        """After every change the notes about the tasks are written again, so that they never say less than the notes about the sessions."""
        for sid in self.halted: self.stopped(self.sessions[sid])
        self.projects(); self.wake()
    def stopped(self, s):
        """What the notes say about a session that was stopped in the middle of its work."""
        b = self.store.note(s.id, 'BOARD')
        if not b or not any(x['state'] == 'NOW' for t in b['threads'] for x in t['steps']): return
        for t in b['threads']: t.update(status='STOPPED', steps=[dict(x, state='STOPPED', result='You stopped it here.') if x['state'] == 'NOW' else x for x in t['steps']])
        self.board(s, b['title'], b['headline'].split('. ')[0].rstrip('.') + '. You stopped it before it was finished.', *b['threads'])

    # -- notes, stored as the small model's notes are -----------------------------
    def board(self, s, title, headline, *threads): self.store.set_note(s.id, 'BOARD', now(), s.fold.s['n'], dict(title=title, headline=headline, threads=list(threads)))
    def ledger(self, s, about, requests, concerns=()):
        self.store.set_note(s.id, 'LEDGER', now(), s.fold.s['n'], dict(about=about, requests=[dict(zip(('ask', 'status', 'result', 'basis', 'src'), r)) for r in requests], concerns=[dict(text=a, src=b) for a, b in concerns]))
    def moment(self, s, kind, matters, headline, asked, did, effect, src, shown=None):
        """`shown`: its place among the things that stand out."""
        t = max(x['t'] for x in src); self.store.add_moments(s.id, 1, s.fold.s['n'], [dict(by_hand=True, kind=kind, matters=matters, headline=headline, asked=asked, did=did, effect=effect, src=src, t=t)])
        if shown is not None: self.stand.insert(shown, dict(moments=[self.store.rows('select max(id) from moment')[0][0]], headline=headline))
    def overview(self):
        parts = [f"{listed(list(self.well.values()))} {'goes' if len(self.well) == 1 else 'go'} well." if self.well else '' if self.waiting else 'everything is finished.', f'Waiting for you: {listed(list(self.waiting.values()))}.' if self.waiting else 'Nothing waits for you.']
        first = [f"{sid}:{self.key(sid)}:0" for sid in self.waiting]
        self.store.set_note('', 'EDIT', now(), 0, dict(situation=' '.join(p[0].upper() + p[1:] for p in parts if p), first_needs=first, stand_out=self.stand, of=[1], the_rest='This is a demo. The projects, the agents and the numbers are invented, and the notes were written by hand.'))
        self.changed()
    def key(self, sid): s = self.sessions[sid]; return s.waits or s.fold.s['last_say']['n']
    def wait(self, s, words, d): self.store.set_need(s.id, self.key(s.id), dict(needs=[d])); self.waiting[s.id] = words; self.well.pop(s.id, None)

    # 1. A question is open.
    def vouchers(self):
        s, m = self.session('vouchers', SHOP, 74, ('src/cart/pay.js', 'src/vouchers/use.js', 'src/mail.js')), self.m
        ask = s.ask(m(74), 'Sell gift vouchers in the shop. A customer picks an amount, pays, and gets a code by mail. A code must work only once.')
        s.say(m(73.5), 'I look at how the shop takes payments today, then I add vouchers in the same way.')
        s.result(m(72.9), s.call(m(73), 'Read', file_path=self.folder(SHOP) + '/src/cart/pay.js'), 'export async function pay(cart, card) { ... }')
        made = s.create(m(66), 'src/vouchers/create.js', C.CREATE); s.create(m(63), 'mails/voucher.html', C.MAIL); s.create(m(61), 'src/vouchers/use.js', C.USE)
        s.edit(m(60), 'src/cart/pay.js', "import { saveOrder } from './orders.js';\n", "import { useVoucher } from '../vouchers/use.js';\nimport { saveOrder } from './orders.js';\n"); s.edit(m(59.5), 'src/cart/pay.js', C.PAY, C.PAY_WITH); s.create(m(58), 'tests/vouchers.test.js', C.VOUCHER_TEST)
        bad = s.run(m(55), 21, 'Run all tests', 'npm test', 'Exit code 1\nFAIL tests/vouchers.test.js\n  a code works only once: expected 1, got 2\n\nTests: 1 failed, 70 passed', True)
        s.say(m(54), 'The new test found a real mistake: two orders at the same moment can both use one code.')
        fix = s.edit(m(49), 'src/vouchers/use.js', C.USED_TWICE, C.USED_ONCE); s.edit(m(48.5), 'src/vouchers/use.js', C.MARK, '')
        good = s.run(m(44), 20, 'Run all tests', 'npm test', 'Tests: 71 passed')
        shop = s.run(m(40), 48, 'Buy a voucher in a real browser and use it twice', 'npx playwright test voucher', 'paid 25.00\nmail arrived with a code\nfirst order: accepted\nsecond order: refused\n1 passed')
        s.edit(m(31), 'mails/voucher.html', '<p>Your code: {{code}}</p>', '<p>Your code: {{code}}</p>\n<p>Valid until {{end}}</p>')
        words = s.say(m(14.2), 'Vouchers work from the payment to the order. The mail names an end date, and only you can decide how long a voucher is valid.')
        q = s.call(m(14), 'AskUserQuestion', questions=[dict(header='Validity', question='How long should a gift voucher be valid?', multiSelect=False, options=[
            dict(label='1 year', description='The code stops after 12 months. Some customers will come too late and write to you.'),
            dict(label='3 years', description='Enough time for almost everybody, and you can still close old vouchers one day.'),
            dict(label='No end', description='The code always works. You have to keep the money of every unused voucher ready.')])])
        s.live(m(14), 'waiting', q); self.v = dict(ask=ask, good=good, shop=shop)
        self.wait(s, 'one decision about gift vouchers', need('ANSWER', 'How long should a gift voucher be valid?', 'All the rest is built and tested. The date is printed in the mail to the customer, so it cannot be changed for vouchers that are already sold.',
            recommends='3 years. A shorter time brings complaints, and without an end the money is never really yours.', if_nothing='Vouchers stay unfinished. Nothing else waits for this.', src=s.src(words, q)))
        self.moment(s, 'FIXED', 3, 'Two orders at the same moment can no longer use one voucher code', '"A code must work only once"', 'A new test showed that two orders could use the same code. The shop now marks a code as used in one single step.', 'Nothing to do. All 71 tests passed after the repair.', s.src(bad, fix, good))
        self.voucher_board(thread('Gift vouchers', 'Gifts that customers can buy', 'WAITS_FOR_OWNER', ('Tried in a real browser: a code worked once, then it was refused', 'MEASURED', s.src(shop)),
            ('It needs to know how long a voucher is valid.', s.src(words, q)), 'Build the end date in, then it is finished', ('The page for customers was only tried on a wide screen, not on a phone.', s.src(shop)),
            self.voucher_steps('NOW', 'It needs to know how long a voucher is valid.')), 'Gift vouchers are built and tested. Only the end date is missing, and you have to choose it.', 'RUNNING', 'Built and tested. It waits for your answer about the end date.')
    def voucher_steps(self, state, end):
        m = self.m; return ('Payment', 'DONE', m(73), 'A voucher can be bought, and its code pays for tea.'), ('One use only', 'DONE', m(58), 'Tried in a real browser: a second order with the same code was refused, as you asked.'), ('Mail', 'DONE', m(31), 'The customer gets the code by mail.'), ('End date', state, m(14), end)
    def voucher_board(self, t, headline, status, result):
        s = self.sessions['vouchers']; self.board(s, 'Gift vouchers', headline, t)
        self.ledger(s, 'Kettle & Leaf is a small online shop for tea. This work adds gift vouchers that customers buy, send to a friend, and use to pay.',
            [('Sell gift vouchers with a code by mail', status, result, 'MEASURED', s.src(self.v['shop'])), ('A code must work only once', 'DONE', 'Two orders at the same moment were tried, and only one was accepted.', 'MEASURED', s.src(self.v['good']))])
    def voucher_answer(self, label):
        s = self.sessions['vouchers']; q = s.waits; t = now()
        s.result(t, q, f'Your questions have been answered: "How long should a gift voucher be valid?"="{label}".', data=dict(answers={'How long should a gift voucher be valid?': label})); s.live(t, 'busy'); self.waiting.pop('vouchers'); self.well['vouchers'] = 'the work on gift vouchers'; ends = 'without an end date' if label == 'No end' else f'valid for {label}'
        self.voucher_board(thread('Gift vouchers', 'Gifts that customers can buy', 'RUNNING', (f'You decided: {ends}', 'MEASURED', s.src(q)), ('Your answer is being built in', s.src(q)), 'Run all tests again, then it is finished', steps=self.voucher_steps('NOW', f'You decided: {ends}. It is being built in now.')), f'You decided that vouchers are {ends}. That is being built in now.', 'RUNNING', 'Your answer is being built in.')
        self.overview()
        def change():
            for file, old, new in C.valid(None if label == 'No end' else int(label[0])): s.edit(now(), file, old, new)
            self.valid = label; self.changed()
        def finish():
            n = s.run(now() - 4000, 4, 'Run all tests', 'npm test', 'Tests: 72 passed'); w = s.say(now(), f'Finished. Gift vouchers are {ends}, and all 72 tests pass. Customers can buy them as soon as you publish the shop.', end=True); s.rest(now()); s.live(now(), 'idle'); self.well.pop('vouchers')
            self.voucher_board(thread('Gift vouchers', 'Gifts that customers can buy', 'DONE', (f'Vouchers are {ends}, and all 72 tests pass', 'MEASURED', s.src(n)), ('Finished', s.src(w)), steps=self.voucher_steps('DONE', f'Vouchers are {ends}.')), f'Gift vouchers are finished and {ends}. All 72 tests pass.', 'DONE', f'Finished. Vouchers are {ends}.')
            self.moment(s, 'FINISHED', 4, f'Gift vouchers are finished and {ends}', f'You chose "{label}"', 'The agent built your answer in and ran all 72 tests again.', 'Customers can buy them as soon as you publish the shop.', s.src(q, n), 0); self.overview()
        self.goes_on('vouchers', 5, change); self.goes_on('vouchers', 12, finish)
    def voucher_words(self, words):
        """An answer in own words. Only a model could build it in, so the story of the vouchers ends here and says so."""
        s = self.sessions['vouchers']; q = s.waits; s.result(now(), q, f'Your questions have been answered: {words}', data=dict(answers={'How long should a gift voucher be valid?': words}))
        s.say(now() + 600, NO_MODEL, end=True); s.rest(now() + 700); s.live(now() + 700, 'idle'); self.waiting.pop('vouchers')
        self.voucher_board(thread('Gift vouchers', 'Gifts that customers can buy', 'STOPPED', ('Vouchers are built and tested, without an end date', 'MEASURED', s.src(self.v['good'])), (NOT_BUILT, s.src(q)), steps=self.voucher_steps('STOPPED', NOT_BUILT)), f'Gift vouchers are built and tested. {NOT_BUILT}', 'PAUSED', NOT_BUILT); self.overview()

    # 2. Helpers work in parallel. One of them went against the owner's words.
    def languages(self):
        s, m = self.session('languages', SHOP, 131), self.m; self.well['languages'] = 'the shop in 4 languages'
        ask = s.ask(m(131), 'Translate the shop into Spanish, French, German and Dutch. Keep the names of the teas in English, customers search for them. Let a second agent check each language.')
        s.run(m(130), 3, 'Count the texts of the shop', 'node tools/texts.js --count', '312 texts, 28 names of teas'); s.say(m(129), 'There are 312 texts. One subagent translates each language, and another one checks it afterwards.')
        def order(l): return f'Translate the 312 texts in texts/en.json into {l}. Write them to the file of that language. Use short and friendly sentences.'   # the order leaves out what the owner said about the names
        def check(l): return f'Read all 312 {l} texts beside the English ones. Look for wrong meaning, missing texts and broken links. The names of the teas must be in English.'
        es, fr, de = (s.helper(m(128 - i / 4), x.lower(), f'Translate into {x}', order(x)) for i, x in enumerate(('Spanish', 'French', 'German')))
        s.rest(m(127)); s.live(m(131), 'busy')
        es.create(m(110), 'texts/es.json', C.texts('es')); s.report(m(86), es, 'All 312 texts are in Spanish. The names of the teas are unchanged.'); ces = s.helper(m(85), 'check-spanish', 'Check the Spanish texts', check('Spanish')); s.rest(m(84.5))
        fr.create(m(104), 'texts/fr.json', C.texts('fr')); s.report(m(80), fr, 'All 312 texts are in French. The names of the teas are unchanged.'); cfr = s.helper(m(79), 'check-french', 'Check the French texts', check('French')); s.rest(m(78.5))
        de.create(m(96), 'texts/de.json', C.texts('de')); de.create(m(64), 'texts/de.json', C.texts('de', other=C.GERMAN_TEAS))
        cfr.run(m(60), 4, 'Compare both files', 'node tools/texts.js --compare fr', '312 of 312 texts, 28 names unchanged, 0 broken links'); s.report(m(57), cfr, 'I read all 312 French texts. 2 had a wrong meaning and I corrected them. All names of teas are still in English.')
        ces.run(m(56), 4, 'Compare both files', 'node tools/texts.js --compare es', '312 of 312 texts, 28 names unchanged, 0 broken links'); s.report(m(52), ces, 'I read all 312 Spanish texts. 4 had a wrong meaning and I corrected them. All names of teas are still in English.')
        s.report(m(48), de, 'All 312 texts are in German. I also translated the names of the 28 teas, because the pages read better that way.')
        s.create(m(47), 'src/language.js', C.LANGUAGE); s.edit(m(46.5), 'src/header.js', "import { t } from './texts.js';", "import { LanguageMenu } from './language.js';\nimport { t } from './texts.js';"); s.edit(m(46), 'src/header.js', '<nav>{links}</nav>', '<nav>{links}<LanguageMenu remember /></nav>')
        nl = s.helper(m(45), 'dutch', 'Translate into Dutch', order('Dutch')); cde = s.helper(m(44), 'check-german', 'Check the German texts', check('German')); s.say(m(43), 'The menu for the language is in the header and remembers the choice of the customer.', end=True); s.rest(m(43))
        nl.create(m(2), 'texts/nl.json', C.texts('nl', lambda key: not key.startswith('order.'))); nl.call(m(.3), 'Bash', command='node tools/texts.js --missing nl', description='List the texts that are still missing'); cde.call(m(1), 'Read', file_path=self.folder(SHOP) + '/texts/de.json')
        self.l = dict(ask=ask, stage='CHECKING'); A = lambda *hs: [dict(agent=h.agent, t=h.fold.s['last']) for h in hs]; self.agents = A
        self.moment(s, 'FINISHED', 3, 'The Spanish and French shops are complete, and a second agent checked both', '"Let a second agent check each language"', 'Two checkers read all 312 texts of each language and corrected 6 of them.', 'Customers see both as soon as you publish the shop.', A(ces, cfr), 0)
        self.moment(s, 'BROKE_RULE', 5, 'The German shop got translated tea names, although you wanted them in English', '"Keep the names of the teas in English, customers search for them"', 'The German subagent translated all 28 names, because the pages read better that way. Its order did not mention your rule.', 'Customers search for the English names. The other three languages keep them.', s.src(ask) + A(de), 0)
        self.language_board('Spanish and French are complete and checked. German has translated tea names, although you asked for English ones.', 'Dutch is being translated and German is being checked', 'A check of the Dutch texts, then all four can be shown')
    def language_board(self, headline, doing, then=''):
        """self.l['stage']: CHECKING, GERMAN_CHECKED, ASKS (about the German names of the teas), then ENGLISH_NAMES, GERMAN_NAMES or OWN_WORDS."""
        s = self.sessions['languages']; A, T, ask, stage = self.agents, s.team, self.l['ask'], self.l['stage']; checked = stage not in ('CHECKING', 'GERMAN_CHECKED'); full = 'All 312 texts are translated and checked.'
        german = {'CHECKING': 'All 312 texts are translated. A second agent is checking them.', 'ENGLISH_NAMES': full, 'GERMAN_NAMES': full}.get(stage, 'All 312 texts are translated and checked. Only the names of the 28 teas are not in English.')
        names = {'ASKS': ('NOW', 'It asks whether German gets the English names back.'), 'ENGLISH_NAMES': ('DONE', 'You decided: all languages have the English names.'), 'GERMAN_NAMES': ('DONE', 'You decided: German keeps its own names.'), 'OWN_WORDS': ('STOPPED', NOT_BUILT)}.get(stage, ('LATER', ''))
        done = names[0] == 'DONE'; status = 'DONE' if done else 'WAITS_FOR_OWNER' if stage == 'ASKS' else 'STOPPED' if stage == 'OWN_WORDS' else 'RUNNING'; pair = lambda l: [h for h in (l, 'check-' + l) if h in T]
        self.board(s, 'Shop in 4 languages', headline,
            thread('Shop in 4 languages', 'Spanish, French, German, Dutch', status, ('All four are complete, 9 mistakes corrected' if checked else 'Spanish and French are complete, 6 mistakes corrected', 'SAID', A(T['check-spanish'], T['check-french'])), (doing, A(T['dutch'], T['check-german'])), then, ('', ()),
                (('Spanish', 'DONE', self.m(128), full, pair('spanish')), ('French', 'DONE', self.m(128), full, pair('french')), ('German', 'NOW' if stage == 'CHECKING' else 'DONE', self.m(128), german, pair('german')),
                 ('Dutch', 'DONE' if checked else 'NOW', self.m(45), full if checked else 'All 312 texts are translated. A second agent is checking them.' if 'check-dutch' in T else 'It is being translated, then a second agent checks it.', pair('dutch')), ('Tea names', names[0], None, names[1])), list(T)))
        self.ledger(s, 'Kettle & Leaf is a small online shop for tea. This work makes the English shop usable in four more languages.', [
            ('Translate the shop into four languages', 'DONE' if checked else 'RUNNING', 'All four are translated and checked.' if checked else 'Spanish and French are complete. German and Dutch are not finished yet.', 'SAID', A(T['check-spanish'], T['check-french'])),
            ('Keep the names of the teas in English', {'ENGLISH_NAMES': 'DONE', 'GERMAN_NAMES': 'DROPPED'}.get(stage, 'PARTLY'), {'ENGLISH_NAMES': 'All four languages have the English names.', 'GERMAN_NAMES': 'You decided that German keeps its own names.'}.get(stage, 'Done in Spanish and French. The German subagent translated all 28 names.'), 'SAID', A(T['german'])),
            ('Let a second agent check each language', 'DONE' if checked else 'RUNNING', 'The second agents corrected 9 mistakes.' if checked else 'The second agents corrected 6 mistakes in Spanish and French so far.', 'SAID', A(T['check-spanish'], T['check-french']))])
    def dutch_ends(self):
        s = self.sessions['languages']; t = now(); h = s.team['dutch']; h.result(t - 900, max(h.events), '0 texts are missing'); s.report(t, h, 'All 312 texts are in Dutch. The names of the teas are unchanged.'); c = s.helper(t + 800, 'check-dutch', 'Check the Dutch texts', 'Read all 312 Dutch texts beside the English ones. The names of the teas must be in English.'); s.rest(t + 1000)
        c.call(t + 1500, 'Read', file_path=self.folder(SHOP) + '/texts/nl.json'); self.language_board('All four languages are translated, and two are checked. German has translated tea names, although you asked for English ones.', 'Dutch and German are being checked', 'Then all four can be shown'); self.changed()
    def german_checked(self):
        s = self.sessions['languages']; t = now(); h = s.team['check-german']; h.result(t - 800, max(h.events), '312 texts'); s.report(t, h, 'The meaning of all 312 German texts is right. But the names of the 28 teas are translated, and they had to stay in English. I did not change them.'); s.rest(t + 700)
        self.l['stage'] = 'GERMAN_CHECKED'; self.language_board('All four languages are translated, and three are checked. German has translated tea names, although you asked for English ones.', 'Dutch is being checked', 'You decide about the German tea names, then all four can be shown'); self.changed()
    def languages_ask(self):
        s = self.sessions['languages']; t = now(); h = s.team['check-dutch']; h.result(t - 800, max(h.events), '312 texts'); s.report(t, h, 'I read all 312 Dutch texts. 3 had a wrong meaning and I corrected them. All names of teas are in English.')
        w = s.say(t + 700, 'All four languages are translated and checked. One thing is not as you asked: the German shop has German names for the 28 teas. Should I put the English names back?', end=True); s.rest(t + 800); s.live(t + 800, 'idle')
        self.l['stage'] = 'ASKS'; self.language_board('All four languages are translated and checked. The German tea names wait for your decision.', 'It asks whether German gets the English tea names back')
        self.wait(s, 'the German tea names', need('ANSWER', 'Should the German shop get its English tea names back?', 'You had asked for English names, because customers search for them. The German subagent translated all 28.',
            (('Yes, English names', 'The 28 English names come back.'), ('No, keep the German ones', 'Customers who search for the English name find nothing in the German shop.')), 'English names, as you asked for at the start.', 'The German shop keeps its German tea names.', src=s.src(w))); self.overview()
    def names_back(self, yes):
        s = self.sessions['languages']; t = now(); self.l['stage'] = 'ENGLISH_NAMES' if yes else 'GERMAN_NAMES'; self.stand = [x for x in self.stand if not x['headline'].startswith('The German shop got')]   # settled now
        for m in self.store.moments(s.id): m['kind'] == 'BROKE_RULE' and self.store.judge_moment(m['id'], 'SETTLED', s.fold.s['n'])
        if yes:
            n = s.create(t + 1500, 'texts/de.json', C.texts('de'))
            c = s.run(t + 2000, 1, 'Compare both files', 'node tools/texts.js --compare de', '312 of 312 texts, 28 names unchanged, 0 broken links')
            self.moment(s, 'FIXED', 3, 'The German shop has its English tea names back', 'You answered yes', 'The agent put all 28 names back and compared both files.', 'Customers find the teas in the German shop again.', s.src(n, c), 0)
        s.say(t + 3200, 'Finished. ' + ('The German shop has the English tea names again. ' if yes else 'The German tea names stay. ') + 'All four languages are ready.', end=True); s.rest(t + 3300); self.waiting.pop('languages', None)
        self.language_board('All four languages are translated and checked, ' + ('with English tea names everywhere.' if yes else 'and German keeps its own tea names, as you decided.'), 'Finished'); self.overview()

    def names_words(self):
        """An answer in own words, which only a model could carry out."""
        self.l['stage'] = 'OWN_WORDS'; self.language_board(f'All four languages are translated and checked. {NOT_BUILT}', NOT_BUILT)

    # 3. Looks busy, but its steps are refused.
    TRIES = (('Start the test database', 'docker compose up -d test-db'), ('Start the old container', 'docker start ride-diary-test-db'), ('Start the database without Docker', 'pg_ctl -D ./test-data start'), ('Start it as a service', 'sudo service postgresql start'), ('Look for a running container', 'docker ps --all'))
    def rides(self):
        s, m = self.session('old-rides', RIDES, 67, ('src/rides.py', 'src/database.py')), self.m; ask = s.ask(m(67), 'Import my 1,180 old bicycle rides from backup/rides.csv. Try it on the test database first, never on the real one.')
        s.run(m(66), 1, 'Look at the first lines of the backup', 'head -3 backup/rides.csv', 'date,km,minutes,route\n2019-04-02,31.4,96,forest\n2019-04-05,18.0,51,river'); w = s.create(m(59), 'tools/import.py', C.IMPORT)
        read = s.run(m(53), 2, 'Read the backup without a database', 'python3 tools/import.py --only-read', '1180 rides read, 0 lines not understood'); stuck = s.say(m(47), 'The import is ready to be tried. The test database does not run, so I start it.')
        no = [s.refused(m(46 - 3 * i), *self.TRIES[i % 5]) for i in range(15)] + [s.refused(m(.8), *self.TRIES[4])]; s.live(m(67), 'busy')
        self.wait(s, 'the test database for the old rides', need('DO', 'Start the test database for your old rides', 'The import is tried there first, as you asked. A permission rule does not let the agent start it.', if_nothing='No ride is imported.', copy='docker compose up -d test-db', src=s.src(ask, stuck, no[0], no[-1])))
        self.moment(s, 'GOING_IN_CIRCLES', 4, 'The import of old rides tried again and again to start its database, and every try was refused', '"Try it on the test database first"', 'A permission rule refuses every command that starts the database. The agent did not ask you, it only tried other ways.', 'No ride is imported until you start the database or allow the command. Nothing is damaged.', s.src(no[0], no[3], no[-1]))
        self.board(s, 'Old rides', 'The import is written and can read all 1,180 rides, but it cannot be tried without the test database.', thread('Old rides', 'All 1,180 old rides in your diary', 'WAITS_FOR_OWNER', ('The backup can be read: 1,180 rides, no line with a mistake', 'MEASURED', s.src(read)), ('It tries to start the test database. Every try is refused', s.src(no[-1])),
            'Import into the test database, then into the real one', ('Double rides are not looked for yet, so rides that are already in the diary could appear twice.', s.src(w)), (('Read backup', 'DONE', m(66), 'All 1,180 rides can be read.'), ('Test import', 'NOW', m(47), 'It tries to start the test database. Every try is refused.'), ('Real import', 'LATER', None))))
        self.ledger(s, 'Ride Diary is an app that keeps your bicycle rides. This work brings in the rides from the time before the app.', [('Import 1,180 old rides', 'PARTLY', 'The backup can be read. Nothing is imported yet.', 'MEASURED', s.src(read)), ('Try the test database first', 'NOT_STARTED', 'The test database does not run, and the agent may not start it.', 'MEASURED', s.src(no[0]))])
    def rides_try(self, i=0):
        if 'old-rides' in self.halted: return
        self.sessions['old-rides'].refused(now(), *self.TRIES[i % 5]); self.changed(); self.later(45, lambda: self.rides_try(i + 1))

    # 4. Finished: one result checked by a second agent, one that is only claimed.

    # 4. Finished: one result checked by a second agent, one that is only claimed.
    def climb(self):
        s, m = self.session('climb', RIDES, 176, ('src/rides.py', 'src/map.py', 'src/climb.py')), self.m; ask = s.ask(m(176), 'Show how many meters I climbed on each ride. And let me open the map of a saved ride without internet, there is no signal in the forest.')
        s.say(m(175), 'Each ride has a height for every point. I add up all the ways up.'); s.create(m(166), 'src/climb.py', C.CLIMB)
        bumps = s.say(m(165), 'I do not count bumps under 3 meters, because phones measure the height badly.'); test = s.run(m(150), 9, 'Run all tests', 'python3 -m pytest -q', '38 passed in 7.21s'); s.edit(m(122), 'src/map.py', '\ndef draw_map(ride):\n', C.STORED); s.edit(m(121), 'src/map.py', 'tiles = download(area)', 'tiles = saved(area) or save(area, download(area))')
        h = s.helper(m(88), 'check-meters', 'Check the meters', 'Take 40 rides. Calculate the climbed meters with a script of your own and compare them with the app. Do not read src/climb.py before.'); s.rest(m(87.5))
        h.create(m(84), 'check.py', 'import json, sys\n\nrides = json.load(open(sys.argv[1]))\n'); h.run(m(76), 6, 'Compare 40 rides with the app', 'python3 check.py rides.json', '40 rides, 40 within 1 percent, largest difference 4 meters'); s.report(m(73), h, 'I calculated 40 rides with my own script. All 40 agree with the app within 1 percent.')
        w = s.say(m(70), 'Both are finished. Every ride shows its climbed meters, and the map of a saved ride also opens without internet.', end=True); s.rest(m(70)); s.live(m(70), 'idle'); A = [dict(agent='check-meters', t=h.fold.s['last'])]
        self.moment(s, 'DECIDED_ALONE', 3, 'Bumps under 3 meters do not count as climbing', '', 'The agent leaves them out, because phones measure the height badly.', 'A very flat ride can show 0 meters. The limit is one number in src/climb.py.', s.src(bumps))
        self.moment(s, 'FINISHED', 3, 'Each ride shows its climbed meters, and a second agent confirmed 40 rides', '"Show how many meters I climbed on each ride"', 'A second agent calculated 40 rides with its own script, and all agreed within 1 percent.', 'You can trust these numbers. They are in the list of rides now.', A, 2)
        self.moment(s, 'UNPROVEN', 4, 'Saved maps should open without internet, but nobody has tried it', '"Let me open the map of a saved ride without internet"', 'The agent changed how maps are stored and called it finished. Its records show no try without a connection.', 'You could stand in the forest without a map. Try it once at home with the connection switched off.', s.src(ask, w), 2)
        self.board(s, 'Climbed meters and maps', 'The climbed meters are right in 40 of 40 checked rides. Nobody has tried yet whether saved maps open without internet.', thread('Climbed meters', 'Each ride shows how many meters you climbed', 'DONE', ('40 of 40 rides agree with a second calculation', 'MEASURED', A), ('Finished', s.src(w)), risk=('Bumps under 3 meters are left out.', s.src(bumps)), steps=[('Climbed meters', 'DONE', m(166), '40 of 40 rides agree with a second calculation.', ['check-meters'])], helpers=['check-meters']),
            thread('Maps without internet', 'The map of a saved ride opens in the forest', 'DONE', ('It says that saved maps open without internet', 'SAID', s.src(w)), ('It calls this finished. No try without a connection was seen', s.src(w)), 'Try it once with the connection switched off', ('The map could stay empty without a signal.', s.src(w)), [('Saved maps', 'DONE', m(121), 'Built, but nobody has tried it without internet.')]))
        self.ledger(s, 'Ride Diary is an app that keeps your bicycle rides. This work adds the climbed meters and maps that open without internet.', [('Show the climbed meters of each ride', 'DONE', '40 of 40 rides agree with a second calculation.', 'MEASURED', A), ('Open saved maps without internet', 'PARTLY', 'It is built, but nobody has tried it without internet.', 'SAID', s.src(w))], [('Try a saved map with the connection switched off before you rely on it.', s.src(w))])

    # 5. Works while you look, then asks for a permission.
    def level(self):
        s, m = self.session('level-7', GAME, 58, ('src/snail.js', 'levels/06-pond.json', 'src/water.js')), self.m; self.well['level-7'] = 'level 7'; ask = s.ask(m(58), 'Build level 7: a garden at night, where sprinklers switch on and off. The snail must reach the mailbox without getting wet.')
        s.say(m(57), 'I build the garden first, then the sprinklers, then a test player tries the level.'); s.create(m(48), 'levels/07-garden.json', C.GARDEN); s.edit(m(41), 'src/water.js', '    sprinkler.on = true;\n', C.SWITCH)
        s.edit(m(39), 'src/water.js', '    if (sprinkler.on) wet(snail);\n  }\n}\n', '    if (sprinkler.on && near(sprinkler, snail)) wet(snail);\n  }\n}\n' + C.NEAR); first = s.run(m(27), 95, 'Let the test player try level 7 for 20 rounds', 'node tools/player.js --level 7 --rounds 20', '20 rounds, 17 reached the mailbox')
        w = s.say(m(5), 'The level can be won. I let the test player try many more rounds, to find places where nobody can pass.'); run = s.call(m(4.6), 'Bash', command='node tools/player.js --level 7 --rounds 500', description='Let the test player try level 7 for 500 rounds'); s.live(m(58), 'busy')
        self.g = dict(ask=ask, first=first, run=run, w=w); self.level_board('Level 7 can be won. A test player is looking for places where nobody can pass.', 'RUNNING', ('The level can be won: the snail reached the mailbox in 17 of 20 rounds', 'MEASURED', s.src(first)), ('A test player tries 500 rounds, to find hard places', s.src(run)), 'Put it on the test page, so that you can play it')
    def level_board(self, headline, status, settled, doing, then=''):
        """STOPPED: the owner said no, so the level does not go to the test page."""
        s, m = self.sessions['level-7'], self.m; step = dict(RUNNING=2, WAITS_FOR_OWNER=3, STOPPED=3, DONE=4)[status]; said = 'The night garden is built.', 'They switch on and off, and only a near one makes the snail wet.', doing[0] + '.' if step == 2 else settled[0] + '.', 'You said no, so it stays on this computer.' if status == 'STOPPED' else 'It asks whether it may put the level there.' if step == 3 else 'The level is there.' if step == 4 else ''
        steps = [(n, 'DONE' if i < step else ('STOPPED' if status == 'STOPPED' else 'NOW') if i == step else 'LATER', t if i <= step else None, said[i]) for i, (n, t) in enumerate((('Garden', m(57)), ('Sprinklers', m(39)), ('Test rounds', m(27)), ('Test page', s.fold.s['last'])))]
        self.board(s, 'Level 7', headline, thread('Level 7', 'A seventh level to play', status, settled, doing, then, ('The test player is faster than most people, so the level may be harder than its numbers say.', s.src(self.g['w'])), steps))
        self.ledger(s, 'Snail Mail is a small browser game. A snail carries letters through gardens. This work adds the seventh level.', [('Build level 7, a garden at night with sprinklers', dict(DONE='DONE', STOPPED='PARTLY').get(status, 'RUNNING'), settled[0] + '.', settled[1], settled[2])])
    def level_found(self):
        s, t = self.sessions['level-7'], now(); n = s.result(t, self.g['run'], '500 rounds, 431 reached the mailbox\n69 rounds stopped at x=31: the sprinkler is off for only 1 second'); s.say(t + 300, 'The second sprinkler leaves only 1 second to pass. I give the snail more time there.')
        fix = s.edit(t + 900, 'levels/07-garden.json', '    { "x": 31, "on": 4, "off": 1 }', '    { "x": 31, "on": 3, "off": 2 }'); self.g.update(fix=fix, run=s.call(t + 1500, 'Bash', command='node tools/player.js --level 7 --rounds 500', description='Let the test player try level 7 for 500 rounds again'))
        self.moment(s, 'FOUND', 3, 'One sprinkler in level 7 was too fast, and 69 of 500 rounds ended there', '', 'The agent gave the snail 2 seconds instead of 1 and tests again.', 'Nothing to do.', s.src(n, fix))
        self.level_board('One sprinkler in level 7 was too fast. It is slower now and is being tested again.', 'RUNNING', ('The snail reached the mailbox in 431 of 500 rounds. One sprinkler was too fast', 'MEASURED', s.src(n)), ('The sprinkler is slower now, and 500 new rounds are running', s.src(fix)), 'Put it on the test page, so that you can play it'); self.changed()
    def level_asks(self):
        s, t = self.sessions['level-7'], now(); n = s.result(t, self.g['run'], '500 rounds, 494 reached the mailbox'); w = s.say(t + 300, 'Now the snail reaches the mailbox in 494 of 500 rounds. I put the level on the test page, so that you can play it.')
        p = s.call(t + 700, 'Bash', command='git push origin level-7:test-page', description='Put level 7 on the test page'); s.live(t + 700, 'waiting', p); self.g['n'] = n
        self.level_board('Level 7 is finished: the snail reaches the mailbox in 494 of 500 rounds. It asks to put it on the test page.', 'WAITS_FOR_OWNER', ('The snail reached the mailbox in 494 of 500 rounds', 'MEASURED', s.src(n)), ('It asks to put the level on the test page', s.src(p)), 'You play it')
        self.wait(s, 'a permission for level 7', need('ALLOW', 'May it put level 7 on the test page?', 'The level is finished and tested. The test page has its own address, players of the real game do not see it.', (('Allow', 'You can play the level a minute later.'), ('Deny', 'The level stays on this computer.')), if_nothing='The level stays on this computer, and the agent waits.', src=s.src(w, p))); self.overview()
    def level_answer(self, yes):
        s, t = self.sessions['level-7'], now(); p = s.waits; self.waiting.pop('level-7')
        if yes: s.result(t, p, 'To snail-mail.git\n * [new branch]  level-7 -> test-page', permissionDecision=dict(source='user_temporary'))
        else: s.result(t, p, "The user doesn't want to proceed with this tool use. The tool use was rejected.", True, toolDenialKind='user-rejected', permissionDecision=dict(source='user_reject'))
        w = s.say(t + 900, 'Level 7 is on the test page.' if yes else 'I leave the level on this computer.', end=True); s.rest(t + 1000); s.live(t + 1000, 'idle'); end = 'Level 7 is finished and on the test page' if yes else 'Level 7 is finished, and it stays on this computer as you decided'
        self.level_board(end + '. The snail reaches the mailbox in 494 of 500 rounds.', 'DONE' if yes else 'STOPPED', ('The snail reached the mailbox in 494 of 500 rounds', 'MEASURED', s.src(self.g['n'])), ('Finished' if yes else 'You said no, so it stays on this computer', s.src(w)), '' if yes else 'Tell it what to do instead'); self.moment(s, 'FINISHED', 4, end, 'You allowed it' if yes else 'You said no', 'The agent ' + ('put it on the test page.' if yes else 'did not send anything.'), 'You can play it now.' if yes else 'Nothing left this computer.', s.src(p, w), 0); self.overview()

    # 6. Finishes while you look.
    def saves(self):
        s, m = self.session('saved-games', GAME, 36, ('src/save.js', 'src/start.js')), self.m; self.well['saved-games'] = 'the repair of saved games'; ask = s.ask(m(36), 'Players lose their saved game when I publish an update. Fix it, this must never happen again.')
        s.result(m(34.9), s.call(m(35), 'Grep', pattern='localStorage'), 'src/save.js:6'); why = s.say(m(31), 'Found the reason: the name of the saved game holds the version of the game. After each update the game looks for a new name and finds nothing.')
        bad = s.run(m(26), 5, 'Run all tests', 'npm test', 'Exit code 1\nold save after an update: expected level 5, got level 1\nTests: 1 failed, 23 passed', True); s.edit(m(20), 'src/save.js', "import { VERSION } from './version.js';\n", "const KEY = 'save';")
        for i in (19.8, 19.6): s.edit(m(i), 'src/save.js', '  const key = `save-${VERSION}`;\n', '')
        s.edit(m(19.4), 'src/save.js', 'setItem(key', 'setItem(KEY'); s.edit(m(19.2), 'src/save.js', '  return JSON.parse(localStorage.getItem(key))', '  moveOldSaves();\n  return JSON.parse(localStorage.getItem(KEY))'); fix = s.edit(m(19), 'src/save.js', '|| EMPTY;\n}\n', '|| EMPTY;\n}\n' + C.OLD_SAVES)
        good = s.run(m(12), 5, 'Run all tests', 'npm test', 'Tests: 24 passed'); run = s.call(m(1.2), 'Bash', command='node tools/old-saves.js --all', description='Open saved games of all 9 earlier versions'); s.live(m(36), 'busy'); self.a = dict(ask=ask, bad=bad, fix=fix, run=run)
        self.moment(s, 'FOUND', 3, 'Players lost their game because its name held the version number', '"Fix it"', 'After each update the game looked for a new name and found nothing. The name is fixed now, and old games are moved to it.', 'Nothing to do.', s.src(why, bad, fix))
        self.saves_board('The reason for lost games is found and repaired. Saved games of all 9 earlier versions are being tried.', 'RUNNING', ('The reason is found and repaired, and all 24 tests pass', s.src(good)), ('Saved games of all 9 earlier versions are being opened', s.src(run)), 'It can go into the next update', s.src(why, fix))
    def saves_board(self, headline, status, settled, doing, then, why):
        s, m = self.sessions['saved-games'], self.m; done = status == 'DONE'
        self.board(s, 'Saved games', headline, thread('Saved games', 'Updates that keep saved games', status, (settled[0], 'MEASURED', settled[1]), doing, then, ('Players only get this repair with your next update.', why), (('Find reason', 'DONE', m(35), 'The name of a saved game held the version of the game.'), ('Repair', 'DONE', m(19), 'The name never changes now, and all 24 tests pass.'), ('Old versions', 'DONE' if done else 'NOW', m(1.2), 'Saved games of all 9 earlier versions open again.' if done else 'Saved games of all 9 earlier versions are being opened.'))))
        self.ledger(s, 'Snail Mail is a small browser game. A snail carries letters through gardens. This work stops players from losing their saved game.', [('Players must not lose their saved game after an update', 'DONE' if done else 'RUNNING', settled[0] + '.', 'MEASURED', settled[1])])
    def saves_end(self):
        s, t = self.sessions['saved-games'], now(); n = s.result(t, self.a['run'], 'version 1 to 9: 9 saved games opened, 0 lost'); w = s.say(t + 400, 'Finished. Saved games of all 9 earlier versions open again, and no future update can lose them for this reason.', end=True); s.rest(t + 500); s.live(t + 500, 'idle'); self.well.pop('saved-games')
        self.saves_board('Finished. Saved games of all 9 earlier versions open again after an update.', 'DONE', ('Saved games of all 9 earlier versions open again', s.src(n)), ('Finished', s.src(w)), 'It goes to the players with your next update', s.src(self.a['fix']))
        self.moment(s, 'FINISHED', 4, 'Players no longer lose their saved game after an update', '"This must never happen again"', 'The name of the saved game no longer holds the version. Saved games of all 9 earlier versions were opened.', 'Players get it with your next update.', s.src(self.a['bad'], self.a['fix'], n), 1); self.overview()

    # 7. Works all the time and needs nothing.
    def planets(self):
        s, m = self.session('planets', SKY, 49, ('src/sky.js', 'src/page.js')), self.m; self.well['planets'] = 'the planets'; ask = s.ask(m(49), 'Show the planets too, with their names. Compare their places with the star calendar.')
        s.say(m(48), 'I calculate where each planet stands, then I draw it like a star, with its name.'); found = s.create(m(40), 'src/planets.js', C.PLANETS)
        s.edit(m(31), 'src/page.js', "import { visible } from './sky.js';\n", "import { planets } from './planets.js';\nimport { visible } from './sky.js';\n"); drawn = s.edit(m(30), 'src/page.js', C.STARS_DRAWN, C.STARS_DRAWN + C.PLANETS_DRAWN)
        good = s.run(m(22), 6, 'Run all tests', 'npm test', 'Tests: 31 passed'); run = s.call(m(1.6), 'Bash', command='node tools/calendar.js --evenings 365', description='Compare the planets with the star calendar for 365 evenings'); s.live(m(49), 'busy')
        self.board(s, 'Planets', 'The five planets are drawn with their names. Their places are being compared with the star calendar.', thread('Planets', 'The planets above your town, with their names', 'RUNNING', ('Five planets are drawn, and all 31 tests pass', 'MEASURED', s.src(good)), ('Their places are being compared with the star calendar', s.src(run)), 'It can go onto the page', ('Close to the horizon a planet can stand a little higher than drawn.', s.src(found)),
            (('Find planets', 'DONE', m(40), 'The page knows where five planets stand at each hour.'), ('Draw them', 'DONE', m(30), 'Each planet has its name beside it.'), ('Star calendar', 'NOW', m(1.6), 'The places of 365 evenings are being compared.'))))
        self.ledger(s, 'Night Sky is a page that shows the stars above your town. This work adds the planets.', [('Show the planets with their names', 'DONE', 'Five planets are drawn with their names.', 'MEASURED', s.src(drawn, good)), ('Compare their places with the star calendar', 'RUNNING', '365 evenings are being compared.', 'MEASURED', s.src(run))])

    PROJECTS = {SHOP: ('Kettle & Leaf', 'A small online shop for tea.', 'The shop sells in English. Gift vouchers and four more languages come next.', 'Publish the shop with the vouchers and the new languages.'),
        RIDES: ('Ride Diary', 'An app that keeps your bicycle rides.', 'Rides, maps and climbed meters work. The 1,180 rides from before the app are not imported yet.', 'Start the test database.'),
        GAME: ('Snail Mail', 'A small browser game in which a snail carries letters through gardens.', 'Six levels are public. Level 7 is new.', 'Play level 7, then publish it.'),
        SKY: ('Night Sky', 'A page that shows the stars above your town.', 'The stars are there. The planets are new.', 'Look at the planets on a clear evening.')}
    GOALS = {'vouchers': 'Sell gift vouchers in the shop', 'languages': 'Offer the shop in four more languages', 'old-rides': 'Bring in the 1,180 old rides', 'climb': 'Show how many meters each ride climbed', 'level-7': 'Build level 7, a garden at night', 'saved-games': 'Never lose a saved game again', 'planets': 'Show the planets with their names'}
    def projects(self):
        """The main tasks of each project, made from the notes about its sessions. A session that was started on the page has no such notes: its task is what it was asked."""
        for folder, (name, about, stands, then) in self.PROJECTS.items():
            ids, tasks, homes, newest, begun = {}, [], {}, None, {}
            for s in self.sessions.values():
                if s.folder != self.folder(folder): continue
                b = self.store.note(s.id, 'BOARD') or {}; threads = b.get('threads', []); asks = [e for e in s.events.values() if e['k'] == R.ASK]; items, steps = [], []
                if not b and not asks: continue
                if not b: newest = s.id
                for e in asks: k = f's{len(ids)}r1'; ids[k] = dict(work=s.id, ask=e['n'], t=e['t']); items.append(k)
                for x in [x for t in threads for x in t['steps']]:
                    k = f's{len(ids)}h1'; ids[k] = dict(work=s.id, helpers=x['helpers']); steps.append(dict(name=x['name'], result=x['result'], state=x['state'], helpers=[k])); begun[k] = x.get('began')
                tasks.append(dict(id=f't{len(tasks) + 1}', name=self.GOALS.get(s.id) or R.cut(asks[0]['text'].split('\n')[0], 70), outcome=b.get('headline') or 'Your words arrived, but this demo has no agent that works on them.', state='DONE' if steps and all(x['state'] == 'DONE' for x in steps) else 'WORKING', needs='', items=items, steps=steps)); homes.update({h: [tasks[-1]['id']] for t in threads for h in t['helpers']})
            key = (projects.of_folder(self.folder(folder)) or {}).get('key') or self.folder(folder); before = {(t['id'], x['name']): x for t in (self.store.note(key, 'TASKS') or {}).get('tasks', []) for x in t['steps']}
            for t in tasks:   # when a step was finished: while the page was open, as projects.ended() says it, or before, when the next one began
                for x, z in zip(t['steps'], [*t['steps'][1:], None]):
                    y = before.get((t['id'], x['name'])); seen = x['state'] == 'DONE' and (y.get('seen') or y['state'] != 'DONE' and now() if y else z and begun[z['helpers'][0]] or begun[x['helpers'][0]])
                    if seen: x['seen'] = seen
            self.store.set_note(key, 'TASKS', now(), 0, dict(name=name, about=about, now=stands, next=then, lead=newest, ids=ids, tip=[], tasks=tasks, homes=homes, rules=projects.RULES))

    # -- while the page is open ----------------------------------------------------
    BEATS = (14, 'saves_end'), (26, 'level_found'), (48, 'level_asks'), (66, 'dutch_ends'), (84, 'german_checked'), (108, 'languages_ask')
    OF = dict(saves_end='saved-games', level_found='level-7', level_asks='level-7', dutch_ends='languages', german_checked='languages', languages_ask='languages')
    def play(self, app):
        """Adds the new records at their time. The clock starts when the first page is there."""
        self.wake = app.wake.set; self.goes_on('old-rides', 20, self.rides_try); began = False
        while not app.stopping:
            if app.pages and not began:
                began = True
                for seconds, act in self.BEATS: self.later(seconds, lambda act=act: self.OF[act] in self.halted or getattr(self, act)())
            self.clock.run(blocking=False); time.sleep(.2)

    def begin(self, folder, text, sent):
        """A new session, started on the page."""
        i = 1 + sum(x.startswith('new-') for x in self.sessions); s = self.sessions[f'new-{i}'] = Session(self.root, f'new-{i}', folder, now()); s.ask(now(), text); s.live(now(), 'idle')
        s.say(now() + 600, NO_MODEL, end=True); s.rest(now() + 700); sent.update(state='RUNNING', work=s.id, why='It runs, and it has your words.', message=dict(state=D.DELIVERED, why=None), t=now()); self.changed()
    def halt(self, s, sent):
        """The turn is stopped, as with Esc in its window. What the story had planned for this session does not happen any more."""
        s.interrupted(now()); s.live(now(), 'idle'); self.halted.add(s.id); self.well.pop(s.id, None); [h.interrupted(now()) for h in s.team.values() if h.fold.s['turn_ended'] is None]; sent.update(state=D.DELIVERED, why='It stopped and waits for your next message.', t=now()); self.changed()
    def stop_team(self, s, words):
        """The session ends its subagents, or the one that is named, because the owner asked for it with the words that the page offers. False when that is not so, or none of them runs."""
        going = [h for h in s.team.values() if h.fold.s['turn_ended'] is None and (M.TELL in words or f'Stop the subagent "{h.title}".' in words)]; t = now()
        if not going: return False
        for h in going:
            n = s.call(t, 'TaskStop', task_id=h.agent); h.write(t, 'user', message=dict(role='user', content=[dict(type='text', text='[Request interrupted by user]')]))
            s.result(t, n, f'Successfully stopped task: {h.agent}', data=dict(message=f'Successfully stopped task: {h.agent}', task_id=h.agent, task_type='local_agent'))
        s.say(t + 600, 'I stopped ' + (f'"{going[0].title}"' if len(going) == 1 else f'the {len(going)} subagents') + '. What was finished before stays as it is.', end=True); s.rest(t + 700); s.live(t + 700, 'idle'); self.halted.add(s.id); all(h.fold.s['turn_ended'] for h in s.team.values()) and self.well.pop(s.id, None); self.overview(); return True
    def receive(self, b, sent):
        """An answer or a message from the page. It goes into the records of the invented session, as a real one would."""
        try:
            self.take(b, sent)
        except D.Refused as e: sent.update(state=D.REFUSED, why=str(e))
        except (KeyError, TypeError, IndexError, ValueError) as e: sent.update(state=D.REFUSED, why=f'This answer cannot be read: {type(e).__name__}.')
    def take(self, b, sent):
        s = self.sessions[b['work']]; kind = b['kind']; end = lambda state, why: sent.update(state=state, why=why, t=now())
        if kind == D.MESSAGE and s.waits: return end(D.REFUSED, 'It asks something now. Answer that first, then send your message.')
        if (kind == D.MESSAGE) == bool(s.waits) or s.waits and b.get('n') != s.waits: return end(D.REFUSED, 'It does not wait for this any more.')
        if kind == D.MESSAGE:
            words = D.clean(b['text']); busy = s.fold.s['turn_ended'] is None; s.ask(now(), words)
            if 'languages' in self.waiting and s.id == 'languages' and ('Yes, English names' in words or 'No, keep the German ones' in words): self.names_back('Yes, English names' in words)
            elif self.stop_team(s, words): pass
            else:
                if s.id == 'languages' and self.waiting.pop(s.id, None): self.names_words()
                s.say(now() + 600, NO_MODEL, end=not busy); busy or (s.rest(now() + 700), s.live(now() + 700, 'idle')); self.overview()
        elif kind == D.PERMISSION: self.level_answer(b['allow'] is True)
        else:
            a = b['answers'][0]; labels = [o['label'] for o in s.events[s.waits]['questions'][0]['options']]; words = D.clean(a.get('text') or '')
            label = next((l for l in labels if l.lower() == words.lower().rstrip('.!')), None) if words else labels[a['options'][0] - 1]
            self.voucher_answer(label) if label else self.voucher_words(words)
        end(D.DELIVERED, 'It is in the records of the invented session. This is a demo, so no real agent got it.')

# -- the program -------------------------------------------------------------------

class DemoApp(App):
    """The real program. Only what would need a model, tmux or a real session is replaced."""
    def __init__(self, root, url=''):
        store = Store(); self.story = Story(root, store); super().__init__(Home(root, store), store, url, opener=False); self.home.timer = self.home.asks = None; self.machine = 'demo'; self.sent = {}; self.told = None
    def tick(self):
        super().tick()
        if self.told != self.story.valid:   # the code of the vouchers is another one now
            self.told = self.story.valid; self.codes.held.clear()   # and it is read again at once, so that no sentence is ahead of it
            for g in self.groups()[0]: self.describe(g['key'])
    def build(self): return dict(super().build(), demo='This is a demo. The projects, the agents and the numbers are invented, and the notes were written by hand.')
    def describe_task(self, g, t, d, rev, ahead=False):
        """What the small model would say about the code of a task. Here it was written by hand."""
        if t['works'][0] not in C.SAYS: return   # a session that was started on the page changes no code
        about, *says = C.says(t['works'][0], self.story.valid); ids = {(x['file'], x['name']): x['id'] for x in self.codes.pieces(d['files'])}
        self.store.set_note(g['key'], 'CODE:' + t['id'], now(), 0, dict(about=about, main=[dict(id=ids[file, name], say=say, lines=[]) for file, name, say in says if (file, name) in ids], rev=rev, made=now(), form=FORM))
    def ways(self, w):
        no = 'This is a demo. Here only the sessions in tmux can be answered.'; more = dict(stop=M.stopping(w, None if w['tmux'] else no), carry_on=dict(can=False, why=no, what=None, running=None), open=None)
        kinds = {S.QUESTION: [D.OPTION, D.TEXT], S.PERMISSION: [D.PERMISSION]}.get(w['decision']['need'], [D.MESSAGE])
        return dict(way=D.TMUX, why=None, kinds=kinds, look=False, **more) if w['tmux'] else dict(way=D.COPY_ONLY, why=no, kinds=[], look=False, **more)
    def actions(self):
        """Nothing here may reach a real session or start a program: what does so in Agentview is replaced or left out."""
        a = super().actions(); a['read'].update({'/read/sending': self.sending, '/read/on-screen': lambda q: {}, '/read/folders': lambda q: dict(folders=[]), '/read/window': lambda q: dict(lines=None, wide=0, mark=None, session=None, why='This is a demo. Here the window of a real session would stand, and you could type in it.')})
        a['do'].update({'/do/send': self.send, '/do/start': self.start, '/do/stop-turn': self.stop_turn, '/do/keys': self.no, '/do/picture': self.no, '/do/carry-on': self.no, '/do/notify-try': self.no, '/do/notifier': self.no, '/do/small-model': self.no, '/do/opener': self.no}); return a
    def sending(self, q):
        if q['id'] not in self.sent: raise NotThere(q['id'])
        return self.sent[q['id']]
    def no(self, b): raise ValueError('This is a demo. This press does nothing here.')
    def start(self, b):
        try: id, text = str(b['id']), D.clean(b.get('text') or '')
        except D.Refused as e: raise ValueError(str(e))
        places = {self.story.folder(x) for x in self.story.PROJECTS}
        if b['folder'] not in places or not text: raise ValueError('This cannot be started.')
        if id not in self.sent: self.sent[id] = dict(id=id, state='STARTING', why=None, work=None, open=None, message=None, folder=b['folder'], t=now()); self.story.later(1, lambda: self.story.begin(b['folder'], text, self.sent[id]))
        return self.sent[id]
    def stop_turn(self, b):
        id = str(b['id'])
        if b['work'] not in self.story.sessions: raise ValueError('This cannot be stopped.')
        if id not in self.sent: self.sent[id] = dict(id=id, state=D.SENDING, why=None, t=now()); self.story.later(1, lambda: self.story.halt(self.story.sessions[b['work']], self.sent[id]))
        return self.sent[id]
    def send(self, b):
        id = str(b['id'])
        if b['kind'] not in D.KINDS or b['work'] not in self.story.sessions or not self.story.sessions[b['work']].tmux: raise ValueError('This cannot be sent.')
        if id not in self.sent: self.sent[id] = dict(id=id, state=D.SENDING, why=None, t=now()); self.story.later(1, lambda: self.receive(b, self.sent[id]))
        return self.sent[id]
    def receive(self, b, sent):
        """The log of what was sent is the same as in a real sending. From it the page knows who answered."""
        self.story.receive(b, sent); said = b.get('text') or ('allow' if b.get('allow') else 'deny') if b['kind'] != D.OPTION and 'answers' not in b else json.dumps(b['answers'])
        self.store.log('SEND', act=dict(id=sent['id'], work=b['work'], kind=b['kind'], n=b.get('n'), agent=b.get('agent') or '', said=said, state=sent['state']))
    def ask(self, b):
        q = str(b['question']).strip()[:1000]; sid = b.get('id')
        if sid: sid = self.find(sid)['id']
        of = {sid} if sid else {w['id'] for w in self.about(b.get('project'))}
        i = str(len(self.answers) + 1); self.answers[i] = dict(question=q, t=now(), **self.prepared(q, of)); return dict(ask=i)
    def prepared(self, q, of):
        """Three questions can be answered from the notes alone. For all others a model would have to read the records."""
        found = [(s.id, m) for s in self.story.sessions.values() if s.id in of for m in self.store.moments(s.id)]; words = q.lower()
        fits = [(kinds, none) for test, kinds, none in ((r'without asking|decide|by (it|them)sel|why .*(translat|name)', ('BROKE_RULE', 'DECIDED_ALONE', 'BEYOND_REQUEST'), 'The notes name no choice that went beyond your words.'), (r'prove|proof|sure|tested', ('UNPROVEN',), 'The notes name nothing that is claimed without a record.'),
                                                        (r'since|done|happened|finished', ('FINISHED', 'FIXED', 'FOUND', 'BROKE_RULE', 'UNPROVEN', 'GOING_IN_CIRCLES'), 'No turning point was noted yet.')) if re.search(test, words)]
        if fits:
            place = lambda s: self.story.PROJECTS[os.path.basename(self.story.sessions[s].folder)][0]
            most = lambda xs: sorted(xs, key=lambda x: (-x[1]['matters'], -x[1]['t'])); of_each = [most(x for x in found if x[1]['kind'] in kinds and x[1].get('verdict') != 'SETTLED') for kinds, _ in fits]; first = [xs[0] for xs in reversed(of_each) if xs]   # every part of the question gets an answer
            ms = first + [x for x in most(x for xs in of_each for x in xs) if x not in first]; ms = [x for i, x in enumerate(ms) if x not in ms[:i]][:4]
            bases = {'SAID' if m['kind'] in ('UNPROVEN', 'DECIDED_ALONE') else 'MEASURED' for _, m in ms}   # with both kinds in one answer neither word is true for all of it
            src = [dict(e, work=s) for s, m in ms for e in self.evidence(dict(id=s, src=json.dumps(m['src'])))['records']][:10]
            return dict(state='ANSWERED', answer=' '.join(f"{place(s)}: {m['headline']}. {m['did'] if len(ms) < 3 else ''}".strip() for s, m in ms) or fits[0][1], basis=bases.pop() if len(bases) == 1 else None, src=src, not_known='This answer was prepared for the demo.')
        return dict(state='FAILED', why='this is a demo without a model. Prepared are: "What have you done since my last message?", "What is not proven yet?" and "What did you decide without asking me?"')

def demo(a):
    from .opener import open_page
    from .server import Server
    with tempfile.TemporaryDirectory(prefix='agentview-demo-') as root:
        app = DemoApp(root)
        def stop(*_): app.stopping = True; app.wake.set()
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(s, stop)   # also when the terminal window is closed: the folder must go
        try: server = Server(a.port or PORT, app, app.actions())
        except OSError as e:
            if a.port: say(f'Port {a.port} cannot be used: {e.strerror}.'); return 2
            server = Server(0, app, app.actions())
        url = f'http://127.0.0.1:{server.port}/'; app.tick()
        for g in app.groups()[0]: app.describe(g['key'])
        for f in (server.serve_forever, lambda: app.story.play(app)): threading.Thread(target=f, daemon=True).start()
        say(f'The demo of Agentview runs: {url}', 'All work in it is invented. It reads none of your sessions and asks no model.', 'New things happen in the first two minutes after the page is open. Stop it with Ctrl+C.')
        if not a.no_open and open_page(url) == 'NO_BROWSER': say('No browser was found. Open the address above yourself.')
        app.run()
    return 0
