// The code of a task. The pieces stand below each other in the order of the program, each with only what changed,
// and a line beside them leads from the piece that uses a name to the piece that makes it.
// Whatever opens, opens below the thing that was clicked, so nothing above it moves.
import { bringIn, delta } from '/common.js';
import { study, choose, fold, places, beside, leftmost, rowsOf, ROW, SHOW, SURE } from './pieces.js';

const KIND = { 'rest of this file': 'The files of the code above', 'other code': 'Other code', setting: 'Settings', test: 'Tests', text: 'Documents and styles', data: 'Data and other files', mechanical: 'Only copied, moved or reformatted' };
const SMALL = 760, FIRST_ON_SMALL = 8;                                                             // a phone: narrower than SMALL, and a piece shows FIRST_ON_SMALL lines at first
const GUTTER = 28, SCROLLBAR = 15, HALF = 70;                                                      // side by side is offered when HALF characters (or the longest line of the piece) fit in each half. Longer lines go on in the next row
const many = (n, one, more = one + 's') => `${n} ${n === 1 ? one : more}`, list = a => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a.at(-1);
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches, small = () => innerWidth <= SMALL;

// by: who made a piece or a file, as a sentence with links. steps: how a piece came to be, { state, steps }. askSteps: reads that. note: what stands below the list
export function makePicture({ html, raw, when, tell, by, steps, askSteps, note, later, changed: told }) {
  const studies = new WeakMap(), states = {}, read = c => studies.get(c) || (s => (studies.set(c, s), s))(study(c));
  // now: the task on the page { p, t, S, st }. st.open: every fold, name, list and piece that is open. st.trail: what Esc closes, the last one first. st.show: which version of its code is on the page
  let now = null, pair = null;                                                                        // pair: the piece that is open side by side, or null
  const enter = (p, t, c) => { now = { p, t, c, S: read(c), st: states[p.pid + '/' + t.id] ??= { open: new Set(c.pieces.length ? [] : ['support']), trail: [], at: new Map(), show: SHOW.BOTH } }; };
  const ver = () => pair === null ? now.st.show : SHOW.BOTH;                                                // side by side always shows both versions
  const nr = i => now.S.order.indexOf(i) + 1, whole = i => now.st.open.has('whole:' + i), linksNow = () => now.S.links[now.st.show];
  const allNew = () => now.S.pieces.every(p => p.isNew);
  const chev = raw('<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2.5L7.5 6 4 9.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>');
  const sheet = document.createElement('section'); Object.assign(sheet, { id: 'pair', hidden: true, tabIndex: -1 }); sheet.setAttribute('role', 'dialog'); sheet.setAttribute('aria-modal', 'true'); sheet.setAttribute('aria-label', 'Before and after, side by side'); document.body.append(sheet);

  // -- one line of code: the spaces before it, the changed words, and the names that open something
  function lineOf(r, ctx, home, names) {
    const mark = (a, b) => { const out = []; let at = a; for (const [x, y] of r.marks) { const s = Math.max(x, a), e = Math.min(y, b); if (s >= e) continue; out.push(html`${r.text.slice(at, s)}<mark>${r.text.slice(s, e)}</mark>`); at = e; } out.push(html`${r.text.slice(at, b)}`); return out; };
    const spots = names.filter(n => n.at >= r.indent).map(n => ({ ...n, k: `name:${ctx}>${r.i}>${n.name}` })), card = ctx === 'p' + home.i;
    const made = card && home.makes?.find(d => d.r === r); if (made && linksNow().some(l => l.to === home.i && l.def.row === r)) spots.push({ at: r.text.indexOf(made.name), name: made.name, made: true });
    spots.sort((a, b) => a.at - b.at); const out = [], left = Math.max(0, r.indent - (home.base || 0)); let at = r.indent;
    for (const n of spots) { if (n.at < at) continue; const e = n.at + n.name.length; out.push(mark(at, n.at), n.made ? html`<span class="made" data-made="${n.name}">${mark(n.at, e)}</span>` : html`<span class="nm ${card && linksNow().some(l => l.from === home.i && l.name === n.name && l.use.row === r) && 'to'}" role="button" tabindex="0" data-pic="${n.k}" data-name="${n.name}" aria-expanded="${String(now.st.open.has(n.k))}" title="Show where ${n.name} is made">${mark(n.at, e)}</span>`); at = e; }
    out.push(mark(at, r.text.length));
    return html`<div class="ln ${r.look || r.kind} ${r.comment && 'note0'} ${!r.text.trim() && 'empty'}" data-row="${ctx}.${r.i}" style="--in:${left}">${left > 0 && html`<span class="ws">${' '.repeat(left)}</span>`}${out}${!r.text.trim() && ' '}</div>`;
  }
  // One pattern for every fold: how many lines, and what they are
  function foldWords(f, home) {
    const ch = f.added + f.removed;
    if (f.elsewhere) return `${many(f.n, 'line')} of this edit ${f.n === 1 ? 'is' : 'are'} in piece ${nr(home.twins?.[0]?.i ?? home.i)}`;
    if (f.more) return `${many(f.n, 'more line')}${!home.isNew && ch ? `, ${ch} changed` : ''}`;
    if (home.isNew) return f.comments === f.n ? many(f.n, 'comment line') : many(f.n, 'more line');
    if (f.comments === f.n && ch < f.n) return many(f.n, 'comment line') + (ch ? `, ${ch} changed` : '');
    if (ch > f.changedComments || f.comments === f.n) return `${f.n} ${f.removed ? f.added ? 'changed' : 'removed' : 'new'} ${f.comments === f.n ? 'comment ' : ''}${f.n === 1 ? 'line' : 'lines'}`;
    return ch ? `${many(f.n, 'line')}, ${ch} changed in comments` : many(f.n, 'unchanged line');
  }
  function foldRow(x, ctx, home) {
    const k = `fold:${ctx}>${x.key}`, on = now.st.open.has(k), hot = !home.isNew && !x.elsewhere && !x.more && x.added + x.removed > x.changedComments;     // hot: a part of the change is folded here
    return { on, row: html`<button class="fold ${hot && 'hot'}" data-pic="${k}" aria-expanded="${String(on)}">${chev}<span>${on && 'Hide '}${foldWords(x, home)}</span></button>` };
  }
  // Lines that this version does not have. Whoever presses the note sees them
  function holeRow(h, ctx, home) { const k = `fold:${ctx}>hole${h.rows[0].i}`, on = now.st.open.has(k), one = h.n === 1, did = h.kind === ROW.ADDED ? 'added' : 'removed'; return html`<button class="fold ${did === 'added' && 'hot'}" data-pic="${k}" aria-expanded="${String(on)}">${chev}<span>${on ? `Hide the ${one ? 'line' : `${h.n} lines`} ${did} here` : `${many(h.n, 'line')} ${one ? 'was' : 'were'} ${did} here`}</span></button>${on && h.rows.map(r => row(r, ctx, home))}`; }
  const code = (items, ctx, home) => items.map(x => { if (x.apart) return jump({}); if (x.hole) return holeRow(x.hole, ctx, home); if (!x.fold) return row(x.row, ctx, home); const f = foldRow(x, ctx, home); return html`${f.row}${f.on && x.fold.map(r => row(r, ctx, home))}`; });
  const jump = () => html`<div class="jump">Another place in the file</div>`;
  const namesOf = (r, ctx, home) => ctx.split('|').length > 4 ? [] : now.S.names(r, home);
  const peeks = (r, ctx, home, names) => names.filter((n, i) => names.findIndex(m => m.name === n.name) === i && now.st.open.has(`name:${ctx}>${r.i}>${n.name}`)).map(n => peek(n, ctx, r, home));
  function row(r, ctx, home) { if (r.kind === ROW.JUMP) return jump(r); const names = namesOf(r, ctx, home); return html`${lineOf(r, ctx, home, names)}${peeks(r, ctx, home, names)}`; }
  // A name that was opened: the lines that make it, directly below the line with the name
  const isChanged = r => r.kind === ROW.ADDED || r.kind === ROW.REMOVED;
  function peek(n, ctx, r, home) {
    const defs = now.S.define(n.name, home, r), k = `name:${ctx}>${r.i}>${n.name}`;
    return html`<div data-of="${k}" class="peek ${defs.every(d => d.rows.every(x => !x.text.trim() || x.kind === ROW.ADDED)) && 'new0'}" style="--in:${Math.min(Math.max(0, r.indent - (home.base || 0)), 8)}">${defs.map((d, j) => {
      const id = `${ctx}|${r.i}>${n.name}>${j}`, lines = new Set(d.rows), own = x => lines.has(x), real = d.rows.filter(x => x.text.trim() && x.kind !== ROW.JUMP), isNew = real.every(x => x.kind === ROW.ADDED), touched = real.some(isChanged), f = d.file, fk = `file:${id}`, a = touched && d.home.by;
      const see = choose(d.home.rows, { own, isNew: true, budget: 14 }), state = isNew ? 'new in this task' : touched ? 'changed in this task' : 'not changed', maybe = defs.length === 1 && !d.sure && ', probably this one';
      return html`<div class="ph"><b>${n.name}</b>${f ? html`<button class="link" data-pic="${fk}" aria-expanded="${String(now.st.open.has(fk))}" title="${f.what === 'read' ? 'Show' : 'Show all changes in'} ${d.short}">${d.short}</button>` : html`<span>${d.short}</span>`}<span>${state}${maybe}</span>${defs.length > 1 && html`<span>${j + 1} of ${defs.length} places with this name</span>`}<span class="do">${d.piece != null ? !pair && html`<button class="link" data-pic="go:${d.piece}">Go to piece ${nr(d.piece)}</button>` : a && html`<span>${by(a, true)}</span>`}${j === 0 && html`<button class="link" data-pic="${k}">Close</button>`}</span></div>${code(fold(d.rows, see, ver(), { own }), id, { ...d.home, base: leftmost(d.rows), isNew, makes: d.home.makes })}
        ${f && now.st.open.has(fk) && html`<div class="panel" data-of="${fk}"><div class="ph"><b>${f.what === 'read' ? `${f.short}, not changed in this task` : `All changes in ${f.short}, ${delta(f.add, f.rem)}`}</b></div>${fileRows(f, id + '|file')}</div>`}`; })}</div>`;
  }
  // All changes of a file: old and new lines, whichever version the pieces show
  const asHome = f => Object.assign(Object.create(f), { isNew: f.rows.every(r => r.kind === ROW.ADDED || r.kind === ROW.JUMP) });
  function fileRows(f, ctx) { const home = asHome(f); return html`${code(fold(f.rows, choose(f.rows, { isNew: home.isNew }), SHOW.BOTH), ctx, home)}`; }

  const ruler = document.createElement('span'); ruler.id = 'ruler'; ruler.textContent = '0'.repeat(100); ruler.setAttribute('aria-hidden', 'true'); document.body.append(ruler);
  const charWidth = () => ruler.getBoundingClientRect().width / 100;
  // -- a piece: its sentence, its code, and below it where it stands, who wrote it and what else belongs to it
  const longest = p => Math.max(...p.rows.filter(p.owned).map(r => r.text.length - p.base)), twoSided = p => !p.isNew && p.rem > 0, canPair = p => twoSided(p) && innerWidth >= 2 * (Math.min(HALF, longest(p)) * charWidth() + GUTTER) + SCROLLBAR;
  // A piece that only adds lines has nothing old to show, so 'Before' shows the unchanged lines at that place
  const around = p => { const l = p.rows.filter(r => p.owned(r) && !r.comment && r.text.trim() && r.kind !== ROW.JUMP); return l.filter((r, i) => !isChanged(r) && l.slice(Math.max(0, i - 2), i + 3).some(isChanged)); };
  // What stands in the box of a piece. all: with every line of it. Side by side has more room, so there only comments and longer unchanged parts are folded
  function cut(p, v, all) {
    const mine = p.rows.filter(p.owned), wide = pair !== null, see = all ? new Set(mine) : wide ? new Set([...p.see, ...mine.filter(r => !r.comment && r.text.trim() && (r.kind === ROW.ADDED || r.kind === ROW.REMOVED))]) : v === SHOW.BEFORE && p.rem === 0 ? new Set([...p.see, ...around(p)]) : p.see;
    return fold(p.rows, see, v, { own: p.owned, trim: !all, least: wide ? 4 : p.isNew ? 3 : 2, most: !all && !wide && small() ? FIRST_ON_SMALL : Infinity });
  }
  const wholeLink = i => { const p = now.S.pieces[i], mine = p.rows.filter(r => p.owned(r) && r.text.trim()).length, less = cut(p, SHOW.BOTH, false).filter(x => x.row?.text.trim()).length < mine, n = p.rows.filter(r => p.owned(r) && (ver() === SHOW.BOTH || r.kind !== (ver() === SHOW.AFTER ? ROW.REMOVED : ROW.ADDED))).length; return (whole(i) || less) && html`<button class="link" data-pic="whole:${i}" aria-expanded="${String(whole(i))}">${whole(i) ? p.isNew ? 'Show the main lines' : 'Show only the changes' : `Show all ${n} lines`}</button>`; };
  const facts = (p, named = true) => html`${named && html`<b>${p.name}</b>`}<span>${p.isNew ? 'new' : 'changed'}, ${delta(p.add, p.rem)}</span>`;
  function card(i) {
    const { S, st } = now, p = S.pieces[i], ctx = 'p' + i, one = S.pieces.length === 1, none = st.show === SHOW.BEFORE && p.isNew;
    const items = none ? [] : cut(p, st.show, whole(i)), rest = S.restOf(p), users = S.usersOf(p) || [], ru = `rest:${i}`, uu = `users:${i}`, gk = `steps:${i}`, others = users.filter(u => !u.own), tests = others.filter(u => u.f.what === 'test').length, code2 = others.length - tests;
    const used = list([users.length > others.length && 'this file', code2 && many(code2, 'other file'), tests && many(tests, 'test file')].filter(Boolean));
    const panel = (k, title, inner) => st.open.has(k) && html`<div class="panel" data-of="${k}"><div class="ph"><b>${title}</b><span class="do"><button class="link" data-pic="${k}">Close</button></span></div>${inner}</div>`, opens = (k, w) => html`<button class="link" data-pic="${k}" aria-expanded="${String(st.open.has(k))}">${w}</button>`;
    return html`<article class="card ${p.isNew && 'fresh0'}" data-card="${i}" data-piece-no="${i}"><header>${!one && html`<span class="num" aria-hidden="true">${nr(i)}</span>`}<h3 tabindex="-1">${one ? p.name : p.why}</h3><span class="do">${canPair(p) && html`<button class="link" data-pic="pair:${i}">Side by side</button>`}${!none && wholeLink(i)}</span></header>
      <div class="box" data-of="whole:${i}">${none ? html`<p class="gone">This code is new. Before this task it did not exist.${p.by?.steps > 1 && opens(gk, 'See how it was written, step by step')}</p>` : code(items, ctx, p)}</div>
      <p class="from fact">${facts(p, !one)}${rest ? opens(ru, `All changes in ${p.short}`) : html`<span>${p.short}</span>`}${users.length > 0 && opens(uu, `Used in ${used}`)}<span class="by">${by(p.by, false, w => opens(`who:${i}`, w), w => opens(gk, w))}</span></p>
      ${p.by?.steps > 1 && st.open.has(gk) && panel(gk, `How ${p.name} was written, step by step`, grown(p))}
      ${p.by?.all?.length > 1 && panel(`who:${i}`, 'Who changed this piece', html`<ul class="who">${p.by.all.map(b => html`<li>${by({ ...b, n: 1, also: [] }, true)} <span class="fact">${when(b.t)}</span></li>`)}</ul>`)}
      ${rest && panel(ru, `All changes in ${p.short}, ${delta(rest.add, rest.rem)}`, fileRows(rest, 'r' + i))}${users.length > 0 && panel(uu, `Where ${list(p.makes.map(d => d.name).filter((x, k, l) => l.indexOf(x) === k).slice(0, 3)) || p.name} ${p.makes.length > 1 && new Set(p.makes.map(d => d.name)).size > 1 ? 'are' : 'is'} used in the files that were changed or read`, users.map(({ f, hits, own }) => { const k = `uses:${i}-${f.id}`, on = st.open.has(k); return html`<div class="ph sub"><button class="link" data-pic="${k}" aria-expanded="${String(on)}" title="${on ? 'Show only the places' : f.what === 'read' ? 'Show the whole file' : 'Show all changes in it'}">${f.short}</button><span>${own ? 'the file of this piece' : f.what === 'test' ? 'a test' : ''}</span></div><div data-of="${k}">${on ? fileRows(f, k) : code(places(f.rows, hits), `u${i}-${f.id}`, asHome(f))}</div>`; }))}</article>`;
  }
  // How a piece came to be: each step with its time and the lines that it changed
  const stepKey = (p, s) => `step:${p.i}:${s.k}`;
  function grown(p) {
    const g = steps(p); if (g.state !== 'READY') return html`<p class="gone">${{ READING: 'Reading the steps.', CHANGED: 'This file changed just now. Close this and open it again in some seconds.', AWAY: 'The computer with this file cannot be asked now.', FAILED: 'The steps could not be read. Close this and open it again.' }[g.state]}</p>`;
    return g.steps.map((s, n) => {
      const k = stepKey(p, s), on = now.st.open.has(k), rows = g.rows[n], count = kind => rows.filter(r => r.kind === kind && r.text.trim()).length, plus = count(ROW.ADDED), minus = count(ROW.REMOVED), isNew = !rows.some(r => r.text.trim() && r.kind !== ROW.ADDED), b = s.by.at(-1);
      return html`<button class="step" data-pic="${k}" aria-expanded="${String(on)}">${chev}<b>${b ? when(b.t) : 'At an unknown time'}</b><span>${isNew ? 'written' : 'changed'}, ${delta(plus, minus)}</span></button>${on && html`<div data-of="${k}">${code(fold(rows, choose(rows, { isNew }), SHOW.BOTH, { trim: true }), k, { what: 'text', isNew, base: leftmost(rows) })}${b && html`<p class="fact stepby">${by({ ...b, n: 1, sure: s.sure, also: [] }, true)}</p>`}</div>`}`;
    });
  }

  // -- the head of the code, beside the step: what each piece does, in one line, and how the pieces belong together
  const seg = () => !allNew() && html`<span class="seg" role="group" aria-label="Which version of the code to show">${[[SHOW.BOTH, 'What changed'], [SHOW.BEFORE, 'Before'], [SHOW.AFTER, 'After']].map(([m, w]) => html`<button data-pic="show:${m}" aria-pressed="${String(now.st.show === m)}">${w}</button>`)}</span>`;
  const title = () => { const n = now.S.pieces.length, what = now.c.guess ? 'largest' : 'most important'; return !n ? 'It changed no program code, only the files below' : n === 1 ? `The ${what} piece` : `The ${n} ${what} pieces`; };
  function map(p, t, c) {
    enter(p, t, c); const { S } = now, one = S.pieces.length === 1, linked = S.linked.length > 0;
    return html`<div class="maphead"><div class="row1"><span class="label">The code of this task</span></div><div class="sw"><h2>${title()}</h2>${seg()}</div></div>
      <div><div class="map ${linked && 'linked'}"><svg class="wires" aria-hidden="true"></svg><ol>${S.order.map(i => html`<li><button data-pic="go:${i}" data-node="${i}" title="${one ? 'Go to the code' : `Go to piece ${nr(i)}, key ${nr(i)}`}">${!one && html`<span class="num">${nr(i)}</span>`}<span class="y">${S.pieces[i].why}</span></button></li>`)}</ol></div><p class="muted note1 cnote" role="status">${note()}</p></div>`;
  }
  function inner() {
    const { S, st } = now, one = S.pieces.length === 1, L = S.links[SHOW.AFTER];
    const changed = S.files.filter(f => f.what !== 'read'), groups = Object.entries(KIND).map(([k, w]) => [w, changed.filter(f => f.what === k)]).filter(x => x[1].length), sum = k => changed.reduce((n, f) => n + f[k], 0), all = st.open.has('support');
    return html`${S.pieces.length > 1 && html`<div class="bar"><div><span class="mini0">${S.order.map((i, k) => html`${k > 0 && html`<i aria-hidden="true">${L.some(l => l.to === i && l.from === S.order[k - 1]) && '→'}</i>`}<button data-pic="go:${i}" data-tab="${i}" title="${S.pieces[i].why}"><span class="num">${nr(i)}</span><span class="nam">${S.pieces[i].name}</span></button>`)}</span>${seg()}</div></div>`}
      <svg class="wires" aria-hidden="true"></svg>${S.order.map(card)}
      ${changed.length > 0 && html`<section class="support" data-of="support"><button data-pic="support" aria-expanded="${String(all)}">${chev}<span>${changed.length === 1 ? 'The changed file' : `All ${changed.length} changed files`}</span><span class="fact">${delta(sum('add'), sum('rem'))}</span></button>${all && groups.map(([w, l]) => html`<h3 class="label">${w}, ${l.length}</h3><ul>${l.map(f => { const k = 'file:' + f.id, o = st.open.has(k); return html`<li><button data-pic="${k}" aria-expanded="${String(o)}">${chev}<span>${f.short}</span><span class="fact">${delta(f.add, f.rem)}</span></button>${o && html`<div class="box" data-of="${k}">${fileRows(f, 'f' + f.id)}</div>`}</li>`; })}</ul>`)}${all && now.c.outside > 0 && html`<p class="note1 muted">${now.c.outside === 1 ? '1 more file lies' : `${now.c.outside} more files lie`} outside of the project, for example in /tmp, and ${now.c.outside === 1 ? 'is' : 'are'} not in this list.</p>`}</section>`}${now.c.worth?.length > 0 && forgotten(now.c.worth, st.open.has('worth'))}<div class="tail"></div>`;
  }
  // What the code itself says could have been forgotten: each place with the lines around it
  const forgotten = (l, on) => html`<section class="support" data-of="worth"><button data-pic="worth" aria-expanded="${String(on)}">${chev}<span>Perhaps forgotten, ${l.length}</span></button>${on && l.map((k, i) => html`<div class="chk"><h3>${k.title}</h3><p class="muted">${k.say}</p>${[...new Set(k.at.map(a => a.file))].slice(0, 4).map(name => { const f = now.S.files.find(f => f.file === name), rows = new Set(k.at.filter(a => a.file === name).map(a => a.row)); const key = `worthfile:${i}-${f?.id}`, open = f && now.st.open.has(key); return f && html`<div class="panel"><div class="ph"><button class="link" data-pic="${key}" aria-expanded="${String(open)}" title="${open ? 'Show only the places' : f.what === 'read' ? 'Show the whole file' : 'Show all changes in it'}">${f.short}</button></div><div data-of="${key}">${open ? fileRows(f, key) : code(places(f.rows, f.rows.filter(r => rows.has(r.n))), `w${i}-${f.id}`, asHome(f))}</div></div>`; })}</div>`)}</section>`;
  const picture = (p, t, c) => { enter(p, t, c); return html`<section id="picture" class="${[now.S.linked.length > 0 && 'linked', now.S.pieces.length === 1 && 'one'].filter(Boolean).join(' ')}" aria-label="The changed code">${inner()}</section>`; };

  // -- one piece side by side, over the whole window. The browser's history holds it, so Back closes it too
  function pairRows(items, ctx, home) {
    const out = [], old = [], fresh = [], cell = (r, right) => r ? lineOf(r, ctx, home, right || r.kind === ROW.REMOVED ? namesOf(r, ctx, home) : []) : html`<div class="ln none"></div>`;
    const put = (a, b) => { const l = [a !== b && a, b].filter(Boolean); out.push(html`<div class="two">${cell(a, false)}${cell(b, true)}</div>${l.map(r => peeks(r, ctx, home, namesOf(r, ctx, home)))}`); };
    const flush = () => { if (old.length || fresh.length) beside(old.splice(0), fresh.splice(0)).forEach(([a, b]) => put(a, b)); };
    const add = r => { if (r.kind === ROW.JUMP) { flush(); out.push(jump(r)); } else if (r.kind === ROW.REMOVED) old.push(r); else if (r.kind === ROW.ADDED) fresh.push(r); else { flush(); put(r, r); } };
    for (const x of items) { if (!x.fold) { add(x.row); continue; } flush(); const f = foldRow(x, ctx, home); out.push(f.row); if (f.on) { x.fold.forEach(add); flush(); } }
    flush(); return out;
  }
  const pairable = () => now.S.order.filter(i => twoSided(now.S.pieces[i]));
  function pairInner() {
    const { S } = now, p = S.pieces[pair], l = pairable(), only = S.order.filter(i => !l.includes(i)).map(nr), at = l.indexOf(pair), step = (i, w) => html`<button class="btn" ${i === undefined ? raw('disabled') : ''} data-pic="pair:${i}">${w}</button>`;
    return html`<header><div><span class="label">${S.pieces.length > 1 ? `Piece ${nr(pair)} of ${S.pieces.length}, side by side${only.length ? `. ${only.length === 1 ? `Piece ${only[0]} only adds` : `Pieces ${list(only.map(String))} only add`} lines, so there is nothing to compare` : ''}` : 'Side by side'}</span><h2>${p.why}</h2><p class="from fact">${facts(p)}<span>${p.short}</span></p></div><span class="do">${wholeLink(pair)}${l.length > 1 && html`${step(l[at - 1], html`<kbd>K</kbd> Piece before`)}${step(l[at + 1], html`Next piece <kbd>J</kbd>`)}`}<button class="btn" data-pic="unpair">Close <kbd>Esc</kbd></button></span></header>
      <div class="two heads"><span class="label">Before</span><span class="label">After</span></div><div class="box">${pairRows(cut(p, SHOW.BOTH, whole(pair)), 'c' + pair, p)}</div>`;
  }
  const inPair = k => /^name:c\d/.test(k), taskNow = () => now.p.pid + '/' + now.t.id;
  function drawPair(i) {                                        // the one place that opens, changes and closes it
    const was = pair, top = i === was ? sheet.scrollTop : 0; pair = i; sheet.hidden = i === null; document.documentElement.classList.toggle('paired', i !== null); for (const id of ['frame', 'side']) document.getElementById(id).inert = i !== null;
    sheet.innerHTML = i === null ? '' : pairInner(); sheet.scrollTop = top; if (i !== null && was !== i) sheet.focus({ preventScroll: true });
  }
  function openPair(i) { history[pair === null ? 'pushState' : 'replaceState']({ pair: i, task: taskNow() }, '', location.hash); drawPair(i); tell(`Piece ${nr(i)}, before and after side by side`); }
  function backToPage() {                                       // the page stands where it was. After a walk to another piece it stands at that one
    const was = pair; now.st.trail.filter(inPair).forEach(close); drawPair(null); redraw(); const r = document.querySelector(`#picture [data-card="${was}"]`)?.getBoundingClientRect(); if (r && (r.bottom < 60 || r.top > innerHeight - 60)) goPiece(was); q('pair:' + was)?.focus({ preventScroll: true });
  }
  const sideOpen = () => !document.getElementById('side').hidden;
  // What is open side by side stands in the state of the browser's history, so a page that is drawn again can open it again
  const wanted = () => { const s = history.state; return s?.pair != null && live() && s.task === taskNow() && !sideOpen() ? s.pair : null; };
  addEventListener('popstate', e => { if (sideOpen()) return; const to = e.state?.pair != null && live() && e.state.task === taskNow() ? e.state.pair : null; if (to === null && pair === null) return; e.stopImmediatePropagation(); to === null ? backToPage() : drawPair(to); });

  // -- the lines beside the pieces. They end at the edge of the code, on the height of the exact name, and the name itself is underlined
  const NS = 'http://www.w3.org/2000/svg';
  function wire(svg, ends, lane) {                              // ends: [{ from, to, sure, key }] with a height each; lines to one place share one lane
    const targets = [...new Map(ends.map(e => [e.to.id, e.to])).values()].map(t => { const u = ends.filter(e => e.to.id === t.id), ys = [t.y, ...u.map(e => e.from.y)]; return { t, u, len: Math.max(...ys) - Math.min(...ys) }; }).sort((a, b) => a.len - b.len);
    svg.replaceChildren();
    const add = (n, o) => { const e = document.createElementNS(NS, n); for (const k in o) e.setAttribute(k, o[k]); return e; }, step = Math.min(8, (lane.right - lane.left) / Math.max(1, targets.length - 1));
    targets.forEach(({ t, u }, i) => {
      const x = Math.round(lane.right - i * step) + .5, tip = lane.edge - (t.gap || 0);
      for (const e of u) {
        const y1 = Math.round(e.from.y) + .5, y2 = Math.round(t.y) + .5, d = y2 > y1 ? 1 : -1, r = Math.min(6, Math.abs(y2 - y1) / 2);
        const g = add('g', { 'data-wire': e.key, class: e.sure === SURE.YES ? '' : 'guess' });
        g.append(add('path', { d: `M${lane.edge - 2} ${y1}H${x + r}Q${x} ${y1} ${x} ${y1 + d * r}V${y2 - d * r}Q${x} ${y2} ${x + r} ${y2}H${tip - 3}` }), add('circle', { cx: lane.edge - 2, cy: y1, r: 2.5 }), add('path', { class: 'tip', d: `M${tip - 7} ${y2 - 4}L${tip} ${y2}L${tip - 7} ${y2 + 4}Z` }));
        if (e.go) { const h = add('path', { class: 'hit', d: `M${x} ${y1}V${y2}`, 'data-pic': e.go }), tt = add('title', {}); tt.textContent = e.say; h.append(tt); g.append(h); }
        svg.append(g);
      }
    });
  }
  function wires() {
    const box = document.getElementById('picture'), m = document.querySelector('.map.linked'); if (!box || !now) return; const { S } = now, o = box.getBoundingClientRect(), cardOf = i => box.querySelector(`[data-card="${i}"]`), any = box.querySelector('.box'); if (!any || !S.linked.length || small()) return;
    const edge = any.getBoundingClientRect().left - o.left, mid = r => (r.top + r.bottom) / 2 - o.top;
    const ends = linksNow().map(l => {
      const a = cardOf(l.from), b = cardOf(l.to), from = a?.querySelector(`[data-row="p${l.from}.${l.use.row.i}"] [data-name="${CSS.escape(l.name)}"]`), to = l.def.row ? b?.querySelector(`[data-row="p${l.to}.${l.def.row.i}"] .made`) : b?.querySelector('h3'); if (!from || !to) return null;
      return { key: `${l.to}/${l.name}`, sure: l.sure, from: { y: mid(from.getClientRects()[0]) }, to: { id: `${l.to}/${l.def.row ? l.name : ''}`, gap: l.def.row ? 0 : 5, y: mid(to.getClientRects()[0]) }, go: `wire:${l.from}:${l.to}:${l.name}`, say: `${l.name}: from piece ${nr(l.from)} to piece ${nr(l.to)}` };
    }).filter(Boolean);
    wire(box.querySelector(':scope > .wires'), ends, { left: edge - 26, right: edge - 14, edge });
    if (!m) return; const once = new Set(), all = S.links[SHOW.AFTER].filter(l => !once.has(l.from + '-' + l.to) && once.add(l.from + '-' + l.to)), mo = m.getBoundingClientRect(), into = i => all.some(l => l.to === i), node = (i, out) => { const r = m.querySelector(`[data-node="${i}"] .y`).getBoundingClientRect(); return { id: i, x: r.left - mo.left - 4, y: r.top - mo.top + 10 + (out && into(i) ? 6 : 0) - (!out && all.some(l => l.from === i) ? 5 : 0) }; };
    const pairs = all.map(l => ({ key: `${l.to}/`, sure: l.sure, from: node(l.from, true), to: node(l.to) })); if (pairs.length) wire(m.querySelector('.wires'), pairs, { left: pairs[0].to.x - 14, right: pairs[0].to.x - 9, edge: pairs[0].to.x });
  }
  const hot = key => document.querySelectorAll('.wires').forEach(s => { let any = false; s.querySelectorAll('g').forEach(g => { const on = !!key && g.dataset.wire === key; g.classList.toggle('hot', on); any ||= on; }); s.classList.toggle('some', any); });

  // -- drawing again without moving what the reader looks at. The room at the end (.tail) exists only while the page is too short for that, and goes away with the first scrolling
  const q = k => document.querySelector(`#main [data-pic="${CSS.escape(k)}"]`), end = () => document.documentElement.scrollHeight - innerHeight, tail = () => document.querySelector('#picture .tail');
  function redraw() { const b = document.getElementById('picture'); if (!b) return; b.innerHTML = inner(); const s = document.querySelector('.maphead .seg'); if (s) s.outerHTML = String(seg().s ?? ''); wires(); spy(); told(); }
  function hold(find, top, change) {                            // find() gives the thing that has to stay where it is
    const f = document.activeElement?.dataset?.pic; change(); redraw();
    const e = find(); if (e) { const want = Math.round(scrollY + e.getBoundingClientRect().top - top); if (want > end()) tail().style.height = want - end() + 'px'; if (want !== Math.round(scrollY)) scrollTo(0, want); }
    if (f) q(f)?.focus({ preventScroll: true });
  }
  // For a change that comes from elsewhere: the first line in view keeps its place
  function stayInView(change) {
    const lim = document.querySelector('.bar.on') ? 52 : 0, all = [...document.querySelectorAll('#picture :is(.card > header, .ln)')].map(e => ({ e, r: e.getBoundingClientRect() })).filter(x => x.r.top >= lim && x.r.top < innerHeight).map(x => ({ k: x.e.dataset.row ? `[data-row="${CSS.escape(x.e.dataset.row)}"]` : `[data-card="${x.e.parentNode.dataset.card}"] > header`, top: x.r.top }));
    if (!all.length || scrollY < 8) return hold(() => null, 0, change);
    hold(() => { for (const x of all) { const e = document.querySelector('#picture ' + x.k); if (e) return { getBoundingClientRect: () => ({ top: e.getBoundingClientRect().top - x.top }) }; } return null; }, 0, change);
  }
  let reached = null;                                           // the piece that a jump went to: { i, still } where still says that the page stopped moving. It counts as the current one until the reader scrolls
  function goTo(e, y) { if (!e) return; const top = Math.max(0, Math.min(e.getBoundingClientRect().top + scrollY - y, end())); if (Math.abs(top - scrollY) < 2) { if (reached) reached.still = true; spy(); } else scrollTo({ top, behavior: calm() ? 'auto' : 'smooth' }); }
  const flash = e => { if (!e) return; e.classList.remove('flash'); void e.offsetWidth; e.classList.add('flash'); setTimeout(() => e.classList.remove('flash'), 1600); };
  const goPiece = i => { const c = document.querySelector(`#picture [data-card="${i}"]`); if (!c) return; reached = { i: String(i), still: false }; goTo(c, 60); flash(c); c.querySelector('h3').focus({ preventScroll: true }); };
  // The piece that is being read: the one at the top, or the one that a jump went to
  const here = () => { const l = [...document.querySelectorAll('#picture .card')]; return { l, at: reached ? l.findIndex(c => c.dataset.card === reached.i) : l.findLastIndex(c => c.getBoundingClientRect().top < 120) }; };
  function spy() { const b = document.querySelector('#picture > .bar'), m = document.querySelector('.maphead'), f = document.querySelector('#picture .card'); if (!b || !f) return; const on = (m?.getBoundingClientRect().bottom ?? 0) < 0 && f.getBoundingClientRect().top < 40; b.classList.toggle('on', on); b.firstElementChild.inert = !on; const { l, at } = here(), i = l[Math.max(0, at)]?.dataset.card; b.querySelectorAll('[data-tab]').forEach(t => t.dataset.tab === i ? t.setAttribute('aria-current', 'true') : t.removeAttribute('aria-current')); }

  // -- what Esc does next stands at the top of the page
  const lastOpen = () => { const { st } = now, on = k => pair === null ? !inPair(k) && q(k) : inPair(k); return st.trail.findLast(on); };
  const last = () => { const k = live() && lastOpen(), [w, ...r] = (k || '').split(':'); return k ? { t: now.st.at.get(k) || 0, words: w === 'name' ? `close ${r.join(':').split('>').at(-1)}` : w === 'whole' ? 'only the main lines' : w === 'file' ? 'close this file' : w === 'fold' ? 'fold these lines again' : { rest: 'close the changes of this file', steps: 'close the steps', step: 'close this step', users: 'close the places', who: 'close the names', support: 'close the changed files', worth: 'close the forgotten places', uses: 'only the places in this file', worthfile: 'only the places in this file' }[w] || 'close the list' } : null; };
  const close = k => { const { st } = now; st.open.delete(k); st.trail = st.trail.filter(x => x !== k); if (k.startsWith('name:')) { const sub = k.slice(5).replace(/>([^>]+)>([^>]+)$/, '|$1>$2'); for (const x of [...st.open]) if (x.includes(sub)) close(x); } };
  const open = k => { now.st.open.add(k); now.st.trail.push(k); now.st.at.set(k, Date.now()); };
  function toggle(k, el) {
    const on = now.st.open.has(k), change = () => on ? close(k) : open(k), tallWas = tall(); if (!on && k.startsWith('steps:')) askSteps(now.S.pieces[+k.slice(6)]);
    if (pair !== null) { change(); drawPair(pair); sheet.querySelector(`[data-pic="${CSS.escape(k)}"]`)?.focus({ preventScroll: true }); if (!on) reveal(k, tall() - tallWas); }
    else if (el?.isConnected && (r => r.bottom > 0 && r.top < innerHeight)(el.getBoundingClientRect())) { hold(() => q(k), el.getBoundingClientRect().top, change); if (!on) reveal(k, tall() - tallWas); }
    else { stayInView(change); const c = k.startsWith('whole:') && document.querySelector(`#picture [data-card="${k.slice(6)}"]`); if (c && c.getBoundingClientRect().bottom < 120) goTo(c, 60); }
    tell(on ? 'Closed' : 'Opened');
  }
  // What was opened comes into view. It is marked with data-of. Only the lines of a fold are not: they stand directly below their row, and the page grew by them
  const tall = () => pair !== null ? sheet.querySelector('.box').offsetHeight : document.getElementById('picture').offsetHeight - (tail()?.offsetHeight || 0);
  function reveal(k, more) {
    const root = pair !== null ? sheet : document.getElementById('picture'), a = root.querySelector(`[data-pic="${CSS.escape(k)}"]`)?.getBoundingClientRect(), b = [...root.querySelectorAll(`[data-of="${CSS.escape(k)}"]`)].at(-1)?.getBoundingClientRect(); if (!a) return;
    reached = null; bringIn(a, b || { top: a.bottom, bottom: a.bottom + more }, pair !== null ? sheet.querySelector('.heads').offsetHeight + 8 : document.querySelector('#picture > .bar') ? 56 : 8, pair !== null ? sheet : null);
  }
  /** The steps of a piece were read. With a few of them all lines are shown at once. */
  function stepsCame(p) {
    if (!live()) return; const k = 'steps:' + p.i, b = q(k), r = b?.getBoundingClientRect(), g = steps(p), few = () => { if (g.steps?.length < 5) g.steps.forEach(s => now.st.open.add(stepKey(p, s))); }; if (!now.st.open.has(k) || !b) return;
    if (r.bottom > 0 && r.top < innerHeight) { hold(() => q(k), r.top, few); reveal(k, 0); } else stayInView(few);
  }
  /** Opens the change of one file in the list of all changed files, and goes there. */
  function openFile(name) { const f = now?.S.files.find(f => f.file === name && f.what !== 'read'); if (!f) return false; const k = 'file:' + f.id; for (const x of ['support', k]) if (!now.st.open.has(x)) open(x); redraw(); const b = q(k); goTo(b, 60); b.focus({ preventScroll: true }); return true; }
  function act(el) {
    const k = el.dataset.pic, [w, ...r] = k.split(':');
    if (w === 'show') setShow(r[0], el);
    else if (w === 'pair') openPair(+r[0]);
    else if (w === 'unpair') history.back();
    else if (w === 'go') goPiece(+r[0]);
    else if (w === 'wire') { const at = (i, s) => { const c = document.querySelector(`#picture [data-card="${i}"]`); return c?.querySelector(s)?.closest('.ln') || c; }, n = CSS.escape(r.slice(2).join(':')), mid = innerHeight / 2, far = [at(r[0], `.nm.to[data-name="${n}"]`), at(r[1], `.made[data-made="${n}"]`)].sort((x, y) => Math.abs(y.getBoundingClientRect().top - mid) - Math.abs(x.getBoundingClientRect().top - mid))[0]; reached = null; goTo(far, Math.min(260, innerHeight / 3)); flash(far); }
    else toggle(k, el);
  }
  function setShow(v, el) {
    const set = () => { now.st.show = v; };
    if (el.closest('.maphead')) hold(() => document.querySelector(`.maphead [data-pic="show:${v}"]`), el.getBoundingClientRect().top, set);
    else { stayInView(set); const b = document.querySelector('#picture > .bar').getBoundingClientRect().top; if (b > 0) { const want = Math.ceil(scrollY + b); if (want > end()) tail().style.height = tail().offsetHeight + want - end() + 'px'; scrollTo(0, want); spy(); } document.querySelector(`#picture > .bar [data-pic="show:${v}"]`)?.focus({ preventScroll: true }); }
    tell({ [SHOW.BOTH]: 'What changed, old and new lines', [SHOW.BEFORE]: 'The code before', [SHOW.AFTER]: 'The code after' }[v]);
  }
  const live = () => document.getElementById('picture') && now;
  document.addEventListener('click', e => { const el = e.target.closest?.('[data-pic]'); if (!el || !live()) return; e.stopImmediatePropagation(); if (getSelection().toString() && el.matches('.nm')) return; act(el); }, true);
  // An agent that is opened from the side by side view stands beside the page. Closing it, or Back, leads to the same place in that view again
  document.addEventListener('click', e => {
    if (pair !== null && e.target.closest('#pair [data-side]')) { history.replaceState({ ...history.state, top: sheet.scrollTop }, '', location.hash); drawPair(null); setTimeout(() => history.replaceState({ fromPair: true }, '', location.hash)); }
    else if (history.state?.fromPair && e.target.closest('#side [data-shut]')) { e.stopImmediatePropagation(); history.back(); }
  }, true);
  document.addEventListener('keydown', e => {
    if (!live() || e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return; const side = sideOpen(), stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.nm')) { e.preventDefault(); act(e.target); }
    else if (e.key === 'Escape' && side && history.state?.fromPair) { stop(); history.back(); }
    else if (e.key === 'Escape' && (pair !== null || !side)) {   // one step back: first the thing that was opened last, then side by side, then the page
      const k = lastOpen(); if (k && (pair !== null || !later(now.st.at.get(k)))) { stop(); toggle(k, q(k)); } else if (pair !== null) { stop(); history.back(); }
    } else if (/^[jk1-9]$/i.test(e.key)) {
      const key = e.key.toLowerCase();
      if (document.querySelector('#reader')?.checkVisibility?.()) return;   // a file lies over the code
      const l = pair !== null ? pairable() : now.S.order, at = pair !== null ? l.indexOf(pair) : here().at, near = pair === null && !reached && at >= 0 && key === 'k' && document.querySelectorAll('#picture .card')[at].getBoundingClientRect().top < 20 ? 0 : -1;
      const to = key === 'j' ? l[at + 1] : key === 'k' ? l[at + near] : now.S.order[key - 1]; if (to === undefined || pair !== null && !l.includes(to) || pair === null && l.length < 2) return; stop(); pair !== null ? openPair(to) : goPiece(to);
    } else if (pair !== null && /^Arrow(Left|Right)$/.test(e.key)) stop();                         // the steps of the task do not change behind the view
    else if (pair !== null && e.key === 'Tab') { const f = [...sheet.querySelectorAll('button:not(:disabled), [tabindex="0"]')], a = document.activeElement; if (e.shiftKey ? a === f[0] || a === sheet : a === f.at(-1)) { stop(); (e.shiftKey ? f.at(-1) : f[0]).focus(); } }
  }, true);
  const over = e => { const el = e.target.closest?.('#picture [data-name], #picture .made, #picture .hit'); if (!live()) return; if (!el) return hot(null); const g = el.closest('g'), card0 = el.closest('.card')?.dataset.card, l = !g && linksNow().find(l => l.name === (el.dataset.name || el.dataset.made) && (String(l.from) === card0 || String(l.to) === card0)); hot(g ? g.dataset.wire : l ? `${l.to}/${l.name}` : null); };
  document.addEventListener('pointerover', over); document.addEventListener('focusin', over);
  addEventListener('scrollend', () => { if (reached) reached.still = true; });
  addEventListener('scroll', () => { if (!live()) return; if (reached?.still) reached = null; const t = tail(), extra = t?.offsetHeight; if (extra) { const free = end() - scrollY; if (free > 0) t.style.height = Math.max(0, extra - free) + 'px'; } spy(); }, { passive: true });

  let width = 0; const watch = new ResizeObserver(() => { if (!live()) return; if (innerWidth !== width) { width = innerWidth; redraw(); if (pair !== null) drawPair(pair); } else { wires(); spy(); } });
  function mount() { reached = null; const w = wanted(); if (w !== pair) { drawPair(w); if (w !== null) sheet.scrollTop = history.state.top || 0; } width = innerWidth; watch.disconnect(); const b = document.getElementById('picture'); if (b) { watch.observe(b); watch.observe(document.querySelector('.under.pic')); wires(); spy(); } told(); }
  document.fonts?.ready.then(() => live() && wires());
  // When a subagent opens beside the page, the page gets narrower. What was clicked, or else the first thing in view, keeps its place
  function anchor() {
    if (!live()) return () => {}; const f = document.activeElement, s = f?.dataset?.side && f.closest('#main') && `[data-side="${CSS.escape(f.dataset.side)}"]`, c = f?.closest?.('[data-card]')?.dataset.card, k = c != null ? `[data-card="${c}"] ${s}` : `.under ${s}`, marks = s ? [{ k, at: [...document.querySelectorAll('#main ' + k)].indexOf(f), top: f.getBoundingClientRect().top, focus: true }]
      : scrollY < 8 ? [] : [...document.querySelectorAll('#picture :is(.card > header, .ln), .people button, .map button')].map(e => ({ e, top: e.getBoundingClientRect().top })).filter(x => x.top >= 0 && x.top < innerHeight).map(x => ({ top: x.top, k: x.e.dataset.row ? `[data-row="${CSS.escape(x.e.dataset.row)}"]` : x.e.dataset.side ? `.under [data-side="${CSS.escape(x.e.dataset.side)}"]` : x.e.dataset.node ? `[data-node="${x.e.dataset.node}"]` : `[data-card="${x.e.parentNode.dataset.card}"] > header` }));
    return () => { for (const m of marks) { const e = document.querySelectorAll('#main ' + m.k)[m.at || 0]; if (!e) continue; scrollBy(0, e.getBoundingClientRect().top - m.top); if (m.focus) e.focus({ preventScroll: true }); return; } };
  }
  const leave = () => { if (pair !== null) drawPair(null); now = null; };
  return { map, picture, mount, leave, anchor, last, stepsCame, openFile, redraw: () => live() && stayInView(() => {}), count: c => read(c).pieces.length, showing: c => now?.c === c };
}
