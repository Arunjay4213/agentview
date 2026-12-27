// Turns "files before" and "files after" into changed pieces, rows for the before-and-after slider,
// the tests that reach a piece, and the checks. Everything here is counted from the code. No model is asked.
import { cut, langOf } from './cut.js';
import { lex, ID, NOTE, OP, KEY, STR, rowAt, firstToken } from './lex.js';
import { Index } from './links.js';

export const lineOf = (f, r) => f.text.slice(f.rows[r], r + 1 < f.rows.length ? f.rows[r + 1] - 1 : f.text.length);
/** A whole word, also when it holds signs that mean something in a pattern. */
const wordRe = w => new RegExp(`(?<![\\w$])${String(w).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w$])`);
const linesOf = p => { const out = []; for (let r = p.start; r <= p.end; r++) out.push(lineOf(p.file, r)); return out; };

/** The longest common part of two lists, as pairs of positions. */
function common(a, b) {
  let s = 0, n = a.length, m = b.length; const out = [];
  while (s < n && s < m && a[s] === b[s]) { out.push([s, s]); s++; }
  const tail = []; while (n > s && m > s && a[n - 1] === b[m - 1]) { n--; m--; tail.push([n, m]); }
  const A = n - s, B = m - s;
  if (A && B && A * B < 6e6) {
    const w = B + 1, t = new Uint16Array((A + 1) * w);
    for (let i = A - 1; i >= 0; i--) for (let j = B - 1; j >= 0; j--) t[i * w + j] = a[s + i] === b[s + j] ? t[(i + 1) * w + j + 1] + 1 : Math.max(t[(i + 1) * w + j], t[i * w + j + 1]);
    for (let i = 0, j = 0; i < A && j < B;) if (a[s + i] === b[s + j]) { out.push([s + i, s + j]); i++; j++; } else if (t[(i + 1) * w + j] >= t[i * w + j + 1]) i++; else j++;
  }
  return out.concat(tail.reverse());
}
const bits = l => l.match(/[A-Za-z_0-9]+|\s+|[<>=!+*\/-]=|&&|\|\||->|=>|::|[^\sA-Za-z_0-9]/g) || [];
/** One line that became another one: which words stayed, came and went. */
export function wordsOf(a, b) {
  const x = bits(a), y = bits(b), out = []; let i = 0, j = 0, same = 0;
  const put = (k, t) => { if (!t) return; const l = out[out.length - 1]; if (l && l.k === k) l.t += t; else out.push({ k, t }); };
  for (const [p, q] of [...common(x, y), [x.length, y.length]]) { put('del', x.slice(i, p).join('')); put('add', y.slice(j, q).join('')); if (p < x.length || q < y.length) { if (x[p] !== undefined && p < x.length) { put('same', x[p]); if (x[p].trim()) same += x[p].length; } } i = p + 1; j = q + 1; }
  const long = Math.max(a.replace(/\s/g, '').length, b.replace(/\s/g, '').length) || 1; return { parts: out, alike: same / long };
}

/** Rows that hold both versions: {k: same | add | del | mod, o: old row, n: new row, parts}. */
export function rowsFor(o, n) {
  if (!o) return linesOf(n).map((_, i) => ({ k: 'add', n: n.start + i })); if (!n) return linesOf(o).map((_, i) => ({ k: 'del', o: o.start + i }));
  const a = linesOf(o), b = linesOf(n), out = []; let i = 0, j = 0;
  const gap = (p, q) => {
    const dels = [], adds = []; for (let r = i; r < p; r++) dels.push(r); for (let r = j; r < q; r++) adds.push(r);
    let from = 0;
    for (const d of dels) {
      let best = -1, score = dels.length === adds.length ? .38 : .55, w = null; for (let k = from; k < adds.length && k < from + 12; k++) { const x = a[d].trim() && b[adds[k]].trim() ? wordsOf(a[d], b[adds[k]]) : null; if (x && x.alike > score && (x.parts.length < 10 || x.alike > .8)) { score = x.alike; best = k; w = x; } }
      if (best < 0) { out.push({ k: 'del', o: o.start + d }); continue; }
      for (; from < best; from++) out.push({ k: 'add', n: n.start + adds[from] });
      out.push({ k: 'mod', o: o.start + d, n: n.start + adds[best], parts: w.parts }); from = best + 1;
    }
    for (; from < adds.length; from++) out.push({ k: 'add', n: n.start + adds[from] });
  };
  for (const [p, q] of [...common(a, b), [a.length, b.length]]) { gap(p, q); if (p < a.length && q < b.length) out.push({ k: 'same', o: o.start + p, n: n.start + q }); i = p + 1; j = q + 1; }
  return out;
}

