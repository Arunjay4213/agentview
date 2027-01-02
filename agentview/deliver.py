"""Bring the owner's answer or message to a running Claude Code session, and say honestly what became of it.

Only sessions inside tmux can be reached. Everything is read from the session's window before a key is pressed:
the same process, the same open question, the same dialog. If one of them differs, nothing is sent.
Text goes in as one bracketed paste out of a tmux buffer. It is never a key name and never part of a shell command.
Only the session's own records make an answer DELIVERED, never the fact that keys were pressed.
"""
import base64
import glob
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass

from . import records as R
from . import state as S
from .redact import redact, redact_all
from .sources import in_words, is_alive
from .store import NotThere

# Ways to a session
TMUX = 'TMUX'
COPY_ONLY = 'COPY_ONLY'       # the page shows the window to go to and a "Copy answer" button

# What can be sent
OPTION = 'OPTION'             # offered options of an open question
TEXT = 'TEXT'                 # own words as the answer to an open question
PERMISSION = 'PERMISSION'     # allow once, or deny
MESSAGE = 'MESSAGE'           # a new message to a session that waits for nothing
COMMAND = 'COMMAND'           # a command of Claude Code ("/model") or of the shell ("! git status"), which the owner typed as one. Every other text goes in as words
CHOICE = 'CHOICE'             # one row of the dialog in the window: a plan, or a permission for more than once
STOP = 'STOP'                 # one Escape, which ends the turn that runs now
KINDS = (OPTION, TEXT, PERMISSION, MESSAGE, COMMAND, CHOICE, STOP)

# States of one sending
SENDING = 'SENDING'
DELIVERED = 'DELIVERED'       # the session's own records show it
FAILED = 'FAILED'             # keys were pressed, but the answer did not get through
REFUSED = 'REFUSED'           # nothing was sent, because something was not as the owner saw it
UNKNOWN = 'UNKNOWN'           # sent, and nothing has proved it yet
MOVES = {'begin': (None, SENDING), 'press': (SENDING, SENDING), 'refuse': (SENDING, REFUSED), 'fail': (SENDING, FAILED), 'prove': (SENDING, DELIVERED), 'give_up': (SENDING, UNKNOWN),
         'prove_late': (UNKNOWN, DELIVERED), 'fail_late': (UNKNOWN, FAILED)}

PROOF_SECONDS = 30
SCREEN_SECONDS = 4            # how long the window may take to show the effect of a key
MAX_TEXT = 50_000
COMMAND_SECONDS = 5           # a command that prints only when it has ended is not waited for
LEAVE_WORDS = {'exit', 'quit', 'logout', 'bye'}   # typed alone, some of these end the session

class Refused(Exception): pass    # nothing was sent
class Held(Refused):               # nothing was sent, because another text stands in the input line. The owner can say that it may go
    def __init__(self, text): super().__init__('Its input line holds a text that was not sent yet.'); self.text = text
class Broken(Exception): pass     # something was pressed, then the window did not show what it should

# -- the way ---------------------------------------------------------------

def ways(work):
    """For one picture of a piece of work: dict(way, why, kinds, look). `kinds` is what can be sent now.
    `look` means that the records do not hold the question, so the page has to ask `on_screen` for it."""
    d = work['decision']
    def r(way, why, kinds=(), look=False): return dict(way=way, why=why, kinds=list(kinds), look=look)
    if not work.get('local', True): return r(COPY_ONLY, 'It runs on another computer.')   # manage.py asks the computer where it runs
    if d['state'] in (S.ENDED, S.DIED, S.MACHINE_UNREACHABLE) or not work.get('pid'): return r(COPY_ONLY, 'Its program is not running.')
    if work.get('by_program'): return r(COPY_ONLY, 'It was started by a program and has no window to type into.')
    if not work.get('tmux'): return r(COPY_ONLY, 'It runs in an ordinary terminal window, and nothing can type there safely.')
    if not shutil.which('tmux'): return r(COPY_ONLY, no_tmux())
    if d['state'] != S.NEEDS_YOU or d['need'] == S.ASKED_IN_TEXT: return r(TMUX, None, [MESSAGE, COMMAND])
    if d['need'] == S.PLAN: return r(TMUX, None, [CHOICE], look=True)
    if d['need'] == S.QUESTION: return r(TMUX, None, [OPTION, TEXT])
    return r(TMUX, None, [PERMISSION, CHOICE] if d['need'] == S.PERMISSION else [OPTION, TEXT], look=len(work['open']) != 1 or d['need'] == S.UNKNOWN_INPUT or any(h['state'] == S.RUNNING for h in work['helpers']))   # with several open calls only the window says which one asks

def no_tmux():
    """One sentence for a computer without tmux, or None."""
    if shutil.which('tmux'): return None
    how = next((c for tool, c in (('brew', 'brew install tmux'), ('apt', 'sudo apt install tmux'), ('dnf', 'sudo dnf install tmux'), ('pacman', 'sudo pacman -S tmux'), ('zypper', 'sudo zypper install tmux'), ('apk', 'sudo apk add tmux')) if shutil.which(tool)), None)
    return 'The program tmux is not installed on this computer. ' + (f'This command installs it: {how}' if how else 'Install it with the package manager of this computer.')

# -- the log ---------------------------------------------------------------

_lock = threading.RLock()
_running = {}                  # work id -> sending id, only while this program works on it

def _last(store, id):
    for body, in store.rows("select body from act where kind in ('SEND', 'START') order by id desc"):   # manage.py writes the starts
        act = json.loads(body)['act']
        if act['id'] == id: return act
    return None

def _move(store, act, move, why=None, moves=MOVES, row='SEND'):
    """The only place where a sending changes its state. Every step stays in the table `act`."""
    before, after = moves[move]
    if act.get('state') != before: raise ValueError(f'{move} is not possible from {act.get("state")}')
    act.update(state=after, why=why, t=int(time.time() * 1000))
    store.log(row, act={**act, 'proof': {k: v for k, v in act['proof'].items() if k != 'screen'}} if act.get('proof') else act); return act   # what stood in the window can hold a secret

def _shown(act): return {k: act.get(k) for k in ('id', 'state', 'why', 't', 'work', 'kind', 'n', 'agent', 'said', 'held', 'menu', 'next')}

def status(app, id):
    """The state of one sending, for the page. KeyError when this id was never used."""
    with _lock:
        act = _last(app.store, str(id))
        if not act: raise NotThere(id)
        if act['state'] == SENDING and _running.get(act['work']) != act['id']: _move(app.store, act, 'give_up', 'Agentview was restarted while it was sending. Look at the window.')
        if act['state'] == UNKNOWN and act.get('proof') and (act['proof']['kind'] != PERMISSION or act['proof']['call']):   # a long command is written down only when it has ended
            found = _proof(act['proof'])
            if found: _move(app.store, act, 'prove_late' if found[0] else 'fail_late', found[1])
        return _shown(act)

