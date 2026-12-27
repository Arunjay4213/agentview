"""How often the owner still asks an agent where things stand, per 100 of the owner's own messages. A plain rule counts it. Nothing leaves this computer.

Checked with messages that were labelled by reading and that the rule was not written with. It is right more often than it is complete.
So the number itself is too low. Two times that are counted the same way can still be compared.
"""
import glob
import os
import re
from collections import Counter

from .records import ASK, Fold
from .private import left_out

DAYS = 28

WORK = r"(?:every ?thing|every ?thign|all|it|that|this|they|things?|stuff|the [\w' -]{2,30}|you|we|u)"
RULE = re.compile(rf"""
  ^\W*(?:(?:ok(?:ay)?|so|wait|alright|hey|good|and|yo|pls|please|any|quick|cool|nice|great)\W+)*(?:
      (?:up\w?dates?|status|progress|recap|summary|eta|time\ estimate|all\ done|done|finished|ready)\s*(?:on\ [\w' -]{{2,30}}|now|pls|please|report|so\ far)?\W*\??$
    | (?:is|are|did|r)\ {WORK}\ (?:all\ |everything\ )?(?:done|finished|complete|completed|running|ready|stuck|working|going|finish)\b.{{0,40}}$
    | (?:hows?|how's|how\ is|how\ are)\ (?:it|things|we|everything|that|the\ [\w' -]{{2,30}})\ (?:going|doing|looking|coming)\b
    | (?:check|update\ me)\ (?:on|update)\b )
  | \b(?: recap | catch\ me\ up | where\ (?:are|were)\ we\b | where\ (?:do\ )?(?:things|we)\ stand | status\ (?:update|report|of)
    | (?:give|tell|send)\ me\ (?:an?\ |the\ )?(?:quick\ |short\ )?(?:up\w?date|status|summary|progress)
    | summari[sz]e\ (?:the\ |your\ |our\ |all\ |everything|what|where|this\ session|progress)
    | what(?:'?s|\ is|\ are|\ (?:work|things?|tasks?)\ (?:is|are|do\ we\ have))\ (?:the\ |we\ |still\ |currently\ |all\ |remaining\ |open\ )*(?:left|next|running|remaining|open|status|progress|update|going\ on|happening|next\ steps?|pending)
    | what\ (?:did|have)\ (?:you|we)\ (?:do|done|did|find|found|finish\w*|get)\b | what\ (?:happened|else\ (?:can|is|do)|are\ (?:you|they|each\ of\ them)\ doing|were\ we\ doing)
    | how\ (?:much\ longer|long\ (?:till|until|left|will|more)) | (?:since|haven'?t\ read)\ .{{0,30}}my\ last\ (?:message|check) | (?:remaining|open)\ (?:tasks|items|work|things) | any\ (?:progress|news|updates?)
    )\b""", re.I | re.X | re.S)
LONG = 300   # a long message gives work and mentions the state on the way
TYPED = ('TYPED', 'QUEUED')

def asks(text): return len(text) <= LONG and bool(RULE.search(' '.join(text.split())))

def messages(root, a, b):
    """[(session, time, text)] of what the owner typed from a to b. Read from the session files, because the page keeps only the recent sessions."""
    out = []
    for path in glob.glob(os.path.join(glob.escape(root), 'projects', '*', '*.jsonl')):
        got = {}
        try:
            if os.path.getmtime(path) * 1000 < a: continue
            fold = Fold('', None, lambda e: got.__setitem__(e['n'], dict(e)))
            with open(path, 'rb') as f:
                for line in f:
                    if b'"user"' in line and b'"tool_result"' not in line: fold.feed_line(line)
        except OSError: continue
        if not left_out(fold.s['cwd']): out += [(path, e['t'], e['text']) for e in got.values() if e['k'] == ASK and e['via'] in TYPED and a <= e['t'] < b]
    return out

def count(rows, a, b):
    """rows: [(session, time, text)]. The messages from a to b, and the same without the three sessions that asked most, because one busy session can change the whole number."""
    here = [(sid, asks(text)) for sid, t, text in rows if a <= t < b]; top = {i for i, _ in Counter(sid for sid, yes in here if yes).most_common(3)}
    rate = lambda l: dict(messages=len(l), asked=sum(yes for _, yes in l), rate=round(100 * sum(yes for _, yes in l) / len(l), 1) if l else None)
    return dict(all=rate(here), calm=rate([x for x in here if x[0] not in top]))
