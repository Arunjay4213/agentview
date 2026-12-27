// The signs and words of the pages. Every text goes through html``, which escapes it. Only raw() lets markup through.
import { h, now, at, S } from '/common.js';

class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
export const raw = s => new Raw(s);
const put = v => Array.isArray(v) ? v.map(put).join('') : v instanceof Raw ? v.s : v === false || v == null ? '' : h(v);
export const html = (a, ...v) => raw(a.reduce((s, x, i) => s + put(v[i - 1]) + x));

// one word and one sign for each state, never a color alone
export const WORD = { NEEDS: 'Needs you', NOW: 'Working', WORKING: 'Working', WAIT: 'Waiting', WAITING: 'Waiting', STILL: 'No sign of work', PAUSED: 'Not worked on now', LIMIT: 'Stopped by an error or a limit', HALTED: 'Stopped', DONE: 'Finished', NEXT: 'Not started', LOST: 'Tried and dropped', FAIL: 'Failed', CUT: 'Ended in the middle of its work', REST: 'Idle', ASKS: 'Waits for your answer', PUT: 'Its question is put away', CLOSED: 'Closed', AWAY: 'Not reachable', READY: 'Ready for you' };
export const KIND = { FINISHED: 'finished', FAILED: 'failed', FIXED: 'fixed', FOUND: 'found', CHANGED_PLAN: 'plan changed', DECIDED_ALONE: 'decided without you', BROKE_RULE: 'not as you asked', BEYOND_REQUEST: 'not asked for', UNPROVEN: 'not proven', HARD_TO_UNDO: 'hard to undo', GOING_IN_CIRCLES: 'in circles' };
const SIGN = { WORKING: 'NOW', WAITING: 'WAIT', LIMIT: 'STILL', CUT: 'FAIL', REST: 'DONE', ASKS: 'WAIT', PUT: 'WAIT', AWAY: 'NEXT', CLOSED: 'NEXT', READY: 'DONE', PAUSED: 'HALTED' };
const DRAW = {
  DONE: '<circle cx="10" cy="10" r="9" fill="#121416"/><path d="M6 10.4l2.7 2.7L14 7.6" fill="none" stroke="#fff" stroke-width="1.8"/>',
  NOW: '<circle cx="10" cy="10" r="8" fill="#ffffff" stroke="#121416" stroke-width="2"/><circle cx="10" cy="10" r="4" fill="#121416"/>',
  WAIT: '<circle cx="10" cy="10" r="8" fill="#ffffff" stroke="#121416" stroke-width="2"/><path d="M10 5.6V10l3 2" fill="none" stroke="#121416" stroke-width="1.8"/>',
  NEEDS: '<circle cx="10" cy="10" r="9.5" fill="#ffcc00"/><path d="M10 4.6v6.4M10 13.2v2.2" stroke="#121416" stroke-width="2.2"/>',
  NEXT: '<circle cx="10" cy="10" r="7" fill="#ffffff" stroke="#878d93" stroke-width="1.5"/>',
  LOST: '<circle cx="10" cy="10" r="8" fill="#ffffff" stroke="#565b61" stroke-width="2"/><path d="M7 7l6 6M13 7l-6 6" stroke="#565b61" stroke-width="1.8"/>',
  HALTED: '<circle cx="10" cy="10" r="8" fill="#ffffff" stroke="#565b61" stroke-width="2"/><path d="M8 6.8v6.4M12 6.8v6.4" stroke="#565b61" stroke-width="2"/>',
  STILL: '<circle cx="10" cy="10" r="9" fill="#b63c0b"/><path d="M5.5 10h9" stroke="#fff" stroke-width="2.4"/>',
  FAIL: '<circle cx="10" cy="10" r="9" fill="#b63c0b"/><path d="M7 7l6 6M13 7l-6 6" stroke="#fff" stroke-width="2"/>' };
export const sign = s => raw(`<svg class="g" viewBox="0 0 20 20" aria-hidden="true">${DRAW[SIGN[s] || s] || DRAW.NEXT}</svg>`);
/** The word for the state of a task. A step or an agent can also be stopped by somebody else, a task only by the owner. */
export const taskWord = t => t.state === 'HALTED' ? 'You stopped it' : WORD[t.state];
export const state = (s, w) => html`<span class="state">${sign(s)}${w || WORD[s]}</span>`;

export const span = ms => { const m = Math.max(1, Math.round(ms / 6e4)); return m < 90 ? `${m} min` : m < 36 * 60 ? `${Math.round(m / 60)} hours` : `${Math.round(m / 1440)} days`; };
export const since = t => span(now() - t);
export const when = t => at(t);
export const list = (a, f = x => x) => a.map((x, i) => html`${i > 0 && (i === a.length - 1 ? ' and ' : ', ')}${f(x)}`);
/** A computer that is there and gives no picture now, by its `reach`. The words of `WAITS` in remote.py. */
export const WAITS = { ASKING: 'is being asked', STARTING: 'is still starting', BUSY: 'answers too slowly now' };
/** Why these computers do not answer, and since when. */
export const offWords = names => names.map(n => { const m = S.P.machines.find(m => m.name === n) || {}; return m.problem ? `${n} cannot be read: ${m.problem}` : m.reach === 'HERE' ? `${n} does not answer now.` : WAITS[m.reach] ? `${n} ${WAITS[m.reach]}.` : m.reach === 'NEVER_REACHED' ? `${n} is not reached yet.` : `${n} is off, last seen ${at(m.last_seen)}.`; }).join(' ');

// What the server is asked for while the page is drawn. The page is drawn again when the answer is there. `v`: when it changes, the old answer is shown until the new one comes.
const got = new Map();
export function ask(key, v, get) {
  const g = got.get(key) || {}; if (!g.busy && (g.v !== v || !('d' in g))) { got.set(key, g); g.busy = true; get().then(d => { g.d = d; g.v = v; g.bad = null; g.failed = false; }, e => { g.bad = e.message; g.v = v; g.d ??= null; g.failed = true; }).finally(() => { g.busy = false; document.dispatchEvent(new Event('again')); }); }
  return g;
}
/** What stands in the place of something that could not be read. */
export const sorry = why => html`<p class="bad">${why}</p><p class="actions"><button class="btn" data-retry>Try again</button></p>`;
const retry = () => { for (const g of got.values()) if (g.failed) delete g.v; document.dispatchEvent(new Event('again')); };
document.addEventListener('click', e => { if (e.target.closest('[data-retry]')) retry(); }); document.addEventListener('back', retry);   // back: the server answers again
