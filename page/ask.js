// Questions about the work, for both levels. An answer is written from the records; the running sessions are never touched.
import { h, act, read, basis, Kept } from '/common.js';
import { rich, learn } from '/reader.js';
import { record } from '/records.js';

const talk = [], shown = new Set(), draft = new Kept('questions');   // draft: what is typed but not sent, kept while the page is drawn again
const again = () => document.dispatchEvent(new Event('again'));
// scope: the project that is asked about, or '' for all work
export const talks = scope => talk.filter(a => a.scope === scope);
export const field = (scope, hint) => `<form data-ask="${h(scope)}" class="askform"><input name="q" data-q="${h(scope)}" autocomplete="off" maxlength="1000" placeholder="${h(hint)}" aria-label="${h(hint)}" value="${h(draft.get(scope) || '')}"><button class="btn">Ask</button></form>`;
export const answers = scope => talks(scope).map(a => `<div class="answer"><p class="strong">${h(a.question)}</p>${a.state === 'LOOKING' ? '<p class="muted">Looking through the records.</p>' : a.state === 'FAILED' ? `<p>No answer could be written: ${h(a.why)}</p>` : `<p>${rich(a.answer, 'ask' + a.ask)}</p>${a.not_known ? `<p class="muted">${rich(a.not_known, 'ask' + a.ask)}</p>` : ''}<div>${basis(a.basis)} ${a.src.length ? `<button class="link muted small" data-answer="${a.ask}">${shown.has(a.ask) ? 'Hide the records' : `Show the ${a.src.length === 1 ? 'record' : `${a.src.length} records`}`}</button>` : ''}</div>${shown.has(a.ask) ? `<div class="recs">${a.src.map(e => record(e, true)).join('')}</div>` : ''}`}</div>`).join('');

export async function question(q, scope) {
  if (!q.trim()) return; draft.delete(scope); const a = { question: q, state: 'LOOKING', scope }; talk.unshift(a); again();
  try {
    a.ask = (await act('/do/ask', scope ? { question: q, project: scope } : { question: q })).ask;
    for (let i = 0; i < 150 && a.state === 'LOOKING'; i++) { await new Promise(r => setTimeout(r, 600)); Object.assign(a, await read('/read/answer', { ask: a.ask })); if (a.links) learn('ask' + a.ask, a.links); }
    if (a.state === 'LOOKING') { a.state = 'FAILED'; a.why = 'it took too long.'; }
  } catch (e) { a.state = 'FAILED'; a.why = e.message; }
  again();
}
export const forget = scope => { for (let i = talk.length - 1; i >= 0; i--) if (talk[i].scope === scope) talk.splice(i, 1); again(); };
document.addEventListener('submit', e => { const f = e.target.closest('[data-ask]'); if (f) { e.preventDefault(); question(new FormData(f).get('q'), f.dataset.ask); } });
document.addEventListener('input', e => { if (e.target.name === 'q') draft.set(e.target.dataset.q, e.target.value); });
document.addEventListener('click', e => { const b = e.target.closest('[data-answer]'); if (b) { const k = b.dataset.answer; shown.has(k) ? shown.delete(k) : shown.add(k); again(); } });
