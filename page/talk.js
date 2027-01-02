// The conversation of one session, whole and live: what you wrote, what it said, and each step between. It is read and written as in the window of Claude Code.
import { S, h, read, at, plural, date, sameDay, clean } from '/common.js';
import { html, raw, sign, state, since, WORD, ask, sorry } from '/draw.js';
import { here, to, page, needsOf, keptOf, workOf } from '/state.js';
import { top, need, leadFor, LEAD } from '/pages.js';
import { rich, doc, learn, to as thing } from '/reader.js';
import { answeredHere } from '/send.js';
import { windowBox, winKey } from '/window.js';

const R = (t, about) => raw(rich(t, about)), D = (t, about) => raw(doc(t, about)), STEP = 300;
const takes = new Map();   // session -> how many entries of it are shown
export const older = k => { takes.set(k, (takes.get(k) || STEP) + 700); document.dispatchEvent(new Event('again')); };

// ---------- the steps between two texts, as one line of words ----------
const SORT = { Bash: 'ran', Read: 'read', Edit: 'changed', MultiEdit: 'changed', Write: 'changed', NotebookEdit: 'changed', Grep: 'searched', Glob: 'searched', WebSearch: 'looked up', WebFetch: 'looked up' };
const SAY = { ran: n => `ran ${plural(n, 'command')}`, read: n => `read ${plural(n, 'file')}`, changed: n => `changed ${plural(n, 'file')}`, searched: n => n === 1 ? 'searched once' : `searched ${n} times`, 'looked up': n => `looked up ${plural(n, 'page')}`, other: n => plural(n, 'other step') };
function did(calls) {
  const by = {}; for (const e of calls) { const k = SORT[e.tool] || 'other'; (by[k] ||= new Set()).add(['read', 'changed'].includes(k) && e.file || e.n); }
  const s = Object.keys(SAY).filter(k => by[k]).map(k => SAY[k](by[k].size)).join(', '); return s[0].toUpperCase() + s.slice(1);
}
const MARK = { RUNNING: 'NOW', BACKGROUND: 'WAIT', OK: 'DONE', FAILED: 'FAIL', STOPPED: 'HALTED', REJECTED: 'LOST', BLOCKED: 'LOST' }, AFTER = { FAILED: 'failed', STOPPED: 'stopped', REJECTED: 'you said no', BLOCKED: 'not allowed', BACKGROUND: 'runs in the background' };
const stepRow = (k, e) => e.k === 'THINK' ? html`<li class="think" data-key="e${e.n}">${clean(e.text)}</li>` : html`<li data-key="e${e.n}">${sign(MARK[e.status] || 'DONE')}<span>${raw(thing(k, { rec: { n: e.n, agent: '' } }, h(e.title || e.tool)))}${(e.add > 0 || e.rem > 0) && html` <span class="fact">${e.add > 0 && html`<span class="good">+${e.add}</span>`} ${e.rem > 0 && html`<span class="bad">-${e.rem}</span>`}</span>`}${AFTER[e.status] && html` <span class="fact ${e.status === 'FAILED' && 'bad'}">${AFTER[e.status]}</span>`}</span></li>`;
const LAST = 4;   // so many of the newest steps stand open while it works
function steps(k, l, live) {
  const calls = l.filter(e => e.k === 'CALL'), bad = calls.filter(e => e.status === 'FAILED').length, key = `g${l[0].n}`; if (l.length === 1 && calls.length) return html`<ul class="steps one" data-key="${key}">${stepRow(k, l[0])}</ul>`;
  const old = live ? l.slice(0, -LAST) : l, now_ = live ? l.slice(-LAST) : [], words = old.some(e => e.k === 'CALL') ? did(old.filter(e => e.k === 'CALL')) : 'It thought about it';
  return html`<div class="steps" data-key="${key}">${old.length > 0 && html`<details><summary>${words}${bad > 0 && !live && html` <span class="bad">${bad} failed</span>`}</summary><ul>${old.map(e => stepRow(k, e))}</ul></details>`}${now_.length > 0 && html`<ul>${now_.map(e => stepRow(k, e))}</ul>`}</div>`;
}
function helpers(p, k, l) {
  return html`<ul class="steps crew0" data-key="h${l[0].n}">${l.map(e => { const a = p.agents[e.helper] || Object.values(p.agents).find(a => a.lead === k && a.name === e.title); return html`<li data-key="e${e.n}">${sign(a ? a.st : MARK[e.status] || 'DONE')}<span>${a ? html`<button class="link" data-side="agent:${a.id}">${a.name}</button>` : raw(thing(k, { rec: { n: e.n, agent: '' } }, h(e.title)))} <span class="fact">subagent, ${(a ? WORD[a.st] : AFTER[e.status] || 'started').toLowerCase()}${a?.st === 'NOW' && a.line && `: ${clean(a.line)}`}</span></span></li>`; })}</ul>`;
}

