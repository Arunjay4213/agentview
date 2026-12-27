// Works out what the page draws from the changed pieces of a task, which feed.js gives: which lines count, which are folded,
// which words changed inside a line, and which names lead from one piece to another. No drawing here, so node can run it too.
export const ROW = { ADDED: 'added', REMOVED: 'removed', SAME: 'same', JUMP: 'jump' };            // what happened to a line
export const SHOW = { BOTH: 'both', BEFORE: 'before', AFTER: 'after' };                            // which version is on the page
export const SURE = { YES: 'sure', NAME_ONLY: 'name-only', IN_COMMENT: 'in-comment' };            // how well a link between two pieces is proven

// -- the smallest set of differences between two lists (Myers)
export function pairs(a, b) {
  let s = 0, ea = a.length, eb = b.length; const head = [], tail = [], mid = [];
  while (s < ea && s < eb && a[s] === b[s]) { head.push([s, s]); s++; }
  while (ea > s && eb > s && a[ea - 1] === b[eb - 1]) { ea--; eb--; tail.push([ea, eb]); }
  const n = ea - s, m = eb - s;
  if (n && m) {
    const max = n + m, v = new Int32Array(2 * max + 2), trace = [];
    outer: for (let d = 0; d <= max; d++) {
      trace.push(v.slice(max - d, max + d + 2));
      for (let k = -d; k <= d; k += 2) {
        let x = k === -d || (k !== d && v[max + k - 1] < v[max + k + 1]) ? v[max + k + 1] : v[max + k - 1] + 1, y = x - k;
        while (x < n && y < m && a[s + x] === b[s + y]) { x++; y++; }
        v[max + k] = x; if (x >= n && y >= m) break outer;
      }
    }
    let x = n, y = m;
    for (let d = trace.length - 1; d >= 0; d--) {
      const row = trace[d], on = k => row[k + d], k = x - y, pk = k === -d || (k !== d && on(k - 1) < on(k + 1)) ? k + 1 : k - 1, px = d ? on(pk) : 0, py = d ? px - pk : 0;
      while (x > px && y > py && x > 0 && y > 0) { x--; y--; mid.push([s + x, s + y]); }
      if (d) { x = px; y = py; }
    }
  }
  return [...head, ...mid.reverse(), ...tail.reverse()];
}

