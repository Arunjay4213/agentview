// The window of a session, live in the page, with the keys of the owner. It holds what the records do not: menus, the question whether a folder is trusted, a login.
import { S, h, read, act } from '/common.js';
import { html, raw } from '/draw.js';

// key: 'w:<session>' or 's:<start>' -> {by, of, d, queue, flying, note}
// by: OWNER (opened with the button, and stays) or MENU (a command opened a menu there, and it closes with that menu)
const views = new Map(), again = () => document.dispatchEvent(new Event('again')), KEY = 'w:';
export const showsWindow = key => views.has(key);
export const openWindow = (key, by = 'OWNER') => { const v = views.get(key); if (v) { if (by === 'OWNER') v.by = by; return; } views.set(key, { by, seen: false, queue: [], flying: false, d: null, note: '' }); again(); };
export const shutWindow = key => { views.delete(key); again(); };
/** of: {work} or {start, machine}. What names the window for the server. */
const aim = (key, of) => { if (of.start) return of; const w = S.P.works.find(w => w.id === of.work); return w ? { work: w.id, pid: w.pid, procStart: w.proc } : null; };
const KEYS = [['Up', '↑', 'Up'], ['Down', '↓', 'Down'], ['Left', '←', 'Left'], ['Right', '→', 'Right'], ['Enter', 'Enter', 'Enter'], ['Escape', 'Esc', 'Escape'], ['Tab', 'Tab', 'Tab'], ['BTab', 'Shift+Tab', 'Shift and Tab'], ['C-o', 'Ctrl+O', 'Control and O'], ['C-c', 'Ctrl+C', 'Control and C']];
export function windowBox(key, of, always) {   // always: it is the only way to go on, so nobody has to open it
  if (always && !views.has(key)) views.set(key, { by: 'MENU', seen: false, queue: [], flying: false, d: null, note: '' });
  const v = views.get(key); if (!v) return ''; v.of = of; v.asks = !!always; setTimeout(run, 0, key);
  return html`<section class="win" data-key="win:${key}" aria-label="The window of this session"><div class="winbar"><b>Its window</b><span class="fact">${v.by === 'MENU' ? 'It opened something that only its window shows. Answer it here.' : 'Live, as in a terminal. Click in it to type there.'}</span>${!of.start && html`<button class="link" data-shutwin="${key}">Close</button>`}</div><div class="screen" tabindex="0" role="group" aria-label="The window. Letters, arrows, Enter and Escape go to the session." data-screen="${key}" data-slot="screen"></div><p class="winnote fact bad" role="status">${v.note}</p><div class="winkeys">${KEYS.map(([k, l, say]) => html`<button class="btn" data-winkey="${k}" data-win="${key}" aria-label="${say}">${l}</button>`)}</div></section>`;
}
/** Is the end of the page on the screen? Whoever is there goes along with new words. */
export const pageEnd = () => innerHeight + scrollY >= document.documentElement.scrollHeight - 90;
const box = key => document.querySelector(`[data-screen="${CSS.escape(key)}"]`);
const SIGN = { B: 'font-weight:600', I: 'font-style:italic', U: 'text-decoration:underline', D: 'opacity:.62' };
const style = s => { const f = s.R ? s.b || '#16191c' : s.f, b = s.R ? s.f || '#d5d8dc' : s.b; return [f && `color:${f}`, b && `background:${b}`, ...Object.keys(SIGN).filter(k => s[k]).map(k => SIGN[k])].filter(Boolean).join(';'); };
function show(key) {
  const v = views.get(key), e = box(key); if (!v || !e) return; const d = v.d;
  const body = !d ? '<p class="fact">Reading its window.</p>' : !d.lines ? `<p class="fact">${h(d.why || 'Its window cannot be read.')}</p>` : d.lines.map(l => `<div>${l.map(([t, s]) => { const c = style(s); return c ? `<span style="${h(c)}">${h(t)}</span>` : h(t); }).join('') || ' '}</div>`).join('');
  const end = pageEnd(), first = !e.shows || !v.stood, low = first || e.scrollTop + e.clientHeight > e.scrollHeight - 30; if (e.shows !== body) { e.innerHTML = body; e.shows = body; }
  if (d?.wide) e.style.fontSize = Math.max(10.5, Math.min(13, (e.clientWidth - 26) / d.wide / .602)).toFixed(2) + 'px';
  if (low) e.scrollTop = e.scrollHeight;   // its newest lines stand at the bottom, as in a terminal
  if (d?.lines && !v.stood) {   // a question that opens by itself takes no keyboard from a field: the next words of the owner would answer it
    v.stood = true; const f = document.activeElement; if (v.by === 'OWNER' || !f?.matches('textarea, input') || !f.value && !v.asks) e.focus({ preventScroll: true }); if (e.closest('#main')) scrollTo(0, document.documentElement.scrollHeight); else e.closest('.win').scrollIntoView({ block: 'nearest' }); } else if (end && e.closest('#main')) scrollTo(0, document.documentElement.scrollHeight);
  const n = e.parentElement.querySelector('.winnote'); if (n.textContent !== v.note) n.textContent = v.note;
}
function came(key, d) {
  const v = views.get(key); if (!v) return; const menu = d.mark?.startsWith('MENU'); v.seen ||= menu; v.d = d; show(key);
  if (d.session && v.of?.work && d.session !== v.of.work) document.dispatchEvent(new CustomEvent('goeson', { detail: { from: v.of.work, to: d.session } }));
  if (v.by === 'MENU' && v.seen && d.lines && !menu && !v.flying) shutWindow(key);
}
const loops = new Set();
/** Looks at the window again and again while it stands on the page. */
async function run(key) {
  if (loops.has(key)) return; loops.add(key); show(key);
  for (let gone = 0; views.has(key) && gone < 6;) {
    if (!box(key)) { gone++; await new Promise(r => setTimeout(r, 200)); continue; } gone = 0;
    const v = views.get(key), of = !document.hidden && !v.flying && aim(key, v.of); if (of) { const d = await read('/read/window', of).catch(e => ({ lines: null, why: e.message })); if (!v.flying) came(key, d); }
    await new Promise(r => setTimeout(r, document.hidden || !v.d?.lines ? 1500 : 450));
  }
  loops.delete(key);
}
const DECIDES = ['Enter', 'Space', 'Escape', 'C-c', 'Tab', 'BTab'], dialog = m => m?.split(':').slice(0, 2).join(':');   // the first part of a mark names the dialog. It stays while the owner types or moves in it
/** Each press carries the mark of what the owner saw. After Enter another dialog can be open: what was typed before that is not pressed there. */
function press(key, x) { const v = views.get(key); if (!v?.d?.lines) return; v.note = ''; v.queue.push({ ...x, mark: v.d.mark }); flush(key); }
async function flush(key) {
  const v = views.get(key); if (!v || v.flying || !v.queue.length) return; const mark = v.queue[0].mark, l = []; v.flying = true;
  while (v.queue.length && l.length < 100 && v.queue[0].mark === mark) { const { mark: _, ...x } = v.queue.shift(); if (x.t && x.t.length < 20 && l.at(-1)?.t) l.at(-1).t += x.t; else l.push(x); if (DECIDES.includes(x.k)) break; }
  const decided = DECIDES.includes(l.at(-1).k), of = aim(key, v.of), d = of ? await act('/do/keys', { id: crypto.randomUUID(), ...of, keys: l, mark }).catch(e => ({ lines: null, why: e.message, refused: e.message })) : { lines: null, why: 'Its program is not running any more.' };
  v.flying = false; if (d.refused) { v.note = d.refused; v.queue.length = 0; } else if (!decided) for (const x of v.queue) if (x.mark === mark && dialog(mark) === dialog(d.mark)) x.mark = d.mark; came(key, d); if (views.has(key)) { show(key); flush(key); }
}
const NAMES = { Enter: 'Enter', Escape: 'Escape', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', Backspace: 'BSpace', PageUp: 'PageUp', PageDown: 'PageDown', Home: 'Home', End: 'End' }, WITH = 'corbusaewk';
document.addEventListener('keydown', e => {   // Tab is not taken: with it the keyboard leaves the window again, and there is a button for it
  const s = e.target.closest?.('[data-screen]'); if (!s || e.isComposing || e.metaKey || e.altKey) return; const key = s.dataset.screen, k = NAMES[e.key], c = e.key.toLowerCase();
  if (e.ctrlKey) { if (c === 'v' || c === 'c' && String(getSelection())) return; if (!WITH.includes(c)) return; e.preventDefault(); e.stopImmediatePropagation(); return e.repeat || press(key, { k: 'C-' + c }); }   // a second Control and C ends Claude Code, so one that is held down is one press
  if (e.repeat && (['Enter', 'Escape'].includes(k) || !k)) return e.preventDefault(), e.stopImmediatePropagation();   // a key that is held down is one press
  if (k) press(key, { k }); else if (e.key === ' ') press(key, { k: 'Space' }); else if ([...e.key].length === 1) press(key, { t: e.key }); else return;
  e.preventDefault(); e.stopImmediatePropagation();
}, true);
document.addEventListener('paste', e => { const s = e.target.closest?.('[data-screen]'), t = e.clipboardData?.getData('text/plain'); if (s && t) { e.preventDefault(); press(s.dataset.screen, { t }); } });
document.addEventListener('click', e => { const b = e.target.closest?.('button'); if (!b) return; const d = b.dataset; if (d.winkey) press(d.win, { k: d.winkey }); if (d.shutwin) shutWindow(d.shutwin); if (d.openwin) openWindow(d.openwin); });
document.addEventListener('drawn', () => { for (const k of views.keys()) if (box(k)) { show(k); run(k); } });
export const winKey = id => KEY + id;
