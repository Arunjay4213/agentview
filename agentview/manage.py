"""Manage sessions from the page: start one, continue one in tmux, stop its turn, answer it. On this computer or on a linked one.

The page uses only this file. `deliver.py` holds what happens inside one window.
One fixed program can be started, the ordinary `claude`, in a folder that the works already name or that the owner wrote down. Its arguments are a list
that no text of the page is part of. It gets the owner's normal settings, and no flag that skips a permission.
A session on a linked computer is managed by this same code there. Nothing is ever sent a second time by itself.
"""
import glob
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import deliver as D
from . import records as R
from . import remote as L
from . import state as S
from . import window
from .deliver import Refused
from .private import left_out
from .redact import redact
from .sources import is_alive, live_in, parent_of
from .store import NotThere

# States of one start (a new session, or an old one that is continued)
STARTING = 'STARTING'
RUNNING = 'RUNNING'           # its own live file shows it. `message` says what became of the first text
ASKS_FIRST = 'ASKS_FIRST'     # it is open in tmux, but asks something before it begins, for example whether the folder is trusted
FAILED = 'FAILED'
REFUSED = 'REFUSED'           # nothing was started and nothing was ended
MOVES = {'begin': (None, STARTING), 'name': (STARTING, STARTING), 'launch': (STARTING, STARTING), 'refuse': (STARTING, REFUSED), 'fail': (STARTING, FAILED), 'run': (STARTING, RUNNING), 'ask_first': (STARTING, ASKS_FIRST),
         'run_late': (ASKS_FIRST, RUNNING), 'fail_late': (ASKS_FIRST, FAILED)}
BACKGROUND = 'The session itself rests, so only a message to it can stop its subagents and commands.'
TELL = 'Stop all your subagents and background commands now.'   # the page puts this into the message box. Only the session itself can stop them
FINAL = {'message': (D.DELIVERED, D.FAILED, D.REFUSED), 'start': (FAILED, REFUSED)}

SERVER = 'default'            # the name of the tmux server that `tmux attach` uses
START_SECONDS = 30
END_SECONDS = 15
SESSION = re.compile(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}')

class Failed(Exception): pass     # something was started or ended, and then it did not go on

# -- what is possible ------------------------------------------------------

def ways(work):
    """Everything the page needs to know about managing one piece of work. Presses nothing.
    way, why, kinds, look   as in deliver.ways: can it be answered directly
    stop      {can, why, tell}   `tell` is the message that stops what still runs, when the session itself rests
    carry_on  {can, why, what, running}   `what` is one sentence on what it does. `running` is None, or what would be stopped: then the body needs even_if_running
    open      {command, where}, or None when it is open in an ordinary window"""
    if not work.get('local', True):
        if work.get('reach', L.HERE) == L.HERE and work.get('ways'): return dict(work['ways'], open=how_to_open(work))   # computed on that computer
        why = f'{L.away(work)}.'
        return dict(D.ways(work), why=why, stop=dict(can=False, why=why, tell=None), carry_on=dict(can=False, why=why, what=None, running=None), open=None)
    direct = D.ways(work); state = work['decision']['state']; alive = _alive(work); in_tmux = direct['way'] == D.TMUX
    running = _running(work) if alive else None; why = what = None
    if in_tmux: why = 'It can be answered directly.'
    elif not SESSION.fullmatch(work['id']): why = 'Its conversation cannot be found by its number.'
    elif alive and work.get('by_program'): why = 'A program started it and waits for its result.'
    elif alive and work.get('tmux'): why = direct['why']
    elif not work.get('folder') or not os.path.isdir(work['folder']): why = 'Its folder is not there any more.'
    elif D.no_tmux(): why = D.no_tmux()
    elif not alive: what = 'Opens the same conversation again in tmux. The agent remembers it.'
    else:
        what = 'Ends the program in its open window and goes on with the same conversation here. Text that was typed there and not sent is lost.'
        if state == S.NEEDS_YOU and work['decision']['need'] != S.ASKED_IN_TEXT: what += ' The open question closes there, and your answer goes in as a message.'
        if running: what += f' This stops {running}.'
    return dict(direct, stop=stopping(work, None if in_tmux else direct['why'] if alive else 'It does not work on anything right now.'), carry_on=dict(can=what is not None, why=why, what=what, running=running if what else None), open=how_to_open(work))

