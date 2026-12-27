#!/usr/bin/env python3
"""Which messages ask where things stand, and how they are counted. Everything is invented."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import json, tempfile
from agentview import times
from agentview.recaps import asks, count, messages
bad = []
def want(what, got, right):
    if got != right: bad.append(what); print('WRONG', what, got, 'should be', right)
for x in ('update?', 'ok done?', 'whats running right now', 'is it finished', 'where are we with the shop', 'give me a quick summary', 'so what is left', 'what did you do since yesterday', 'how is it going'): want(x, asks(x), True)
for x in ('update the readme', 'build a status page', 'done with my part, now do the second page', 'why is this slow?', 'make it blue', 'yes', 'what is a transformer', 'where are we\n' + 'and build this. ' * 40): want(x[:40], asks(x), False)
rows = [('a', 1, 'update?')] * 3 + [('b', 2, 'make it blue'), ('b', 3, 'yes'), ('c', 9, 'update?')]
want('counted', count(rows, 0, 5), dict(all=dict(messages=5, asked=3, rate=60.0), calm=dict(messages=2, asked=0, rate=0.0))); want('nothing', count([], 0, 5)['all'], dict(messages=0, asked=0, rate=None))
with tempfile.TemporaryDirectory(dir=os.path.expanduser('~/.cache') if os.path.isdir(os.path.expanduser('~/.cache')) else None) as d:
    os.makedirs(d + '/projects/shop'); os.makedirs(d + '/out'); open(d + '/out/.agentview-ignore', 'w').close(); at = lambda m: f'2026-12-20T10:{m:02}:00.000Z'
    line = lambda text, m, cwd='/shop', **more: json.dumps(dict(dict(type='user', cwd=cwd, timestamp=at(m), origin=dict(kind='human'), message=dict(role='user', content=text)), **more)) + '\n'
    with open(d + '/projects/shop/a.jsonl', 'w') as f:
        f.write(line('update?', 1) + line('make it blue', 2) + ''.join(line('Keeper: look at the state of the main session.', m) for m in (3, 4, 5)) + line('from a program', 6, origin=None, entrypoint='sdk-py') + line('a task ended', 7, origin=dict(kind='task-notification')) + 'damaged "user"\n')
    with open(d + '/projects/shop/b.jsonl', 'w') as f: f.write(line('update?', 1, cwd=d + '/out'))
    times.use('America/Chicago'); a = times.day('2026-12-20'); want('the day begins at midnight of the owner', times.at(a, '%b %-d %-I:%M %p'), 'Dec 20 12:00 AM')
    want('only what the owner typed', sorted(t for _, _, t in messages(d, a, a + 86400_000)), ['make it blue', 'update?']); want('another day', messages(d, a - 86400_000, a), [])
print('recaps:', 'all right' if not bad else bad); sys.exit(bool(bad))
