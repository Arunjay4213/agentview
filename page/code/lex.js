// Reads code as a list of small words (tokens). One reader for all languages, used for colours and for links.
// Every token is a number of a kind and two offsets, so that a large project stays small in memory.
export const ID = 1, KEY = 2, NUM = 3, STR = 4, NOTE = 5, OP = 6;

const words = s => new Set(s.split(' '));
const KEYS = {
  rust: words('as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while'),
  python: words('and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield match case self cls'),
  javascript: words('async await break case catch class const continue debugger default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while with yield'),
  cuda: words('alignas auto bool break case catch char class const const_cast constexpr continue decltype default delete do double else enum explicit extern false float for friend goto if inline int long namespace new noexcept nullptr operator private protected public register reinterpret_cast return short signed sizeof static static_assert static_cast struct switch template this throw true try typedef typename union unsigned using virtual void volatile while __global__ __device__ __host__ __forceinline__ __noinline__ __shared__ __constant__ __restrict__ __launch_bounds__'),
};
KEYS.typescript = KEYS.tsx = new Set([...KEYS.javascript, ...words('interface type enum implements private public protected readonly abstract declare namespace as is keyof infer')]);
export const keysOf = lang => KEYS[lang] || KEYS.javascript;

const RULES = {
  rust: /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|(b?r(#*)"[\s\S]*?"\3|b?"(?:\\[\s\S]|[^"\\])*"|b?'(?:\\(?:x..|u\{[^}]*\}|.)|[^\\'\n])')|([A-Za-z_]\w*)|(\d[\w.]*(?<!\.)|\d+)|('\w+|::|->|=>|&&|\|\||\.\.=?|[-+*\/%&|^!=<>]=|\s+|[\s\S])/uy,
  python: /(#[^\n]*)|([rRbBuUfF]{0,2}(?:"""(?:\\[\s\S]|[^\\])*?"""|'''(?:\\[\s\S]|[^\\])*?'''|"(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*'))|()([A-Za-z_]\w*)|(\d[\w.]*)|(->|:=|\*\*|\/\/|[-+*\/%&|^!=<>]=|\s+|[\s\S])/uy,
  javascript: /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*'|`(?:\\[\s\S]|[^`\\])*`)|()([A-Za-z_$][\w$]*)|(\d[\w.]*)|(=>|\?\.|&&|\|\||\?\?|\.\.\.|[=!]==?|[-+*\/%&|^<>]=|\s+|[\s\S])/uy,
  cuda: /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|(L?"(?:\\[\s\S]|[^"\\\n])*"|'(?:\\.|[^'\\\n])+')|()([A-Za-z_]\w*)|(\.?\d[\w.']*)|(::|->|<<<|>>>|&&|\|\||[-+*\/%&|^!=<>]=|\s+|[\s\S])/uy,
};
const SLASH = /\/(?![*\/ =])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^\/\\\n\[])+\/[gimsuyv]*/y;

export function lex(text, lang) {
  const base = lang === 'typescript' || lang === 'tsx' ? 'javascript' : lang;
  const re = RULES[base], keys = keysOf(lang); if (!re) return { n: 0, kind: [], from: [], to: [] };
  const kind = [], from = [], to = [];
  const put = (k, a, b) => { kind.push(k); from.push(a); to.push(b); };
  // f"..{x}.." and `..${x}..` hold code between their braces.
  const template = (a, b, open, at) => {
    let i = at, start = a;
    while (i < b) {
      const c = text[i];
      if (c === '\\') { i += 2; continue; }
      if (open === '{' && c === '{' && text[i + 1] === '{') { i += 2; continue; }
      if (c === '{' && (open === '{' || text[i - 1] === '$')) {
        put(STR, start, i + 1); let d = 1, j = i + 1;
        while (j < b && d) { if (text[j] === '{') d++; else if (text[j] === '}') d--; j++; }
        run(i + 1, j - 1); start = j - 1; i = j; continue;
      }
      i++;
    }
    put(STR, start, b);
  };
  const run = (a, end) => {
    let i = a, before = '';
    while (i < end) {
      if (base === 'javascript' && text[i] === '/' && !/[\w$)\]]/.test(before)) {
        SLASH.lastIndex = i; const s = SLASH.exec(text);
        if (s && i + s[0].length <= end) { put(STR, i, i + s[0].length); i += s[0].length; before = 'x'; continue; }
      }
      re.lastIndex = i; const m = re.exec(text); if (!m) { i++; continue; }
      let e = Math.min(i + m[0].length, end);
      if (m[1]) put(NOTE, i, e);
      else if (m[2]) {
        if (base === 'python' && /^[rRbB]?[fF]/.test(m[2])) template(i, e, '{', i + 2);
        else if (base === 'javascript' && m[2][0] === '`') template(i, e, '$', i + 1);
        else put(STR, i, e);
      } else if (m[4]) put(keys.has(m[4]) ? KEY : ID, i, e);
      else if (m[5]) put(NUM, i, e);
      else if (m[6] && !/^\s/.test(m[6])) put(OP, i, e);
      if (!/^\s/.test(m[0])) before = m[0][m[0].length - 1];
      i = e;
    }
  };
  run(0, text.length);
  return { n: kind.length, kind: Uint8Array.from(kind), from: Int32Array.from(from), to: Int32Array.from(to) };
}

export function rowsOf(text) { const r = [0]; let i = -1; while ((i = text.indexOf('\n', i + 1)) >= 0) r.push(i + 1); return Int32Array.from(r); }
export function rowAt(rows, off) { let a = 0, b = rows.length - 1; while (a < b) { const m = (a + b + 1) >> 1; if (rows[m] <= off) a = m; else b = m - 1; } return a; }
export function firstToken(toks, off) { let a = 0, b = toks.n; while (a < b) { const m = (a + b) >> 1; if (toks.from[m] < off) a = m + 1; else b = m; } return a; }
