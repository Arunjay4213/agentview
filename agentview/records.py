"""Turn Claude Code's own records into events.

One Fold reads one conversation file (a main session or one subagent), line by line, in order.
Everything it remembers is plain JSON in `self.s`, so a fold can be saved, resumed, or stopped at any time T.
The record format is internal to Claude Code: anything unknown is counted and skipped, never an error.

Events are small dicts: {"n": number, "t": ms, "k": kind, "agent": id or "", "ref": [offset, length], ...}
"""
import hashlib
import html
import json
import os
import re
from datetime import datetime

from .private import SECRET, WORDS, all_left, left_out, names_left
from .redact import MARK, reads_env, redact, redact_all

# Event kinds
ASK = 'ASK'              # words typed by the owner
PEER = 'PEER'            # a message from another session or program
SAY = 'SAY'              # text written by the agent
THINK = 'THINK'          # a short thought that Claude Code shows on screen
CALL = 'CALL'            # one use of a tool, updated when the result arrives
NOTE = 'NOTE'            # background work reported back
STOP = 'STOP'            # the owner stopped the agent
TURN_END = 'TURN_END'
COMPACT = 'COMPACT'      # the conversation was shortened, the agent lost detail
ERROR = 'ERROR'          # Claude itself could not answer (limits, network)
RECAP = 'RECAP'          # Claude Code's own recap
COMMAND = 'COMMAND'      # a command of Claude Code that the owner ran ("/model", "! git status"). `out` is what it printed

# How a tool call went
RUNNING, OK, FAILED, STOPPED, BACKGROUND = 'RUNNING', 'OK', 'FAILED', 'STOPPED', 'BACKGROUND'
REJECTED, BLOCKED = 'REJECTED', 'BLOCKED'   # the owner said no, a permission rule said no

# Large records that never help. They are recognized by their first bytes, before any JSON parsing.
SKIP_TYPES = ('api-request', 'file-history', 'mode', 'permission-mode', 'session-owner', 'atis-latch', 'tools-used', 'data-flow-records', 'call-started', 'artifact-', 'declined-call', 'derived-from')
SKIP = tuple(f'{{"type":"{t}'.encode() for t in SKIP_TYPES)
KNOWN = {'user', 'assistant', 'system', 'attachment', 'queue-operation', 'last-prompt', 'ai-title', 'custom-title', 'agent-name', 'summary', 'progress', 'pr-link', 'cost-state', 'frame-link', 'data-flow-incomplete', 'continued-in'}
CARRIED = re.compile(r'^This session was started again while (?:a question of yours was open\.|you waited for my permission\.\s*(?:You wanted to do this:.*?\n(?=My answer))?)\s*(?:My answer(?: to it)?: )?', re.S)   # manage.py writes this before the answer of the owner, when it opens a closed session with it
HARNESS = re.compile(r'\[Workflow harness\s*\W+\s*(user request|computed task)\]')   # a workflow puts its own words before the order of a helper

def head_of(text): return hashlib.sha1(cut(text, 6000).encode('utf-8', 'replace')).hexdigest()[:16]   # the whole text: people begin many messages with the same words
SAYS_FAILED = re.compile(r'(?mi)\bexit(?: ?code| ?status)?\s*[=:]\s*[1-9]\d*\b|^Traceback \(most recent|^AssertionError\b|(?-i:^(?:FAIL|FAILED|not ok)\b)|\b[1-9]\d* wrong$')   # "python test.py; echo exit=$?" ends well, but the test did not
TEST = re.compile(r'(?:python\S* (?:-\w+ )*\S*\btests?\b\S*\.py|python\S* (?:-\w+ )*(?:\S*/)?(?:test_\S*|\S*_test)\.py|node --test|(?:sh|bash) \S*test\S*\.sh|\./\S*test\S*|pytest|unittest|cargo (?:nextest|test)|go test|(?:npm|pnpm|yarn|bun)(?: run)? test\S*|vitest|jest|playwright test|ctest|make (?:test|check)|rspec|mvn test|gradle test|tox)\b')
BUILD = re.compile(r'(?:cargo (?:build|check|clippy)|tsc|(?:npm|pnpm|yarn|bun)(?: run)? (?:build|lint|typecheck)|make|ruff|eslint|mypy|go (?:build|vet)|docker build)\b')
COUNTS = re.compile(r'(\d+) (passed|failed|errors?|failures?|skipped)\b')
# Acts that are hard to undo or that leave this computer
WEIGHTY = [
    ('DELETED', re.compile(r'(?:^|[;&|(\s])(?:sudo\s+)?rm\s+(?:-\w*[rf]\w*\s+)+|\bgit (?:clean -\w*f|branch -D|stash drop)|\bdrop (?:table|database)\b|Remove-Item\b.*-Recurse', re.I)),
    ('REWROTE_HISTORY', re.compile(r'\bgit (?:reset --hard|push\s.*(?:--force|-f\b)|rebase|filter-branch|commit --amend)')),
    ('PUSHED', re.compile(r'\bgit push\b|\bgh (?:pr (?:create|merge)|release create)\b')),
    ('PUBLISHED', re.compile(r'\b(?:npm|pnpm|yarn|cargo|twine|uv) (?:publish|upload)\b|\bvercel\b.*--prod|\bkubectl apply\b|\bterraform apply\b')),
    ('COMMITTED', re.compile(r'\bgit commit\b')),
    ('INSTALLED', re.compile(r'\b(?:sudo\s+)?(?:apt|apt-get|brew|snap)\s+install\b')),
]

CUT_LETTER = re.compile('[\ud800-\udfff]')   # one half of an emoji, as JavaScript leaves it when it cuts a text in the middle of one. No file, database or page takes it
def whole_letters(x):
    if isinstance(x, str): return CUT_LETTER.sub('\ufffd', x)
    if isinstance(x, list): return [whole_letters(v) for v in x]
    if isinstance(x, dict): return {whole_letters(k): whole_letters(v) for k, v in x.items()}
    return x
