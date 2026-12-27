#!/usr/bin/env python3
"""A file outside of the project whose reading or changing the owner refused stays closed. Everything is invented."""
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
D = os.path.realpath(tempfile.mkdtemp(prefix='agentview-refused-', dir=os.path.expanduser('~/.cache') if os.path.isdir(os.path.expanduser('~/.cache')) else None)); H = D + '/home'; os.environ.update(AGENTVIEW_STATE=D + '/state', HOME=H, CLAUDE_CONFIG_DIR=D + '/none')
[os.makedirs(x) for x in (D + '/state', H + '/shop', H + '/diary', D + '/A/sessions')]
from invented import MIN, NOW, Session
from agentview import sources
from agentview.store import Store
from agentview.things import Things
def refused(s, t, tool, **q):
    s.w(t, 'assistant', message=dict(role='assistant', model='m', stop_reason='tool_use', content=[dict(type='tool_use', id=f'toolu_{t}', name=tool, input=q)]))
    s.w(t + 900, 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=f'toolu_{t}', is_error=True, content="The user doesn't want to proceed with this tool use.")]), toolUseResult='Error', toolDenialKind='user-rejected')
try:
    for n in 'abcd': open(f'{H}/diary/{n}.md', 'w').write('I will leave my job.\n')
    s = Session(D + '/A', H + '/shop'); s.ask(NOW - 9 * MIN, 'Look at my diary.'); refused(s, NOW - 8 * MIN, 'Read', file_path=H + '/diary/a.md'); refused(s, NOW - 7 * MIN, 'Edit', file_path=H + '/diary/b.md', old_string='a', new_string='b'); refused(s, NOW - 6 * MIN, 'Bash', command=f'cat {H}/diary/c.md > {H}/diary/c.md', description='x')
    s.tool(NOW - 5 * MIN, NOW - 5 * MIN + 9, 'Read', file_path=H + '/diary/d.md'); s.say(NOW - 2 * MIN, 'Done.'); store = Store(D + '/a.db'); home = sources.Home(D + '/A', store); home.scan(); store.flush(); w = dict(next(p for p in home.pictures() if p['id'] == s.id), local=True, machine=''); t = Things(store, lambda i: w)
    got = [bool(t.candidates(w, f'{H}/diary/{n}.md') and t.real(w, f'{H}/diary/{n}.md')) for n in 'abcd']
finally: shutil.rmtree(D)
print('refused:', 'all right' if got == [False, False, False, True] else got); sys.stdout.flush(); os._exit(got != [False, False, False, True])
