// What mattered while the owner was away: at most seven sentences, chosen by plain rules. No drawing here.
import { S, now, clean, plural } from '/common.js';
import { KIND } from '/draw.js';
import { to, tiles, workOf } from '/state.js';

/** What stands behind a sentence, in a word or two. The records decide it, see behind() in app.py. For NO_TEST nothing is said: a check that is no known test command can still have been there. */
const BEHIND = { TESTS_PASSED: n => `${plural(n, 'test')} passed`, TESTS_RAN: () => 'tests were run, the records do not say how many passed', TESTS_FAILED: n => n ? `${plural(n, 'test')} failed` : 'the tests failed', BUILT: () => 'the build passed', BUILD_FAILED: () => 'the build failed', COMMAND: () => 'the records show it', REPORT: () => 'a subagent or a command reported it', WORDS: () => 'only the agent says so' };
export const behind = b => b ? BEHIND[b.kind]?.(b.n) || '' : '';
export const MOST = 7, ASKS = 3;   // sentences for one absence, however long it was, and how many of them may be questions: the first page shows all of those anyway
const TURNS = ['FINISHED', 'FAILED', 'BROKE_RULE', 'BEYOND_REQUEST', 'HARD_TO_UNDO', 'DECIDED_ALONE', 'CHANGED_PLAN'];   // a result, a failure, a decision. Something found or repaired on the way is none, unless the notes call it most important
const BROKE = { LIMIT: 'stopped by an error or a limit', STILL: 'no sign of work', CUT: 'ended in the middle of its work' }, QUESTION = 6;
const longWords = s => new Set(s.toLowerCase().match(/[a-z0-9]{4,}/g) || []);
/** The same thing said twice: with the same words, or by the same session within ten minutes. Two questions to the owner are always two, and so are two finished tasks. */
const sameWords = (a, b) => { const x = longWords(a), y = longWords(b); return [...x].filter(w => y.has(w)).length * 2 >= Math.min(x.size, y.size); };
const alike = (a, b) => { if (a.pid !== b.pid || a.weight === QUESTION && b.weight === QUESTION) return false; return sameWords(a.title, b.title) || a.weight < QUESTION && b.weight < QUESTION && !(a.task && b.task) && a.works.some(k => b.works.includes(k)) && Math.abs(a.t - b.t) < 600_000; };
const AHEAD = /\b(?:must|needs? to|has to|have to|until|not yet|still|waits?|next)\b/i;
/** A sentence about what is still to come, such as "It must be installed" or "Until the repair is there ...". It was true at that moment. When the owner wrote to the session since, or a later turning point tells of the same thing, nobody knows whether it still is. */
export const overtaken = (text, m, w) => AHEAD.test(text || '') && (w?.last_ask?.t > m.t || w?.moments.some(y => y.t > m.t && sameWords(m.headline, y.headline)));
/** What the owner said or decided is no news for them. */
const ownWords = m => /^You\b/.test(m.headline) && ['CHANGED_PLAN', 'FINISHED'].includes(m.kind) && m.src?.some(s => s.k === 'ASK');
const first = s => clean(s || '').match(/^.+?[.!?](?=\s|$)/s)?.[0] || clean(s || '');
/** The few turning points since the last look, the newest first. Plain rules on what the notes and the records hold. Only what weighs most says more than its title, so that all of it is read in under a minute. */
export function mattered(ps = tiles()) {
  const all = [], add = (p, x) => { if (x.t > S.P.looked && x.t <= now()) all.push({ pid: p.pid, project: p.name, ...x, text: x.weight > 4 && x.text || '' }); }, go = (p, o) => to({ pid: p.pid, tid: null, step: null, side: null, ...o });
  for (const p of ps) {
    for (const n of p.needs.filter(n => !n.put)) { const x = workOf(n.work) && [...workOf(n.work).needs, ...workOf(n.work).ready].find(x => x.id === n.id); if (x) add(p, { works: [n.work], t: n.since, weight: n.ready ? 3 : QUESTION, word: n.ready ? 'ready for you' : 'waits for you', title: clean(n.title), text: first(x.why), behind: x.behind, href: go(p, { tid: n.task }) }); }
    for (const [k, l] of Object.entries(p.leads)) if (BROKE[l.state] && !p.needs.some(n => n.work === k && !n.ready && !n.put)) add(p, { works: [k], t: l.since || l.last, weight: 7, word: l.state === 'STILL' ? 'silent' : 'failed', title: `${l.name}: ${BROKE[l.state]}`, text: l.why, behind: { kind: 'COMMAND' }, href: go(p, { side: 'lead:' + k }) });
    for (const k of p.works) for (const m of workOf(k)?.moments || []) if (m.matters >= (TURNS.includes(m.kind) ? 4 : 5) && !ownWords(m) && !overtaken(m.headline, m, workOf(k))) add(p, { works: [k], t: m.t, weight: m.matters, word: KIND[m.kind], title: clean(m.headline), text: overtaken(first(m.effect), m, workOf(k)) ? '' : first(m.effect), behind: m.behind, m: { id: m.id, work: k }, href: go(p, { side: 'lead:' + k }) });
    for (const t of p.tasks) { const s = t.steps.at(-1); if (t.state === 'DONE' && s?.end) add(p, { works: t.works, task: t.id, t: s.end, weight: 3, word: KIND.FINISHED, title: t.title, text: '', behind: t.steps.map(s => s.behind).filter(b => b && b.kind !== 'NO_TEST').pop() || s.behind, href: go(p, { tid: t.id, step: t.steps.length - 1 }) }); }
  }
  const out = []; for (const x of all.sort((a, b) => b.weight - a.weight || b.t - a.t)) { const i = out.findIndex(y => alike(x, y)); if (i < 0) { if (out.length < MOST && (x.weight !== QUESTION || out.filter(y => y.weight === QUESTION).length < ASKS)) out.push(x); } else if (x.weight === out[i].weight && x.t < out[i].t) out[i] = x; }   // said twice: the time when it was first true
  return out.sort((a, b) => b.t - a.t);
}
