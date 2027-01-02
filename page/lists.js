// The lists on the left: inside a project all projects with an open session, inside a task also the tasks of that project.
import { S, plural } from '/common.js';
import { html, raw, sign, taskWord, WORD } from '/draw.js';
import { leadFor, LEAD } from '/pages.js';
import { here, to, page, tiles, tasksOf, stateOf, openNeeds, results } from '/state.js';

// A row keeps its place as long as the owner goes from page to page inside the projects. A new one goes where it belongs, and nothing else changes its order.
const orders = new Map();
export const forgetOrder = () => orders.clear();
export function inOrder(key, items, id) {
  const old = orders.get(key) || [], by = new Map(items.map(x => [id(x), x])), out = old.filter(k => by.has(k)), natural = [...by.keys()];
  natural.forEach((k, i) => { if (out.includes(k)) return; const next = natural.slice(i + 1).find(n => out.includes(n)); out.splice(next === undefined ? out.length : out.indexOf(next), 0, k); });
  orders.set(key, out); return out.map(k => by.get(k));
}
const row = (key, href, now, s, name, word) => html`<li><a data-key="${key}" href="${href}" ${now ? raw(`aria-current="${now}"`) : ''}>${sign(s)}<span><b>${name}</b><span class="w">${word}</span></span></a></li>`;
const RANK = { NEEDS: 0, LIMIT: 1, STILL: 1, WORKING: 2, WAITING: 2, STILL_RUNNING: 3, ASKS: 3, REST: 4, HALTED: 4, PUT: 4, AWAY: 4, CLOSED: 5 };
const LOOK = { STILL_RUNNING: ['WORKING', 'Closed, still running'], CLOSED: ['CLOSED', 'Closed'], HALTED: ['HALTED', 'You stopped it'] };
function wordOf(p, s) {   // the state, and what else waits for the owner there
  const later = openNeeds(p).filter(c => !c.n.urgent).length, ready = results(p).length, w = LOOK[s]?.[1] || WORD[s];
  return [w, s !== 'NEEDS' && later > (s === 'ASKS') && plural(later, 'question'), s !== 'NEEDS' && !later && ready && `${plural(ready, 'result')} ready`].filter(Boolean).join(', ');
}
export function lists(p, t) {
  const code = here.tid === 'code' || here.step === 'code', talk = here.tid === 'talk', at = pid => to({ pid, tid: code ? 'code' : talk ? 'talk' : null, step: null, side: null }),   // from the code of one to the code of the other
    ls = talk ? inOrder(p.pid + '/talk', Object.entries(p.leads).filter(([k, l]) => l.alive || k === leadFor(p) || page.open.has('list:closed')).sort(([, a], [, b]) => b.alive - a.alive || b.last - a.last), x => x[0]) : [], shut = talk ? Object.keys(p.leads).length - ls.length : 0,
    ps = inOrder('', tiles().sort((a, b) => RANK[stateOf(a)] - RANK[stateOf(b)]), x => x.pid);
  const rest = (S.P.projects || []).filter(x => !ps.some(y => y.pid === x.pid)).sort((a, b) => b.last - a.last), all = page.open.has('list:others'), some = rest.filter((x, i) => all || rest.length < 7 || i < 4 || x.pid === p.pid);
  const ts = t && inOrder(p.pid, tasksOf(p), x => x.id), old = t ? p.tasks.filter(x => x.old) : [], oldOpen = page.open.has('list:old') || t?.old && old.length < 6, task = x => row('lt:' + x.id, to({ tid: x.id, step: code ? 'code' : null, side: null }), x === t && 'page', x.state, x.title, taskWord(x));
  return html`<nav class="list projects" aria-label="Projects"><div class="in"><h2 class="label">Projects</h2>${ps.length > 0 && html`<ul>${ps.map(x => { const s = stateOf(x); return row('lp:' + x.pid, at(x.pid), x.pid === p.pid && (here.tid ? 'true' : 'page'), LOOK[s]?.[0] || s, x.name, wordOf(x, s)); })}</ul>`}
    ${rest.length > 0 && html`<p class="others">${ps.length ? 'Other projects: ' : ''}${some.map((x, i) => html`${i > 0 && ', '}<a href="${at(x.pid)}" ${x.pid === p.pid ? raw(`aria-current="${here.tid ? 'true' : 'page'}"`) : ''}>${x.name}</a>${x.running && ' (still running)'}`)}${rest.length > some.length && html`, <button class="link" data-open="list:others">${rest.length - some.length} more</button>`}</p>`}</div></nav>
  ${t && html`<nav class="list ofproject" aria-label="Tasks of ${p.name}"><div class="in"><h2 class="label">Tasks of ${p.name}</h2><ul>${ts.map(task)}${t.old && !oldOpen && task(t)}${oldOpen && old.map(task)}</ul>${old.length > 0 && !oldOpen && html`<button class="link muted" data-open="list:old">${plural(old.length - (t.old ? 1 : 0), 'older task')}</button>`}</div></nav>`}
  ${talk && html`<nav class="list ofproject" aria-label="Sessions of ${p.name}"><div class="in"><h2 class="label">Sessions of ${p.name}</h2><ul>${ls.map(([k, l]) => row('ls:' + k, to({ tid: 'talk', step: k, side: null }), k === leadFor(p) && 'page', l.state, l.name, l.state === 'CLOSED' ? 'Closed' : WORD[l.state]))}</ul>${shut > 0 && html`<button class="link muted" data-open="list:closed">${plural(shut, 'closed session')}</button>`}</div></nav>`}`;
}
