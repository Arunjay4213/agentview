// The code of one task: reads it, finds the changed pieces, has the main ones chosen, and gives them to picture.js, which draws them.
// Pieces, lines and links are computed here from the files. Only the choice of the main pieces, their sentences and the lines to show first come from the small model.
import { h, act, read, at, plural, S, toast } from '/common.js';
import { to, page } from '/state.js';
import { wanted } from './files.js';
import { to as thing } from '/reader.js';
import { html, raw, when } from '/draw.js';
import { Parser, Language } from './vendor/tree-sitter.js';
import { cut, langOf } from './cut.js';
import { marksOf, Change } from './change.js';
import { feed } from './feed.js';
import { makePicture } from './picture.js';
import { rowsOf } from './pieces.js';

// ---------- names ----------
const pieceName = p => p.rest ? p.name === 'the file' ? (p.path || '').split('/').pop() : (p.name === 'top of the file' ? 'top' : 'lines between') + ' of ' + (p.file?.name || p.path || 'the file').split('/').pop() : p.kind === 'test' && !/^\w+$/.test(p.name) ? p.name.slice(1, -1) : (p.owner ? p.owner + '.' : '') + p.name;
const FN = p => /^(function|method)$/.test(p.kind);

// ---------- the parser: one file for each language, loaded when it is needed ----------
const langs = {}; let parser;
async function parse(text, path) {
  const g = langOf(path); if (!g) return cut(null, text, path);
  if (!parser) { await Parser.init({ locateFile: () => '/code/vendor/tree-sitter.wasm' }); parser = new Parser(); }
  langs[g] ||= await Language.load(`/code/vendor/tree-sitter-${g}.wasm`); parser.setLanguage(langs[g]); const t = parser.parse(text), c = cut(t, text, path); t.delete(); return c;
}

// ---------- what is known about the code of each task ----------
// state: READING the first time, READY, FILES (only files that are no program code changed), NOTHING (no change belongs to the task), FAILED
const all = new Map();
const cell = key => { if (!all.has(key)) all.set(key, { key, state: 'READING', busy: false, asked: 0, next: null, writing: false, told: '', code: null }); return all.get(key); };
const said = d => JSON.stringify(d.main), drawn = c => c.state === 'READY' || c.state === 'FILES';

