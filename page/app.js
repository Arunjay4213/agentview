// The page. It draws the picture that the local server sends, again each time the picture changes, and says what a press does.
import { mountCode, codeLast, codeSide, pieces } from '/code/view.js';
import { S, h, read, now, hm, at, date, act, toast, plural, morph, fieldOf, bringIn, sameAs, cover, version } from '/common.js';
import { html, raw, sorry, list, offWords, WAITS } from '/draw.js';
import { parse, here, to, page, PARTS, projectAt, pidOf, isFull, tiles, openNeeds, needsOf, askedBy, atWork, currentStep, isOpenNow } from '/state.js';
import { home, comeHome, project, task, team, codePage, dock, aim } from '/pages.js';
import { agentSide, leadSide, newSide, newsSide, askSide, setSide, startNew, again } from '/side.js';
import { reading, closeReader, learn } from '/reader.js';
import { forget, question } from '/ask.js';
import { disarm, answeredHere, moveDraft, unsaid, holdCards } from '/send.js';
import { record } from '/records.js';
import { lists, forgetOrder } from '/lists.js';
import { talkPage, older } from '/talk.js';
import { shutWindow, pageEnd as atEnd, winKey } from '/window.js';
import { choose, unwrong } from '/wrong.js';

const $ = id => document.getElementById(id), main = $('main'), side = $('side'), top = $('top'), left = $('lists');
let link = 'CONNECTING', lastSeen = Date.now(), pictureOf = 0, lastTry = 0, source;   // CONNECTING, STARTING (it runs, and opens its store or takes its first look), LIVE, LOST. pictureOf: until when the picture on the page was the newest one, lastSeen: when the server was heard, lastTry: when the page last asked it to come back