# -- sending ---------------------------------------------------------------

def send(app, body, ours=False):
    """Start one sending and return its state at once. Ask `status` for what becomes of it.

    body: id (random, made by the page), work, kind, pid, procStart, and
      n        the number of the open call, or of the message that ends with a question. MESSAGE may leave it out.
      agent    the helper that made the open call, '' or left out for the main agent
      mark     instead of n, when the question came from `on_screen`
      answers  for OPTION and TEXT, one per question: {options: [1, 3], text: 'own words' or None}
      allow    for PERMISSION: true or false
      text     for MESSAGE and COMMAND, and for a CHOICE that takes words
      pictures for MESSAGE: names that `keep_picture` gave
      choice   for CHOICE: the number of the row, with `mark` from `on_screen`
      question for MESSAGE that answers a card: its title. See still_asked
      chosen   the options that the owner chose, with the question and all that was offered, in words. See App.not_chosen. `checked`: the computer that drew the card has looked already
    `ours` is for a session that manage.py has just started: the works do not know it yet.
    """
    id, kind = str(body['id']), body['kind']
    if not re.fullmatch(r'[\w-]{8,64}', id) or kind not in KINDS: raise ValueError('bad id or kind')
    with _lock:
        old = _last(app.store, id)
        if old: return status(app, id)   # a double press
        said = redact(json.dumps(body.get('answers'), ensure_ascii=False) if kind in (OPTION, TEXT) else str(body.get('text')) if kind in (MESSAGE, COMMAND) else f"choice {body.get('choice')} {body.get('label') or ''} {body.get('text') or ''}".strip() if kind == CHOICE else 'stop its turn' if kind == STOP else 'allow once' if body.get('allow') is True else 'deny')
        act = _move(app.store, dict(id=id, work=str(body['work']), kind=kind, n=body.get('n'), agent=body.get('agent') or '', said=said[:MAX_TEXT]), 'begin')
        if act['work'] in _running: return _shown(_move(app.store, act, 'refuse', 'Another answer to this session is being sent right now.'))
        _running[act['work']] = id
    threading.Thread(target=_carry_out, args=(app, act, dict(body), ours), daemon=True).start()
    return _shown(dict(act))

def _carry_out(app, act, body, ours):
    pane = None
    def end(move, why):
        with _lock: _running.pop(act['work'], None); _move(app.store, act, move, why)
        wake = getattr(app, 'wake', None); wake and wake.set()   # the owner waits for what became of it: read the records now
    try:
        work, pane = _target(app, body, ours)
        act['proof'] = {OPTION: _send_answers, TEXT: _send_answers, PERMISSION: _send_permission, MESSAGE: _send_message, COMMAND: _send_command, CHOICE: _send_choice, STOP: _send_stop}[body['kind']](app, work, pane, body)
        with _lock: _move(app.store, act, 'press')   # where to look for the proof, also when this program is started again before it is there
        began = time.time(); until = began + PROOF_SECONDS
        while time.time() < until:
            found = _proof(act['proof']) or body['kind'] in (COMMAND, CHOICE) and _seen_in_window(app, act, pane, body, time.time() - began)
            if found: return end('prove', found[1]) if found[0] else end('fail', found[1] + _left_over(pane))
            if body['kind'] == STOP and time.time() > until - PROOF_SECONDS + 3 and _live(app, body['work']).get('status') == 'idle':   # before the first word of an answer there is nothing to write down
                return end('prove', 'It was stopped before it had said anything.' + (' The last message stands in its input line again.' if pane.screen().input() else ''))
            time.sleep(.3)
        end('give_up', 'The keys were sent, but its records do not show the answer yet. A long command is written down only when it has ended.' if body['kind'] == PERMISSION else 'The keys were sent, but its records do not show it. Look at the window.')
    except Held as e: act['held'] = dict(text=redact(e.text)[:600], mark=digest(e.text)); end('refuse', str(e))
    except Refused as e: end('refuse', str(e))
    except Broken as e: end('fail', str(e))
    except Exception as e:   # a wrong body, a changed record format, tmux gone in between
        why = f'{type(e).__name__}: {e}'[:200]
        end('give_up', f'Something went wrong after the first key: {why}. Look at the window.') if pane and pane.pressed else end('refuse', f'Agentview made an error: {why}')

def unknown(app):
    """Why a session is not there. After a start that has much to read it is only not read yet."""
    return 'Agentview has just started and still reads the records. Press again in a moment.' if app.home.unread else 'This session is not known on this computer.'

def _left_over(pane):
    """When the dialog closed at the very moment of the key press, the key landed in the input line. It is not sent from there, but the owner should know."""
    held = pane.screen().input(); return f' "{held}" now stands in its input line and was not sent.' if held and len(held) == 1 else ''

def _target(app, body, ours):
    """The work and its window, if it is still the same process that the owner saw."""
    work = next((w for w in app.works if w['id'] == body['work'] and w.get('local', True)), None)
    if ours: work = dict(id=body['work'])
    elif not work: raise Refused(unknown(app))
    elif ways(work)['way'] != TMUX: raise Refused(ways(work)['why'])
    live = _live(app, body['work'])
    if live['pid'] != body['pid'] or str(live.get('procStart')) != str(body['procStart']): raise Refused('The program was replaced by another one since the page was drawn.')
    if (live.get('entrypoint') or '').startswith('sdk'): raise Refused('It was started by a program and has no window to type into.')
    waiting = live.get('status') == 'waiting'
    if body['kind'] == STOP and live.get('status') != 'busy': raise Refused('It waits for an answer. Answer it or deny it, then it goes on or stops.' if waiting else 'It does not work on anything right now.')
    if waiting and body['kind'] in (MESSAGE, COMMAND): raise Refused('It asks something now, or a menu is open in its window. Answer that first, then send your message.')
    if not waiting and body['kind'] not in (MESSAGE, COMMAND, STOP): raise Refused('It does not wait for an answer any more.')
    return work, _find_pane(live)

def runs(live):
    """`is_alive` is also true for a program that has ended while its window has not taken note of that yet. It keeps its number until then."""
    return is_alive(live) and not subprocess.run(['ps', '-o', 'stat=', '-p', str(live['pid'])], capture_output=True, text=True, timeout=5).stdout.strip().startswith('Z')

def _live(app, sid):
    """The one running process that has this session open."""
    found = []
    for f in glob.glob(app.home.root + '/sessions/*.json'):
        try: d = json.load(open(f))
        except (OSError, ValueError): continue
        if isinstance(d, dict) and d.get('sessionId') == sid and runs(d): found.append(d)
    if not found: raise Refused('Its program is not running any more.')
    if len(found) > 1: raise Refused('Two programs have this session open, so it is not clear which one should get the answer.')
    return found[0]

