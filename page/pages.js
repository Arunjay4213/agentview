// The four pages: all projects, one project, one task, the whole team of a project. Each returns its markup and changes nothing.
import { ifNothing, S, h, now, at, hm, plural, delta, clean, read } from '/common.js';
import { html, raw, sign, state, span, since, when, taskWord, WORD, KIND, ask, offWords, WAITS } from '/draw.js';
import { here, to, page, tiles, needsOf, keptOf, openNeeds, results, newest, putOf, askedBy, wants, stillOf, canPut, tasksOf, stateOf, currentStep, newStep, newsOf, fromWhen, leadsOfTask, workOf } from '/state.js';
import { rich, doc, to as thing, shotOf, elsewhere } from '/reader.js';
import { mattered, overtaken } from '/mattered.js';
import { answerBar, dockBox, known, leftover, mode, titleOf, openLine, answeredHere, onItsWay, drafted } from '/send.js';
import { changedFiles } from '/code/files.js';
import { showsWindow, winKey } from '/window.js';

const R = (text, about) => raw(rich(text, about));   // a text in which every name that leads somewhere is a link
const cap = s => s && s[0].toUpperCase() + s.slice(1);

// ---------- the line of steps ----------
const mini = t => html`<span class="mini" role="img" aria-label="${t.steps.map(s => `${s.title}: ${WORD[s.st]}`).join('. ')}">${t.steps.map((s, i) => html`${i > 0 && raw(`<i class="${s.st === 'NEXT' ? 'n' : ''}"></i>`)}${sign(s.st)}`)}</span>`;
const dots = (p, ids, max = 40) => { const l = ids.map(i => p.agents[i]).filter(Boolean).sort((a, b) => (a.st === 'DONE') - (b.st === 'DONE')); return html`<span class="dots" aria-hidden="true">${l.slice(0, max).map(a => html`<b class="${a.st}"></b>`)}</span>`; };
const DOING = { NEEDS: 'waiting for you', NOW: 'at work', WAIT: 'waiting', DONE: 'done', HALTED: 'stopped', FAIL: 'failed', CUT: 'ended in the middle of its work', LIMIT: 'stopped by an error or a limit', STILL: 'without a sign of work', AWAY: 'not reachable' };
const count = (as, f) => as.reduce((c, a) => (c[f(a)] = (c[f(a)] || 0) + 1, c), {});
const people = (p, ids) => { const as = ids.map(i => p.agents[i]).filter(Boolean), o = Object.entries(count(as, a => a.st)); return o.length === 1 ? `${plural(as.length, 'subagent')}${o[0][0] === 'DONE' ? '' : ' ' + DOING[o[0][0]]}` : Object.keys(DOING).filter(k => o.some(x => x[0] === k)).map(k => `${o.find(x => x[0] === k)[1]} ${DOING[k]}`).join(', '); };
/** How many sessions stand still because their question was put away. */
const standsStill = p => stateOf(p) === 'PUT' ? 0 : Object.keys(p.leads).filter(k => p.leads[k].alive && p.leads[k].state === 'NEEDS' && askedBy(p, k)?.n.put).length;
/** How many questions a tile names as put away. One that went with its finished task counts only while a session stands still because of it. */
const putAway = p => stateOf(p) === 'PUT' ? 0 : needsOf(p, true).filter(c => c.n.put && !c.n.ready && !c.x.settled && !page.done.has(c.n.id) && (c.x.blocks || !c.x.decided && !p.tasks.some(t => t.closed && t.id === c.n.task))).length;
export function crew(p) {   // the whole team in one line of words
  const all = Object.values(p.agents), c = count(all.filter(a => a.kind === 'subagent' || a.st !== 'DONE'), a => a.st), n = Object.values(p.leads).filter(l => l.alive).length, heads = all.filter(a => a.kind !== 'subagent' && a.st === 'DONE').length, out = [n ? plural(n, 'session') : 'No open session'];
  let named = false; const say = (k, w) => { if (c[k]) { out.push(`${named ? c[k] : plural(c[k], 'subagent')} ${w}`); named = true; } };
  say('NOW', 'at work'); say('NEEDS', 'waiting for you'); say('WAIT', 'waiting'); say('LIMIT', DOING.LIMIT); say('AWAY', 'not reachable'); say('FAIL', 'failed'); say('DONE', 'done'); say('HALTED', DOING.HALTED); say('CUT', DOING.CUT); if (heads) out.push(`${plural(heads, 'headless worker')} done`);
  const put = standsStill(p); if (put) out.push(`${put} waiting with a question that ${Object.keys(p.leads).some(k => askedBy(p, k)?.x.decided) ? 'is' : 'you'} put away`); return out.join(', ');
}
export function path(p, t, on, large) {
  const c = currentStep(t);
  return html`<ol class="path">${t.steps.map((s, i) => { const nx = t.steps[i + 1], dash = !nx || nx.st === 'NEXT', T = html`<div class="rail">${sign(s.st)}</div><div class="t">${s.title}${newStep(s) && !t.steps.slice(i + 1).some(newStep) && html` <span class="new">new</span>`}</div>`, U = html`${large && html`<div class="o">${R(clean(s.out) || (s.st === 'NEXT' ? 'Not started.' : ''), p.pid)}</div>`}
      ${s.agents.length > 1 && dots(p, s.agents, large ? 60 : 33)}<div class="w fact">${s.agents.length ? people(p, s.agents) : ''}</div>${large && s.st !== 'NEXT' && html`<div class="fact">${['NOW', 'WAIT', 'STILL', 'LIMIT', 'NEEDS'].includes(s.st) ? s.start && s.agents.some(i => p.agents[i]?.st !== 'DONE') ? 'for ' + since(s.start) : '' : s.end ? when(s.end) : ''}</div>`}${s.beside && html`<div class="fact beside" title="${t.steps[i - 1].title}">${large ? html`at the same time<span class="as"> as "${t.steps[i - 1].title}"</span>` : 'at the same time'}</div>`}`;
    return html`<li class="${s.st} ${i === c && 'cur'} ${dash && 'dash'} ${large && i === on && 'on'}">${large ? html`<button data-step="${i}" ${i === on ? raw('aria-current="step"') : ''} aria-label="Step ${i + 1}, ${s.title}, ${WORD[s.st]}">${T}</button>${U}` : html`<a class="stp" href="${to({ pid: p.pid, tid: t.id, step: i, side: null })}">${T}${U}</a>`}</li>`; })}</ol>`;
}