/** The first answer holds only the texts of the files with a main piece, so that they are drawn at once. The rest is read right after it: other changes, and the files that lead to these. */
// A browser holds only six connections, and the code of a large project can take half a minute the first time. So the request of a task that the owner left is dropped.
let asking = null;   // {c, stop}
const leave = c => { if (asking && asking.c !== c) { asking.stop.abort(); asking = null; } };
async function load(c, pid, task) {
  if (c.busy) return; leave(c); const mine = asking = { c, stop: new AbortController() }, get = q => read('/read/code', q, mine.stop.signal); c.busy = true; c.asked = Date.now(); let again = 0;
  try {
    const d = await get({ pid, task, ...(c.d ? { have: c.d.rev } : { part: 1 }) }); c.writing = d.writing; c.trouble = d.why; if (d.renewing || d.writing || d.reading?.length) again = d.writing ? 3000 : 5000;   // a newer answer is being made, or the other computer still reads
    if (c.d && !d.files && String(c.d.away) !== String(d.away)) { c.d.away = d.away; if (c.state === 'NOTHING') draw(c); }
    if (d.reading?.length && !d.files?.length && c.state === 'READING') return;
    if (d.files && c.d?.chosen && !d.chosen && !d.why) again = 5000;   // the code changed, and its sentences are not written yet. The explained pieces stay until they are
    else if (d.files) { offer(c, { d, ch: await changeOf(d) }); if (d.part) { const all = await get({ pid, task }); fill(c, { d: all, ch: await changeOf(all) }); } }
    else if (said(d) !== said(c.next?.d || c.d)) offer(c, { d: { ...(c.next?.d || c.d), ...d }, ch: c.next?.ch || c.ch }); else note(c);
  } catch (e) { if (e.name === 'AbortError') { c.asked = 0; c.last = null; } else if (!drawn(c)) { c.state = 'FAILED'; c.why = e.message; draw(c); } }
  finally { c.busy = false; if (asking === mine) asking = null; }
  if (again) setTimeout(() => shown?.c === c && load(c, pid, task), again);
}
const changeOf = d => { const there = d.files.filter(f => !f.unread); return new Change(parse).load(there.filter(f => !f.gone).map(f => [f.name, f.after]).concat(d.around.map(f => [f.name, f.text])), Object.fromEntries(there.map(f => [f.name, f.new ? null : f.before])), marksOf(there)); };
/** Only a time or a number of files changed, and no line of the code that is shown. */
const sameCode = (a, b) => said(a) === said(b) && !b.part && a.main.every(m => { const [x, y] = [a, b].map(d => d.files.find(f => f.name === m.file)); return x && y && x.before === y.before && x.after === y.after; }) && a.files.map(f => f.name).join() === b.files.map(f => f.name).join();
/** Something new: it is drawn at once, or only announced while the reader is in the code. */
function offer(c, n) {
  if (drawn(c) && !c.next && held(c) && sameCode(c.d, n.d)) { c.d.rev = n.d.rev; return; }
  if (!drawn(c) || !held(c)) { settle(c, n); draw(c); return; }
  c.told = n.d.rev !== c.d.rev ? 'The code changed just now.' : c.d.chosen ? 'New explanations are ready.' : 'The most important pieces are chosen now, each with an explanation.'; c.next = n; note(c);
}
/** The rest of the same answer. The main pieces are the same ones, so nothing moves. */
function fill(c, n) { if (n.d.rev === c.d.rev && said(n.d) === said(c.d)) { settle(c, n); draw(c); } else offer(c, n); }
function settle(c, n) {
  Object.assign(c, n, { next: null, told: '' }); c.by = new Map(c.d.files.map(f => [f.name, f]));   c.main = c.d.main.map(m => ({ ...m, id: place(c.ch, m) })).filter((m, i, l) => m.id && l.findIndex(x => x.id === m.id) === i);
  c.state = c.main.length ? 'READY' : c.d.files.length ? 'FILES' : 'NOTHING'; c.grown = new Map(); if (c.state === 'NOTHING') return;
  c.code = Object.assign(feed(c.ch, c.d, c.main, pieceName, x => madeBy(c, x)), { guess: !c.d.chosen, outside: c.d.outside || 0 });   // a new object: picture.js studies each one once
}
/** The server names a main piece by the lines where it stands. Here the parser knows its exact borders: the piece that has most of these lines. */
function place(ch, m) {
  const over = (p, r) => p && r && p.path === m.file ? Math.max(0, Math.min(p.end, r[1]) - Math.max(p.start, r[0]) + 1) : 0; let best = null, most = 0;
  for (const x of ch.all.values()) { const l = m.now ? over(x.n, m.now) : over(x.o, m.was), full = m.now ? x.n : x.o, w = l && l / Math.max(full.end - full.start + 1, 1) + l * 3 + (!x.p.rest && x.p.name === m.name.split('.').pop() ? 1e4 : 0); if (w > most) { most = w; best = x.id; } }
  return best;
}

