"""The pictures that agents of a task opened: which one shows the product, and the bytes of one of them.

Claude Code keeps every picture that an agent opened inside of the record of that step, also when the file was overwritten or deleted later.
A session holds up to thousands of them, and most are checks of details. So a picture is shown only when plain rules say that it shows
the result of this task. When they do not, none is shown: a wrong picture is worse than none. No picture ever goes to a model.
"""
import base64
import os
import re
import shlex
import struct

from . import records as R
from .things import FILE_MAX, holds_picture

SHOWN, UNSURE, ELSEWHERE, NONE = 'SHOWN', 'UNSURE', 'ELSEWHERE', 'NONE'   # one is shown; there are some, and none surely shows the result; they lie on another computer; nobody opened one
BEFORE, EARLY, LATEST = 'BEFORE', 'EARLY', 'LATEST'
KINDS = ((b'\x89PNG\r\n\x1a\n', 'image/png'), (b'\xff\xd8\xff', 'image/jpeg'), (b'GIF87a', 'image/gif'), (b'GIF89a', 'image/gif'))
SCRATCH = re.compile(r'^(?:/private)?(?:/var)?/tmp/|/scratch[^/]*/|/\.claude/projects/')
TAKES = re.compile(r'--screenshot|\bscreenshot\(|playwright|puppeteer|--headless', re.I)   # a command that takes a picture of a page
MOCKUP = re.compile(r'(?:^|[/_.-])(?:mock-?ups?|mocks?|designs?|target|reference|expected|wireframes?|figma)(?:[/_.-]|$)', re.I)   # a picture of what it should become
READS = set('cd ls cat rg grep head tail wc pwd date which stat jq du df ps cut tr echo printf test [ true sleep'.split()); GIT = set('status log diff show blame grep rev-parse ls-files'.split())
QUIET = set('Read Grep Glob LS WebSearch WebFetch ToolSearch AskUserQuestion TodoWrite TaskCreate TaskUpdate TaskGet TaskList TaskOutput BashOutput SendMessage Task Agent Edit MultiEdit Write NotebookEdit'.split())   # the last four name their file, and what a subagent does has its own records
def only_reads(command):
    """Surely nothing but looking, or taking a picture. What is not known may change a file, also a command of which the records keep only a part."""
    if any(x in command for x in ('\u2026', '`', '$(', '<(', '>(', '<<', '\\')) or re.search(r'(?:^|\s)#', command): return False   # behind a # a quote has no meaning
    try: s = shlex.shlex(command.replace('\n', ' ; '), posix=True, punctuation_chars=';&|<>'); s.commenters = ''; ws = list(s)
    except ValueError: return False   # a quote that does not end
    parts = [[]]; ws = iter(ws)
    for w in ws:
        if set(w) <= set(';&|'): parts.append([])
        elif set(w) <= set('<>&'):
            if '>' not in w: continue
            to = next(ws, '')
            if not (w == '>&' and to.isdigit() or w in ('>', '>>') and (to == '/dev/null' or to.startswith('/tmp/') and '..' not in to)): return False
        else: parts[-1].append(w)
    def fine(p):
        if p[0] == 'git':
            p = p[3:] if p[1:2] == ['-C'] else p[1:]; return bool(p) and p[0] in GIT and not any(w.startswith(('--output', '--ext-diff', '--textconv', '-O', '--open')) for w in p)
        if re.search(r'chrom', os.path.basename(p[0])): return '--headless' in ' '.join(p) and '--screenshot' in ' '.join(p)
        return p[0] in READS and not (p[0] == 'rg' and any(w.startswith('--pre') for w in p))
    return all(fine(p) for p in parts if p)
def may_change(e):
    """Did this step perhaps change a file without naming it?"""
    return not only_reads(e['detail']) if e.get('tool') == 'Bash' else e.get('tool') not in QUIET
DATA = re.compile(rb'"data":\s*"([A-Za-z0-9+/=]{40,})')
FEW, LATER, ROW_MS = 30, 10, 60_000   # up to FEW pictures, a task did not test details with them. At most one in LATER of the pictures may come after the one that is shown. Pictures of one row are opened less than a minute after each other

