"""Does the page say about your own finished work what the agents said themselves?   python3 tools/replay.py [how many, 8]

The tests use invented sessions and no model, so they cannot find a page that is wrong about real work. This takes some moments at
which an agent of yours had just finished, after short and long last messages. It reads each session as it was then, writes its notes
anew, puts them on a page, and asks the small model once more where the page and the last message disagree. A disagreement is a place
to look at, and not always a fault.
It needs the small model to be switched on, and makes four calls for each moment. It changes nothing in Agentview and leaves no file.
What it prints comes from your own sessions, so it never belongs into a report or a commit.
"""
import glob, json, os, re, sqlite3, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import deep, projects, state as S, thinker
from agentview.app import App
from agentview.mind import Model, ModelError, _obj, _s, flat, holds, whole
from agentview.private import left_out, state_name
from agentview.sources import Home, process_start
from agentview.store import Store
from agentview.times import at as clock

AT_ONCE, EACH, REQUESTS, BIG = 6, 4, 20, 30_000_000   # at most four moments of one session, all within its first requests: a long story costs a minute and shows nothing more
SHORTENED = re.compile(r'[^.;"]*\b(?:cut off|cut short|truncated|not (?:seen|visible|shown) in the records|left out a part)\b[^.;"]*', re.I)
TIMES = re.compile(r'(?m)^(\s+step ".*", [A-Z]+), \d+ subagents, (?:[^:\n]*:\d\d [AP]M[^:\n]*)*: ')   # counted by the program, and rounded differently by an agent
JUDGE = 'You compare a page with the last message of a finished session. The page was written by a program, for the person who gave the work. Be strict about facts and generous about words. An empty list is a good list.'
WRONG = _obj(['wrong'], wrong={'type': 'array', 'description': 'every statement of the page that the last message contradicts. Either the page says or shows that something is unfinished, unchecked, missing, still running or comes next, and the message says that it is done or gives its result. Or the page says that something is done, and the message says that it is not. Not: what the page leaves out, a shorter or careful wording such as "it says", what the page knows from earlier work, or an offer or a wish for later',
    'items': _obj(['page', 'message', 'why'], page=_s('the words of the page, copied exactly'), message=_s('the words of the last message that contradict them, copied exactly'), why=_s('under 20 words'))})

def moments(many):
    """[(file of the session, when it had finished, letters of its last message)], from short to long, out of the records that Agentview keeps. None: the small model is off."""
    try:
        db = sqlite3.connect(f'file:{state_name()}/agentview.db?mode=ro', uri=True)
        if (db.execute("select v from kv where k='small model'").fetchone() or [''])[0] != '"on"': return None
        rows = db.execute("select sid, t, k, length(body) from event where agent='' and k in ('ASK', 'SAY', 'CALL', 'TURN_END') order by sid, n")
    except sqlite3.Error: return None
    root = Home(store=Store()).root; files = {os.path.basename(f)[:-6]: f for f in glob.glob(glob.escape(root) + '/projects/*/*.jsonl') if os.path.getsize(f) < BIG}; out, sid, asks, last = {}, None, 0, None
    for s, t, k, n in rows:
        if s != sid: sid, asks, last = s, 0, None
        asks += k == 'ASK'
        if k == 'TURN_END' and last and last[0] == 'SAY' and asks <= REQUESTS and s in files: out.setdefault(s, []).append((files[s], t, last[1]))   # a short and a long one of each session, and some between
        last = (k, n)
    even = lambda l, n: [l[i * (len(l) - 1) // max(1, n - 1)] for i in range(n)] if len(l) > n else l; size = lambda x: x[2]
    return even(sorted((x for xs in out.values() for x in even(sorted(xs, key=size), EACH)), key=size), many)

def stamp(t): return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t / 1000)) + f'.{t % 1000:03d}Z'
def then(file, t, tmp):
    """The program, with this one session as it was at that moment: open, and at rest. None: its folder is left out."""
    sid = os.path.basename(file)[:-6]; d = f'{tmp}/projects/{os.path.basename(os.path.dirname(file))}'; os.makedirs(d); os.makedirs(tmp + '/sessions'); os.symlink(file, f'{d}/{sid}.jsonl')
    if os.path.isdir(file[:-6]): os.symlink(file[:-6], f'{d}/{sid}')
    json.dump(dict(pid=os.getpid(), procStart=process_start(os.getpid()), sessionId=sid, cwd='/', kind='interactive', entrypoint='cli', status='idle', statusUpdatedAt=t, startedAt=t), open(tmp + '/sessions/1.json', 'w'))
    store = Store(); store.set('small model', 'on'); app = App(Home(tmp, store=store, until=stamp(t + 50)), store, '', opener=False); app.tick()
    while app.home.unread: app.tick()
    w = app.find(sid); return None if left_out(w['folder']) else (app, w)