// ---------- drawing ----------
const line = (title, text) => html`<div class="head alone"><h1>${title}</h1><p class="sub">${text}</p></div>`;
function screen() {   // what this address shows: {main, side, crumbs, key}
  const P = S.P;
  if (!P.machines && P.problem) return { main: line('The records could not be read.', `${P.problem}. The page tries again by itself.`), crumbs: [] };
  if (P.starting) return { main: line('Agentview is still starting.', 'After an update this can take some minutes. The page fills by itself.'), crumbs: [] };
  if (!P.works.length && P.reading) return { main: line('Reading the records.', 'The first time, and after an update, this can take some minutes. The page fills by itself.'), crumbs: [] };
  for (const p of P.projects || []) if (isFull(p)) learn(p.pid, p.links);
  const all = { title: 'All projects', href: to({ pid: null, tid: null, step: null, side: null }) }, [kind, id] = (here.side || '').match(/^(\w+):?(.*)$/)?.slice(1) || [];
  if (!here.pid) { const s = { news: newsSide, ask: askSide, set: setSide, new: () => newSide(null) }[kind]?.(); return { main: home(), side: s, crumbs: [all] }; }
  const { p, bad, away } = projectAt(here.pid);
  if (!p) return { main: away ? line(`This project is on ${list(away)}.`, html`${offWords(away)} Its sessions were not read before, so they can be shown only when it answers again. The page then opens the project by itself.`) : bad ? html`${line('This project could not be read.', '')}${sorry(bad)}` : line('Opening the project.', 'Its records are being read. For a large old project this takes up to half a minute the first time.'), crumbs: [all, { title: (P.projects || []).find(x => x.pid === here.pid)?.name || 'Project', href: to({ tid: null, step: null, side: null }) }] };
  learn(p.pid, p.links); const crumbs = [all, { title: p.name, href: to({ tid: null, step: null, side: null }) }], named = here.tid && !PARTS.includes(here.tid) ? p.tasks.some(t => t.id === here.tid) ? here.tid : took(p, here.tid) : null, t = named ? p.tasks.find(t => t.id === named) : null; let m;   // the notes can give a task another address while its page is open. It is drawn there at once, and rename() changes the address
  if (PARTS.includes(here.tid)) crumbs[1].same = true;   // it is the title of the page as well
  if (here.tid === 'talk') { m = talkPage(p); crumbs.push({ title: 'Conversation', href: to({ side: null }) }); }
  else if (here.tid === 'team') { m = team(p); crumbs.push({ title: 'Sessions and subagents', href: to({ side: null }) }); }
  else if (here.tid === 'code') { m = codePage(p); crumbs.push({ title: 'Code', href: to({ side: null }) }); }
  else if (here.tid && !t && nowNamed(p, here.tid)) { const n = nowNamed(p, here.tid); m = line('The main tasks of this session have names now.', html`${n.map((t, i) => html`${i > 0 && ', '}<a href="${to({ tid: t.id, step: null })}">${t.title}</a>`)}`); }
  else if (here.tid && !t) m = html`${line('This task is not in the list any more.', html`${p.moved?.[here.tid] && 'Its work now belongs to another task. '}<a href="${to({ tid: null, step: null, side: null })}">See all tasks of ${p.name}</a>`)}`;
  else if (t) { m = task(p, t, Math.min(+here.step === here.step && t.id === here.tid ? here.step : currentStep(t), Math.max(0, t.steps.length - 1))); crumbs.push({ title: t.title, href: to({ side: null, step: null }) }); }
  else m = project(p);
  const s = kind === 'agent' && p.agents[id] ? agentSide(p, id) : kind === 'lead' && p.leads[id] ? leadSide(p, id) : kind === 'new' ? newSide(p) : kind === 'ask' ? askSide(p) : kind === 'set' ? setSide() : null;
  return { main: html`${m}${dock(p, t)}`, side: s, crumbs, p, t };
}
let next = null;   // the new address of the task that is on the screen, see rename()
let drawn = null, drawnSide = null;   // the address of what is on the screen: only the same one is changed in place
function paint() {
  const s = screen(), key = `${here.pid}/${here.tid}`; next = s.t && s.t.id !== here.tid ? s.t.id : null; const c = s.side ? [...s.crumbs, { title: s.side.title }] : s.crumbs;
  const bar = page.past && html`<div class="pastbar"><b>This is what the page showed at ${at(now())}.</b><input type="range" min="0" max="${page.past.times.length - 1}" value="${page.past.i}" aria-label="Time" aria-valuetext="${at(now())}" data-range="1"><button class="btn main" data-do="now">Back to now</button></div>`;
  morph(top, String(html`<nav class="crumbs" aria-label="Where you are">${c.map((x, i) => html`${i > 0 && raw('<i aria-hidden="true">/</i>')}${i === c.length - 1 ? html`<b aria-current="page">${x.title}</b>` : html`<a class="${x.same && 'same'}" href="${x.href}">${x.title}</a>`}`)}</nav><div class="right fact">${here.pid && html`<span class="keys"><kbd>Esc</kbd> <span data-slot="esc" data-esc></span></span>`}${s.t?.steps.length > 1 && !s.side && here.step !== 'code' && html`<span class="keys"><kbd>←</kbd> <kbd>→</kbd> other steps</span>`}${s.t && !s.side && pieces(s.p, s.t) > 1 && html`<span class="keys"><kbd>J</kbd> <kbd>K</kbd> other pieces of code</span>`}<button class="link" data-wrong="1">Mark a wrong text</button><button class="link" data-side="ask">Ask</button><button class="link" data-side="set">Settings</button><span class="clock">${date(now())}, ${hm(now())}</span></div>`));
  const inner = s.side && String(html`<div class="bar0"><span class="fact">${s.t ? s.t.title : s.p ? s.p.name : 'All projects'}</span><button class="btn" data-shut="1">${sideFrom.has(here.side) ? 'Back' : 'Close'} <kbd>Esc</kbd></button></div>${s.side.body}`);
  const back = drawn === key && s.t && drawnSide !== (inner ? here.pid + here.side : null) ? codeSide() : null;
  const body = String(html`${bar}${s.main}`); if (drawn === key) morph(main, body); else { main.innerHTML = body; page.tall.clear(); }
  main.className = here.pid ? '' : 'home'; document.body.classList.toggle('past', !!page.past);
    const talks = /^lead:/.test(here.side || ''), low = side.scrollHeight - side.scrollTop - side.clientHeight < 40, last = () => side.querySelector('.chat ol > li:last-child')?.dataset.key, was = last();
    side.hidden = !inner; document.body.classList.toggle('side-open', !!inner); if (!inner) side.innerHTML = ''; else if (drawnSide === here.pid + here.side) morph(side, inner); else { side.innerHTML = inner; side.scrollTop = 0; if (talks) side.dataset.end = '1'; else delete side.dataset.end; } if (talks && inner && (side.dataset.end || low && last() !== was)) side.scrollTop = side.scrollHeight; if (side.querySelector('.chat') && side.querySelector('.about0, [data-retry]')) delete side.dataset.end;   // a conversation is read from its end. When all of it is there, the reader has it: only somebody who is at the end goes along with new words
    drawnSide = inner ? here.pid + here.side : null; cover();
  const withLists = !!s.p, came = drawn !== key; if (!here.pid) forgetOrder();
  document.body.classList.toggle('with-lists', withLists); document.body.classList.toggle('in-task', withLists && (!!s.t || here.tid === 'talk')); document.body.classList.toggle('talking', here.tid === 'talk'); left.hidden = !withLists; if (withLists) morph(left, String(lists(s.p, s.t))); else left.innerHTML = '';
  if (came) for (const e of left.querySelectorAll('.in')) { const c = e.querySelector('[aria-current]'); if (c && (c.offsetTop < e.scrollTop || c.offsetTop + c.offsetHeight > e.scrollTop + e.clientHeight)) e.scrollTop = c.offsetTop - 80; }   // the one that is open is in view
  mountCode(s.p, s.t); back?.(); sayEsc();
  for (const e of document.querySelectorAll('[data-behind]')) { const { behind, of } = e.dataset; if (!proofs.has(behind)) loadProof(behind, of); if (e.shows !== proofs.get(behind)) e.innerHTML = e.shows = proofs.get(behind); }
  name = `${s.side ? s.side.title + ', ' : ''}${s.t ? s.t.title + ', ' : ''}${s.p ? s.p.name : 'Agentview'}`; badge(); drawn = key; cards(came); onScreen = here.pid ? [s.p].filter(p => p && !PARTS.slice(1).includes(here.tid)).flatMap(p => p.needs.filter(n => !s.t || n.task === s.t.id)) : tiles().flatMap(p => p.needs);
}
/** The title of the tab counts in the newest picture, also while the page still shows an older one. */
let name = 'Agentview';
function badge() { if (/^\(/.test(document.title) && page.live?.machines?.some(m => WAITS[m.reach])) return; const n = tiles(page.live || S.P).flatMap(openNeeds).filter(c => c.n.urgent).length, t = `${n ? `(${n}) ` : ''}${name}`; if (document.title !== t) document.title = t; icon(n); }
/** The task on the screen has another address in the notes now: only the address changes. The cursor and the page stay where they are. A picture that is only tried changes nothing. */
function rename() { if (next && !trying) { drawn = `${here.pid}/${next}`; const url = to({ tid: next, step: here.step === 'code' ? 'code' : null }); next = null; go(url, true, true); } }
document.addEventListener('wrote', () => { stream_ = null; });
let stream_ = null;   // the conversation that is on the screen. It is read from its end, and whoever is at the end goes along with new words
/** What had the focus keeps it, also when its place was drawn anew. */
function draw() {
  if (!S.P) return; const y = scrollY, a = document.activeElement, again = a && [main, side, left].some(x => x !== a && x.contains(a)) && !/INPUT|TEXTAREA|SELECT/.test(a.tagName) ? sameAs(a) : null;
  const ends = here.tid === 'talk' && !here.side && (!stream_ || stream_ === here.step + here.pid && atEnd() || !document.querySelector('.conv ol')), typing = cursor(); paint(); typing(); const n = again?.(); if (n && n !== document.activeElement) n.focus({ preventScroll: true }); if (scrollY !== y) scrollTo(0, y); if (ends) scrollTo(0, document.documentElement.scrollHeight); stream_ = here.tid === 'talk' ? here.step + here.pid : null; document.dispatchEvent(new Event('drawn')); rename();
}
/** The title of a task that is cut off in a card stands whole below it while the pointer or the focus of the keyboard is on it. */
function whole() {
  for (const li of main.querySelectorAll('.tasks li[data-whole]')) delete li.dataset.whole;
  const a = main.querySelector('.tile .tasks a:hover') || main.querySelector('.tile .tasks a:focus-visible'); if (a && a.scrollWidth > a.clientWidth) a.closest('li').dataset.whole = a.textContent;
}
for (const k of ['pointerover', 'focusin', 'focusout', 'drawn']) document.addEventListener(k, whole);
function icon(n) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="2" fill="${n ? '#ffcc00' : '#121416'}"/><text x="16" y="23" font-family="sans-serif" font-size="20" font-weight="700" text-anchor="middle" fill="${n ? '#121416' : '#ffffff'}">${n ? Math.min(n, 9) : '-'}</text></svg>`;
  const e = $('icon'), url = 'data:image/svg+xml,' + encodeURIComponent(svg); if (e.href !== url) e.href = url;
}
function notice() {
  const n = $('notice'), P = S.P, t = link === 'LOST' ? `Agentview is not running or does not answer. This is the picture from ${pictureOf ? hm(pictureOf) : 'before'}. The page connects again by itself. If this stays, type agentview serve in a terminal.` : link === 'STARTING' && pictureOf ? `Agentview is still starting. This is the picture from ${hm(pictureOf)}. The page goes on by itself.` : turned().length && !page.past ? turned().map(m => m.reach === 'HERE' ? `${m.name} answers again.` : WAITS[m.reach] ? `${m.name} ${WAITS[m.reach]}.` : `${m.name} does not answer now.`).join(' ') : P?.problem ? `${P.problem}.` : P?.reading && P.works.length ? `Older sessions are still being read for the first time: ${P.reading} to go.` : P?.model?.trouble ? `The short sentences are not being written right now (${P.model.trouble}). States and times are still exact.` : '';
  n.hidden = !t; if (n.textContent !== t) n.textContent = t;
}
new ResizeObserver(() => document.documentElement.style.setProperty('--notice', $('notice').offsetHeight + 'px')).observe($('notice'));   // in a narrow window an opened panel begins below it

// ---------- going from page to page ----------
// Going down or up one level moves the name and the line of steps to their new place, so that the eye sees what belongs to what.
/** Keeps with an address how far down the owner was, so that Back leads to the same place. */
const stood = () => { if (!reading()) history.replaceState({ ...history.state, y: Math.round(scrollY) }, ''); };
function go(url, soft, keep) {   // keep: the same task has another address now, so what is open stays open
  const was = { ...here }; if (!soft) stood(); history[soft ? 'replaceState' : 'pushState']({}, '', url); arrive(was, keep);
}
/** Before a project has named tasks, each session stands for one. nowNamed: the named tasks of such a session. */
const nowNamed = (p, tid) => { const l = /^s([\w-]+\.)?[0-9a-f]{8}$/.test(tid) ? p.tasks.filter(t => t.works.some(w => w.startsWith(tid.slice(1)))) : []; return l.length ? l : null; };
/** The task that took over one that is not in the list any more: the notes say it, or it is the only task of the same session. With several of them the owner chooses. */
const took = (p, tid) => { const l = nowNamed(p, tid); return p.tasks.find(t => t.id === p.moved?.[tid])?.id || (l?.length === 1 ? l[0].id : null); };
function arrive(was, keep, y = 0) {   // y: how far down this page was when the owner left it
  disarm(); Object.assign(here, parse()); if (reading() && !keep) closeReader(); fromPath(was); if (page.past && was.pid !== here.pid) { leavePast(); toast('This is how it is now. Only the first page can be shown as it was.'); } const moved = !keep && (was.pid !== here.pid || was.tid !== here.tid), turned = (was.step === 'code') !== (here.step === 'code'), newSide_ = !moved && was.side !== here.side && here.side; if (here.side && (moved || was.side !== here.side)) sideSince = Date.now();
  if (moved || !here.side) sideFrom.clear();
  if (moved) { if (page.live && !page.past) take(); for (const k of [...page.open]) if (!/^(first|ask|said|last|list)/.test(k)) page.open.delete(k); page.find = ''; page.look = null; page.whole.clear(); for (const k of [...page.touched.keys()]) if (answeredHere(k)) page.touched.delete(k); if (was.pid === null) page.tiles.clear(); if (was.pid !== here.pid) page.talk.clear(); if (!here.pid && S.P) comeHome(); }   // an answer that arrived was seen when the owner goes on
  if (!S.P) return;
  const still = !moved || !document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches || document.hidden, end = () => { if (y) returnTo(y); else if (moved) scrollTo(0, 0); if (moved) main.focus({ preventScroll: true }); else if (newSide_) side.focus({ preventScroll: true }); else if (turned && !y) scrollTo(0, 0); offer(); };
  if (still) { draw(); return end(); }
  const names = () => { document.querySelectorAll('[style*=view-transition]').forEach(e => { e.style.viewTransitionName = ''; }); const tid = here.tid || was.tid, row = tid && tid !== 'team' ? `[data-key="t:${CSS.escape(tid)}"]` : `[data-key="p:${CSS.escape(here.pid || was.pid || '')}"]`, el = document.querySelector(`${row} h2, ${row} h3`) || document.querySelector('.title h1'), pa = document.querySelector(`${row} .path`) || document.querySelector('.walk .path'); if (el) el.style.viewTransitionName = 'name'; if (pa && tid !== 'team') pa.style.viewTransitionName = 'path'; };
  names(); const v = document.startViewTransition(() => { draw(); end(); names(); }); v.ready.catch(() => {}); v.finished.catch(() => {}).then(() => document.querySelectorAll('[style*=view-transition]').forEach(e => { e.style.viewTransitionName = ''; }));
}
// A link to a session or a subagent, also from outside, leads to its project with the session open beside it.
function fromPath(from) {   // from: where the owner was. A link inside of a task leaves the task open
 
  const m = location.pathname.match(/^\/work\/([\w.-]+)(?:\/([\w.-]+))?$/); if (!m || !S.P) return; const pid = pidOf(m[1]);
  history.replaceState(null, '', '/' + (pid ? `#${pid}${pid === from?.pid && from.tid ? '/' + from.tid : ''}~${m[2] ? `agent:${m[2]}` : `lead:${m[1]}`}` : '')); Object.assign(here, parse());
}
/** Puts the cursor into a field as soon as it is there: a panel fills only when its records were read. */
let ahead = null;   // what is typed after such a press and before the field is there. It goes into the field and is never taken for a shortcut
function focusOn(f) { f.scrollIntoView({ block: 'nearest' }); f.focus({ preventScroll: true }); if (ahead && /INPUT|TEXTAREA/.test(f.tagName)) { f.value += ahead; f.dispatchEvent(new Event('input', { bubbles: true })); } ahead = null; }
const showWhen = (q, n = 20) => { const e = document.querySelector(q); if (e) e.scrollIntoView({ block: 'start' }); else if (n) setTimeout(showWhen, 50, q, n - 1); };   // a part of the panel, as soon as it is there
function focusWhen(sel, n = 0) { ahead ??= ''; const f = document.querySelector(sel); if (f) focusOn(f); else if (n < 60) setTimeout(() => focusWhen(sel, n + 1), 100); else ahead = null; }
document.addEventListener('keydown', e => { if (ahead === null || e.key.length !== 1 || e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return; e.preventDefault(); e.stopImmediatePropagation(); ahead += e.key; }, true);
/** From the panel of a session to the question that it waits with. */
function toCard() {
  const work = here.side?.split(':')[1], p = projectAt(here.pid).p, c = p && askedBy(p, work); if (!c) return; if (c.n.put) return showPut([c.n.id]);
  go(to({ side: null, tid: c.n.task || null, step: null })); ahead = ''; setTimeout(() => cardAt(c.n.id), 350);
}
function cardAt(id) { const e = document.querySelector(`[data-need="${CSS.escape(id)}"]`); if (!e) { ahead = null; return; } const y = e.getBoundingClientRect().top; if (y < 0) scrollBy(0, y - 80); const open_ = [...e?.querySelectorAll('.q') || []].find(q => !q.querySelector('[aria-pressed=true]') && !q.querySelector('input.own')?.value); focusOn(open_?.querySelector('input.own') || e?.querySelector('input, textarea') || (e.tabIndex = -1, e)); }   // never to a button: one press of Enter must not allow what was not read   // to the first question that has no answer yet
const asked = (d, id) => !!d?.projects?.flatMap(p => p.needs || []).some(n => n.id === id && !n.put), isBack = async id => { for (let i = 0; i < 40 && !asked(page.live, id); i++) await new Promise(r => setTimeout(r, 100)); };   // the newest picture has it again
/** Brings back what the owner put away, and leads to it. */
async function showPut(ids) {
  const p = here.pid && projectAt(here.pid).p, shut = p && p.tasks.some(t => t.closed && p.needs.some(n => ids.includes(n.id) && n.task === t.id));
  await act('/do/undismiss', { ids }); if (shut) toast(`${ids.length === 1 ? 'The question is' : 'The questions are'} back, and the task is open again.`); for (const i of ids) page.done.delete(i); await isBack(ids[0]); catchUp(true); leadTo(openIn(page.live).filter(x => ids.includes(x.id)));
}
/** What is open in this picture: {id, pid, project, task, ready, urgent}, the urgent questions first. */
const openIn = d => (d?.projects || []).filter(isFull).flatMap(p => p.needs.filter(n => !n.put && !page.done.has(n.id)).map(n => ({ id: n.id, pid: p.pid, project: p.name, task: n.task, ready: n.ready, urgent: n.urgent }))).sort((a, b) => b.urgent - a.urgent);
/** Leads to these questions or results, wherever they stand: to the task, the project or the first page that holds all of them. The first one comes into view. */
function leadTo(l) {
  const one = l[0]; if (!one) return; for (const x of l) known.add(x.id); offer();
  const find = () => ['[data-need', '.ask[data-key'].map(k => document.querySelector(`#main ${k}="${CSS.escape(one.id)}"]`)).find(Boolean), same = k => l.every(x => x[k] === one[k]);
  const there = find(); if (!there) go(to(same('pid') ? { pid: one.pid, tid: same('task') ? one.task : null, step: null, side: null } : { pid: null, tid: null, step: null, side: null })); else if ($('frame').inert) go(to({ side: null }));
  const t0 = Date.now(); setTimeout(function show() { const e = find(); if (!e) return Date.now() - t0 < 4000 ? setTimeout(show, 100) : 0; if (e.dataset.need) e.tabIndex = -1; const r = e.getBoundingClientRect(), foot = document.querySelector('.dock')?.getBoundingClientRect().top ?? innerHeight; if (r.top < 64 || r.bottom > foot) scrollBy(0, r.top - 80); e.focus({ preventScroll: true }); }, there ? 0 : 350);   // after the change of the page
}
/** What was opened last outside of the code, a list, a text or the panel: {t: when, words: what Escape does with it, close}. Null when nothing is open. */
let sideSince = 0; const sideBy = new Map();   // what was opened -> finds the button that was pressed for it
const sideFrom = new Map();   // what was opened inside of the panel -> what stood there before. Escape goes back to it
page.lastOpen = () => {
  const l = [...page.open].filter(k => document.querySelector(`[data-close="${CSS.escape(k)}"]${/^m\d/.test(k) ? `, [data-key="${CSS.escape(k)}"]` : ''}`)).map(k => ({ t: page.since.get(k) || 0, words: /^m\d/.test(k) ? 'close the records' : /^(first|said|last|ask)/.test(k) ? 'show less of the text' : /^papers/.test(k) ? 'close the documents' : /^(crew|team|others)/.test(k) ? 'close the subagents' : 'close the list', close: () => { page.open.delete(k); draw(); } }));
  if (here.side) l.push({ t: sideSince, words: sideFrom.has(here.side) ? 'back in the panel' : 'close the panel', close: () => { const s = here.side, from = sideFrom.get(s) || null, by = sideBy.get(s); sideFrom.delete(s); sideBy.delete(s); go(to({ side: from })); (by?.() || document.querySelector(`[data-side="${CSS.escape(s)}"]`))?.focus({ preventScroll: true }); } });
  return l.sort((a, b) => a.t - b.t).pop() || null;
};
const unfold = k => { page.open.add(k); page.since.set(k, Date.now()); };
/** Says in the top line what Escape does next. */
function sayEsc() {
  const o = page.lastOpen(), c = here.side ? null : codeLast(), l = c && (!o || c.t >= o.t) ? c : o; document.querySelectorAll('[data-esc]').forEach(e => { e.textContent = l?.words || 'one step back'; });
}
document.addEventListener('unfolded', sayEsc);
function up() {
  const l = page.lastOpen(); if (l) return l.close();   // first what was opened last, then the page
  if (page.past && !here.pid) return leavePast(true); const k = [...page.open].pop(); if (k && !here.pid) { page.open.delete(k); return draw(); }
  if (here.tid && here.step === 'code') go(to({ step: null })); else if (here.tid) go(to({ tid: null, step: null })); else if (here.pid) go(to({ pid: null, tid: null, step: null }));
}

/** The same window holds another conversation now, for example after /clear. The page goes along as soon as its records are there. */
const followed = new Set();
document.addEventListener('goeson', async e => {
  const { from, to: next_ } = e.detail; if (followed.has(next_)) return; followed.add(next_);
  for (let i = 0; i < 60 && !pidOf(next_); i++) await new Promise(r => setTimeout(r, 250));
  if (here.tid === 'talk' && pidOf(next_) && document.querySelector(`[data-key="conv:${CSS.escape(from)}"]`)) { shutWindow(winKey(from)); moveDraft(from, next_); go(to({ pid: pidOf(next_), step: next_, side: null }), true); toast('A new conversation goes on in the same window. The one before is closed and stays in the list.'); } followed.delete(next_);
});

// ---------- nothing moves under the pointer ----------
// S.P is what is on the screen, page.live is the newest. While the pointer or the keyboard is in the page, a new picture is only taken when nothing changes its place.
// That is measured and not guessed. Otherwise the picture stays, a button offers what is new, and cards that were settled say so in place.
let inside = false, resting = 0, finger = false, follow = 0, at_ = null;   // at_: the part of the page where the pointer is. follow: for a while after a sending the owner waits for what comes of it, so then only the cards must keep their place
const BUSY = '#lists .list, #main > *, #side, #reader, #fresh', AWAY_MS = 180_000;   // a pointer that rested for three minutes belongs to nobody
const CALM_MS = 10_000;   // after that a pointer rests, and nobody types. From then on only what lies right under the pointer has to keep its place
let typed = 0; for (const k of ['keydown', 'input']) document.addEventListener(k, e => { if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) typed = Date.now(); }, true);
/** Somebody writes or chooses: a field with words in it, an open list, an answer that was picked and not sent, or the Undo of what was just put away. A link or a button that only has the focus holds nothing. */
const writes = () => { const a = document.activeElement; if (!a || ![main, side, left].some(x => x !== a && x.contains(a))) return false; return Date.now() - typed < CALM_MS || (a.tagName === 'SELECT' || 'undismiss' in a.dataset ? Date.now() - Math.max(typed, stirred) < 60_000 : /INPUT|TEXTAREA/.test(a.tagName) ? !!a.value : !!a.closest('[data-need]')?.querySelector('[aria-pressed=true]')); };
const acts = () => Date.now() < resting || inside && Date.now() - stirred < CALM_MS || reading() || writes();
const busy = () => acts() || inside && Date.now() - stirred < AWAY_MS;
function take() { for (const w of S.P?.works || []) if (!page.live.works.some(x => x.id === w.id)) S.gone.set(w.id, w); S.P = page.live; }
// The part in which the pointer or the keyboard is: only there nothing may change its place. A message written in the panel must not be held up by a new card on the page beside it.
const zone = e => [side, left].find(x => x.contains(e)) || e.closest?.('.dock') || main;   // the message box is a part of its own: it stands still while the page above it changes
const parts = () => { const a = document.activeElement, l = [inside && at_?.isConnected && at_, a && a !== main && a !== side && [main, side, left].some(x => x.contains(a)) && zone(a)].filter(Boolean); return l.length ? l : [main, side, left]; };
const places = l => l.flatMap(part => [...part.querySelectorAll('[data-key]:not(.q, .opt), [data-need], .path li, h1, h2, textarea, input')]).map(e => { const r = e.getBoundingClientRect(); return `${e.dataset.key || e.dataset.need || e.name || e.textContent.slice(0, 30)}:${Math.round(r.top)}:${Math.round(r.left)}`; }).join('|');
let px = -1, py = -1, stirred = Date.now(); document.addEventListener('pointermove', e => { px = e.clientX; py = e.clientY; stirred = Date.now(); }, { passive: true }); document.addEventListener('keydown', () => { stirred = Date.now(); }, true);
const under = () => { const e = inside && document.elementFromPoint(px, py)?.closest('[data-key], [data-need], .path li, h1, h2, button, a'); return e ? [e, e.getBoundingClientRect().top] : null; };   // what the pointer rests on, and where it is
const moved_ = (a, z) => { if (Date.now() > follow) return a !== z; const now_ = new Set(z.split('|')); return a.split('|').some(x => /^([\w-]+\.)?[0-9a-f]{8}-.*:\d+:\d+$/.test(x) && !now_.has(x)); };   // the names of cards begin with the number of their session
/** Remembers what has the focus. Drawing can put a new element in its place, and then the cursor has to go there: without it the page would think that nobody is typing. */
function cursor() {
  const a = document.activeElement, d = a?.dataset; if (!a || a === document.body || a.isConnected && !(main.contains(a) || side.contains(a))) return () => {};
  const field = fieldOf(a), draft = d.draft, same = field ? () => a.isConnected && d.draft === draft ? a : field(document) : sameAs(a), from = a.selectionStart, to_ = a.selectionEnd;
  return () => { const n = same(); if (!n && (d.own || draft)) return false; if (!n || document.activeElement === n) return; n.focus({ preventScroll: true }); if (typeof from === 'number') n.setSelectionRange(from, to_); };   // false: the field in which the owner types is gone. One that was made anew holds what was typed: each letter is kept at once, see send.js
}
/** Is the field, in which somebody types what was not sent yet, gone in the newest picture? Then that picture waits. Nothing is drawn to find it out, and the receiver of the message box stays. */
function goes() {
  const a = document.activeElement, old = S.P, talk = [...page.talk]; if (old === page.live || !writes() || !unsaid(a)) return false;
  const hold = holdCards(); take(); const s = screen(), t = document.createElement('template'); S.P = old; hold(); for (const [k, v] of talk) page.talk.set(k, v); t.innerHTML = `${s.main}${s.side ? s.side.body : ''}`; return !fieldOf(a)(t.content);
}
let later = 0;   // a picture that was held is tried again: what held it can be over without another event
let trying = false;   // trying: a picture is drawn to see what it moves. What loses the focus by that was not left by the owner
let refused = 0;   // when a press was refused, because something was not as the page showed it. Then the newest picture counts for some seconds, whatever moves
/** The computers that began or stopped to answer since the picture on the screen. That says what can be done here at all, so it is shown at once, whatever moves. */
const turned = () => (page.live?.machines || []).filter(m => S.P?.machines?.some(x => x.name === m.name && x.reach !== m.reach));
function catchUp(anyway) {
  clearTimeout(later); if (page.past || !page.live) return offer(); anyway ||= here.tid === 'talk' && !here.side || Date.now() - refused < 6000 || turned().length > 0;
  if (goes()) { later = setTimeout(catchUp, 5000); notice(); return offer(); }
  if (!anyway && busy()) {
    if (S.P === page.live) return offer();
    const after = Date.now() < follow, rests = !acts(), calm = after && Date.now() - stirred > 900, old = S.P, l = parts(), was = places(l), on = under(), y = scrollY, ys = side.scrollTop, typing = cursor(), hold = holdCards(); trying = true; take(); draw();
    if ((rests ? on && (!on[0].isConnected || Math.abs(on[0].getBoundingClientRect().top - on[1]) > 1) : moved_(was, places(l)) || !calm && on?.[0].isConnected && Math.abs(on[0].getBoundingClientRect().top - on[1]) > 1 || l.includes(main) && lostOne(old)) || typing() === false) { S.P = old; hold(); draw(); scrollTo(0, y); side.scrollTop = ys; later = setTimeout(catchUp, after ? 1000 : 5000); }   // the owner waits for what became of a press
    typing(); trying = false; rename();
  } else { stay_(); if (S.P !== page.live) take(); for (const i of page.done) page.touched.delete(i); page.done.clear(); page.tall.clear(); const typing = cursor(); draw(); typing(); }
  offer(); notice(); renew();
}
/** After an update the page that is open is the old one. It loads the new one by itself, once, when nobody types, reads or waits for something on it. What was typed outlives that. */
function renew() {
  const v = page.live?.version, a = document.activeElement; if (!v || !version || v === version || sessionStorage.getItem('renewed') === v || page.past || reading() || page.find || here.side === 'ask' || document.body.classList.contains('choosing') || /^(INPUT|TEXTAREA|SELECT)$/.test(a?.tagName) || !document.hidden && Date.now() - stirred < 5000) return;
  sessionStorage.setItem('stood', scrollY); sessionStorage.setItem('renewed', v); location.reload();
}
/** The cards on the page whose computer cannot be asked now. Nobody closed them, so they stay when the newest picture is taken, like one that the owner touched. */
const stay_ = () => { const { p } = here.pid && S.P && !page.past ? projectAt(here.pid) : {}; for (const c of p ? needsOf(p) : []) if (c.x.away && !page.touched.has(c.n.id) && document.querySelector(`[data-need="${CSS.escape(c.n.id)}"]`)) { const { away, ...x } = c.x; page.touched.set(c.n.id, { x, pid: p.pid, task: c.n.task }); } };
const lostOne = old => (old.projects || []).some(p => isFull(p) && p.needs.some(n => document.querySelector(`[data-need="${CSS.escape(n.id)}"]`) && !isOpenNow(n) && !page.touched.has(n.id)));   // a card that the owner touched stays on the page anyway
const known = new Set();   // questions that were there at the start, or that stood on a page that the owner had open. A new one is offered until then, wherever the owner is
let onScreen = [];         // the questions of the page that is drawn
let come = [];             // what the button leads to, see openIn()
const names = d => ({ result: openIn(d).filter(x => x.ready).map(x => x.id), 'other change': (d.projects || []).filter(isFull).flatMap(p => p.tasks.map(t => p.pid + t.id + t.state + t.steps.map(s => s.st))) });
function offer() {
  const b = $('fresh'), P = S.P, live = page.live; if (!live || !P || page.past || reading()) { b.hidden = true; return; }
  for (const n of onScreen) known.add(n.id);
  const a = names(P), z = names(live), open = openIn(live), asks = open.filter(x => !x.ready && !known.has(x.id)), ready = P === live ? [] : open.filter(x => x.ready && !a.result.includes(x.id)), other = P !== live && z['other change'].some(x => !a['other change'].includes(x)); come = asks.length ? asks : ready; b.hidden = !come.length && !other;
  const at_ = come.length && here.pid && come.every(x => x.pid === come[0].pid) && come[0].pid !== here.pid ? ` in ${come[0].project}` : '', text = come.length ? `Show ${[asks.length && plural(asks.length, 'new question'), ready.length && plural(ready.length, 'new result')].filter(Boolean).join(' and ')}${at_}` : 'Show what has changed'; if (b.textContent !== text) b.textContent = text; if (P === live) return;
  let new_ = false; for (const w of P.works) for (const x of [...w.needs, ...w.ready]) if (!isOpenNow(x) && !page.done.has(x.id) && !page.tall.has(x.id)) { page.tall.set(x.id, document.querySelector(`[data-need="${CSS.escape(x.id)}"]`)?.offsetHeight || 0); new_ = true; }
  if (new_) draw();
}
document.addEventListener('pointerdown', e => { finger = e.pointerType === 'touch'; touch(e.target); }, true); document.addEventListener('input', e => touch(e.target), true); document.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') touch(e.target); }, true);
document.addEventListener('pointerover', e => { const was = inside; inside = e.pointerType !== 'touch' && !!e.target.closest?.(BUSY); at_ = zone(e.target); if (was && !inside) setTimeout(catchUp, 150); });
document.documentElement.addEventListener('pointerleave', () => { inside = false; catchUp(); }); document.addEventListener('focusout', () => trying || setTimeout(catchUp, 150));
// Whatever the owner touches stays until the owner closes it.
function touch(t) {
  const id = t.closest?.('[data-need]')?.dataset.need; if (!id || !t.closest('button, a, input, textarea') || t.closest('[data-dismiss], [data-letgo]') || page.touched.has(id)) return;
  const { p } = here.pid ? projectAt(here.pid) : {}, c = p && needsOf(p).find(c => c.n.id === id); if (c && !c.x.settled) page.touched.set(id, { x: c.x, pid: p.pid, task: c.n.task });
}
const hold = () => { if (finger) resting = Date.now() + 2500; setTimeout(catchUp, finger ? 2600 : 200); };