def stopping(work, why_not=None):
    """Escape ends the turn of the session itself. It does nothing to subagents and commands that run on after that turn."""
    state, need = work['decision']['state'], work['decision']['need']
    if why_not: return dict(can=False, why=why_not, tell=None)
    if state == S.WORKING_IN_BACKGROUND: return dict(can=False, why=BACKGROUND, tell=TELL)
    if state == S.NEEDS_YOU and need != S.ASKED_IN_TEXT: return dict(can=False, why='It waits for an answer. Answer it or deny it, then it goes on or stops.', tell=None)   # as deliver.py sees it
    can = state == S.WORKING; return dict(can=can, why=None if can else 'It does not work on anything right now.', tell=None)

def _alive(work): return work['decision']['state'] not in (S.ENDED, S.DIED, S.MACHINE_UNREACHABLE) and bool(work.get('pid'))

def _running(work):
    """What ends when the process ends, in words, or None."""
    helpers = sum(h['state'] in (S.RUNNING, S.WAITING) for h in work['helpers']); commands = len(work['commands']); parts = []
    if work['decision']['state'] in (S.WORKING, S.QUIET_TOO_LONG): parts.append('the work it does now')
    if helpers: parts.append(f'{helpers} subagent{"s" * (helpers > 1)}')
    if commands: parts.append(f'{commands} command{"s" * (commands > 1)} in the background')
    if not parts and any(f['state'] == S.RUNNING for f in work['workflows']): parts.append('a workflow')
    return ' and '.join(parts) or None

_places = {}
def how_to_open(work):
    """{command, where}: what the owner types in a terminal to see this session. `where` names the computer when it is another one."""
    if not work.get('local', True):
        there = (work.get('ways') or {}).get('open'); return there and dict(there, where=work['machine'])
    if not _alive(work):
        if not work.get('folder') or not SESSION.fullmatch(work['id']): return None
        return dict(command=resume_command(work['folder'], work['id']), where=None)
    if not work.get('tmux'): return None
    key = (work['pid'], work.get('proc'), work['tmux']); found, at = _places.get(key, (None, 0))
    if time.time() - at > 60:   # looking costs a few milliseconds, and the page is drawn every second
        try: place = D.locate(work)
        except (OSError, subprocess.SubprocessError): place = None
        found = place and attach_command(place[0], place[3])
        if len(_places) > 200: _places.clear()
        _places[key] = (found, time.time())
    return found and dict(command=found, where=None)

def attach_command(socket, name):
    usual = os.path.realpath(socket) == os.path.realpath(os.path.join(D.tmux_folder(), 'default'))
    return f"tmux {'' if usual else f'-S {shlex.quote(socket)} '}attach -t {shlex.quote(name)}"
def resume_command(folder, sid): return f'cd {shlex.quote(folder)} && claude --resume {sid}'

# -- one door for the page, for both computers -------------------------------

def send(app, body): return _to(app, 'send', body)
def start(app, body):
    """body: id, folder (exactly as in a work), machine (or left out for this computer), text (optional first message).
    Returns {id, state, why, work, folder, open, message, t}. `message` is the sending of the text: {state, why}, or None."""
    return _to(app, 'start', body)
def carry_on(app, body):
    """body: id, work, pid and procStart (when it runs), text (optional), even_if_running (optional), and
    answer (optional): {n, agent, answers} or {n, agent, allow} as for `send`, or {text} when the question is not known.
    n, question and chosen (optional): the card that `text` or `answer` belongs to, as for `send`. Returns the same as start."""
    return _to(app, 'carry_on', body)
def stop_turn(app, body):
    """body: id, work, pid, procStart. Returns the same as send."""
    return _to(app, 'stop_turn', body)

