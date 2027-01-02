// Small tools that both levels use. All text from records or from the model goes through h(), which escapes it.
const meta = (name, doc = document) => doc.querySelector(`meta[name=${name}]`)?.content;
let token = meta('token'); export const version = meta('version');
export const S = { P: null, skew: 0, gone: new Map() };   // the last picture from the server, and server clock minus this clock

// ---------- small tools ----------
export const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const now = () => S.P?.now || Date.now() + S.skew;
// Every time is written in one zone: the one the server names, so that the page and the notes agree.
const say = (t, form) => new Date(t).toLocaleString('en-US', { timeZone: S.P?.zone || undefined, ...form });
export const sameDay = (a, b) => date(a) === date(b);
export const date = t => say(t, { weekday: 'short', month: 'short', day: 'numeric' });
export const hm = t => say(t, { hour: 'numeric', minute: '2-digit' });
export const day = t => say(t, { month: 'short', day: 'numeric' });
export const at = t => sameDay(t, now()) ? hm(t) : sameDay(t, now() - 864e5) ? `yesterday, ${hm(t)}` : `${day(t)}, ${hm(t)}`;
export function long(ms) {
  const m = Math.floor(ms / 6e4);
  if (m < 1) return 'under 1 min';
  if (m < 60) return `${m} min`;
  if (m < 1440) return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
  const d = Math.floor(m / 1440); return `${d} day${d > 1 ? 's' : ''}`;
}
export const words = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'];
export const num = n => words[n] ?? String(n);
/** How many lines came and went. A zero says nothing and is left out. */
export const delta = (add, rem) => [add > 0 && `+${add}`, rem > 0 && `-${rem}`].filter(Boolean).join(' ') || 'no lines';
export const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
export const end = s => /[.!?]$/.test(s.trim()) ? s.trim() : s.trim() + '.';

const SILENT = 'Agentview did not answer.', silent = e => { throw e?.name === 'AbortError' ? e : new Error(SILENT); };   // an error without `status`: nobody knows what became of the press
/** Agentview has a new token after each start. A press with the old one was refused and did nothing, so it is made once more with the same id. */
const newToken = async () => { const was = token; token = meta('token', new DOMParser().parseFromString(await (await fetch('/').catch(silent)).text(), 'text/html')) || was; return token !== was; };
export async function act(path, body) {
  const press = () => fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Agentview-Token': token }, body: JSON.stringify(body) }).catch(silent);
  let r = await press(); if (r.status === 403 && await newToken()) r = await press();
  if (!r.ok) throw Object.assign(new Error((await r.json().catch(() => ({}))).why || (r.status === 403 ? 'Agentview does not accept this page any more. Load the page again.' : 'Agentview did not take this.')), { status: r.status });
  return r.json().catch(silent);
}
/** A Map that outlives a reload of the page. It ends with its tab. */
export class Kept extends Map {
  constructor(name, revive = x => x) { super(); try { for (const [k, v] of JSON.parse(sessionStorage.getItem(name)) || []) super.set(k, revive(v)); } catch { /* nothing usable was kept */ } this.name = name; }
  save() { if (this.name) try { sessionStorage.setItem(this.name, JSON.stringify([...this], (k, v) => v instanceof Set ? [...v] : v)); } catch { /* no room: it lives as long as the page */ } }
  set(k, v) { const same = this.has(k) && this.get(k) === v && typeof v !== 'object'; super.set(k, v); if (!same) this.save(); return this; }
  delete(k) { const had = super.delete(k); if (had) this.save(); return had; }
  clear() { super.clear(); this.save(); }
}
let toastTimer;
/** A message for some seconds. It stays while the pointer or the focus is in it. from: finds what was pressed with a key. Then Undo gets the focus, and gives it back. */
export function toast(text, undo, from = null) {
  const t = document.getElementById('toast'); t.innerHTML = `<span>${h(text)}</span>${undo ? '<button class="link" data-undo>Undo</button>' : ''}`; t.hidden = false; t.undo = undo; t.from = from;
  const end = () => { if (t.contains(document.activeElement) || matchMedia('(hover: hover)').matches && t.matches(':hover')) toastTimer = setTimeout(end, 4000); else t.hidden = true; };
  clearTimeout(toastTimer); toastTimer = setTimeout(end, undo ? 9000 : Math.max(3500, text.length * 80)); if (undo && from) t.querySelector('[data-undo]').focus();
}