// ---------- the link to the server ----------
const heard = () => { const back = link === 'LOST' || link === 'STARTING'; link = 'LIVE'; lastSeen = pictureOf = Date.now(); if (back) document.dispatchEvent(new Event('back')); };   // back: what could not be read meanwhile is read now
/** Says once that a question came, for somebody who does not see the page. */
function tell(had, d) { const old = new Set([...had.works.flatMap(w => w.needs), ...had.waited || []].map(x => x.id)), l = openIn(d).filter(x => !x.ready && !old.has(x.id)); if (l.length) $('said').textContent = l.length === 1 ? `A new question in ${l[0].project}` : `${l.length} new questions`; }
const HEARD = {
  picture(data) { const d = JSON.parse(data); if (d.starting || d.reading && !d.problem && !d.works?.length && page.live?.works.length) { link = 'STARTING'; lastSeen = Date.now(); notice(); if (page.live) return; }
    if (!d.works) { if (!S.P) { S.P = { works: [], projects: [], ...d }; draw(); S.P = null; } return; } const first = !S.P; const had = page.live; page.live = d; for (const x of d.waited || []) known.add(x.id); heard(); if (had) tell(had, d); else for (const x of openIn(d)) known.add(x.id); if (page.past) return badge(); if (first) { S.P = d; fromPath(); draw(); const y = +sessionStorage.getItem('stood'); sessionStorage.removeItem('stood'); if (y) returnTo(y); } else if (document.hidden) return badge();   /* a page that nobody looks at is not drawn, because it would ask the server for all that it shows. Only the number in its tab stays right */ badge(); document.dispatchEvent(new Event('news')); catchUp(); notice(); },
  alive(data) { S.skew = +data - Date.now(); if (link === 'STARTING') lastSeen = Date.now(); else heard(); notice(); },
  lost() { link = 'LOST'; notice(); },
};
// All open pages share one connection, see live.js. A browser without shared workers gets one for each page.
let shared = null, alone = !window.SharedWorker;
function connect() {
  if (!alone) {
    if (shared) return shared.port.postMessage('again');
    try { shared = new SharedWorker('/live.js', { name: 'agentview' }); shared.port.onmessage = e => HEARD[e.data.kind](e.data.data); shared.onerror = () => { alone = true; shared = null; connect(); }; return; } catch { alone = true; }
  }
  source?.close(); source = new EventSource('/live'); for (const k of ['picture', 'alive']) source.addEventListener(k, e => HEARD[k](e.data)); const mine = source; source.onerror = () => { HEARD.lost(); if (mine.readyState === EventSource.CLOSED) setTimeout(() => { if (source === mine) connect(); }, 2000); };
}
addEventListener('pagehide', () => { shared?.port.postMessage('bye'); shared = null; }); addEventListener('pageshow', e => { if (e.persisted) connect(); });
setInterval(() => {
  if (Date.now() - lastSeen > 25_000) { if (link !== 'LOST') { link = 'LOST'; notice(); } if (Date.now() - lastSeen > 32_000 && Date.now() - lastTry > 6_000) { lastTry = Date.now(); connect(); } }
  if (S.P && !document.hidden) draw();   // the clocks on the page
  renew();
}, 15_000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { if (Date.now() - lastSeen > 15_000) connect(); catchUp(); } });
async function lookBack(t) { const r = await read('/read/past', { t }); if (!r.picture?.projects) return toast('No earlier picture is kept for that time.'); if (here.pid || here.side && !page.past) go('#', true); page.past = { times: r.times, i: r.times.indexOf(r.t) }; S.P = { ...r.picture, now: r.t }; draw(); }
function leavePast(paintIt) { page.past = null; S.P = page.live; if (paintIt) draw(); }