def on_screen(app, sid):
    """Like deliver.on_screen. state NO_ANSWER: the other computer could not be asked, so a later look can show more."""
    there, plain = _place(app, work=sid)
    if not there: return D.on_screen(app, sid)
    try: return L.press(there, 'on_screen', dict(work=plain))
    except (L.NotSent, L.LineLost) as e: return dict(kind=None, state='NO_ANSWER', why=str(e))

HERE = {   # everything that can be done, also for a linked computer. Nothing else exists.
    'send': lambda app, b: D.send(app, dict(b, kind=b['kind'] if b['kind'] != D.STOP else None)),
    'stop_turn': lambda app, b: D.send(app, dict(b, kind=D.STOP)),
    'start': lambda app, b: _begin(app, b, new=True),
    'carry_on': lambda app, b: _begin(app, b, new=False),
    'on_screen': lambda app, b: D.on_screen(app, str(b['work'])),
    'window': lambda app, b: window.look(app, b),
    'keys': lambda app, b: window.press(app, b),
    'picture': lambda app, b: dict(picture=D.keep_picture(app.store, b.get('data'))),
}

def at_window(app, action, body):
    """One look at a window, one press of keys there, or a picture for a message: done at once, on the computer where the session runs. `machine` names it for a start that has no session yet."""
    there, plain = _place(app, body.get('work'), body.get('machine') if not body.get('work') else None)
    if not there: return HERE[action](app, body)
    try: d = L.press(there, action, {k: v for k, v in body.items() if k != 'machine'} | (dict(work=plain) if plain else {}))
    except (L.NotSent, L.LineLost) as e:
        if action == 'picture': raise ValueError(str(e))
        return dict(lines=None, why=str(e), refused=str(e))
    return dict(d, session=f"{there.machine}.{d['session']}") if d.get('session') else d

def _place(app, work=None, machine=None):
    """(the linked computer or None, the id of the work there)."""
    for r in app.remotes:
        if work is not None and str(work).startswith(r.machine + '.'): return r, str(work)[len(r.machine) + 1:]
        if machine is not None and machine == r.machine: return r, None
    if machine not in (None, getattr(app, 'machine', None)): raise ValueError('This computer is not known.')
    return None, work

def _to(app, action, body):
    there, plain = _place(app, body.get('work'), body.get('machine') if action == 'start' else None)
    if not there: return HERE[action](app, body)
    id = str(body['id'])
    with D._lock:
        if not re.fullmatch(r'[\w-]{8,58}', id): raise ValueError('bad id')
        if _sent_there(app, id): return status(app, id)   # a double press
        first = dict(id=id, machine=there.machine, action=action, t=int(time.time() * 1000), answer=dict(id=id, state=D.SENDING if action in ('send', 'stop_turn') else STARTING, why=None, work=body.get('work'), kind=body.get('kind'), message=None))
        app.store.log('SENT_THERE', act=first)
    try:
        if action in ('send', 'carry_on'): D.still_asked(app, body)
        answer = L.press(there, action, {k: v for k, v in body.items() if k not in ('machine', 'chosen')} | (dict(work=plain, checked=True) if plain else {}))
    except Refused as e: answer = dict(first['answer'], state=REFUSED, why=str(e))
    except L.NotSent as e: answer = dict(first['answer'], state=REFUSED, why=str(e))
    except L.LineLost: return first['answer']   # it may have arrived. `status` asks by the id and never sends it again
    return _keep(app, first, answer)

def _sent_there(app, id):
    for body, in app.store.rows("select body from act where kind='SENT_THERE' order by id desc"):
        act = json.loads(body)['act']
        if act['id'] == id: return act
    return None

def _keep(app, act, answer):
    """Remembers what the other computer said, with the names that are used here."""
    answer = dict(answer)
    if answer.get('work') and not str(answer['work']).startswith(act['machine'] + '.'): answer['work'] = f"{act['machine']}.{answer['work']}"
    if answer.get('next') and not str(answer['next']).startswith(act['machine'] + '.'): answer['next'] = f"{act['machine']}.{answer['next']}"
    if answer.get('open'): answer['open'] = dict(answer['open'], where=act['machine'])
    if answer != act['answer']: app.store.log('SENT_THERE', act=dict(act, answer=answer))
    return answer