// ---------- what needs the owner ----------
const VERB = { PERMISSION: 'Decide', QUESTION: 'Answer', READY: 'Look', DO: 'Open' };   // what the agent asks the owner to do is not answered, it is done
const verb = c => c.n.ready ? 'Look' : c.x.tool || c.x.permission ? 'Decide' : VERB[c.n.kind] || 'Answer';
export const opens = (x, w, first = 'btn main') => (x.open || []).map((o, i) => thing(w.id, o.to || w.links?.[o.name.replace(/\.$/, '')] || {}, h(o.label), i ? 'btn' : first)).join('');
// All of what it wants to run. A long one scrolls in its box, and says how long it is.
const toRun = (x, w) => { const n = x.asked.split('\n').length, long = n > 9 || x.asked.length > 700; return html`${x.left === null && x.tool !== 'ExitPlanMode' ? html`<p class="fact">What its window shows of it</p>` : long && html`<p class="fact">${n > 1 ? `${n} lines` : `${x.asked.length} letters`}, scroll in the box to read all of it</p>`}${x.tool === 'ExitPlanMode' ? html`<div class="ask0 plan0" tabindex="0">${raw(doc(x.asked, w?.id))}</div>` : html`<pre class="ask0" tabindex="0">${x.asked}</pre>`}${x.left ? html`<p class="bad">${x.left} more letters do not fit here. Read them in its window before you allow it.</p>` : x.left === null && html`<p class="bad">This may not be all of it. Read it in its window before you allow it.</p>`}${(x.left || x.left === null) && raw(openLine(w?.send?.open))}`; };
const off = (c, label) => page.done.has(c.n.id) ? html`<button class="link muted" data-undismiss="${c.n.id}">Undo</button>` : html`<button class="link muted" data-dismiss="${c.n.id}">${label}</button>`;
const closed = x => html`<p>${x.settled.how}</p>${x.settled.said && html`<p>You said: ${x.settled.said}</p>`}<p class="fact">${at(x.settled.t)}</p>${x.settled.still && html`<p><button class="link" data-side="lead:${x.work}" data-write>Write to it</button></p>`}${x.settled.read && html`<div class="actions">${workOf(x.work) && raw(opens(x, workOf(x.work), 'btn'))}<button class="btn" data-side="lead:${x.work}">Read its last message</button></div>`}${raw(leftover(x.id))}${(page.done.has(x.id) ? html`<p class="muted">Closed.</p>` : html`<div class="actions"><button class="btn" data-letgo="${x.id}">Close</button></div>`)}`;
// One line on a tile or in the list of tasks. It leads to the whole card.
export function brief(p, c, where) {
  const { n, x } = c; if (x.settled) return html`<div class="ask done" data-key="${n.id}">${sign('DONE')}<span>${n.title} <span class="muted">${x.settled.how}</span></span></div>`;
  if (page.done.has(n.id)) return html`<div class="ask done" data-key="${n.id}"><span class="muted">${n.title} (put away)</span>${off(c)}</div>`;
  return html`<div class="askrow"><a class="ask ${n.ready ? 'result' : n.urgent ? '' : 'later'}" data-key="${n.id}" href="${to({ pid: p.pid, tid: n.task, step: null, side: null })}"><span>${n.title}${where === 'project' && html` <span class="fact">${n.ready ? /\bready\b/i.test(n.title) ? '' : 'ready' : `for ${since(n.since)}${n.urgent ? '' : ', can wait'}`}</span>`}</span><span class="btn ${n.urgent ? 'main' : ''}">${verb(c)}</span></a>${!x.blocks && !page.past && off(c, n.ready ? 'Got it' : 'Not now')}</div>`;
}
const UNSEEN = /\b(?:records?|picture) (?:do|does) not (?:show|say|hold|tell)\b/i;   // written before the window was read. The card shows the command itself
const fromWindow = title => /Its window shows|in its window\.$/.test(title);   // the records do not hold the question yet, so its window gives the title
const stay = cs => { for (const c of cs) page.whole.add(c.n.id); return cs; };
// The whole card: what to know, everything to look at, and the answer.
export function need(c) {
  const w = workOf(c.n.work), high = page.tall.get(c.n.id), box = (cls, label, inner) => html`<section class="need ${cls}" tabindex="-1" data-need="${c.n.id}" aria-label="${label}"${high ? raw(` style="min-height:${+high}px"`) : ''}><span class="label">${label}</span><h2>${c.x.settled || fromWindow(c.n.title) ? titleOf(c.x) : c.n.title}</h2>${inner}</section>`;
  if (c.x.settled) return box('settled', `${c.x.kind === 'READY' ? 'Was ready for you' : 'You were asked'}, ${at(c.x.first || c.x.since)}`, closed(c.x));
  if (c.n.ready) return box('result', `Ready for you, since ${at(c.x.first || c.x.since)}`, html`<p>${R(c.x.why, w.id)}${c.x.offer && html` It also asks: ${R(clean(c.x.offer), w.id)}`}</p><div class="actions">${raw(opens(c.x, w))}${mode(w) !== 'NONE' && html`<button class="btn" data-side="lead:${w.id}" data-write="1">${c.x.offer ? 'Answer it' : 'Write to it'}</button>`}${off(c, 'Got it')}</div>`);
  const x = known(c.x, w); return box(c.n.urgent ? '' : 'later', c.n.urgent ? `Needs you now, for ${since(x.first || x.since)}` : `Can wait, since ${at(x.first || x.since)}`, html`
    ${x.title !== c.n.title && !fromWindow(c.n.title) && html`<p class="strong">${x.title}</p>`}${x.why && !(x.tool && UNSEEN.test(x.why)) && html`<p>${R(x.why, w.id)}</p>`}${x.open?.length > 0 && html`<div class="actions">${raw(opens(x, w, 'btn'))}</div>`}${x.tool && toRun(x, w)}${x.tool === 'Read' && !Object.values(w.links || {}).some(l => l.path && x.asked?.includes(l.path)) && html`<p class="fact">Agentview shows a file only after an agent has read or written it, so you cannot open this one here yet.</p>`}
    ${!page.past && raw(answerBar(x, w, true))}
    ${answeredHere(x.id) || onItsWay(x.id) ? '' : html`<p class="none">${page.done.has(x.id) && 'Put away. '}${x.recommends && html`Advice: ${R(x.recommends, w.id)} `}${ifNothing(x) && html`If you do nothing: ${R(ifNothing(x), w.id)} `}${!x.blocks && off(c, 'Not now')}</p>`}`);
}