# -- tmux ------------------------------------------------------------------

def _tmux(socket, *args, text=None):
    """Runs tmux without a shell. Raises OSError when tmux says no."""
    p = subprocess.run(['tmux', '-S', socket, *args], input=text, capture_output=True, text=True, timeout=5, errors='replace')
    if p.returncode: raise OSError(p.stderr.strip() or 'tmux failed')
    return p.stdout

def tmux_folder(): return os.path.join(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}')

def locate(live):
    """(socket, pane, its flags, name of its tmux session), or None.
    The live file names the pane but not the tmux server, and pane numbers repeat between servers.
    The terminal device settles it: only one pane on this computer has the device that the process writes to."""
    m = re.search(r'(%\d+)$', live.get('tmux') or '')
    tty = m and subprocess.run(['ps', '-o', 'tty=', '-p', str(live['pid'])], capture_output=True, text=True, timeout=5).stdout.strip()
    if not tty: return None
    for socket in {*glob.glob(tmux_folder() + '/*'), *filter(None, [os.environ.get('TMUX', '').split(',')[0]])}:
        try:
            if not stat.S_ISSOCK(os.stat(socket).st_mode): continue
            panes = _tmux(socket, 'list-panes', '-a', '-F', '#{pane_id} #{pane_tty} #{pane_in_mode} #{pane_synchronized} #{pane_input_off} #{session_name}')
        except (OSError, subprocess.SubprocessError): continue
        for p in panes.split('\n'):
            p = p.split(' ', 5)
            if p[0] == m[1] and p[1] == '/dev/' + tty: return socket, m[1], p[2:5], p[5]
    return None

def _find_pane(live):
    """The window of a process, when keys that go in there now reach this process and nothing else."""
    if not live.get('tmux'): raise Refused('It does not run in tmux.')
    out = subprocess.run(['ps', '-o', 'pgid=,tpgid=', '-p', str(live['pid'])], capture_output=True, text=True, timeout=5).stdout.split()
    if len(out) != 2: raise Refused('Its program is not running any more.')
    if out[0] != out[1]: raise Refused('Another program is in front in its window.')   # for example after Ctrl+Z, when the command line behind it would get the text
    found = locate(live)
    if not found: raise Refused('Its tmux window was not found.')
    socket, pane, (scrolled, several, closed), _ = found
    if scrolled != '0': raise Refused('Its tmux window is scrolled back or in copy mode. Press q there first.')
    if several == '1': raise Refused('Its tmux window sends every key to several panes.')
    if closed == '1': raise Refused('Its tmux window does not take input.')
    return Pane(socket, pane)

@dataclass
class Pane:
    socket: str
    id: str
    pressed: bool = False
    def screen(self): return Screen(_tmux(self.socket, 'capture-pane', '-p', '-e', '-t', self.id))
    def whole(self, s):
        """The same window with room for a long request, or `s`. A long request runs out of its window at the top and is kept nowhere else. Only while nobody has the window open, and it gets its old size back. No key is pressed."""
        ask = lambda f: _tmux(self.socket, 'display-message', '-p', '-t', self.id, f).strip()
        if s.whole() or ask('#{session_attached} #{window_panes}') != '0 1' or ask('#{window_active_clients}') not in ('', '0'): return s
        high, own = ask('#{window_height}'), _tmux(self.socket, 'show-options', '-wqv', '-t', self.id, 'window-size').strip()
        try:
            _tmux(self.socket, 'resize-window', '-t', self.id, '-y', '600')
            for _ in range(10):
                time.sleep(.12); t = self.screen()
                if t.permission() and t.whole(): time.sleep(.1); t = self.screen(); return t if t.permission() and t.whole() else s
        finally:
            _tmux(self.socket, 'resize-window', '-t', self.id, '-y', high); _tmux(self.socket, 'set-option', '-w', *([] if own else ['-u']), '-t', self.id, 'window-size', *([own] if own else []))
        return s
    def press(self, key):
        """The keys that answer a question. What the owner presses in the window itself goes through window.py."""
        if key not in ('Enter', 'Down', 'Escape', 'C-u') and not re.fullmatch('[1-9]', str(key)): raise ValueError('not a key that may be pressed')
        self.pressed = True; _tmux(self.socket, 'send-keys', '-t', self.id, str(key))
    def type(self, text):
        """Letters, one after the other, and never the name of a key."""
        self.pressed = True; _tmux(self.socket, 'send-keys', '-l', '-t', self.id, '--', text[:-1] + '\\;' if text.endswith(';') else text)   # tmux would take the last one as the end of its own command
    def paste(self, text):
        self.pressed = True; name = 'agentview-' + secrets.token_hex(6)   # two sendings at the same time must not share a buffer
        _tmux(self.socket, 'load-buffer', '-b', name, '-', text=text); _tmux(self.socket, 'paste-buffer', '-p', '-r', '-d', '-b', name, '-t', self.id)
    def wait(self, test, problem):
        """Looks until the window shows what `test` wants. Returns what the test returned."""
        until = time.time() + SCREEN_SECONDS
        while True:
            found = test(self.screen())
            if found: return found
            if time.time() > until: raise Broken(problem)
            time.sleep(.08)

# -- reading the window ----------------------------------------------------

def norm(s): return re.sub(r'[\s│]+', '', s)          # windows wrap lines, so spaces and line ends do not count
ROW = re.compile(r'^\s*(❯)?\s*([1-9])\.\s+(?:\[(.)\]\s?)?(.*)$')
RULE = re.compile(r'^\s*─{10}')
ESCAPE = re.compile(r'\x1b\[([\d;:]*)m|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()].|\x1b\[[\d;?]*[A-Za-z]|[\x0e\x0f]')