// ---------- what the owner does ----------
const proofs = new Map();   // moment -> the records behind it, as markup
document.addEventListener('back', () => { for (const [k, v] of proofs) if (v.includes('data-reproof')) proofs.delete(k); draw(); });
async function proof(id, work) {
  const k = 'm' + id; if (page.open.has(k)) { page.open.delete(k); return draw(); } unfold(k); draw(); act('/do/opened', { moment: +id }).catch(() => {});
}
/** In a very large project this can take some seconds, and it can fail: both are said where the records will stand. */
async function loadProof(id, work) {
  proofs.set(id, '<p class="muted">Reading the records.</p>');
  try { proofs.set(id, await behind(id, work)); } catch (e) { proofs.set(id, `<p>${h(e.message)} <button class="link" data-reproof="${h(id)}">Try again</button></p>`); }
  draw();
}
async function behind(id, work) {
  const src = [S.P.works.find(w => w.id === work)?.moments, (await read('/read/work', { id: work })).moments].flat().find(m => m?.id === +id)?.src || []; const { records, links } = await read('/read/evidence', { id: work, src: JSON.stringify(src) }); learn(work, links); return records.map(e => record({ ...e, work })).join('') || '<p class="muted">The records behind this are gone.</p>';
}
// A question can appear, or change into another one, just when the owner presses. Such a press does not count.
const since_ = new Map();   // card -> [what it asks, since when that stands there]
/** came: the owner has just opened this page, so nothing changed under the pointer */
function cards(came) { for (const e of document.querySelectorAll('[data-need]')) { const id = e.dataset.need, what = [...e.querySelectorAll('h2, pre, .q > .strong, [data-pick]')].map(x => x.textContent).join('|'); if (since_.get(id)?.[0] !== what) since_.set(id, [what, came ? 0 : Date.now()]); } }
document.addEventListener('click', e => {
  const b = e.target.closest?.('[data-allow], [data-deny], [data-send], [data-pick]'), id = b?.closest('[data-need]')?.dataset.need; if (!id || !e.detail || Date.now() - (since_.get(id)?.[1] || 0) > 1000) return;
  e.preventDefault(); e.stopImmediatePropagation(); toast('This question appeared just now, so the press was not taken. Read it and press again.');
}, true);
/** These buttons go away or mean something else after a press. The second click of a double click would hit what stands there next. */
let changed = 0;
document.addEventListener('click', e => {
  if (e.detail > 1 && Date.now() - changed < 700) { e.preventDefault(); e.stopImmediatePropagation(); return; }
  if (e.target.closest?.('[data-taskdone], [data-dismiss], [data-undismiss], [data-letgo], [data-putproject]')) changed = Date.now();
}, true);
document.addEventListener('click', async e => {
  const b = e.target.closest('button, a, summary, select, input, label, textarea'), d = { ...b?.dataset };   // a copy: while an answer is awaited, the button can already be drawn as another one
  if (!b) { const g = e.target.closest('[data-go]'); if (g && !getSelection().toString()) go(g.dataset.go); return; }
  if (b.tagName === 'A') { const u = b.getAttribute('href') || ''; if (d.thing || b.target || e.metaKey || e.ctrlKey || e.shiftKey) return; if (u === '#main') { e.preventDefault(); return main.focus(); } if (u.startsWith('/work/')) { e.preventDefault(); const was = { ...here }; history.pushState(null, '', u); Object.assign(here, parse()); const by = sameAs(b); arrive(was); if (here.side) sideBy.set(here.side, by); return; } if (u.startsWith('#')) { e.preventDefault(); page.toLoose = 'loose' in d; if ('dock' in d) aim(projectAt(u.slice(1).split('/')[0]).p); go(u); if ('dock' in d) focusWhen('.dock textarea, .dock .btn'); if (d.toneed) setTimeout(() => cardAt(d.toneed), 350); if (b.matches('.ask') && d.key) setTimeout(() => cardAt(d.key), 350); } return; }
  try {
    if (b.id === 'fresh') { const l = come; catchUp(true); leadTo(l); }
    else if (d.side) { const write = 'write' in d, part = d.part || '', same = here.side === d.side && (!d.pid || d.pid === here.pid) && !write && part === (page.part || ''); page.part = same ? '' : part; if (here.side && !same && here.side !== d.side && b.closest('#side') && !d.pid) sideFrom.set(d.side, here.side); if (!same) sideBy.set(d.side, sameAs(b)); go(d.pid && d.pid !== here.pid ? to({ pid: d.pid, tid: null, step: null, side: d.side }) : to({ side: same ? null : d.side })); if (write) focusWhen('#side [name=m]'); else if (part === 'left' && !same) showWhen('#side #left'); else if (part && !same) side.scrollTop = 0; else if (d.side === 'ask' && here.side) focusWhen('#side [name=q]'); else if (d.side === 'new' && here.side) focusWhen('#first'); }
    else if (d.q0) question(d.q0, d.scope);
    else if ('tobox' in d) toCard(b.closest('#side'));
    else if (d.shut) up();
    else if (d.step) { go(to({ step: +d.step, side: null }), true); comeIn(document.querySelector('#main .under .stepout') || document.querySelector('#main .under'), b); }
    else if (d.open || d.close) { const box = b.parentElement; d.open ? unfold(d.open) : page.open.delete(d.close); draw(); if (d.open) comeIn(box, b); }
    else if (d.older) { const from = document.querySelector('.conv ol > li'), y = from?.getBoundingClientRect().top; older(d.older); setTimeout(function stay(n = 0) { if (!from?.isConnected) return; const by = from.getBoundingClientRect().top - y; if (Math.abs(by) > 4) scrollBy(0, by); else if (n < 40) setTimeout(stay, 50, n + 1); }, 50); }   // what was read stays where it is
    else if (d.towin) go(to({ tid: 'talk', step: d.towin, side: null }));
    else if (d.proof) await proof(d.proof, d.work);
    else if (d.reproof) { proofs.delete(d.reproof); draw(); }
    else if (d.letgo) { const k = page.touched.get(d.letgo); if (k) page.touched.set(d.letgo, { ...k, closed: true }); page.done.add(d.letgo); page.let.add(d.letgo); act('/do/dismiss', { ids: [d.letgo] }).catch(() => {}); hold(); draw(); }
    else if (d.dismiss) {   // the Undo stands there before the server knows it: its next picture comes before its answer, and only the Undo holds that back
      page.done.add(d.dismiss); hold(); draw(); if (!e.detail || finger) document.querySelector(`[data-undismiss="${CSS.escape(d.dismiss)}"]`)?.focus({ preventScroll: true });
      try { await act('/do/dismiss', { ids: [d.dismiss] }); } catch (x) { page.done.delete(d.dismiss); draw(); throw x; }
    }
    else if (d.undismiss) { await act('/do/undismiss', { ids: [d.undismiss] }); await isBack(d.undismiss); page.done.delete(d.undismiss); asked(S.P, d.undismiss) ? draw() : catchUp(true); if (!e.detail) document.querySelector(`[data-dismiss="${CSS.escape(d.undismiss)}"]`)?.focus({ preventScroll: true }); }
    else if (d.showput) await showPut(d.showput.split(' '));
    else if (d.wrong) choose(e.detail ? null : sameAs(b));
    else if (d.unwrong) await unwrong(+d.unwrong);
    else if (d.taskdone) { const on = !!d.on, p_ = projectAt(d.pid).p, t = p_?.tasks.find(t => t.id === d.taskdone), works = t?.steps.some(s => ['NOW', 'WAIT'].includes(s.st)) ? { SESSION: ' Its session goes on working.', SUBAGENTS: ' Its subagents go on working.', COMMANDS: ' Its commands go on running.', NOTHING: '' }[atWork(p_, t.works)] : '', tell = on => act('/do/task-done', { pid: d.pid, task: d.taskdone, on }).then(() => setTimeout(() => catchUp(true), 300)); const from = e.detail ? null : sameAs(b); await tell(on); if (on) toast(`${t?.state === 'DONE' ? 'Put away.' : 'Moved to Finished.'}${!d.asks ? works : ` Its question was put away.${d.asks === 'nothing' ? '' : ` Its session still waits for ${d.asks}.`}`}`, () => tell(false).then(() => 'It is open again.'), from); else toast('It is open again.'); }
    else if (d.putproject) { const on = !!d.on, tell = on => act('/do/project-put', { pid: d.putproject, on }).then(() => setTimeout(() => catchUp(true), 300)), from = e.detail ? null : sameAs(b); await tell(on); if (on) toast('Put away under Other projects. It comes back when something new happens.', () => tell(false).then(() => 'It is back.'), from); else toast('It is on the first page again.'); }
    else if ('copy' in d) { await navigator.clipboard.writeText(d.copy); toast('Copied.'); }
    else if (d.start) startNew(here.pid ? projectAt(here.pid).p : null);
    else if (d.startagain) again(here.pid ? projectAt(here.pid).p : null);
    else if ('forget' in d) forget(d.forget);
    else if (d.do === 'gotit') { await act('/do/got-it', { until: Math.round(now()) }); go(to({ side: null })); setTimeout(() => catchUp(true), 300); toast('The list begins again from now.', async () => { await act('/do/undo-got-it', {}); setTimeout(() => catchUp(true), 300); }); }
    else if (d.do === 'undo') { await act('/do/undo-got-it', {}); setTimeout(() => catchUp(true), 300); }
    else if (d.do === 'small-model') { const on = !!d.on, asked = page.live.model.state === 'not asked'; await act('/do/small-model', { on }); if (asked) toast(on ? 'The small model writes from now on. You can change this in Settings.' : 'Nothing is sent to it. You can change this in Settings.'); setTimeout(() => page.past ? draw() : catchUp(true), 400); }
    else if (d.do === 'notifier') { await act('/do/notifier', { on: !S.P.notifier.on }); setTimeout(() => catchUp(true), 300); }
    else if (d.do === 'notify-try') { const r = await act('/do/notify-try', {}); toast(r.state === 'SHOWN' ? 'It was handed to this computer. If you see nothing, look at its settings for notifications.' : `It could not be shown. ${r.why}`); }
    else if (d.do === 'opener') { await act('/do/opener', { on: !S.P.opener.on }); setTimeout(() => catchUp(true), 300); }
    else if (d.do === 'back') await lookBack(now() - 3600_000);
    else if (d.do === 'now') leavePast(true);
    else if ('undo' in d) { const t = $('toast'), from = t.from, said = await t.undo(); toast(typeof said === 'string' ? said : 'It was undone.'); if (!e.detail) setTimeout(() => { const el = from?.(), row = el?.closest('li, .tile'); for (const x of [main, row?.querySelector('a'), el]) x?.focus({ preventScroll: true }); }, 500); }   // a button that shows only in the row of the focus comes last
  } catch (err) { toast(`That did not work: ${err.message}`); }
});
// The message box stands at the lower edge of the window. For the browser its place is the end of the page, and it scrolls there with every letter. The page stays where it is.
let kept = null, keptAt = 0; const inBox = e => !!e.target.closest?.('.dock'), keep_ = e => { if (inBox(e) && !/^Page/.test(e.key || '')) { if (kept === null || Date.now() - keptAt > 400) kept = scrollY; keptAt = Date.now(); } };
for (const k of ['keydown', 'beforeinput', 'pointerdown', 'paste']) document.addEventListener(k, keep_, true); document.addEventListener('wheel', () => { kept = null; }, { capture: true, passive: true });
document.addEventListener('scroll', () => { if (kept !== null && Date.now() - keptAt < 400 && scrollY !== kept && document.activeElement?.closest('.dock')) scrollTo(0, kept); }, { passive: true });
const tall_ = new ResizeObserver(l => document.documentElement.style.setProperty('--dock', Math.round(l[0].target.getBoundingClientRect().height) + 'px')); let dock_ = null;   // the message box grows with its text: what floats above it has to know its height
new MutationObserver(() => { const e = document.querySelector('.dock'); if (e !== dock_) { tall_.disconnect(); dock_ = e; if (e) tall_.observe(e); } }).observe(main, { childList: true });
// Whoever does something in the panel reads there: it does not go to its end any more
for (const k of ['wheel', 'pointerdown', 'touchmove', 'keydown']) side.addEventListener(k, e => { if (k !== 'keydown' || !/INPUT|TEXTAREA/.test(e.target.tagName)) delete side.dataset.end; }, { passive: true });
/** What a press opened comes into view above the message box, and what was pressed stays in view. */
function comeIn(el, from) { if (el?.isConnected) bringIn((from?.isConnected ? from : el).getBoundingClientRect(), el.getBoundingClientRect(), 64, side.contains(el) ? side : null); }
document.addEventListener('toggle', e => { if (e.target.open && e.target.matches?.('details') && Date.now() - stirred < 60_000) comeIn(e.target, e.target.querySelector('summary')); }, true);
document.addEventListener('click', e => { if (e.target.closest?.('[data-code=new]')) setTimeout(() => catchUp(true), 50); });
document.addEventListener('again', () => draw()); document.addEventListener('arrived', () => { follow = Date.now() + 30_000; setTimeout(() => catchUp(), 700); }); document.addEventListener('refused', () => { refused = Date.now(); catchUp(true); });
document.addEventListener('change', async e => {
  if (e.target.dataset.talk) { const k = e.target.dataset.talk, p = projectAt(here.pid).p, was = page.talk.get(k); if (!moveDraft(was, e.target.value)) toast(`This session has a text of its own. The other text is kept for ${p?.leads[was]?.name || 'the session before'}.`); page.talk.set(k, e.target.value); draw(); }
  if (e.target.dataset.lead) go(to({ step: e.target.value, side: null }));
  if (e.target.dataset.zone) { try { await act('/do/zone', { zone: e.target.value }); toast(e.target.value ? `All times are now in ${e.target.value.replace(/_/g, ' ')}.` : 'All times are now in the zone of this computer.'); setTimeout(() => catchUp(true), 300); } catch (x) { toast(x.message); } }
  if (e.target.dataset.range) lookBack(page.past.times[+e.target.value]).catch(x => toast(x.message));
});
document.addEventListener('input', e => { if (e.target.matches('.find')) { page.find = e.target.value; draw(); } });
document.addEventListener('keydown', e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
  if (e.key === 'Escape') { if (e.defaultPrevented || reading()) return; e.preventDefault(); if (typing && e.target.matches('.find') && page.find) { page.find = ''; return draw(); } if (typing && e.target.value) return e.target.blur(); return up(); }   // what was typed stays: the first press only leaves the field
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && here.tid && !PARTS.includes(here.tid) && !here.side && !reading() && document.querySelector('.walk')?.getBoundingClientRect().bottom > 0) { const t = projectAt(here.pid).p?.tasks.find(t => t.id === here.tid); if (!t) return; e.preventDefault(); const i = Math.min(+here.step === here.step ? here.step : currentStep(t), t.steps.length - 1) + (e.key === 'ArrowRight' ? 1 : -1); if (i >= 0 && i < t.steps.length) { go(to({ step: i }), true); document.querySelector(`[data-step="${i}"]`)?.focus({ preventScroll: true }); } }
  if (e.key === '/' && document.querySelector('.find')) { e.preventDefault(); document.querySelector('.find').focus(); }
});
addEventListener('popstate', e => { const was = { ...here }; arrive(was, false, e.state?.y); });
history.scrollRestoration = 'manual'; addEventListener('scrollend', () => stood());
/** Some parts of a page are read only when it opens, so it can be too short at first. As soon as the owner does something, this ends. */
function returnTo(y) {
  const t0 = Date.now(), at_ = location.hash; scrollTo(0, y); (function again() { if (Math.abs(scrollY - y) > 2 && Date.now() - t0 < 4000 && stirred < t0 && at_ === location.hash) { scrollTo(0, y); setTimeout(again, 150); } })();
}
document.fonts.ready.then(connect);
