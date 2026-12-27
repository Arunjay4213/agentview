"""Cuts changed files into functions, types and sections, so that the main pieces of a task can be chosen while no page is open.

The page cuts more exactly, with a real parser (page/code/cut.js). Here the lines on which a piece begins and ends are enough:
the page looks up its own piece at that place.
"""
import ast
import re
from collections import Counter

from .code import TRY

PY, DOC = re.compile(r'\.pyi?$'), re.compile(r'\.(?:md|txt|rst|tex|bib|log|csv)$|(?:^|/)(?:LICENSE|README)[^/]*$', re.I)
BRACES = re.compile(r'\.(?:m?js|cjs|jsx|tsx?|rs|go|java|kt|swift|c|h|cc|cpp|cxx|hpp|hh|cu|cuh|cs|php)$')
NAME, MOST = re.compile(r'[A-Za-z_]\w{2,}'), 150   # MOST: so many pieces are offered for the choice
TEST = re.compile(r'(^|/)(tests?|__tests__)/|(^|/)(test_\w+|\w+_test|conftest)\.\w+$|\.(test|spec)\.\w+$')
NOISE = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:[^"\\\n]|\\.)*"|\b(?:__launch_bounds__|__attribute__|__declspec|alignas|decltype|noexcept)\s*\((?:[^()]|\([^()]*\))*\)|^\s*#\[[^\n]*|^\s*@\w[^\n]*', re.S | re.M)   # what stands in a declaration and is not its name
BOX = re.compile(r'\b(class|struct|enum|union|trait|interface|impl|mod|namespace)\b\s*(?:<[^{;]*?>\s*)?([\w:]*)')
NAMES = [('function', re.compile(r'\b(?:function\b\s*\*?|fn\b|func\b|macro_rules!)\s*(?:\([^)]*\)\s*)?(\w+)')), ('value', re.compile(r'^\s*(?:export\s+|default\s+|pub(?:\([^)]*\))?\s+|static\s+|declare\s+)*(?:const|let|var|static|constexpr|type)\s+(?:mut\s+)?[\[{]?\s*(\w+)\s*(?=[:=,;<\]}])')), ('function', re.compile(r'((?:[\w$]+::)*~?[#\w$]+)\s*\(')), ('setting', re.compile(r'(\w+)\s*(?:\[[^\]]*\]\s*)?='))]
PREPARE = re.compile(r'\s*#\s*(?:pragma|if|ifdef|ifndef|elif|else|endif|define|undef|include|error|line)\b')   # of C: it may stand at the left edge in the middle of a function
NOT = {'if', 'for', 'while', 'switch', 'return', 'else', 'catch', 'do', 'match', 'loop', 'new', 'await', 'throw', 'case', 'sizeof', 'delete', 'typeof', 'function', 'import', 'super', 'require'}

def cut(path, text):
    """[(name, kind, first line, last line)], in order, without overlap. Lines between two pieces belong to none."""
    if PY.search(path):
        try: found = _python(ast.parse(text).body, '')
        except (SyntaxError, ValueError, RecursionError): found = _python_lines(text.split('\n'))   # a newer Python than this one, or a line from which a secret was taken
        return [] if script(found, text) else found
    if path.lower().endswith(('.md', '.markdown')): return _sections(text)
    if not BRACES.search(path): return []
    found = _braces(text); return [] if script(found, text) else found

def script(found, text):
    """A short file that mostly runs from top to bottom is one piece: cut at each of its settings, it would be a heap of single lines. The same rule stands in page/code/cut.js."""
    n = text.count('\n') + 1; return n <= 160 and sum(j - i + 1 for _, kind, i, j in found if kind != 'setting') < .4 * n

def _python(body, owner):
    out = []
    for n in body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            a, b = min([n.lineno, *(d.lineno for d in n.decorator_list)]) - 1, n.end_lineno - 1
            inner = _python(n.body, n.name) if isinstance(n, ast.ClassDef) else []
            out.append((f'{owner}.{n.name}' if owner else n.name, 'type' if isinstance(n, ast.ClassDef) else 'function', a, inner[0][2] - 1 if inner else b)); out += inner
        elif not owner and isinstance(n, (ast.Assign, ast.AnnAssign)):
            t = (n.targets[0] if isinstance(n, ast.Assign) else n.target); t = t.elts[0] if isinstance(t, ast.Tuple) and t.elts else t
            if isinstance(t, ast.Name): out.append((t.id, 'setting', n.lineno - 1, n.end_lineno - 1))
    return [x for x in out if x[3] >= x[2]]

def _python_lines(ls):
    out, owner = [], ('', -1)
    for i, l in enumerate(ls):
        m = re.match(r'(\s*)(?:async\s+)?(def|class)\s+(\w+)', l)
        if not m or len(m[1]) > (owner[1] if owner[1] >= 0 else 0) and not (owner[0] and len(m[1]) <= owner[1] + 4): continue
        edge = len(m[1]); a = i
        while a and re.match(rf'\s{{{edge}}}@', ls[a - 1]): a -= 1
        if not edge: owner = (m[3], 0) if m[2] == 'class' else ('', -1)
        b = next((k for k in range(i + 1, len(ls)) if ls[k].strip() and len(ls[k]) - len(ls[k].lstrip()) <= edge and ls[k].lstrip()[0] not in ')]}'), len(ls)) - 1
        while b > i and not ls[b].strip(): b -= 1
        if out and out[-1][3] >= a: out[-1] = (*out[-1][:3], a - 1)   # a class ends where its first function begins
        out.append((f'{owner[0]}.{m[3]}' if edge and owner[0] else m[3], 'type' if m[2] == 'class' else 'function', a, b))
    return out

def lines(text): return text.removesuffix('\n').split('\n')   # the empty end after the last line feed is no line
def _sections(text):
    out, code, ls = [], False, lines(text)
    for i, l in enumerate(ls):
        if l.startswith('```'): code = not code
        elif not code and (m := re.match(r'#{1,4}\s+(.+)', l)): out.append([m[1].strip(), 'section', i, len(ls) - 1])
    for a, b in zip(out, out[1:]): a[3] = b[2] - 1
    return [tuple(x) for x in out]

def _braces(text):
    """Languages with { }. What a formatter or a careful writer does is enough: a declaration begins at the outer edge and goes on to the next line that begins there. Counting braces would need a whole parser, because they also stand in patterns and texts."""
    ls = text.split('\n'); out = []
    def level(a, b, owner):
        """The pieces between two lines, all at the indentation of the first one."""
        edge = next((len(l) - len(l.lstrip()) for l in ls[a:b] if l.strip() and not PREPARE.match(l)), 0)
        begins = [i for i in range(a, b) if ls[i].strip() and not PREPARE.match(ls[i]) and len(ls[i]) - len(ls[i].lstrip()) <= edge and ls[i].lstrip()[0] not in '})]{'] + [b]; i = 0
        while i < len(begins) - 1:
            first = begins[i]
            while i < len(begins) - 2 and not re.search(r'[{;=]', NOISE.sub('', '\n'.join(ls[begins[i]:begins[i + 1]]))) and begins[i + 1] - begins[i] < 12 and not (begins[i + 1] and not ls[begins[i + 1] - 1].strip()): i += 1   # a comment, an attribute or `template <...>` belongs to what follows
            end = begins[i + 1]; i += 1
            while end > first + 1 and (not ls[end - 1].strip() or PREPARE.match(ls[end - 1])): end -= 1
            body = NOISE.sub('', '\n'.join(ls[first:end])).strip(); head = body.split('{')[0] if '{' in body else body.split(';')[0]; box = BOX.search(head.split('(')[0])
            if box and '{' in body:
                kind, name = box.groups(); own = '' if kind in ('mod', 'namespace') else ((m := re.search(r'\bfor\s+([\w:]+)', head)) and kind == 'impl' and m[1] or name or re.sub(r'.*?([A-Za-z_]\w*)\W*$', r'\1', re.sub(r'<[^<>]*>', '', head), flags=re.S)).rsplit('::', 1)[-1]
                start = next((k for k in range(first, end) if '{' in ls[k]), first) + 1
                if kind in ('class', 'impl', 'mod', 'namespace', 'trait', 'struct') and end - first > 14:
                    if own and kind != 'impl': out.append((own, 'type', first, start - 1))
                    level(start, end - 1, own or owner); continue
                if own: out.append((own, 'type', first, end - 1))
                continue
            for kind, rx in NAMES:
                m = rx.search(head if kind != 'value' else body.split('\n')[0])
                if not m or m[1].rsplit('::', 1)[-1] in NOT: continue
                if rx is NAMES[2][1] and '{' not in body: break   # a call is no declaration
                kind = ('function' if re.search(r'=>|\bfunction\b', body.split('\n')[0]) else 'setting') if kind == 'value' else kind; name = m[1].rsplit('::', 1)[-1]; out.append((f'{owner}.{name}' if owner else name, kind, first, end - 1)); break
    level(0, len(ls), ''); return out

STYLE = re.compile(r'\.(?:css|scss|less)$')
def changed(files):
    """The changed pieces of all files of a task, the weightiest first: [dict(id, name, file, kind, now, was, plus, minus, uses, users, doc, test)]."""
    out = []; by_name = {f['name']: f for f in files}; last = {f['name']: max((b['t'] for s in f['steps'] for b in s['by']), default=0) for f in files}; ts = [t for t in last.values() if t]; a, b = min(ts, default=0), max(ts, default=0)
    for f in files:
        if f.get('kind') in ('MECHANICAL', 'DATA') or not f['after'] and not f['before']: continue
        name, new, old = f['name'], lines(f['after']), lines(f['before']); here, there = cut(name, f['after']), cut(name, f['before']) if f['before'] else []; doc, test = bool(DOC.search(name)), bool(TEST.search(name)); got = []
        added = [0] * len(new); taken = [0] * len(old)
        for marks, runs in ((added, f['came']), (taken, f['went'])):
            for i, n, _ in runs:
                for k in range(i, min(i + n, len(marks))): marks[k] = 1
        at = {}
        for x in there: at.setdefault((x[0], x[1]), []).append(x)
        def put(name_, kind, now, was):
            plus = sum(added[now[0]:now[1] + 1]) if now else 0; minus = sum(taken[was[0]:was[1] + 1]) if was else 0
            if plus or minus: got.append(dict(commits=[c['id'] for c in f.get('commits', []) if any(k in c['steps'] and i <= r[1] and i + n > r[0] for runs, r in ((f['came'], now), (f['went'], was)) if r for i, n, k in runs)], id=f'{name}#{name_}' + (f'@{sum(g["name"] == name_ for g in got)}' if any(g['name'] == name_ for g in got) else ''), name=name_, file=name, kind=kind, now=now, was=was, plus=plus, minus=minus, doc=doc, test=test or bool(re.search(r'(?:^|\.)test_', name_))))
        for n, kind, i, j in here:
            o = at.get((n, kind)); o = o.pop(0) if o else None; put(n, kind, [i, j], [o[2], o[3]] if o else None)
        for left in at.values():
            for n, kind, i, j in left: put(n, kind, None, [i, j])
        # changed lines outside of all pieces: each stretch between two pieces is one of its own, as on the page
        ends = [(-1, -1), *sorted((i, j) for _, _, i, j in here), (len(new), len(new))]; reach = -1; base = name.rsplit('/', 1)[-1]
        for (_, e), (n, _) in zip(ends, ends[1:]):
            reach = max(reach, e)
            if n > reach + 1 and any(added[reach + 1:n]): put(('' if len(ends) == 2 else 'top of ' if reach < 0 else 'other lines of ') + base, 'rest', [reach + 1, n - 1], [0, len(old) - 1] if f['before'] and len(ends) == 2 else None)
        if not got: put(base, 'rest', [0, len(new) - 1], [0, len(old) - 1] if f['before'] else None)
        alone = not here
        late = .2 + .8 * (last[name] - a) / (b - a) if b > a and last[name] else 1
        for g in got: g['weight'] = min(g['plus'] + .5 * g['minus'], 160) * {'function': 1, 'type': .8, 'setting': .6, 'section': .2}.get(g['kind'], .15 if not alone else .7 if PY.search(name) or BRACES.search(name) else .3) * (.1 if g['test'] else 1) * (.2 if doc and g['kind'] != 'section' else 1) * late * (.2 if TRY.search(name) else 1)
        out += got
    # The same function in two copies of a project, such as a working folder and the main one, is one piece: the version that was changed last.
    newest = {}
    for g in sorted(out, key=lambda g: last[g['file']]): newest[(g['file'].rsplit('/', 1)[-1], g['name'], bool(g['now']))] = g['id']
    twice = {g['id'] for g in out if g['name'] != g['file'].rsplit('/', 1)[-1] and newest[(g['file'].rsplit('/', 1)[-1], g['name'], bool(g['now']))] != g['id'] and '@' not in g['id'] and '@' not in newest[(g['file'].rsplit('/', 1)[-1], g['name'], bool(g['now']))]}
    out = [g for g in out if g['id'] not in twice]; code = [g for g in out if not g['doc'] and not g['test']]
    if len(code) > 2 and sum(g['plus'] + g['minus'] for g in code) > 30: out = code   # a task that is about code is told by its code, not by its reports and tests
    logic = [g for g in out if not STYLE.search(g['file'])]
    if len(logic) > 2 and sum(g['plus'] + g['minus'] for g in logic) > 30: out = logic   # a style sheet is one long list: it says how the task looks and not what makes it work
    kept = [g for g in out if not by_name[g['file']].get('left_out')]
    if len(kept) > 1 and len(kept) < len(out) and any(g['commits'] for g in kept): out = kept   # what no commit holds, while the rest of the task is committed, was a help for a moment
    named = [g for g in out if g['kind'] != 'rest' or g['name'] == g['file'].rsplit('/', 1)[-1]]
    if len(named) > 3: out = named   # the lines around the pieces tell little
    _links(out, by_name)
    for g in out: g['weight'] *= 1 + .25 * min(len(g['uses']), 6) + .1 * min(g['users'], 4)   # what holds other changed pieces together says more than a helper
    out.sort(key=lambda g: -g['weight']); seen, spread = {}, []
    for g in out:
        n = seen[g['file']] = seen.get(g['file'], 0) + 1; spread.append((g['weight'] / (1 + .15 * (n - 1)), g))   # several files are better than all pieces of one
    return [g for _, g in sorted(spread, key=lambda x: -x[0])][:MOST]

def _links(gs, by):
    """Which changed piece uses which other one, by its name: `uses` holds their ids, `users` counts the other way."""
    named = {}
    for g in gs:
        g['uses'], g['users'] = [], 0
        if g['now'] and g['kind'] in ('function', 'type') and len(n := g['name'].rsplit('.', 1)[-1]) > 2: named.setdefault(n, []).append(g)
    named = {n: v for n, v in named.items() if len(v) < 4}   # a name that many have says nothing
    words = [set(NAME.findall('\n'.join(by[g['file']]['after'].split('\n')[g['now'][0]:g['now'][1] + 1]))) & named.keys() if g['now'] else set() for g in gs]; often = Counter(w for ws in words for w in ws)
    for g, ws in zip(gs, words):
        for w in ws:
            if often[w] > max(4, len(gs) / 12): continue   # a common word such as `put`, and no link
            if w != g['name'].rsplit('.', 1)[-1]: x = min(named[w], key=lambda x: x['file'] != g['file']); g['uses'].append(x['id']); x['users'] += 1
