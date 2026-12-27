// Finds what a name in one piece means: which other piece it leads to, and how sure that is.
// sure: the code itself says it (an import, the same file, the written type of a value).
// guess: only the names are equal.
import { ID, KEY, STR, OP, NOTE, firstToken, rowAt } from './lex.js';

const COMMON = new Set('read_text write_text read_bytes write_bytes is_file is_dir mkdir unlink resolve exists encode decode splitlines setdefault startswith endswith lower upper group groups search match findall finditer items most_common total_seconds isoformat strftime joinpath glob rglob expect unwrap_or unwrap_or_else map_err and_then ok_or ok_or_else filter_map find_map flat_map as_deref new len get set push pop insert remove iter map filter next clone from into default drop fmt eq hash index run main init close open read write start stop send recv update clear show hide load store value values keys items append extend join split strip replace find add contains sort copy apply call name kind size data text state handle create build parse is_empty as_str as_ref unwrap to_string min max sum mean view shape forward backward print format test setup log exists count abs any all round wait lock put list first last reset exit seek flush resize clamp reshape float int bool position enumerate skip take chain zip rev cloned copied trim lines chars bytes contains_key get_mut or_default entry ok err is_some is_none is_ok is_err then to_owned to_vec as_slice as_ptr as_bytes retain drain swap truncate starts_with ends_with parse splitn split_once groups group match search sub encode decode lower upper title strftime timestamp now sleep cpu cuda to item numpy tolist device dtype unsqueeze squeeze transpose exists mkdir stem glob resolve is_file is_dir read_text write_text loads dumps commit rollback execute fetchall includes concat slice splice reduce some every forEach toString trimStart trimEnd padStart padEnd repeat replaceAll matchAll startsWith endsWith exec shift unshift indexOf lastIndexOf findIndex findLast entries values assign freeze fill flat at charAt charCodeAt codePointAt localeCompare hasOwnProperty then catch finally bind focus blur click closest matches querySelector querySelectorAll getAttribute setAttribute removeAttribute addEventListener removeEventListener dispatchEvent preventDefault stopPropagation stringify now floor ceil pow sqrt random isArray'.split(' '));
const WRAP = new Set(['Option', 'Vec', 'Result', 'HashMap', 'BTreeMap', 'Mutex', 'Iterator', 'Range', 'VecDeque', 'HashSet', 'Receiver', 'Sender', 'list', 'dict', 'tuple', 'set', 'Optional', 'List', 'Dict']);
const CLEAR = new Set(['Box', 'Rc', 'Arc', 'Cow', 'mut', 'dyn', 'const']);

export class Index {
  constructor(files) {
    this.files = new Map(); this.defs = new Map(); this.byOwner = new Map(); this.types = new Map(); this.pieces = new Map(); this.fields = new Map(); this.bound = new Map(); this.crates = new Map();
    for (const f of files) this.add(f);
  }
  add(f) {
    this.files.set(f.path, f); f.top = new Map(); f.imports = null; f.globs = []; f.group = f.lang === 'tsx' || f.lang === 'typescript' ? 'javascript' : f.lang;
    for (const p of f.pieces) {
      this.pieces.set(p.id, p); p.file = f; p.env = null;
      for (const n of p.names) {
        const d = { p, name: n.name, off: n.off, kind: n.kind, owner: n.owner };
        push(this.defs, n.name, d); if (n.owner) push(this.byOwner, n.owner + '.' + n.name, d); else if (p.kind !== 'macro use') push(f.top, n.name, d);
        if (n.kind === 'type') push(this.types, n.name, d);
      }
    }
    if (f.lang === 'rust') { const m = /^(.*?)([^/]+)\/src\/(.*)$/.exec(f.path); if (m) { f.crate = m[2].replace(/-/g, '_'); f.root = m[1] + m[2] + '/src/'; f.mod = m[3].replace(/\.rs$/, '').split('/').filter(s => s !== 'mod'); if (/^(lib|main)$/.test(f.mod.join('/'))) f.mod = []; this.crates.set(f.crate, f.root); } else { f.root = ''; f.mod = []; } }
  }
  tok(f, i) { return i < 0 || i >= f.toks.n ? '' : f.text.slice(f.toks.from[i], f.toks.to[i]); }
  range(p) { if (p.a === undefined) { const f = p.file; p.a = firstToken(f.toks, f.rows[p.start]); p.b = p.end + 1 < f.rows.length ? firstToken(f.toks, f.rows[p.end + 1]) : f.toks.n; } return p; }

  // -- types ------------------------------------------------------------------
  /** The first type of this project in the tokens a..b, and whether it is wrapped in a list or an option. */
  typeIn(f, a, b) {
    let wrapped = false, best = null;
    for (let i = a; i < b; i++) {
      const k = f.toks.kind[i], t = this.tok(f, i);
      if (t === 'Self' && k === KEY) return { name: 'Self', wrapped };
      if (k !== ID || this.tok(f, i + 1) === '::') continue;
      if (WRAP.has(t)) { wrapped = true; continue; } if (CLEAR.has(t)) continue;
      if (this.types.has(t)) { best = t; break; }
    }
    return best ? { name: best, wrapped } : null;
  }
  typeDef(name, f) { const ds = this.types.get(name); if (!ds) return null; const g = ds.filter(d => d.p.file.group === f.group); return g.find(d => d.p.file === f) || (g.length === 1 ? g[0] : this.pick(name, f, g)); }
  pick(name, f, ds) { const im = this.importsOf(f).get(name); if (im) { const d = this.fromImport(f, im); if (d && d.p) return d; } return near(ds, f); }
  close(f, i, open, shut, step = -1) { let d = 0; for (let n = 0; i >= 0 && i < f.toks.n && n < 4000; i += step, n++) { const t = f.toks.kind[i] === OP ? this.tok(f, i) : ''; if (t === shut) d++; else if (t === open && --d === 0) return i; } return -1; }

