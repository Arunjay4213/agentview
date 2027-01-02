"""The window of a session as it stands in tmux, for the page, and the keys that the owner presses there.

Everything else in Agentview reads records. Some things exist only in the window: menus such as the one of "/model", the question
whether a folder is trusted, a login. So the page can show the window itself. It is only read while the owner has it open.
A key goes in only after a press of the owner in that view, only to the same process, and only when it is one of KEYS or a letter.
Every key that can decide or change something (all but MOVES) also needs the mark of what the owner saw. The window is read again before each one: when another dialog has opened, nothing more is pressed.
"""
import json
import re
import time

from . import deliver as D
from .redact import MARK, redact
from .store import NotThere

KEYS = {'Enter', 'Escape', 'Up', 'Down', 'Left', 'Right', 'Tab', 'BTab', 'Space', 'BSpace', 'PageUp', 'PageDown', 'Home', 'End', 'C-c', 'C-o', 'C-r', 'C-t', 'C-b', 'C-u', 'C-s', 'C-a', 'C-e', 'C-w', 'C-k'}
MOVES = {'Up', 'Down', 'Left', 'Right', 'PageUp', 'PageDown', 'Home', 'End'}
MOST = 200                    # keys in one press. The page sends what was typed since the last answer
OPEN, MENU = 'INPUT', 'MENU'  # what the window waits for: a message, or something else

