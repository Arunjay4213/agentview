// "Mark a wrong text": the owner presses it in the top line and then the sentence that is not true. Agentview keeps the sentence, its place and where the records stood, on this computer only.
import { act, toast } from '/common.js';

let state = 'OFF', over = null;   // OFF, CHOOSING, SAVING (just after the press). over: the sentence under the pointer while the owner chooses
const bar = document.getElementById('choose'), OUTSIDE = '#toast, #choose, input, textarea, select';
const change = to => { state = to; document.body.classList.toggle('choosing', to === 'CHOOSING'); bar.hidden = to !== 'CHOOSING'; if (to !== 'CHOOSING') { mark(null); if (from) leave(); } };
const mark = e => { if (over === e) return; over?.classList.remove('meant'); over = e; e?.classList.add('meant'); };
/** With the keyboard: every sentence can be reached with Tab while the owner chooses. One that holds a link is reached with that. */
const reached = new Set(); let from = null;   // from: what had the focus before
const reach = () => { for (const e of document.querySelectorAll('#top *, #main *, #side *')) if (speaks(e) && !e.closest(`a, button, summary, [tabindex="0"], ${OUTSIDE}`)) { const s = whole(e); if (said(s) && s.checkVisibility() && !s.querySelector('a')) { s.tabIndex = 0; reached.add(s); } } };
const leave = () => { for (const e of reached) e.removeAttribute('tabindex'); reached.clear(); from?.()?.focus({ preventScroll: true }); from = null; };
const words = e => (e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || '').trim();
const has = (e, x, y) => [...e.getClientRects()].some(r => x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 2 && y <= r.bottom + 2);
const speaks = e => e.matches('[role=img][aria-label], svg[aria-label]') || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim());
/** The sentence or the mark at this place. The link of a tile covers the whole tile, so what lies on top is not always what is read there: only the box of an element itself counts. */
function statement(x, y) {
  const at = document.elementsFromPoint(x, y); if (!at.length || at[0].closest(OUTSIDE)) return null;
  let e = at.find(e => speaks(e) && has(e, x, y)); if (!e || e.closest(OUTSIDE)) return null;
  e = whole(e); return said(e) ? e : null;
}
const said = e => words(e).length > 1 && words(e).length < 1500;
const whole = e => { while (getComputedStyle(e).display.startsWith('inline') && !e.matches('button, svg, [role=img]') && e.parentElement !== document.body) e = e.parentElement; return e; };
const near = (e, what) => e.closest(`[${what}]`)?.getAttribute(what) || '';
async function keep(e) {
  const part = e.closest('section, article, .rec, li'), title = part?.querySelector('h1, h2, h3, .label')?.innerText || '';
  const said = { text: words(e), under: title.trim().slice(0, 200), address: location.hash, place: near(e, 'data-key'), card: near(e, 'data-need'), page: location.hash.length > 1 && !location.hash.startsWith('#~') ? document.title.replace(/^\(\d+\) /, '') : 'All projects' };
  change('SAVING'); setTimeout(() => { if (state === 'SAVING') change('OFF'); }, 600);   // the second press of a double click must not reach a button either
  const { id } = await act('/do/wrong', said); toast('Saved in your list in Settings. The sentence stays on the page.', () => unwrong(id)); told();
}
let told_ = 0; const told = () => { told_++; document.dispatchEvent(new Event('again')); };
export const round = () => told_;   // grows with each change of the list, so that Settings asks for it again
export const unwrong = id => act('/do/wrong-undo', { id }).then(told);
const choosing = () => state === 'CHOOSING';
/** key: finds the button when it was pressed with a key */
export const choose = key => { if (state === 'SAVING') return; const on = state !== 'CHOOSING'; change(on ? 'CHOOSING' : 'OFF'); if (on && key) { from = key; reach(); document.getElementById('main').focus({ preventScroll: true }); } };
document.addEventListener('drawn', () => { if (choosing() && from) reach(); });

// These come before every other listener, because a press now means "this sentence" and must not open, send or allow anything.
addEventListener('pointermove', e => { if (choosing()) mark(statement(e.clientX, e.clientY)); }, true);
for (const kind of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick', 'auxclick', 'submit']) addEventListener(kind, e => {
  if (state === 'OFF' || e.target.closest?.('#choose')) return; e.preventDefault(); e.stopImmediatePropagation(); if (kind !== 'click' || !choosing()) return;
  const s = e.detail ? statement(e.clientX, e.clientY) : said(whole(e.target)) && whole(e.target); if (s) keep(s).catch(x => toast(`It could not be kept: ${x.message}`)); else toast('Press one sentence. A field or an empty place cannot be marked.');
}, true);
addEventListener('keydown', e => { if (state === 'OFF') return; const field = e.target.matches?.('input, textarea, select, summary'); if (e.key === 'Tab' || !field && /^(Page|Home|End|Arrow)/.test(e.key)) return e.key === 'Tab' ? 0 : e.stopImmediatePropagation(); e.stopImmediatePropagation(); const press = ['Enter', ' '].includes(e.key); if (!press || field || reached.has(e.target)) e.preventDefault(); if (press && choosing() && reached.has(e.target)) keep(e.target).catch(x => toast(`It could not be kept: ${x.message}`)); if (e.key === 'Escape' && choosing()) change('OFF'); }, true);
bar.querySelector('button').addEventListener('click', () => change('OFF'));
