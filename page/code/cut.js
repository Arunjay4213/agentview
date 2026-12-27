// Cuts a file into pieces: functions, types, settings, tests. The names and borders come from the tree-sitter parser.
// Every line of a file belongs to exactly one piece, so no changed line can get lost.
import { rowsOf } from './lex.js';

const EXT = { rs: 'rust', py: 'python', js: 'javascript', mjs: 'javascript', cjs: 'javascript', jsx: 'javascript', ts: 'typescript', mts: 'typescript', tsx: 'tsx', c: 'cuda', h: 'cuda', cc: 'cuda', cpp: 'cuda', cxx: 'cuda', hpp: 'cuda', hh: 'cuda', cu: 'cuda', cuh: 'cuda' };
export const langOf = path => EXT[path.slice(path.lastIndexOf('.') + 1)] || null;

const LEAD = new Set(['line_comment', 'block_comment', 'comment', 'attribute_item', 'decorator']);
const RUST = { function_item: 'function', struct_item: 'type', union_item: 'type', enum_item: 'type', type_item: 'type', const_item: 'setting', static_item: 'setting', macro_definition: 'macro' };
const isTestPath = p => /(^|\/)(tests?|tests_\w+|__tests__)\/|(^|\/)(test_\w+|\w+_test|conftest)\.\w+$|\.(test|spec)\.\w+$/.test(p);