class Screen:
    """What a window shows: its lines, and for each character whether it is printed faintly (hints and suggestions are)."""
    def __init__(self, raw):
        self.lines, self.faint, faint, cursor = [], [], False, False
        for line in raw.rstrip().split('\n'):
            text, marks, at = '', [], 0
            for m in [*ESCAPE.finditer(line), None]:
                part = line[at:m.start() if m else None]; text += part; marks += [faint or cursor and 'cursor'] * len(part)
                if not m: break
                at = m.end(); codes = re.split('[;:]', m[1] or '0') if m[1] is not None else []
                while codes:
                    c = codes.pop(0) or '0'
                    if c in ('38', '48', '58') and codes: del codes[:{'5': 2, '2': 4}.get(codes[0], 1)]   # a color, its numbers mean nothing else
                    elif c == '0': faint = cursor = False
                    elif c == '2': faint = True
                    elif c == '22': faint = False
                    elif c == '7': cursor = True
                    elif c == '27': cursor = False
            self.lines.append(text); self.faint.append(marks)
        self.rows, self.first = self._rows()

    def _rows(self):
        """The last list of numbered choices: [(line, chosen, tick, words)], and the line of the first one."""
        rows = []
        for i, l in enumerate(self.lines):
            m = ROW.match(l)
            if m and m[2] == '1': rows = [(i, m)]
            elif m and rows and int(m[2]) == len(rows) + 1: rows.append((i, m))
        return [(i, bool(m[1]), (m[3] or '').strip(), m[4].strip()) for i, m in rows], rows[0][0] if rows else None

    def row(self, k): return self.rows[k - 1] if 0 < k <= len(self.rows) else None
    def block(self, k):
        """All words of choice k, also those on the next lines."""
        end = self.rows[k][0] if k < len(self.rows) else len(self.lines)
        return norm(self.rows[k - 1][3] + ''.join(self.lines[self.rows[k - 1][0] + 1:end]))
    def head(self):
        """The dialog above its choices, from the last full line on."""
        if self.first is None: return []
        start = max((i for i in range(self.first) if RULE.match(self.lines[i])), default=-1)
        return self.lines[start + 1:self.first]
    def footer(self): return norm(''.join(self.lines[self.first or 0:]))

    def shows(self, q):
        """Is this question open here, with these options?"""
        labels = [o['label'] for o in q['options']]; above = norm(''.join(self.head())); asked = norm(q['question'])
        if not self.rows or len(self.rows) < len(labels) or not (above.endswith(asked) or len(above) >= 12 and asked.endswith(above)): return False
        return 'tocancel' in self.footer().lower() and all(self.block(k).startswith(norm(l)) for k, l in enumerate(labels, 1))

    def own_words_row(self, q):
        k = len(q['options']) + 1; return k if self.row(k) and re.match('Type something', self.row(k)[3]) else None

    def whole(self):
        """Does the window show the dialog from its first line on?"""
        return self.first is not None and any(RULE.match(l) for l in self.lines[:self.first]) and not any(re.search(r'(?:…|\.\.\.)\s*\+?\d+ (?:more )?lines', l) for l in self.head())

    def permission(self):
        """(body, whole head) of an open permission request, or None. The body stands between two dotted lines."""
        words = [r[3] for r in self.rows]; head = self.head()
        if not words or words[0] != 'Yes' or not re.match(r'No\b', words[-1]) or 'Doyouwant' not in norm(''.join(head)): return None
        dots = [i for i, l in enumerate(head) if re.match(r'^\s*╌{10}', l)]
        body = head[dots[-2] + 1 if len(dots) > 1 else 0:dots[-1]] if dots else head
        return norm(''.join(body)), norm(''.join(head)), len(dots) > 1

    def choices(self):
        """The words of each row. A long one goes on in the next lines, and below the last one stands what the keys do."""
        return [' '.join([r[3]] + [l.strip() for l in self.lines[r[0] + 1:self.rows[i + 1][0]] if l.strip()] if i + 1 < len(self.rows) else [r[3]]) for i, r in enumerate(self.rows)]

    def plan(self):
        """(text, whole) of a plan that waits for a yes, or None. It stands between two dotted lines above the question."""
        if not self.rows or not self.rows[0][3].startswith('Yes') or 'Wouldyouliketoproceed' not in norm(''.join(self.head())): return None
        dots = [i for i, l in enumerate(self.lines[:self.first]) if re.match(r'^\s*╌{10}', l)]
        if not dots: return '', False
        return '\n'.join(l[1:] if l.startswith(' ') else l for l in self.lines[dots[-2] + 1 if len(dots) > 1 else 0:dots[-1]]).strip('\n'), len(dots) > 1

    def input(self, sign='❯'):
        """What the input line holds: None when it is not there or not in its normal mode, '' when it is empty. Behind a command Claude Code writes faintly what can follow, and that is not in it."""
        rules = [i for i, l in enumerate(self.lines) if l.startswith('─' * 10)]   # the frame begins at the edge of the window. A line like it inside the text is indented
        if len(rules) < 2 or not self.lines[rules[-2] + 1].startswith(sign): return None
        a, b = rules[-2] + 1, rules[-1]
        cells = [(c, f) for i in range(a, b) for j, (c, f) in enumerate(zip(self.lines[i] + '\n', self.faint[i] + [False])) if i > a or j]
        words = [(c, f) for c, f in cells if not c.isspace()]
        hint = any(f is True for _, f in words) and all(f for _, f in words)   # the cursor stands on the first letter of a hint
        return '' if hint else ''.join(c for c, f in cells if f is not True).strip() if words and words[0][0] in '/!' or sign == '!' else ''.join(c for c, _ in cells).strip()

def matches(tool, given, screen):
    """Does the permission request in the window ask for this very tool call?"""
    p = screen.permission()
    if not p or not isinstance(given, dict): return False
    body, head, whole = p
    if tool == 'Bash':
        want = norm(given.get('command') or '')
        return bool(want) and (body == want if whole else len(body) > 40 and want.endswith(body[-min(len(body), 400):]))   # a long command does not fit, then its end must agree
    path = given.get('file_path') or given.get('notebook_path')
    if path: return norm(os.path.basename(path)) in head
    texts = [norm(v) for v in given.values() if isinstance(v, str) and len(norm(v)) >= 6]
    return any(t in head for t in texts)

def _mark(live, words): return hashlib.sha256(f'{live["pid"]} {live.get("statusUpdatedAt")} {norm(words)}'.encode()).hexdigest()[:16]

def on_screen(app, sid):
    """The open question or permission request as the window shows it, for the times when the records do not hold it yet.
    dict(kind, text, questions, mark), or dict(kind=None, why). Presses nothing."""
    try:
        live = _live(app, sid)
        if live.get('status') != 'waiting': raise Refused('It does not wait for an answer.')
        pane = _find_pane(live); s = pane.screen(); d = _read_dialog(live, s)
        if d['kind'] == PERMISSION: s = pane.whole(s); d.update(text=_read_dialog(live, s)['text'], whole=s.whole())   # the mark stays that of the window as it stands
        return dict(d, text=redact(d['text']), questions=redact_all(d['questions']), choices=redact_all(s.choices()) if d['kind'] in (PERMISSION, PLAN) else None, call=_asked_for(app, sid, s) if d['kind'] == PERMISSION else None)
    except Refused as e: return dict(kind=None, why=str(e))

def blocks_itself(live):
    """When Claude Code blocks the open request by itself, because nobody answers in an unattended session. Its window counts down. None when it says nothing."""
    try: found = locate(live); s = found and norm(_tmux(found[0], 'capture-pane', '-p', '-t', found[1]))
    except (OSError, subprocess.SubprocessError): return None
    m = s and re.search(r'automaticallyblockthisrequestin(?:about)?(?:(\d+):(\d\d)|(\d+)(second|minute))', s)
    return m and int(time.time() * 1000) + 1000 * (int(m[1]) * 60 + int(m[2]) if m[1] else int(m[3]) * (60 if m[4] == 'minute' else 1))