// ---------- where it is drawn ----------
let shown = null;   // {c, map, all, p, t}: the two places on the page, beside the step and below it
const held = c => shown?.c === c && (c.used && drawn(c) || [shown.map, shown.all].some(e => e.matches(':hover') || e.contains(document.activeElement)));
// Whoever scrolled, pressed or went to a piece here is reading. Then nothing changes its place by itself any more, also when the pointer rests elsewhere
for (const k of ['wheel', 'pointerdown', 'keydown']) document.addEventListener(k, e => { if (shown && drawn(shown.c) && (k !== 'pointerdown' || shown.map.contains(e.target) || shown.all.contains(e.target)) && !e.target.closest?.('#side, #reader, [data-code]')) shown.c.used = true; }, { passive: true, capture: true });
const pic = makePicture({ html, raw, when, tell: s => { document.getElementById('said').textContent = s; }, by, steps: x => shown.c.grown.get(x.id) || askSteps(x), askSteps, note: () => raw(shown ? noteOf(shown.c) : ''), later: t => page.lastOpen?.()?.t > t, changed: () => document.dispatchEvent(new Event('unfolded')) });
/** Reads how one piece came to be, when the owner opens that. state: READING, READY, CHANGED (the file is another one by now), AWAY (its computer cannot be asked), FAILED */
function askSteps(x) {
  const { c, p, t } = shown, all = c.grown, old = all.get(x.id); if (old && ['READY', 'READING'].includes(old.state)) return old; const come = g => { all.set(x.id, g); if (shown?.c === c && c.grown === all) pic.stepsCame(x); };
  all.set(x.id, { state: 'READING' });
  read('/read/steps', { pid: p.pid, task: t.id, file: x.file, side: x.side, first: x.from, last: x.to, have: x.sig }).then(d => come({ ...d, rows: d.steps.map(s => rowsOf(s.rows.map(([sign, text]) => sign + text), x.file)) }), () => come({ state: 'FAILED' }));
  return all.get(x.id);
}
/** What was opened last in the code: {t: when, words: what Escape does with it} */
export const codeLast = () => shown ? pic.last() : null;
/** A panel opens or closes beside the page, which gets narrower or wider. Returns what puts the page back to where the reader was. */
export const codeSide = () => { const back = pic.anchor(); return () => { pic.mount(); back(); }; };
export const pieces = (p, t) => { const c = all.get(`${p.pid}/${t.id}`); return c?.state === 'READY' ? c.main.length : 0; };
/** Called after each drawing of the page. Fills the two places, and asks again when the project went on. */
export function mountCode(p, t) {
  const map = t && document.querySelector('#main [data-slot=code]'), all = t && document.querySelector('#main [data-slot=pieces]'); if (!map || !all) { shown = null; leave(null); pic.leave(); return; }
  const c = cell(`${p.pid}/${t.id}`), same = shown?.c === c && shown.map === map && shown.zone === S.P.zone && map.innerHTML, soon = 'soon' in map.dataset && Date.now() - (c.since ??= Date.now()) < 3000, freed = same && shown.soon && !soon; shown = { c, map, all, zone: S.P.zone, p, t, soon };   // soon: what stands above the code still comes, and would push the code down under the pointer. Three seconds at most
  leave(c); if (!same) { c.used = false; draw(c); } else if (freed) draw(c); note(c); follow();
}
/** Asks for the code the first time, and again when the project went on, soon after a task went to another state: its last change came with that. Also while the page holds still under the pointer: then `load` only offers what is new. */
function follow() {
  if (!shown) return; if (shown.soon && Date.now() - shown.c.since >= 3000) { shown.soon = false; draw(shown.c); } const { c, p, t } = shown, q = page.live?.projects?.find(x => x.pid === p.pid), last = q?.last ?? p.last, state = q?.tasks?.find(x => x.id === t.id)?.state ?? t.state;
  const back = !!c.d?.away?.length && c.d.away.every(n => page.live?.machines?.find(m => m.name === n)?.reach === 'HERE');   // the computers that could not be asked answer again: what they have is missing here
  if (c.state === 'READING' && !c.busy || back && Date.now() - c.asked > 5000 || Date.now() - c.asked > (state === 'WORKING' || state !== c.stood ? 12_000 : 90_000) && c.last !== last) { c.last = last; c.stood = state; load(c, p.pid, t.id); }
}
setInterval(() => { if (!document.hidden && document.querySelector('#main [data-slot=code]')) follow(); }, 1500);
function draw(c) {
  if (shown?.c !== c) return; const { map, all, p, t } = shown, ready = drawn(c) && !shown.soon, back = pic.anchor();
  map.innerHTML = ready ? String(pic.map(p, t, c.code)) : `<span class="label">The code of this task</span>${c.state === 'READING' || drawn(c) ? '<h2 class="muted">Reading the code</h2>' : c.state === 'FAILED' ? `<h2>The code could not be read</h2><p class="muted">${h(c.why)}</p><p class="actions"><button class="btn" data-code="again">Try again</button></p>` : nothing(c)}`;
  all.innerHTML = ready ? String(pic.picture(p, t, c.code)) : ''; map.closest('.under').classList.toggle('solo', ready && c.main.length === 1);
  if (ready) { pic.mount(); back(); forgotten(c); } else pic.leave();
  if (ready && !c.d.part && wanted.file?.task === c.key) { pic.openFile(wanted.file.name); wanted.file = null; } note(c);
}
const noteOf = c => c.next ? `${h(c.told)} <button class="link" data-code="new">Show it</button>` : c.d?.chosen ? '' : c.writing ? 'The explanations are being written.' : c.trouble ? 'The explanations could not be written.' : '';
/** That the code changed stands as a line of its own in the message box, where it covers nothing. Without a message box it lies over the page, in its place below the list. */
function note(c) {
  if (shown?.c !== c) return; const box = document.querySelector('.dock .cnote'), at = shown.map.querySelector('.cnote'), say = noteOf(c), up = box && c.next;
  for (const [e, text] of [[box, up ? say : ''], [at, up ? '' : say]]) if (e && e.said !== text) { e.innerHTML = text; e.said = text; }
}
const gone = l => `<h2>Nothing of it is in the code any more</h2><p class="muted">This task wrote ${l.slice(0, 5).map(r => `${r.n === 1 ? 'one line' : `${r.n} lines`} in ${thing(r.work, { path: r.path }, h(r.name))}`).join(', ')}${l.length > 5 ? ` and lines in ${l.length - 5} more files` : ''}. Later changes replaced all of that.</p>`;
function nothing(c) {
  if (c.d.replaced?.length) return gone(c.d.replaced); const { p, t } = shown, all = `<a href="${to({ tid: 'code', step: null, side: null })}" data-loose>See all changed files of ${h(p.name)}</a>`;
  if (t.steps.length && t.steps.every(s => s.st === 'NEXT')) return '<h2>No changed files yet</h2><p class="muted">No step of this task has started. Files appear here as soon as an agent changes one for it.</p>';
  if (c.d.away.length) return `<h2>No changed file is known</h2><p class="muted">The records of this computer show none for this task. ${h(c.d.away.join(', '))} cannot be asked now. ${all}</p>`;
  if (c.d.outside) return `<h2>No changed file inside of this project</h2><p class="muted">${plural(c.d.outside, 'file was', 'files were')} changed outside of this project. ${c.d.outside === 1 ? 'It is' : 'They are'} not shown here. ${all}</p>`;
  if (t.state !== 'DONE' && t.steps.some(s => s.st === 'DONE')) return `<h2>No changed file is known</h2><p class="muted">The records show no changed file for this task. ${all}</p>`;
  return t.state === 'DONE' ? `<h2>This task changed no files</h2><p class="muted">The records show no changed file that belongs to it. Is one missing? ${all}</p>` : `<h2>No changed files yet</h2><p class="muted">They appear here as soon as an agent changes one for this task. ${all}</p>`;
}
document.addEventListener('click', e => { const b = e.target.closest?.('[data-code]'); if (!b || !shown) return; const { c, p, t } = shown; if (b.dataset.code === 'new') { settle(c, c.next); draw(c); } else { c.state = 'READING'; draw(c); load(c, p.pid, t.id); } });
document.addEventListener('back', () => { if (shown?.c.state !== 'FAILED') return; const { c, p, t } = shown; c.state = 'READING'; draw(c); load(c, p.pid, t.id); });   // the server answers again