/** Finds what was pressed again, also after the page was drawn anew: the same element, or the one at the same place among those that do the same. */
export function sameAs(el) {
  const box = el?.closest?.('#main, #side, #top, #lists, #reader'), k = box && ([...el.attributes].map(a => a.name).find(n => /^data-(?!pid$)/.test(n) && el.getAttribute(n)) || ['href', 'id'].find(n => el.hasAttribute(n))); if (!k) return () => el?.isConnected ? el : null;
  const v = el.getAttribute(k), like = () => [...document.querySelectorAll(`#${box.id} ${el.localName}[${k}="${CSS.escape(v)}"]`)], i = like().indexOf(el);
  return () => { if (el.isConnected && el.getAttribute(k) === v) return el; const l = like(); return l[i] || l[0] || (el.isConnected ? el : null); };
}
/** What lies completely under the panel or under an opened text cannot get the focus. */
const narrow = matchMedia('(max-width: 1000px)');   // the same width as in style.css
export function cover() {
  const open = id => !document.getElementById(id).hidden, all = narrow.matches && (open('side') || open('reader')); document.getElementById('side').inert = open('reader');
  for (const e of [document.getElementById('frame'), document.querySelector('.skip')]) e.inert = all;
}
narrow.addEventListener('change', cover);

/** What a press opened comes into view. The page goes on only as far as needed, and what was pressed stays in view as long as both fit. pressed, opened: their places in the window. head: so much at the top is covered. box: what scrolls, when it is not the page. */
export function bringIn(pressed, opened, head = 8, box = null) {
  const foot = box ? (box.querySelector('.manage')?.getBoundingClientRect().top ?? box.getBoundingClientRect().bottom) : Math.min(innerHeight, document.querySelector('.dock')?.getBoundingClientRect().top ?? innerHeight), far = Math.min(opened.bottom + 8 - foot, pressed.top - head), way = opened.top - Math.max(far, 0) > foot - 60 ? opened.top - head : far;
  if (way > 1) (box || window).scrollBy({ top: way, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}

// Brings `el` to the form of `html` and changes only what differs, so that a field keeps its focus, its text and its place.
export function morph(el, html) { const t = document.createElement(el.nodeName); t.innerHTML = html; keepField(el, t); kids(el, t); }
/** Finds this field again, also when it was made anew. */
export const fieldOf = a => { if (!a?.matches?.('input, textarea, select')) return null; const q = a.localName + ['id', 'name', 'type', 'data-draft', 'data-own', 'data-plan', 'data-q', 'data-asks', 'data-talk', 'data-lead'].filter(n => a.hasAttribute(n)).map(n => `[${n}="${CSS.escape(a.getAttribute(n))}"]`).join(''); return box => box.querySelector(q); };
const stays = new Map();   // new element -> the old one that it is. The field with the cursor and all around it stay what they are, whatever comes or goes beside them: a new or a moved field loses the cursor, and each letter after it
function keepField(el, t) {
  stays.clear(); const a = document.activeElement; if (a === el || !el.contains(a)) return;
  let m = a, n = fieldOf(a)?.(t); for (; n && n !== t && m !== el && m.nodeName === n.nodeName; m = m.parentNode, n = n.parentNode) stays.set(n, m); if (m !== el || n !== t) stays.clear();
}
const keyOf = n => n.nodeType === 1 ? n.dataset.key || n.dataset.need || n.id || '' : '';
function kids(a, b) {
  const keyed = new Map([...a.childNodes].filter(keyOf).map(n => [keyOf(n), n])); let at = a.firstChild;
  for (const n of [...b.childNodes]) {
    const k = keyOf(n), own = stays.get(n); let m = own || (k ? keyed.get(k) : at);
    if (!k && !own) while (m && keyOf(m) && [...b.childNodes].some(x => keyOf(x) === keyOf(m))) m = m.nextSibling;   // that one is needed further down
    if (!m || m.nodeType !== n.nodeType || m.nodeName !== n.nodeName || (!k && !own && keyOf(m)) || !own && stays.size && m.contains(document.activeElement)) { a.insertBefore(n, at); continue; }
    keyed.delete(k); if (m.contains(document.activeElement)) { while (at && at !== m) { const x = at; at = at.nextSibling; a.append(x); } at = m.nextSibling; }   // what stands before it goes, not the one with the cursor
    else if (m !== at) a.insertBefore(m, at); else at = at.nextSibling;
    if (n.nodeType !== 1) { if (m.data !== n.data) m.data = n.data; continue; }
    const was = m.getAttribute('value');
    for (const x of [...m.attributes]) if (!n.hasAttribute(x.name) && !(x.name === 'open' && m.nodeName === 'DETAILS')) m.removeAttribute(x.name);   // what the owner unfolded stays unfolded
    for (const x of n.attributes) if (m.getAttribute(x.name) !== x.value) m.setAttribute(x.name, x.value);
    if (m.nodeName === 'INPUT' && n.hasAttribute('value')) { const v = n.getAttribute('value'); if (m.value !== v && (m !== document.activeElement || m.value === (was ?? '') || v === '')) m.value = v; }
    if (m.nodeName === 'TEXTAREA' && 'draft' in n.dataset && m.value !== n.value && (m !== document.activeElement || !n.value)) m.value = n.value;   // what was sent leaves the field
    if (!('slot' in n.dataset && !n.childNodes.length)) kids(m, n);   // an empty slot holds what was loaded into it
  }
  while (at) { const x = at.nextSibling; at.remove(); at = x; }
}

// ---------- names ----------
export const ACTIVE = ['WORKING', 'WORKING_IN_BACKGROUND', 'NEEDS_YOU', 'QUIET_TOO_LONG'];
export const folder = w => (w.folder || '').split('/').filter(Boolean).pop() || 'this computer';
export const nameOf = w => w.name || w.board?.title || folder(w);
export const many = () => S.P.machines.length > 1;
export const place = w => [many() ? w.machine : '', w.tmux ? `tmux window ${w.tmux.split(':')[0]}` : w.window ? `window "${w.window}"` : `folder ${folder(w)}`].filter(Boolean).join(', ');
export const stateWords = {
  WORKING: 'working', WORKING_IN_BACKGROUND: 'subagents working', NEEDS_YOU: 'waits for you', YOUR_TURN: 'resting', YOU_STOPPED: 'stopped by you', QUIET_TOO_LONG: 'no sign of work',
  HIT_ERROR: 'stopped by an error', ENDED: 'closed', DIED: 'ended in the middle of work', MACHINE_UNREACHABLE: 'machine not reachable',
};
export const basisWords = { MEASURED: 'Seen in a command result', SAID: 'Only the agent says so' };


const SLOW = /^\/read\/(code|project)$/;   // the first time in a very large project
export async function read(path, query, signal) {
  const limit = AbortSignal.timeout(SLOW.test(path) ? 90_000 : 30_000);
  const r = await fetch(`${path}?${new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined))}`, { signal: signal ? AbortSignal.any([signal, limit]) : limit }).catch(silent); if (!r.ok) throw Object.assign(new Error(r.status === 404 ? 'This is not in the records any more.' : r.status === 500 ? 'Agentview made an error while it read this.' : SILENT), { status: r.status }); return r.json().catch(silent);
}
// What happens to an open question without an answer. Claude Code blocks some by itself, and its window says when.
export const ifNothing = x => x.blocks_at ? `Claude Code blocks this by itself at ${at(x.blocks_at)}, so that the session is not held up, and it goes on without it.` : x.if_nothing || (x.blocks ? 'It stays stopped here until you answer.' : '');
export const ago = t => { const d = now() - t; return d < 6e4 ? 'now' : `${long(d)} ago`; };
export const basis = b => !basisWords[b] ? '' : `<span class="basis ${b}">${basisWords[b]}</span>`;
export const clean = t => String(t ?? '').replace(/\*\*|(?<!__\w+)__(?!\w+__)|`/g, '').replace(/^#+ /gm, '');