const tokensOf = (ix, p) => { const f = p.file; if (!f.toks.n) return []; ix.range(p); const out = []; for (let i = p.a; i < p.b; i++) if (f.toks.kind[i] !== NOTE) out.push(ix.tok(f, i)); return out; };
const FN = p => /^(function|method)$/.test(p.kind);

/** The server knows of each line whether this task wrote it or took it away. A line without such a mark belongs to somebody else, or only stands in another place: it is no change of this task. */
function own(c, marks) {
  const m = marks?.get(c.p.path), was = c.o && marks?.get(c.o.path); if (!m && !was) return;
  const came = r => !m || m.came.has(r), went = r => !was || was.went.has(r);
  c.rows = c.rows.flatMap(r => {
    if (r.k === 'add') return [came(r.n) ? r : { k: 'same', n: r.n }];
    if (r.k === 'del') return went(r.o) ? [r] : [];
    if (r.k !== 'mod') return [r]; const a = came(r.n), b = went(r.o);
    return a && b ? [r] : a ? [{ k: 'add', n: r.n }] : b ? [{ k: 'del', o: r.o }, { k: 'same', n: r.n }] : [{ k: 'same', o: r.o, n: r.n }];
  });
}
const rowsIn = runs => { const s = new Set(); for (const [a, l] of runs || []) for (let i = a; i < a + l; i++) s.add(i); return s; };
export const marksOf = files => new Map(files.map(f => [f.name, { came: rowsIn(f.came), went: rowsIn(f.went) }]));

export class Change {
  constructor(parse) { this.parse = parse; this.after = new Map(); this.cuts = new Map(); }

  async cutOne(path, text) { const c = await this.parse(text, path); c.toks = c.lang ? lex(text, c.lang) : { n: 0, kind: [], from: [], to: [] }; return c; }

  /** files: [[path, text]] after the change; old: {path: text before, or null when the file is new}; gone: paths that were removed. */
  async load(files, old, marks) {
    this.marks = marks;
    const cuts = []; let at = performance.now(); for (const [p, t] of files) { if (performance.now() - at > 30) { await new Promise(r => setTimeout(r)); at = performance.now(); }   // the page must go on answering
      let c = this.cuts.get(p); if (!c || c.text !== t) { c = await this.cutOne(p, t); this.cuts.set(p, c); } else { c.sees = null; for (const x of c.pieces) x.links = x.sig = x.env = x.a = x.lits = x.deep = undefined; } cuts.push(c); }
    const was = []; for (const [p, t] of Object.entries(old)) if (t !== null) was.push(await this.cutOne(p, t));
    this.ix = new Index(cuts); this.old = was; this.oldText = old;   // from here on nothing waits, so the page never sees a half state
    this.oix = new Index(this.old); this.pair(Object.keys(old)); this.back = null; return this;
  }