def _is_final(a): return a['state'] in FINAL['message'] or a['state'] in FINAL['start'] or a['state'] == RUNNING and (not a.get('message') or a['message']['state'] in FINAL['message'])

def status(app, id):
    """The state of any press by its id: of a sending, a stop, a start. KeyError when the id was never used."""
    id = str(id); act = _sent_there(app, id)
    if not act: return state_here(app, id)
    if _is_final(act['answer']): return act['answer']
    there = next((r for r in app.remotes if r.machine == act['machine']), None)
    try:
        if not there: raise L.LineLost(f"{act['machine']} is not linked any more.")
        return _keep(app, act, L.state_of(there, id))
    except (L.NotSent, L.LineLost) as e:
        if time.time() * 1000 - act['t'] < 20_000: return act['answer']
        return dict(act['answer'], state=D.UNKNOWN, why=f'{e} It is not known whether this arrived. It will not be sent again by itself.')

def state_here(app, id, close=False):
    """`close`: a computer asks for an id that never arrived here. The id is used up now, so that a late copy of the press does nothing."""
    with D._lock:
        act = D._last(app.store, id)
        if not act:
            if not close: raise NotThere(id)
            act = D._move(app.store, dict(id=id, work=None, kind=None), 'begin'); return D._shown(D._move(app.store, act, 'refuse', 'It never arrived there. You can press again.'))
        if 'folder' not in act: return D.status(app, id)
        if act['state'] == STARTING and D._running.get(id) != id: _pick_up(app, act)
        if act['state'] == ASKS_FIRST:
            if id in _held and time.time() - _held[id][2] <= WATCHED: _hold(id, *_held[id][:2])
            try:
                live = _live_of(app, act)
                if live: _run_late(app, act, live)
                elif _pane(act)['dead']: _step(app, act, 'fail_late', 'It was closed before it began. ' + _still_there(act))
            except (OSError, Failed): _step(app, act, 'fail_late', 'It was closed before it began. ' + _still_there(act))
        return _shown(app, act)

_held = {}                     # starts that ask something first: id -> (text, pictures, when the page asked last). Only in memory, because the log holds texts without their secrets
WATCHED = 30                   # seconds. The first text goes out behind the answer only while the page looks on. Later the owner may have gone on in the terminal
def _hold(id, text, pictures): _held[id] = (text, pictures, time.time())

def _run_late(app, act, live):
    """What it asked is answered, and it runs now. The text of the owner was meant for it, so it goes there like the first text of any other start."""
    text, pictures, seen = _held.pop(act['id'], ('', [], 0)); act['work'] = live['sessionId']
    if not (text or pictures) or time.time() - seen > WATCHED: return _step(app, act, 'run_late', 'It runs now. Your text was not sent.' if act['text'] else None)
    act['message'] = act['id'] + '-text'; _texts.add(act['id']); _step(app, act, 'run_late', 'It runs now.')
    def send():
        try: _first_message(app, act, live, text, pictures)
        finally: _texts.discard(act['id'])
    threading.Thread(target=send, daemon=True).start()

def _shown(app, act):
    out = {k: act.get(k) for k in ('id', 'state', 'why', 't', 'work', 'folder', 'open')}
    try: m = D.status(app, act['message']) if act.get('message') else None
    except KeyError: m = dict(state=D.SENDING, why=None) if act['id'] in _texts else dict(state=D.REFUSED, why='Your text was not sent, because Agentview was restarted. Send it again.')
    return dict(out, message=m and {k: m[k] for k in ('state', 'why')})

