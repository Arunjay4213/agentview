// Gives the view what it draws: the main pieces as whole pieces, every changed file as a whole, and exact links from the parser.
// A line is written as in a comparison: '+' came, '-' went, a space stayed. `n` and `o` say which line of the file after and before it is.
import { lineOf } from './change.js';
import { pairs } from './pieces.js';

const wide = (line, col) => col + 3 * (line.slice(0, col).match(/\t/g) || []).length;   // the view writes a tab as four spaces
const list = text => { const l = text.split('\n'); if (l.length > 1 && !l.at(-1)) l.pop(); return l; };
/** In one changed place first all old lines, then all new ones. */
function writer() {
  const lines = [], n = [], o = [], old = [], now = [], put = (s, a, b) => { lines.push(s); n.push(a); o.push(b); };
  const flush = () => { for (const [t, i] of old.splice(0)) put('-' + t, -1, i); for (const [t, i] of now.splice(0)) put('+' + t, i, -1); };
  return { went: (t, i) => old.push([t, i]), came: (t, i) => now.push([t, i]), stayed: (t, a, b) => { flush(); put(' ' + t, a, b); }, end: () => { flush(); return { lines, n, o }; } };
}
function pieceLines(x) {
  const w = writer(), was = r => lineOf(x.o.file, r.o), now = r => lineOf(x.n.file, r.n);
  for (const r of x.rows) if (r.k === 'same') w.stayed(now(r), r.n, r.o ?? -1); else { if (r.o !== undefined && r.k !== 'add') w.went(was(r), r.o); if (r.n !== undefined && r.k !== 'del') w.came(now(r), r.n); }
  return w.end();
}
/** The server says of each line whether this task wrote it or took it away, so nothing has to be compared here. A line that somebody else changed is shown as it is now. */
function fileLines(f, marks) {
  const a = f.before ? list(f.before) : [], b = f.after ? list(f.after) : [], came = i => marks.came.has(i), went = i => marks.went.has(i), w = writer();
  const A = a.map((t, i) => i).filter(i => !went(i)), B = b.map((t, i) => i).filter(i => !came(i)), same = pairs(A.map(i => a[i]), B.map(i => b[i])).map(([x, y]) => [A[x], B[y]]); let i = 0, j = 0;
  for (const [p, q] of [...same, [a.length, b.length]]) {
    for (; i < p; i++) if (went(i)) w.went(a[i], i);
    for (; j < q; j++) came(j) ? w.came(b[j], j) : w.stayed(b[j], j, -1);
    if (q < b.length) w.stayed(b[q], q, p); i = p + 1; j = q + 1;
  }
  return w.end();
}
const SETTING = /\.(ya?ml|toml|json|ini|cfg|conf|service|lock)$|(^|\/)(Makefile|Dockerfile|CMakeLists\.txt)$/, TEXT = /\.(md|txt|rst|html?|css|svg)$/;

