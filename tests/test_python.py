#!/usr/bin/env python3
"""The program promises Python 3.9. Until 3.12 an f-string could not hold its own kind of quote or a backslash inside of { }, and a newer Python does not complain about it."""
import glob, os, sys, tokenize
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); bad = 0
if sys.version_info < (3, 12): import ast; [ast.parse(open(f, encoding='utf-8').read(), f) for f in glob.glob(ROOT + '/agentview/*.py')]; print('python: all right'); sys.exit(0)
def look(text):
    """The lines with an f-string that an older Python cannot read."""
    lines = text.splitlines(True); out = []; stack = []
    for t in tokenize.generate_tokens(iter(lines).__next__):
        n = tokenize.tok_name[t.type]
        if stack and (n == 'STRING' or n == 'FSTRING_MIDDLE' and len(stack) > 1) and '\\' in t.string: out.append(t.start[0])
        if n == 'FSTRING_START': stack.append((t.string.lstrip('rRfFbBuU'), t.end))
        elif n == 'FSTRING_END':
            q, (a, i) = stack.pop(); b, j = t.start; body = lines[a - 1][i:j] if a == b else lines[a - 1][i:] + ''.join(lines[a:b - 1]) + lines[b - 1][:j]
            if q in body.replace('\\' + q[0], ''): out.append(a)
    return out
for text, n in (("x = f'{a[\"b\"]}'\n", 0), ("x = f'{a['b']}'\n", 1), ('x = f"{f\'"{a}"\'}"\n', 1), ("x = f'{\"\\n\".join(a)}'\n", 1), ("x = f'it\\'s {a}\\n'\n", 0)):
    if len(look(text)) != n: bad += 1; print('WRONG the check itself', text, look(text))
for f in sorted(glob.glob(ROOT + '/agentview/*.py')):
    for n in look(open(f, encoding='utf-8').read()): bad += 1; print('WRONG', os.path.basename(f), 'line', n, 'needs Python 3.12')
print('python:', f'{bad} wrong' if bad else 'all right'); sys.exit(bool(bad))
