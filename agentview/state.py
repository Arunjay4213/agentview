"""The state of a piece of work. One function decides, and says why."""
import re

# States of a piece of work
WORKING = 'WORKING'
WORKING_IN_BACKGROUND = 'WORKING_IN_BACKGROUND'   # the main agent rests, its helpers or commands still run
NEEDS_YOU = 'NEEDS_YOU'                           # a question or a permission request is open
YOUR_TURN = 'YOUR_TURN'                           # finished its turn and asked nothing
YOU_STOPPED = 'YOU_STOPPED'                       # the owner stopped its turn, and it waits
QUIET_TOO_LONG = 'QUIET_TOO_LONG'                 # should be working, but nothing explains the silence
HIT_ERROR = 'HIT_ERROR'                           # Claude could not answer (usage limit, network)
ENDED = 'ENDED'                                   # the session was closed after its work
DIED = 'DIED'                                     # the process is gone in the middle of work
MACHINE_UNREACHABLE = 'MACHINE_UNREACHABLE'
ACTIVE = (WORKING, WORKING_IN_BACKGROUND, NEEDS_YOU, QUIET_TOO_LONG)

# What the owner is asked for
QUESTION, PERMISSION, PLAN, ASKED_IN_TEXT, UNKNOWN_INPUT = 'QUESTION', 'PERMISSION', 'PLAN', 'ASKED_IN_TEXT', 'UNKNOWN_INPUT'

# What the owner said about the small model. It gets nothing unless this is ON. A new install begins with NOT_ASKED, and the first page asks once
NOT_ASKED, ON, OFF = 'not asked', 'on', 'off'

# States of a helper agent
RUNNING, WAITING, FINISHED, FAILED, STOPPED, LOST = 'RUNNING', 'WAITING', 'FINISHED', 'FAILED', 'STOPPED', 'LOST'

QUIET_MS = 5 * 60_000   # with no open command, almost no real pause was longer

def question_in(text):
    """The question with which a message ends, or None. Code, tables and quoted lines do not count. It is asked for every message of long sessions, so each letter is looked at only a few times."""
    if '?' not in (text or ''): return None
    text = re.sub(r'```.*?```', '', text, flags=re.S)
    lines = [l.strip() for l in text.strip().split('\n') if l.strip() and not l.lstrip().startswith(('|', '>'))]
    for l in reversed(lines[-4:]):
        if '?' not in l: continue
        plain = re.sub(r'[*_`]', '', l); marks = [m.start() for m in re.finditer(r'\?(?=[\s)]|$)', plain)]
        if not marks: continue
        begin = max([m.end() for m in re.finditer(r'[!?]|\.(?!\S)', plain[:marks[-1]])], default=0)   # after the end of the sentence before it. A point inside of "v2.1" ends nothing
        return re.sub(r'^(?:[-*]|\d+[.)])\s*', '', plain[begin:marks[-1] + 1].strip())
    return None

def asked_at_end(say):
    """The question with which the last message of a session ends, also when only the beginning and the end of that message are stored."""
    return question_in((say or {}).get('end') or (say or {}).get('text'))

def hindered(refused):
    """Its commands are refused again and again and nobody is asked, so it looks busy but may never finish."""
    return refused['n'] >= 3 and refused['n'] * 4 >= refused['of'] and refused['of'] - refused['at'] < 12

LASTING = {'authentication_failed': 'Claude is signed out on this machine.', 'rate_limit': 'The usage limit of Claude was reached.'}   # errors that do not go away by trying again

def decide(now, live, alive, main, helpers_running, commands_running, last_activity, settle=False):
    """now: ms. live: the live state file or None. main: the state of the main fold.
    settle: live use, where a pause of a second between two turns is not yet a rest.
    Returns dict(state, why, since, need) where need is the kind of thing asked, or None."""
    def r(state, why, since=None, need=None): return dict(state=state, why=why, since=since or last_activity, need=need)
    ended = main['turn_ended']; asked = asked_at_end(main['last_say']) if ended and main['ended_by'] == 'AGENT' and main['last_say'] and main['last_say']['t'] >= (main['turn'] or 0) else None
    if not live or not alive:
        if ended is None and main['turn']: return r(DIED, 'The process is gone, and its last turn never finished.')
        if live and (helpers_running or commands_running): return r(DIED, 'The process is gone while subagents were still running.')
        return r(ENDED, 'The process is gone, and its last turn was finished.', ended)
    status = live.get('status'); since = live.get('statusUpdatedAt')
    if main['ended_by'] == 'ERROR' and main.get('error') in LASTING: return r(HIT_ERROR, LASTING[main['error']], ended)   # it cannot go on, whatever still runs in the background
    if status == 'waiting' and live.get('waitingFor') == 'dialog open' and not main['open']: status = 'idle'   # a menu that the owner opened
    if settle and status == 'idle' and since and now - since < 3000 and not main['open'] and main['ended_by'] != 'OWNER': status = 'busy'   # it is idle for a second between two turns. After a stop by the owner no next turn follows by itself
    if status == 'waiting':
        tools = [c['tool'] for c in main['open'].values()]; what = live.get('waitingFor') or 'input'
        need = QUESTION if 'AskUserQuestion' in tools else PLAN if 'ExitPlanMode' in tools else PERMISSION if 'permission' in what or 'request' in what else UNKNOWN_INPUT
        return r(NEEDS_YOU, f'Claude Code reports that it waits for you: {what}.', since, need)
    if status == 'busy' and ended and main['ended_by'] != 'OWNER' and now - ended > 60_000: status = 'idle'   # the live file can lag behind the records
    if status == 'busy':
        if not main['open'] and not helpers_running and not commands_running and now - last_activity > QUIET_MS:
            return r(QUIET_TOO_LONG, f'It should be working, but nothing was written for {(now - last_activity) // 60_000} minutes and no command is running.')
        return r(WORKING, 'Claude Code reports that it is busy.', main['turn'])
    if asked: return r(NEEDS_YOU, 'Its last message ends with a question to you.', ended, ASKED_IN_TEXT)
    if helpers_running or commands_running:
        parts = [f'{helpers_running} subagent{"s" * (helpers_running != 1)}'] * bool(helpers_running) + [f'{commands_running} command{"s" * (commands_running != 1)}'] * bool(commands_running)
        return r(WORKING_IN_BACKGROUND, 'The main agent rests while ' + ' and '.join(parts) + (' still runs.' if helpers_running + commands_running == 1 else ' still run.'), ended)
    if main['ended_by'] == 'ERROR': return r(HIT_ERROR, 'Its last answer was an error from Claude, and it has not gone on since.', ended)
    if main['ended_by'] == 'OWNER': return r(YOU_STOPPED, 'You stopped it.', ended)
    return r(YOUR_TURN, 'It finished its turn and asked nothing.' if main['asks'] else 'It is open and waits for a first request.', ended)