_texts = set()                 # starts of this program whose first text is on its way
def _pick_up(app, act):
    """Agentview was started again while a session was starting. tmux goes on without it, so the window tells what became of it. The text is not sent any more: the log holds it without its secrets."""
    text = ' Your text was not sent.' if act['text'] else ''; gone = 'Agentview was restarted in the middle of this, and no window of it is open. ' + _still_there(act)
    if not act.get('name'): return _step(app, act, 'fail', gone)
    try:
        _find(act); live = _came(app, act, act['name'])
        if live: act['work'] = live['sessionId']; _step(app, act, 'run', 'It runs in tmux.' + text)
        elif time.time() * 1000 - act['t'] > START_SECONDS * 1000: _step(app, act, 'ask_first', f'It is open in tmux, but it asks something before it begins{_asks(act)}. Answer it in its window.' + text)
    except Failed as e: _step(app, act, 'fail', f"{str(e).rstrip('. ')}. {_still_there(act)}")
    except OSError: act['open'] = None; _step(app, act, 'fail', gone)

def _step(app, act, move, why=None): return D._move(app.store, act, move, why, MOVES, 'START')

def _still_there(act): return f"The conversation is still in its file. This opens it in a terminal: {resume_command(act['folder'], act['resume'])}" if act.get('resume') else 'Nothing was lost.'

# -- starting ----------------------------------------------------------------

def _begin(app, body, new):
    """Checks what can be checked at once, then works in the background."""
    id = str(body['id'])
    if not re.fullmatch(r'[\w-]{8,58}', id): raise ValueError('bad id')
    work = None if new else next((w for w in app.works if w['id'] == body['work'] and w.get('local', True)), None)
    folder = body['folder'] if new else (work or {}).get('folder')
    if new and body.get('typed'): folder = os.path.realpath(os.path.expanduser(str(folder).strip())) if re.match(r'[~/]', str(folder).strip()) else None   # the owner wrote it, so it can be one that no session knows yet
    with D._lock:
        if D._last(app.store, id): return state_here(app, id)   # a double press
        act = _step(app, dict(id=id, work=None if new else str(body['work']), resume=None if new else str(body['work']), folder=folder, text=redact(str(body.get('text') or ''))[:D.MAX_TEXT], open=None, message=None), 'begin')
        busy = not new and act['work'] in D._running
        why = busy and 'Something else is being sent to this session right now.' or not new and not work and D.unknown(app) \
            or new and not body.get('typed') and folder not in {w['folder'] for w in app.works if w.get('local', True) and w['folder']} and 'Agentview has seen no session in this folder.' \
            or (not folder or not os.path.isdir(folder)) and ('There is no such folder. Write it from the beginning, such as ~/projects/shop.' if body.get('typed') else 'This folder is not there any more.') or left_out(folder) and 'You left this folder out of Agentview.' or D.no_tmux() or not _claude() and 'The command claude was not found on this computer.'
        if why: return _shown(app, _step(app, act, 'refuse', why))
        D._running[id] = id
        if not new: D._running[act['work']] = id
    threading.Thread(target=_carry_out, args=(app, act, dict(body), work), daemon=True).start()
    return _shown(app, dict(act))

def _carry_out(app, act, body, work):
    ended = False
    def end(move, why):
        with D._lock:
            D._running.pop(id_, None)
            if act['resume'] and D._running.get(act['resume']) == id_: D._running.pop(act['resume'])
            _step(app, act, move, why)
    id_ = act['id']
    try:
        text = D.clean(body.get('text') or '')
        if work:
            D.still_asked(app, body)
            text = '\n\n'.join(filter(None, [_answer_in_words(app, body), text])); D.clean(text)
            ended = _end_old(app, work, body)
        name = _launch(app, act)
        live = _wait(app, act, name)
        if not live:
            waits = text or body.get('pictures'); waits and _hold(id_, text, body.get('pictures') or [])
            return end('ask_first', f'It is open in tmux, but it asks something before it begins{_asks(act)}. Answer it in its window.' + (' Then your text is sent.' if waits else ''))
        act['work'] = live['sessionId']
        pictures = body.get('pictures') or []
        if text or pictures: act['message'] = id_ + '-text'; _texts.add(id_)
        end('run', 'The same conversation goes on in tmux.' if work else 'A new session runs in tmux.')
        if text or pictures:
            try: _first_message(app, act, live, text, pictures)
            finally: _texts.discard(id_)
    except Refused as e: end('refuse', str(e))
    except Exception as e:
        why = str(e) if isinstance(e, Failed) else f'{type(e).__name__}: {e}'[:200]
        end('fail' if ended or act.get('name') or isinstance(e, Failed) else 'refuse', ('The program in the old window was ended, but the conversation could not be continued. ' if ended else '') + why.rstrip('. ') + '. ' + _still_there(act))