def asks(live):
    """The question in the window, while the records do not hold it yet. None when the window cannot be read."""
    try: d = _read_dialog(live, _find_pane(live).screen())
    except (Refused, OSError, subprocess.SubprocessError): return None
    return redact(d['questions'][0]['question'])[:300] if d['kind'] == OPTION else None

def shows_text(given, screen):
    """Is the new text of this edit what the window shows? For two edits of the same file."""
    text = given.get('new_string') or given.get('content') or ''; body = (screen.permission() or ('',))[0]; lines = [norm(l) for l in text.split('\n') if len(norm(l)) >= 4][-12:]
    return bool(lines) and all(l[:100] in body for l in lines)

def _asked_for(app, sid, s):
    """Which of several open calls the window asks for: {n, agent, title, whole}, or None when it cannot be told apart."""
    w = app.home.works.get(sid); found = []
    for f in w.folds() if w else []:
        for e in list(f.s['open'].values()):
            i = _raw_input(app, sid, e)
            if matches(e['tool'], i, s): found.append((i, dict(n=e['n'], agent=e['agent'], title=e['title'], whole=in_words(i))))
    if len(found) > 1: found = [x for x in found if shows_text(x[0], s)]
    return found[0][1] if len(found) == 1 else None

PLAN = 'PLAN'   # a kind of dialog in `on_screen`. It is answered with a CHOICE
def _read_dialog(live, s):
    head = [l.strip(' │') for l in s.head()]; plan = s.plan()
    if plan: return dict(kind=PLAN, text=plan[0], whole=plan[1], questions=None, mark=_mark(live, ''.join([plan[0], *s.choices()])), about=_mark(live, PLAN))   # without its text: long words of the owner push that out of the window
    if s.permission():
        text = '\n'.join(l for l in head if l and '╌╌╌' not in l); return dict(kind=PERMISSION, text=text, questions=None, mark=_mark(live, text + ''.join(s.choices()[1:-1])), about=_mark(live, text))
    k = next((i for i, r in enumerate(s.rows) if r[3].startswith('Type something')), None)
    top = next((i for i, l in enumerate(head) if re.match(r'(Ask\b|☐|☒|←)', l)), None)
    if k and top is not None and 'tocancel' in s.footer().lower():
        if re.search(r'\bSubmit\b', head[top]): raise Refused('It asks several things at once, and only the first can be read from outside. Answer it in its window.')
        text = ' '.join(l for l in head[top + 1:] if l); options = []
        for i in range(k):
            more = [l.strip(' │') for l in s.lines[s.rows[i][0] + 1:s.rows[i + 1][0]]]; options.append(dict(label=s.rows[i][3], description=' '.join(l for l in more if l)))
        if text: return dict(kind=OPTION, text=text, questions=[dict(question=text, header=re.sub(r'^(Ask\W*|[☐☒←]\s*)', '', head[top]).strip(), options=options, multiSelect=bool(re.search(r'^\s*(❯\s*)?1\.\s+\[', s.lines[s.first])))], mark=_mark(live, text + ''.join(o['label'] for o in options)))
    raise Refused('The dialog in its window could not be read.')

# -- the open question -----------------------------------------------------

def _lines(path, start):
    """The whole records of a file from byte `start` on, each with the place where it begins."""
    with open(path, 'rb') as f:
        f.seek(start); after = start
        for line in f:
            at = after; after += len(line)
            if not line.endswith(b'\n'): return
            if line.startswith(R.SKIP) and not line.startswith(b'{"type":"call-started'): continue
            try: r = json.loads(line)
            except ValueError: continue
            if isinstance(r, dict): yield at, r

def _blocks(r, kind):
    c = (r.get('message') or {}).get('content'); return [b for b in c if isinstance(b, dict) and b.get('type') == kind] if isinstance(c, list) else []

def _files(app, sid):
    w = app.home.works.get(sid)
    if not w: return {'': f'{glob.escape(app.home.root)}/projects/*/{sid}.jsonl'}   # a new session has no file before its first message
    return {'': w.path, **{a: x['tail'].path for a, x in list(w.agents.items())}}

def _open_call(app, body):
    """The recorded call that the owner answers, read again from the file: (raw block, path). Refuses when it was closed."""
    e = app.store.event(body['work'], body.get('agent') or '', int(body['n'])); path = _files(app, body['work']).get(body.get('agent') or '')
    if not e or e['k'] != R.CALL or not path: raise Refused('This question is not in the records.')
    block = None
    for _, r in _lines(path, e['ref'][0]):
        if block is None: block = next((b for b in _blocks(r, 'tool_use') if b.get('id') == e['id']), None)
        if any(b.get('tool_use_id') == e['id'] for b in _blocks(r, 'tool_result')) or r.get('type') == 'user' and R.text_of(r['message'].get('content')).startswith('[Request interrupted'):
            raise Refused('This question was already answered.')
    if not block: raise Refused('This question is not in the records.')
    return block, path

def _dialog(app, pane, body, kind):
    """The dialog as it was read for the page, if the window still shows the same one."""
    d = _read_dialog(_live(app, body['work']), pane.screen())
    if not body.get('mark') or d['kind'] != kind or d['mark'] != body['mark']: raise Refused('The window shows another question now.')
    return d

def _begin(app, sid, path=None):
    """Where the proof has to be looked for: {file: [from here for a call, from here for its result]}.
    Without a known call it can stand anywhere after the start of the oldest open call, or after what was read last."""
    if path: size = os.path.getsize(path) if os.path.exists(path) else 0; return {path: [size, size]}
    folds = {f.agent: f.s for f in app.home.works[sid].folds()}
    return {p: [min([folds[a]['offset']] + [e['ref'][0] for e in list(folds[a]['open'].values())]), os.path.getsize(p)] for a, p in _files(app, sid).items() if a in folds and os.path.exists(p)}

# -- what is sent --------------------------------------------------------

def clean(text, strip=True):
    """Plain text without control characters. An escape character could end the paste early and turn the rest into keys."""
    text = re.sub(r'\r\n?|[\u2028\u2029]', '\n', str(text)).replace('\t', '    ')
    text = re.sub(r'[\x00-\x09\x0b-\x1f\x7f-\x9f]', '', text); text = text.strip() if strip else text
    if len(text) > MAX_TEXT: raise Refused(f'The text is longer than {MAX_TEXT} characters.')
    text.encode()   # half of a character pair cannot be sent
    return text

