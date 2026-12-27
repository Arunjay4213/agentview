#!/usr/bin/env python3
"""One name for one thing in the fixed texts of the page: old names do not come back, and stopping is only said of a session."""
import os, re, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = []
read = lambda name: open(os.path.join(ROOT, name), encoding='utf-8').read()
pages = [f'page/{f}' for f in sorted(os.listdir(ROOT + '/page')) if f.endswith(('.js', '.html'))]
OLD = {   # what a person must not read -> the name that is used
    r'\b(?:A|[Tt]he) helpers?\b|\bhelper agents?\b|\bhelpers working\b': 'subagent', r'[Tt]his piece of work\b|\bof this work\b': 'session', r'\borchestrator\b': 'session', r'of the steps failed|no step failed|last step that failed': 'tool call',
    r'This is wrong': 'Mark a wrong text', r'Left the page by themselves': 'Closed questions and older results', r'Waits for your next message': 'Idle', r'only its own word': 'Only the agent says so', r'against your words': 'not as you asked', r'[\u2013\u2014]': '-'}
def texts(name):
    """The lines without comments and docstrings: only there stands what a person can read."""
    s = read(name); s = re.sub(r'"""[\s\S]*?"""', '', s) if name.endswith('.py') else re.sub(r'^\s*(?://|/?\*).*$|/\*[\s\S]*?\*/|(?<=[;{},])\s+// .*$', '', s, flags=re.M)
    return s if not name.endswith('.py') else re.sub(r'(?:^|(?<=\s))#\s.*$', '', s, flags=re.M)
for name in pages + ['agentview/' + f for f in ('app.py', 'manage.py', 'deliver.py', 'state.py', 'sources.py', 'things.py', 'demo.py')]:
    t = texts(name)
    for old, new in OLD.items():
        for m in re.finditer(old, t): bad.append(f'{name}: "{t[max(0, m.start() - 40):m.end() + 20]}" should be: {new}'.replace('\n', ' '))
choose = re.search(r'id="choose".*', read('page/index.html'))[0]
if not re.search(r'<button[^>]*>Cancel', choose) or 'Stop' in choose: bad.append('the bar that ends the choice of a text says Cancel, because Stop is the word for a session')
if bad: print('\n'.join(bad)); print(f'words: {len(bad)} wrong'); sys.exit(1)
print('words: all right')