def replay(model, file, t):
    """What the page would have said then, and what is wrong with it."""
    with tempfile.TemporaryDirectory(prefix='agentview-replay-') as tmp:
        if not (got := then(file, t, tmp)) or not got[1]['last_say']: return None
        app, w = got; now = app.home.now(); th = thinker.Thinker(app.store, model); th.works = [w]; key = w['project']['key']; kinds = ['BOARD'] + ['NEED'] * bool(th.need_key(w))
        with ThreadPoolExecutor(2) as ex: list(ex.map(lambda k: th.think(k, w, now), kinds))
        if not th.trouble: th.tasks(key, [w], [w['asks'], [w['id']], now, 0, 0], now)
        if th.trouble or not app.store.note(key, 'TASKS'): raise ModelError((th.trouble or {}).get('why') or 'no note was made')
        page = TIMES.sub(r'\1: ', deep.page_now([app.project(dict(pid=projects.short_id(key)))])); said = whole(w['last_say'])
    found = [dict(page=m[0].strip(), message='', why='it speaks of a gap that only the notes have') for m in SHORTENED.finditer(page) if not SHORTENED.search(said)]   # a session can speak about such a thing itself
    for x in model(JUDGE, f'THE LAST MESSAGE OF THE SESSION, which is finished:\n{said}\n\nWHAT THE PAGE SAYS:\n{page}\n\nWhere does the message contradict the page?', WRONG)['wrong']:
        if holds(page, x['page']) and holds(said, x['message']): found.append(x)   # words that stand nowhere are an invention of the judge
    return found

def main():
    l = moments(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
    if not l: print('The small model is off, or Agentview never ran here. Nothing was sent.' if l is None else 'There is no finished session here.'); return 2
    projects.unsorted = lambda *a: ([], {})   # to which task an older change belongs does not matter here, and costs more calls
    model = Model(parallel=AT_ONCE); model.state = S.ON; bad = failed = 0
    try:
        with ThreadPoolExecutor(AT_ONCE) as ex:
            jobs = {ex.submit(replay, model, f, t): (f, t, n) for f, t, n in l}
            for j in as_completed(jobs):
                f, t, n = jobs[j]; found, why = [], ''
                try: found = j.result()
                except ModelError as e: failed += 1; why = str(e)
                bad += bool(found); print(f"{'no answer' if why else 'left out ' if found is None else 'DISAGREES' if found else 'ok       '} {os.path.basename(f)[:8]} {clock(t)}, about {n} letters {why}", flush=True)
                for x in found or []: print(f"    page:    {x['page'][:300]}\n    message: {x['message'][:300]}\n    why:     {x['why']}", flush=True)
    finally: os.path.isdir(model.dir) and os.rmdir(model.dir)
    print(f'{len(l)} moments, {bad} where the page disagrees, {failed} without an answer'); return 1 if bad or failed else 0
if __name__ == '__main__': sys.exit(main())