/** main: [{id, say, lines}]. names: how a piece is called. who: (changed piece or file) => who made it. */
export function feed(ch, d, main, names, who) {
  const { ix, oix } = ch, spot = new Map(main.map((m, i) => [m.id, i])), byFile = new Map(), chosen = main.map(m => ch.get(m.id) || (p => ({ id: m.id, p, n: p, o: null, rows: Array.from({ length: p.end - p.start + 1 }, (_, i) => ({ k: 'same', n: p.start + i })) }))(ch.piece(m.id)));
  for (const x of ch.all.values()) (byFile.get(x.p.path) || byFile.set(x.p.path, []).get(x.p.path)).push(x);
  const every = new Set([...d.files, ...d.around].map(f => f.name)), ends = new Map(), end = (x, n) => x.split('/').slice(-n).join('/'); for (const x of every) for (let n = 1; n < 9; n++) ends.set(end(x, n), (ends.get(end(x, n)) || 0) + (x.split('/').length >= n));
  const short = x => { let n = 2; while (n < 8 && ends.get(end(x, n)) > 1 && x.split('/').length > n) n++; return end(x, n); };   // no two files of a task have the same name on the page
  const called = main.map((m, i) => names(chosen[i].n || chosen[i].o)), count = (xs, k) => xs.reduce((n, x) => n + x.rows.filter(r => r.k === 'mod' || r.k === k).length, 0);
  const pieces = main.map((m, i) => {
    const x = chosen[i], p = x.n || x.o, l = pieceLines(x), has = m.lines?.filter(k => l.lines.some(t => t.slice(1).trim().startsWith(k)));
    return { ...l, id: m.id, name: called.filter(n => n === called[i]).length > 1 ? `${called[i]} in ${short(p.path)}` : called[i], made: p.name, file: p.path, short: short(p.path), why: m.say || names(p), total: l.lines.length, whole: true, keys: has?.length > 1 ? has : null, by: who(x), from: p.start, to: p.end, side: x.n ? 'n' : 'o', sig: d.files.find(f => f.name === p.path)?.sig, parsed: !!p.file.toks.n };
  });
  const inMain = new Set(pieces.map(p => p.file));
  const file = (f, what) => { const xs = byFile.get(f.name) || []; let l; const sum = (runs, text) => { const end = text ? list(text).length : Infinity; return runs.reduce((n, [a, k]) => n + Math.max(0, Math.min(a + k, end) - a), 0); }, got = () => l ??= f.unread ? { lines: [' This file is still being read.'], n: [0], o: [-1] } : fileLines(f, ch.marks.get(f.name)); return { file: f.name, short: short(f.name), what, whole: true, add: sum(f.came, f.after), rem: sum(f.went, f.before), by: xs[0] ? who(xs.reduce((a, b) => a.weight > b.weight ? a : b)) : null, get lines() { return got().lines; }, get n() { return got().n; }, get o() { return got().o; } }; };
  const whatOf = f => { const xs = byFile.get(f.name) || []; return inMain.has(f.name) ? 'rest of this file' : f.kind === 'DATA' ? 'data' : f.kind === 'MECHANICAL' || xs.length && xs.every(x => x.quiet) ? 'mechanical' : xs.length && xs.every(x => x.p.test || x.p.code) || /(^|\/)tests?\/|(^|[_.-])test[_.-]/.test(f.name) ? 'test' : TEXT.test(f.name) ? 'text' : SETTING.test(f.name) ? 'setting' : 'other code'; };
  const support = d.files.map(f => file(f, whatOf(f)));
  const read = d.around.map(f => { const l = list(f.text); return { file: f.name, short: short(f.name), what: 'read', whole: true, add: 0, rem: 0, by: null, lines: l.map(t => ' ' + t), n: l.map((_, i) => i), o: l.map((_, i) => i) }; });

  // -- what the parser knows. A target is the whole piece when a name leads to its head, and one line when it leads to a field in it
  const target = (I, l) => { const t = I.pieces.get(l.to), head = l.toRow === t.head || l.toRow === t.show || t.off === t.file.rows[l.toRow] + l.toCol; return { file: t.path, id: l.to, from: head ? t.start : l.toRow, to: head ? t.end : l.toRow, row: l.toRow, kind: head ? t.kind : 'field' }; };
  const say = (I, p, l) => { const line = lineOf(p.file, l.row); return { name: p.file.text.substr(p.file.rows[l.row] + l.col, l.len), at: wide(line, l.col), row: l.row, call: l.call, sure: l.sure, to: target(I, l) }; };
  const seen = new Map(), linksAt = (path, row) => {
    if (!seen.has(path)) { const rows = new Map(), f = ix.files.get(path); if (!f || !f.toks.n) seen.set(path, null); else { for (const p of f.pieces) for (const l of ix.linksFrom(p)) (rows.get(l.row) || rows.set(l.row, []).get(l.row)).push(say(ix, p, l)); seen.set(path, rows); } }
    return seen.get(path)?.get(row) || (seen.get(path) ? [] : null);
  };
  const between = (I, side) => chosen.flatMap((x, i) => {
    const p = x[side]; if (!p || !p.file.toks.n || !I.pieces.has(p.id)) return []; const fresh = new Set(x.rows.filter(r => r.k !== 'same').map(r => r[side])), best = new Map();
    for (const l of I.linksFrom(p)) {
      const j = chosen.findIndex(y => y[side]?.id === l.to); if (j < 0 || j === i) continue; const s = say(I, p, l), k = j + '/' + s.name, rank = 4 * s.sure + 2 * s.call + fresh.has(l.row), was = best.get(k);
      if (!was || rank > was.rank) best.set(k, { ...s, rank, from: i, j });
    }
    const per = new Map(); return [...best.values()].sort((a, b) => b.rank - a.rank).filter(l => { const n = per.get(l.j) || 0; per.set(l.j, n + 1); return n < 2; }).map(l => ({ from: l.from, to: l.j, name: l.name, row: l.row, at: l.at, def: l.to.row, sure: l.sure }));   // two names between two pieces are enough
  });
  const users = i => {   // where a piece is used, apart from the lines that stand in a main piece
    const id = pieces[i].id, out = new Map(); if (!ix.pieces.has(id)) return [];
    for (const l of ch.usedBy(id)) { if (!l.sure || spot.has(l.from)) continue; const f = ix.pieces.get(l.from).path; (out.get(f) || out.set(f, new Set()).get(f)).add(l.row); }
    return [...out].map(([f, rows]) => ({ file: f, rows }));
  };
  const heads = []; for (const p of ix.pieces.values()) if (!p.rest && p.kind !== 'text' && p.name) heads.push({ name: p.name, file: p.path, row: p.head ?? p.start, from: p.start, to: p.end, id: p.id });
  return { pieces, support, mech: [], read, exact: { linksAt, between: { after: between(ix, 'n'), before: between(oix, 'o') }, users, heads } };
}