export function cut(tree, text, path) {
  const lang = langOf(path), rows = rowsOf(text), found = [], inTests = isTestPath(path);
  const add = (node, lead, kind, name, owner = '', more = {}) => {
    const start = lead ?? node.startPosition.row, end = node.endPosition.column === 0 && node.endPosition.row > start ? node.endPosition.row - 1 : node.endPosition.row;
    const last = found[found.length - 1];
    if (last && start <= last.end) { if (end > last.end) last.end = end; if (name) last.names.push({ name: name.text, off: name.startIndex, kind, owner }); return last; }   // two on one line
    const p = { name: name ? name.text : more.title || '', owner, kind, start, end, head: node.startPosition.row, off: name ? name.startIndex : -1, names: name ? [{ name: name.text, off: name.startIndex, kind, owner }] : [], test: more.test || false, code: inTests || more.test || more.inTests || false, module: more.module || '', of: more.of || '' };
    p.show = name ? name.startPosition.row : p.head; found.push(p); return p;
  };
  // Comments and attributes that stand directly above belong to the piece below them.
  const walk = (parent, each) => {
    let lead = null, leadEnd = -9, marks = '';
    for (const n of parent.namedChildren) {
      if (LEAD.has(n.type)) {
        const row = n.startPosition.row, inner = /^\/\/!|^\/\*!/.test(text.substr(n.startIndex, 3)), last = found[found.length - 1];
        if (inner || last && row <= last.end) continue;
        if (row > leadEnd + 1) { lead = row; marks = ''; }
        leadEnd = n.endPosition.row - (n.endPosition.column === 0 ? 1 : 0); if (n.type !== 'line_comment' && n.type !== 'comment') marks += n.text; continue;
      }
      each(n, lead !== null && n.startPosition.row <= leadEnd + 1 ? lead : null, lead !== null && n.startPosition.row <= leadEnd + 1 ? marks : ''); lead = null; leadEnd = -9; marks = '';
    }
  };
  const field = (n, f) => n.childForFieldName(f);

  const rust = (parent, owner, module, tests) => walk(parent, (n, lead, marks) => {
    const more = { inTests: tests, module };
    if (RUST[n.type]) { const test = /#\[(\w+::)*test\b/.test(marks); add(n, lead, test ? 'test' : n.type === 'function_item' && owner ? 'method' : RUST[n.type], field(n, 'name'), owner.type || '', { ...more, test, of: owner.of }); }
    else if (n.type === 'impl_item' || n.type === 'trait_item') {
      const type = n.type === 'trait_item' ? field(n, 'name') : field(n, 'type'), of = n.type === 'impl_item' && field(n, 'trait'), body = field(n, 'body');
      const base = type ? type.text.replace(/<[\s\S]*/, '').replace(/^.*::/, '') : '';
      if (n.type === 'trait_item') { if (!body || n.endPosition.row - n.startPosition.row < 14) return void add(n, lead, 'type', type, '', more); const p = add(n, lead, 'type', type, '', more); p.end = body.startPosition.row; }
      if (body) rust(body, { type: base, of: of ? of.text.replace(/<[\s\S]*/, '').replace(/^.*::/, '') : '' }, module, tests);
    } else if (n.type === 'mod_item' && field(n, 'body')) rust(field(n, 'body'), '', field(n, 'name').text, tests || /cfg\(test\)/.test(marks));
    else if (n.type === 'foreign_mod_item' && field(n, 'body')) rust(field(n, 'body'), '', module, tests);
  });

  const python = (parent, owner) => walk(parent, (n, lead) => {
    const d = n.type === 'decorated_definition' ? field(n, 'definition') : n;
    if (d.type === 'function_definition') { const name = field(d, 'name'); const test = inTests && /^test/.test(name.text), p = add(n, lead, test ? 'test' : owner ? 'method' : 'function', name, owner, { test }); p.head = d.startPosition.row; if (n !== d && /@(\w+\.)*fixture/.test(n.text.slice(0, 200))) p.fixture = true; }
    else if (d.type === 'class_definition') {
      const name = field(d, 'name'), body = field(d, 'body'), has = body && body.namedChildren.some(c => /function_definition|decorated_definition/.test(c.type)), sup = field(d, 'superclasses');
      const p = add(n, lead, 'type', name, owner, { of: sup ? sup.text.replace(/[()\s]/g, '').split(',')[0] : '' });
      p.head = d.startPosition.row;
      if (has) { const first = body.namedChildren.find(c => /function_definition|decorated_definition/.test(c.type)); p.end = Math.max(p.head, first.startPosition.row - 1); python(body, name.text); }
    } else if (!owner && n.type === 'expression_statement' && n.namedChildren[0] && n.namedChildren[0].type === 'assignment') {
      const left = field(n.namedChildren[0], 'left'), names = left.type === 'identifier' ? [left] : /pattern/.test(left.type) ? left.namedChildren.filter(c => c.type === 'identifier') : [];
      for (const x of names) add(n, lead, 'setting', x, '');
    }
  });

  const js = parent => walk(parent, (n0, lead) => {
    let n = n0; if (n.type === 'export_statement') n = field(n, 'declaration') || field(n, 'value') || n;
    const at = n0.startPosition.row, start = lead ?? at;
    if (/^(generator_)?function_declaration$|^function_signature$/.test(n.type)) add(n, start, 'function', field(n, 'name'));
    else if (/^(abstract_)?class_declaration$/.test(n.type)) {
      const name = field(n, 'name'), body = field(n, 'body'), first = body.namedChildren.find(c => c.type === 'method_definition');
      if (n.endPosition.row - n.startPosition.row < 12 || !first) return void add(n, start, 'type', name);
      const p = add(n, start, 'type', name); p.end = Math.max(p.head, first.startPosition.row - 1);
      walk(body, (m, l) => { if (m.type === 'method_definition') add(m, l, 'method', field(m, 'name'), name.text); });
    } else if (/^(interface|type_alias|enum)_declaration$/.test(n.type)) add(n, start, 'type', field(n, 'name'));
    else if (/^(lexical|variable)_declaration$/.test(n.type)) for (const d of n.namedChildren) {
      if (d.type !== 'variable_declarator') continue;
      const name = field(d, 'name'), v = field(d, 'value'), fn = v && /function|arrow/.test(v.type);
      const names = name.type === 'identifier' ? [name] : name.descendantsOfType(['identifier', 'shorthand_property_identifier_pattern']);
      const row = d === n.namedChildren[0] ? start : d.startPosition.row;
      for (const x of names) add(d, row, fn ? 'function' : 'setting', x);
    } else if (n.type === 'expression_statement') {
      const call = n.namedChildren[0], f = call && call.type === 'call_expression' && field(call, 'function'), first = f && field(call, 'arguments')?.namedChildren[0];
      if (f && /^(test|it|describe)$/.test(f.text) && first && /string/.test(first.type)) add(n, start, 'test', first, '', { test: true });
    }
  });

  const cName = d => { let n = d; for (let i = 0; n && i < 8; i++) { if (/^(identifier|field_identifier|type_identifier|operator_name|destructor_name)$/.test(n.type)) return n; if (n.type === 'qualified_identifier') { n = field(n, 'name'); continue; } n = field(n, 'declarator') || (n.type === 'reference_declarator' || n.type === 'parenthesized_declarator' ? n.namedChildren[0] : null); } return null; };
  const c = (parent, owner) => walk(parent, (n0, lead) => {
    let n = n0; const start = lead ?? n0.startPosition.row;
    while (n.type === 'template_declaration') n = n.namedChildren[n.namedChildren.length - 1];
    if (n.type === 'function_definition') { const d = field(n, 'declarator'), name = cName(d); if (name) { const p = add(n, start, owner ? 'method' : 'function', name, owner); p.head = n.startPosition.row; } }
    else if (/^(struct|class|union|enum)_specifier$/.test(n.type) && field(n, 'name') && field(n, 'body')) {
      const body = field(n, 'body'), base = field(n, 'name').text.replace(/<[\s\S]*/, ''), first = body.namedChildren.find(x => x.type === 'function_definition' || x.type === 'template_declaration');
      if (n.endPosition.row - n.startPosition.row < 50 || !first) return void add(n, start, 'type', field(n, 'name'));
      const p = add(n, start, 'type', field(n, 'name')); p.end = Math.max(p.head, first.startPosition.row - 1); c(body, base);
    } else if (n.type === 'namespace_definition' || n.type === 'linkage_specification') { const b = field(n, 'body'); if (b) c(b, owner); }
    else if (/^preproc_(ifdef|if|else|elif)$/.test(n.type)) c(n, owner);
    else if (/^preproc_(def|function_def)$/.test(n.type)) add(n, start, 'macro', field(n, 'name'));
    else if (n.type === 'alias_declaration' || n.type === 'type_definition') { const x = field(n, 'name') || field(n, 'declarator'); if (x) add(n, start, 'type', x); }
    else if ((n.type === 'declaration' || n.type === 'field_declaration') && !owner) { const d = field(n, 'declarator'), name = d && cName(d); if (name) { const fn = d.type === 'function_declarator' || d.descendantsOfType('function_declarator').length; add(n, start, fn ? 'declared' : 'setting', name); } }
    else if (n.type === 'expression_statement' && n.namedChildren[0]?.type === 'call_expression') { const a = field(n.namedChildren[0], 'function'); if (a) add(n, start, 'macro use', a); }
  });

  if (tree) ({ rust: () => rust(tree.rootNode, '', '', inTests && /(^|\/)tests\//.test(path)), python: () => python(tree.rootNode, ''), javascript: () => js(tree.rootNode), typescript: () => js(tree.rootNode), tsx: () => js(tree.rootNode), cuda: () => c(tree.rootNode, '') })[lang]();
  else if (/\.(md|markdown|txt|rst)$/.test(path)) heads(text, rows, found);

  // A short file that mostly runs from top to bottom is one piece: cut at each of its settings, it would be a heap of single lines. The same rule stands in agentview/pieces.py.
  if (tree && rows.length <= 160 && !inTests && /^(python|javascript|typescript|tsx|rust|cuda)$/.test(lang) && found.reduce((n, p) => n + (p.kind === 'setting' ? 0 : p.end - p.start + 1), 0) < .4 * rows.length) found.length = 0;
  const whole = !found.length && rows.length > 0;
  // The lines between the pieces: imports, module notes, code that runs by itself.
  const all = [], n = rows.length, line = r => text.slice(rows[r], r + 1 < n ? rows[r + 1] - 1 : text.length);
  const TRIVIAL = /^\s*(|[{}()\[\];,]+|(unsafe )?impl\b.*\{|(pub )?mod \w+ \{|#\[cfg\(test\)\]|namespace.*\{|}\s*\/\/.*|class .*:)\s*$/;
  const gap = (a, b) => {
    while (a <= b && !line(a).trim()) a++; while (b >= a && !line(b).trim()) b--; if (a > b) return;
    let trivial = true; for (let r = a; r <= b && trivial; r++) trivial = TRIVIAL.test(line(r));
    const top = !all.some(p => !p.rest);
    all.push({ name: whole ? 'the file' : top ? 'top of the file' : 'between', owner: '', kind: 'rest', start: a, end: b, head: a, off: -1, names: [], test: false, code: inTests, module: '', of: '', rest: true, trivial });
  };
  let next = 0; for (const p of found) { if (p.start > next) gap(next, p.start - 1); all.push(p); next = p.end + 1; }
  if (next < n) gap(next, n - 1);
  const seen = new Map();
  for (const p of all) {
    p.path = path; p.show ??= p.head; const q = (p.module ? p.module + '::' : '') + (p.owner ? p.owner + (p.of ? ' as ' + p.of : '') + '.' : '') + p.name, i = (seen.get(q) || 0) + 1; seen.set(q, i);
    p.id = path + '#' + q + (i > 1 ? '~' + i : '');
  }
  return { path, lang, text, rows, pieces: all };
}

function heads(text, rows, found) {
  let last = null, fence = false;
  for (let r = 0; r < rows.length; r++) {
    const l = text.slice(rows[r], r + 1 < rows.length ? rows[r + 1] - 1 : undefined); if (/^\s*```/.test(l)) fence = !fence;
    const m = !fence && /^(#{1,6})\s+(.*)/.exec(l); if (!m) continue;
    if (last) last.end = r - 1;
    last = { name: m[2], owner: '', kind: 'text', start: r, end: r, head: r, off: rows[r], names: [], test: false, code: false, module: '', of: '' }; found.push(last);
  }
  if (last) last.end = rows.length - (text.endsWith('\n') ? 2 : 1);   // the empty end after the last line feed is no line
}
