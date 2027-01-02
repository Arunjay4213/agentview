"""The running program: reads, thinks, and keeps one JSON picture ready for the page."""
import functools
import http.client
import json
import os
import platform
import re
import threading
import time
import traceback

from . import code, tidy
from . import codeview
from . import deep
from . import kin
from . import looks
from . import manage
from . import notify
from . import remote
from . import projects
from . import records as R
from . import server
from . import state as S
from . import times
from . import view
from .codeview import CodeView, file_sig, sig_of
from .mind import NEED_RULES, SETTLED, STOPS_NOTHING, WAITS_ELSEWHERE, about_tokens, likeness, long_words, news as is_news, of_this_session, standing, waits
from .opener import Opener, open_page
from .redact import MARK, redact
from .private import left_out, named_out, state_dir
from .sources import Home, of_all, reason
from .store import LOST, NotThere, open_store, trouble
from .things import PAPER, PICTURE, Things
from .thinker import answers, around, asked_at, closed, need_key, own

DAY_MS = 24 * 3600_000

# What became of a question at the other session that perhaps asks it. See stands()
ASKS, WENT_ON, SILENT, AWAY = 'ASKS', 'WENT_ON', 'SILENT', 'AWAY'
# Where a question of the notes stands on the page. See place()
OPEN, PUT_AWAY, CAN_WAIT, NOT_HERE = 'OPEN', 'PUT_AWAY', 'CAN_WAIT', 'NOT_HERE'

PLAIN = set('the and for with from into its all are was new not one two that this then than has have your you out off per via task work step write made make add done file doc readme status note index'.split())
def rare(text):
    """The words that can tell one task from another, without their endings: drafts, drafted -> draft."""
    return {re.sub(r'(?<=\w{3})(?:s|ed|ing)$', '', x) for x in re.findall(r'[a-z0-9]{2,}', (text if isinstance(text, str) else ' '.join(text)).lower())} - PLAIN

def spans(times):
    """Joins overlapping times. The last number says whether work still goes on."""
    out = []
    for a, b, on in sorted(times):
        if out and a <= out[-1][1] + 60_000: out[-1][1] = max(out[-1][1], b); out[-1][2] |= int(on)
        else: out.append([a, b, int(on)])
    return out

AFTER_ERROR = {'authentication_failed': 'Claude is signed out. Type /login in the window of this session, then send "go on".',   # what the owner can do after an error that does not go away by itself
               'rate_limit': 'The usage limit is reached. Send "go on" when it has ended.'}

