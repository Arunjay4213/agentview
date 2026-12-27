// One record as proof: what was written or run, and what came out. Also the change that one edit made.
import { h, at, long, read, toast, clean, delta } from '/common.js';
import { rich, doc } from '/reader.js';

export function record(e, plain) {   // e.work: the piece of work, when it is not the one on the page
  plain = plain === true; const work = e.work || '';
  const who = e.helper || e.agent ? 'A subagent' : 'The session', t = `<span class="fact">${at(e.t)}</span>`;
  const head = { ASK: e.via === 'AUTO' ? 'An automatic message' : 'You wrote', SAY: `${who} wrote`, THINK: `${who} thought`, NOTE: 'A subagent or command reported', PEER: 'Another program wrote', ERROR: 'Error', RECAP: 'A recap', COMPACT: 'The conversation was shortened', STOP: 'You stopped it', TURN_END: `${who} finished its turn` }[e.k];
  if (e.k !== 'CALL') return `<div class="rec"><div>${t} <span class="strong">${head ?? 'Something was recorded'}</span>${e.title ? ` ${h(e.title)}` : ''}</div>${e.text ? `<div class="words">${e.k === 'SAY' || e.k === 'NOTE' ? doc(e.text, work) : rich(clean(e.text), work)}</div>` : ''}</div>`;
  const res = { OK: e.questions ? 'you answered' : 'worked', FAILED: `failed${e.exit ? `, exit code ${e.exit}` : ''}`, RUNNING: 'still running', BACKGROUND: 'sent to the background', REJECTED: 'you said no', BLOCKED: 'refused by a permission rule', STOPPED: 'stopped' }[e.status] || '';
  return `<div class="rec"><div>${t} <span class="strong">${who}${e.questions ? ' asked you' : ':'}</span> ${e.questions ? '' : rich(e.title, work)} <span class="${e.status === 'FAILED' || e.status === 'BLOCKED' ? 'bad' : 'muted'}">- ${res}${e.end && e.end - e.t > 5000 ? ` after ${long(e.end - e.t).replace('under 1 min', `${Math.round((e.end - e.t) / 1000)} s`)}` : ''}</span></div>
    ${e.questions ? e.questions.map(q => `<div class="words"><b>${h(q.question)}</b>${e.answers?.[q.question] ? `<br>You answered: ${h(e.answers[q.question])}` : ''}</div>`).join('') : e.detail && e.detail !== e.title ? `<pre>${rich(e.detail, work)}</pre>` : ''}${e.out && !e.questions ? `<pre class="out">${rich(e.out, work)}</pre>` : ''}
    ${'add' in e && !plain ? `<button class="link muted" data-diff="${e.n}" data-work="${h(work)}" data-agent="${h(e.agent || '')}">Show the change${e.add || e.rem ? ` (${delta(e.add, e.rem)} lines)` : ''}</button><div data-slot="diff${e.n}${h(e.agent || '')}"></div>` : ''}</div>`;
}
export const showDiff = d => d.lines.length ? `<pre class="diff">${d.lines.map(l => `<span class="${l[0] === '+' ? 'add' : l[0] === '-' ? 'rem' : l[0] === '@' ? 'at' : ''}">${h(l) || ' '}</span>`).join('')}</pre>${d.cut ? '<p class="muted">Only the first 600 lines are shown.</p>' : ''}` : `<p class="muted">${h(d.why || 'No change is recorded.')}</p>`;

document.addEventListener('click', async e => {   // the change made by one step, also inside the reader
  const b = e.target.closest('[data-diff]'); if (!b) return; const d = b.dataset, slot = b.parentElement.querySelector(`[data-slot^="diff"]`);
  if (slot.innerHTML) { slot.innerHTML = ''; return; }
  try { slot.innerHTML = showDiff(await read('/read/diff', { id: d.work, n: d.diff, agent: d.agent })); } catch (err) { toast(err.message); }
});