def _first_message(app, act, live, text, pictures=()):
    """Waits until the input line is there, then sends like any other message, with the same checks and the same proof."""
    try:
        until = time.time() + 10; pane = D.Pane(act['socket'], act['pane'])
        while time.time() < until and pane.screen().input() is None: time.sleep(.2)
    except (OSError, subprocess.SubprocessError): pass   # the sending says what is wrong
    D.send(app, dict(id=act['message'], work=act['work'], kind=D.MESSAGE, text=text, pictures=list(pictures), pid=live['pid'], procStart=live['procStart']), ours=True)

def _claude():
    home = os.path.expanduser('~'); more = [home + '/.local/bin', home + '/.claude/local', '/opt/homebrew/bin', '/usr/local/bin', home + '/.npm-global/bin']
    return shutil.which('claude', path=':'.join([os.environ.get('PATH', ''), *more]))   # a service often has a short PATH

def _environment():
    """What the new session gets from here. Not the marks of a session or of a tmux in which this program itself may run."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'TMUX', 'AGENTVIEW', 'INVOCATION_ID', 'JOURNAL_STREAM')) or k in ('CLAUDE_CONFIG_DIR', 'TMUX_TMPDIR')}
    folder = os.path.dirname(_claude())
    if folder not in env.get('PATH', '').split(':'): env['PATH'] = env.get('PATH', '') + ':' + folder
    return env

def _run(*args, folder=None):
    p = subprocess.run(['tmux', '-L', SERVER, *args], capture_output=True, text=True, timeout=10, errors='replace', env=_environment(), cwd=folder or os.path.expanduser('~'))
    if p.returncode: raise OSError(p.stderr.strip() or 'tmux failed')
    return p.stdout.strip()

def _have_server():
    """A tmux server that this program starts would belong to the service of Agentview: systemd would limit its memory, and end every session with the next update.
    So the first tmux server of the computer is started by systemd itself, outside of the service."""
    try: _run('list-sessions'); return
    except OSError: pass
    try:
        with open('/proc/self/cgroup') as f: service = f.read().strip().endswith('.service')
    except OSError: service = False
    if not service: return
    env = _environment(); keep = [f'--setenv={k}={env[k]}' for k in ('PATH', 'CLAUDE_CONFIG_DIR', 'TMUX_TMPDIR') if env.get(k)]
    p = subprocess.run(['systemd-run', '--user', '--quiet', '--collect', '--service-type=forking', *keep, shutil.which('tmux'), '-L', SERVER, 'new-session', '-d', '-s', 'agentview-begin', 'sleep', '15'], capture_output=True, text=True, timeout=15)
    if p.returncode: raise Failed(f'tmux could not be started outside of the service of Agentview ({p.stderr.strip()[:200]}). Type tmux in a terminal once, then press again')

def _launch(app, act):
    """Starts the one fixed program in a new tmux session, and returns the name of that session."""
    _have_server()
    base = re.sub(r'[^A-Za-z0-9_-]+', '-', os.path.basename(act['folder'].rstrip('/'))).strip('-') or 'claude'
    try: taken = set(_run('list-sessions', '-F', '#{session_name}').split('\n'))
    except OSError: taken = set()   # no server yet
    name = next(n for n in [base] + [f'{base}-{i}' for i in range(2, 1000)] if n not in taken)
    # `env` stands in front because tmux gives a single word to a command line. The window stays after an error, so that the error can be read.
    where = os.environ.get('CLAUDE_CONFIG_DIR')
    args = ['env', '-u', 'CLAUDECODE', *([f'CLAUDE_CONFIG_DIR={where}'] if where else []), _claude()] + (['--resume', act['resume']] if act['resume'] else [])
    act['name'] = name; app and _step(app, act, 'name')   # known before the window opens: a restart of this program can come at any moment
    try: _run('new-session', '-d', '-s', name, '-x', '120', '-y', '45', *args, ';', 'set-option', '-w', '-t', f'={name}:', 'remain-on-exit', 'on', folder=act['folder'])   # not with -c: tmux reads a # in it as its own language, and "#(...)" as a command
    except OSError as e: raise Failed(f'tmux did not start it: {e}')
    _find(act); app and _step(app, act, 'launch'); return name

def _find(act):
    act['pane'], act['pid'], act['socket'] = _run('list-panes', '-t', f"={act['name']}:", '-F', '#{pane_id} #{pane_pid} #{socket_path}').split(' ', 2)
    act['open'] = dict(command=attach_command(act['socket'], act['name']), where=None)

def start_in_terminal(folder):
    """`agentview start`: the same session as from the page, and this terminal shows it. Returns why it does not work, or does not return."""
    why = D.no_tmux() or not _claude() and 'The command claude was not found on this computer.'
    if why: return why
    act = dict(folder=folder, resume=None)
    try: _launch(None, act)
    except Failed as e: return str(e)
    inside = os.environ.get('TMUX', '').split(',')[0]; there = act['socket']
    if inside and os.path.realpath(inside) == os.path.realpath(there): args = ['tmux', 'switch-client', '-t', f"={act['name']}"]
    elif inside or not sys.stdout.isatty(): print(f"It runs. To see it: {act['open']['command']}"); return None
    else: args = ['tmux', '-S', there, 'attach', '-t', f"={act['name']}"]
    os.execvp('tmux', args)

def _pane(act):
    try: dead, code = (D._tmux(act['socket'], 'display-message', '-p', '-t', act['pane'], '#{pane_dead} #{pane_dead_status}').strip() + ' ').split(' ')[:2]
    except OSError as e: act['open'] = None; raise Failed(f'The tmux session ended, or tmux itself stopped ({e})')
    if dead not in ('0', '1'): act['open'] = None; raise Failed('The tmux session was closed')
    return dict(dead=dead == '1', code=code)

def _live_of(app, act):
    """The live file of the process that runs in our pane."""
    for f in glob.glob(app.home.root + '/sessions/*.json'):
        try: d = live_in(f)
        except (OSError, ValueError): continue
        if d and int(act['pid']) in (d.get('pid'), parent_of(d['pid'])) and is_alive(d) and (not act['resume'] or d['sessionId'] == act['resume']): return d
    return None

def _wait(app, act, name):
    """The live file of the new process, or None when it is open and does not begin. Raises Failed with the last words of a process that ended."""
    until = time.time() + START_SECONDS; asks = 0
    while time.time() < until:
        live = _came(app, act, name)
        if live: return live
        asks = asks + 1 if _waits(act) else 0
        if asks > 7: return None   # the same question for more than a second: it goes on only after an answer
        time.sleep(.2)
    return None

def _came(app, act, name):
    """One look: the live file of the new process, or None while it is not there yet."""
    live = _live_of(app, act)
    if live and live.get('status'):
        _run('set-option', '-w', '-u', '-t', f'={name}:', 'remain-on-exit'); return live
    p = _pane(act)
    if p['dead']:   # the code can be missing: tmux 3.4 does not always learn it
        words = [l.strip() for l in D._tmux(act['socket'], 'capture-pane', '-p', '-S', '-', '-t', act['pane']).split('\n') if l.strip() and not l.startswith('Pane is dead')]
        D._tmux(act['socket'], 'kill-session', '-t', f'={name}'); act['open'] = None
        raise Failed('claude ended at once' + (f' with code {p["code"]}' if p['code'] else '') + ('. It said: "' + redact(' '.join(words[-4:]))[:300] + '"' if words else ''))
    return None

def _waits(act):
    """Does its window show a dialog, such as the question whether the folder is trusted?"""
    try: s = D.Pane(act['socket'], act['pane']).screen()
    except (OSError, subprocess.SubprocessError): return False
    return s.input() is None and bool(re.search(r'entertoconfirm|esctocancel|entertocontinue', D.norm(''.join(s.lines)).lower()))
def _asks(act):
    try: lines = [l.strip(' │❯') for l in D.Pane(act['socket'], act['pane']).screen().lines]
    except (OSError, subprocess.SubprocessError): return ''
    q = next((l for l in lines if '?' in l), None); return f': "{redact(q)[:200]}"' if q else ''

# -- moving a session out of an ordinary window ------------------------------

def _end_old(app, work, body):
    """Ends the one process that has this session open, politely. True when it did, False when none was open."""
    sid = work['id']
    if not SESSION.fullmatch(sid): raise Refused('Its conversation cannot be found by its number.')
    try: live = D._live(app, sid)
    except Refused as e:
        if 'not running' in str(e): return False
        raise Refused('Two programs have this session open. Close one of them first.')
    if live['pid'] != body.get('pid') or str(live.get('procStart')) != str(body.get('procStart')): raise Refused('It was opened again by another program since the page was drawn.' if body.get('pid') else 'It is open now. Look at the page again.')
    if (live.get('entrypoint') or '').startswith('sdk'): raise Refused('A program started it and waits for its result.')
    if live.get('tmux') and D.locate(live): raise Refused('It already runs in tmux, so it can be answered directly.')
    if body.get('even_if_running') is not True:
        running = _running(work) or (live.get('status') not in ('idle', 'waiting') and 'work that still runs in it')
        if running: raise Refused(f'This would stop {running}. Nothing was changed.')
    pid = live['pid']; handle = os.pidfd_open(pid) if hasattr(os, 'pidfd_open') else None   # the number of a process can be given to another one, this handle cannot
    try:
        if not D.runs(live): return False
        signal.pidfd_send_signal(handle, signal.SIGTERM) if handle is not None else os.kill(pid, signal.SIGTERM)
    except ProcessLookupError: return True
    finally:
        if handle is not None: os.close(handle)
    until = time.time() + END_SECONDS
    while time.time() < until:
        if not D.runs(live): time.sleep(.3); return True
        time.sleep(.1)
    raise Failed(f'The program in the old window did not end within {END_SECONDS} seconds. It was asked politely and nothing was forced, so it may still run there')

def _answer_in_words(app, body):
    """The open question ends with the old process, and it is not always in the records. So the message repeats it."""
    a = body.get('answer')
    if not a: return ''
    if a.get('n') is None: return 'This session was started again while a question of yours was open. My answer to it: ' + D.clean(a['text'])
    call, _ = D._open_call(app, dict(a, work=body['work'])); given = call.get('input') or {}
    if 'allow' in a:
        what = R.describe(call['name'], given); what = given['command'] if call['name'] == 'Bash' else what[0]
        return f'This session was started again while you waited for my permission. You wanted to do this:\n{what}\nMy answer: ' + ('yes, do it.' if a['allow'] is True else 'no, do not do it.')
    out = ['This session was started again while a question of yours was open.']; questions = given.get('questions') or []
    if len(questions) != len(a['answers']): raise Refused('Not every question has an answer.')
    for q, x in zip(questions, a['answers']):
        if not all(0 < int(k) <= len(q['options']) for k in x.get('options') or []): raise Refused('This option is not offered.')
        words = [q['options'][int(k) - 1]['label'] for k in x.get('options') or []] + [D.clean(x['text'])] * bool(x.get('text'))
        if not words: raise Refused('Not every question has an answer.')
        out.append(f"You asked: {q['question']}\nMy answer: {', '.join(words)}")
    return '\n'.join(out)