  /** Finds for each piece its former self, also when it got a new name or moved to another file. */
  pair(paths) {
    const now = [], was = new Map(this.oix.pieces), all = this.all = new Map();
    for (const p of paths) { const f = this.ix.files.get(p); if (f) for (const x of f.pieces) now.push(x); }
    const text = p => linesOf(p).join('\n'), fresh = [];
    for (const n of now) { const o = was.get(n.id); if (!o) { fresh.push(n); continue; } was.delete(n.id); if (text(o) !== text(n)) all.set(n.id, { id: n.id, n, o }); }
    for (const n of fresh) {
      const bag = new Set(tokensOf(this.ix, n)); let best = null, score = .62;
      if (!n.rest && n.kind !== 'text' && bag.size > 8) for (const o of was.values()) { if (o.kind !== n.kind) continue; const b = new Set(tokensOf(this.oix, o)); let k = 0; for (const x of b) if (bag.has(x)) k++; const s = k / Math.max(bag.size, b.size); if (s > score) { score = s; best = o; } }
      if (best) was.delete(best.id); if (n.trivial && !best) continue; all.set(n.id, { id: n.id, n, o: best, moved: !!best });
    }
    for (const o of was.values()) if (!o.trivial) all.set(o.id, { id: o.id, n: null, o });
    for (const c of [...all.values()]) {
      const p = c.n || c.o; c.p = p; c.rows = rowsFor(c.o, c.n); own(c, this.marks); if (!c.rows.some(r => r.k !== 'same' && (r.k === 'del' ? lineOf(c.o.file, r.o) : lineOf(c.n.file, r.n)).trim())) { all.delete(c.id); continue; } c.plus = c.rows.filter(r => r.k === 'add' || r.k === 'mod').length; c.minus = c.rows.filter(r => r.k === 'del' || r.k === 'mod').length;
      c.weight = c.rows.reduce((n, r) => n + (r.k === 'same' ? 0 : Math.min((r.k === 'del' ? lineOf(c.o.file, r.o) : lineOf(c.n.file, r.n)).trim().length, 240) / 45), 0);   // long lines hold more than short ones
      c.what = !c.o ? c.rows.some(r => r.k === 'same' && lineOf(c.n.file, r.n).trim()) ? 'changed' : 'new' : !c.n ? c.rows.length < (c.o.end - c.o.start + 1) * .6 ? 'partly removed' : 'removed' : c.moved ? 'renamed or moved' : 'changed';
      const code = p.file.toks.n && c.o && c.n ? [tokensOf(this.oix, c.o), tokensOf(this.ix, c.n)] : null;
      if (code && code[0].join('\n') === code[1].join('\n')) c.quiet = text(c.o).replace(/\s/g, '') === text(c.n).replace(/\s/g, '') ? 'Only spacing changed.' : 'Only comments changed.';
      else if (p.rest && p.file.toks.n && c.rows.every(r => r.k === 'same' || [c.o && r.o !== undefined ? lineOf(c.o.file, r.o) : '', c.n && r.n !== undefined ? lineOf(c.n.file, r.n) : ''].every(l => /^\s*($|\/\/|#(?!\[)|\*|\/\*|(pub )?(use|mod) |import |from |[\w:, {}*]+[,;]\s*$)/.test(l)))) c.quiet = 'Only imports and comments changed.';
      c.role = c.quiet ? 'quiet' : p.test || p.code ? 'tests' : p.kind === 'text' || p.file.lang === null ? 'documents' : FN(p) ? 'functions' : p.kind === 'type' ? 'types' : 'settings';
    }
  }
  get(id) { return this.all.get(id); }
  piece(id) { return this.ix.pieces.get(id) || this.all.get(id)?.o; }

  /** Who uses a piece: id -> links that end there. */
  usedBy(id) {
    if (!this.back) { this.back = new Map(); for (const p of this.ix.pieces.values()) for (const l of this.ix.linksFrom(p)) { const a = this.back.get(l.to); if (a) a.push(l); else this.back.set(l.to, [l]); } }
    return this.back.get(id) || [];
  }
  /** Tests that lead to a piece through calls, nearest first, with the way there. Links that are guesses stay guesses. */
  tests(id, deep = 6) {
    const seen = new Map([[id, null]]), out = []; let edge = [id];
    for (let d = 0; d < deep && edge.length; d++) {
      const next = [];
      for (const x of edge) for (const l of this.usedBy(x)) {
        if (seen.has(l.from)) continue; const p = this.ix.pieces.get(l.from), to = this.ix.pieces.get(x);
        if (d > 0 && !FN(to) && to.kind !== 'type') continue; if (p.kind === 'type' || p.rest && !p.code) continue;   // a type that only names it does not run it
        if (d > 0 && to.kind === 'type') continue;
        const before = seen.get(x); seen.set(l.from, { l, sure: l.sure && (!before || before.sure) });
        if (p.test) { const way = [l.from]; let c = x; way.push(c); while (seen.get(c)) { c = seen.get(c).l.to; way.push(c); } out.push({ id: l.from, way, sure: seen.get(l.from).sure, d: d + 1 }); } else if (FN(p) || p.kind === 'setting') next.push(l.from);
      }
      edge = next;
    }
    return out.sort((a, b) => b.sure - a.sure || a.d - b.d);
  }

  /** How two pieces are joined: a use of one in the other, or one field or setting that both use. */
  join(a, b) {
    const pa = this.ix.pieces.get(a), pb = this.ix.pieces.get(b); if (!pa || !pb) return null;
    const la = this.ix.linksFrom(pa), lb = this.ix.linksFrom(pb), fresh = (id, r) => { const c = this.get(id); return c ? c.rows.some(x => x.n === r && x.k !== 'same') : false; };
    const best = (ls, id) => ls.sort((x, y) => y.sure - x.sure || fresh(id, y.row) - fresh(id, x.row) || y.call - x.call)[0];
    const ab = best(la.filter(l => l.to === b), a); const ba = best(lb.filter(l => l.to === a), b);
    const pick = ab && ba ? (fresh(a, ab.row) >= fresh(b, ba.row) ? 'ab' : 'ba') : ab ? 'ab' : ba ? 'ba' : '';
    if (pick === 'ab') return { how: 'use', name: this.nameAt(pa, ab), from: { row: ab.row, col: ab.col, len: ab.len }, to: this.spot(pb, ab), sure: ab.sure, why: ab.why };
    if (pick === 'ba') return { how: 'use', name: this.nameAt(pb, ba), from: this.spot(pa, ba), to: { row: ba.row, col: ba.col, len: ba.len }, sure: ba.sure, why: ba.why };
    const near = this.calls(a, b, 2) || this.calls(b, a, 2); if (near) return this.chain(near, a, b);
    let hit = null, rank = -1;
    for (const x of la) for (const y of lb) if (x.to === y.to && x.toRow === y.toRow && x.toCol === y.toCol) { const t = this.ix.pieces.get(x.to); if (FN(t) || t.kind === 'type' && t.off === t.file.rows[x.toRow] + x.toCol) continue; const r = fresh(a, x.row) * 4 + fresh(b, y.row) * 4 + fresh(x.to, x.toRow) * 4 + (x.sure && y.sure) * 2 + (t.off !== t.file.rows[x.toRow] + x.toCol); if (fresh(x.to, x.toRow) && r > rank) { rank = r; hit = { how: 'shared', via: x.to, name: this.nameAt(pa, x), from: { row: x.row, col: x.col, len: x.len }, to: { row: y.row, col: y.col, len: y.len }, sure: x.sure && y.sure, why: `both use ${this.nameAt(pa, x)} of ${t.name}` }; } }
    if (hit) return hit;
    // A class that is named in one piece, and one of its own functions as the other piece.
    const own = la.find(l => pb.owner && this.ix.pieces.get(l.to).kind === 'type' && this.ix.pieces.get(l.to).name === pb.owner && l.sure && this.nameAt(pa, l) === pb.owner);
    if (own) return { how: 'type', name: this.nameAt(pa, own), from: { row: own.row, col: own.col, len: own.len }, to: this.headOf(pb), sure: false, why: `The code names ${pb.owner}. That this runs ${pb.name} is a guess.` };
    const far = this.calls(a, b, 5) || this.calls(b, a, 5) || this.way(a, b); return far ? this.chain(far, a, b) : null;
  }
  headOf(p) { const row = rowAt(p.file.rows, p.off); return { row, col: p.off - p.file.rows[row], len: p.name.length }; }
  /** A connection that needs other pieces in between. */
  chain(ids, a, b) {
    if (ids[0] !== a) ids = [...ids].reverse(); const spot = (id, other) => { const p = this.ix.pieces.get(id), [q, row] = other.split('@'), ls = this.ix.linksFrom(p).filter(l => l.to === q && (row === undefined || l.toRow === +row)), l = ls.find(l => l.sure) || ls[0]; if (l) return { row: l.row, col: l.col, len: l.len, sure: l.sure }; return this.headOf(p); };
    const from = spot(a, ids[1]), to = spot(b, ids[ids.length - 2]); return { how: 'chain', way: ids.slice(1, -1).map(x => { const [q, row] = x.split('@'), f = this.ix.pieces.get(q).file, w = row === undefined ? '' : /^\s*(?:pub(?:\([^)]*\))?\s+)?(\w+)/.exec(lineOf(f, +row))?.[1]; return { id: q, field: w || '' }; }), from, to, sure: true };
  }
  /** The shortest way of calls from a to b, each one sure. */
  calls(a, b, deep) {
    const from = new Map([[a, null]]); let edge = [a];
    for (let d = 0; d < deep && edge.length; d++) { const next = []; for (const x of edge) { const p = this.ix.pieces.get(x); if (!p) continue; for (const l of this.ix.linksFrom(p)) { if (!l.sure || !l.call || from.has(l.to)) continue; from.set(l.to, x); if (l.to === b) { const out = [b]; let c = x; while (c) { out.unshift(c); c = from.get(c); } return out; } next.push(l.to); } } edge = next; }
    return null;
  }
  /** The shortest way between two pieces through other changed pieces. A type counts only through one and the same field or variant,
      so the way follows a value and does not jump from one use of a large type to any other. Steps are written id or id@row. */
  way(a, b, most = 5) {
    const FIELD = (t, row) => t.kind === 'type' && row !== t.show, fresh = (id, row) => this.get(id)?.rows.some(r => r.n === row && r.k !== 'same'), step = at => {
      const [id, row] = at.split('@'), p = this.ix.pieces.get(id), out = []; if (!p) return out;
      if (row !== undefined) { for (const l of this.usedBy(id)) if (l.sure && l.toRow === +row && !l.why.startsWith('a part of')) out.push([l.from, .5]); return out; }
      for (const l of this.ix.linksFrom(p)) if (l.sure) { const t = this.ix.pieces.get(l.to); if (FIELD(t, l.toRow)) { if (fresh(l.to, l.toRow) && !l.why.startsWith('a part of')) out.push([`${l.to}@${l.toRow}`, .5]); } else if (t.kind !== 'type') out.push([l.to, 1]); }
      if (p.kind !== 'type') for (const l of this.usedBy(id)) if (l.sure) out.push([l.from, 1.6]); return out;   // against the direction of a call costs more
    };
    const cost = new Map([[a, 0]]), from = new Map([[a, null]]), done = new Set();
    for (;;) {
      let x = null; for (const [k, c] of cost) if (!done.has(k) && (x === null || c < cost.get(x))) x = k; if (x === null || cost.get(x) > most) return null;
      if (x === b) { const out = []; let c = b; while (c) { out.unshift(c); c = from.get(c); } return out; } done.add(x);
      for (const [y, w] of step(x)) { const q = y.split('@')[0]; if (y !== b && (!this.all.has(q) || this.ix.pieces.get(q).code)) continue; const c = cost.get(x) + w; if (!(cost.get(y) <= c)) { cost.set(y, c); from.set(y, x); } }
    }
  }
  nameAt(p, l) { return p.file.text.substr(p.file.rows[l.row] + l.col, l.len); }
  spot(p, l) { const line = lineOf(p.file, l.toRow), m = /^[\w$]+/.exec(line.slice(l.toCol)); return { row: l.toRow, col: l.toCol, len: m ? m[0].length : 1 }; }

  // -- checks ----------------------------------------------------------------
  callers() {
    const out = [], ix = this.ix, label = id => id.split('#')[1];
    for (const c of this.all.values()) {
      if (!c.o || !c.n || !FN(c.p) || c.p.code) continue; const x = this.oix.sig(c.o), y = ix.sig(c.n); if (!x || !y || x.text === y.text) continue;
      const named = y.params.filter(q => !/^(self|cls|this)$/.test(q.name || '')).map(q => q.name), fresh = y.params.filter(q => !q.own).map(q => q.name).filter(n => /^[\w$]+$/.test(n || '') && !x.params.some(q => q.name === n)); if (!fresh.length) continue; const still = [];
      for (const l of this.usedBy(c.id)) { const f = ix.pieces.get(l.from).file; let i = firstToken(f.toks, f.rows[l.row] + l.col) + 1; if (ix.tok(f, i) === '<') while (i < f.toks.n && ix.tok(f, i) !== '>' && ix.tok(f, i) !== ';') i++, ix.tok(f, i) === '>' && i++; if (ix.tok(f, i) !== '(') continue; const e = ix.close(f, i, ')', '(', 1); const text = f.text.slice(f.toks.from[i], f.toks.to[e]); let given = e > i + 1 ? 1 : 0, d = 0, open = false; for (let k = i + 1; k < e; k++) { const t = ix.tok(f, k); if ('([{'.includes(t)) d++; else if (')]}'.includes(t)) d--; else if (d === 0 && t === ',' && k < e - 1) given++; else if (d === 0 && (t === '...' || t === '**' || t === '*' && /^[(,]$/.test(ix.tok(f, k - 1)))) open = true; }   // a value can also be given by its place
        if (!open && !fresh.some(n => wordRe(n).test(text) || given > named.indexOf(n) && named.indexOf(n) >= 0)) still.push(l); }
      if (still.length) out.push({ kind: 'callers', title: `${label(c.id)} takes ${fresh.length > 1 ? 'new values' : 'a new value'}, ${fresh.length > 1 ? fresh.slice(0, -1).join(', ') + ' and ' : ''}${fresh[fresh.length - 1]}, and ${still.length} ${still.length === 1 ? 'caller does' : 'callers do'} not give it`, say: 'The new value has no default, so these calls no longer fit.', at: still.map(l => ({ id: l.from, row: l.row, guess: !l.sure })), names: [c.id] });
    }
    return out;
  }
}