// ---------- all projects ----------
// The one fact that matters most, and below it plain numbers with the marks of the tiles. No names and no sentences: the tiles say which project it is.
const silent = ps => ps.filter(p => stateOf(p) === 'STILL').length;
function headline() {
  const P = newest(), ps = tiles(P), questions = ps.flatMap(openNeeds), urgent = questions.filter(c => c.n.urgent).length, stuck = ps.filter(p => ['LIMIT', 'STILL'].includes(stateOf(p))).length, reading = P.reading_open;
  if (urgent && questions.some(c => c.n.urgent && c.n.kind === 'DO')) return `${plural(new Set(questions.filter(c => c.n.urgent).map(c => c.n.work)).size, 'session needs', 'sessions need')} you now`;   // an error is no question
  const asked = (P.machines || []).filter(m => WAITS[m.reach]);   // what is asked there is not known now, so no number is the whole one
  if (urgent) return `${asked.length ? 'At least ' : ''}${plural(urgent, 'question needs', 'questions need')} you now`;
  if (stuck) return silent(ps) === stuck ? `No sign of work in ${plural(stuck, 'project')}` : `${plural(stuck, 'project is', 'projects are')} stuck`;
  if (asked.length) return asked.map(m => `${m.name} ${WAITS[m.reach]}`).join(', ');
  if (reading) return `Still reading ${plural(reading, 'open session')}`;   // before that nobody can say that nothing needs the owner
  return ps.length || P.projects?.some(p => p.put) ? 'Nothing needs you right now' : 'No session is open';
}
function counts(ps) {
  const urgent = ps.flatMap(openNeeds).filter(c => c.n.urgent).length, waits = ps.flatMap(openNeeds).filter(c => !c.n.urgent), later = waits.length, ready = ps.flatMap(results).length, stuck = ps.filter(p => ['LIMIT', 'STILL'].includes(stateOf(p))).length, working = ps.filter(p => stateOf(p) === 'WORKING').length, reading = S.P.reading_open;
  const out = [urgent && stuck && html`${sign('STILL')}${silent(ps) === stuck ? `No sign of work in ${plural(stuck, 'project')}` : `${plural(stuck, 'project')} stuck`}`, later && html`<i class="mark later"></i>${waits.some(c => c.n.kind === 'DO') ? plural(new Set(waits.map(c => c.n.work)).size, 'session') : plural(later, 'question')} can wait`, ready && html`<i class="mark ready"></i>${plural(ready, 'result')} to look at`, working && html`${sign('WORKING')}${plural(working, 'project')} working`, reading && (urgent || stuck) && html`${sign('WAITING')}${plural(reading, 'open session')} still being read`].filter(Boolean);
  return out.length > 0 && html`<ul class="counts">${out.map(x => html`<li>${x}</li>`)}</ul>`;
}
export const settledSince = ps => (S.P.settled || []).filter(x => !page.touched.has(x.id) && !x.settled.here && !x.closed && ps.some(p => p.works.includes(x.work)));
const group = p => p.needs.some(n => n.urgent && !n.put) ? 0 : ['LIMIT', 'STILL'].includes(stateOf(p)) ? 1 : ['WORKING', 'WAITING'].includes(stateOf(p)) ? 2 : 3;
/** The owner comes to the first page. The projects stand where they stood, only one that needs the owner since then goes to the front. */
export function comeHome() { const hot = tiles().filter(p => group(p) === 0).map(p => p.pid), front = page.order.length ? hot.filter(i => !page.hot.has(i)) : []; page.order = [...front, ...page.order.filter(i => !front.includes(i))]; page.hot = new Set(hot); page.big &&= { pid: page.big.pid }; }
/** Which of three gets the tall place: the one with the most to show. It keeps the place while the owner looks, and later as long as no other one has clearly more. */
function tallest(ps) {
  const pids = ps.map(p => p.pid).join(); if (page.big?.pids === pids) return ps.findIndex(p => p.pid === page.big.pid);
  const much = p => 2 + 3 * Math.min(4, needsOf(p).length) + p.tasks.filter(t => !t.old && t.state !== 'DONE').slice(0, 6).reduce((n, t) => n + (t.out ? 3 : 1), 0) + 2 * Math.min(5, Object.values(p.agents).filter(a => a.st === 'NOW').length), l = ps.map(much), old = ps.findIndex(p => p.pid === page.big?.pid), i = old >= 0 && l[old] * 1.5 >= Math.max(...l) ? old : l.indexOf(Math.max(...l));
  page.big = { pids, pid: ps[i].pid }; return i;
}
/** The one question before the small model gets anything. It stands on the first page and in "Ask" until it is answered. */
export function mayWrite() {
  return !page.past && page.live.model?.state === 'not asked' && html`<section class="mayi" data-key="mayi"><p>May a small model of your Claude plan write the short sentences? It gets parts of your sessions.</p><span><button class="btn" data-do="small-model" data-on="1">Yes</button><button class="btn" data-do="small-model" data-on="">No, only the records</button></span></section>`;
}
export function home() {
  const from = p => Math.min(...Object.values(p.leads).filter(l => l.alive).map(l => l.start), Infinity);
  const ps = tiles().sort((a, b) => group(a) - group(b) || from(a) - from(b)); page.order = [...page.order, ...ps.map(p => p.pid).filter(i => !page.order.includes(i))]; ps.sort((a, b) => page.order.indexOf(a.pid) - page.order.indexOf(b.pid));   // the order of the moment when the owner came here: a tile does not change its place while somebody reads
  const rest = (S.P.projects || []).filter(p => !ps.some(x => x.pid === p.pid)).sort((a, b) => b.last - a.last), news = newsOf(ps).length, off_ = settledSince(ps), gone = off_.filter(x => x.kind !== 'READY').length, past = off_.length - gone, n = ps.length;
  const cells = ps.map(p => tile(p, n));
  const top = page.past ? 0 : mattered(ps).length, parts = [top && html`<button class="link" data-side="news" data-part="most">${plural(top, 'important thing')}</button>`, news && html`<button class="link" data-side="news" data-part="done">${plural(news, 'step')} finished</button>`, gone && html`<button class="link" data-side="news" data-part="left">${plural(gone, 'question')} closed</button>`, past && !top && !news && !gone && html`<button class="link" data-side="news" data-part="left">${plural(past, 'older result')} replaced</button>`].filter(Boolean);
  const shown = page.open.has('others') ? rest : rest.slice(0, 8), sleeping = offWords(S.P.machines.filter(m => m.reach !== 'HERE' || m.problem).map(m => m.name));
  return html`<div class="head"><h1 data-key="headline">${headline()}</h1>${counts(ps)}<p class="sub">${parts.length ? html`${(top > 0 || news > 0 || !gone) && html`<button class="link" data-side="news" data-part="${top ? 'most' : news ? 'done' : 'left'}">What is new since ${at(S.P.looked)}</button>`}${gone > 0 && html`${(top > 0 || news > 0) && ', '}<button class="link" data-side="news" data-part="left">${plural(gone, 'question')} closed</button>`}` : `Nothing finished since ${at(S.P.looked)}`}${!page.past && !S.P.demo && html`<button class="btn" data-side="new">New session</button>`}</p></div>${mayWrite()}
  ${n ? html`<div class="tiles ${n === 1 ? 'one' : n === 2 || n === 4 ? 'two' : ''}">${cells}</div>` : !S.P.projects?.some(p => p.put) && html`<div class="empty"><p>When you start claude in any folder on this computer, its project appears here by itself.</p><p class="muted">Nothing has to be set up. This page only reads the records that Claude Code writes. To see it with invented work, type <code>agentview demo</code> in a terminal.</p></div>`}
  <div class="foot">${rest.length > 0 && html`<p><span class="muted">${n ? 'Other projects:' : 'Your projects:'}</span> ${shown.map((p, i) => html`${i > 0 && ', '}<a data-key="o:${p.pid}" href="${to({ pid: p.pid, tid: null, step: null, side: null })}">${p.name}</a>${p.running && html` <span class="muted">(still running)</span>`}${p.put && stateOf(p) === 'PUT' && html` <span class="muted">(its question is put away)</span>`}`)}${rest.length > shown.length && html`, <button class="link" data-open="others">${rest.length - shown.length} more</button>`}</p>`}${sleeping && html`<p class="muted">${sleeping}</p>`}${openThere()}${S.P.demo && html`<p class="muted">${S.P.demo}</p>`}</div>`;
}
function tile(p, n) {
  const s = stateOf(p), ts = tasksOf(p), going = ts.filter(t => t.state !== 'DONE'), show = going.slice(0, 3), more = going.length - show.length, done = ts.length - going.length, cs = needsOf(p).sort((a, b) => b.n.urgent - a.n.urgent || a.n.ready - b.n.ready);
  const own = to({ pid: p.pid, tid: null, step: null, side: null }), busy = Object.values(p.agents).filter(a => a.st === 'NOW' && a.kind === 'subagent').length;
  const put = putAway(p), small = [put > 0 && `${plural(put, 'question')} put away`, more > 0 && plural(more, 'more task'), done > 0 && (p.noted ? plural(done, 'finished task') : plural(done, 'session not at work', 'sessions not at work'))].filter(Boolean).join(', ');
  return html`<section class="tile ${cs.some(c => c.n.urgent) && 'hot'}" data-key="p:${p.pid}" data-go="${own}"><div class="bar"><h2><a href="${own}">${p.name}</a></h2>${s === 'STILL_RUNNING' ? state('WORKING', 'Closed, still running') : s === 'CLOSED' ? state('CLOSED', 'Its last session was closed') : state(s, { HALTED: 'You stopped it', WORKING: busy > 1 && `${busy} agents working` }[s])}</div>
    <p class="now">${R(p.now || p.about, p.pid)}</p>
    ${cs.slice(0, 1).map(c => brief(p, c))}${cs.length > 1 && html`<p class="more1"><a href="${own}">${plural(cs.length - 1, 'more thing')} for you</a></p>`}
    ${show.length > 0 && html`<ul class="tasks">${show.map(t => html`<li><a href="${to({ pid: p.pid, tid: t.id, step: null, side: null })}">${t.title}</a>${mini(t)}${!page.past && doneButton(p, t, true)}</li>`)}</ul>`}
    <div class="tiledo"><span class="fact">${small && html`<a href="${own}">${small}</a>`}</span>${canPut(p) && html`<button class="btn" data-putproject="${p.pid}" data-on="1">Put away</button>`}<a class="btn" href="${to({ pid: p.pid, tid: 'code', step: null, side: null })}">Code</a><a class="btn" data-dock href="${to({ pid: p.pid, tid: 'talk', step: null, side: null })}">Conversation</a></div></section>`;
}

