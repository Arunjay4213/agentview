#!/usr/bin/env python3
"""The code of a session that works in other folders than its own: a repository beside it, and working folders that were removed after the merge. A real repository with invented records."""
import json, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview import code as C, codeview
from agentview.store import Store
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
os.makedirs(os.path.expanduser('~/.cache'), exist_ok=True)
top = os.path.realpath(tempfile.mkdtemp(prefix='agentview-places-', dir=os.path.expanduser('~/.cache')))   # not in /tmp: a folder there is a scratch folder
try:
    lead, repo, wt = top + '/agents/shop', top + '/shop', top + '/wt'; [os.makedirs(d) for d in (lead, repo + '/src', wt)]; clock = [time.time() - 5000]
    def git(d, *a): return subprocess.run(['git', '-C', d, '-c', 'user.name=A', '-c', 'user.email=a@b.c', *a], check=True, capture_output=True, text=True, env=dict(os.environ, GIT_COMMITTER_DATE=f'{int(clock[0])} +0000', GIT_AUTHOR_DATE=f'{int(clock[0])} +0000')).stdout
    one = 'def open_shop():\n    unlock_the_door()\n    greet()\n'; two = one + '\ndef sell(bread):\n    take_money(bread.price)\n    return bread\n'; three = two + '\ndef close_shop():\n    count_the_money()\n    lock_the_door()\n'
    put = lambda p, t: (os.makedirs(os.path.dirname(p), exist_ok=True), open(p, 'w').write(t))
    git(repo, 'init', '-q', '-b', 'main'); put(repo + '/src/shop.py', one); put(repo + '/private.py', 'nobody = "opened me"\n'); git(repo, 'add', '-A'); git(repo, 'commit', '-qm', 'first'); events, sid = [], '11111111-2222-3333-4444-555555555555'
    store = Store(top + '/a.db'); n = [0]
    def call(agent, tool, detail='', file=None, first=None, content=None, old=None, new=None):
        clock[0] += 60; n[0] += 1; raws[n[0]] = dict(toolUseResult=dict(filePath=file, originalFile=first, oldString=old, newString=new, content=content)) if file else dict(command=detail)
        store.put(sid, dict(k='CALL', n=n[0], agent=agent, t=int(clock[0] * 1000), end=int(clock[0] * 1000) + 500, status='OK', tool=tool, detail=detail, file=file, title=tool, ref=n[0], rref=n[0], cwd=None))
    raws = {}
    call('', 'Bash', f'cd {repo} && for n in sell close draft; do git worktree add -q {wt}/$n -b work/$n main; done'); [git(repo, 'worktree', 'add', '-q', f'{wt}/{x}', '-b', f'work/{x}', 'main') for x in ('sell', 'close', 'draft')]
    f = f'{wt}/sell/src/shop.py'; put(f, two); call('a1', 'Edit', file=f, first=one, old='    greet()\n', new='    greet()\n' + two[len(one):]); clock[0] += 5; git(wt + '/sell', 'commit', '-qam', 'sell'); call('a1', 'Bash', f'cd {wt}/sell && git commit -qam sell'); git(repo, 'merge', '-q', '--ff-only', 'work/sell')
    git(wt + '/close', 'merge', '-q', '--ff-only', 'work/sell'); f = f'{wt}/close/src/shop.py'; put(f, three); call('a2', 'Bash', f"cd {wt}/close && cat >> src/shop.py <<'E'\n{three[len(two):]}E"); clock[0] += 5; git(wt + '/close', 'commit', '-qam', 'close'); git(repo, 'merge', '-q', '--ff-only', 'work/close')
    f = f'{wt}/draft/src/till.py'; put(f, 'def till():\n    return "never merged"\n'); call('a3', 'Write', file=f, content=open(f).read()); clock[0] += 5; git(wt + '/draft', 'add', '-A'); git(wt + '/draft', 'commit', '-qm', 'draft')
    clock[0] += 5; put(repo + '/private.py', 'somebody = "else changed this"\n'); git(repo, 'commit', '-qam', 'the owner'); call('', 'Bash', f'cd {repo} && python3 src/shop.py; git log --oneline'); call('a1', 'Read', file=repo + '/src/shop.py'); call('', 'Bash', 'curl -s https://github.com/a/b/blob/main/x.py -o /tmp/x.py')
    for x in ('sell', 'close', 'draft'): git(repo, 'worktree', 'remove', '--force', f'{wt}/{x}')
    store.flush(); w = dict(id=sid, folder=lead, start=int((time.time() - 6000) * 1000), last=int(clock[0] * 1000), local=True, path=None, helpers=[], workers=[]); home = type('H', (), dict(works={sid: type('W', (), dict(path='', agents={}))()}))(); v = codeview.CodeView(store, home); v.raw = lambda w_, a, e, ref: raws.get(e.get(ref))
    claims = [dict(id=f't{i}', title='', agents=[f'a{i}'], spans=[], placed=[], steps=[]) for i in (1, 2, 3)]; got = {t: {f['name']: f for f in v.task('k', [w], claims, t)['files']} for t in ('t1', 't2', 't3')}
    want('each task has the merged file once', [list(got[t]) for t in ('t1', 't2')], [['shop/src/shop.py']] * 2); one_, two_ = got['t1'].get('shop/src/shop.py'), got['t2'].get('shop/src/shop.py')
    added = lambda f: [f['after'].split('\n')[i] for a, k, _ in f['came'] for i in range(a, a + k)] if f else None
    want('the lines of the first', [l for l in added(one_) if l], [l for l in two[len(one):].split('\n') if l]); want('the lines of the second, written by a command', [l for l in added(two_) if l], [l for l in three[len(two):].split('\n') if l]); want('the author', two_ and two_['steps'][0]['by'][0]['agent'], 'a2')
    want('work that was never merged is there, although its folder is gone', list(got['t3']), ['draft/src/till.py'])
    want('what no record names stays out', [f for t in got.values() for f in t if 'private' in f] + [f for f in v.project('k', [w])[2] if 'private' in f], []); want('a web address is no folder', C.top_of('//github.com/a/b/x.py'), None)
finally: shutil.rmtree(top)
print('places:', 'all right' if not bad else bad); sys.exit(bool(bad))