COLORS = ['#3b4048', '#e5727a', '#7fbf7f', '#d9b25f', '#6ca6e8', '#c58fd6', '#5fbfc4', '#d5d8dc', '#7a818a', '#ff8d94', '#9ad99a', '#f0cb7c', '#8dbcf5', '#dba9ea', '#7fd8dc', '#ffffff']
def color(n):
    if n < 16: return COLORS[n]
    if n > 231: g = 8 + 10 * (n - 232); return f'#{g:02x}{g:02x}{g:02x}'
    return '#' + ''.join(f'{0 if x == 0 else 55 + 40 * x:02x}' for x in ((n - 16) // 36, (n - 16) // 6 % 6, (n - 16) % 6))

def _codes(codes, s):
    """One sign sequence of a terminal, added to the style `s`: {f, b: colors, and B, D, I, U, R for bold, faint, slanted, underlined, turned round}."""
    codes = [int(c) if c else 0 for c in codes] or [0]
    while codes:
        c = codes.pop(0)
        if c == 0: s.clear()
        elif c in (38, 48, 58) and codes:
            how = codes.pop(0); v = None
            if how == 5 and codes: v = color(min(codes.pop(0), 255))
            elif how == 2 and len(codes) >= 3: v = '#%02x%02x%02x' % tuple(min(codes.pop(0), 255) for _ in range(3))
            if v and c != 58: s['f' if c == 38 else 'b'] = v
        elif c in (1, 2, 3, 4, 7): s['BDIU  R'[c - 1]] = 1
        elif c == 22: s.pop('B', None); s.pop('D', None)
        elif c in (23, 24, 27): s.pop({23: 'I', 24: 'U', 27: 'R'}[c], None)
        elif c == 39: s.pop('f', None)
        elif c == 49: s.pop('b', None)
        elif 30 <= c <= 37: s['f'] = COLORS[c - 30]
        elif 90 <= c <= 97: s['f'] = COLORS[c - 82]
        elif 40 <= c <= 47: s['b'] = COLORS[c - 40]
        elif 100 <= c <= 107: s['b'] = COLORS[c - 92]

BEGIN, END = re.compile(r'-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)'), '-----END'
KEY_TEXT, KEY_HEAD, WORD = re.compile(r'[A-Za-z0-9+/=\\"\',;]+'), re.compile(r'(?:Proc-Type|DEK-Info): '), re.compile(r'[\w+/=.~-]*[\w+/=-]')
def _key_blocks(texts):
    """The numbers of the lines that hold a whole private key, or its start when the end is not in the window. It stops at the first line that is no key: what stands below must stay, such as a question that waits for an answer."""
    hide, at = set(), 0
    while at < len(texts):
        if not BEGIN.search(texts[at]): at += 1; continue
        hide.add(at); ended = END in texts[at]; at += 1; empty = False
        while at < len(texts) and not ended and not BEGIN.search(texts[at]):
            t = re.sub(r'^[\s│|>+-]*(?:\d+[\s│|:→]+)?', '', texts[at]).strip(' │'); ended = END in texts[at]   # a number of a line can stand before it
            if t and not ended and not KEY_HEAD.match(t) and not (KEY_TEXT.fullmatch(t) and (len(t) > 15 or not empty)): break
            empty = not t; hide.add(at); at += 1
    return hide

def _safe(texts, wide):
    """The same lines without secrets. One can go over several lines: a private key, or a long one that was broken at the edge of the window or before it."""
    texts = [t.rstrip() for t in texts]; out = [redact(t) for t in texts]; block = _key_blocks(texts)
    for i in block: out[i] = out[i] if BEGIN.search(texts[i]) or not texts[i] else MARK
    rest = ['' if i in block else t for i, t in enumerate(texts)]; whole = redact('\n'.join(rest)).split('\n')   # the lines keep their numbers
    if len(whole) == len(rest): out = [w if o == t and w != r else o for t, r, o, w in zip(texts, rest, out, whole)]
    elif whole != rest: out = [o if r in whole else MARK for r, o in zip(rest, out)]
    at = 0
    while at < len(texts):
        end = at + 1
        while end < len(texts) and len(texts[end - 1]) >= wide - 8 and rest[end].strip(): end += 1   # this line goes on in the next one
        if end - at > 1:
            parts = [t.strip(' │') for t in rest[at:end]]; joined = redact(''.join(parts))
            if joined != ''.join(parts): out[at:end] = [o if p in joined or o != t else MARK for p, o, t in zip(parts, out[at:end], texts[at:end])]
        at = end
    for i in range(1, len(out)):
        if i - 1 not in block and out[i - 1] != texts[i - 1] and out[i - 1].rstrip(' │').endswith(MARK) and WORD.fullmatch(texts[i].strip(' │')): out[i] = MARK   # one word below the end of a secret can be the rest of it
    return out

def lines(raw, wide=80):
    """[[[text, style]]]: each line in parts of one style. A line that holds a secret comes without it, and without its colors."""
    out, s = [], {}
    for line in raw.rstrip().split('\n'):
        parts, at = [], 0
        for m in [*D.ESCAPE.finditer(line), None]:
            text = line[at:m.start() if m else None]
            if text: parts.append([text, dict(s)])
            if not m: break
            at = m.end()
            if m[1] is not None: _codes(re.split('[;:]', m[1]) if m[1] else [], s)
        out.append(parts)
    texts = [''.join(p[0] for p in l) for l in out]
    return [l if safe == t.rstrip() else [[safe, {}]] for l, t, safe in zip(out, texts, _safe(texts, wide))]

def mark(screen, live=None):
    """What the window waits for: INPUT, or MENU:<which dialog>:<all that it shows>. The first part is another one for each dialog, also when two have the same words:
    it holds the process, the time at which the process said that it waits, and the question. It stays when the owner moves or types in the dialog. The second part is everything from the frame of the dialog on."""
    if screen.input() is not None or screen.input('!') is not None: return OPEN
    below = len(screen.lines) if screen.first is None else screen.first
    top = max((i for i, l in enumerate(screen.lines[:below]) if l.startswith('─' * 10)), default=-1) + 1; clean = lambda ls: re.sub(r'[❯▸✔☐☒◐◑◒◓○●]|(?<=automaticallyblockthisrequestin)(about)?[\d:]+(second|minute)?s?', '', D.norm(''.join(ls)))   # a countdown is no other dialog
    of = [live.get('pid'), live.get('statusUpdatedAt')] if live else []
    return f"{MENU}:{D.digest(json.dumps(of) + clean(screen.lines[top:below] if screen.first is not None else []))}:{D.digest(clean(screen.lines[top:]))}"
def _dialog(mark): return str(mark).rpartition(':')[0] or mark

def _of_work(app, sid, pid=None, start=None):
    """(live file, pane) of a session. `pid` and `start`: the process that the owner saw."""
    w = next((w for w in app.works if w['id'] == sid and w.get('local', True)), None)
    if not w: raise D.Refused(D.unknown(app))
    if D.ways(w)['way'] != D.TMUX: raise D.Refused(D.ways(w)['why'])
    live = D.live_of(app, w['pid'])
    if not live or not D.runs(live): raise D.Refused('Its program is not running any more.')
    if pid is not None and (str(live['pid']) != str(pid) or str(live.get('procStart')) != str(start)): raise D.Refused('The program was replaced by another one since the page was drawn.')
    if (live.get('entrypoint') or '').startswith('sdk'): raise D.Refused('It was started by a program and has no window to type into.')
    return live, D._find_pane(live)

def _of_start(app, id):
    """The window of a start that asks something before it begins. It has no session yet."""
    from . import manage as M
    act = D._last(app.store, str(id))
    if not act or 'folder' not in act: raise NotThere(id)
    if act['state'] != M.ASKS_FIRST: raise D.Refused('It does not ask anything now.')
    try: dead = M._pane(act)['dead']
    except M.Failed as e: raise D.Refused(f'{e}.')
    now = D._tmux(act['socket'], 'display-message', '-p', '-t', act['pane'], '#{pane_pid} #{pane_in_mode}').split()
    if dead or now[:1] != [str(act['pid'])]: raise D.Refused('It was closed.')
    if now[1:] != ['0']: raise D.Refused('Its tmux window is scrolled back or in copy mode. Press q there first.')
    return None, D.Pane(act['socket'], act['pane'])

def _find(app, b): return _of_start(app, b['start']) if b.get('start') else _of_work(app, str(b['work']), b.get('pid'), b.get('procStart'))

def _picture(live, pane):
    raw = D._tmux(pane.socket, 'capture-pane', '-p', '-e', '-t', pane.id); s = D.Screen(raw); wide = D._tmux(pane.socket, 'display-message', '-p', '-t', pane.id, '#{pane_width}').strip()
    return dict(lines=lines(raw, int(wide or 80)), wide=int(wide or 80), mark=mark(s, live), session=live and live.get('sessionId'), why=None)

def look(app, b):
    """What the window shows now: dict(lines, wide, mark, session), or dict(lines=None, why). Presses nothing."""
    try: return _picture(*_find(app, b))
    except D.Refused as e: return dict(lines=None, why=str(e))
    except (OSError, D.subprocess.SubprocessError): return dict(lines=None, why='Its window cannot be read.')

_done = {}   # ids of the last presses -> when. A press that comes twice counts once
def press(app, b):
    """body: id, work with pid and procStart, or start; keys: [{k: one of KEYS} or {t: text}], in order; mark: what the owner saw. Returns the window after it, with `refused` when nothing was pressed."""
    id, keys = str(b['id']), b['keys']
    if not re.fullmatch(r'[\w-]{8,64}', id) or not isinstance(keys, list) or not 0 < len(keys) <= MOST: raise ValueError('bad keys')
    for x in keys:
        if not (set(x) == {'k'} and x['k'] in KEYS or set(x) == {'t'} and isinstance(x['t'], str) and x['t']): raise ValueError('not a key that may be pressed')
    texts = [D.clean(x['t'], strip=False) if 't' in x else None for x in keys]
    with D._lock:
        for i in [i for i, t in _done.items() if time.time() - t > 300]: del _done[i]
        again = id in _done; _done[id] = time.time(); at = str(b.get('work') or b.get('start')); busy = at in D._running
        if not busy: D._running[at] = id   # no other text goes in between
    try:
        live, pane = _find(app, b)
        if not again:
            if busy: raise D.Refused('Something else is being sent to this session right now.')
            look_at = lambda: mark(pane.screen(), live and D.live_of(app, live['pid'])); steers = [x.get('k') not in MOVES for x in keys]; seen = b.get('mark')
            if any(steers) and look_at() != seen: return dict(_picture(live, pane), refused='The window has changed, so this was not pressed. Look at it and press again.')
            if app.store: app.store.log('KEYS', work=b.get('work'), start=b.get('start'), keys=[x.get('k') or f"{len(x['t'])} letters" for x in keys])   # never the letters: they can be a password
            for i, (x, text) in enumerate(zip(keys, texts)):
                if i and steers[i] and _dialog(look_at()) != _dialog(seen): return dict(_picture(live, pane), refused='The window changed while you typed, so the rest was not pressed. Look at it and go on.')
                if text: pane.type(text) if len(text) < 20 and '\n' not in text else pane.paste(text)
                elif 'k' in x: pane.pressed = True; D._tmux(pane.socket, 'send-keys', '-t', pane.id, x['k'])
                time.sleep(.02)
            time.sleep(.15)
        return _picture(live, pane)
    except D.Refused as e: return dict(lines=None, why=str(e), refused=str(e))
    except (OSError, D.subprocess.SubprocessError): return dict(lines=None, why='Its window is not there any more.', refused=None)
    finally:
        with D._lock:
            if D._running.get(at) == id: D._running.pop(at)