// ---------- what every project and every task offers ----------
const asksWith = (p, t) => { const cs = openNeeds(p).filter(c => c.n.task === t.id), c = cs.find(c => c.x.blocks); return c ? wants(c.x) : cs.length ? 'nothing' : ''; };   // what its session cannot go on without
const doneButton = (p, t, small) => page.past ? '' : html`<button class="${small ? 'link tick' : 'btn'}" data-taskdone="${t.id}" data-pid="${p.pid}" data-on="${t.closed ? '' : '1'}" data-asks="${asksWith(p, t)}">${t.closed ? 'Open it again' : 'Mark done'}</button>`;
/** What was put away is never lost: one quiet line where it belongs. first: a sentence that stands before it. */
const putLine = (all, first = '') => { const said = all.filter(c => c.x.decided), cs = all.filter(c => !c.x.decided), show = l => !page.past && html` <button class="link" data-showput="${l.map(c => c.n.id).join(' ')}">Show ${l.length === 1 ? 'it' : 'them'}</button>`; return html`${(cs.length > 0 || first) && html`<p class="muted wait" data-key="put">${first} ${cs.length > 0 && html`${plural(cs.length, 'question')} put away.${show(cs)}`}</p>`}${said.map(c => html`<p class="muted wait" data-key="put:${c.n.id}">${c.n.title}${/[.?!]$/.test(c.n.title) ? '' : '.'} ${decidedAt(c.x.decided)}${show([c])}</p>`)}`; };
/** Where a question was settled that its own session still asks. */
const decidedAt = ({ by, name, said }) => by === 'OWNER' ? `You decided this in "${name}": "${said}"` : `"${name}" said about this: "${said}"`;
const tab = (href, on, label) => html`<a href="${href}" data-name="${label}" ${on ? raw('aria-current="page"') : ''}>${label}</a>`;
const tabs = (p, on) => html`<nav class="tabs" aria-label="Parts of ${p.name}">${tab(to({ tid: null, step: null, side: null }), on === 'tasks', 'Tasks')}${tab(to({ tid: 'talk', step: here.tid === 'talk' ? here.step : null, side: null }), on === 'talk', 'Conversation')}${tab(to({ tid: 'code', step: null, side: null }), on === 'code', 'Code')}${tab(to({ tid: 'team', step: null, side: null }), on === 'team', 'Sessions and subagents')}</nav>`;
/** The same on all three pages of a project, so that the tabs stay where they are. What a page says about the project stands below them. */
export const top = (p, on) => html`<div class="title"><div><h1>${p.name}</h1></div><div class="acts"><button class="btn" data-side="new">New session</button></div></div>${tabs(p, on)}`;
/** The code of the whole project: each task with what its code does. A press opens the code itself. */
export function codePage(p) {
  const ts = p.tasks.slice().sort((a, b) => b.last - a.last), known_ = ts.filter(t => t.code), rest = ts.filter(t => !t.code && t.edits !== false), none = ts.length - known_.length - rest.length, url = t => to({ tid: t.id, step: 'code', side: null });
  return html`${top(p, 'code')}<div class="intro"><p class="big">${known_.length ? 'What the code of each task does. Click one to read its code.' : rest.length ? 'Click a task to read its code.' : 'No changed file is known for a task of this project.'}</p></div>
  ${known_.length > 0 && html`<ul class="codelist">${known_.map(t => html`<li data-key="ct:${t.id}" data-go="${url(t)}"><div><h2><a href="${url(t)}">${t.title}</a></h2></div><div><p>${t.code.about}</p><ul>${t.code.says.map(s => html`<li>${s}</li>`)}</ul></div><span class="btn">Read the code</span></li>`)}</ul>`}
  ${rest.length > 0 && html`<section class="sect"><h2 class="label">${known_.length ? 'Other tasks' : 'Tasks'}</h2><ul>${rest.map(t => html`<li class="row"><h3><a href="${url(t)}">${t.title}</a></h3><span class="muted">See its code</span></li>`)}</ul></section>`}
  ${none > 0 && known_.length + rest.length > 0 && html`<p class="muted">No changed file in this project is known for ${plural(none, 'other task')}.</p>`}
  ${changedFiles(p)}`;
}
/** The session whose question calls for the owner now, in this project or in this task. */
const calls = (p, t) => openNeeds(p).find(c => c.n.urgent && (!t || c.n.task === t.id))?.n.work;
/** "Message" on a tile: the tile speaks of what waits now, so the box begins with that session, unless words for another one stand in it. */
export const aim = p => { if (p && calls(p) && !Object.keys(p.leads).some(drafted)) page.talk.delete(p.pid + '/'); };
const able = w => !!w && mode(w) !== 'NONE' && (mode(w) !== 'DIRECT' || w.send.kinds.includes('MESSAGE')), rankIn = (p, k) => [able(workOf(k)), ['NOW', 'WAIT'].includes(p.leads[k].state), p.leads[k].last], firstOf = p => (a, b) => { const x = rankIn(p, a), y = rankIn(p, b); return y[0] - x[0] || y[1] - x[1] || y[2] - x[2]; };
/** The session whose conversation is open: the one in the address, or else the one that the message box of this project writes to, or that waits for the owner. It stays while the page is open. */
export function leadFor(p) {
  if (here.step && p.leads[here.step]) return here.step; const at0 = p.pid + '/talk', kept = page.talk.get(at0) || page.talk.get(p.pid + '/'); if (kept && p.leads[kept]) return kept;
  const open = Object.keys(p.leads).filter(k => p.leads[k].alive).sort(firstOf(p)), k = calls(p) || open[0] || lastLead(p); if (k) page.talk.set(at0, k); return k;
}
/** The message box below a conversation. It always writes to the session that is read there. */
function talkDock(p) {
  const k = leadFor(p), w = k && workOf(k), ask_ = k && askedBy(p, k); if (page.past || !w) return '';
  return html`<section class="dock" data-key="dock" aria-label="Write to this session">${raw(dockBox(w, '', w.send?.way === 'TMUX' ? String(html`<button class="link" data-${showsWindow(winKey(k)) ? 'shutwin' : 'openwin'}="${winKey(k)}">${showsWindow(winKey(k)) ? 'Hide its window' : 'Show its window'}</button>`) : '', ask_ ? ask_.n.put ? String(html`It asks: <b>${ask_.n.title}</b> <button class="btn" data-showput="${ask_.n.id}">Show it</button>`) : 'Answer the question above, then it goes on.' : '', '', true))}</section>`;
}
/** The message box. It writes to the session that waits for the owner, or else to the one that leads this task or this project, and the owner can choose another one. */
export function dock(p, t) {
  if (here.tid === 'talk') return talkDock(p); if (page.past || here.side) return ''; const at0 = `${p.pid}/${t ? t.id : ''}`, by = firstOf(p);
  const open = Object.keys(p.leads).filter(k => p.leads[k].alive).sort(by), all = open.length ? open : [lastLead(p)].filter(Boolean), mine = t ? leadsOfTask(p, t).filter(k => all.includes(k)) : [], kept = page.talk.get(at0) || t && page.talk.get(`${p.pid}/${here.tid}`), k = kept && p.leads[kept] ? kept : (t ? mine : all).find(drafted) || all.find(k => k === calls(p, t)) || mine[0] || all[0], w = k && workOf(k); if (!w) return ''; page.talk.set(at0, k);   // from now on it stays: what somebody types must not go to another session, because that one began to work or this one was closed
  const l = p.leads[k], ask_ = askedBy(p, k), pick = html`<span class="label">Message</span> ${all.length > 1 || !all.includes(k) ? html`<select data-talk="${at0}" aria-label="Which session">${(all.includes(k) ? all.slice() : [k, ...all]).sort((a, b) => p.leads[a].start - p.leads[b].start).map(x => html`<option value="${x}" ${x === k ? raw('selected') : ''}>${p.leads[x].name}${p.leads[x].state !== 'CLOSED' && ` (${LEAD[p.leads[x].state]})`}</option>`)}</select>` : html`<b>${l.name}</b> <span class="muted">${LEAD[l.state]}</span>`}`;
  return html`<section class="dock" data-key="dock" aria-label="Message a session">${raw(dockBox(w, String(pick), String(html`<a class="link" href="${to({ tid: 'talk', step: k, side: null })}">Read the conversation</a>`), ask_?.n.put ? String(html`It asks: <b>${ask_.n.title}</b> <button class="btn" data-showput="${ask_.n.id}">Show it</button>`) : ask_ && t && ask_.n.task === t.id && here.step !== 'code' ? String(html`It waits for your answer to <a class="link" data-toneed="${ask_.n.id}" href="${to({ side: null })}">the question above</a>.`) : ask_ ? String(html`It asks: <b>${ask_.n.title}</b> <a class="btn" data-toneed="${ask_.n.id}" href="${to({ tid: ask_.n.task || null, step: null, side: null })}">${verb(ask_)}</a>`) : '', all.length > 1 ? l.name : ''))}</section>`;
}