def kind(b): return next((k for head, k in KINDS if b.startswith(head)), 'image/webp' if b[:4] == b'RIFF' and b[8:12] == b'WEBP' else None)
def sizes(w, h): return (w, h) if w and h else None
def size(b):
    """(width, height) from the first bytes of a picture. None when they do not tell."""
    if b.startswith(KINDS[0][0]) and len(b) >= 24: return sizes(*struct.unpack('>II', b[16:24]))
    if b.startswith(KINDS[1][0]):
        i = 2
        while i + 9 <= len(b) and b[i] == 0xff:
            if b[i + 1] in (0xc0, 0xc1, 0xc2): return sizes(*struct.unpack('>HH', b[i + 5:i + 9])[::-1])
            i += 2 + struct.unpack('>H', b[i + 2:i + 4])[0]
    return None
def window(wh): return bool(wh) and wh[0] >= 1000 and 1.15 < wh[0] / wh[1] < 2.2   # a whole window on a computer, and not a phone, a piece of the page or the page in its full length

def file_of(home, sid, agent):
    w = home.works.get(sid); a = w.agents.get(agent) if w and agent else None; return None if not w or agent and not a else a['tail'].path if a else w.path
def size_of(home, sid, e):
    """The size of one picture, from the beginning of its record."""
    try:
        for n in (4096, 200_000):   # a photo tells its size later than a screenshot
            with open(file_of(home, sid, e['agent']) or '', 'rb') as f: f.seek(e['ref'][0]); m = DATA.search(f.read(min(n, e['ref'][1])))
            if m and (wh := size(base64.b64decode(m[1][:len(m[1]) // 4 * 4]))): return wh
    except (OSError, ValueError, struct.error): pass   # the file of the session is gone, or this is no whole picture
    return None
def picture(home, store, sid, n, agent=''):
    """(bytes, kind) of the picture that this record holds. None when it holds none. The kind comes from the bytes and not from what the record says."""
    e = store.event(sid, agent, n); path = file_of(home, sid, agent)
    if not e or not path or not holds_picture(e) or e['rref'][1] > FILE_MAX: return None
    try:
        with open(path, 'rb') as f: f.seek(e['rref'][0]); c = R.record(f.read(e['rref'][1]))['message']['content']
    except (OSError, ValueError, KeyError): return None   # the file of the session is gone
    for b in c:
        for x in b['content'] if isinstance(b, dict) and b.get('tool_use_id') == e['id'] and isinstance(b.get('content'), list) else ():
            if isinstance(x, dict) and x.get('type') == 'image' and (x.get('source') or {}).get('type') == 'base64': body = base64.b64decode(x['source']['data']); return (body, k) if (k := kind(body)) else None
    return None

def belongs(words, said, task, who):
    """Does a picture that is kept with the project belong to this task? words: of its folder and of the subagent `who`. said: the words of each task."""
    n = len(words & said[task]); return n >= max((len(words & y) for i, y in said.items() if i != task), default=0) and (n > 0 or not who)

def order(path): return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', '0' + os.path.basename(path).lower())]   # 2-task before 10-team
def choose(pics, fits, made, began=-1, edited=lambda a, b: False):
    """The file that shows the result of a task as a person sees it, or None. pics: [dict(file, t, size)], the first one first. fits: do its folder and its agent belong to this task? made: did a command take it from a page of this task? Both are asked only when it matters. began: when the first file of the task was written. edited: was a file of the task changed between these two times?
    An agent that keeps a picture of the whole window with the project wants to show it. Of the row that it looked at last, the first view counts, or one that also has an early version. Pictures in a folder for trying things out are mostly checks of details: the last one counts only when there are few."""
    full = [p for p in pics if window(p['size']) and not MOCKUP.search(p.get('inside') or p['file'])]; kept = [p for p in full if not SCRATCH.search(p['file']) and p['t'] > began and fits(p)]
    if kept and sum(p['t'] > kept[-1]['t'] for p in full) * LATER <= len(full):   # otherwise the work went on for long after it
        row = [kept[-1]]
        for p in reversed(kept[:-1]):
            if row[-1]['t'] - p['t'] > ROW_MS or edited(p['t'], row[-1]['t']) or os.path.dirname(p['file']) != os.path.dirname(row[0]['file']): break
            row.append(p)
        files = {p['file'] for p in row}; twice = {f for f in files if sum(p['file'] == f for p in full) > 1}; return min(twice or files, key=order)
    return full[-1]['file'] if full and len(pics) <= FEW and made(full[-1]) else None