  /** Parameters and return type of a function piece. */
  sig(p) {
    if (p.sig !== undefined) return p.sig; this.range(p); const f = p.file; let i = firstToken(f.toks, p.off) + 1;
    if (this.tok(f, i) === '<') { let d = 0; for (; i < p.b; i++) { const t = this.tok(f, i); if (t === '<') d++; else if (t === '>') { if (--d === 0) { i++; break; } } } }
    while (i < p.b && this.tok(f, i) !== '(' && this.tok(f, i) !== '{') i++;
    if (this.tok(f, i) !== '(') return p.sig = null;
    const end = this.close(f, i, ')', '(', 1); if (end < 0) return p.sig = null;
    const params = []; let a = i + 1, d = 0;
    for (let j = i + 1; j <= end; j++) {
      const t = f.toks.kind[j] === OP ? this.tok(f, j) : '';
      if ('([{<'.includes(t) && t) d++; else if (')]}>'.includes(t) && t && j < end) d--;
      if ((t === ',' && d === 0) || j === end) { if (j > a) params.push(this.param(f, a, j)); a = j + 1; }
    }
    let ret = null;
    if (f.group === 'cuda') ret = this.typeIn(f, this.firstOfHead(p), firstToken(f.toks, p.off));
    else { let j = end + 1; if (this.tok(f, j) === '->' || this.tok(f, j) === ':') { const s = j + 1; while (j < p.b && !['{', 'where', ';'].includes(this.tok(f, j)) && !(f.group === 'python' && this.tok(f, j) === ':' )) j++; ret = this.typeIn(f, s, j); } }
    if (ret && ret.name === 'Self') ret = { name: p.owner, wrapped: ret.wrapped };
    return p.sig = { params, ret, from: f.toks.from[i], to: f.toks.to[end], text: f.text.slice(f.toks.from[i], f.toks.to[end]).replace(/\s+/g, ' ').replace(/,? \)/g, ')').replace(/\( /g, '(') };
  }
  firstOfHead(p) { return firstToken(p.file.toks, p.file.rows[p.head]); }
  param(f, a, b) { let own = false; for (let k = a; k < b; k++) if (['=', '?'].includes(this.tok(f, k))) own = true; return { ...this.paramOf(f, a, b), own }; }   // own: it has a value of its own, so a call can leave it out
  paramOf(f, a, b) {
    if (f.group === 'cuda') { let j = b - 1; for (let k = a; k < b; k++) if (this.tok(f, k) === '=') { j = k - 1; break; } while (j > a && f.toks.kind[j] !== ID) j--; return { name: this.tok(f, j), type: this.typeIn(f, a, j) }; }
    let j = a; while (j < b && f.toks.kind[j] !== ID && this.tok(f, j) !== 'self') j++;
    let c = a; while (c < b && this.tok(f, c) !== ':') c++;
    const names = []; for (let k = a; k < Math.min(c, b); k++) if (f.toks.kind[k] === ID) names.push(this.tok(f, k));
    return { name: this.tok(f, j), names, type: c < b ? this.typeIn(f, c + 1, b) : null };
  }