// ---------- one project: its main tasks ----------
const taskRow = (p, t, cs) => html`<li class="task" data-key="t:${t.id}" data-go="${to({ pid: p.pid, tid: t.id, step: null, side: null })}"><div><h2><a href="${to({ pid: p.pid, tid: t.id, step: null, side: null })}">${t.title}</a></h2>${t.out !== p.now && html`<p class="out">${R(clean(t.out), p.pid)}</p>`}<div class="taskdo">${state(t.state, taskWord(t))}${t.code && html`<a class="link" href="${to({ pid: p.pid, tid: t.id, step: 'code', side: null })}">See its code</a>`}${t.state !== 'DONE' && doneButton(p, t, true)}</div></div><div>${path(p, t)}${cs.map(c => brief(p, c, 'project'))}</div></li>`;
/** The session that was active last in a project where none is open. Its last message holds what stayed open. */
/** The questions that were open when their computer went off, of one project or of all. Nobody knows whether they still are, so they are not counted. */
const openThere = pid => (S.P.waited || []).map(x => { const w = S.P.works.find(w => w.id === x.work), p = S.P.projects.find(p => p.works.includes(x.work)); return p && w?.decision.state === 'MACHINE_UNREACHABLE' && (!pid || p.pid === pid) && html`<p class="muted wait">${S.P.machines.find(m => m.name === w.machine)?.reach in WAITS ? `Was open on ${w.machine} before` : `Was open when ${w.machine} went off`}: ${x.title}${!pid && html` (<a href="${to({ pid: p.pid, tid: null, step: null, side: null })}">${p.name}</a>)`}</p>`; });
const lastLead = p => Object.keys(p.leads).sort((a, b) => p.leads[b].last - p.leads[a].last)[0];
export function project(p) {
  const far = [...new Set(Object.values(p.leads).filter(l => l.alive && l.state === 'AWAY').map(l => l.machine))];   // no notes are written about a session that nobody can see now
  const ts = tasksOf(p), live = ts.filter(t => t.state !== 'DONE'), done = ts.filter(t => t.state === 'DONE'), old = p.tasks.filter(t => t.old), cs = [...needsOf(p), ...keptOf(p)], free = stay(cs.filter(c => page.whole.has(c.n.id) || !c.n.task || !live.some(t => t.id === c.n.task)));
  const row = t => html`<li class="row" data-key="t:${t.id}" data-go="${to({ tid: t.id, step: null, side: null })}"><h3><a href="${to({ tid: t.id, step: null, side: null })}">${t.title}</a></h3><span>${R(clean(t.out), p.pid)}</span>${t.closed ? html`<span class="fact">you marked it done${stillOf(p, t) && `. ${stillOf(p, t)}`} <button class="link" data-taskdone="${t.id}" data-pid="${p.pid}" data-on="">Undo</button></span>` : mini(t)}</li>`;
  return html`${top(p, 'tasks')}<div class="intro">${p.about && html`<p class="about">${p.about}</p>`}<p class="big">${R(p.now, p.pid)}${p.next && html` <span class="muted">Next: ${R(p.next.replace(/^next:?\s+/i, ''), p.pid)}</span>`}</p>${!p.open && lastLead(p) && html`<p class="lastwords"><button class="link" data-side="lead:${lastLead(p)}">Read the last message of this project, and answer it</button></p>`}</div>
  ${p.reading > 0 && html`<p class="muted wait">${plural(p.reading, 'older session')} of this project ${p.reading === 1 ? 'is' : 'are'} still being read. The tasks below can still change.</p>`}
  ${!p.open && p.away?.length > 0 && html`<p class="muted wait">${offWords(p.away)} Older sessions of this project lie there and are not shown.</p>`}
  ${openThere(p.pid)}
  ${!p.noted && html`<p class="muted wait">${far.length ? `${offWords(far)} The main tasks are named when it answers again.` : S.P.model?.state === 'off' ? 'The names of the tasks are switched off in the settings.' : S.P.model?.state === 'not asked' ? 'The tasks have no names yet, because the small model waits for your answer on the first page.' : 'The main tasks are being named.'} ${['off', 'not asked'].includes(S.P.model?.state) ? 'You' : 'Until then you'} see one line for each session.</p>`}
  ${p.put && !page.past && html`<p class="muted wait">You put this project away. <button class="link" data-putproject="${p.pid}" data-on="">Show it on the first page</button></p>`}
  ${free.map(need)}
  ${putLine(putOf(p, null))}
  ${live.length > 0 && html`<ul class="tasklist" aria-label="Main tasks">${live.map(t => taskRow(p, t, cs.filter(c => c.n.task === t.id && !free.includes(c))))}</ul>`}
  ${p.noted && !live.length && done.length > 0 && html`<p class="muted wait">No task is open. What was finished stands here:</p>`}
  ${done.length > 0 && html`<section class="sect"><h2 class="label">${p.noted ? 'Finished' : 'Sessions that do not work now'}, ${done.length}</h2><ul>${done.map(row)}</ul></section>`}
  ${old.length > 0 && html`<section class="sect"><details><summary>${plural(old.length, 'older task')}</summary><ul>${old.map(row)}</ul></details></section>`}`;
}