// -- one line of code and what is known about it
const HASH = /^(py|sh|yaml|yml|toml|rb|)$/, SLASH = /^(js|mjs|ts|tsx|rs|cu|cuh|c|h|cc|cpp|hpp|go|css|java)$/;
const kindOf = file => { const n = (file || '').split('/').pop(), e = n.includes('.') ? n.split('.').pop() : ''; return { py: e === 'py', hash: HASH.test(e), slash: SLASH.test(e), text: /^(md|txt|rst)$/.test(e) }; };
const blank = r => !r.text.trim();
// Where a line of Python stands: outside of a long text, in a note between three quotes, or in a long text that the program uses.
const TEXT = { NONE: 'none', NOTE: 'note', STRING: 'string' }, QUOTES = /"""|'''/g, quotes = t => (t.match(QUOTES) || []).length;
// A place can begin inside a long text. The first line with three quotes tells which kind it is
function textAt(own, i) {
  for (let j = i; j < own.length && own[j].kind !== ROW.JUMP; j++) { const u = own[j].text.trim(), n = quotes(u); if (!n) continue; if (/^("""|''')\s*[)\],.]/.test(u)) return TEXT.STRING; return n === 1 && (/^("""|''')$/.test(u) || !/^r?("""|''')/.test(u) && /("""|''')$/.test(u) && !/[=(,]\s*[rbf]?("""|''')$/.test(u)) ? TEXT.NOTE : TEXT.NONE; }
  return TEXT.NONE;
}
// Marks the lines that are only comment, and those inside a text of the program. Old and new lines are read as two texts, because a removed line does not belong to the new one.
function comments(rows, lang) {
  if (lang.text) return;
  const versions = [[ROW.SAME, ROW.REMOVED], [ROW.SAME, ROW.ADDED]];
  for (const kinds of versions) {
    let inside = TEXT.NONE, block = false, start = true, before = '';
    const own = rows.filter(r => kinds.includes(r.kind) || r.kind === ROW.JUMP);
    own.forEach((r, i) => {
      if (r.kind === ROW.JUMP) { inside = TEXT.NONE; block = false; start = true; before = ''; return; }
      const t = r.text.trim(), last = before; if (t) before = t;
      if (lang.py) {
        if (start) { start = false; inside = textAt(own, i); }
        const odd = quotes(t) % 2 === 1;
        if (inside !== TEXT.NONE) { if (inside === TEXT.NOTE) r.comment = true; else r.string = true; if (odd) inside = TEXT.NONE; return; }
        if (/^r?("""|''')/.test(t) && !/[=([{,\\]$/.test(last)) { r.comment = true; if (odd) inside = TEXT.NOTE; return; }
        if (odd) inside = TEXT.STRING;
      }
      if (lang.slash) { if (block) { r.comment = true; if (t.includes('*/')) block = false; return; } if (t.startsWith('/*')) { r.comment = true; block = !t.includes('*/'); return; } if (t.startsWith('//')) r.comment = true; }
      if (lang.hash && t.startsWith('#') && !t.startsWith('#!')) r.comment = true;
    });
  }
}
export const rowsOf = (lines, file) => { const rows = readRows(lines, file); rows.forEach(r => { r.n = r.o = -1; }); markWords(rows); return rows; };   // lines that stand alone: no name in them leads anywhere
function readRows(lines, file) {
  const lang = kindOf(file);
  const rows = lines.map((l, i) => { const jump = l.startsWith('@@'), text = jump ? l.replace(/^@@\s*/, '') : l.slice(1).replace(/\t/g, '    '); return { i, kind: jump ? ROW.JUMP : l[0] === '+' ? ROW.ADDED : l[0] === '-' ? ROW.REMOVED : ROW.SAME, text, cut: jump && !text, indent: Math.max(0, text.search(/\S/)), comment: false, string: false, marks: [] }; });
  comments(rows, lang);
  for (let i = 1; i < rows.length; i++) if (rows[i].kind === ROW.SAME && !rows[i].text.trim() && rows[i - 1].kind === ROW.ADDED || rows[i].look) { let e = i; while (rows[e]?.kind === ROW.SAME && !rows[e].text.trim()) e++; if (rows[e]?.kind === ROW.ADDED) for (; i < e; i++) rows[i].look = ROW.ADDED; }   // an empty line inside of new lines has their colour
  return rows;
}
const changed = r => r.kind === ROW.ADDED || r.kind === ROW.REMOVED;
const inVersion = (r, v) => v === SHOW.BEFORE ? r.kind !== ROW.ADDED : v === SHOW.AFTER ? r.kind !== ROW.REMOVED : true;

// -- the changed words. Each block of old lines is compared with the block of new lines beside it
const words = s => s.match(/[A-Za-z_]\w*|\d[\w.]*|\s+|[=!<>+\-*/%&|]=|&&|\|\||->|=>|::|[^\w\s]/g) || [];
// Which words of the old lines are still there. Many answers have the same number of equal words, so words that stand together count more than
// words from all over the block, and so does the first word of a line: a line is compared with the line that it became
const MOST_CELLS = 1e6, SIDE_BY_SIDE = 2, LINE_START = 2;
function sameWords(A, B) {
  const n = A.length, m = B.length, w = m + 1; if (n * m > MOST_CELLS) return pairs(A.map(x => x.w), B.map(x => x.w));
  const M = new Int32Array((n + 1) * w).fill(-1), G = new Int32Array((n + 1) * w), first = (l, i) => i === 0 || l[i - 1].r !== l[i].r;      // M: the best sum when these two words are a pair. G: the best sum up to here
  for (let i = 1; i <= n; i++) for (let j = 1; j <= m; j++) {
    const at = i * w + j, d = at - w - 1;
    if (A[i - 1].w === B[j - 1].w) M[at] = (/\w/.test(A[i - 1].w) ? 3 : 1) + (first(A, i - 1) && first(B, j - 1) ? LINE_START : 0) + Math.max(G[d], M[d] >= 0 ? M[d] + SIDE_BY_SIDE : 0);
    G[at] = Math.max(M[at], G[at - 1], G[at - w]);
  }
  const out = []; let i = n, j = m, inRun = false;
  while (i > 0 && j > 0) {
    const at = i * w + j, d = at - w - 1;
    if (!inRun && G[at] === G[at - 1]) { j--; continue; } if (!inRun && G[at] === G[at - w]) { i--; continue; }
    out.push([i - 1, j - 1]); inRun = M[d] >= 0 && M[d] + SIDE_BY_SIDE >= G[d]; i--; j--;
  }
  return out.reverse();
}
function markWords(rows) {
  for (let s = 0; s < rows.length; s++) {
    if (!changed(rows[s])) continue; let e = s; while (e < rows.length && changed(rows[e])) e++;
    for (const c of [false, true]) {
      const list = k => rows.slice(s, e).filter(r => r.kind === k && r.comment === c && !blank(r)), old = list(ROW.REMOVED), now = list(ROW.ADDED);
      if (!old.length || !now.length) continue;
      const cut = l => l.flatMap(r => { let at = 0; return words(r.text).map(w => { const x = { w, r, at, same: false }; at += w.length; return x; }).filter(x => x.w.trim()); }), A = cut(old), B = cut(now);
      if (A.length * B.length > 4e6) continue;
      const P = sameWords(A, B);
      P.forEach(([x, y]) => { A[x].same = B[y].same = true; });
      // "id, number, head" can be read as new ", number" or new "number,". The part that begins with a word is easier to read
      const closes = x => /^[,.;:)\]}]$/.test(x.w) || /^["'`]$/.test(x.w) && /\w/.test(x.r.text[x.at - 1] || '');
      for (const l of [A, B]) for (let i = 0; i < l.length; i++) { if (l[i].same) continue; let a = i, z = i; while (z < l.length && !l[z].same) z++; while (z < l.length && l[z].same && z - a > 1 && l[a].w === l[z].w && closes(l[a])) { l[a++].same = true; l[z++].same = false; } i = z; }
      // a few equal signs between two changed words say nothing, so they do not break up the changed part
      for (const l of [A, B]) for (let i = 0; i < l.length;) { if (!l[i].same) { i++; continue; } let j = i; while (j < l.length && l[j].same && l[j].r === l[i].r) j++; if (i && j < l.length && !l[i - 1].same && !l[j].same && l[i - 1].r === l[i].r && l[j].r === l[i].r && j - i < 4 && !l.slice(i, j).some(x => /\w/.test(x.w))) l.slice(i, j).forEach(x => { x.same = false; }); i = j; }
      for (const r of [...old, ...now]) {
        const own = (r.kind === ROW.ADDED ? B : A).filter(x => x.r === r), n = own.reduce((t, x) => t + x.w.length, 0), kept = own.reduce((t, x) => t + (x.same ? x.w.length : 0), 0);
        const begins = own.findIndex(x => !x.same);       // how many words at the start of the line are the same
        if (kept / n < .34 && begins < 3) continue;       // almost nothing was kept: the whole line is the change
        for (const x of own) if (!x.same) { const last = r.marks.at(-1); if (last && !r.text.slice(last[1], x.at).trim()) last[1] = x.at + x.w.length; else r.marks.push([x.at, x.at + x.w.length]); }
      }
    }
    s = e;
  }
}

// -- names: where one is made, and where it is used
const MADE = [/^\s*(?:(?:pub(?:\([^)]*\))?|export|default|async|static|public|private|abstract|unsafe)\s+)*(?:def|class|function\*?|fn|struct|enum|trait|interface)\s+([A-Za-z_]\w*)/, /^\s*(?:(?:pub|export|static|const)\s+)*([A-Z_][A-Z0-9_]{3,})\s*(?::[^=]+)?=[^=]/, /^\s*(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>/];
const BLOCK = /\b(?:def|class|function\*?|fn|struct|enum|trait|interface)\s+[A-Za-z_]/;
const madeBy = r => { if (r.comment || r.string || r.kind === ROW.JUMP) return null; for (const m of MADE) { const x = r.text.match(m); if (x) return x[1]; } return null; };
const COMMON = new Set('self this super type open list dict next main init name value index item items data file path text line lines args kwargs test tests setup close read write print format range print match update result __init__ includes concat slice splice reduce every forEach toString chain filter startsWith endsWith indexOf entries values assign matches closest'.split(' '));
// The names in a line, without what stands in quotes or behind a comment sign
const namesIn = r => { const out = []; if (r.comment || r.string) return out; for (const m of r.text.matchAll(/[rbf]?"(?:[^"\\]|\\.)*"|[rbf]?'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`|(?:#|\/\/).*$|([A-Za-z_]\w*)/g)) if (m[1]) out.push({ name: m[1], at: m.index, call: /^\s*(?:<[^<>()]*>)?\(/.test(r.text.slice(m.index + m[1].length)), dot: r.text[m.index - 1] === '.' || r.text[m.index - 1] === ':' }); return out; };
// The lines that belong to a definition: until a line that stands as far left as the definition itself.
// ends: that line is in the records. If not, the records stop before the definition does, or exactly where it does. Nobody can tell which
function bodyOf(rows, from) {
  const d = rows[from], ver = d.kind === ROW.REMOVED ? SHOW.BEFORE : SHOW.AFTER, flat = (r, depth) => !r.string && r.indent <= d.indent && depth <= 0; let last = from, depth = 0, ends = false;
  const count = r => { for (const c of r.comment || r.string ? '' : r.text.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, '')) depth += '([{'.includes(c) ? 1 : ')]}'.includes(c) ? -1 : 0; };
  count(d); if (!BLOCK.test(d.text) && depth <= 0 && !/=\s*$|=>/.test(d.text) && !quotes(d.text)) return { from, last, ends: true };
  for (let j = from + 1; j < rows.length; j++) {
    const r = rows[j]; if (r.kind === ROW.JUMP) break; if (!inVersion(r, ver) || blank(r)) continue;
    if (flat(r, depth)) { ends = true; break; }
    count(r); last = j; if (flat(r, depth) && /^\s*[)\]}]+[;,]*\s*$/.test(r.text)) { ends = true; break; }
  }
  return { from, last, ends };
}

// -- which lines are shown before anything is opened
const START = 10, FULL = 12, MOST = 40;                               // a new piece shows about START lines. A changed piece with more lines than FULL shows only the head of a function that is all new
function groupsOf(rows, v) {                                  // a call or a head over several lines stays together
  const g = new Map(); let open = [], depth = 0;
  for (const r of rows) {
    if (r.kind === ROW.JUMP) { open = []; depth = 0; continue; } if (!inVersion(r, v) || r.comment || r.string || blank(r)) continue;
    open.push(r); for (const c of r.text.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, '')) depth += '([{'.includes(c) ? 1 : ')]}'.includes(c) ? -1 : 0;
    if (depth <= 0 || open.length > 6) { if (open.length > 1 && open.length <= 6) open.forEach(x => g.set(x, open)); open = []; depth = 0; }
  }
  return g;
}
function opener(rows, r) { for (let j = r.i - 1, n = 0; j >= 0 && n < 60; j--, n++) { const o = rows[j]; if (o.kind === ROW.JUMP) return null; if (o.comment || blank(o) || o.kind === ROW.REMOVED && r.kind !== ROW.REMOVED) continue; if (o.indent < r.indent && !/^\s*[)\]}]/.test(o.text)) return o; } return null; }
// The lines that someone named: 'how the line begins', or ['how it begins', how many lines]
function named(rows, keys) {
  const out = new Set();
  for (const k of keys) { const [start, n] = Array.isArray(k) ? k : [k, 1]; rows.forEach((r, i) => { if (r.text.trim().startsWith(start)) rows.slice(i, i + n).forEach(x => out.add(x)); }); }
  return out;
}
// Nobody named the lines of a long new piece: take those that share words with its sentence, and those that decide or give back something
const stems = s => new Set((s.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().match(/[a-z]{4,}/g) || []).map(w => w.slice(0, 5)));
function guess(list, about) {
  const want = stems(about), score = r => [...stems(r.text)].filter(w => want.has(w)).length * 2 + (/^\s*(return|raise|throw|yield|while)\b/.test(r.text) ? 1.5 : /^\s*(if|elif|else if|for|match|case|except|catch)\b/.test(r.text) ? 1 : 0) - (/^\s*(import|from|use|print|log)\b|mkdir|progress\(/.test(r.text) ? 2 : 0);
  const best = new Set(list.map(r => ({ r, s: score(r) })).sort((a, b) => b.s - a.s || a.r.i - b.r.i).slice(0, START - 2).map(x => x.r));
  return list.filter(r => best.has(r));
}
export function choose(rows, { keep = [], own = () => true, budget = START, isNew = false, keys = null, about = '' } = {}) {
  const see = new Set(), code = r => !r.comment && !blank(r) && r.kind !== ROW.JUMP && own(r);
  const main = rows.filter(r => code(r) && (isNew || changed(r)));
  let list = main;
  if (isNew && keys) { const head = main[0] && madeBy(main[0]) ? [main[0]] : []; list = [...head, ...named(rows.filter(own), keys)]; }
  else if (isNew && main.length > budget + 4) list = about ? [...(madeBy(main[0]) ? [main[0]] : []), ...guess(main, about)] : main.slice(0, budget);
  if (!main.length && !keys) list = rows.filter(r => own(r) && !blank(r) && r.kind !== ROW.JUMP && (isNew || changed(r))).slice(0, 6);      // only comment: its first lines are the piece
  if (isNew && main.length < 3 && !keys) rows.filter(r => own(r) && r.comment).slice(0, 5).forEach(r => see.add(r));
  list.forEach(r => see.add(r));
  keep.forEach(r => { see.add(r); const o = opener(rows, r); if (o && own(o)) see.add(o); });
  if (!isNew) for (const r of [...see]) {
    const o = opener(rows, r), near = o && (madeBy(o) || rows.slice(o.i + 1, r.i).filter(x => code(x) && x.kind === ROW.SAME && !see.has(x)).length < 2); if (near && own(o)) see.add(o);
    if (/[:{]\s*$/.test(r.text)) { const n = rows.slice(r.i + 1).find(x => !blank(x) && !x.comment && x.kind !== ROW.REMOVED); if (n && n.kind === ROW.SAME && n.indent > r.indent && own(n)) see.add(n); }
  }
  const head = see.size && rows.filter(code).slice(0, 6).find(madeBy); if (head) see.add(head);   // a function shows its name, also when only its later lines changed
  const gs = [groupsOf(rows, SHOW.BEFORE), groupsOf(rows, SHOW.AFTER)];
  for (const r of [...see]) for (const g of gs) (g.get(r) || []).forEach(x => own(x) && see.add(x));
  if (!isNew) {
    const heads = [...see].filter(r => r.kind === ROW.ADDED && madeBy(r)).map(r => ({ r, body: rows.slice(r.i + 1, bodyOf(rows, r.i).last + 1) })).filter(h => h.body.length > 2 && h.body.every(x => x.kind === ROW.ADDED)).sort((a, b) => b.body.length - a.body.length);
    for (const h of heads) { if (see.size <= FULL) break; const head = gs[1].get(h.r) || []; h.body.forEach(x => { if (!keep.includes(x) && !head.includes(x)) see.delete(x); }); }
  }
  if (!isNew && see.size > MOST) { const own_ = new Set(keep); let n = 0; for (const r of rows) if (see.has(r) && !own_.has(r) && ++n > MOST) see.delete(r); }   // a file that was rewritten as a whole: its first changes, the others open with 'Show all'
  return see;
}

// -- folding. The result is a list of rows and folds in the order of the file, so what opens stands exactly where it belongs
// Lines of one version that the other one does not have: { rows, n, kind }. Old and new side by side in one place need no such note
// How many lines, without the empty ones at both ends
const length = l => { const a = l.findIndex(r => !blank(r)), z = l.findLastIndex(r => !blank(r)); return a < 0 ? l.length : l.slice(a, z + 1).filter(r => r.kind !== ROW.JUMP).length; };
function holes(rows, v, own) {
  const out = new Map(); if (v === SHOW.BOTH) return out;
  for (let s = 0; s < rows.length; s++) { if (!changed(rows[s])) continue; let e = s; while (e < rows.length && changed(rows[e])) e++; const l = rows.slice(s, e).filter(own), real = l.filter(r => !blank(r) && !r.comment); if (real.length && !real.some(r => inVersion(r, v))) out.set(l.find(r => !blank(r)), { rows: l, n: length(l), kind: real[0].kind }); s = e; }
  return out;
}
// Hidden lines that are part of the change never share a fold with lines that did not change. A comment counts as one thing
function split(h) {
  const cat = h.map(r => blank(r) ? null : changed(r)); for (let s = 0; s < h.length; s++) { if (!h[s].comment) continue; let e = s; while (e < h.length && (h[e].comment || blank(h[e]))) e++; const all = h.slice(s, e).filter(r => !blank(r)).every(changed); for (let k = s; k < e; k++) if (cat[k] !== null) cat[k] = all; s = e - 1; }
  const parts = []; h.forEach((r, k) => { const last = parts.at(-1); if (last && (cat[k] === null || last.cat === null || cat[k] === last.cat)) { last.rows.push(r); last.cat ??= cat[k]; } else parts.push({ cat: cat[k], rows: [r] }); });
  return parts.map(p => p.rows);
}
const foldOf = (h, own, more = false) => ({ fold: h, key: h[0].i, more, n: length(h), comments: h.filter(r => r.comment).length, changedComments: h.filter(r => r.comment && changed(r)).length, added: h.filter(r => r.kind === ROW.ADDED && !blank(r)).length, removed: h.filter(r => r.kind === ROW.REMOVED && !blank(r)).length, elsewhere: h.every(r => !own(r) || blank(r) || r.kind === ROW.JUMP) && h.some(r => !own(r)) });
// trim: the unchanged lines before the first and after the last change are left out, because the piece says how many lines it has, and so are lines that belong to another piece. most: show at most so many lines at first. least: a fold hides at least so many lines
export function fold(rows, see, v, { own = () => true, trim = false, most = Infinity, least = 2 } = {}) {
  const out = [], gone = holes(rows, v, own); let hid = [];
  const flush = (last = false) => {
    if (!hid.length) return; const parts = own(hid.find(r => !blank(r)) ?? hid[0]) ? split(hid) : [hid]; hid = [];
    parts.forEach((h, k) => {
      const end = last && k === parts.length - 1, jump = h.some(r => r.kind === ROW.JUMP), real = h.filter(r => !blank(r) && r.kind !== ROW.JUMP), edge = trim && (!out.length || end) && (!real.some(changed) || !own(real[0]));
      if (edge) return;
      if (!real.length && !jump) { if (out.length && !end) out.push({ row: h[0], gap: true }); return; }
      if (real.length < (real.some(r => r.comment) ? 2 : least) && !jump) { h.filter((r, i) => !blank(r) || i > 0 && i < h.length - 1).forEach(row => out.push({ row })); return; }     // a fold that hides so little is not worth its row
      out.push(foldOf(h, own));
    });
  };
  for (const r of rows) {
    if (gone.has(r)) { flush(); out.push({ hole: gone.get(r) }); }
    if (!inVersion(r, v)) continue;
    if (r.kind === ROW.JUMP) { flush(); if (r.text || r.cut) out.push({ row: r }); continue; }
    if (see.has(r)) { flush(); out.push({ row: r }); } else { if (hid.length && own(r) !== own(hid[0]) && !blank(r)) flush(); hid.push(r); }
  }
  flush(true); while (out[0]?.gap) out.shift(); while (out.at(-1)?.gap) out.pop();
  const cut = out.findIndex((x, i) => i > 0 && out.slice(0, i).filter(y => y.row && !y.gap).length >= most);
  if (cut > 0 && out.slice(cut).filter(x => x.row).length > 2) { const from = (x => x.row ?? x.fold?.[0])(out.slice(cut).find(x => x.row || x.fold)), to = (x => x.row ?? x.fold?.at(-1))(out.findLast(x => x.row || x.fold)); return [...out.slice(0, cut).filter((x, i, l) => !(x.gap && i === l.length - 1)), foldOf(rows.filter(r => r.i >= from.i && r.i <= to.i && inVersion(r, v)), own, true)]; }
  return out;
}
// The places in a file that use something: each line of use with the call around it, one line before and after, and the head of its function.
// Between two places of one function a fold holds the lines between them. Everything else of the file is left out
export function places(rows, hits) {
  const calls = groupsOf(rows, SHOW.AFTER), place = new Map(), isCode = r => r && !blank(r) && !r.comment && r.kind !== ROW.JUMP && r.kind !== ROW.REMOVED;      // place: each shown line, and the function (or the line of use) that it belongs to
  for (const h of hits) {
    let head = null; for (let o = opener(rows, h); o; o = opener(rows, o)) { head = o; if (BLOCK.test(o.text)) break; }
    const own = calls.get(h) || [h], at = head || h, put = r => place.has(r) || place.set(r, at); if (head) (calls.get(head) || [head]).forEach(put); own.forEach(put);
    for (const [from, step] of [[own[0].i, -1], [own.at(-1).i, 1]]) { let j = from + step; while (rows[j] && rows[j].kind !== ROW.JUMP && !isCode(rows[j])) j += step; if (isCode(rows[j]) && Math.abs(j - from) < 4 && !(head ? rows[j].indent <= head.indent : BLOCK.test(rows[j].text) && rows[j].indent < own[0].indent)) put(rows[j]); }
  }
  const all = fold(rows, place, SHOW.AFTER), shown = x => x?.row && place.has(x.row), out = [];
  all.forEach((x, k) => {
    if (shown(x)) { out.push(x); return; } const a = all.slice(0, k).findLast(shown), b = all.slice(k + 1).find(shown); if (!a || !b) return;
    if (!x.gap && !out.at(-1)?.apart && (x.row?.kind === ROW.JUMP || place.get(a.row) !== place.get(b.row))) out.push({ apart: true }); else if (place.get(a.row) === place.get(b.row) && !out.at(-1)?.apart) out.push(x);
  });
  return out;
}
// Old and new lines beside each other: [old, new] pairs of one changed block. Lines that share most of their words stand on one height
export function beside(old, now) {
  const n = old.length, m = now.length, W = [old, now].map(l => l.map(r => words(r.text).filter(w => w.trim()))), like = (i, j) => { const a = W[0][i], b = W[1][j]; return a.length && b.length ? 2 * pairs(a, b).length / (a.length + b.length) : 0; };
  const best = Array.from({ length: n + 1 }, () => Array(m + 1).fill(0)), step = Array.from({ length: n + 1 }, () => Array(m + 1).fill(''));
  for (let i = n; i >= 0; i--) for (let j = m; j >= 0; j--) { if (i === n && j === m) continue; const s = i < n && j < m ? like(i, j) : 0, o = [s > .4 ? s + best[i + 1][j + 1] : -1, i < n ? best[i + 1][j] : -1, j < m ? best[i][j + 1] : -1], k = o.indexOf(Math.max(...o)); best[i][j] = o[k]; step[i][j] = ['both', 'old', 'new'][k]; }
  const out = []; for (let i = 0, j = 0; i < n || j < m;) { const s = step[i][j]; if (s === 'both') out.push([old[i++], now[j++]]); else if (s === 'old') out.push([old[i++], null]); else out.push([null, now[j++]]); }
  return out;
}
export const leftmost = rows => { const l = rows.filter(r => !blank(r) && r.kind !== ROW.JUMP).map(r => r.indent); return l.length ? Math.min(...l) : 0; };   // the spaces that all lines share say nothing

// -- everything about the code of one task
// exact: what the parser knows (see feed.js). Names are only compared where it knows nothing: in shell scripts, settings and old lines
export function study(code) {
  const { exact } = code, numbered = (rows, x) => { rows.forEach((r, i) => { r.n = x.n[i]; r.o = x.o[i]; }); return rows; };
  const files = [...code.support.map((f, i) => ({ f, id: 'support.' + i })), ...code.read.map((f, i) => ({ f, id: 'read.' + i }))].map(({ f, id }) => Object.assign(Object.create(f, { rows: { get() { return this._rows ??= (r => (markWords(r), r))(numbered(readRows(f.lines, f.file), f)); } } }), { id, missing: 0, _rows: null })), fileOf = new Map(files.map(f => [f.file, f]));
  const pieces = code.pieces.map((x, i) => {
    const rows = numbered(readRows(x.lines, x.file), x); markWords(rows);
    return { i, id: x.id, rows, name: x.name, made: x.made, keys: x.keys, file: x.file, short: x.short, why: x.why, by: x.by, from: x.from, to: x.to, side: x.side, sig: x.sig, parsed: x.parsed, whole: false, missing: 0, owned: () => true, twins: [] };
  });
  for (const p of pieces) {
    const mine = p.rows.filter(r => p.owned(r)), ch = mine.filter(changed);
    p.add = ch.filter(r => r.kind === ROW.ADDED).length; p.rem = ch.length - p.add; p.isNew = mine.filter(r => !blank(r)).every(r => r.kind === ROW.ADDED); if (p.isNew) p.add += p.missing;
    p.base = leftmost(p.rows);
    p.makes = mine.map(r => ({ r, name: madeBy(r) })).filter(d => d.name && (d.name === p.made || d.r.kind !== ROW.SAME)).filter((d, k, l) => { const top = Math.min(...l.map(x => x.r.indent)); return d.r.indent === top && l.findIndex(x => x.name === d.name && x.r.kind === d.r.kind) === k; });
    const parts = (p.file || '').split('/'); p.path = /\.(sh|ya?ml|toml|json|md|mjs|cu)$/.test(p.file) && parts.slice(-2).join('/');
  }
  // the links between pieces
  const link = v => {
    const side = v === SHOW.BEFORE ? 'o' : 'n', known = exact.between[side === 'o' ? 'before' : 'after'].flatMap(l => {
      const a = pieces[l.from], b = pieces[l.to], use = a.rows.find(r => r[side] === l.row && inVersion(r, v)), def = b.rows.find(r => r[side] === l.def && inVersion(r, v)); if (!use || !def || !def.text.includes(l.name)) return [];
      if (!b.makes.some(d => d.r === def)) b.makes.push({ r: def, name: l.name }); return [{ from: l.from, to: l.to, name: l.name, use: { row: use, at: l.at }, def: { row: def, at: def.text.indexOf(l.name) }, sure: l.sure ? SURE.YES : SURE.NAME_ONLY }];
    });
    const out = [...known], rowsOf = p => p.rows.filter(r => p.owned(r) && r.kind !== ROW.JUMP && inVersion(r, v));
    for (const to of pieces) {
      for (const name of new Set(to.makes.map(d => d.name))) {
        const d = to.makes.find(d => d.name === name && inVersion(d.r, v)); if (!d || name.length < 5 || COMMON.has(name)) continue;
        for (const from of pieces) {
          if (from === to || from.parsed && to.parsed) continue;
          const uses = rowsOf(from).flatMap(r => namesIn(r).filter(n => n.name === name && madeBy(r) !== name).map(n => ({ r, ...n }))); if (!uses.length) continue;
          const u = uses.find(u => u.call && changed(u.r)) || uses.find(u => u.call) || uses.find(u => changed(u.r)) || uses[0];
          const known = from.file === to.file || files.some(f => f.file === from.file && new RegExp(`import[^;]{0,600}\\b${name}\\b`).test(f.lines.map(l => l.slice(1)).join('\n')));
          out.push({ from: from.i, to: to.i, name, use: { row: u.r, at: u.at }, def: { row: d.r, at: d.r.text.indexOf(name) }, sure: known && !u.dot ? SURE.YES : SURE.NAME_ONLY });
        }
      }
      if (to.path) for (const from of pieces) { if (from === to) continue; const l = rowsOf(from).filter(r => r.text.includes(to.path)), r = l.find(r => !r.comment) ?? l[0]; if (r) out.push({ from: from.i, to: to.i, name: to.path, use: { row: r, at: r.text.indexOf(to.path) }, def: { row: null, at: 0 }, sure: r.comment ? SURE.IN_COMMENT : SURE.YES }); }
    }
    // Two files that name each other: the one that uses the other counts, not the one that only speaks about it in a comment
    return out.filter(l => l.sure !== SURE.IN_COMMENT || !out.some(m => m.from === l.to && m.to === l.from && (m.sure !== SURE.IN_COMMENT || m.from < m.to)));
  };
  const links = { [SHOW.AFTER]: link(SHOW.AFTER), [SHOW.BEFORE]: link(SHOW.BEFORE) }; links[SHOW.BOTH] = links[SHOW.AFTER];
  // the order of the program: a piece stands before the pieces that it uses. Pieces with no link keep their place, after the linked ones
  const L = links[SHOW.AFTER], strong = L.filter(l => l.sure !== SURE.IN_COMMENT), linked = pieces.filter(p => L.some(l => l.from === p.i || l.to === p.i)).map(p => p.i), order = [];
  const left = [...linked]; while (left.length) { const n = left.find(i => !strong.some(l => l.to === i && l.from !== i && left.includes(l.from))) ?? left[0]; order.push(n); left.splice(left.indexOf(n), 1); }
  const alone = pieces.map(p => p.i).filter(i => !linked.includes(i));
  for (const p of pieces) { const keep = Object.values(links).flat().flatMap(l => [l.from === p.i && l.use.row, l.to === p.i && l.def.row]).filter(Boolean); p.see = choose(p.rows, { keep, own: p.owned, isNew: p.isNew, keys: p.keys, about: p.why + ' ' + p.name }); }

  // where a name is made in the other changed files, and which of them use it
  const made = new Map(); for (const d of exact.heads) if (fileOf.has(d.file)) (made.get(d.name) ?? made.set(d.name, []).get(d.name)).push({ ...d, f: fileOf.get(d.file) });
  // The same name can be made in several files. The file that holds the line comes first, then the same file in another copy of the project
  const near = (f, home) => f.file === home.file ? 0 : f.short === home.short ? 1 : 2, far = (f, home) => { const a = (f.file || f.short || '').split('/'), b = (home.file || home.short || '').split('/'); let i = 0; while (i < a.length && a[i] === b[i]) i++; return b.length - i; };
  const definitions = (name, home) => { const l = made.get(name) || [], main = l.filter(d => d.f.what !== 'test' || d.f.file === home.file); return (main.length || home.what !== 'test' ? main : l).sort((a, b) => near(a.f, home) - near(b.f, home) || far(a.f, home) - far(b.f, home)).slice(0, 4); };
  // A function of a shell script: the parser does not read these. It is made in the same script, and never in a file of another language
  const shell = home => /\.(?:ba|z)?sh$/.test(home.file), inScript = (name, home) => {
    const f = fileOf.get(home.file), rows = f?.rows || [], a = rows.findIndex(r => r.n >= 0 && new RegExp(`^\\s*(?:function\\s+)?${name}\\s*\\(\\s*\\)`).test(r.text)); if (a < 0) return null;
    const pad = rows[a].text.match(/^\s*/)[0], z = /\}\s*$/.test(rows[a].text) ? a : rows.findIndex((r, i) => i > a && r.n >= 0 && r.text.trimEnd() === pad + '}'); return z < a ? null : { f, from: rows[a].n, to: rows[z].n };
  };
  // The lines of one definition, with the old lines that stood there. d: { from, to } are its first and its last line in the file as it is now
  const definition = (rows, d) => { const a = rows.findIndex(r => r.n === d.from), z = rows.findLastIndex(r => r.n === d.to); if (a < 0 || z < a) return null; let from = a; while (from > 0 && rows[from - 1].kind === ROW.REMOVED) from--; return { rows: rows.slice(from, z + 1) }; };
  const linkAt = (r, home, name) => r.n >= 0 ? (exact.linksAt(home.file, r.n) || []).find(l => l.name === name) : null, mainAt = t => pieces.find(q => q.id === t.id || q.file === t.file && t.row >= q.from && t.row <= q.to && q.rows.some(r => r.n === t.row));
  return {
    pieces, links, order: [...order, ...alone], linked: order, files,
    names(r, home) {                                            // the names in a line that can be opened, for the piece or file that holds the line
      const out = []; if (home.what === 'text' || home.what === 'data' || r.kind === ROW.JUMP) return out;
      const links = r.n >= 0 ? exact.linksAt(home.file, r.n) : null, open = n => n.name.length > 3 && (n.call || /^[A-Z]/.test(n.name) || /_/.test(n.name)), taken = new Set();
      if (links) { for (const l of links) { const n = { ...l, dot: false }, q = mainAt(l.to); if (taken.has(l.at) || !open(n) || r.text.substr(l.at, l.name.length) !== l.name || l.to.file === home.file && l.to.row === r.n || q && q === home || !q && !fileOf.has(l.to.file)) continue; taken.add(l.at); out.push({ ...n, piece: q ? q.i : null }); } return out.sort((a, b) => a.at - b.at); }
      for (const n of namesIn(r)) {
        if (madeBy(r) === n.name || n.name.length < 4 || (!n.call && !/^[A-Z]/.test(n.name) && !/_/.test(n.name))) continue;
        if (home.makes?.some(d => d.name === n.name)) continue;
        const p = pieces.find(q => q !== home && q.makes.some(d => d.name === n.name)); if (p && n.name.length > 4) { out.push({ ...n, piece: p.i }); continue; }
        if (shell(home)) { const d = inScript(n.name, home); if (d && d.from !== r.n) out.push({ ...n, piece: null }); continue; }
        if (COMMON.has(n.name) || n.dot) continue;   // x.join(): nothing says whose function that is
        if (definitions(n.name, home).length) out.push({ ...n, piece: null });
      }
      for (const q of pieces) if (q !== home && q.path && r.text.includes(q.path)) out.push({ name: q.path, at: r.text.indexOf(q.path), piece: q.i });
      return out.sort((a, b) => a.at - b.at);
    },
    define(name, home, r) {                                     // the lines that make a name, from the files that were changed or read for this task
      const l = linkAt(r, home, name), q = l && mainAt(l.to), f = l && fileOf.get(l.to.file), from = q || f, d = from && definition(from.rows, l.to); if (d) return [{ piece: q ? q.i : null, short: from.short, home: from, file: q ? null : f, sure: l.sure, ...d }];
      const p = pieces.find(q => q !== home && (q.makes.some(d => d.name === name) || q.path === name));
      if (p) return [{ piece: p.i, short: p.short, home: p, file: null, sure: false, rows: p.rows }];
      if (shell(home)) { const d = inScript(name, home), rows = d && definition(d.f.rows, d); return rows ? [{ piece: null, short: d.f.short, home: d.f, file: d.f, sure: true, ...rows }] : []; }
      return definitions(name, home).map(d => ({ piece: null, short: d.f.short, home: d.f, file: d.f, sure: false, ...definition(d.f.rows, d) })).filter(d => d.rows);
    },
    usersOf(p) {                                                // the changed files that use what this piece makes. own: it is the file of the piece itself
      return exact.users(p.i).filter(u => fileOf.has(u.file)).map(u => ({ f: fileOf.get(u.file), get hits() { return this.f.rows.filter(r => u.rows.has(r.n)); }, own: u.file === p.file })).sort((a, b) => b.own - a.own);
    },
    restOf: p => fileOf.get(p.file),
  };
}