/** Who made the change that is seen in a piece: the one with the most lines in it comes first. */
function madeBy(c, x) {
  if (!x?.p) return null; const f = c.by.get(x.p.path), old = x.o && c.by.get(x.o.path); if (!f || !x.rows.some(r => r.k !== 'same')) return null; const ks = new Map();
  for (const r of x.rows) { if (r.k === 'same') continue; const hit = (runs, n) => runs?.find(([a, l]) => n >= a && n < a + l)?.[2]; const k = r.n !== undefined ? hit(f.came, r.n) : hit(old?.went, r.o); if (k !== undefined && k >= 0) ks.set(k, (ks.get(k) || 0) + 1); }
  const ss = f.steps.filter(s => ks.has(s.k)), many = new Map(), by = ss.flatMap(s => s.by.map(b => { const w = b.agent || b.work; many.set(w, (many.get(w) || 0) + ks.get(s.k)); return b; })).sort((a, b) => many.get(b.agent || b.work) - many.get(a.agent || a.work) || b.t - a.t);
  const all = by.filter((b, i) => by.findIndex(x => (x.agent || x.work) === (b.agent || b.work)) === i);
  return by.length ? { ...by[0], n: all.length, all, steps: ss.length, sure: ss.every(s => s.sure), from: Math.min(...by.map(b => b.t)), till: Math.max(...by.map(b => b.t)), also: [...new Set(ss.flatMap(s => s.also))] } : { n: 0 };
}
/** short: only the name. more: makes the button that shows all who changed it. grew: makes the button that shows the steps in which a piece was written */
function by(b, short, more, grew) {
  if (!b) return short ? '' : 'Not changed, shown because the change needs it'; if (!b.n) return short ? '' : 'It is not known who changed it'; const p = shown.p, a = p.agents[b.agent], name = b.agent ? a?.title || a?.name || 'a subagent' : p.leads[b.work]?.name || 'a session', side = b.agent ? a && `agent:${b.agent}` : p.leads[b.work] && `lead:${b.work}`;
  const who = html`${b.sure ? 'by' : 'probably by'} ${side ? html`<button class="link" data-side="${side}" title="${b.title}">${name}</button>` : name}`, others = b.also.map(i => p.tasks.find(t => t.id === i)).filter(Boolean); if (short) return who;
  const [x, y] = [b.from, b.till].map(t => at(t).split(', ')), day = x.slice(0, -1).join(', '), time = b.till - b.from > 6e5 && at(b.from) !== at(b.till) ? day === y.slice(0, -1).join(', ') ? `${day && day + ', '}between ${x.at(-1)} and ${y.at(-1)}` : `between ${at(b.from)} and ${y.length > 1 ? '' : 'today, '}${at(b.till)}` : at(b.till);
  return html`${who}${b.n > 1 && html` and ${more ? more(`${b.n - 1} more`) : `${b.n - 1} more`}`}, ${grew && b.steps > 1 ? grew(`in several steps, ${time}`) : time}${others.length > 0 && html`. Also part of ${others.map((t, i) => html`${i > 0 && ' and '}<a href="${to({ tid: t.id, step: null, side: null })}">${t.title}</a>`)}`}`;
}
/** What the code itself says could be forgotten. Only when it would change what the owner does: a caller without the new value. That the old form of a line still stands elsewhere is not said here: most of those places have nothing to do with it. The code is shown first. */
function forgotten(c) {
  if (c.checked === c.ch) { c.code.worth = c.checks; return; }
  setTimeout(() => { if (c.checked === c.ch || c.state !== 'READY') return; c.checks = c.ch.callers().map(k => ({ title: k.title, say: k.say, at: k.at.filter(a => a.row !== undefined).map(a => ({ file: c.ch.piece(a.id).path, row: a.row })) })); c.checked = c.ch; c.code.worth = c.checks; if (shown?.c === c && c.checks.length) pic.redraw(); }, 500);
}