// ---------- the stream ----------
const cut = (key, inner, long) => !long || page.open.has(key) ? inner : html`<div class="clip">${inner}</div><button class="link" data-open="${key}">Read all of it</button>`;
const WHO = { PROGRAM: 'A program wrote', AUTO: 'An automatic message', QUEUED: 'You, while it worked' };
function entry(p, k, e, last, boss) {
  const own = k + '#conv', pics = (e.text || '').match(/\[Image #\d+\]/g)?.length, yours = e.k === 'ASK' && !boss && !['PROGRAM', 'AUTO'].includes(e.via);
  if (e.k === 'ASK') return html`<li class="${yours ? 'you' : 'other'}" data-key="e${e.n}"><span class="label">${boss && !WHO[e.via] ? `The session ${boss} wrote` : WHO[e.via] || 'You'}, ${at(e.t)}${pics > 0 && `, with ${plural(pics, 'picture')}`}</span>${cut('ask' + k + e.n, yours ? html`<div class="doc"><p class="own0">${R((e.text || '').replace(/\[Image #\d+\]\s*/g, ''), own)}</p></div>` : D(clean(e.text || ''), own), (e.text || '').length > 1500)}</li>`;
  if (e.k === 'PEER') return html`<li class="other" data-key="e${e.n}"><span class="label">Another session wrote, ${at(e.t)}</span>${cut('ask' + k + e.n, D(e.text || '', own), (e.text || '').length > 900)}</li>`;
  if (e.k === 'SAY') return html`<li class="it" data-key="e${e.n}">${D(e.text || '', own)}${/…$/.test(e.text || '') && html`<p>${raw(thing(k, { rec: { n: e.n, agent: '' } }, 'Read all of it'))}</p>`}${last && html`<span class="fact">${at(e.t)}</span>`}</li>`;
  if (e.k === 'COMMAND') return html`<li class="you ran" data-key="e${e.n}"><span class="label">You ran, ${at(e.t)}</span><code>${e.text}</code>${e.out && cut('ask' + k + e.n, html`<pre>${e.out}</pre>`, e.out.split('\n').length > 14 || e.out.length > 1500)}</li>`;
  if (e.k === 'CALL') return html`<li class="asked" data-key="e${e.n}"><span class="label">${e.plan ? 'It made a plan' : 'It asked'}, ${at(e.t)}</span>${e.plan ? e.status !== 'RUNNING' && cut('ask' + k + e.n, D(e.plan, own), e.plan.length > 1200) : e.questions.map(q => html`<p><b>${q.question}</b><br>${e.answers?.[q.question] ? `You answered: ${e.answers[q.question]}` : html`<span class="muted">${e.status === 'RUNNING' ? 'Not answered yet.' : 'It was not answered.'}</span>`}</p>`)}${e.plan && html`<p class="fact">${{ OK: 'You accepted it.', RUNNING: 'It waits for your answer.' }[e.status] || 'You did not accept it as it was.'}</p>`}</li>`;
  if (e.k === 'NOTE') return html`<li class="mark0" data-key="e${e.n}">${raw(thing(k, { rec: { n: e.n, agent: '' } }, h(`${e.status === 'FAILED' ? 'Failed in the background' : 'Came back from the background'}: ${e.title || 'background work'}`)))}</li>`;
  if (e.k === 'STOP') return html`<li class="mark0" data-key="e${e.n}">You stopped it, ${at(e.t)}</li>`;
  if (e.k === 'COMPACT') return html`<li class="mark0" data-key="e${e.n}"><details><summary>The conversation was shortened here, ${at(e.t)}. What it kept</summary>${D(e.text || '', own)}</details></li>`;
  if (e.k === 'ERROR') return html`<li class="mark0 bad" data-key="e${e.n}">${e.text}, ${at(e.t)}</li>`;
  return '';
}
function stream(p, k, d, works) {
  const out = []; let group = [], crew = [], day = null; const es = d.stream, flush = live => { if (group.length) out.push(html`<li data-key="k${group[0].n}">${steps(k, group, live)}</li>`); if (crew.length) out.push(html`<li data-key="c${crew[0].n}">${helpers(p, k, crew)}</li>`); group = []; crew = []; };
  es.forEach((e, i) => {
    if (e.k === 'CALL' && !e.questions && !e.plan || e.k === 'THINK') { const h_ = ['Agent', 'Task'].includes(e.tool); if (h_ ? group.length : crew.length) flush(); (h_ ? crew : group).push(e); return; }
    flush(); if (day === null || !sameDay(day, e.t)) { if (day !== null || !sameDay(e.t, Date.now() + S.skew)) out.push(html`<li class="day" data-key="d${e.n}">${date(e.t)}</li>`); day = e.t; }
    const next = es.slice(i + 1).find(x => !['THINK', 'NOTE'].includes(x.k)); out.push(entry(p, k, e, e.k === 'SAY' && (next ? ['ASK', 'PEER', 'COMMAND'].includes(next.k) : !works), d.boss));
  });
  flush(works); return out;
}
/** What it does at this moment, at the end of the conversation. */
function doing(p, k, l, w) {
  const open = (w?.open || []).filter(c => c.tool !== 'AskUserQuestion'), team = Object.values(p.agents).filter(a => a.lead === k && a.st === 'NOW').length, now_ = open.at(-1);
  if (l.state === 'NOW') return html`<p class="doing" data-key="doing" role="status">${sign('NOW')}<span><b>Working</b>${w?.turn && Date.now() + S.skew - w.turn > 60_000 && ` for ${since(w.turn)}`}${now_ ? html`. Now: ${clean(now_.title)}` : '. It thinks or writes.'}${team > 0 && ` ${plural(team, 'subagent')} at work.`}</span></p>`;
  if (l.state === 'WAIT') return html`<p class="doing" data-key="doing" role="status">${sign('WAIT')}<span><b>Waiting</b> for ${team ? plural(team, 'subagent') : 'a command in the background'}. It goes on by itself, and you can write to it now.</span></p>`;
  return ['REST', 'CLOSED', 'NEEDS'].includes(l.state) ? '' : html`<p class="doing" data-key="doing">${state(l.state, { HALTED: 'You stopped it' }[l.state])}</p>`;
}
export function talkPage(p) {
  const k = leadFor(p), l = p.leads[k]; if (!l) return html`${top(p, 'talk')}<p class="muted wait">No session of this project is known.</p>`;
  const w = workOf(k), take = takes.get(k) || STEP, g = ask('conv:' + k, `${w?.tip}:${w?.last || l.last}:${l.state}:${take}`, () => read('/read/conversation', { id: k, take }).then(d => { learn(k + '#conv', d.links); return d; })), d = g.d, works = ['NOW', 'WAIT'].includes(l.state);
  const all = Object.keys(p.leads).sort((a, b) => p.leads[b].alive - p.leads[a].alive || p.leads[b].last - p.leads[a].last), n = Object.values(p.agents).filter(a => a.lead === k).length;
  const cards = page.past ? [] : [...needsOf(p), ...keptOf(p)].filter(c => c.n.work === k && !c.n.ready && !(c.x.settled && answeredHere(c.x.id))), put = needsOf(p, true).filter(c => c.n.work === k && c.n.put && !c.x.settled && !c.n.ready && !page.done.has(c.n.id));
  return html`${top(p, 'talk')}<div class="talkhead">${all.length > 1 ? html`<select data-lead="1" aria-label="Which session">${all.map(x => html`<option value="${x}" ${x === k ? raw('selected') : ''}>${p.leads[x].name} (${LEAD[p.leads[x].state]})</option>`)}</select>` : html`<h2>${l.name}</h2>`}<span class="fact">${all.length < 2 && LEAD[l.state]}${S.P.machines.length > 1 && ` on ${l.machine}`}</span><span class="talkdo">${n > 0 && html`<a class="link" href="${to({ tid: 'team', step: null, side: null })}">${plural(n, 'subagent')}</a>`}<button class="link" data-side="lead:${k}">Its tasks, files and tests</button></span></div>
  <section class="conv" data-key="conv:${k}" aria-label="The conversation">${g.bad && !d ? sorry(g.bad) : !d ? html`<p class="muted">Reading the conversation.</p>` : html`${d.more && html`<p class="more0"><button class="link" data-older="${k}">Show earlier ones</button></p>`}<ol>${stream(p, k, d, works)}</ol>${d.stream.length === 0 && html`<p class="muted">Nothing was said yet.</p>`}`}</section>
  ${doing(p, k, l, w)}${cards.map(need)}${put.map(c => html`<p class="muted wait" data-key="put:${c.n.id}">${c.n.title} You put this question away. <button class="link" data-showput="${c.n.id}">Show it</button></p>`)}${windowBox(winKey(k), { work: k })}`;
}