def parse(raw):
    """The JSON in these bytes. A letter that is not whole becomes a sign for "unknown", and all others stay. ValueError when it is no JSON."""
    try: x = json.loads(raw.decode('utf-8', 'replace'), parse_constant=lambda c: None); return whole_letters(x) if b'\\ud' in raw or b'\\uD' in raw else x   # NaN is no JSON, and no browser reads it
    except RecursionError: raise ValueError('nested too deeply')

def ms(t):
    return int(datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp() * 1000)

# -- what the files of Claude Code hold ----------------------------------
# Each value from them is looked at once, where it comes in: known() leaves out what has another type than this version expects, as if it were not there. So nothing behind has to ask for types, and an unknown form costs one value and never the page.
def known(x, shape):
    """x without the values that do not fit the shape: a type, a function that gives the value or None, a dict for the fields that are used (all others stay as they are), a list for a list of such things, or a tuple when several are right."""
    if isinstance(shape, type): return x if isinstance(x, shape) else None
    if isinstance(shape, dict): return {k: y for k, v in x.items() if (y := known(v, shape[k]) if k in shape else v) is not None} if isinstance(x, dict) else None
    if isinstance(shape, list): return [y for v in x if (y := known(v, shape[0])) is not None] if isinstance(x, list) else None
    if isinstance(shape, tuple): return next((y for s in shape if (y := known(x, s)) is not None), None)
    return shape(x)
def path_in(v): return v if isinstance(v, str) and v and '\0' not in v and len(v) <= 4096 else None   # what no system takes as a path is none
def word(v): return v if isinstance(v, str) and '\0' not in v and len(v) <= 500 else None   # a name, a kind or a number that somebody gave. What is longer is something else
def number(v): return v if type(v) is int and abs(v) < 1 << 53 else None
def moment(v): return v if type(v) is int and 0 < v < 4102444800_000 else None   # a time in ms, until the year 2100. Others cannot be shown
def stamp(v):
    try: return v if moment(ms(v)) else None
    except (ValueError, TypeError, AttributeError, OverflowError): return None
def questions_in(v):
    """The questions of a call when they have the form that this version knows, otherwise none."""
    ok = isinstance(v, list) and all(isinstance(q, dict) and isinstance(q.get('question'), str) and isinstance(q.get('options'), list) and all(isinstance(o, dict) and isinstance(o.get('label'), str) for o in q['options']) for q in v)
    return known(v, [dict(header=str, options=[dict(description=str)])]) if ok else []
PARTS = (str, [dict(type=word, text=str, source=dict(type=word, data=str))])
INPUT = dict.fromkeys(('command', 'description', 'prompt', 'script', 'name', 'pattern', 'query', 'url', 'summary', 'skill', 'old_string', 'new_string', 'content', 'plan'), str) | dict(file_path=path_in, notebook_path=path_in, todos=[dict(status=word, activeForm=str, content=str)], edits=[dict(old_string=str, new_string=str)])
OWN_TOOLS = {'Bash', 'Agent', 'Task', 'Workflow', 'Edit', 'MultiEdit', 'Write', 'NotebookEdit', 'Read', 'Grep', 'Glob', 'WebSearch', 'WebFetch', 'SendMessage', 'Skill', 'TaskStop', 'AskUserQuestion', 'ExitPlanMode', 'TodoWrite'}   # the fields of other tools can have the same names and hold anything
def block(b):
    b = known(b, dict(type=word, text=str, thinking=str, id=word, name=word, input=dict, tool_use_id=word, content=PARTS)); return dict(b, input=known(b['input'], INPUT)) if b and b.get('name') in OWN_TOOLS and 'input' in b else b
def texts(v): return {k: x for k, x in v.items() if isinstance(x, str)} if isinstance(v, dict) else None
RESULT = dict.fromkeys(('agentId', 'runId', 'backgroundTaskId', 'task_id', 'shell_id', 'status', 'type'), word) | dict(taskId=(word, number), filePath=path_in, content=PARTS, oldString=str, newString=str, originalFile=str, structuredPatch=[dict(newStart=number, lines=[str])], file=dict(content=str), task=dict(id=(word, number)), statusChange=dict(to=word), answers=texts)
KIND, WHERE = dict(kind=word), dict(cwd=path_in, entrypoint=word)
RECORD = WHERE | dict.fromkeys(('type', 'subtype', 'version', 'gitBranch', 'operation', 'permissionMode', 'promptSource', 'toolDenialKind', 'continuedInSessionId'), word) | dict.fromkeys(('durationMs', 'pendingBackgroundAgentCount', 'pendingWorkflowCount', 'retryAttempt'), number) | dict(timestamp=stamp, aiTitle=str, customTitle=str, content=str, origin=KIND, permissionDecision=dict(source=word),
    message=dict(model=word, stop_reason=word, content=(str, [block])), toolUseResult=(RESULT, str), attachment=dict(type=word, prompt=PARTS, origin=KIND, commandMode=word), error=(word, dict(message=str)))
META = dict(description=str, parentAgentId=word, toolUseId=word, workflowPhase=str)   # beside the file of a subagent
SESSION = WHERE | dict.fromkeys(('sessionId', 'nameSource', 'kind', 'status', 'waitingFor', 'tmux'), word) | dict(pid=number, procStart=(word, number), name=str, startedAt=moment, statusUpdatedAt=moment, updatedAt=moment)   # of a running session
def backups(v): return {k: y for k, x in v.items() if (y := known(x, BACKUP))} if isinstance(v, dict) else None
BACKUP = dict(backupFileName=word, backupTime=stamp, realParentDir=path_in); KEPT = dict(trackingPath=path_in, backup=BACKUP, snapshot=dict(trackedFileBackups=backups))   # what it keeps of the files that it changed
def record(raw):
    """One line of a conversation. ValueError when it is none."""
    r = known(parse(raw), RECORD)
    if r is None: raise ValueError('no record')
    return r