def _send_answers(app, work, pane, body):
    if body.get('n') is not None: call, path = _open_call(app, body); questions = call['input']['questions']; id = call['id']
    else: questions, path, id = _dialog(app, pane, body, OPTION)['questions'], None, None
    answers = [dict(options=sorted({int(k) for k in a.get('options') or []}), text=clean(a.get('text') or '')) for a in body['answers']]
    if len(answers) != len(questions): raise Refused('Not every question has an answer.')
    still_asked(app, body)
    for q, a in zip(questions, answers):
        if not all(0 < k <= len(q['options']) for k in a['options']): raise Refused('This option is not offered.')
        if len(a['options']) + bool(a['text']) < 1 or len(a['options']) + bool(a['text']) > 1 and not q.get('multiSelect'): raise Refused('This question takes exactly one answer.')
    s = pane.screen()
    if not s.shows(questions[0]): raise Refused('The window does not show this question from its beginning. It may be answered there right now, or the window is too small.')
    if any(a['text'] for a in answers) and any(o.get('preview') for q in questions for o in q['options']): raise Refused('This question shows drawings beside its options, and then it has no line for own words.')
    want = [', '.join([q['options'][k - 1]['label'] for k in a['options']] + [a['text']] * bool(a['text'])) for q, a in zip(questions, answers)]
    proof = dict(kind='ANSWERS', files=_begin(app, work['id'], path), call=id, asked=digest(questions[0]['question']), want=[digest(w) for w in want], keys=[digest(q['question']) for q in questions])
    for i, (q, a) in enumerate(zip(questions, answers)):
        pane.wait(lambda s: s.shows(q), 'The next question did not appear. Nothing was submitted, but a part may be filled in.') if i else None
        _fill(pane, q, a)
    if len(questions) > 1 or questions[0].get('multiSelect'):   # a page to look over the answers, not in every version
        s = pane.wait(lambda s: s if _review(s) or not _any_dialog(s) else None, 'The page to look over the answers did not appear. Nothing was submitted.')
        if _review(s):
            seen = loose(''.join(s.head()))
            if not all(loose(q['question']) + '→' + loose(w)[:200] in seen or loose(q.get('header') or '?') + ':' + loose(w)[:200] in seen for q, w in zip(questions, want)): raise Broken('The window shows other answers than yours. Nothing was submitted.')
            pane.press(1)
    return proof

def _review(s): return bool(s.rows) and s.rows[0][3] == 'Submit answers'
def _any_dialog(s): return bool(s.rows) and s.input() is None

def _down(pane, there, problem):
    for _ in range(12):
        if there(pane.screen()): return
        pane.press('Down'); time.sleep(.12)
    raise Broken(problem)

def _fill(pane, q, a):
    """Answer the one question that the window shows now."""
    s = pane.screen(); own = s.own_words_row(q); multi = bool(q.get('multiSelect')); stop = 'The window did not take the answer. Nothing was submitted.'
    problem = Broken if pane.pressed else Refused
    if any(s.row(k)[2] for k in range(1, len(q['options']) + 1)): raise problem('Some options are already ticked in its window.')
    if a['text'] and not own: raise problem('This question has no line for own words.')
    if own and not re.match(r'^\s*(❯\s*)?\d\.\s+(\[.\]\s*)?Type something( else)?\.?\s*$', s.lines[s.row(own)[0]]): raise problem('The line for own words already holds a text in its window.')
    for k in a['options']:
        pane.press(k)
        if multi: pane.wait(lambda s: s.shows(q) and s.row(k)[2], stop)
    if a['text']:
        there = lambda s: s.shows(q) and s.row(own)[1]
        if multi: _down(pane, there, stop)   # here the number would only tick the line
        else: pane.press(own); pane.wait(there, stop)
        pane.paste(a['text'])
        pane.wait(lambda s: norm(a['text'])[-60:] in norm(''.join(s.lines[-60:])) and 'tocancel' in norm(''.join(s.lines[-8:])).lower(), 'Your words did not appear in the window. Nothing was submitted.')
        if not multi: pane.press('Enter'); return
    if multi:
        _down(pane, lambda s: any(re.match(r'^\s*❯\s+(Submit|Next)\s*$', l) for l in s.lines), stop); pane.press('Enter'); return
    # One option: most dialogs take the number at once. With drawings beside the options the number only moves there.
    k = a['options'][0]; until = time.time() + 1
    while time.time() < until:
        s = pane.screen()
        if not s.shows(q): return
        time.sleep(.08)
    if not s.row(k)[1]: raise Broken(stop)
    pane.press('Enter')

def _send_permission(app, work, pane, body):
    if body.get('allow') not in (True, False): raise Refused('Say allow or deny.')
    s = pane.screen()
    if not s.permission(): raise Refused('The window does not show a permission request that can be read.')
    if body.get('n') is not None:
        call, path = _open_call(app, body); id = call['id']
        if not matches(call.get('name'), call.get('input'), s): raise Refused('The window asks for something else now, or it is too small to be read.')
        same = [e for f in app.home.works[work['id']].folds() for e in list(f.s['open'].values()) if e.get('id') != id and e['tool'] == call.get('name') and matches(e['tool'], _raw_input(app, work['id'], e), s)]
        if same: raise Refused('Two open requests look the same in the window. Answer them there.')
    else: _dialog(app, pane, body, PERMISSION); id = path = None
    proof = dict(kind='PERMISSION', files=_begin(app, work['id'], path), call=id, allow=body['allow'], screen=s.permission() if not id else None)
    pane.press(1 if body['allow'] else len(s.rows))   # the first is exactly "Yes", the last begins with "No". Those between allow more than this once.
    return proof

def _raw_input(app, sid, e):
    for _, r in _lines(_files(app, sid)[e['agent']], e['ref'][0]):
        for b in _blocks(r, 'tool_use'):
            if b.get('id') == e['id']: return b.get('input')
    return None

def still_asked(app, body):
    """Refuses the answer to a card whose question is not one of this session any more. Only the computer that drew the card can tell, because it holds the notes. A message without a question goes through."""
    text = str((body.get('answer') or {}).get('text') or body.get('text') or ''); old = re.match(r'About "(.*?)": ', text) if body.get('n') is not None else None   # a page that was opened before an update sends the title only in its words
    title = body.get('question') or old and old[1]; chosen = body.get('chosen')
    if not (title or chosen) or body.get('checked'): return
    try: why = title and app.not_asked(body['work'], str(title), body.get('n')) or chosen and app.not_chosen(body['work'], chosen)
    except NotThere: why = 'This session is not on the list any more.'
    if why: raise Refused(why)