  /** Names that belong to this piece alone, with their types where the code gives them. */
  envOf(p) {
    if (p.env) return p.env; this.range(p); const f = p.file, env = p.env = new Map(), T = i => this.tok(f, i), isId = i => f.toks.kind[i] === ID;
    if (p.rest || p.kind === 'text') return env;
    const fn = /function|method|test/.test(p.kind);
    if (fn && p.off >= 0 && (f.group !== 'javascript' || p.kind !== 'test')) { const s = this.sig(p); if (s) for (const q of s.params) { for (const n of q.names || [q.name]) env.set(n, null); if (q.name) env.set(q.name, q.type); } }
    if (!fn && f.group === 'rust') return env;
    for (let i = p.a; i < p.b; i++) {
      const t = T(i);
      if (f.group === 'rust') {
        if (t === 'let') {
          let j = i + 1; const names = []; let type = null, eq = -1, d = 0;
          for (; j < p.b; j++) { const u = T(j); if ('([{'.includes(u) && f.toks.kind[j] === OP) d++; if (')]}'.includes(u) && f.toks.kind[j] === OP) d--; if (u === '=' || u === ';' || u === 'in') { eq = u === '=' ? j : -1; break; } if (u === ':' && d === 0) { let e = j; while (e < p.b && T(e) !== '=' && T(e) !== ';') e++; type = this.typeIn(f, j + 1, e); eq = T(e) === '=' ? e : -1; break; } if (isId(j) && !/^[A-Z]/.test(u) && T(j + 1) !== '::' && T(j + 1) !== '(') names.push(u); }
          if (!type && eq > 0 && names.length === 1) { let e = eq + 1, dd = 0; for (; e < p.b; e++) { const u = f.toks.kind[e] === OP ? T(e) : ''; if ('([{'.includes(u) && u) { if (u === '{' && dd === 0 && !isTypeName(T(e - 1))) break; dd++; } else if (')]}'.includes(u) && u) { if (dd === 0) break; dd--; } else if (dd === 0 && (u === ';' || u === '&&')) break; else if (dd === 0 && T(e) === 'else') break; } type = this.typeOf(p, e, eq + 1); }
          for (const n of names) env.set(n, names.length === 1 ? type : null);
        } else if (t === '|' || t === '||') { if (t === '|' && /[(,={]|move|return/.test(T(i - 1))) { let j = i + 1; while (j < p.b && T(j) !== '|' && j - i < 40) { if (isId(j) && T(j - 1) !== ':' && T(j - 1) !== '&' || isId(j) && T(j - 1) === '&') env.has(T(j)) || env.set(T(j), T(j + 1) === ':' ? this.typeIn(f, j + 2, j + 5) : null); j++; } i = j; } }
        else if (t === 'for') { let j = i + 1; while (j < p.b && T(j) !== 'in' && j - i < 20) { if (isId(j)) env.set(T(j), null); j++; } }
        else if (t === '=>' ) { let j = i - 1, n = 0; while (j > p.a && n++ < 40 && !(T(j) === '}' && n > 1) && T(j) !== '=>' && T(j) !== 'match') { if (T(j) === ',' && this.depthTop(f, j, i)) break; if (isId(j) && !/^[A-Z]/.test(T(j)) && !'::.('.includes(T(j + 1)) && T(j - 1) !== '.' && T(j - 1) !== '::' && T(j + 1) !== ':' && !env.has(T(j))) env.set(T(j), null); if (T(j) === 'if') { const s = []; for (let k = j; k < i; k++) if (isId(k)) s.push(T(k)); } j--; } }
      } else if (f.group === 'python') {
        if (isId(i) && T(i + 1) === '=' && T(i - 1) !== '.' && this.parens(f, p, i) === 0) { let e = i + 2; if (!env.has(T(i))) env.set(T(i), this.pyType(p, e)); }
        else if (isId(i) && T(i + 1) === ',' && T(i - 1) !== '.' && this.parens(f, p, i) === 0 && this.lineHasAssign(f, i)) { if (!env.has(t)) env.set(t, null); }
        else if (isId(i) && T(i - 1) === ',' && T(i + 1) === '=' && !env.has(t)) env.set(t, null);
        else if (t === 'for' || t === 'as' || t === 'lambda') { let j = i + 1; while (j < p.b && T(j) !== 'in' && T(j) !== ':' && j - i < 16) { if (isId(j) && !env.has(T(j))) env.set(T(j), null); if (t === 'as') break; j++; } }
        else if (t === 'def' && i > firstToken(f.toks, f.rows[p.head]) + 1 && isId(i + 1)) env.set(T(i + 1), null);
      } else if (f.group === 'javascript') {
        if ((t === 'const' || t === 'let' || t === 'var') && i > p.a + 1) { let j = i + 1, d = 0; for (; j < p.b && j - i < 200; j++) { const u = T(j); if (u === ';' || u === 'of' || u === 'in') break; if (f.toks.kind[j] === OP && '([{'.includes(u)) d++; if (f.toks.kind[j] === OP && ')]}'.includes(u)) d--; if (isId(j) && (T(j - 1) === ',' || T(j - 1) === t || T(j - 1) === '[' || T(j - 1) === '{' || T(j - 1) === '...') && (/^[=,\]}]$/.test(T(j + 1)) || T(j + 1) === ';' || T(j + 1) === 'of' || T(j + 1) === 'in')) env.has(T(j)) || env.set(T(j), T(j + 1) === '=' && T(j + 2) === 'new' ? { name: T(j + 3) } : null); if (d < 0) break; } }
        else if (t === '=>') { if (isId(i - 1)) env.set(T(i - 1), null); else if (T(i - 1) === ')') { const o = this.close(f, i - 1, '(', ')'); for (let j = o; j < i && o > 0; j++) if (isId(j) && /[(,{[]/.test(T(j - 1))) env.set(T(j), null); } }
        else if (t === 'function' && T(i + 1) === '(') { for (let j = i + 2; j < p.b && T(j) !== ')'; j++) if (isId(j)) env.set(T(j), null); }
        else if (t === 'catch' && T(i + 1) === '(') env.set(T(i + 2), null);
      } else if (f.group === 'cuda') {
        if (isId(i) && /^(=|;|\[|\{|\(|,|:)$/.test(T(i + 1)) && (isId(i - 1) || /^(\*|&|>|int|float|size_t|bool|auto|char|double|const|unsigned|long)$/.test(T(i - 1))) && T(i - 2) !== '.' && T(i - 2) !== '::' && i > firstToken(f.toks, p.off < 0 ? 0 : p.off)) { let j = i - 1; while (j > p.a && /^[*&]$/.test(T(j))) j--; if (isId(j) || f.toks.kind[j] === KEY || T(j) === '>') { if (!env.has(t)) env.set(t, isId(j) && this.types.has(T(j)) ? { name: T(j) } : null); } }
      }
    }
    return env;
  }
  depthTop(f, j, i) { let d = 0; for (let k = i - 1; k > j; k--) { const t = f.toks.kind[k] === OP ? this.tok(f, k) : ''; if (t && ')]}'.includes(t)) d++; else if (t && '([{'.includes(t)) d--; } return d === 0; }
  parens(f, p, i) { if (p.deep === undefined) { p.deep = new Int8Array(p.b - p.a + 1); let d = 0; for (let k = p.a; k < p.b; k++) { const t = f.toks.kind[k] === OP ? this.tok(f, k) : ''; if (t && ')]}'.includes(t)) d--; p.deep[k - p.a] = d; if (t && '([{'.includes(t)) d++; } } return p.deep[i - p.a]; }
  lineHasAssign(f, i) { const r = rowAt(f.rows, f.toks.from[i]); const l = f.text.slice(f.rows[r], r + 1 < f.rows.length ? f.rows[r + 1] : undefined); return /^\s*[\w, ()*]+=[^=]/.test(l); }
  pyType(p, i) { const f = p.file; let name = null, j = i; while (f.toks.kind[j] === ID) { name = this.tok(f, j); if (this.tok(f, j + 1) !== '.') break; j += 2; } if (name && this.tok(f, j + 1) === '(') { if (this.types.has(name)) return { name }; const d = j === i && f.top.get(name); if (d && /function/.test(d[0].kind)) { const s = this.sig(d[0].p); return s && s.ret; } } if (name && this.tok(f, j + 1) === 'or') return this.pyType(p, j + 2); return null; }

  /** The type of the expression that ends before token e (Rust, Python and C++ chains such as a.b(c).d). */
  typeOf(p, e, stop = p.a, deep = 0) {
    const f = p.file, T = i => this.tok(f, i); let i = e - 1; if (deep > 12 || i < stop) return null;
    if (T(i) === '?') return clear(this.typeOf(p, i, stop, deep + 1));
    if (T(i) === '}') { const o = this.close(f, i, '{', '}'); const t = T(o - 1); return o > stop && isTypeName(t) ? { name: t === 'Self' ? p.owner : t } : null; }
    if (T(i) === ']') { const o = this.close(f, i, '[', ']'); return o > stop ? clear(this.typeOf(p, o, stop, deep + 1)) : null; }
    if (T(i) === ')') {
      const o = this.close(f, i, '(', ')'); if (o <= stop - 1 || o < 0) return null; let n = o - 1; if (T(n) === '>') { while (n > stop && T(n) !== '<') n--; n -= 2; }
      if (f.toks.kind[n] !== ID) return n < stop || f.toks.kind[n] === OP ? this.typeOf(p, i, o + 1, deep + 1) : null;
      const name = T(n);
      if (T(n - 1) === '.') { const r = this.typeOf(p, n - 1, stop, deep + 1); if (['clone', 'as_ref', 'as_mut', 'borrow', 'borrow_mut', 'unwrap', 'expect', 'unwrap_or_default', 'lock', 'iter', 'to_owned'].includes(name)) return name === 'unwrap' || name === 'expect' ? clear(r) : r; const m = r && this.method(r.name, name, f); const s = m && this.sig(m.p); return s ? s.ret : null; }
      const d = this.resolve(p, n); if (!d || !d.p) return null; if (d.p.kind === 'type') return { name: d.p.name }; const s = /function|method/.test(d.p.kind) && this.sig(d.p); return s ? s.ret : null;
    }
    if (f.toks.kind[i] !== ID && T(i) !== 'self' && T(i) !== 'this') return null;
    const name = T(i);
    if (name === 'self' || name === 'this') return p.owner ? { name: p.owner } : null;
    if (T(i - 1) === '.' || T(i - 1) === '->') { const r = this.typeOf(p, i - 1, stop, deep + 1); const fd = r && this.field(r.name, name, f); return fd ? fd.type : null; }
    if (T(i - 1) === '::') return null;
    return this.envOf(p).get(name) || (f.top.get(name)?.[0].kind === 'setting' ? null : null);
  }
  method(type, name, f) { const ds = (this.byOwner.get(type + '.' + name) || []).filter(d => d.p.file.group === f.group); if (ds.length) return near(ds, f); const t = this.typeDef(type, f); if (t && t.p.of && t.p.of !== type) return this.method(t.p.of.split('.').pop(), name, f); return null; }

  /** Fields and variants of a type: name -> {row, type}. */
  fieldsOf(d) {
    const p = d.p, key = p.id + '/' + d.name; let m = this.fields.get(key); if (m) return m; this.fields.set(key, m = new Map()); this.range(p); const f = p.file, T = i => this.tok(f, i);
    if (f.group === 'python') {
      for (let i = p.a; i < p.b; i++) if (f.toks.kind[i] === ID && (T(i + 1) === ':' || T(i + 1) === '=') && this.parens(f, p, i) === 0 && firstOfRow(f, i)) { let e = i + 2; const r = rowAt(f.rows, f.toks.from[i]); while (e < p.b && rowAt(f.rows, f.toks.from[e]) === r) e++; m.set(T(i), { row: r, off: f.toks.from[i], type: this.typeIn(f, i + 2, e) }); }
      const init = this.byOwner.get(d.name + '.__init__')?.find(x => x.p.file === f)?.p;
      if (init) { this.range(init); for (let i = init.a; i < init.b; i++) if (T(i) === 'self' && T(i + 1) === '.' && /^[=,:]$/.test(T(i + 3)) && !m.has(T(i + 2))) m.set(T(i + 2), { row: rowAt(f.rows, f.toks.from[i + 2]), off: f.toks.from[i + 2], p: init, type: T(i + 3) === '=' ? this.pyType(init, i + 4) || (f.toks.kind[i + 4] === ID && this.envOf(init).get(T(i + 4))) || null : null }); }
      return m;
    }
    let i = firstToken(f.toks, d.off) + 1; while (i < p.b && T(i) !== '{' && T(i) !== '(' && T(i) !== ';') i++; let dd = 0;
    for (; i < p.b; i++) {
      const t = f.toks.kind[i] === OP ? T(i) : ''; if ('([{'.includes(t) && t) dd++; else if (')]}'.includes(t) && t) { if (--dd === 0) break; }
      else if (dd === 1 && f.toks.kind[i] === ID) {
        if (f.group === 'cuda') { if (/^[;=[,}]$/.test(T(i + 1))) { let j = i - 1; while (j > p.a && !/^[;{}:]$/.test(T(j))) j--; m.set(T(i), { row: rowAt(f.rows, f.toks.from[i]), off: f.toks.from[i], type: this.typeIn(f, j + 1, i) }); } }
        else if (T(i + 1) === ':') { let e = i + 2, x = 0; for (; e < p.b; e++) { const u = f.toks.kind[e] === OP ? T(e) : ''; if ('([{<'.includes(u) && u) x++; else if (')]}>'.includes(u) && u) { if (x === 0) break; x--; } else if (u === ',' && x === 0) break; } m.set(T(i), { row: rowAt(f.rows, f.toks.from[i]), off: f.toks.from[i], type: this.typeIn(f, i + 2, e) }); i = e - 1; }
        else if (/^[({,}=]$/.test(T(i + 1)) && /^[{,\]]$/.test(T(prior(f, i)))) m.set(T(i), { row: rowAt(f.rows, f.toks.from[i]), off: f.toks.from[i], type: null, variant: true });
      }
    }
    return m;
  }
  field(type, name, f) { const d = this.typeDef(type, f); if (!d) return null; const x = this.fieldsOf(d).get(name); if (x) return { ...x, p: x.p || d.p }; return d.p.of && d.p.of !== type ? this.field(d.p.of.split('.').pop(), name, f) : null; }

  // -- imports ----------------------------------------------------------------
  importsOf(f) {
    if (f.imports) return f.imports; const m = f.imports = new Map(), T = i => this.tok(f, i);
    if (f.lang === 'rust') {
      const tree = (i, segs) => {   // returns the token after this tree
        for (;;) {
          const t = T(i);
          if (t === '{') { i++; while (T(i) !== '}' && T(i)) { i = tree(i, segs); if (T(i) === ',') i++; } return i + 1; }
          if (t === '*') { f.globs.push(segs); return i + 1; }
          if (T(i + 1) === '::') { segs = [...segs, t]; i += 2; continue; }
          let name = t, full = t === 'self' ? segs : [...segs, t]; if (t === 'self') name = segs[segs.length - 1]; i++; if (T(i) === 'as') { name = T(i + 1); i += 2; } m.set(name, { path: full }); return i;
        }
      };
      for (let i = 0; i < f.toks.n; i++) if (f.toks.kind[i] === KEY && T(i) === 'use') i = tree(i + 1, []);
    } else if (f.lang === 'python') {
      for (let i = 0; i < f.toks.n; i++) {
        if (f.toks.kind[i] !== KEY) continue; const t = T(i);
        if (t === 'from' && T(i - 1) !== 'yield') { let j = i + 1, dots = 0; const segs = []; while (T(j) === '.') { dots++; j++; } while (j < f.toks.n && T(j) !== 'import' && j - i < 24) { if (T(j) !== '.') segs.push(T(j)); j++; } if (T(j) !== 'import') continue; j++; const past = k => { while (f.toks.kind[k] === NOTE) k++; return k; }; if (T(j) === '(') j++; for (;;) { j = past(j); const n = T(j); if (n === '*') { f.globs.push({ dots, segs }); break; } if (f.toks.kind[j] !== ID) break; let as = n; if (T(j + 1) === 'as') { as = T(j + 2); j += 2; } m.set(as, { dots, segs, item: n }); j = past(j + 1); if (T(j) === ',') j++; else break; } i = j - 1; }
        else if (t === 'import') { let j = i + 1; for (;;) { const segs = []; while (f.toks.kind[j] === ID) { segs.push(T(j)); j++; if (T(j) === '.') j++; else break; } if (!segs.length) break; if (T(j) === 'as') { m.set(T(j + 1), { dots: 0, segs }); j += 2; } else if (segs.length === 1) m.set(segs[0], { dots: 0, segs }); if (T(j) === ',') j++; else break; } i = j - 1; }
      }
    } else if (f.group === 'javascript') {
      for (let i = 0; i < f.toks.n; i++) if (f.toks.kind[i] === KEY && (T(i) === 'import' || T(i) === 'export')) {
        let j = i + 1; const got = []; while (j < f.toks.n && j - i < 200 && f.toks.kind[j] !== STR && T(j) !== ';' && T(j) !== '(' && T(j) !== '=') { if (f.toks.kind[j] === ID || T(j) === 'default') { if (T(j + 1) === 'as') { got.push([T(j + 2), T(j)]); j += 2; } else got.push([T(j), T(j - 1) === ',' || T(j - 1) === '{' ? T(j) : 'default']); } else if (T(j) === '*' && T(j + 1) === 'as') { got.push([T(j + 2), '*']); j += 2; } j++; }
        if (f.toks.kind[j] === STR && T(j - 1) === 'from') { const from = T(j).slice(1, -1); for (const [as, item] of got) m.set(as, { from, item }); i = j; }
      }
    }
    return m;
  }
  rustFile(root, segs) { const b = root + segs.join('/'); return this.files.get(b + '.rs') || this.files.get(b + '/mod.rs') || (segs.length === 0 && (this.files.get(root + 'lib.rs') || this.files.get(root + 'main.rs'))) || null; }
  /** A Rust path such as crate::layout::compute: {file} for a module, or a definition. */
  rustPath(f, segs, deep = 0) {
    if (deep > 8 || !segs.length) return null; let [h, ...rest] = segs, at = null;
    const mod = (root, mods, rest) => { let file = this.rustFile(root, mods); if (!file && mods.length === 0) file = this.files.get(root + 'lib.rs') || this.files.get(root + 'main.rs'); let i = 0; while (i < rest.length) { const g = this.rustFile(root, [...mods, ...rest.slice(0, i + 1)]); if (!g) break; file = g; i++; } return this.inFile(file, rest.slice(i), deep); };
    if (h === 'crate') return f.root ? mod(f.root, [], rest) : null;
    if (h === 'self') return mod(f.root, f.mod, rest);
    if (h === 'super') { let up = f.mod; if (rest[0] === '*') return { file: f }; const local = rest.length && f.top.has(rest[0]) ? { d: f.top.get(rest[0])[0] } : null; if (local && rest.length === 1) return hit(local.d); return mod(f.root, up.slice(0, -1), rest); }
    if (this.crates.has(h)) return mod(this.crates.get(h), [], rest);
    const im = this.importsOf(f).get(h); if (im && im.path[0] !== h) return this.rustPath(f, [...im.path, ...rest], deep + 1);
    const child = this.rustFile(f.root, [...f.mod, h]); if (child && f.root) return this.inFile(child, rest, deep);
    if (im && this.crates.has(im.path[0])) return this.rustPath(f, [...im.path, ...rest], deep + 1);
    return this.inFile(f, segs, deep, true);
  }
  /** What the names in rest mean inside a file. */
  inFile(file, rest, deep, local) {
    if (!file) return null; if (!rest.length) return { file };
    const [n, ...more] = rest, ds = file.top.get(n);
    if (ds) { const d = ds.find(x => !x.p.code) || ds[0]; if (!more.length) return hit(d); if (d.kind === 'type') { const m = this.method(n, more[0], file); if (m) return hit(m); const v = this.fieldsOf(d).get(more[0]); if (v) return { p: d.p, row: v.row, off: v.off }; return { ...hit(d), loose: true }; } }
    if (file.pieces.some(p => p.module === n)) return this.inFile(file, more, deep + 1);
    if (!local) { const im = this.importsOf(file).get(n); if (im && im.path && deep < 8) return this.rustPath(file, [...im.path, ...more], deep + 1); }
    for (const g of file.lang === 'rust' && (this.importsOf(file), file.globs) || []) { if (deep > 6 || g[0] === 'super' && g.length === 1) continue; const r = this.rustPath(file, [...g, ...rest], deep + 3); if (r && !r.loose) return r; }
    return null;
  }
  pyFile(f, { dots, segs }) {
    if (dots) { const base = f.path.split('/').slice(0, -dots); const b = [...base, ...segs].join('/'); return this.files.get(b + '.py') || this.files.get(b + '/__init__.py') || null; }
    const tail = segs.join('/'); let best = null, score = -1;
    for (const p of (this.pyTails ||= [...this.files.keys()].filter(x => x.endsWith('.py')))) if (p === tail + '.py' || p.endsWith('/' + tail + '.py') || p.endsWith('/' + tail + '/__init__.py')) { const s = shared(p, f.path); if (s > score) { score = s; best = p; } }
    return best && this.files.get(best);
  }
  fromImport(f, im, deep = 0) {
    if (!im) return null;
    if (im.path) return this.rustPath(f, im.path);
    if (im.from !== undefined) {
      if (im.from[0] !== '.') return null; const segs = f.path.split('/').slice(0, -1); for (const s of im.from.split('/')) { if (s === '..') segs.pop(); else if (s !== '.') segs.push(s); }
      const b = segs.join('/'), g = this.files.get(b) || this.files.get(b.replace(/\.js$/, '.ts')) || this.files.get(b + '.ts') || this.files.get(b + '.tsx') || this.files.get(b + '.js') || this.files.get(b + '/index.ts') || this.files.get(b + '/index.js');
      if (!g) return null; if (im.item === '*') return { file: g }; const d = g.top.get(im.item); if (d) return hit(d[0]); const again = deep < 4 && this.importsOf(g).get(im.item); return again ? this.fromImport(g, again, deep + 1) : null;
    }
    const g = this.pyFile(f, im);
    if (!im.item) return g ? { file: g } : null;
    if (g) { const d = g.top.get(im.item); if (d) return hit(d[0]); const again = deep < 4 && this.importsOf(g).get(im.item); if (again) return this.fromImport(g, again, deep + 1); }
    const sub = this.pyFile(f, { dots: im.dots, segs: [...im.segs, im.item] }); return sub ? { file: sub } : null;
  }
  /** Files that a C++ file can see through #include. */
  seen(f) {
    if (f.sees) return f.sees; const s = f.sees = new Set([f]);
    for (const m of f.text.matchAll(/^\s*#\s*include\s+"([^"]+)"/gm)) { const segs = f.path.split('/').slice(0, -1); for (const x of m[1].split('/')) x === '..' ? segs.pop() : segs.push(x); let g = this.files.get(segs.join('/')); if (!g) { const c = [...this.files.keys()].filter(p => p.endsWith('/' + m[1])); if (c.length === 1) g = this.files.get(c[0]); } if (g) for (const x of this.seen(g)) s.add(x); }
    return s;
  }

  // -- one name ---------------------------------------------------------------
  /** What token i of piece p means: {p: piece, row, off, sure, why} or null. */
  resolve(p, i) {
    const f = p.file, T = j => this.tok(f, j), name = T(i), before = T(i - 1), after = T(i + 1), call = after === '(' || (after === '::' && T(i + 2) === '<') || (after === '<' && f.group === 'cuda');
    const sure = (d, why) => d && d.p ? { p: d.p, row: d.row ?? rowAt(d.p.file.rows, d.off), off: d.off, sure: true, why } : null;
    const guess = (ds, why) => { ds = ds.filter(d => d.p !== p); if (!ds.length) return null; const d = near(ds, f); return { p: d.p, row: rowAt(d.p.file.rows, d.off), off: d.off, sure: false, why: ds.length > 1 ? `${ds.length} pieces have the name ${name}. This is the nearest one.` : why }; };
    const member = before === '.' || before === '->' || before === '?.';
    if (member) {
      if ((f.group === 'python' || f.group === 'javascript') && T(i - 3) === '.' && f.toks.kind[i - 2] === ID) { let j = i - 2; while (T(j - 1) === '.' && f.toks.kind[j - 2] === ID) j -= 2; const im = !this.envOf(p).has(T(j)) && this.importsOf(f).get(T(j)); if (im && !this.fromImport(f, im)) return null; }   // os.path.exists belongs to a library
      if (f.group === 'python' || f.group === 'javascript') { const base = T(i - 2); if (f.toks.kind[i - 2] === ID && T(i - 3) !== '.' && !this.envOf(p).has(base)) { const im = this.importsOf(f).get(base), r = im && this.fromImport(f, im); if (r && r.file) { const d = r.file.top.get(name); if (d) return sure(hit(d[0]), `${base} is imported in this file`); const again = this.importsOf(r.file).get(name); const x = again && this.fromImport(r.file, again); if (x && x.p) return sure(x, `${base} is imported in this file`); if (r.file.lang === 'python' || r.file.group === 'javascript') return null; } if (r && r.p && r.p.kind === 'type') { const m = this.method(r.p.name, name, f); if (m) return sure(m.off !== undefined ? hit(m) : m, `a method of ${r.p.name}`); } if (im && !r) return null; } }
      const t = this.typeOf(p, i - 1);
      if (t) {
        const ds = this.typeDef(t.name, f), as = t.wrapped ? null : true, how = T(i - 2) === 'self' ? `part of ${t.name}` : `the value is a ${t.name}`;
        if (call) { const m = this.method(t.name, name, f); if (m) return as ? sure(m, how) : guess([m], 'The name fits, but the value stands inside another type.'); }
        const x = this.field(t.name, name, f); if (x) return sure(x, how);
        if (ds && !t.wrapped) return null;
      }
      if (call && !COMMON.has(name)) { const ds = (this.defs.get(name) || []).filter(d => (d.owner || f.group !== 'rust') && d.p.file.group === f.group && d.kind !== 'type' && !(d.p.code && !p.code)); const m = ds.filter(d => d.owner); if (m.length && m.length < 5) return guess(m, 'Only the names are equal.'); if (f.group === 'python') { const b = this.bindings().get(name); if (b) return guess(b, 'Only the names are equal: the binding to C++ offers this name.'); } }
      if (!call && f.group === 'rust' && name.includes('_') && !COMMON.has(name)) { const ds = this.fieldNames().get(name); if (ds && ds.length < 3) return guess(ds.map(x => ({ p: x.p, off: x.off })), 'Only the names are equal.'); }
      return null;
    }
    if (f.lang === 'rust') {
      if (before === '::') {
        const segs = [name]; let j = i - 1; while (T(j) === '::') { j--; if (T(j) === '>') return null; segs.unshift(T(j)); j--; }
        if (segs[0] === 'Self') segs[0] = p.owner; const r = this.rustPath(f, segs); if (r && r.p) return sure(r, segs.length > 1 ? `written as ${segs.join('::')}` : 'the same file'); if (/^[A-Z]/.test(segs[segs.length - 2] || '')) { const m = this.method(segs[segs.length - 2], name, f); if (m && !this.importsOf(f).has(segs[segs.length - 2])) return guess([m], 'Only the names are equal.'); } return null;
      }
      if (after === '::') { const r = this.rustPath(f, [name]); return r && r.p ? sure(r, r.p.file === f ? 'the same file' : 'imported in this file') : null; }
      const lit = this.literalAt(p, i); if (lit) { const x = this.field(lit, name, f); if (x) return sure(x, `a part of ${lit}`); }
      if (after === '!') { const d = f.top.get(name)?.find(x => x.kind === 'macro') || (this.defs.get(name) || []).find(x => x.kind === 'macro'); return d ? sure(hit(d), 'a macro') : null; }
    }
    if (f.lang === 'python' && after === '=' && this.parens(f, this.range(p), i) > 0) { return null; }   // f(name=value)
    if (f.group === 'javascript' && after === ':' && /^[{,]$/.test(before)) return null;
    if (before === 'fn' || before === 'def' || before === 'function' && f.group === 'javascript') return null;
    if (this.envOf(p).has(name)) { const fx = f.group === 'python' && p.code && (this.defs.get(name) || []).filter(d => d.p.fixture); if (fx && fx.length && this.sig(p)?.params.some(q => q.name === name)) { const d = near(fx, f); return sure(hit(d), 'a pytest fixture with this name'); } return null; }
    const top = f.top.get(name); if (top) { const d = top.find(x => x.p !== p && x.kind !== 'declared') || top[0]; if (d.p === p) return null; if (f.group === 'cuda' && d.kind === 'declared') { const real = (this.defs.get(name) || []).filter(x => x.kind !== 'declared' && x.p.file.group === 'cuda' && !x.owner && this.seen(x.p.file).has(f)); if (real.length === 1) return sure(hit(real[0]), 'declared in this file'); } return sure(hit(d), 'the same file'); }
    if (f.lang === 'rust') { const r = this.rustPath(f, [name]); if (r && r.p) return sure(r, 'imported in this file'); for (const g of (this.importsOf(f), f.globs)) if (g[0] !== 'super' || g.length > 1) { const x = this.rustPath(f, [...g, name]); if (x && x.p && !x.loose) return sure(x, 'imported in this file'); } if (this.importsOf(f).has(name)) return null; }
    else if (f.group === 'cuda') {
      if (f.toks.kind[i] !== ID) return null; const ds = (this.defs.get(name) || []).filter(d => d.p.file.group === 'cuda' && !d.owner && d.kind !== 'macro use'), sees = this.seen(f);
      const vis = ds.filter(d => sees.has(d.p.file)), real = ds.filter(d => d.kind !== 'declared' && vis.some(v => v.kind === 'declared' && this.seen(d.p.file).has(v.p.file)));
      if (real.length === 1) return sure(hit(real[0]), 'declared in an included file'); const direct = vis.filter(d => d.kind !== 'declared'); if (direct.length) return sure(hit(direct[0]), 'defined in an included file'); if (vis.length) return sure(hit(vis[0]), 'declared in an included file');
      if (!call) return null;
    } else { const im = this.importsOf(f).get(name), r = im && this.fromImport(f, im); if (r && r.p) return sure(r, 'imported in this file'); if (im) return null; for (const g of f.globs) { const gf = g.segs && this.pyFile(f, g), d = gf && gf.top.get(name); if (d) return sure(hit(d[0]), 'imported in this file'); } }
    if (call && !COMMON.has(name) && name.length > 3) { const ds = (this.defs.get(name) || []).filter(d => !d.owner && d.p.file.group === f.group && /function|macro/.test(d.kind) && !(d.p.code && !p.code)); if (ds.length && ds.length < 4) return guess(ds, 'Only the names are equal.'); }
    return null;
  }
  fieldNames() { if (this.fnames) return this.fnames; const m = this.fnames = new Map(); for (const ds of this.types.values()) for (const d of ds) if (d.p.file.lang === 'rust') for (const [n, x] of this.fieldsOf(d)) push(m, n, { p: d.p, off: x.off }); return m; }
  /** Names that a C++ file offers to Python: m.def("name", &function). */
  bindings() { if (this.binds) return this.binds; const m = this.binds = new Map(); for (const f of this.files.values()) if (f.group === 'cuda') for (const x of f.text.matchAll(/\.def\(\s*"(\w+)",\s*&(?:\w+::)*(\w+)/g)) { const d = f.top.get(x[2]) || this.defs.get(x[2]); if (d) push(m, x[1], d[0]); } return m; }
  /** The type whose fields are being written at token i: Config { size: 1 }. */
  literalAt(p, i) {
    if (!p.lits) {
      const f = p.file; this.range(p); p.lits = new Map(); const st = [];
      for (let k = p.a; k < p.b; k++) {
        const t = this.tok(f, k), o = f.toks.kind[k] === OP;
        if (o && t === '{') { const n = this.tok(f, k - 1); st.push(isTypeName(n) && !/^(struct|enum|impl|for|trait|union|->|&|dyn)$/.test(this.tok(f, k - 2)) && p.kind !== 'type' ? (n === 'Self' ? p.owner : n) : null); }
        else if (o && '(['.includes(t)) st.push(null); else if (o && ')]}'.includes(t)) st.pop();
        else if (f.toks.kind[k] === ID && st.length && st[st.length - 1] && /^[{,]$/.test(this.tok(f, k - 1)) && /^[:,}]$/.test(this.tok(f, k + 1))) p.lits.set(k, st[st.length - 1]);
      }
    }
    return p.lits.get(i);
  }

  /** All links that start in a piece. */
  linksFrom(p) {
    if (p.links) return p.links; const f = p.file, out = p.links = []; if (!f.toks || !f.toks.n || p.kind === 'text') return out; this.range(p); const own = new Set(p.names.map(n => n.off));
    let inUse = false;
    for (let i = p.a; i < p.b; i++) {
      const k = f.toks.kind[i]; if (k === KEY && f.lang === 'rust' && this.tok(f, i) === 'use') inUse = true; if (k === OP && inUse && this.tok(f, i) === ';') inUse = false;
      if (k !== ID || inUse || own.has(f.toks.from[i])) continue; if (p.rest && /^\s*(from|import)\b/.test(f.text.slice(f.rows[rowAt(f.rows, f.toks.from[i])], f.toks.from[i]))) continue;
      const r = this.resolve(p, i); if (!r || r.p === p) continue;
      const row = rowAt(f.rows, f.toks.from[i]), after = this.tok(f, i + 1);
      out.push({ from: p.id, row, col: f.toks.from[i] - f.rows[row], len: f.toks.to[i] - f.toks.from[i], to: r.p.id, toRow: r.row, toCol: r.off - r.p.file.rows[r.row], sure: r.sure, why: r.why, call: /function|method|test|macro/.test(r.p.kind) });
    }
    return out;
  }
}
const push = (m, k, v) => { const a = m.get(k); if (a) a.push(v); else m.set(k, [v]); };
const hit = d => ({ p: d.p, off: d.off, row: d.row });
const clear = t => t && { ...t, wrapped: false };
const isTypeName = t => /^[A-Z]\w*[a-z]\w*$|^Self$|^[A-Z]$/.test(t);
const shared = (a, b) => { let i = 0; while (i < a.length && a[i] === b[i]) i++; return i; };
const near = (ds, f) => ds.length === 1 ? ds[0] : [...ds].sort((a, b) => (b.p.file === f) - (a.p.file === f) || (a.kind === 'declared') - (b.kind === 'declared') || a.p.code - b.p.code || shared(b.p.path, f.path) - shared(a.p.path, f.path))[0];
const prior = (f, i) => { do i--; while (i > 0 && f.toks.kind[i] === NOTE); return i; };   // the token before, comments left out
const firstOfRow = (f, i) => { const r = rowAt(f.rows, f.toks.from[i]); return i === 0 || f.toks.from[i - 1] < f.rows[r]; };