# Every text that is kept passes through one of these two, and both remove secrets first.
def cut(s, n):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    s = redact(s[:n + 4000])
    return s if len(s) <= n else s[:n - 1] + '…'

def ends(s, n, from_env=False):
    """The end of a long text: results of commands say the important thing last."""
    s = redact(re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', s[-(n + 4000):]), from_env)   # without the codes for colours
    return s if len(s) <= n else '…' + s[-(n - 1):]

def said_(e, text):
    """What is remembered of the last message. A long one is stored without its end, and a question to the owner stands there."""
    return dict(t=e['t'], n=e['n'], text=e['text'], **(dict(end=redact(text[-5500:])[-1500:]) if e['text'].endswith('…') and len(e['text']) >= 6000 else {}))
def handed_back(i):
    """What a helper of a workflow returns is data for a program. In words: what it calls serious, else its own sentence about it, else the first of its results."""
    words = lambda x: next((v.strip() for v in (x.values() if isinstance(x, dict) else [x]) if isinstance(v, str) and len(v.strip()) > 11 and ' ' in v.strip()), '')
    if not isinstance(i, dict): return ''
    rows = [x for v in i.values() if isinstance(v, list) for x in v if words(x)]
    grave = [words(x) for x in rows if isinstance(x, dict) and any(isinstance(v, str) and v.upper() in ('CRITICAL', 'SERIOUS', 'SEVERE', 'HIGH', 'BLOCKER') for v in x.values()) and not any(x.get(k) is False for k in ('real', 'valid', 'confirmed'))]
    return cut(f"Serious: {' '.join(grave)}" if grave else words(i) or ' '.join(map(words, rows)), 2000)
def order_of(text):
    """What a helper of a workflow has to do. The harness puts its own words around it."""
    return re.sub(r'(?m)^  ', '', text.partition('task text follows:')[2] or text.partition('\n')[2]).strip() or text
def text_of(content):
    if isinstance(content, str): return content
    if not isinstance(content, list): return ''
    return '\n'.join(b.get('text', '') for b in content if isinstance(b, dict) and b.get('type') == 'text')

TERMINAL = re.compile(r'\x1b\[[\d;:?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)')   # colors and the like, which only a terminal understands
def tag(name, s):
    m = re.search(f'<{name}>(.*?)</{name}>', s, re.S)
    return html.unescape(m.group(1).strip()) if m else ''

HERE = re.compile(r"<<-?\s*([\"']?)(\w+)\1.*?^\s*\2\s*$", re.S | re.M)
BEFORE = re.compile(r'^(?:\w+=\S*\s+|(?:timeout(?:\s+-\S+)*\s+\S+|nice(?:\s+-n\s*\S+|\s+-\d+)?|time|env|sudo|npx|bunx|pnpm exec|uv run|poetry run|xvfb-run|python\S*\s+-m)\s+|\(\s*|(?:if|then|do|while|!)\s+)+')
def really_run(command):
    """The commands that a shell line starts. The text of a file that it writes, and words in quotes, are not commands."""
    c = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", '""', HERE.sub('', command))
    return [BEFORE.sub('', x.strip()) for x in re.split(r'\|\|?|&&?|;|\n', c) if x.strip()]

def describe(name, i):
    """What a tool call does, from its own input: (title, detail, file)."""
    if not isinstance(i, dict): return name, cut(i, 300), None
    f = i.get('file_path') or i.get('notebook_path')
    if name == 'Bash': return i.get('description') or cut(i.get('command', ''), 120), cut(i.get('command', ''), 1500), None
    if name in ('Agent', 'Task'): return i.get('description') or 'Start an agent', cut(i.get('prompt', ''), 1500), None
    if name == 'Workflow':
        m = re.search(r"description:\s*['\"`](.+?)['\"`],?\s*\n", i.get('script', '')) or re.search(r"name:\s*['\"`](.+?)['\"`]", i.get('script', ''))
        return m.group(1) if m else str(i.get('name') or 'Start a workflow'), cut(i.get('script', ''), 1500), None
    if name in ('Edit', 'MultiEdit', 'Write', 'NotebookEdit', 'Read'): return f"{'Read' if name == 'Read' else 'Change'} {f}", '', f
    if name in ('Grep', 'Glob'): return f"Search for {cut(str(i.get('pattern', '')), 80)}", '', None
    if name in ('WebSearch', 'WebFetch'): return f"Look up {cut(str(i.get('query') or i.get('url') or ''), 100)}", '', None
    if name == 'SendMessage': return f"Tell another agent: {i.get('summary') or cut(str(i.get('message', '')), 80)}", cut(str(i.get('message', '')), 1500), None
    if name == 'Skill': return f"Load the skill {i.get('skill')}", '', None
    if name == 'TaskStop': return 'Stop background work', '', None
    return i.get('description') or name.split('__')[-1].replace('_', ' '), cut(i, 400), f

def code_named(command):
    """The files of code that a command names, without those in scratch folders and behind variables."""
    from .code import CODE
    return [f for f in re.findall(r'[\w@+./-]+\.\w+', re.sub(r'(?:\$\w+|\$\{\w+\}|(?<![\w.])/tmp)/[\w@+./-]*', ' ', command)) if CODE.search(f)]
def patch_counts(patch):
    add = rem = 0
    for h in patch or []:
        for l in h.get('lines', []): add += l.startswith('+'); rem += l.startswith('-')
    return add, rem

FILE = re.compile(r'[\w./~-]*\w\.(?:md|txt|rst|org|html?|pdf)\b')
POINTER = re.compile(r'^\W*(?:please |now |ok |first )*(?:read|open|do|follow|see|carry out|execute|work on|start with|implement|continue with)\b', re.I)
def points_to(text):
    """The file that a short request only points to, such as "Read BRIEF.md and carry it out"."""
    m = FILE.search(text or ''); return m.group(0) if m and len(text) < 400 and (POINTER.search(text) or len(text) < 80) else None

# -- what is not kept ------------------------------------------------------
LEFT_OUT, SECRETS = 'LEFT_OUT', 'SECRETS'   # why the text of a step is not kept: it touches a folder that the owner left out, or it reads a file for secrets
LEFT_TITLE, LEFT_TEXT = 'A step in a folder that is left out', '(Written in a folder that is left out)'
CD = re.compile(r'(?:^|[\n;&|(])\s*(?:cd|pushd)\s+["\']?([^\s;&|)"\']+)')
READER = re.compile(r"""(?:^|[\n;&|($`])\s*(?:sudo\s+)?(?:cat|tac|head|tail|less|more|bat|nl|e?grep|rg|awk|sed|cut|sort|uniq|tr|strings|xxd|od|hexdump|base64|jq|yq|diff|openssl|gpg)\s([^\n;&|]*)|<\s*([^\s;&|<>()]+)|(?:open|read_text|readFileSync|Path)\(\s*[rfb]?(['"][^'"\n]{1,300}['"])""")
def shut(name, i, f, at):
    """LEFT_OUT, SECRETS or None. By the names in the call, before anything of it is kept."""
    if left_out(at): return LEFT_OUT
    full = lambda p, base=at: os.path.normpath(os.path.join(base or '/', os.path.expanduser(p)))
    if name == 'Bash' and isinstance(c := i.get('command'), str):
        base = at
        for m in CD.finditer(c):
            base = full(m[1], base)
            if left_out(base): return LEFT_OUT
        words = {w for w in WORDS.findall(c) if '://' not in w and len(w) < 1000}
        for w in words:
            if '/' in w and (left_out(full(w)) or base != at and left_out(full(w, base))): return LEFT_OUT
        if names_left(c, at, True) or base != at and names_left(c, base, True): return LEFT_OUT
        return SECRETS if any(SECRET.search(os.path.expanduser(w)) for m in READER.finditer(c) for w in WORDS.findall(m[1] or m[2] or m[3] or '')) else None
    names = [f] * bool(f) + [v for v in i.values() if isinstance(v, str) and '/' in v and len(v) < 1000 and '\n' not in v and '://' not in v]
    return LEFT_OUT if any(left_out(full(v)) for v in names) or any(full(v) in all_left() for v in i.values() if isinstance(v, str) and len(v) < 256) else SECRETS if f and (SECRET.search(f) or redact(f) != f) else None
def without(r):
    """A record that was written while the agent stood in a folder that is left out: that something was said, and not what."""
    m = r.get('message') or {}; hide = lambda t: re.sub(r'(?s)<(summary|result)>.*?</\1>', r'<\1></\1>', t) if t.lstrip().startswith('<task-notification>') else LEFT_TEXT if t.strip() else t
    if isinstance(m.get('content'), str): m['content'] = hide(m['content'])
    for b in m['content'] if isinstance(m.get('content'), list) else ():
        for k in ('text', 'thinking'):
            if isinstance(b, dict) and isinstance(b.get(k), str): b[k] = hide(b[k])
    if isinstance(r.get('content'), str): r['content'] = hide(r['content'])
    if isinstance(a := r.get('attachment'), dict) and a.get('prompt'): a['prompt'] = hide(text_of(a['prompt']))
def names_of(folders, base=None):
    """How a text can name these folders. base: the folder of the session, in which such a folder can also have a short name. That one ends with "/"."""
    home = os.path.expanduser('~'); return {n for f in folders for n in (f, '~' + f[len(home):] if f.startswith(home + '/') else f, os.path.relpath(f, base) + '/' if base and base != '/' and f.startswith(base + '/') else f)}
def naming(folders, base=None):
    """Finds these names in a text. "shop.old" and "shop-two" are other folders than "shop", and "old/shop/" is not the "shop/" of this session."""
    names = sorted(names_of(folders, base), key=len, reverse=True)
    return re.compile('|'.join(r'(?<![\w./-])(?:\./)?' + re.escape(n) if n[-1] == '/' else r'(?<![\w.-])' + re.escape(n) + r'(?![\w-]|\.\w)' for n in names) or r'(?!)')
def blanked(x, rx):
    """The same without each text that names such a folder."""
    if isinstance(x, str): return LEFT_TEXT if rx.search(x) else x
    if isinstance(x, list): return [blanked(y, rx) for y in x]
    if not isinstance(x, dict): return x
    if x.get('k') == CALL and rx.search(json.dumps(x, ensure_ascii=False)): x = dict({k: x[k] for k in ('n', 'seq', 't', 'end', 'agent', 'k', 'tool', 'status', 'id', 'ref', 'rref', 'waited') if k in x}, title=LEFT_TITLE, detail='', file=None, out='', shut=LEFT_OUT)
    return {k: blanked(v, rx) for k, v in x.items() if not rx.search(k)}
def keys_cleaned(s):
    """The state of a session as a version before 0.2.0 stored it: two keys in it were made from raw text, and messages that only begin with the same words stood together."""
    asks = [q for x in s.get('heads', {}).values() for q in x]; s['heads'] = {}
    for q in asks: s['heads'].setdefault(head_of(q['text']), []).append(q)
    s['last_note'] = redact(s.get('last_note')); return s

class Fold:
    def __init__(self, agent='', state=None, sink=None):
        self.agent, self.sink = agent, sink or (lambda e: None)
        self.s = keys_cleaned(state) if state else dict(given={}, refused=dict(n=0, of=0), n=0, offset=0, unknown={}, bad=0, first=None, last=None, cwd=None, version=None, branch=None, title=None, named=None, first_ask=None, goal_file=None, goal=None, mode=None,
                               entrypoint=None, model=None, open={}, queued=[], turn=None, turn_ended=None, ended_by=None, last_say=None, last_ask=None, prompt=None, asks=0, orders=1, woken=None, jobs={}, called={},
                               calls=0, failed=0, files={}, tasks={}, todo=None, test=None, background={}, stopped={}, started={}, waits=[], stop=None, heads={}, auto=0)

    # -- reading -----------------------------------------------------------

    def feed_line(self, line):
        """One complete line, bytes. Returns True when it held something."""
        off = self.s['offset']; self.s['offset'] += len(line)
        if line.startswith(SKIP) or not line.strip(): return False
        try: r = record(line)
        except ValueError: self.s['bad'] += 1; return False
        self.ref = [off, len(line)]
        try:
            self.record(r)
            if r.get('type') in ('user', 'assistant'): self.s['strange'] = 0
        except (KeyError, TypeError, AttributeError, ValueError, IndexError, ArithmeticError, RecursionError) as e:   # a changed format must not stop the reader
            key = f"{r.get('type')}:{type(e).__name__}"; self.s['unknown'][key] = self.s['unknown'].get(key, 0) + 1; self.s['strange'] = self.s.get('strange', 0) + 1
        return True

    def emit(self, k, t, **f):
        self.s['n'] += 1
        e = dict(n=self.s['n'], t=t, k=k, agent=self.agent, ref=self.ref, **f)
        self.sink(e); return e

    def record(self, r):
        s, kind = self.s, r.get('type'); self.at = r.get('cwd')
        if left_out(self.at): without(r)
        if r.get('timestamp'):
            t = ms(r['timestamp']); s['first'] = s['first'] or t
            if s.get('relayed') and t > s['first']: s['first'] = t; s['relayed'] = False
            if not self.aside(r, kind): s['last'] = max(s['last'] or t, t)
        else: t = s['last'] or 0
        for key, name in (('cwd', 'cwd'), ('version', 'version'), ('gitBranch', 'branch'), ('entrypoint', 'entrypoint')):
            if r.get(key) and (key != 'cwd' or not s['cwd']): s[name] = r[key]
        if kind == 'ai-title': s['title'] = cut(r.get('aiTitle') or '', 200) or None
        elif kind == 'custom-title': s['named'] = cut(r.get('customTitle') or '', 200) or None
        elif kind == 'assistant': self.assistant(r, t)
        elif kind == 'user': self.user(r, t)
        elif kind == 'system': self.system(r, t)
        elif kind == 'queue-operation': self.queue(r, t)
        elif kind == 'continued-in': s['continued'] = r.get('continuedInSessionId')
        elif kind == 'attachment': self.attachment(r.get('attachment') or {}, t)
        elif kind not in KNOWN and not str(kind).startswith(SKIP_TYPES): s['unknown'][str(kind)] = s['unknown'].get(str(kind), 0) + 1; s['strange'] = s.get('strange', 0) + 1   # strange: how many since the last message that could be read

    def aside(self, r, kind):
        """Is this no work, but something that Claude Code writes for itself, such as when it shortens a conversation that rests? A summary can also carry a time from hours before."""
        if kind == 'system': return r.get('subtype') not in ('turn_duration', 'api_error')
        return bool(r.get('isCompactSummary')) or kind == 'attachment' and (r.get('attachment') or {}).get('type') != 'queued_command'

    # -- the agent ---------------------------------------------------------

    def assistant(self, r, t):
        s, m = self.s, r['message']; content = m.get('content')
        if m.get('model') and not m['model'].startswith('<'): s['model'] = m['model']
        if r.get('isApiErrorMessage'):
            self.emit(ERROR, t, text=cut(text_of(content), 400), error=r.get('error')); s['ended_by'] = 'ERROR'; s['error'] = known(r.get('error'), word) or 'unknown'; return
        if isinstance(content, str): content = [{'type': 'text', 'text': content}]
        if s['turn_ended'] and s.get('ran_at', 0) > s['turn_ended']: s['turn'] = s['ran_at']   # it answers to a command, so a new turn began with that
        s['turn_ended'] = None; s['ended_by'] = None
        for b in content or []:
            if b.get('type') == 'thinking' and len(b.get('thinking') or '') > 20: self.emit(THINK, t, text=cut(b['thinking'].strip(), 700))
            elif b.get('type') == 'text' and b.get('text', '').strip() not in ('', 'No response requested.'):
                e = self.emit(SAY, t, text=cut(b['text'].strip(), 6000)); s['last_say'] = said_(e, b['text'].strip())
            elif b.get('type') == 'tool_use': self.call(b, t)
        if m.get('stop_reason') in ('end_turn', 'stop_sequence') and not s['open']: s['turn_ended'] = t; s['ended_by'] = 'AGENT'

    def call(self, b, t):
        s = self.s; name, i = b.get('name', '?'), b.get('input') or {}
        if name == 'SubagentHandback' and isinstance(i.get('message'), str) and i['message'].strip(): said = self.emit(SAY, t, text=cut(i['message'].strip(), 6000)); s['last_say'] = said_(said, i['message'].strip())   # a subagent hands its result back with this tool, and not in a last message
        title, detail, f = describe(name, i); f = path_in(f); why = shut(name, i, f, self.at or s['cwd']) if isinstance(i, dict) else None
        if why == LEFT_OUT: title, detail, f, i = LEFT_TITLE, '', None, {}
        elif f and redact(f) != f: f = None   # the name itself is a secret
        e = dict(tool=name, title=cut(title, 200), detail=detail, file=f, status=RUNNING, id=b.get('id'), **({'shut': why} if why else {}))
        if name == 'Bash':
            c = i.get('command', '')
            runs = really_run(c)
            if any(TEST.match(x) for x in runs): e['check'] = 'TEST'
            elif any(BUILD.match(x) for x in runs): e['check'] = 'BUILD'
            w = [n for n, rx in WEIGHTY if rx.search(c)]
            if w: e['weighty'] = w
            if len(c) > 1500:   # only the beginning of it is kept: whether it writes, and which files, is decided here on all of it
                from .code import WRITES
                e['writes'] = [cut(f, 300) for f in dict.fromkeys(code_named(c))][:40] if WRITES.search(c) else []
        if name == 'StructuredOutput': s['gave'] = handed_back(i)
        if name == 'AskUserQuestion': e['questions'] = redact_all(questions_in(i.get('questions')))
        if name in ('Edit', 'Write'):
            old, new = (i.get('old_string') or '').split('\n') if i.get('old_string') else [], (i.get('new_string') or i.get('content') or '').split('\n')
            while old and new and old[0] == new[0]: old.pop(0); new.pop(0)
            while old and new and old[-1] == new[-1]: old.pop(); new.pop()
            e['size'] = (len(new), len(old))
        if name == 'ExitPlanMode': e['plan'] = cut(i.get('plan', ''), 6000)
        if name == 'TodoWrite' and i:
            l = i.get('todos') or []; s['todo'] = dict(done=sum(x.get('status') == 'completed' for x in l), total=len(l), now=next((cut(x.get('activeForm') or x.get('content') or '', 300) for x in l if x.get('status') == 'in_progress'), None), t=t)
        if self.at and self.at != s['cwd'] and why != LEFT_OUT: e['cwd'] = self.at   # the folder in which the command runs, when it is not that of the session
        e = self.emit(CALL, t, **e); s['calls'] += 1; s['open'][b.get('id')] = e
        if b.get('name') in ('Agent', 'Task'): s['given'][b.get('id')] = e.get('detail') or ''; s['jobs'][b.get('id')] = e['title']   # some helper files do not hold the request themselves

    def command(self, text, t):
        """A command of Claude Code, or what it printed. It is no message: nothing that is counted or noted from the words of the owner changes. True when the text was one of them."""
        s = self.s; m = re.match(r'\s*<(command-name|command-message|bash-input|local-command-stdout|local-command-stderr|bash-stdout|local-command-caveat)>', text)
        if not m: return False
        if m[1] in ('command-name', 'command-message') and tag('command-name', text): s['ran'] = self.emit(COMMAND, t, text=cut(f"{tag('command-name', text)} {tag('command-args', text)}".strip(), 2000))
        elif m[1] == 'bash-input': s['ran'] = self.emit(COMMAND, t, text=cut('! ' + tag('bash-input', text), 2000))
        elif s.get('ran') and 'caveat' not in m[1]:
            out = '\n'.join(filter(None, (TERMINAL.sub('', tag(k, text)).strip('\n') for k in ('local-command-stdout', 'local-command-stderr', 'bash-stdout', 'bash-stderr'))))
            if out: s['ran'] = dict(s['ran'], out=cut(out, 4000)); self.sink(s['ran'])
        return True

    # -- what comes back ---------------------------------------------------

    def user(self, r, t):
        s, c = self.s, r['message'].get('content'); origin = (r.get('origin') or {}).get('kind')
        if r.get('permissionMode'): s['mode'] = r['permissionMode']
        results = [b for b in c if isinstance(b, dict) and b.get('type') == 'tool_result'] if isinstance(c, list) else []
        for b in results: self.result(b, r, t)
        if results: return
        text = text_of(c).strip()
        if not text: return
        if r.get('isCompactSummary'): self.emit(COMPACT, t, text=cut(text, 3000)); return
        if text.startswith('[Request interrupted'):
            for e in s['open'].values(): e.update(status=STOPPED, end=t); self.sink(e)
            s['open'] = {}; s['turn_ended'] = t; s['ended_by'] = 'PARENT' if self.agent else 'OWNER'; s['stop'] = t
            if not self.agent: self.emit(STOP, t)   # in a helper's file the same words mean that its parent stopped it
            return
        if not self.agent and self.command(text, t):
            if text.startswith('<command-message>') or origin == 'human' and not r.get('isMeta'): self.begin_turn(t)   # a command that is a prompt, such as one of a skill: Claude works on it
            else: s['ran_at'] = t   # Claude may say something about it, or not: see assistant()
            return
        if self.agent and s['prompt'] is None and (m := HARNESS.match(text)):   # first the request of the owner, for all helpers the same, then what this one has to do
            self.begin_turn(t); s['relayed'] = True   # these words carry the time at which the whole workflow began. The helper began with its first own record
            if m[1] == 'user request': return
            text = order_of(text)
        if self.agent and origin == 'coordinator':   # a subagent gets another order. When it had finished, its work begins anew
            if s['turn_ended']: s['orders'] += 1; s['woken'] = t
            self.begin_turn(t); return
        if r.get('isMeta') and (r.get('wakeupSource') or r.get('promptSource') == 'system') and self.take_back(text, via='AUTO'): s['auto'] += 1   # a timer of the session wrote it, and not the owner
        if self.agent and s['prompt'] is None and not r.get('isMeta'): s['prompt'] = cut(text, 6000); self.begin_turn(t); return
        if origin == 'task-notification' or text.startswith('<task-notification>'):
            for part in text.split('</task-notification>'): self.note(part, t)   # one record can hold several
            if not r.get('queueTranscriptOnly'): self.begin_turn(t)
        elif origin == 'peer': self.peer(text, t); self.begin_turn(t)
        elif origin == 'human' and not r.get('isMeta'): self.ask(text, t, 'QUEUED' if r.get('promptSource') == 'queued' else 'TYPED'); self.begin_turn(t)
        elif origin is None and not r.get('isMeta') and (not text.startswith('<') or text.startswith('<pasted_content')) and isinstance(c, str):
            # `claude -p` and older versions have no origin
            self.ask(text, t, 'PROGRAM' if (r.get('entrypoint') or '').startswith('sdk') else 'TYPED'); self.begin_turn(t)

    def begin_turn(self, t):
        self.s['turn'] = t; self.s['turn_ended'] = None; self.s['ended_by'] = None; self.s['refused'] = dict(n=0, of=0)

    def ask(self, text, t, via):
        s = self.s; text = re.sub(r'</?pasted_content[^>]*>', '', text).strip()
        text = CARRIED.sub('', text)
        if text.startswith('<command-name>') or text.startswith('<local-command') or not text: return
        for q in s['queued']:
            if q['text'] == cut(text, 6000): s['queued'].remove(q); return   # already told when it was queued
        head = head_of(text); same = s['heads'].setdefault(head, []) if len(text) >= 30 and text != LEFT_TEXT and not self.agent else []
        if len(same) >= 2: via = 'AUTO'   # the same words for the third time: a script types them, not the owner
        e = self.emit(ASK, t, text=cut(text, 6000), via=via)
        if via == 'AUTO':
            for old in same:
                if old.pop('fresh', None): self.sink(dict(old, via='AUTO')); s['asks'] -= 1; s['auto'] += 1
            s['auto'] += 1
            if head_of((s['last_ask'] or {}).get('text', '')) == head: s['last_ask'] = s.get('ask_before')
            return e
        same.append(dict(e, fresh=True)); s['heads'] = dict(list(s['heads'].items())[-60:])
        if head_of((s['last_ask'] or {}).get('text', '')) != head: s['ask_before'] = s['last_ask']
        s['asks'] += 1; s['last_ask'] = dict(t=t, n=e['n'], text=e['text']); s['first_ask'] = s['first_ask'] or dict(s['last_ask'], text=e['text'][:1500])
        if s['asks'] == 1 and not self.agent: s['goal_file'] = points_to(text)   # "Read BRIEF.md and do it": the goal stands in that file
        return e

    def peer(self, text, t):
        s = self.s; text = re.sub(r'^Another Claude session sent a message:\s*', '', text).split('\n\nThis came from another Claude session')[0]
        if not self.take_back(text, k=PEER): self.emit(PEER, t, text=cut(text, 3000))

    def take_back(self, text, **as_):
        """Words that waited in the queue were first taken for those of the owner. The record that follows says whose they are."""
        s = self.s; q = next((q for q in s['queued'] if q['text'] == cut(text, 6000)), None)
        if not q: return False
        s['queued'].remove(q); s['asks'] -= q['via'] != 'AUTO'; q.update(as_); self.sink(q); same = s['heads'].get(head_of(q['text']), []); same[:] = [x for x in same if x['n'] != q['n']]
        if (s['last_ask'] or {}).get('n') == q['n']: s['last_ask'] = s.get('ask_before')
        if (s['first_ask'] or {}).get('n') == q['n']: s['first_ask'] = None
        return True

    def queue(self, r, t):
        text = r.get('content')
        if r.get('operation') == 'enqueue' and isinstance(text, str) and text.strip() and (not text.lstrip().startswith(('<', '/')) or text.lstrip().startswith('<pasted_content')):
            e = self.ask(text.strip(), t, 'QUEUED')
            if e: self.s['queued'] = (self.s['queued'] + [e])[-20:]

    def attachment(self, a, t):
        if a.get('type') != 'queued_command': return
        text = text_of(a.get('prompt')).strip(); kind = (a.get('origin') or {}).get('kind')
        if text.startswith('<task-notification>') or a.get('commandMode') == 'task-notification': self.note(text, t)
        elif kind == 'peer': self.peer(text, t)
        elif text and not a.get('isMeta') and (not text.startswith('<') or text.startswith('<pasted_content')): self.ask(text, t, 'QUEUED')

    def note(self, text, t):
        s = self.s; tid = tag('task-id', text); status = tag('status', text).lower(); summary = tag('summary', text)
        if not tid: return
        m = re.search(r'exit code (\d+)', summary)
        waiting = 'waiting on its own background work' in summary or 'background work of its own still running' in text
        call = tag('tool-use-id', text); key = redact(f'{tid}:{status}:{call}:{summary[:80]}')   # after another order the same words come again, and only the call is another one
        if s.get('last_note') == key: return
        s['last_note'] = key
        if call in s['jobs']: s['called'][tid] = call   # after a second order the notice names the call that sent it, and that one has no name
        s['background'].pop(tid, None)
        self.emit(NOTE, t, task=tid, status='WAITING' if waiting else {'completed': 'FINISHED', 'failed': 'FAILED', 'killed': 'STOPPED', 'stopped': 'STOPPED'}.get(status, status.upper() or 'UPDATE'),
                  title=cut(summary, 240), text=cut(tag('result', text), 6000), exit=int(m.group(1)) if m else None)

    def result(self, b, r, t):
        s = self.s; e = s['open'].pop(b.get('tool_use_id'), None)
        if e is None: return
        u = r.get('toolUseResult'); out = text_of(b.get('content')); err = bool(b.get('is_error')); d = u if isinstance(u, dict) else {}
        if not e.get('shut') and names_left(out, e.get('cwd') or s['cwd']): e['shut'] = LEFT_OUT   # a search over everything found something there too
        if e.get('shut') == LEFT_OUT: out = ''; d = {k: d[k] for k in ('interrupted', 'backgroundTaskId', 'agentId', 'runId', 'taskId', 'status') if k in d}
        elif e.get('shut'): out = MARK if out else ''; d.pop('file', None)
        e.update(end=t, status=FAILED if err else OK, out=ends(out.strip(), 900, reads_env(e['detail'] + ' ' + (e['file'] or ''))), rref=self.ref)
        m = re.match(r'(?:Error: )?Exit code (\d+)', out)
        if m: e['exit'] = int(m.group(1))
        if r.get('toolDenialKind'):
            source = (r.get('permissionDecision') or {}).get('source')
            by_owner = source == 'user_reject' if source else r['toolDenialKind'] == 'user-rejected' and out.startswith("The user doesn't want")
            e['status'] = STOPPED if r.get('toolCallEnded') or r['toolDenialKind'] in ('interrupted', 'cancelled') else REJECTED if by_owner else BLOCKED
        elif d.get('interrupted'): e['status'] = STOPPED
        q = s['refused']; q['of'] += 1
        if e['status'] == BLOCKED: q.update(n=q['n'] + 1, title=e['title'], t=t, at=q['of'])
        if str((r.get('permissionDecision') or {}).get('source', '')).startswith('user') or e['tool'] == 'AskUserQuestion':
            e['waited'] = t - e['t']; s['waits'] = (s['waits'] + [dict(t=e['t'], end=t, n=e['n'])])[-50:]
        name = e['tool']
        if s['goal_file'] and not s['goal'] and not err and len(out) > 40 and s['goal_file'].rsplit('/', 1)[-1] in ((e['file'] or '') if name == 'Read' else e['detail'] if name == 'Bash' else ''):
            text = (d.get('file') or {}).get('content') if isinstance(d.get('file'), dict) else None
            s['goal'] = dict(file=s['goal_file'], text=cut((text or re.sub(r'^\s*\d+[\t→]', '', out, flags=re.M)).strip(), 5000))
        if d.get('backgroundTaskId'):
            e['status'] = BACKGROUND; e['task'] = d['backgroundTaskId']; s['background'][d['backgroundTaskId']] = dict(t=e['t'], title=e['title'], n=e['n'], detail=cut(e['detail'], 300))
        if d.get('agentId') or d.get('runId'):
            e['started'] = d.get('agentId') or d['runId']; s['started'][e['started']] = dict(t=e['t'], title=e['title'], n=e['n'], task=d.get('taskId'), kind='WORKFLOW' if d.get('runId') else 'AGENT')
            if d.get('status') == 'async_launched': e['status'] = BACKGROUND
            else: e['text'] = cut(out, 6000)
        if name in ('Edit', 'MultiEdit', 'Write', 'NotebookEdit') and not err and e['file']:
            f = d.get('filePath') or e['file']; add, rem = patch_counts(d.get('structuredPatch'))
            created = name == 'Write' and d.get('type') == 'create'
            if not d.get('structuredPatch') and not created: add, rem = e.pop('size', (0, 0))   # helpers of a workflow have no patch
            if created: add = (d.get('content') or '').count('\n') or 1
            x = s['files'].setdefault(f, dict(add=0, rem=0, edits=0, first=e['t'], created=created)); x['add'] += add; x['rem'] += rem; x['edits'] += 1; x['last'] = t
            e.update(add=add, rem=rem, created=created, file=f)
        if name in ('TaskStop', 'KillShell') and not err:
            tid = d.get('task_id') or d.get('shell_id'); s['stopped'][str(tid)] = t; s['background'].pop(tid, None)
        if name in ('StructuredOutput', 'SubagentHandback') and not err: s['turn_ended'] = t; s['ended_by'] = 'AGENT'   # a helper ends with this, not with a last message. When it does more after it, that begins its turn again
        if name == 'AskUserQuestion': e['answers'] = redact_all(d.get('answers'))
        if name == 'TaskCreate' and not err:
            m = re.search(r'#?(\d+)', out); tk = (d.get('task') or {}).get('id') or (m and m.group(1)); s['tasks'][str(tk)] = 'pending'
        if name == 'TaskUpdate' and not err:
            m = re.search(r'#?(\d+)', out); tk = str(d.get('taskId') or (m and m.group(1))); st = (d.get('statusChange') or {}).get('to') or d.get('status')
            if st == 'deleted': s['tasks'].pop(tk, None)
            elif st: s['tasks'][tk] = st
        if e.get('check'):
            e['counts'] = {k: int(n) for n, k in COUNTS.findall(out[-3000:])}
            if e['status'] == OK and any(e['counts'].get(k) for k in ('failed', 'error', 'errors', 'failures')) or e['status'] == OK and SAYS_FAILED.search(out[-3000:]): e['status'] = FAILED   # a pipe such as "| tail" hides the exit code
            if e['check'] == 'TEST' and e['status'] in (OK, FAILED): s['test'] = dict(t=t, n=e['n'], ok=e['status'] == OK, counts=e['counts'], title=e['title'])
        if e['status'] == FAILED: s['failed'] += 1
        self.sink(e)

    def system(self, r, t):
        s, sub = self.s, r.get('subtype')
        if sub == 'turn_duration':
            s['turn_ended'] = t; s['ended_by'] = s['ended_by'] or 'AGENT'
            self.emit(TURN_END, t, ms=r.get('durationMs'), agents=r.get('pendingBackgroundAgentCount') or 0, workflows=r.get('pendingWorkflowCount') or 0)
        elif sub == 'local_command' and not self.agent: self.command(str(r.get('content') or ''), t)
        elif sub == 'away_summary': self.emit(RECAP, t, text=cut(r.get('content', ''), 1500))
        elif sub == 'api_error': self.emit(ERROR, t, text=cut(str((r.get('error') or {}).get('message') or r.get('content') or 'Claude could not be reached'), 400), retry=r.get('retryAttempt'))