// ---------- one task: its whole way, one step of it, and what it changed ----------
/** A subagent that had finished can get another order. Its time counts from the last one. */
export const begunAt = a => a.since || a.start, nth = n => ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth'][n] || `${n}th`;
export function person(p, a, pid) {
  const d = a.st === 'NEEDS' ? `for ${since(a.last)}` : ['NOW', 'WAIT'].includes(a.st) ? `for ${since(begunAt(a))}` : a.end ? span(a.end - begunAt(a)) : '', side = 'agent:' + a.id;
  return html`<li class="${a.parent && 'child'}" data-key="a:${a.id}"><button data-side="${side}" ${pid ? raw(`data-pid="${h(pid)}"`) : ''} ${here.side === side ? raw('aria-current="true"') : ''}>${sign(a.st)}<b>${a.name}</b><span class="fact">${WORD[a.st].toLowerCase()}${d && (['NOW', 'WAIT', 'NEEDS'].includes(a.st) ? ' ' : ' after ') + d}${a.orders > 1 && `, ${nth(a.orders)} order`}</span>${a.line && html`<span class="l">${clean(a.line)}</span>`}</button></li>`;
}
export const happened = (m, links) => html`<li data-key="m${m.id}"><span class="label">${KIND[m.kind]}, ${when(m.t)}</span><br><b>${R(m.headline, links || m.work)}</b> ${R(m.effect, links || m.work)} <button class="link muted" data-proof="${m.id}" data-work="${m.work}">${page.open.has('m' + m.id) ? 'Hide the records' : 'Show the records'}</button>${page.open.has('m' + m.id) && html`<div data-slot="proof${m.id}" data-behind="${m.id}" data-of="${m.work}" class="recs"></div>`}</li>`;
/** The records behind a line of a list, one press away. */
export const records = m => html`<button class="link muted" data-proof="${m.id}" data-work="${m.work}">${page.open.has('m' + m.id) ? 'Hide the records' : 'Show the records'}</button>${page.open.has('m' + m.id) && html`<div data-slot="proof${m.id}" data-behind="${m.id}" data-of="${m.work}" class="recs"></div>`}`;
/** On the page of a task: what it means for the owner in one line. What happened opens below it. */
const worth = m => html`<li data-key="m${m.id}"><details><summary>${chev}<span>${R(m.effect && !overtaken(m.effect, m, workOf(m.work)) ? m.effect : m.headline, m.work)}</span></summary><p><span class="label">${KIND[m.kind]}, ${when(m.t)}</span> ${R(m.headline, m.work)} <button class="link muted" data-proof="${m.id}" data-work="${m.work}">${page.open.has('m' + m.id) ? 'Hide the records' : 'Show the records'}</button></p>${page.open.has('m' + m.id) && html`<div data-slot="proof${m.id}" data-behind="${m.id}" data-of="${m.work}" class="recs"></div>`}</details></li>`;
const chev = raw('<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2.5L7.5 6 4 9.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>');
export const fileRow = f => html`<li>${raw(thing(f.work, { path: f.file }, h(f.file.split('/').slice(-2).join('/'))))}<span class="fact">${f.created ? 'new' : 'changed'}, ${delta(f.add, f.rem)}</span></li>`;
/** The end of a path, as long as it needs to be to differ from the other ones. */
const tail = (f, fs) => { const cut = (x, n) => x.split('/').slice(-n).join('/'); let n = 2; while (n < f.split('/').length && fs.some(x => x !== f && cut(x, n) === cut(f, n))) n++; return cut(f, n); };
/** What the product looks like, from a picture that an agent of this task opened. It opens large, beside the early one of the same file. */
function look(p, t, l) {
  const z = l?.shown.at(-1), a = l?.shown.length > 1 && l.shown[0], open = (label, cls) => raw(thing(z.work, { look: { ...l, pid: p.pid, task: t.id } }, label, cls));
  if (z) return html`${open(`<img src="${h(shotOf(z))}" alt="How it looked, ${h(when(z.t))}" loading="lazy">`, 'shot')}<p class="small muted cap">${open('Latest picture')}, ${when(z.t)}${a && html`<br>${open({ BEFORE: 'The one before', EARLY: 'The early one' }[a.word])}`}</p>`;
  return l?.state === 'ELSEWHERE' && html`<p class="small muted cap">${elsewhere(l.away)}</p>`;
}
/** What the page of a task got first stays while it is open: a picture that comes or goes would move the text beside it. */
const lookOf = (key, l) => { if (l && page.look?.key !== key) page.look = { key, l }; else if (l && l.state === page.look.l.state) page.look.l = l; return page.look?.key === key ? page.look.l : null; };
function papers(t, ps, pics) {   // what its agents wrote for people: drafts, reports, pages. One line, so that the code stays in view
  ps = ps.filter((f, i) => ps.findIndex(x => x.file === f.file) === i); const names = ps.map(f => f.file), all = page.open.has('papers:' + t.id), some = all ? ps : ps.slice(0, 4);
  return html`<div class="hap papers"><h3 class="label">${ps.length ? 'Documents and pages' : 'From the records'}</h3><p>${some.map(f => html`<span data-key="d:${f.work}:${f.file}" title="${when(f.t)}">${raw(thing(f.work, { path: f.file, page: /\.html?$/i.test(f.file) }, h(tail(f.file, names))))}</span> `)}${ps.length > 4 && html`<button class="link muted" data-${all ? 'close' : 'open'}="papers:${t.id}">${all ? 'fewer' : `${ps.length - 4} more`}</button>`} ${pics && pics}</p></div>`;
}
export function task(p, t, on) {
  const s = t.steps[on], busy = s?.st === 'NOW' && !s.agents.length ? (t.others || []).filter(i => p.agents[i]?.st === 'NOW') : [], ids = s?.agents.length ? s.agents : busy, asked = ask(`t:${p.pid}:${t.id}`, t.rev, () => read('/read/task', { pid: p.pid, task: t.id })), more = asked.d, ms = (more?.moments || []).filter(m => m.agents.some(a => ids.includes(a)) || !ids.length && s?.start && m.t >= s.start && m.t <= (s.end || now())).slice(-4), cs = stay([...needsOf(p).filter(c => c.n.task === t.id || page.whole.has(c.n.id)), ...keptOf(p, t.id)]), lead = p.leads[s?.by] ? s.by : leadsOfTask(p, t)[0], l = p.leads[lead], pic = lookOf(`${p.pid}/${t.id}`, more?.look), going = i => ['NEEDS', 'STILL', 'NOW', 'WAIT'].includes(p.agents[i]?.st), seen = ids.length > 5 && !page.open.has('team:' + t.id) ? [...ids.filter(going), ...ids.filter(i => !going(i)).reverse()].slice(0, 4) : ids, many = ids.length > 2, all = page.open.has('lines:' + t.id);
  const code = here.step === 'code', head = html`<div class="title"><div><h1>${R(t.title, p.pid)}</h1><p class="big">${R(clean(t.out), p.pid)}</p></div><div class="acts ${pic?.shown.length > 0 && 'seen'}"><div class="actline">${state(t.state, taskWord(t))}${(t.closed || t.state !== 'DONE') && doneButton(p, t)}</div>${look(p, t, pic)}</div></div><nav class="tabs" aria-label="Parts of this task">${tab(to({ step: null, side: null }), !code, 'Steps')}${tab(to({ step: 'code', side: null }), code, 'Code')}</nav>`;
  if (code) return html`${head}<div class="under pic only"><section aria-label="The code of this task" data-slot="code" data-key="code:${p.pid}/${t.id}"></section></div><div data-slot="pieces" data-key="pieces:${p.pid}/${t.id}"></div>`;
  return html`${head}
  ${cs.map(need)}
  ${putLine(putOf(p, t.id), stillOf(p, t))}
  ${t.steps.length > 0 && html`<section class="walk" aria-label="The way of this task">${path(p, t, on, true)}</section>`}
  <div class="under pic"><section aria-label="This step">${s ? html`<div class="row1"><span class="label">Step ${on + 1} of ${t.steps.length}, ${WORD[s.st]}${s.end && !['NOW', 'NEXT'].includes(s.st) ? ', ' + when(s.end) : s.start && s.st === 'NOW' ? ', since ' + when(s.start) : s.seen && ['DONE', 'LOST'].includes(s.st) ? ' by ' + when(s.seen) : ''}</span>${l && html`<span class="led"><span class="label">Session</span> <button class="link" data-side="lead:${lead}" title="${l.name}">${l.name}</button></span>`}</div>
      <div class="sw"><h2>${R(s.title, p.pid)}</h2>${l && html`<button class="btn" data-side="lead:${lead}" aria-label="${openWord(l, lead)}: ${l.name}">${openWord(l, lead)}</button>`}</div>` : html`<p class="muted">No steps were noted for this task.</p>`}
      <div>${s && html`<p class="stepout twice">${R(clean(s.out) || (s.st === 'NEXT' ? 'Not started. It follows the step before it.' : ''), p.pid)}</p>`}${ids.length ? html`<ul class="people ${many && 'many'} ${all && 'all'}">${seen.map(i => person(p, p.agents[i]))}</ul>${seen.length < ids.length ? html`<button class="link muted" data-open="team:${t.id}" aria-expanded="false">${ids.length - seen.length} more in this step</button>` : ids.length > 5 && html`<button class="link muted" data-close="team:${t.id}" aria-expanded="true">Show fewer</button>`}${many && html`<button class="lines0" data-${all ? 'close' : 'open'}="lines:${t.id}" aria-expanded="${String(all)}">${chev}<span>${all ? 'Show only the names' : 'Show what each one does'}</span></button>`}` : s && s.st !== 'NEXT' && l && html`<p class="muted">${s.st === 'HALTED' ? 'You stopped the session in this step. ' : !s.itself ? '' : s.st === 'NOW' ? 'The session does this itself. ' : s.st === 'DONE' ? 'The session did this step itself. ' : ''}<button class="link" data-side="lead:${s.by || lead}">${s.st === 'NOW' ? 'See what it says' : 'Read the conversation'}</button></p>`}
      ${t.others?.length > 0 && html`<p><button class="link muted" data-${page.open.has('others:' + t.id) ? 'close' : 'open'}="others:${t.id}">${plural(t.others.length, t.steps.some(s => s.agents.length) ? 'more subagent' : 'subagent')} worked on this task</button></p>${page.open.has('others:' + t.id) && html`<ul class="people">${t.others.map(i => person(p, p.agents[i]))}</ul>`}`}</div>
    </section>${ms.length > 0 && html`<div class="hap"><h3 class="label">Worth knowing about this step</h3><ul>${ms.map(m => worth(m))}</ul></div>`}${(more?.papers?.length > 0 || pic?.n > 0) && papers(t, more?.papers || [], pic?.n > 0 && raw(thing(t.works[0], { shots: { pid: p.pid, task: t.id } }, plural(pic.n, 'picture'))))}<section aria-label="The code of this task" data-slot="code" ${raw(more || asked.failed ? '' : 'data-soon')} data-key="code:${p.pid}/${t.id}"></section></div>
  <div data-slot="pieces" data-key="pieces:${p.pid}/${t.id}"></div>`;
}