class App:
    def __init__(self, home=None, store=None, url='', thinker=None, remotes=(), opener=True):
        self.zone = None; self.called = {}; self.linked = {}; self.papers_ = {}; self.writers_ = {}; self.tests = {}; self.store = store or open_store(os.path.join(state_dir(), 'agentview.db')); self.shown = {x['id']: x for x in self.store.get('waited') or []}
        self.home = home or Home(store=self.store); self.url = url; self.thinker = thinker; self.remotes = list(remotes)
        self.things = Things(self.store, self.find, self.ask_other)
        if thinker: thinker.files, thinker.describe = self.files_named, self.describe; thinker.model.state = self.model_state()
        self.home.timer, self.home.asks = manage.D.blocks_itself, manage.D.asks; self.ahead = set()
        self.codes = CodeView(self.store, self.home); self.far = {}   # far: (machine, project, task) -> (when, its answer about the code there)
        self.machine = platform.node().split('.')[0] or 'this machine'
        saved = self.store.get('opener') or {}
        self.leaves = 0; self.tidied = False; self.opener = Opener(**saved) if saved else Opener(); self.may_open = opener
        self.notify_trouble = None; self.notifier = notify.Notifier(**self.store.get('notifier') or {})
        self.read = threading.Event(); self.read.set()   # not set from the start of run() until all open sessions are read once. A press waits for it
        self.news = threading.Condition(); self.version = 0; self.body = '{}'; self.pages = 0; self.pages_left = 0
        self.open_at = {}; self.sizes = {}; self.rested = 0; self.pruned = 0; self.answers = {}; self.projects_now = []; self.focus = ('', 0); self.wake = threading.Event(); self.stopping = False; self.works = []; self.problem = None
        self.failed = {}; self.looks = 0; self.unread_why = None; self.loop = None; self.names_left = 0; self.unnamed = []; self.coded = {}; self.tasked = {}; self.coding = threading.Lock(); self.sorted = (None, None)   # failed: what one part of the picture is without -> (the error, the number of the look). coded, tasked: see code_of() and task()

    # -- the loop ----------------------------------------------------------
    def run(self):
        self.read.clear()
        with self.news: self.body = json.dumps(dict(works=[], reading=1)); self.version += 1; self.news.notify_all()   # the page can say at once that it reads
        while not self.stopping:
            t, used = time.time(), time.thread_time()
            try: self.tick(); self.problem = None
            except Exception as e:   # the last net: here nothing goes on until it is over, and the page says so. What concerns one session only is caught where the sessions are gone through
                same = self.problem; self.problem = trouble(e, self.store.path)
                if self.problem != same: traceback.print_exc()   # once, and not every second
                with self.news:   # the page keeps its last picture and says what is wrong
                    self.unread_why = self.troubles(); self.body = json.dumps(dict(json.loads(self.body), problem=self.unread_why), ensure_ascii=False); self.version += 1; self.news.notify_all()
            busy = self.pages > 0 or any(w['decision']['state'] in S.ACTIVE for w in self.works)
            took = max(time.time() - t, 5 * (time.thread_time() - used))   # it rests as long as it took, and never uses more than a fifth of one core. Not five times as long as it took: on a busy computer that is mostly waiting, and the page would stay behind for a quarter of a minute
            if self.home.unread: continue   # the first reading goes on at once
            self.rested = time.time() + took; self.wake.wait(max(1.0 if self.pages else 2.0 if busy else 4.0, took)); self.wake.clear()

    def apart(self, without, do):
        """Runs one part of the picture. When it fails, only this part is missing, and the page says what it is `without`."""
        try: out = do(); self.failed.pop(without, None); return out
        except Exception as e:
            if of_all(e): raise
            if without not in self.failed: traceback.print_exc()   # once, and not every second
            self.failed[without] = (e, self.looks)
    MOST_TROUBLES = 3
    def troubles(self):
        """What the page has to say about records that could not be read, or None."""
        if self.problem: return self.problem
        out = self.home.trouble() + [f'{r.machine}: {x}' for r in self.remotes if r.reach == remote.HERE for x in r.trouble] + [f'{without}: {reason(e)}' for without, (e, _) in self.failed.items()]; aside = self.store.get('put aside')
        if aside and (not aside['told'] or time.time() - aside['told'] < 600):   # said once: until a page was open for ten minutes
            if self.pages and not aside['told']: self.store.set('put aside', dict(aside, told=time.time()))
            out.insert(0, LOST.format('of Agentview ', aside['file']) + {S.ON: '', S.OFF: '. The small model is off until you switch it on in "Settings"', S.NOT_ASKED: '. The small model gets nothing before you have answered the question about it again'}[self.model_state()])
        return '. '.join(out[:self.MOST_TROUBLES] + [f'{len(out) - self.MOST_TROUBLES} more could not be read'] * (len(out) > self.MOST_TROUBLES)) or None

    def tick(self):
        self.loop = threading.get_ident(); self.names_left, self.unnamed = .3, []   # seconds for reading names before this picture, and the sessions that wait for it, see named()
        self.looks += 1; self.failed = {k: x for k, x in self.failed.items() if x[1] >= self.looks - 2}   # what is not tried any more, such as a session that went away, is not named any more
        try: self.go_through()
        finally: self.loop = None
    def go_through(self):
        self.zone = times.use(self.store.get('zone')); self.home.scan(); self.leave(); works = []
        for p in self.home.pictures(): works.append(dict(p, machine=self.machine, local=True, reach='HERE'))
        for r in self.remotes: works += self.apart(f'{r.machine} is left out', r.pictures) or []
        self.works = works = kin.join([w for w in works if w['local'] or not named_out(w['folder'])], self.store)   # `named_out`: what the owner left out here is not shown from another computer either
        if self.thinker: self.thinker.model.state = self.model_state()   # `agentview set` writes it from outside
        if self.thinker and not self.home.unread:
            self.thinker.focus = (self.focus[0], self.focus[1] * 1000); self.thinker.model.parallel = self.store.get('model processes') or 2
            sid, agent = (self.focus[0].split('/') + [''])[:2]; w = next((w for w in works if w['id'] == sid), None) if agent and time.time() - self.focus[1] < 180 else None
            extra = deep.sub(w, agent) if w else None   # a helper that the owner has open gets notes of its own
            self.apart('The short sentences are not written now', lambda: self.thinker.consider(([extra] if extra else []) + works, page_open=self.pages > 0))
        working = any(w['decision']['state'] in S.ACTIVE for w in works)
        now = self.home.now(); before = self.opener.saved()
        connected = self.pages > 0 or time.time() - self.pages_left < 5   # a page that reloads is not gone
        if self.opener.step(now, working, connected) and self.may_open: self.store.log('OPEN', result=open_page(self.url))
        if self.opener.saved() != before: self.store.set('opener', self.opener.saved())
        self.publish()
        if self.home.unread: return
        manage.D.old_pictures(self.store)
        if not self.tidied: self.tidied = True; tidy.begin(self.store, lambda: self.stopping, self.codes.raw)
        self.read.set(); self.read_ahead(self.unnamed + [w['id'] for w in works if w['local'] and w['alive'] and own(w)])   # after the picture, which must not wait for it
        if not self.home.moment: self.apart('Notices on this computer do not work now', lambda: self.tell(now)); self.apart('The newest code of the tasks is not read now', lambda: self.codes.look(self.works))

    def stuck(self):
        """{reason: {project, title}} for every open session that cannot go on without the owner. The usage limit is not among them: nobody can do anything about it."""
        named = {i: p['name'] for p in self.projects_now for i in p['works']}; works = {w['id']: w for w in self.works}; out = {}
        for x in self.shown.values():
            if not x.get('blocks') or x['work'] not in works or x.get('put'): continue   # put: by the owner, also together with its task
            w = works[x['work']]; why = w['decision']['why'] if w['decision']['state'] == S.HIT_ERROR else ''
            if why == S.LASTING['rate_limit']: continue
            login = why == S.LASTING['authentication_failed']   # one login serves all sessions of a computer, and each new try makes a new card
            # One wait lasts until the owner writes: an agent that was woken by a finished command asks again. A wait that the records do not show has the time that Claude Code gives, or none: then the time of the last step stands there, which moves
            wait = f"text:{(w['last_ask'] or {}).get('t')}" if w['decision']['need'] == S.ASKED_IN_TEXT else x['n'] if x['n'] is not None else x['since'] if x['since'] != w['last'] else 'unseen'
            out[(w['machine'], 'signed out') if login else (w['machine'], w['id'], 'error') if why else (w['machine'], w['id'], f"{x.get('agent') or ''}:{wait}")] = dict(project=named.get(w['id']) or 'A session', title=f"Claude is signed out on {w['machine']}. Run /login in one of its sessions." if login else x['title'])
        return out
    def tell(self, now):
        before = self.notifier.saved(); off = {r.machine for r in self.remotes if r.reach != remote.HERE}; due = self.notifier.step(now, {'\t'.join(k): x for k, x in self.stuck().items()}, lambda k: k.split('\t')[0] in off)
        if self.notifier.saved() != before: self.store.set('notifier', self.notifier.saved())   # first, so that a restart never tells it twice
        if due and self.may_open: threading.Thread(target=self.notify, args=notify.wording(due), daemon=True).start()   # Windows can take seconds
    def notify(self, title, text, tries=2):
        r = notify.notify(title, text, self.url)
        if r['state'] == 'FAILED' and tries > 1: time.sleep(20); return self.notify(title, text, tries - 1)
        self.store.log('NOTIFY', result=r); self.notify_trouble = r.get('why') if r['state'] != 'SHOWN' else None; return r
    def model_state(self): return self.store.get('small model')
    def switch_model(self, on):
        said = S.ON if on is True else S.OFF; self.store.set('small model', said)
        if self.thinker: self.thinker.model.state = said
        self.publish(); self.wake.set()
    def switch_notifier(self, on): self.notifier.on = bool(on); self.store.set('notifier', self.notifier.saved()); self.publish()

    def leave(self):
        """Something was deleted because its folder is left out. What was worked out from it goes too."""
        if self.leaves == self.store.leaves: return
        self.leaves = self.store.leaves; self.codes.forget(); self.things.forget(); self.far.clear(); self.answers.clear()
        for x in (self.coded, self.tasked, self.called, self.linked, self.papers_, self.writers_, self.tests): x.clear()
        self.sorted = (None, None); self.shown = {x['id']: x for x in self.store.get('waited') or []}
        if self.thinker: self.thinker.forget()
    def read_ahead(self, ids):
        """The names in open sessions are read before the owner opens one. In a large session that takes seconds the first time."""
        new = [i for i in dict.fromkeys(ids) if i not in self.ahead and not self.things.ready(i)]; self.ahead.update(new)
        def read():
            for i in new:
                try: self.things.index(i); self.ahead.discard(i)
                except Exception: traceback.print_exc()   # it stays in `ahead`, so that it is not tried again and again
                if time.time() > self.rested: self.wake.set()   # what is read ahead may not take the pause away. The next look comes soon in any case
        if new: threading.Thread(target=read, daemon=True).start()
    def named(self, w):
        """May the names in the records of this session be used now? The picture does not wait for a large session whose names were never read: they are read beside it and come with a later picture. Whoever opens something waits for them."""
        if not w.get('local', True) or threading.get_ident() != self.loop or self.things.ready(w['id']): return True
        takes = .0004 * (w['tip'] + sum(h['tip'] for h in w['helpers']))
        if takes > self.names_left: self.unnamed.append(w['id']); return False
        self.names_left -= takes; return True
    def merged(self, w): return self.things.index(w['id']).merged if w.get('local', True) and self.named(w) else set()
    def publish(self):
        if not self.home.unread and time.time() - self.pruned > DAY_MS / 1000: self.pruned = time.time(); self.store.prune(self.home.now(), but=self.home.works)   # not before all is read: of a long session that is read in parts, only its old beginning may be there yet. And not what is in memory: it is not read again
        d = self.build(); body = json.dumps(d, ensure_ascii=False, sort_keys=True)
        if d['works'] and not d['reading'] and not self.home.moment and body != self.body and not any(w['id'] in self.store.gone for w in d['works']): self.store.keep_picture(self.home.now(), body, json.dumps([[w['id'], w['decision']['state'], [n['id'] for n in w['needs']]] for w in d['works']]))
        with self.news:
            if body != self.body: self.body = body; self.version += 1; self.news.notify_all()

    # -- the picture for the page ------------------------------------------
    def build(self):
        now = self.home.now(); looked = self.looked(); gone = set(self.store.get('dismissed') or []); out = []
        for w in self.works:
            if not own(w): continue
            if not w.get('alive') and w['decision']['state'] in (S.ENDED, S.DIED, S.YOUR_TURN, S.YOU_STOPPED) and w['last'] < min(now - DAY_MS, looked): continue   # an open session stays, however long it rests
            x = self.apart(f'The session "{kin.name(w, None)}" is left out', lambda: self.work(w, looked, gone))
            if x: out.append(x)
        out.sort(key=lambda w: (-w['last'], w['id']))
        names = kin.distinct([(w['id'], w['name'], kin.short_folder(w), f"since {times.at(w['start'] or now, '%-I:%M %p' if now - (w['start'] or now) < 16 * 3600_000 else '%b %-d')}") for w in out])
        for w in out: w['name'] = self.called[w['id']] = names[w['id']]
        t = self.thinker; tree = self.projects_now = self.tree(out, now, looked)
        if not self.home.unread: self.trace(out, gone, now)
        for w in out:
            del w['board']
            for x in w['needs']:
                if x.get('doubt'): x['doubt'] = dict(here=w['name'], of=[dict(work=i, name=self.name_of(i), asks=st == ASKS) for i, st in x['doubt'].items()])
                if x.get('decided'): x['decided'] = dict(x['decided'], name=self.name_of(x['decided']['work']))
        self.unread_why = self.troubles(); return dict(version=server.VERSION, works=out, waited=[dict(id=x['id'], work=x['work'], title=x['title']) for x in self.store.get('waited') or [] if x['kind'] != 'READY'], settled=[dict(x, closed=x['id'] in gone) for x in self.store.get('settled') or [] if x['settled']['t'] > max(looked, now - DAY_MS // 2)][-20:], zone=self.zone, zone_chosen=bool(self.store.get('zone')), projects=tree, looked=looked, now=now if self.home.moment else None, reading=self.home.unread + sum(r.unread for r in self.remotes), reading_open=self.home.unread_open + sum(r.unread_open for r in self.remotes), machines=[dict(name=self.machine, reach='HERE')] + [r.status() for r in self.remotes], opener=dict(on=self.opener.on), notifier=dict(on=self.notifier.on, trouble=self.notify_trouble),
                    model=dict(state=t.model.state, on=t.model.state == S.ON, calls=t.model.calls, tokens=t.model.tokens, trouble=t.why(), busy=len(t.busy)) if t else None, problem=self.unread_why, kept=bool(self.store.get('kept')), can_undo=bool(self.store.get('looked_before')), emptied=self.emptied(),
                    unread=sum(sum(w['unknown'].values()) + w['bad'] for w in self.works))

    def trace(self, out, gone, now):
        """A question that leaves the page by itself is remembered, with the reason."""
        here = {x['id']: x for w in out for x in w['needs'] + w['ready']}; left = [x for i, x in self.shown.items() if i not in here and i not in gone and not x.get('put')]
        off = {w['id'] for w in self.works if w['decision']['state'] == S.MACHINE_UNREACHABLE}; known = {w['id'] for w in self.works}; coming = any(r.unread for r in self.remotes)
        unseen = [x for x in left if x['work'] in off or coming and x['work'] not in known]; left = [x for x in left if x not in unseen]; self.shown = {x['id']: x for x in unseen} | here; self.store.get('waited') == unseen or self.store.set('waited', unseen)   # its computer cannot be asked now, so nobody knows whether it was answered. It is judged when the computer is back
        if any(x['id'] in here for x in self.store.get('settled') or []): self.store.set('settled', [x for x in self.store.get('settled') if x['id'] not in here])   # it is open again
        late = [x for x in self.store.get('settled') or [] if not x['settled'].get('here') and now - x['settled'].get('seen', 0) < 120_000]   # the answer can reach the records, and the log of what was sent, a moment after the question is gone
        if not left and not late: return
        words = lambda x: set(x['title'].lower().split()); old = self.store.get('settled') or []
        for x in late:
            how = self.how_settled(x, now)
            if how['here'] or x['settled'].get('unsure'): x['settled'].update(how); old = [x if y['id'] == x['id'] else y for y in old]
        for x in left:
            w = next((w for w in self.works if w['id'] == x['work']), None)
            if w and x.get('doubt') and not closed(w) and (w['last_say'] or {}).get('n') == x['n']: continue   # it was the question of another session, and stands there
            if any(y['work'] == x['work'] and (y['kind'] == x['kind'] == 'READY' or len(words(x) & words(y)) * 2 > len(words(x)) or x.get('blocks') and y.get('blocks') and x['since'] == y['since']) for y in here.values()): continue   # the same question in new words
            old = [y for y in old if y['id'] != x['id']] + [dict(x, settled=self.how_settled(x, now))]
        self.store.set('settled', old[-60:])
    def answered_here(self, x):
        """The sending from this page that answered this question, or None. Its number tells it apart. A sending without a number counts when it came after the question."""
        for t, b in self.store.rows("select t, body from act where kind in ('SEND', 'START', 'SENT_THERE') order by id desc limit 80"):
            a = json.loads(b).get('act') or {}; s = a.get('answer') or a
            if x['work'] not in (a.get('work'), f"{a.get('machine')}.{a.get('work')}", s.get('work')) or s.get('kind') == 'STOP' or s.get('state') not in (manage.D.DELIVERED, manage.RUNNING): continue
            words = lambda: self.said_there(x, s)
            if (s.get('n') == x['n'] and (s.get('agent') or '') == (x.get('agent') or '')) if s.get('n') is not None and x.get('n') is not None else t > x['since']: return dict(t=t, no=s.get('kind') == 'PERMISSION' and s.get('said') == 'deny', said=words())
        return None
    def said_there(self, x, s):
        """What the owner answered, in words."""
        said = str(s.get('said') or '')
        if s.get('kind') == 'PERMISSION' or not said: return None
        if s.get('kind') == 'MESSAGE': return (', '.join(re.findall(r'^My answer(?: to it)?: (.*)$', said, re.M)) if said.startswith('This session was started again') else re.sub(r'^About ".*?": ', '', said))[:300] or None
        try: given = json.loads(said)
        except ValueError: return None
        qs = x.get('questions') or [dict(options=x.get('options') or [])]
        return '. '.join(filter(None, ('; '.join([o.get('label', '') for k in a.get('options') or [] for o in q.get('options', [])[k - 1:k]] + ([a['text']] if a.get('text') else [])) for q, a in zip(qs, given or []) if a)))[:300] or None
    def how_settled(self, x, now):
        """Why a question is not open any more, as far as the records and the log of what was sent show it."""
        w = next((w for w in self.works if w['id'] == x['work']), None); seen = (x.get('settled') or {}).get('seen', now); r = lambda t, how, unsure=False, here=False: dict(t=min(t, seen), how=how, unsure=unsure, seen=seen, here=here)
        if w and x.get('n') is None and x['kind'] == 'ALLOW':   # what it was about stands in the records only after the answer
            e = [e for e in self.store.events(w['id'], since=x['since'] - 300_000, until=x['since'] + 1500, kinds=(R.CALL,)) if (e.get('end') or now) >= x['since']]
            if e: x['title'] = f"May it do this: {e[-1]['title']}?"
        if x['kind'] == 'READY':
            if not w or closed(w): return dict(r(now, 'Its session is closed.'), read=bool(w))
            later = lambda e: (e or {}).get('t', 0) > x['since']; note = self.store.need(w['id'], x['n']) or {}
            return dict(r(now, 'The session wrote something newer after this.' if later(w['last_say']) else ('The session that leads it asked for something new after this.' if w['led_by'] else 'You asked it for something new after this.') if later(w['last_ask'])
                          else 'The session went on working after this.' if w['decision']['state'] in (S.WORKING, S.QUIET_TOO_LONG) or w['asking'] or (w['turn'] or 0) > x['since']
                          else 'Later messages show that something newer contains it, or that you have judged it.' if any(y['kind'] == 'READY' and standing(y) == SETTLED for y in note.get('needs', [])) else 'The records do not show why it is no result any more.'), read=True)
        sent = self.answered_here(x)
        if sent: return r(sent['t'], 'You said no here.' if sent['no'] else 'You answered it here.', here=True) | dict(said=sent['said'])
        if not w: return r(now, 'Its session is not on the list any more.')
        if x.get('blocks'):
            e = self.store.event(w['id'], x.get('agent') or '', x['n']) if x.get('questions') or x.get('permission') else None; e = e if e and 'status' in e else None; t = (e or {}).get('end') or now
            if not e and w['last_ask'] and w['last_ask']['t'] > x['since']: return r(w['last_ask']['t'], 'You answered it in its window.')
            if e and e.get('answers') or e and x.get('permission') and e['status'] in (R.OK, R.FAILED, R.RUNNING, R.BACKGROUND) and w['decision']['state'] != S.NEEDS_YOU: return r(t, 'It was answered in its window.')
            if e and e['status'] == R.BLOCKED: return r(t, 'Claude Code blocked it by itself, because nobody answered in time.')
            if e and e['status'] in (R.REJECTED, R.STOPPED): return r(t, 'It was refused or stopped in its window.')
        if w['last_ask'] and w['last_ask']['t'] > x['since']: return r(w['last_ask']['t'], 'You wrote to this session.' if not w['led_by'] else 'The session that leads it wrote to it.')
        told = [y for y in self.thinker.told([w]) if y['t'] > x['since']] if self.thinker else []
        if told: return r(told[-1]['t'], 'You settled it in another session.' if told[-1]['by'] == 'OWNER' else 'Another session reported that it is settled.', told[-1]['by'] != 'OWNER')
        if closed(w): return r(w['last'], 'The session ended without an answer.', True)
        if w['last'] <= x['since']: return dict(r(now, 'The session does not wait for this after all. You can still answer it.', True), still=True)
        return r(w['last'], 'The agent went on without an answer.' if x.get('blocks') else 'It does not wait for you any more.', True)

    def ways(self, w): return manage.ways(w)

    # -- projects ----------------------------------------------------------
    def tree(self, shown, now, looked):
        """Every project. Those with an open session, and the one whose page is open, come with their tasks and team. The others are only a name."""
        shown = {w['id']: w for w in shown}; out = []; here = self.thinker.project if self.thinker else ('', 0); groups, names = self.groups()
        for g in groups:
            if any(w['alive'] for w in g['works']): self.open_at[g['key']] = now
            note = self.store.note(g['key'], 'TASKS'); full = now - self.open_at.get(g['key'], -DAY_MS) < 2 * 3600_000 or here[0] == g['key'] and now - here[1] < 180_000
            out.append(full and self.apart(f"The project \"{g['name']}\" is shown without its tasks", lambda: self.view_of(g, shown, now, looked)) or view.small(g, note, now))
        have = {p['pid'] for p in out}; return out + [dict(pid=projects.short_id(k), works=[], name=names[k], open=False, running=False, last=max(x['last'] for x in xs)) for k, xs in self.older().items() if k in names and projects.short_id(k) not in have]   # one that was found since then has no name yet
    def groups(self):
        """(the projects of the sessions that were read, each with its name, {key: name} also for the older ones)"""
        gs = projects.group([w for w in self.works if own(w)]); noted = lambda k: self.store.project_name(k) or projects.short_name(dict(key=k))
        def called(g): w = projects.session_of_place(g['works']); return kin.name(w, self.store.note(w['id'], 'BOARD')) if g['place'] else noted(g['key'])
        rows = {g['key']: called(g) for g in gs}; names = projects.tell_apart([*rows.items(), *((k, noted(k)) for k in self.older() if k not in rows)])
        for g in gs: g['name'] = names[g['key']]
        return gs, names
    def group(self, pid): return next((g for g in self.groups()[0] if projects.short_id(g['key']) == pid), None)
    def older(self):
        """{key of a project: its sessions that are too old to be read by themselves, of all computers}"""
        by = {}
        for x in self.home.older() + [x for r in self.remotes for x in r.older()]:
            if not named_out(x['folder']): by.setdefault(x['project'], []).append(x)
        return by
    def away(self, key):
        """The computers that cannot be asked now and have old sessions of this project that were never read here."""
        return [r.machine for r in self.remotes if r.reach != remote.HERE and any(x.get('machine') == r.machine for x in self.older().get(key, []))]
    def fetch(self, pid):
        """Reads an old project because the owner opened it: its newest sessions, as far as that takes some seconds and not minutes, on each computer that has some. Returns the computers that did not answer."""
        key, xs = next(((k, xs) for k, xs in self.older().items() if projects.short_id(k) == pid), (None, None))
        if not xs: raise NotThere(pid)
        away = self.away(key); size, want = 0, {}
        for x in sorted((x for x in xs if x.get('machine') not in away), key=lambda x: -x['last'])[:12]:
            if want and size + x['size'] > 60_000_000: break
            size += x['size']; want.setdefault(x.get('machine'), set()).add(x['id'])
        self.home.wanted |= want.get(None, set())
        for r in self.remotes:
            if r.machine in want and not r.read_older(want[r.machine]): del want[r.machine]; away.append(r.machine)
        ids = set().union(*want.values()); end = time.time() + 25
        while ids and time.time() < end and not {w['id'] for w in self.works} & ids: self.wake.set(); time.sleep(.2)   # the rest follows, see `reading` in project()
        return away
    def still_read(self, key):
        """How many old sessions of a project were asked for and are not there yet."""
        asked = self.home.wanted | {f'{r.machine}.{i}' for r in self.remotes if r.reach == remote.HERE for i in r.asked}
        here = {w['id'] for w in self.works}; came = [p for r in self.remotes if any(f'{r.machine}.{i}' not in here for i in r.asked & r.last.keys()) for p in r.pictures()]   # it arrived, and the page is not made anew yet
        return sum(x['id'] in asked for x in self.older().get(key, [])) + sum(p['id'] in asked and p['id'] not in here and p['project']['key'] == key for p in came)
    def view_of(self, g, shown, now, looked):
        p = view.project(g, self.store.note(g['key'], 'TASKS'), shown, lambda w: kin.name(w, self.store.note(w['id'], 'BOARD')), now, looked, (self.store.get('closed_tasks') or {}).get(g['key'], {}))
        alone = {sid: sum(sid in t['works'] for t in p['tasks']) for sid in p['works']}   # edits: did somebody change a file for it, as far as the records show? What a session changed itself is its task's for sure only when it has no other one
        for t in p['tasks']:
            who = {sid: self.writers(sid) for sid in t['works']} if not t.get('edits') else {}; t['edits'] = True if t.get('edits') or any(a in t['agents'] if a else alone[sid] == 1 for sid, l in who.items() for a in l or ()) else None if None in who.values() else False   # None: its records are still being read
            c = self.store.note(g['key'], 'CODE:' + t['id']) if t['edits'] is not False else None; c = c if c and c.get('form') == codeview.FORM else None
            if c and c.get('none'): t['edits'] = False   # all its changes were read, and none is in this project
            t['code'] = dict(about=c.get('about') or '', says=[m['say'] for m in c['main'] if m.get('say')]) if c and c.get('main') else None
        done = set().union(*(self.merged(w) for w in g['works'] if own(w)))
        if done:
            for x in (y for t in p['tasks'] for y in (t, *t['steps'])): x['out'] = view.merged(x['out'], done)
            p.update({k: view.merged(p[k], done) for k in ('now', 'next')})
        put = self.store.get('put_projects') or {}; p['put'] = g['key'] in put and view.still_put(g['works'], p, put[g['key']])
        if g['key'] in put and not p['put']: del put[g['key']]; self.store.set('put_projects', put)   # it came back, and stays until the owner puts it away again
        for t in p['tasks']:
            for a, s in zip([None, *t['steps']], t['steps']):
                if s['st'] in ('DONE', 'LOST') and (s['end'] or 0) > looked: s['behind'] = self.behind_step(g['works'], s, s['start'] or (a or {}).get('end') or looked)
        p.update(away=self.away(g['key']), reading=self.still_read(g['key'])); texts = [p['about'], p['now'], p['next'], [[t['title'], t['out'], [[s['title'], s['out']] for s in t['steps']]] for t in p['tasks']]]; p['links'] = {}
        for w in g['works'][-6:]:   # what these sentences name can be opened in the work that knows it
            if own(w):
                for n, x in self.links(w, texts).items(): p['links'].setdefault(n, dict(x, of=w['id']))
        return p
    def project(self, q):
        """The page of one project was opened. Its tasks are written when they are missing or old. state: READ, READING when its old sessions are not here yet, AWAY when they lie on a computer that does not answer."""
        g = self.group(q['pid'])
        if not g:
            away = self.fetch(q['pid']); g = self.group(q['pid'])
            if not g: return dict(pid=q['pid'], state='AWAY' if away else 'READING', away=away)
        self.opened_project(g); looked = self.looked(); shown = {w['id']: self.work(w, looked, set(self.store.get('dismissed') or [])) for w in g['works'][-24:]}; self.wake.set()
        return dict(self.view_of(g, shown, self.home.now(), looked), state='READ', shown=list(shown.values()))
    def opened_project(self, g):
        if self.thinker: self.thinker.project = (g['key'], int(time.time() * 1000))
        self.codes.warm(g['key'], g['works'])
    def task(self, q):
        """What the page of one task needs besides the picture: the files that its agents changed, and the turning points of its steps. What stands in the records is kept while nothing in its project changed."""
        g, p, t, claims = self.code_of(q); key = (g['key'], q.get('task')); old = self.tasked.get(key)
        if not old or old[0] is not claims:
            old = (claims, self.from_records(p, t)); self.tasked.pop(key, None); self.tasked[key] = old
            while len(self.tasked) > 12: self.tasked.pop(next(iter(self.tasked)), None)
        return dict(old[1], papers=self.papers(p, t, claims), look=self.look(p, t, claims))   # these are files, and a file can be gone without a new record
    def from_records(self, p, t):
        mine = set(t['agents']); files, moments, links = {}, [], {}
        for sid in t['works']:
            alone = sum(sid in x['works'] for x in p['tasks']) == 1; w = self.find(sid)   # an edit of the orchestrator itself belongs here for sure only when it has no other task
            for a, n, b in self.store.rows("select agent, n, body from event where sid=? and k='CALL' and body like '%\"add\":%' order by t", sid):
                if a not in mine and not (alone and not a): continue
                e = json.loads(b); f = files.setdefault((sid, os.path.normpath(e.get('file') or '?')), dict(add=0, rem=0, created=False, last=0, agents=[])); f['add'] += e['add']; f['rem'] += e['rem']; f['created'] |= bool(e.get('created')); f['last'] = e['t']
                if a not in f['agents']: f['agents'].append(a)
            ms = [m for m in self.store.moments(sid, 300) if is_news(m, w['decision']['state'])]; links.update({n: dict(x, of=sid) for n, x in self.links(w, [ms]).items()})
            moments += [dict({k: m[k] for k in ('id', 't', 'kind', 'headline', 'did', 'effect', 'asked', 'src')}, work=sid, agents=[x['agent'] for x in m['src'] if x.get('agent')]) for m in ms if alone or any(x.get('agent') in mine for x in m['src'])]
        return dict(files=sorted((dict(f, work=s, file=n) for (s, n), f in files.items()), key=lambda f: -f['add'] - f['rem']), moments=moments, links=links)
    def writers(self, sid):
        """Who changed files in this session: the subagents, and '' for the session itself. Remembered while its records do not change. None: nobody knows yet, see named()."""
        w = next((w for w in self.works if w['id'] == sid), None); old = self.writers_.get(sid)
        if w and (not old or old[0] != w['tip']) and not self.named(w): return old[1] if old else None
        if w and (not old or old[0] != w['tip']): old = self.writers_[sid] = (w['tip'], {r['agent'] for refs in list(self.things.index(sid).writes.values()) for r in refs})
        return old[1] if old else ()
    def documents(self, w):
        """The texts for people that a session wrote, see things.py. Remembered while its records do not change."""
        old = self.papers_.get(w['id'])
        if not old or old[0] != w['tip']: old = self.papers_[w['id']] = (w['tip'], self.things.documents(w))
        return old[1]
    def said_of(self, p):
        """({task: the words of its texts}, the words that tell no task from another)"""
        said = {x['id']: rare(' '.join([x['title'], x['out'] or '', *(y for s in x['steps'] for y in (s['title'], s['out'] or ''))])) for x in p['tasks']}; return said, set.intersection(*said.values()) | rare(p['name']) if len(said) > 1 else set()
    def homes(self, p):
        """{path: tasks}: the documents whose name says to which task they belong, because its words stand in the texts of that task and less in those of the others."""
        said, common = self.said_of(p); out = {}
        for w in (w for sid in p['works'][-6:] if (w := next((w for w in self.works if w['id'] == sid), None))):
            for f in self.documents(w):
                name = rare(os.path.splitext(f[len(w['folder'] or '') if (f + '/').startswith((w['folder'] or '-') + '/') else 0:])[0].rsplit('/', 2)[-2:]) - common; hits = {i: len(name & x) for i, x in said.items()}; most = max(hits.values(), default=0)
                if named := [i for i, n in hits.items() if n == most and most > 1]: out[f] = named
        return out
    def papers(self, p, t, claims):
        """The documents, pages and pictures that were written for a task, the newest first. Its texts speak of them, so they have to open."""
        out = {}; homes = self.homes(p); asked = {c['id']: c for c in claims}
        for w in (self.find(sid) for sid in dict.fromkeys([*t['works'], *p['works'][-6:]]) if any(x['id'] == sid for x in self.works)):
            for f, refs in self.documents(w).items():
                for r in reversed(refs):   # an orchestrator that works on several tasks at once: the words of the name say more than the time
                    if t['id'] in [i for i in homes[f] if code.asked_by(dict(work=w['id'], t=r['t']), asked[i])] if f in homes and not r['agent'] else self.owned(t, claims, w['id'], r): out[(w['id'], f)] = r['t']; break
        for f, l in p['links'].items():   # what its sentences name as a result, also when a program made it
            if l.get('path') and PAPER.search(l['path']) and any(f in x for x in (t['out'] or '', *(s['out'] or '' for s in t['steps']))): out.setdefault((l['of'], l['path']), 0)
        there = {w: self.things.times(self.find(w), [f for x, f in out if x == w]) for w in {x for x, _ in out}}   # the time of the file itself, as its own page shows it
        return sorted((dict(work=w, file=f, t=there[w][f]) for w, f in out if f in there[w]), key=lambda x: -x['t'])[:60]

    # -- the pictures of a task, see looks.py ---------------------------------
    def owned(self, t, claims, sid, ref):
        if self.sorted[0] is not claims: self.sorted = (claims, code.sorter(claims))
        return t['id'] in self.sorted[1](sid, ref['agent'], ref['t'])
    def opened_pictures(self, t, claims):
        """([dict(work, agent, n, t, file, ref)], {computer: how many lie there}): the pictures that the agents of a task opened, the first one first."""
        out, away = [], {}
        for sid in t['works']:
            w = self.find(sid); mine = [dict(x, work=sid) for x in list(self.things.index(sid).pictures) if self.owned(t, claims, sid, x)]
            if w.get('local', True): out += mine
            elif mine: away[w['machine']] = away.get(w['machine'], 0) + len(mine)
        return sorted(out, key=lambda x: x['t']), away
    def look(self, p, t, claims):
        """What the page of a task shows of the product: {state, shown: the earliest and the latest picture of one file, n: how many there are, away: how many lie on another computer, changed: files changed after the latest one}."""
        pics, away = self.opened_pictures(t, claims); said, common = self.said_of(p)
        for x in pics:
            k = (x['work'], x['agent'], x['n'])
            if k not in self.sizes: self.sizes[k] = looks.size_of(self.home, x['work'], x)
            x['size'] = self.sizes[k]; root = self.find(x['work'])['folder'] or '/nowhere'; x['inside'] = x['file'][len(root):] if x['file'].startswith(root + '/') else '/'.join(x['file'].rsplit('/', 2)[-2:])
        about = lambda text: len(said) == 1 or bool((rare(text) - common) & said[t['id']])   # notes sometimes give a subagent to the wrong task. Then no word of its folder, its name or its command stands in the texts of that task
        by = lambda x: next((h['title'] for h in self.find(x['work'])['helpers'] if h['id'] == x['agent']), '')
        homes = {self.find(i)['folder'] or '/nowhere' for i in t['works']}
        def points(folder, who):   # a picture that is kept with the project belongs to the task of its agent, unless the words of its folder or its agent fit another task better. The words of the notes change, so a missing one says nothing about a picture of the orchestrator. A subagent without one probably stands under the wrong task
            if not any((folder + '/').startswith(h.rstrip('/') + '/') for h in homes): return about([*folder.split('/')[-3:], who])
            return looks.belongs(rare([*folder.split('/')[-3:], who]) - common, said, t['id'], who)
        fits = functools.cache(points)
        def made(x):   # the last command before it that names it
            stem = os.path.splitext(os.path.basename(x['file']))[0]; c = next((e['detail'] for b, in self.store.rows("select body from event where sid=? and agent=? and n between ? and ? and k='CALL' and instr(body, ?) order by n desc", x['work'], x['agent'], x['n'] - 60, x['n'] - 1, stem) if (e := json.loads(b)).get('tool') == 'Bash'), '')
            return bool(looks.TAKES.search(c)) and about([c, by(x)])
        times_ = [r['t'] for sid in t['works'] for f, refs in list(self.things.index(sid).writes.items()) if not f.lower().endswith(PICTURE) for r in refs if self.owned(t, claims, sid, r)]; began = min(times_, default=0); wrote = lambda fit: any(map(fit, times_))
        file = looks.choose(pics, lambda x: fits(os.path.dirname(x['file']), by(x)), made, began, lambda a, b: wrote(lambda s: a < s <= b)); d = dict(n=len(pics), away=away, shown=[], state=looks.SHOWN if file else looks.UNSURE if pics else looks.ELSEWHERE if away else looks.NONE)
        if not file: return d
        same = [x for x in pics if x['file'] == file]; z = same[-1]; a = next(x for x in same if x['size'] == z['size']); body = lambda x: looks.picture(self.home, self.store, x['work'], x['n'], x['agent'])
        show = lambda x, word: dict({k: x[k] for k in ('work', 'agent', 'n', 't', 'size')}, name=os.path.basename(file), word=word)
        # "before" needs proof: a file changed after it, none before it, and no command before it that may have changed one without saying which
        may = lambda: any(looks.may_change(e) and self.owned(t, claims, sid, e) for sid in t['works'] for b, in self.store.rows("select body from event where sid=? and k='CALL' and t<=?", sid, a['t']) if (e := json.loads(b)))
        first = [show(a, looks.BEFORE if wrote(lambda s: s > a['t']) and not wrote(lambda s: s <= a['t']) and not may() else looks.EARLY)] if a is not z and body(a) != body(z) else []
        return dict(d, shown=first + [show(z, looks.LATEST)], changed=wrote(lambda s: s > z['t']))
    def pictures(self, q):
        """All pictures that the agents of a task opened, for the owner who looks for another one. The page asks for it at a press."""
        g, p, t, claims = self.code_of(q)
        if not t: raise NotThere('task')
        pics, away = self.opened_pictures(t, claims); return dict(away=away, pictures=[{k: x[k] for k in ('work', 'agent', 'n', 't', 'file')} for x in reversed(pics)])
    def shot(self, q):
        """The bytes and the kind of one picture. The browser names only a step, never a path."""
        w = self.find(q['id'])
        if not w.get('local', True) or not (got := looks.picture(self.home, self.store, w['id'], int(q['n']), q.get('agent', ''))): raise NotThere(q['n'])
        return got

    # -- the code of a task --------------------------------------------------
    def code_of(self, q):
        """(key of the project, its page, the task, what says which change belongs to which task)"""
        g = self.group(q['pid'])
        if not g: raise NotThere(q['pid'])   # its records are still being read
        with self.coding:   # the page asks for the task and its code at the same moment: the second one takes what the first one worked out
            state = (self.store.noted_at, [(w['id'], w['rev'], w['decision']['state'], w['reach']) for w in g['works']], (self.store.get('closed_tasks') or {}).get(g['key'])); old = self.coded.get(g['key'])
            if old and old[0] == state and time.time() - old[1] < 60: p, claims = old[2:]; self.opened_project(g)
            else: p = self.project(q); claims = self.claims(g, p); self.coded[g['key']] = (state, time.time(), p, claims)
        t = next((t for t in p['tasks'] if t['id'] == q.get('task')), None)
        if q.get('task') and not t: raise NotThere(q['task'])
        return g, p, t, claims
    def claims(self, g, p):
        cs = code.claims(p['tasks'], self.store.note(g['key'], 'TASKS'), self.store); homes = self.homes(p) if len(cs) > 1 else {}; other = {f for w in self.works if w['id'] in p['works'] for f, refs in self.documents(w).items() if any(r['agent'] for r in refs)} if homes else set()
        for c in cs: c['papers'] = sorted(f for f, ids in homes.items() if c['id'] in ids and f not in other)   # what a subagent wrote belongs to the task of that subagent
        return cs
    def said(self, g, t, files):
        """The main pieces and their sentences, and whether they are being written just now."""
        note = self.store.note(g['key'], 'CODE:' + t['id']); busy = self.codes.busy.get((g['key'], t['id'])); main, chosen = self.codes.main(files, note)
        return dict(main=main, chosen=chosen, about=note['about'] if chosen else '', writing=busy == 'WRITING', why=busy if busy not in (None, 'WRITING') and self.model_state() == S.ON else None)
    def code(self, q):
        """The code of one task and the sentences about it. have: the page has this version already. part: only the files with a main piece bring their text, so that these can be drawn at once."""
        g, p, t, claims = self.code_of(q)
        if not t: raise NotThere('task')
        d = self.task_code(g, claims, t['id']); rev = sig_of(d['files']); said = self.said(g, t, d['files']); about = dict(said, rev=rev, renewing=d['renewing'], reading=d['reading'], away=d['away'])
        self.describe_task(g, t, d, rev)
        if q.get('have') == rev: return about
        d = dict(d, files=[dict({k: v for k, v in f.items() if k not in ('commits', 'left_out')}, sig=file_sig(f)) for f in d['files']])   # they are for the choice of the main pieces
        if not q.get('part'): return dict(d, **about)
        first = {m['file'] for m in said['main']}; return dict(d, **about, around=[], unseen=[], files=[f if f['name'] in first else dict(f, after='', before='', unread=True) for f in d['files']], part=True)
    def describe_task(self, g, t, d, rev, ahead=False):
        """Has the main pieces of a task chosen and described, when its code is another one than last time. ahead: nobody waits for it. d: the answer of task_code()."""
        key = (g['key'], t['id']); now = int(time.time() * 1000); old = self.store.note(g['key'], 'CODE:' + t['id']); files = d['files']
        if not self.thinker or self.thinker.model.state != S.ON or self.codes.busy.get(key) == 'WRITING': return
        have = {x['id'] for x in self.codes.pieces(files)}; fits = bool(old) and old.get('form') == codeview.FORM and bool(files) != bool(old.get('none')) and all(m['id'] in have for m in old['main'])
        if not fits and not (d['away'] or d['reading'] or d['renewing'] or d['cut']): self.store.set_note(g['key'], 'CODE:' + t['id'], now, 0, dict(about='', main=[], none=not files, rev='', made=0, form=codeview.FORM))   # it tells of code that this task has not any more. Nobody knows that while a computer does not answer
        if not files or fits and (old.get('rev') == rev or t['state'] == 'WORKING' and now - old['made'] < 300_000): return
        self.codes.busy[key] = 'WRITING'; model = self.thinker.model
        def go():
            if not ahead: model.asked += 1
            try: self.store.begun.at = self.store.leaves; self.store.set_note(g['key'], 'CODE:' + t['id'], now, 0, dict(self.codes.words(model, t['title'], t['out'], files, old, [(s['title'], s['out'] or '') for s in t['steps']], done=t['state'] == 'DONE'), rev=rev, made=now)); self.codes.busy.pop(key, None)
            except Exception as e:
                self.codes.busy[key] = f'{type(e).__name__}: {e}'[:200]
                if ahead: raise
            finally:
                if not ahead: model.asked -= 1
        go() if ahead else threading.Thread(target=go, daemon=True).start()
    def describe(self, key):
        """The main pieces of all tasks of an open project are written before the owner opens one, those in work first."""
        g = next((g for g in self.groups()[0] if g['key'] == key), None)
        if not g: return
        looked = self.looked(); p = self.view_of(g, {w['id']: self.work(w, looked, set()) for w in g['works'][-24:]}, self.home.now(), looked); claims = self.claims(g, p); order = ('WAITS', 'WORKING')
        for t in sorted(p['tasks'], key=lambda t: order.index(t['state']) if t['state'] in order else 9):
            if self.stopping: return
            d = self.task_code(g, claims, t['id']); self.describe_task(g, t, d, sig_of(d['files']), ahead=True)
    def changed(self, q):
        """All changed files of a project without their text: tasks holds those of each task, files those of which nothing says for which task they were changed. A large project takes seconds, so the page asks at a press."""
        g, p, t, claims = self.code_of(q); far, away, reading = self.far_code(g, claims, None); d = self.codes.overview(g['key'], g['works'], claims, self.things)
        for m, x in far.items():
            for i, fs in x['tasks'].items(): d['tasks'][i] = d['tasks'].get(i, []) + [dict(f, name=f"{m}/{f['name']}" if d['tasks'].get(i) else f['name'], machine=m) for f in fs]   # the same names as on the page of the task
        return dict(tasks=d['tasks'], files=d['files'] + [dict(f, work=f"{m}.{f['work']}", machine=m) for m, x in far.items() for f in x['files']], away=away, reading=reading)
    def steps(self, q):
        """How one main piece came to be, step by step. The page names it by its file and its lines in the version `have` of this file. state: READY, CHANGED when the code is another one by now, or AWAY when the computer with this file cannot be asked."""
        g, p, t, claims = self.code_of(q)
        if not t: raise NotThere('task')
        files = self.task_code(g, claims, t['id'])['files']; f = next((f for f in files if f['name'] == q['file']), None); at = dict(side=q['side'], first=int(q['first']), last=int(q['last']))
        if not f: raise NotThere(q['file'])
        if q.get('have') != file_sig(f): return dict(state='CHANGED', steps=[])
        if not f.get('machine'): return dict(state='READY', steps=self.codes.steps(g['key'], g['works'], claims, t['id'], f['path'], **at))
        x = self.far_code(g, claims, t['id'], [f['machine']], dict(at, path=f['path']))[0].get(f['machine']); return dict(state='READY', steps=x['steps']) if x else dict(state='AWAY', steps=[])
    def far_code(self, g, claims, task, only=None, piece=None):
        """({machine: what it answers about the code of a task}, [machines that cannot be asked now], [machines that still read]). The last answer is kept, because the other computer may be off."""
        out, away, reading = {}, [], []
        for r in self.remotes:
            mine = [w for w in g['works'] if w['machine'] == r.machine and not w.get('local', True)]
            if not mine or only and r.machine not in only: continue
            cut = lambda i: i[len(r.machine) + 1:] if i.startswith(r.machine + '.') else i; other = {w['id'] for w in g['works'] if w['machine'] != r.machine}; here = lambda xs: [(cut(w), a, b) for w, a, b in xs if w not in other]   # w is a session or a subagent
            q = dict(project=g['key'], task=task, sessions=[w['session'] for w in mine], claims=[dict(c, agents=[cut(a) for a in c['agents'] if a not in other], **{k: here(c[k]) for k in ('spans', 'placed', 'lost')}) for c in claims], **dict(piece=piece) if piece else {}); key = (r.machine, g['key'], task, piece and tuple(sorted(piece.items()))); old = self.far.get(key)
            if old and time.time() - old[0] < 15: out[r.machine] = codeview.unpack(old[1]); continue
            try:
                d = remote.code_of(r, **q)
                for b in (b for x in [d, *d['files']] if task for s in x.get('steps', []) for b in s['by']): b['work'] = f"{r.machine}.{b['work']}"
                self.far.pop(key, None); self.far[key] = (time.time(), codeview.pack(d)); out[r.machine] = d
                while len(self.far) > 12: self.far.pop(next(iter(self.far)))
            except remote.StillReading: reading.append(r.machine)   # the first time, all changes of a large project are read there. What was read stays there for the next question
            except (remote.NotSent, remote.LineLost, KeyError, TypeError): away.append(r.machine)
            if r.machine not in out and key in self.far: out[r.machine] = codeview.unpack(self.far[key][1])
        return out, away, reading
    def task_code(self, g, claims, task):
        """The code of a task from all computers. When two of them changed files for it, the name of the other one stands before its files."""
        was = g['key'] in self.codes.renewing; d = self.codes.task(g['key'], g['works'], claims, task); renewing = was or g['key'] in self.codes.renewing or self.codes.behind(g['key'], g['works'])   # a renewal that ends while this is read: the page has to ask once more
        far, away, reading = self.far_code(g, claims, task); here = d; d = {k: list(d[k]) for k in ('files', 'around', 'unseen', 'replaced', 'tops')}
        for m, x in far.items():
            d['replaced'] += [dict(r, work=f"{m}.{r['work']}") for r in x.get('replaced', [])]
            if not x['files']: continue
            n = (lambda name: f'{m}/{name}') if d['files'] else (lambda name: name)
            d['files'] += [dict(f, name=n(f['name']), machine=m) for f in x['files']]; d['around'] += [dict(f, name=n(f['name'])) for f in x['around']]; d['unseen'] += [[n(f), names] for f, names in x['unseen']]; d['tops'] += x['tops']
        return dict(d, outside=here['outside'] + sum(x.get('outside', 0) for x in far.values()), away=away, reading=reading, renewing=renewing, cut=here.get('cut', False))

    def work(self, w, looked, gone):
        helpers = {h['id']: h for h in w['helpers'] + w['workers']}; board = self.store.note(w['id'], 'BOARD')
        if board:
            for x in board['threads']: x['helpers'] = self.whole(helpers, x['helpers'], [i for y in board['threads'] if y is not x for i in y['helpers']])
            for x in board['threads']:
                x.update(self.team(helpers, x['helpers'])); ids = x.pop('ids'); x['asks'] = bool(w['asking'] and w['asking']['agent'] in ids)
        needs, rests = self.cards(w, gone, board)
        if rests: w = dict(w, decision=dict(w['decision'], state=S.YOUR_TURN, need=None, why='It has finished and rests.'))
        done = self.merged(w)
        moments = [m for m in self.store.moments(w['id'], 80) if m['t'] > looked and is_news(m, w['decision']['state']) and m['id'] not in gone and view.merged(m['headline'], done)]
        moments = [dict(m, behind=self.behind(w, m['src'], m['t'])) for m in moments]
        for x in needs:
            if x['kind'] == 'READY': x['behind'] = self.behind(w, x.get('src') or [], x['since'])
        links = self.links(w, [board or {}, needs, moments])
        for x in needs:   # a folder is often named without its last "/"
            for o in x.get('open') or []:
                if o['name'].rstrip('.') not in links and (f := self.links(w, [o['name'].rstrip('./') + '/'])): links[o['name'].rstrip('.')] = next(iter(f.values()))
        for x in needs: x['open'] = [dict(label=o['label'], name=o['name'], to=l) for o in x.get('open') or [] if (l := links.get(o['name'].rstrip('.'))) and (not l.get('path') or self.things.exists(w, [l['path']]))]   # only what can really be opened. A card keeps where it leads, also when it is settled and its text is not among the others any more
        keep = ('id', 'pid', 'proc', 'machine', 'reach', 'named', 'led_by', 'title', 'window', 'tmux', 'folder', 'decision', 'start', 'last', 'tip', 'turn', 'commands', 'tasks', 'test', 'last_ask', 'asks', 'lost')
        return dict({k: w[k] for k in keep}, name=kin.name(w, board), job=kin.job(w), open_end=self.open_end(w), workers=len(w['workers']), refused=dict(w['refused'], hinders=S.hindered(w['refused'])), send=self.ways(w), open=[{k: c[k] for k in ('t', 'tool', 'title')} for c in w['open']], said=dict(t=w['last_say']['t'], text=w['last_say']['text'][:400]) if w['last_say'] else None,
                    team={k: v for k, v in self.team(helpers, [h['id'] for h in helpers.values() if not h['parent']]).items() if k != 'ids'}, files=len(w['files']), board=board, needs=[x for x in needs if x['kind'] != 'READY'], ready=[x for x in needs if x['kind'] == 'READY'], moments=moments, links=links)

    # What stands behind a sentence, as far as the records show it. The words for these are in mattered.js
    def behind(self, w, src, said=0):
        """The strongest of the records that the sentence names. After a change or a failed test that it names, the last test run before it was said counts too. A failed test counts only when nothing worked after it: often it is what was wrong before. said: when that was."""
        es = [e for x in src if 'n' in x and (e := self.store.event(w['id'], x.get('agent') or '', x['n']))]; calls = [e for e in es if e['k'] == R.CALL]
        checks = [e for e in calls if e.get('check') and e['status'] in (R.OK, R.FAILED)]
        runs = [e for e in calls if e['status'] == R.OK and not e.get('questions')]; last = max(checks, key=lambda e: (e['check'] == 'TEST', e['t']), default=None)
        old = [e['t'] for e in calls if 'add' in e or e['status'] == R.FAILED and e.get('check') == 'TEST']; end = max([said, *(e['t'] for e in es)])
        if old and not (last and last['status'] == R.OK) and (later := [e for e in self.tests_of(w) if max(old) < e['t'] <= end]): return self.check_said(max(later, key=lambda e: e['t']))
        if last and (last['status'] == R.OK or not any(e['t'] > last['t'] and 'add' not in e for e in runs)): return self.check_said(last)
        return dict(kind='COMMAND' if runs else 'REPORT' if any(e['k'] == R.NOTE for e in es) else 'WORDS')
    def check_said(self, e):
        c = e.get('counts') or {}; bad = sum(c.get(k, 0) for k in ('failed', 'failure', 'failures', 'error', 'errors')); ok = e['status'] == R.OK
        if e['check'] != 'TEST': return dict(kind='BUILT' if ok else 'BUILD_FAILED')
        return dict(kind='TESTS_PASSED' if ok and c.get('passed') else 'TESTS_RAN' if ok else 'TESTS_FAILED', n=c.get('passed', 0) if ok else bad)
    def behind_step(self, works, s, since):
        """The last test run of the agents of this step, or of its session in the time of the step."""
        runs = [e for w in works for e in self.tests_of(w) if (e['agent'] in s['agents'] if s['agents'] else w['id'] == s['by'] and not e['agent'] and since <= e['t']) and e['t'] <= s['end']]
        return self.check_said(max(runs, key=lambda e: e['t'])) if runs else dict(kind='NO_TEST')
    def tests_of(self, w):
        """The finished test runs of a session, its subagents and its workers in the last days. Read again only when something was added."""
        ids = [w['id'], *(h['id'] for h in w['workers'])]; key = (w['last'], len(ids)); old = self.tests.get(w['id'])
        if not old or old[0] != key:
            rows = self.store.rows(f"select sid, body from event where sid in ({','.join('?' * len(ids))}) and t>? and k='CALL' and body like '%\"check\":%'", *ids, w['last'] - 3 * DAY_MS)
            es = [(sid, json.loads(b)) for sid, b in rows]; old = self.tests[w['id']] = key, [dict(e, agent=e.get('agent') or (sid if sid != w['id'] else '')) for sid, e in es if e['check'] == 'TEST' and e['status'] in (R.OK, R.FAILED)]
        return old[1]

    def links(self, w, parts, agent=None, beside=''):
        """Where the names in these texts lead. See things.py. Remembered while neither the texts nor the records change."""
        texts = []; todo = list(parts)
        while todo:
            x = todo.pop()
            if isinstance(x, str): texts.append(x)
            elif isinstance(x, dict): todo += [v for k, v in x.items() if k not in ('src', 'id', 'helpers', 'spans', 'count')]
            elif isinstance(x, list): todo += x
        key = (w['id'], agent, beside, hash(tuple(sorted(texts)))); old = self.linked.get(key)
        if old and old[0] == w['tip'] and time.time() - old[1] < 60: return old[2]
        if not self.named(w): return {}
        try: out = self.things.links(w, texts, agent, beside)
        except (OSError, ValueError): out = {}
        for n, x in list(out.items()) if not w.get('local', True) else ():   # 127.0.0.1 on another computer is not the one of this browser
            if m := re.match(r'https?://(?:127\.0\.0\.1|localhost):(\d{2,5})(?!\d)', x.get('url') or ''): out[n] = dict(port=int(m[1]), on=w['machine'], url0=x['url'])
        text = '\n'.join(texts)
        for x in w['helpers']:
            if len(x['title']) > 9 and ' ' in x['title'] and x['title'] in text: out[x['title']] = dict(helper=x['id'])
        for x in self.works:
            s = x['id'].rpartition('.')[2]   # the number of a session. One on another computer has the name of the computer in front
            if s[:8] in text and x['id'] != w['id'] and own(x): out[s if s in text else s[:8]] = dict(work=x['id'])
            n = kin.name(x, self.store.note(x['id'], 'BOARD')) if own(x) and x['id'] != w['id'] else ''
            if len(n) > 7 and ' ' in n and n in text: out[n] = dict(work=x['id'])   # one word is the name of a project or a tool, and not only of that session
        if len(self.linked) > 300: self.linked.clear()
        self.linked[key] = (w['tip'], time.time(), out); return out

    def ask_other(self, w, path, /, **q):
        """The same question to the machine of the work. None when it does not answer."""
        r = next((r for r in self.remotes if r.machine == w['machine']), None)
        try: return r.get(path, id=w['session'], **q) if r and r.reach == 'HERE' else None
        except (OSError, ValueError, http.client.HTTPException): return None   # a line that breaks is an answer too: not now. An error in the program is not
    def files_named(self, p, text):
        """The text files that a message names, for the model: a decision often stands in the file and not in the message."""
        out = []
        for n, x in self.things.links(p, [text]).items():
            if x.get('path') and not x['page'] and len(out) < 2:
                d = self.things.open(p, x['path'], text)
                if d.get('text'):
                    l = d['text'].split('\n'); heads = [x for x in l if re.match(r'#{1,4} ', x)][:60]
                    out.append(f"{'README OF THE FOLDER' if d['kind'] == 'FOLDER' else 'FILE'} {n}:\n" + ('Its headings:\n' + '\n'.join(heads) + '\n\n' if len(d['text']) > 7000 else '') + '\n'.join(l[max(0, d.get('line', 0) - 2):])[:6000])
        return '\n\n'.join(out)

    def whole(self, helpers, mine, others):
        """The notes often name only some helpers of a team. Adds their leader and the rest of their workflow, unless another thread also uses that team."""
        def tops(ids):
            out = []
            for i in ids:
                while i in helpers and helpers[i]['parent'] in helpers: i = helpers[i]['parent']
                if i in helpers: out.append(i)
            return out
        a, b = tops(mine), set(tops(others)); runs = {helpers[i]['run'] for i in a} - {helpers[i]['run'] for i in b} - {None}
        out = [t if t not in b else i for i, t in zip([i for i in mine if i in helpers], a)]
        return list(dict.fromkeys(out + [i for i, h in helpers.items() if h['run'] in runs and h['parent'] not in helpers]))

    def team(self, helpers, tops):
        """Counts and working times of some helpers together with all helpers below them."""
        ids, todo = set(), list(tops)
        while todo:
            i = todo.pop()
            if i in helpers and i not in ids: ids.add(i); todo += [h['id'] for h in helpers.values() if h['parent'] == i]
        team = [helpers[i] for i in ids]; count = {}
        for h in team: count[h['state']] = count.get(h['state'], 0) + 1
        return dict(ids=ids, count=count, spans=spans([(h['start'], h['end'] or h['last'], h['state'] in (S.RUNNING, S.WAITING)) for h in team]), last=max([h['last'] for h in team] or [0]), since=min([h['start'] for h in team] or [0]))

    def needs(self, w, gone, board): return self.cards(w, gone, board)[0]
    def cards(self, w, gone, board):
        """(what waits for the owner, does the session rest although its last message ends with a question). An open question or permission is always here, exactly as the records say. The model adds what helps to decide."""
        if closed(w): return self.left_ready(w, gone), False   # a question of a closed session blocks nothing. It is at most an open end, see open_end()
        k = need_key(w, board); d = w['decision']; note = self.store.need(w['id'], k) if k else None; out = []
        c = w['asking']
        for i, x in enumerate(note['needs'] if note else []): x = dict(x, id=f"{w['id']}:{k}:{x.get('key', i)}", n=k); x['place'] = self.place(w, x, note); out.append(x)
        ready = [x for x in out if x['kind'] == 'READY' and x['place'] == OPEN][:1]; rest = [x for x in out if x['kind'] != 'READY']; quiet = d['need'] == S.ASKED_IN_TEXT or d['state'] in (S.YOUR_TURN, S.YOU_STOPPED, S.WORKING_IN_BACKGROUND)   # quiet: its main agent does nothing now
        out = sorted((x for x in rest if x['place'] in (OPEN, PUT_AWAY)), key=lambda x: x['place'] != OPEN)   # the session waits for these answers, also when the owner gave one elsewhere
        rests = d['need'] == S.ASKED_IN_TEXT and bool(note and note['needs']) and not out; later = [x for x in rest if quiet and x['place'] == CAN_WAIT and not ready]   # nothing waits for them. With a result the question stands on its card
        if quiet and ready: ready[0]['offer'] = self.offer(w, note)
        for x in ready: x['why'] = of_this_session(x['why'])
        if rests: pass
        elif d['state'] == S.NEEDS_YOU:
            q = (c.get('questions') or [None])[0] if c else None; other = c and c['tool'] == 'AskUserQuestion' and not q; theirs = [o['leads_to'] for o in out[0]['options']] if out else []
            exact = dict(questions=c['questions'], options=[dict(label=o.get('label', ''), leads_to=o.get('description') or (theirs[i] if len(theirs) == len(q['options']) else '')) for i, o in enumerate(q.get('options', []))], asked=q.get('question', '')) if q else dict(asked=(c.get('whole') or {}).get('text') or c['detail'] or c['title'], left=(c.get('whole') or {}).get('left', 0 if c.get('whole') else None), tool=c['tool'], permission=True, options=[], agent=c['agent'], by=c.get('by')) if c and d['need'] == S.PERMISSION else dict(asked=c['plan'], left=None if c['plan'].endswith('…') else 0, tool=c['tool']) if c and d['need'] == S.PLAN and c.get('plan') else {}
            if exact.get('permission'): out = [x for x in out if x['kind'] == 'ALLOW']   # what was noted about another question must not stand above "Allow once"
            if out: out[0] = dict(out[0], **exact, **(dict(title=f"May it do this: {c['title']}?") if exact.get('permission') and not c['agent'] and len(w['open']) > 1 else {}))   # one press allows one call, so the title names one
            else: out = [dict(dict(kind='ALLOW' if d['need'] == S.PERMISSION else 'ANSWER', why='', options=[], recommends='', if_nothing='', copy='', src=[], raw=True,
                       title=exact.get('asked') if q else 'Claude has made a plan. May it start?' if c and d['need'] == S.PLAN else 'It asks something that this version of Agentview cannot show. Its window shows it.' if other else (("May it run the command below?" if c['tool'] == 'Bash' and c['detail'].startswith(c['title'].rstrip(' .…')[:40]) else f"May it do this: {c['title']}?") if c else 'It asks for your permission. Its window shows for what.' if d['need'] == S.PERMISSION else d.get('asks') or S.asked_at_end(w['last_say']) or 'It waits for an answer in its window.')), **exact, id=f"{w['id']}:{k or 'wait' + str(d['since'])}:0")]
            out[0]['blocks'] = True
            if d.get('blocks_at'): out[0]['blocks_at'] = d['blocks_at']
        elif d['state'] == S.HIT_ERROR:
            e = self.store.events(w['id'], agent='', kinds=(R.ERROR,), limit=1); t = (e[-1]['text'] if e else '')[:300]
            out.insert(0, dict(kind='DO', error=True, title=AFTER_ERROR.get(w.get('error'), 'Claude had an error. Send "go on" to try again.'), why=t, options=[], recommends='', if_nothing='Nothing goes on in this session.', copy='', src=[], blocks=w.get('error') != 'rate_limit', id=f"{w['id']}:error:{d['since']}"))
        out += later
        if not c and d['need'] in (None, S.ASKED_IN_TEXT):
            for x in out:
                if 'place' not in x and not x.get('error'): x['n'] = k; x['place'] = self.place(w, x, None)   # it stands only in the records, because the notes do not know it
                if x.get('place') == PUT_AWAY and x['decided']['by'] == 'OWNER' and not x['decided']['said'].endswith('…') and MARK not in x['decided']['said'] and all(o['label'] != x['decided']['said'] for o in x['options']): x['options'] = [dict(label=x['decided']['said'], leads_to=f'Your own words from "{self.name_of(x["decided"]["work"])}".')] + x['options']   # cut or masked words of the owner are shown and not sent
        out += ready; boss = next((x for x in self.works if x['id'] == w.get('led_by') and not closed(x)), None)
        if boss:   # its questions and results go to the session that leads it. Only when that one does not react for ten minutes, the owner hears of it
            on = self.passed_on(boss, w); out = [x for x in out if x.get('blocks') and (on or self.home.now() - d['since'] > 600_000)]; b = kin.name(boss, self.store.note(boss['id'], 'BOARD'))
            for x in out: x['why'] = (f'{b} leads this session and leaves the answer to you. ' if on else f'{b} leads this session and has not answered for {(self.home.now() - d["since"]) // 60_000} minutes. ') + x['why']
        for x in out: x.update(since=d['since'] if x.get('blocks') or x.get('error') else (w['last_say'] or {}).get('t') or w['last'], work=w['id'], n=c['n'] if c and x.get('blocks') else k)
        for x in out: x['first'] = min(x['since'], self.thinker.first_asked(w, x['title'])) if self.thinker and x['kind'] != 'READY' else self.first_told(w, x) if x['kind'] == 'READY' else x['since']   # `since` tells one question from the next, `first` is for the owner
        back = self.store.get('brought back') or []
        for x in out: x['put'] = x.pop('place', OPEN) == PUT_AWAY and x['id'] not in back or x['id'] in gone   # put away with "Not now", or decided in another session. A question stays in the picture, so that it can come back. A result that was seen is gone
        return [x for x in out if (x['kind'] != 'READY' or not x['put']) and (x.get('blocks') or not about_tokens(x['title']))], rests

    def first_told(self, w, x):
        """When this result was reported first. The last message can repeat it: then an older one of its sources says as much of it, and no file was changed after that."""
        words = long_words(x['title']); said = lambda y: len(words & long_words((self.store.event(w['id'], '', y['n']) or {}).get('text') or ''))
        old = sorted((y for y in x['src'] if y.get('k') == R.SAY and not y.get('agent') and y['t'] < x['since']), key=lambda y: y['t']); last = said(w['last_say']) if old else 0
        return next((y['t'] for y in old if last and said(y) >= last and not any('add' in e for e in self.store.events(w['id'], agent='', kinds=(R.CALL,), after=y['n']))), x['since'])
    def offer(self, w, note):
        """The question of a message about finished work, such as "Shall I add a list?". It stands on the card of the result. One that is settled, or stands at another session, does not."""
        rest = [x for x in note['needs'] if x['kind'] != 'READY']; free = [x['title'] for x in rest if standing(x) == STOPS_NOTHING]
        return len(free) == len(rest) and S.asked_at_end(w['last_say']) or next(iter(free), None)   # the message ends with one of several questions, and only the notes tell them apart
    def place(self, w, x, note):
        """Where a question of this session stands. What its own note gives to another session, which asks it or was answered, is not here. What the owner decided elsewhere is put away and not lost. Everything else stays, with `doubt` when it may be the question of another one, also after that one was answered: two sessions can ask alike, and the answer to one is none to the other."""
        st = standing(x)
        if x['kind'] == 'READY' or not x.get('told', True): return NOT_HERE if st in (SETTLED, WAITS_ELSEWHERE) or x['kind'] != 'READY' or view.IDLE.search(x['title']) or w['decision']['state'] == S.WORKING and (w['turn'] or 0) < (w['last_say'] or {}).get('t', 0) else OPEN   # what went into something newer is not offered any more. Neither is "nothing waits for you", nor a report in the middle of the work. A question that its own messages do not speak of is none
        if st == SETTLED and not x.get('decided'): return NOT_HERE
        of = {} if w['asking'] else self.thinker.others(w, x, note, not note or sum(map(waits, note['needs'])) < 2) if self.thinker else {i: None for i in (x.get('session') if st == WAITS_ELSEWHERE else x.get('perhaps'),) if i}
        now = {i: self.stands(w, i, at) for i, at in of.items()}
        if now: x['doubt'] = now
        if st == WAITS_ELSEWHERE and now.get(x.get('session')) in (ASKS, WENT_ON): return NOT_HERE
        return PUT_AWAY if x.get('decided') else CAN_WAIT if st == STOPS_NOTHING else OPEN
    def stands(self, w, sid, at):
        """What became of a question at the session that perhaps asks it. at: the last record of that session when the note of this one was made, or None. A report can point to another report, so they are followed. In a ring nobody knows who asks, and everybody keeps the question."""
        v = self.reached(sid)
        if not v: return AWAY
        since = dict(after=at) if at is not None else dict(since=(w['last_say'] or {}).get('t', 0) + 1); said = any(e.get('via') != 'AUTO' and answers(e['text']) for e in self.store.events(sid, agent='', kinds=(R.ASK,), **since))
        if said and at is not None: return WENT_ON
        l, todo, seen = around(self.store, self.works), [sid], set()
        while todo:
            u = l.get(i := todo.pop()); seen.add(i)
            if i == w['id'] or not u: continue
            if u['asks']: return ASKS
            todo += [to for to, _ in u['reports'] if to not in seen and self.reached(to)]
        if said: return WENT_ON
        if w['id'] in seen or l.get(sid, {}).get('unread'): return SILENT   # a ring, or it said something that is not read yet
        return WENT_ON if (v['tip'] > at if at is not None else max((e or {}).get('t', 0) for e in (v['last_ask'], v['last_say'])) > (w['last_say'] or {}).get('t', 0)) else SILENT
    def reached(self, sid): return next((v for v in self.works if v['id'] == sid and v['alive'] and v['decision']['state'] != S.MACHINE_UNREACHABLE), None)
    def name_of(self, sid): return self.called.get(sid) or next((kin.name(v, self.store.note(sid, 'BOARD')) for v in self.works if v['id'] == sid), 'another session')
    def note_of(self, w): return self.store.need(w['id'], k) if (k := need_key(w, self.store.note(w['id'], 'BOARD'))) else None
    def not_asked(self, sid, title, n):
        """Why the answer to a card must not go to this session, or None. The card named the receiver, so only what is certainly wrong is refused: the session went on, or its own note says that another one waits for this, and that one asks it."""
        w = self.find(sid); note = self.note_of(w) if not closed(w) else None; now = [x for x in self.needs(w, set(), self.store.note(w['id'], 'BOARD')) if x['kind'] != 'READY']
        if n is not None and now and all(x['n'] != n for x in now): return 'It has gone on since it asked this.'
        x = max((x for x in (note or {}).get('needs', []) if x['kind'] != 'READY'), key=lambda x: (likeness(title, x['title']), standing(x) != WAITS_ELSEWHERE), default=None)
        if not x or standing(x) != WAITS_ELSEWHERE or likeness(title, x['title']) <= .5 or self.stands(w, x.get('session'), asked_at(note, x.get('session'))) != ASKS: return None
        v = f'"{self.name_of(x["session"])}"'; return f'This question belongs to another session, {v}. Open the question of {v} and answer it there. To write to this session anyway, use its message box.'
    def not_chosen(self, sid, chosen):
        """Why a choice must not be sent, or None. chosen: [{question, options: all that were offered, chosen: the ones that the owner took}], in words. The same words still have to stand on one card of this session, in any order."""
        w = self.find(sid); asked = lambda x: [(q['question'], {o.get('label', '') for o in q['options']}) for q in x.get('questions') or [dict(question=d['title'], options=[dict(label=o) for o in d['options']]) for d in x.get('decisions') or []] or [dict(question=x['title'], options=x['options'])]]
        cards = [asked(x) for x in self.needs(w, set(), self.store.note(w['id'], 'BOARD')) if x['kind'] != 'READY']; same = lambda q: (str(q['question']), {str(o) for o in q['options']})
        return None if any(all(same(q) in card and {str(o) for o in q['chosen']} <= same(q)[1] for q in chosen) for card in cards) else 'What it asks has changed since you chose. Read it again, and choose again.'
    def passed_on(self, boss, w):
        """Has the session that leads this one told the owner about its question?"""
        note = self.store.need(boss['id'], k) if (k := need_key(boss, self.store.note(boss['id'], 'BOARD'))) else None; return any(standing(x) == WAITS_ELSEWHERE and x.get('session') == w['id'] for x in (note or {}).get('needs', []))
    def left_ready(self, w, gone):
        """What was ready when a session was closed stays until the owner has seen it."""
        say, note = w['last_say'], w['last_say'] and self.store.need(w['id'], w['last_say']['n'])
        if not note or not own(w) or w.get('led_by') or say['t'] <= self.looked() or w['last_ask'] and w['last_ask']['t'] > say['t']: return []
        return [x for x in (dict(x, id=f"{w['id']}:{say['n']}:{x.get('key', i)}", since=say['t'], work=w['id'], n=say['n'], offer=self.offer(w, note)) for i, x in enumerate(note['needs']) if x['kind'] == 'READY' and standing(x) != SETTLED) if x['id'] not in gone][:1]

    def open_end(self, w):
        """The question with which a closed session ended, unless the owner wrote something in this project later."""
        q = S.asked_at_end(w['last_say']) if closed(w) and own(w) else None
        return q if q and not any(x['last_ask'] and x['last_ask']['t'] > w['last_say']['t'] and own(x) and kin.near(x['folder'], w['folder']) for x in self.works) else None

    # -- what the owner does ------------------------------------------------
    def looked(self):
        v = self.home.moment and self.home.moment.get('last_looked')
        if v: return R.ms(v)
        v = self.store.get('looked')
        if v is None: v = self.home.now() - 8 * 3600_000; self.store.set('looked', v); self.store.set('looked_first', v)   # first start: the last working day
        return v
    def emptied(self):
        """Is the time from which on something is new the moment when the owner emptied the list? Before that it is only where the list began."""
        return bool(self.store.get('looked_before')) or self.store.get('looked_first') not in (None, self.looked())
    def got_it(self, until):
        now = self.home.now(); before = self.looked(); self.store.get('looked_first') is None and self.store.set('looked_first', 0 if self.store.get('looked_before') else before); self.store.set('looked', max(before, min(int(until), now))); self.store.set('looked_before', before); self.publish()
    def undo_got_it(self):
        b = self.store.get('looked_before')
        if b is not None: self.store.set('looked', b); self.store.set('looked_before', None); self.publish()
    WRONG_FIELDS = dict(text=1500, under=200, address=300, place=200, card=200, page=200)   # what the page may tell about a wrong sentence, and how long it may be
    def wrong(self, b):
        said = {k: redact(str(b.get(k) or ''))[:n] for k, n in self.WRONG_FIELDS.items()}
        if not said['text'].strip(): raise ValueError('There is no sentence to keep.')
        m = re.fullmatch(r'm(\d+)', said['place']); m = self.store.rows('select body from moment where id=?', int(m[1])) if m else []
        return dict(id=self.store.add_wrong(dict(said, note=json.loads(m[0][0]) if m else None, works=self.sessions_of(*re.split(r'[^\w.-]', ' '.join((said['address'], said['place'], said['card'])))))))   # note: what the small model wrote, with the records that it named
    def sessions_of(self, *names):
        """The sessions that a text about these places is of, written down with it, so that it goes when one of them is left out. A place that names a session is about that one only, and not about the others of its project."""
        return sorted({w['id'] for w in self.works if w['id'] in names} or {i for p in self.projects_now if p['pid'] in names for i in p['works']})
    def undo_wrong(self, b): self.store.rows("delete from act where kind='WRONG' and id=?", int(b['id']))
    def switch_opener(self, on): self.opener.on = bool(on); self.store.set('opener', self.opener.saved()); self.publish()
    def dismiss(self, ids):
        gone = [i for i in ids if isinstance(i, (int, str))][:50]; self.store.set('dismissed', ((self.store.get('dismissed') or []) + gone)[-600:])
        for i in gone:
            if isinstance(i, int) and self.store.rows('select 1 from moment where id=?', i): self.store.log('DISMISSED')   # without its text, as in store.py
        self.publish()
    def close_task(self, pid, task, on):
        """The owner says that a task is done, or takes that back. The records are not changed."""
        g = self.group(str(pid))
        if not g: raise NotThere(pid)
        every = self.store.get('closed_tasks') or {}; mine = {k: t for k, t in every.get(g['key'], {}).items() if k != str(task)}
        if on: mine[str(task)[:80]] = self.home.now()
        self.store.set('closed_tasks', {**every, g['key']: mine}); self.publish()
    def undismiss(self, ids):
        """Brings back what was put away. A question that went away together with its task opens this task again."""
        self.store.set('dismissed', [i for i in self.store.get('dismissed') or [] if i not in ids]); self.store.set('brought back', ((self.store.get('brought back') or []) + [i for i in ids if isinstance(i, str)])[-600:])
        for pid, task in {(p['pid'], n['task']) for p in self.projects_now for n in p.get('needs') or [] if n['id'] in ids and n['put'] and not n['ready'] and n['task']}: self.close_task(pid, task, False)
        self.publish()
    def put_project(self, pid, on):
        """The owner puts a whole project away from the first page, or takes that back. No session is closed. See still_put() in view.py."""
        g = self.group(str(pid))
        if not g: raise NotThere(pid)
        every = {k: t for k, t in (self.store.get('put_projects') or {}).items() if k != g['key']}
        if on: every[g['key']] = self.home.now()
        self.store.set('put_projects', every); self.publish()

    # -- one piece of work in depth ------------------------------------------
    def find(self, sid):
        w = next((w for w in self.works if w['id'] == sid.partition('/')[0]), None)
        if not w: raise NotThere(sid)
        return w
    def detail(self, q):
        """Everything for the page of one piece of work. `agent` opens one leading helper with its own story."""
        w = self.find(q['id']); agent = q.get('agent', ''); sid = w['id'] + (f'/{agent}' if agent else ''); boss = next((x for x in self.works if x['id'] == w.get('led_by')), None); p = deep.sub(w, agent) if agent else w
        if not p: raise NotThere(agent)
        team = p['helpers'] + (p['workers'] if not agent else []) + [dict(h, parent='') for h in w['helpers'] if h['id'] == agent]; ids = {h['id'] for h in team}
        self.focus = (sid, time.time())
        asks = [deep.show(e) for e in self.store.events(w['id'], agent='', kinds=(R.ASK,)) if e.get('via') != 'AUTO'][-80:]
        files = {}
        for a, n, b in self.store.rows("select agent, n, body from event where sid=? and k='CALL' and body like '%\"add\":%'" + (' and agent=?' if agent else '') + ' order by t', *([w['id']] + ([agent] if agent else []))):
            e = json.loads(b); f = files.setdefault(os.path.normpath(e.get('file') or '?'), dict(add=0, rem=0, edits=[], created=False)); f['add'] += e['add']; f['rem'] += e['rem']; f['created'] |= bool(e.get('created')); f['edits'].append(dict(n=n, agent=a, t=e['t'], add=e['add'], rem=e['rem']))
        checks = [deep.show(json.loads(b)) for b, in self.store.rows("select body from event where sid=? and k='CALL' and body like '%\"check\":%' and t>? order by t desc limit 60", w['id'], w['last'] - 7 * DAY_MS)]; checks = [c for c in checks if not agent or c.get('agent') in ids][:12]
        if agent:   # the one that is open gets all of its last words
            e = self.store.events(w['id'], agent=agent, kinds=(R.SAY,), limit=1); team = [dict(h, said=e[0]['text'], whole=True) if e and h['id'] == agent else h for h in team]
        moments = self.store.moments(sid, 300); ledger = self.store.note(sid, 'LEDGER'); last = w['last_say'] and dict(w['last_say'], text=self.all_words(w, w['last_say']['n'], '', w['last_say']['text']))
        for a in [*asks[:1], *asks[-1:]]: a['text'] = self.all_words(w, a['n'], '', a.get('text') or '')
        links = self.links(w, [moments, ledger or {}, [a.get('text', '') for a in asks[:3] + asks[3:][-60:]], [c.get('out', '') for c in checks], (last or {}).get('text', '')], agent)
        links = {**self.links(w, [[h['said'] or '' for h in team], [h['asked'] or '' for h in team]]), **links}   # what it says itself comes first
        return dict(id=sid, links=links, said=last, work=None if own(w) else self.work(w, self.looked(), set()), ledger=ledger, open_end=self.open_end(w) if not agent else None, worker=not own(w), host=w['host'], leader=boss and kin.name(boss, self.store.note(boss['id'], 'BOARD')), moments=moments, asks=asks, checks=checks, asked=p['last_ask']['text'] if agent else None,
                    helpers=[{k: h[k] for k in ('id', 'title', 'parent', 'run', 'start', 'end', 'last', 'state', 'now', 'asked', 'calls', 'failed')} | dict(said=(h['said'] or '')[:60_000 if h.get('whole') else 3000]) for h in sorted(team, key=lambda h: h['start'])],
                    files=sorted(({'file': f, **x, 'edits': x['edits'][-40:]} for f, x in files.items()), key=lambda x: -x['edits'][-1]['t'])[:200], writing=bool(self.thinker and self.pages and (any(b[0] == sid for b in self.thinker.busy) or self.thinker.behind(p))))
    def talk(self, q):
        """The conversation of a session as a person had it: what was written to it, its last words of each turn, and what it asked and got as an answer. The newest is the last."""
        w = self.find(q['id']); out, says = [], None
        asked = [json.loads(b) for b, in self.store.rows("select body from event where sid=? and agent='' and k='CALL' and body like '%\"questions\": [{%' order by n desc limit 30", w['id'])]
        for e in sorted(self.store.events(w['id'], agent='', kinds=(R.ASK, R.SAY, R.TURN_END), limit=900) + asked, key=lambda e: e['n']):
            if e['k'] == R.SAY: says = e; continue
            if says: out.append(says); says = None
            if e['k'] == R.CALL: out.append(e)
            elif e['k'] == R.ASK: out.append(e)
        out = [deep.show(e) for e in (out + [says] if says else out)[-60:]]
        for e in out[-8:]:
            if e.get('text'): e['text'] = self.all_words(w, e['n'], '', e['text'])
        return dict(talk=out, links=self.links(w, [e.get('text') or '' for e in out]))
    STREAM = (R.ASK, R.PEER, R.SAY, R.THINK, R.CALL, R.NOTE, R.STOP, R.COMPACT, R.ERROR, R.COMMAND)
    def conversation(self, q):
        """Everything that happened in the conversation of a session, in its order: the words of both, each step between them, and the commands of the owner. The newest `take` entries. `more`: there are older ones."""
        w = self.find(q['id']); take = max(20, min(int(q.get('take') or 300), 5000)); es = self.store.events(w['id'], agent='', kinds=self.STREAM, limit=take + 1); more = len(es) > take; es = sorted(es, key=lambda e: e['n'])[-take:]; out = []
        for e in es:
            d = deep.show(e)
            if e['k'] == R.CALL:   # the record itself is one press away
                for k in ('detail', 'agent') + (() if e['status'] == R.FAILED else ('out',)): d.pop(k, None)
                if d.get('out'): d['out'] = d['out'][-600:]
                if e.get('plan'): d['plan'] = e['plan']
                if e.get('tool') in ('Agent', 'Task'): d['helper'] = next((h['id'] for h in w['helpers'] if h.get('call') == e['n'] or h['title'] == e['title'] and abs(h['start'] - e['t']) < 60_000), None)
            out.append(d)
        for e in [e for e in out if e['k'] in (R.SAY, R.ASK)][-6:]: e['text'] = self.all_words(w, e['n'], '', e['text'])
        return dict(stream=out, more=more, links=self.links(w, [e.get('text') or '' for e in out if e['k'] in (R.SAY, R.ASK, R.PEER)]))
    def folders(self, q):
        """Folders that the owner can start a session in: the known ones, and those that lie beside them."""
        own = {w['folder'] for w in self.works if w.get('local', True) and w['folder'] and os.path.isdir(w['folder'])}; out = set(own)
        for up in {os.path.dirname(f) for f in own} - {'/', '/tmp', '/home'}:
            try: out |= {x.path for x in os.scandir(up) if x.is_dir() and not x.name.startswith('.')}
            except OSError: pass
        return dict(folders=sorted(f for f in out if not left_out(f))[:400])
    def subagent(self, q):
        """Everything about one subagent, also about a headless session that a program started."""
        w = self.find(q['id']); h = next((h for h in w['helpers'] if h['id'] == q['agent']), None); worker = None if h else next(h for h in w['workers'] if h['id'] == q['agent'])
        d = deep.agent(self.store, w, h or worker, not h); of = self.find(d['sid']) if worker else w
        if d['asked_n'] or h: d['asked'] = self.all_words(of, d['asked_n'], d['agent'], d['asked'])
        for k in ('said', 'says_now'): d[k] = d[k] and self.all_words(of, d['said_n'], d['agent'], d[k])
        if d['gave']: d['said'] = self.read_again(of, d['gave'], d['agent']) or d['said']
        return dict(d, links=self.links(self.find(d['sid']) if worker else w, [d['asked'], d['said'] or '', d['says_now'] or '', (d['used'] or {}).get('text', ''), [e.get('text') or e.get('title') or '' for e in d['talk']], [f['file'] for f in d['files']]], d['agent']))
    def all_words(self, w, n, agent, text):
        """The whole text when only its beginning is stored. When its computer does not answer, the beginning stays and says that it is one."""
        return text if not deep.is_short(text) else self.read_again(w, n, agent) or text.rstrip('…') + ' … (The rest cannot be read now.)'
    def read_again(self, w, n, agent):
        try: d = deep.whole(self.home, self.store, w['id'], n, agent) if w['local'] else self.ask_other(w, '/whole', n=n, agent=agent)
        except (OSError, ValueError, KeyError): d = None
        return d and d['text']
    def evidence(self, q): return self.with_links(self.find(q['id']), deep.evidence(self.store, q['id'], json.loads(q['src'])))
    def thing(self, q): w = self.find(q['id']); d = self.things.open(w, q['path'], q.get('near', '')); at = d.get('path') or q['path']; return dict(d, links=self.links(w, [d.get('text') or ''], beside=at.rstrip('/') if at.endswith('/') else os.path.dirname(at)))
    def with_links(self, w, records): return dict(records=records, links=self.links(w, [[e.get('text'), e.get('detail'), e.get('out'), e.get('title')] for e in records]))
    def around(self, q): w = self.find(q['id']); return self.with_links(w, deep.around(self.store, w['id'], int(q['n']), q.get('agent', '')))
    def where(self, q): return self.things.where(self.find(q['id']), str(q['name'])[:500]) or {}
    def diff(self, q):
        w, n, agent = self.find(q['id']), int(q['n']), q.get('agent', '')
        d = deep.diff(self.home, self.store, w['id'], n, agent) if w['local'] else self.ask_other(w, '/diff', n=n, agent=agent)
        return d or dict(lines=[], why='The records do not hold this change any more.' if w['local'] or w['reach'] == remote.HERE else f'{remote.away(w)}, so this change cannot be read.')
    def commit(self, q):
        """A commit that a text names, and what the records say around it."""
        w = self.find(q['id']); c = self.things.commit(w, q['name']); links = self.links(w, [c['title'], c['text']]) if c else {}
        if c:
            there = set(self.things.exists(w, [f['path'] for f in c['files']]))
            for f in c['files']: f['there'] = f['path'] in there
        return dict(commit=c, links=links)
    def ask(self, body):
        """Starts an answer. The page asks for it again with the id until it is there. project: all sessions of this project are searched, and no other."""
        q = str(body['question']).strip()[:1000]; sid = body.get('id'); pid = body.get('project')
        if not q or not self.thinker: raise ValueError('No question')
        if sid: self.find(sid)
        about = self.about(pid)
        i = str(len(self.answers) + 1); self.answers[i] = dict(state='LOOKING', question=q, t=int(time.time() * 1000)); self.store.log('ASKED', question=q, work=sid, project=pid, works=self.sessions_of(pid))
        def go():
            self.thinker.model.asked += 1
            try: a = deep.ask(self.store, self.thinker.model, about, q, sid, page=deep.page_now(self.projects_now, sid, pid)); self.answers[i].update(a, links=self.links_of_answer(a, sid, about), state='ANSWERED')
            except Exception as e: self.answers[i].update(state='FAILED', why=str(e)[:200])
            finally: self.thinker.model.asked -= 1
        threading.Thread(target=go, daemon=True).start(); return dict(ask=i)
    def about(self, pid):
        """The sessions of one project, or of all."""
        g = self.group(str(pid)) if pid else None
        if pid and not g: raise NotThere(pid)
        return [w for w in (g['works'] if g else self.works) if own(w)]
    def answer(self, q): return self.answers[q['ask']]
    def links_of_answer(self, a, sid, about):
        """The names in an answer lead somewhere too. The works whose records it used are asked first."""
        ids = list(dict.fromkeys([e['work'].partition('/')[0] for e in a['src'] if e.get('work')] + ([sid.partition('/')[0]] if sid else [w['id'] for w in about if len(about) < 12]))); text = [a['answer'], a.get('not_known') or '']; out = {}
        own_ = sorted((w for w in self.works if own(w)), key=lambda w: (w['id'] not in ids, ids.index(w['id']) if w['id'] in ids else -w['last']))
        for w in own_[:12]:
            for n, x in self.links(w, text).items():
                if n not in out or ('rec' in out[n] or 'find' in out[n]) and not ('rec' in x or 'find' in x): out[n] = dict(x, of=w['id'])   # a place to open beats a record that only names it
        for p in self.projects_now:
            if len(p['name']) > 3: out.setdefault(p['name'], dict(project=p['pid']))
        return out
    def opened(self, body):
        if self.store.rows('select 1 from moment where id=?', int(body['moment'])): self.store.log('OPENED')

    def set_zone(self, body):
        """An empty name means the zone of the computer."""
        z = body.get('zone') or None
        if z and not times.valid(z): raise ValueError('This time zone is not known.')
        self.store.set('zone', z); self.zone = times.use(z); self.publish()

    def past(self, q):
        """What the page showed at an earlier time."""
        r = self.store.past(int(q['t'])); times = [t for t, in self.store.rows('select t from past order by t')]
        if not r: return dict(times=[])
        p = json.loads(r[1]); known = {w['id'] for w in self.works}; gone = {w['id'] for w in p['works'] if w['id'] not in known and left_out(w.get('folder'))}   # a session for tests is not part of the past either
        for k in ('works', 'settled', 'needs'):
            if isinstance(p.get(k), list): p[k] = [x for x in p[k] if x.get('id') not in gone and x.get('work') not in gone]
        if isinstance(p.get('projects'), list): p['projects'] = [x for x in p['projects'] if not x.get('works') or set(x['works']) - gone]
        return dict(t=r[0], times=times, picture=p)

    def actions(self):
        """Everything the page can ask for. Nothing else exists. What the owner presses right after a start waits until the open sessions are read, because before that none is known."""
        def after_reading(do): return lambda b: (self.read.wait(20), do(b))[1]
        d = dict(read={'/read/project': self.project, '/read/task': self.task, '/read/code': self.code, '/read/changed': self.changed, '/read/steps': self.steps, '/read/work': self.detail, '/read/agent': self.subagent, '/read/talk': self.talk, '/read/conversation': self.conversation, '/read/folders': self.folders, '/read/window': lambda q: manage.at_window(self, 'window', dict(q, **(dict(work=self.find(q['work'])['id']) if q.get('work') else {}))), '/read/evidence': self.evidence, '/read/around': self.around, '/read/where': self.where, '/read/diff': self.diff, '/read/pictures': self.pictures, '/read/commit': self.commit, '/read/thing': self.thing, '/read/answer': self.answer, '/read/past': self.past, '/read/wrong': lambda q: dict(list=self.store.wrongs()), '/read/on-screen': lambda q: manage.on_screen(self, self.find(q['id'])['id']), '/read/sending': lambda q: manage.status(self, q['id'])},
                    do={'/do/got-it': lambda b: self.got_it(b['until']), '/do/undo-got-it': lambda b: self.undo_got_it(), '/do/zone': self.set_zone, '/do/wrong': self.wrong, '/do/wrong-undo': self.undo_wrong, '/do/opener': lambda b: self.switch_opener(b['on']), '/do/small-model': lambda b: self.switch_model(b['on']), '/do/notifier': lambda b: self.switch_notifier(b['on']), '/do/notify-try': lambda b: self.notify('Agentview can reach you here', 'This is how it looks when an agent cannot go on without you.', tries=1), '/do/dismiss': lambda b: self.dismiss(b['ids']),
                        '/do/undismiss': lambda b: self.undismiss(b['ids']), '/do/project-put': lambda b: self.put_project(b['pid'], b['on']), '/do/task-done': lambda b: self.close_task(b['pid'], b['task'], b['on']), '/do/ask': self.ask, '/do/send': lambda b: manage.send(self, b), '/do/start': lambda b: manage.start(self, b), '/do/carry-on': lambda b: manage.carry_on(self, b), '/do/stop-turn': lambda b: manage.stop_turn(self, b), '/do/keys': lambda b: manage.at_window(self, 'keys', b), '/do/picture': lambda b: manage.at_window(self, 'picture', b), '/do/opened': self.opened})
        d['do'] = {k: f if k == '/do/small-model' else after_reading(f) for k, f in d['do'].items()}; return d