def _send_message(app, work, pane, body):
    text = clean(body['text'])
    pictures = [picture_path(app.store, x) for x in body.get('pictures') or []]
    if not text and not pictures: raise Refused('The message is empty.')
    if body.get('n') is not None:
        e = app.store.event(work['id'], '', int(body['n'])); path = _files(app, work['id'])['']
        if not e or e['k'] != R.SAY: raise Refused('This message is not in the records.')
        if any(r.get('type') in ('user', 'assistant') and not r.get('isMeta') for _, r in _lines(path, sum(e['ref']))): raise Refused('It has gone on since it asked this.')
    still_asked(app, body)
    if text and (not text[0].isalnum() or text.lower() in LEAVE_WORDS): text = 'Message: ' + text   # "!", "/", "#", "@" and "&" at the start can mean a command
    held = pane.screen().input()
    if held is None: raise Refused('Its input line is not ready for a message. A menu or the shell mode may be open in its window.')
    if held: _throw_away(pane, held, body.get('replace'))
    proof = dict(kind='MESSAGE', files=_begin(app, work['id'], _files(app, work['id'])['']), want=digest(text), pictures=len(pictures))
    for i, x in enumerate(pictures, 1):   # the path of a picture that is pasted alone becomes the picture itself
        pane.paste(x); pane.wait(lambda s: len(PICTURE.findall(s.input() or '')) >= i, 'The picture did not appear in its input line. Nothing was sent, but a part of your message may stand there.')
    pane.paste(text + ' ')   # the space closes the list of file names that opens after "@name", which would swallow the Enter key
    def arrived(s):
        now = s.input(); now = now and PICTURE.sub('', now).strip() if pictures else now; return now is not None and (now or not text) and (norm(now) == norm(text) or re.fullmatch(r'\[Pasted text #\d+(?: \+\d+ lines)?\]', now) or len(norm(now)) > 200 and norm(text).endswith(norm(now)))
    pane.wait(arrived, 'The text did not appear in its input line as it should. It was not sent, but it may still stand there.')
    pane.press('Enter')
    return proof

PICTURE = re.compile(r'\[Image #\d+\]')
HINT = re.compile(r'\s+[\[<].*[\]>]$', re.S)   # behind a command Claude Code writes what can follow it, such as "/model [model]"
def _send_command(app, work, pane, body):
    """The one way in which a text starts something in the program itself. The page says so before the press, and sends this kind only for what was typed in the message box."""
    text = clean(body['text']); shell = text.startswith('!')
    if not (shell and text[1:].strip() or re.match(r'/[A-Za-z][\w:.-]*(\s|$)', text)): raise Refused('This is no command.')
    held = pane.screen().input()
    if held is None: raise Refused('Its input line is not ready. A menu or the shell mode may be open in its window.')
    if held: _throw_away(pane, held, body.get('replace'))
    words = text[1:].strip() if shell else text; proof = dict(kind='COMMAND', files=_begin(app, work['id'], _files(app, work['id'])['']), want=digest('!' + words if shell else words))
    if shell: pane.type('!'); pane.wait(lambda s: s.input('!') is not None, 'Its window did not go into the shell mode. Nothing was run.')
    pane.paste(words + ' ')   # with the space it is this command and not the first one in the list that opens
    sign = '!' if shell else '❯'; pane.wait(lambda s: (now := s.input(sign)) and (norm(HINT.sub('', now.lstrip('!')) if ' ' not in words else now.lstrip('!')) == norm(words) or '[Pasted text #' in now or len(norm(now)) > 200 and norm(words).endswith(norm(now))), 'The command did not appear in its input line as it should. It was not run, but it may still stand there.')
    pane.press('Enter'); return proof

def _send_choice(app, work, pane, body):
    live = _live(app, body['work']); s = pane.screen(); d = _read_dialog(live, s); k = int(body['choice']); text = clean(body.get('text') or ''); labels = s.choices()
    if d['kind'] not in (PERMISSION, PLAN) or not body.get('mark') or d['mark'] != body['mark']: raise Refused('The window shows something else now.')
    if not 0 < k <= len(labels): raise Refused('This choice is not offered.')
    if takes_words(labels[k - 1]) != bool(text): raise Refused('Write what it should change.' if not text else 'This choice takes no words.')
    pane.press(k)
    if text:
        pane.wait(lambda s: s.row(k) and s.row(k)[1], 'The window did not take the choice.'); pane.paste(text)
        pane.wait(lambda s: norm(text)[-60:] in norm(''.join(s.lines)), 'Your words did not appear in the window. They were not sent.'); pane.press('Enter')
    return dict(kind='CHOICE', files={}, about=d['about'])
def takes_words(label): return bool(re.match(r'(Tell Claude|No, and tell|No, keep planning|Type )', label))

def _seen_in_window(app, act, pane, body, seconds):
    """What the window shows of a command or a choice, where the records hold nothing or hold it only later. (True or False, words), or None."""
    if seconds < .4: return None
    now = session_of(app, body['pid'], body['procStart'])
    if body['kind'] == COMMAND and now and now != act['work']: act['next'] = now; return True, 'A new conversation goes on in the same window.'
    s = pane.screen()
    if body['kind'] == CHOICE:
        try: same = _read_dialog(live_of(app, body['pid']) or {'pid': 0}, s).get('about') == act['proof']['about']   # without its rows: words of the owner stand in one of them
        except Refused: same = False
        return (False, 'Its window still shows the same choices.') if same and seconds > SCREEN_SECONDS else None if same else (True, 'Its window took your choice.')
    if s.input() is None and s.input('!') is None and seconds > .8: act['menu'] = True; return True, 'It opened a menu in its window.'
    return (True, 'Its window took the command. What it does stands there.') if seconds > COMMAND_SECONDS and s.input() == '' else None

def live_of(app, pid):
    """The live file of one process, or None."""
    try:
        with open(f"{app.home.root}/sessions/{int(pid)}.json") as f: d = json.load(f)
    except (OSError, ValueError, KeyError, TypeError): return None
    return d if isinstance(d, dict) else None
def session_of(app, pid, start):
    d = live_of(app, pid); return d.get('sessionId') if d and str(d.get('procStart')) == str(start) else None

# -- pictures ----------------------------------------------------------------