// ---------- the whole team: who started whom, who works now, who is done ----------
const openWord = (l, k) => l.alive ? workOf(k)?.send?.stop?.can ? 'Open, message or stop' : 'Open or message' : 'Open';
export const LEAD = { NOW: 'works now', WAIT: 'waits for its subagents or a command', NEEDS: 'waits for you', REST: 'idle', HALTED: 'stopped by you', STILL: 'no sign of work', LIMIT: 'stopped by an error or a limit', CLOSED: 'closed', CUT: 'ended in the middle of its work', AWAY: 'on a computer that is not reachable' };
export function team(p) {
  const all = Object.values(p.agents), q = page.find.toLowerCase(), hit = all.filter(a => q && `${a.name} ${a.line || ''}`.toLowerCase().includes(q));
  const tree = as => { const out = [], ids = new Set(as.map(a => a.id)), add = a => { out.push(a); as.filter(b => b.parent === a.id).forEach(add); }; as.filter(a => !ids.has(a.parent)).forEach(add); return out; };
  const flat = as => html`<ul class="people">${as.map(a => person(p, { ...a, parent: null }))}</ul>`;
  const group = (id, title, as) => { as = as.slice().sort((a, b) => a.start - b.start); const few = as.length <= 3, o = few || page.open.has('g:' + id), bad = as.some(a => a.st !== 'DONE'); return html`<div class="grp" data-key="g:${id}"><div><h3>${title}</h3><span class="fact">${bad ? people(p, as.map(a => a.id)) : `${plural(as.length, as[0].kind)}, done`}</span></div><span class="dots">${as.slice(0, 120).map(a => html`<button class="${a.st}" data-side="agent:${a.id}" title="${a.name}" aria-label="${a.name}, ${WORD[a.st]}" ${here.side === 'agent:' + a.id ? raw('aria-current="true"') : ''}></button>`)}</span>${!few && html`<button class="link" data-${o ? 'close' : 'open'}="g:${id}" aria-expanded="${String(o)}">${o ? 'Hide names' : 'Show names'}</button>`}${o && html`<ul class="people">${tree(as).map(a => person(p, a))}</ul>`}</div>`; };
  const leads = Object.entries(p.leads).sort(([, a], [, b]) => b.alive - a.alive || b.last - a.last), shown = leads.filter(([, l], i) => l.alive || i < 4 || page.open.has('leads'));
  return html`${top(p, 'team')}<div class="intro"><p class="big">${crew(p)}.</p><input class="find" type="search" placeholder="Find a subagent" aria-label="Find a subagent" value="${page.find}"></div>
  ${q ? html`<p class="label">${plural(hit.length, 'match', 'matches')}</p>${flat(hit.slice(0, 60))}` : html`<ul class="tree">${shown.map(([k, l]) => { const mine = all.filter(a => a.lead === k), un = [['NEEDS', 'Waits for your answer'], ['NOW', 'Working now'], ['WAIT', 'Waiting'], ['AWAY', 'Not reachable'], ['LIMIT', WORD.LIMIT], ['FAIL', 'Failed']].map(([s, w]) => [w, mine.filter(a => a.st === s)]).filter(x => x[1].length), done = mine.filter(a => ['DONE', 'HALTED', 'CUT'].includes(a.st)), gs = p.tasks.map(t => [t, done.filter(a => t.agents.includes(a.id))]).filter(x => x[1].length), free = done.filter(a => !p.tasks.some(t => t.agents.includes(a.id)));
    return html`<li data-key="l:${k}"><div class="boss">${sign(l.state)}<span><button class="link name" data-side="lead:${k}">${l.name}</button> <span class="fact">session, ${LEAD[l.state]}${l.alive ? '' : ', ' + when(l.last)}</span></span><button class="btn" data-side="lead:${k}">${openWord(l, k)}</button></div>
      ${mine.length > 0 && html`<ul class="limb">${un.map(([w, as]) => html`<li><h3>${w}, ${as.length}</h3>${flat(as.sort((a, b) => b.start - a.start))}</li>`)}${done.length > 0 && html`<li><h3 class="pad">${done.every(a => a.st === 'DONE') ? 'Finished' : 'Not at work any more'}, ${done.length}</h3>${gs.map(([t, as]) => group(k + t.id, t.title, as))}${free.length > 0 && group(k + 'free', gs.length ? 'Other work' : 'Its subagents', free)}</li>`}</ul>`}</li>`; })}</ul>${leads.length > shown.length && html`<button class="link muted" data-open="leads">${plural(leads.length - shown.length, 'older session')}</button>`}`}`;
}