KINDS_OF_PICTURE = ((b'\x89PNG\r\n\x1a\n', 'png'), (b'\xff\xd8\xff', 'jpg'), (b'GIF8', 'gif'), (b'RIFF', 'webp'))
MAX_PICTURE = 8_000_000
PICTURE_DAYS = 7
def _pictures(store): return os.path.join(os.path.dirname(store.path), 'pictures') if store.path and store.path != ':memory:' else os.path.join(tempfile.gettempdir(), f'agentview-pictures-{os.getuid()}')
def keep_picture(store, data):
    """Keeps a picture that the owner put into the message box, until it is sent and some days longer, and returns its name. A session can only take it from a file."""
    try: raw = base64.b64decode(data, validate=True)
    except (ValueError, TypeError): raise ValueError('This is no picture.')
    kind = next((k for sign, k in KINDS_OF_PICTURE if raw.startswith(sign) and (k != 'webp' or raw[8:12] == b'WEBP')), None)
    if not kind: raise ValueError('Only PNG, JPEG, GIF and WebP pictures can be sent.')
    if len(raw) > MAX_PICTURE: raise ValueError(f'The picture is larger than {MAX_PICTURE // 1_000_000} MB.')
    folder = _pictures(store); os.makedirs(folder, mode=0o700, exist_ok=True)
    if os.stat(folder).st_uid != os.getuid(): raise ValueError('The folder for pictures belongs to somebody else.')
    old_pictures(store)
    name = f'{secrets.token_hex(12)}.{kind}'
    with os.fdopen(os.open(os.path.join(folder, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f: f.write(raw)
    return name
_swept = 0
def old_pictures(store):
    """Deletes the pictures that were kept long enough. It looks once in an hour."""
    global _swept
    if time.time() - _swept < 3600: return
    _swept = time.time()
    try:
        for f in os.scandir(_pictures(store)):
            if PICTURE_NAME.fullmatch(f.name) and time.time() - f.stat().st_mtime > PICTURE_DAYS * 86400: os.unlink(f.path)
    except OSError: pass
PICTURE_NAME = re.compile(r'[0-9a-f]{24}\.(?:png|jpg|gif|webp)')
def picture_path(store, name):
    path = os.path.join(_pictures(store), str(name))
    if not PICTURE_NAME.fullmatch(str(name)) or not os.path.isfile(path): raise Refused('The picture is not there any more. Put it in again.')
    return path

def _throw_away(pane, held, allowed):
    """A text that was not sent stands in the way, for example the last message after its turn was stopped. It goes only when the owner pressed the button for exactly this text."""
    if allowed != digest(held): raise Held(held)
    for _ in range(60):
        pane.press('C-u'); time.sleep(.06)   # deletes one line of the input
        if not pane.screen().input(): return
    raise Broken('The old text in its input line could not be removed.')

def _send_stop(app, work, pane, body):
    s = pane.screen(); footer = norm(''.join(s.lines[-6:])).lower()
    if not (s.input() is not None and 'esctointerrupt' in footer or 'esctocancel' in footer): raise Refused('Its window does not show that a turn can be stopped now.')
    proof = dict(kind='STOP', files=_begin(app, work['id'], _files(app, work['id'])['']))
    pane.press('Escape'); return proof   # only one: a second one would open another menu

# -- the proof -------------------------------------------------------------

def loose(s): return re.sub(r'["\\]', '', norm(s))      # Claude Code puts own words in quotes when they hold a quote or a comma
def digest(s): return hashlib.sha256(loose(s).encode()).hexdigest()[:24]   # the log keeps no second copy of the words

def _proof(p):
    """What the session's own records say: None, or (True or False, words for the owner)."""
    call = p.get('call'); seen = {}
    for path, (start, sent) in [(f, at) for name, at in p['files'].items() for f in glob.glob(name) or [name]]:
        try: found = list(_lines(path, start))
        except OSError: continue
        for at, r in found:
            if p['kind'] == 'STOP':
                if r.get('type') == 'user' and R.text_of(r['message'].get('content')).startswith('[Request interrupted'): return True, 'Its turn was stopped.'
                if r.get('subtype') == 'turn_duration': return False, 'Its turn had just ended by itself.'
                continue
            if p['kind'] == 'COMMAND':
                words = r.get('content') if r.get('type') in ('system', 'queue-operation') else R.text_of(r['message'].get('content')) if r.get('type') == 'user' and not _blocks(r, 'tool_result') else None
                if not isinstance(words, str): continue
                ran = f"{R.tag('command-name', words)} {R.tag('command-args', words)}" if '<command-name>' in words else '!' + R.tag('bash-input', words) if words.startswith('<bash-input>') else words if r['type'] == 'queue-operation' else None
                if ran and digest(ran) == p['want']: return True, 'It is in the queue.' if r['type'] == 'queue-operation' else 'The command ran.'
                continue
            if p['kind'] == 'MESSAGE':
                a = r.get('attachment') or {}; queued = r.get('type') == 'queue-operation' and r.get('operation') == 'enqueue'
                if r.get('type') == 'user' and not _blocks(r, 'tool_result'): words = R.text_of(r['message'].get('content'))
                elif a.get('type') == 'queued_command': words = R.text_of(a.get('prompt'))
                elif queued: words = r.get('content')
                else: continue
                if p.get('pictures') and isinstance(words, str): words = PICTURE.sub('', words) if PICTURE.search(words) else None
                if isinstance(words, str) and digest(re.sub(r'</?pasted_content[^>]*>', '', words)) == p['want']: return True, 'It is in the queue. The agent reads it at its next step.' if queued else 'The agent has it.'
                continue
            for b in _blocks(r, 'tool_use'):   # a call that the page did not know by its number
                if call is None and isinstance(b.get('input'), dict) and _same_call(p, b): seen[b['id']] = b; p['call'] = b['id']
            if at < sent: continue
            if r.get('type') == 'call-started' and p['kind'] == 'PERMISSION' and (r.get('toolUseId') == call or call is None and _same_call(p, r)): return _ran(p)
            for b in _blocks(r, 'tool_result'):
                if b.get('tool_use_id') != call and b.get('tool_use_id') not in seen: continue
                denied = r.get('toolDenialKind') not in (None, 'interrupted', 'cancelled') and not r.get('toolCallEnded')   # allowed first and stopped later is not denied
                if p['kind'] == 'PERMISSION':
                    if not denied: return _ran(p)
                    return (False, 'Its records say that it was denied, or stopped after it had begun.') if p['allow'] else (True, 'It was denied, and the agent was told.')   # 2.1.326 writes the same for both
                u = r.get('toolUseResult'); got = u.get('answers') if isinstance(u, dict) else None
                if denied or not isinstance(got, dict): return False, 'The question was closed without an answer.'
                got = {digest(k): digest(v if isinstance(v, str) else ', '.join(map(str, v))) for k, v in got.items()}
                return (True, 'The agent has your answer.') if all(got.get(k) == w for k, w in zip(p['keys'], p['want'])) else (False, 'The records show another answer. It was probably answered in its window at the same moment.')
    return None

def _ran(p): return (True, 'It was allowed this once.') if p['allow'] else (False, 'It was allowed in its own window.')

def _same_call(p, b):
    if p['kind'] == 'ANSWERS': return b.get('name') == 'AskUserQuestion' and digest(((b['input'].get('questions') or [{}])[0]).get('question') or '') == p['asked']
    class Seen:   # the request as the window showed it
        permission = staticmethod(lambda: p['screen'])
    return matches(b.get('name'), b.get('input'), Seen)
