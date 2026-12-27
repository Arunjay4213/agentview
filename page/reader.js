// The reader: whatever a text on the page names opens here, beside what the person was reading. Escape goes one step back.
import { S, h, at, long, plural, delta, read, ago, clean, sameAs, cover } from '/common.js';
import { markdown, inline } from '/md.js';
import { record, showDiff } from '/records.js';

const box = document.getElementById('reader'), trail = [];   // trail: what was opened, one after the other
let came = null, cameBack = null;                                             // the button that opened the reader gets the focus back
const maps = new Map();                                      // links that came with one opened piece of work or file. The key is the work, or work#part when they count only in that part: the same name can mean another file in another text
const base = k => String(k ?? '').split('#')[0];

export const learn = (key, links) => maps.set(key, key.includes('#') ? { ...maps.get(key), ...links } : { ...links, ...maps.get(key) });   // for a whole work the first meaning stays
const known = key => ({ ...S.P?.works.find(w => w.id === base(key))?.links, ...maps.get(base(key)), ...maps.get(key) }), target = (key, name) => maps.get(key)?.[name] || known(key)[name];

// One link. Pages and web addresses open in a tab of their own, everything else in the reader.
export function to(work, x, label, cls = '') { if (x?.none) return label;
  work = x.of || base(work);   // names in the texts about a project say which work knows them
  const c = cls ? ` class="${cls}"` : ' class="thing"';
  if (x.url) return `<a${c} href="${h(x.url)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  if (x.project) return `<a${c} href="#${h(x.project)}">${label}</a>`;
  if (x.work) return `<a${c} href="/work/${h(x.work)}">${label}</a>`;
  if (x.page) return `<a${c} href="/page?${h(new URLSearchParams({ id: work, path: x.path }))}" target="_blank" rel="noopener">${label}</a>`;
  if (x.helper) return `<a${c} href="/work/${h(work)}/${h(x.helper)}">${label}</a>`;
  return `<a role="button" href="#open"${c} data-thing="${h(JSON.stringify([work, x]))}">${label}</a>`;   // a link and not a button, so that a long name breaks with the line
}
// A text with every name in it turned into a link. The server says which names lead somewhere.
export function rich(text, work) {
  text = String(text ?? ''); const links = known(work), names = Object.keys(links).filter(n => text.includes(n)).sort((a, b) => b.length - a.length);
  if (!names.length) return h(text);
  const rx = new RegExp(names.map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), 'g'); let out = '', i = 0;
  for (const m of text.matchAll(rx)) {
    const a = text[m.index - 1] || ' ', b = text[m.index + m[0].length] || ' ', rest = text.slice(m.index + m[0].length, m.index + m[0].length + 2);
    if (a === '$' || text.slice(Math.max(0, m.index - 2), m.index) === '${') continue;   // $S/up.sh in a command: the shell puts something else there
    if (/[\w/*]/.test(a) && !/^, \d/.test(m[0]) || /\w/.test(b) || b === '.' && /[a-z]/.test(text[m.index + m[0].length + 1] || '') || /^[-+@]\w/.test(rest) && /\/.*[^/]$/.test(m[0])) continue;   // only whole names, no part of a pattern such as x-*/shot.png, and no half of a path
    out += h(text.slice(i, m.index)) + to(work, links[m[0]], h(m[0])); i = m.index + m[0].length;
  }
  return out + h(text.slice(i));
}
export const doc = (text, work, line = 0, file = false) => `<div class="doc">${markdown(text, (t, label) => label ? (target(work, t) ? to(work, target(work, t), h(label)) : h(label)) : rich(t, work), line, file)}</div>`;

const size = n => n < 1000 ? `${n} bytes` : n < 1e6 ? `${Math.round(n / 1000)} kB` : `${(n / 1e6).toFixed(1)} MB`;
const code = (text, line) => `<pre class="code">${text.split('\n').map((l, i) => `<span class="ln${line && i === line ? '" data-here="' : ''}" data-n="${i + 1}">${h(l) || ' '}</span>`).join('')}</pre>`;

const root = work => { const f = (S.P?.works.find(w => w.id === work) || S.gone.get(work))?.folder; return f ? f + '/' : '\n'; };
/** Why a file or folder that a text names does not open, and what stands below instead. */
const whyNot = (x, work) => x.up ? `It does not open here, and no kept step names it. This is the last one that names the folder ${h(x.up)}.`
  : x.lies ? `It lies at ${h(x.lies)}, ${x.lies.startsWith(root(base(work))) ? 'in the folder of this session' : 'outside the folder of this session'}. The records do not show that an agent of this session opened ${x.gone.endsWith('/') ? 'a file in it' : 'it'} with the tools for files, so its content is not shown here. A command can still have read or written ${x.gone.endsWith('/') ? 'in it' : 'it'}. This is where the records name it last.`
  : x.gone.endsWith('/') && !x.find ? 'This folder is not there any more. This is where an agent worked on a file in it last. Later records can still name it.'
  : 'It was not found in the folders of this session. It was removed or moved, or it never was on this computer. This is where the records name it last.';
// ---------- pictures that the records hold ----------
const WHEN = { BEFORE: 'Before', EARLY: 'Early', LATEST: 'Latest' };
const MOMENT = 'A picture shows one moment, not that the feature works.';
export const shotOf = x => `/shot?${new URLSearchParams({ id: x.work, agent: x.agent, n: x.n })}`;   // a step in the records and never a path
export const elsewhere = away => Object.entries(away).map(([m, n]) => `${plural(n, 'picture')} of this task ${n === 1 ? 'lies' : 'lie'} on ${m} and ${n === 1 ? 'is' : 'are'} not copied here.`).join(' ');
const shot = x => `<img src="${h(shotOf(x))}" alt="The picture that an agent opened, ${h(at(x.t))}"${x.size ? ` width="${+x.size[0]}" height="${+x.size[1]}"` : ''}><p class="fact">${to(x.work, { rec: { n: x.n, agent: x.agent } }, 'The step in which an agent opened it')}</p>`;
document.addEventListener('error', e => { if (e.target.matches?.('img[src^="/shot?"]')) e.target.replaceWith(Object.assign(document.createElement('span'), { className: 'muted', textContent: 'This picture is not in the records any more.' })); if (e.target.matches?.('img[src^="/file?"]')) e.target.replaceWith(Object.assign(document.createElement('p'), { textContent: 'This file cannot be shown as a picture. It may be damaged.' })); }, true);

const around = (l, x, here = '') => l.map(e => e.n === x.rec.n ? `<div${here} class="this">${record(e)}</div>` : record(e)).join('');
const views = {
  async path([work, x]) {
    const near = x.entry ? `entry ${x.entry}` : came?.closest('.q, [data-key], .needbox, section, .rec')?.textContent.slice(0, 1500) || '', d = await read('/read/thing', { id: work, path: x.path, near });
    const part = work + '#' + x.path; learn(part, d.links || {});
    const who = d.wrote ? `${d.by ? `Written by "${d.by}"` : 'Written by the agent'}, ${at(d.wrote.t)}${d.t > d.wrote.t + 60_000 ? `, changed again ${at(d.t)}` : ''}` : d.t ? `Last changed ${at(d.t)}` : '', edits = d.edits || [];
    const show = !edits.length ? '' : `<div class="more2"><button class="link" data-edits="${h(JSON.stringify([work, edits.slice(0, 12)]))}">What changed in it, ${plural(edits.length, 'edit')}</button><div data-slot="edits"></div></div>`;
    const pic = `/file?${new URLSearchParams({ id: work, path: x.path })}`;
    const body = { FOLDER: () => `<ul class="folder">${d.items.map(f => `<li>${to(work, f, h(f.name + (f.size === null ? '/' : '')))} <span class="fact">${f.size === null ? '' : size(f.size)}</span></li>`).join('') || (d.hidden || d.odd?.length ? '' : '<li class="muted">There is nothing in it that can be shown.</li>')}${(d.odd || []).map(n => `<li><span class="muted">${h(n)}, a name that cannot be shown or opened here</span></li>`).join('')}</ul>${d.hidden ? `<p class="muted">Not opened here, because no record of this session wrote or read ${d.hidden === 1 ? 'it' : 'them'}: ${d.left?.length ? h(d.left.join(', ')) + (d.hidden > d.left.length ? ` and ${d.hidden - d.left.length} more` : '') : `${d.hidden} other${d.hidden === 1 ? '' : 's'}`}.</p>` : ''}${d.text ? doc(d.text, part, d.line, true) : ''}`, MARKDOWN: () => d.text.trim() ? doc(d.text, part, d.line, true) : '<p class="muted">This file is empty.</p>', TEXT: () => d.text.trim() ? code(d.text, d.line) : '<p class="muted">This file is empty.</p>', PICTURE: () => `<img src="${h(pic)}" alt="${h(d.name)}">`, PDF: () => `<p><a class="btn main" href="${h(pic)}" target="_blank" rel="noopener">Open the PDF</a></p>`,
      PAGE: () => `<p><a class="btn main" href="/page?${h(new URLSearchParams({ id: work, path: x.path }))}" target="_blank" rel="noopener">Open the page</a></p>${code(d.text, 0)}` }[d.kind];
    return { version: d.t, title: d.name, facts: [who, d.size ? size(d.size) : ''], path: d.path, html: (d.others?.length ? `<p class="fact others">${x.guess ? 'Several files have this name, and this is probably the one that is meant. The others: ' : 'Other files with this name: '}${d.others.map(o => to(work, o, h(o.path.startsWith(root(work)) ? o.path.slice(o.path.lastIndexOf('/') < root(work).length ? root(work).slice(0, -1).lastIndexOf('/') + 1 : root(work).length) : o.path))).join(', ')}</p>` : '') + (body ? body() : `<p>${h(d.why)}</p>${edits.length ? '<p class="muted">The records still show what was written:</p>' : ''}`) + (d.cut ? '<p class="muted">Only the beginning is shown.</p>' : '') + show, part: d.line > 3 && ['MARKDOWN', 'TEXT'].includes(d.kind), edits: !body && edits.length ? [work, edits.slice(0, 12)] : null };
  },
  /** How the product looked: the latest picture, and the early one of the same file. */
  async look([, { look: l }]) {
    const one = x => `<h2 class="label">${WHEN[x.word]}, ${at(x.t)}</h2>${shot(x)}`;
    return { title: l.shown.length > 1 ? `How it looked ${l.shown[0].word === 'BEFORE' ? 'before' : 'early'} and latest` : 'How it looked', facts: [l.shown[0].name], html: `<p>${MOMENT}${l.changed ? ' Files of this task changed after the latest one.' : ''}</p>${[...l.shown].reverse().map(one).join('')}${Object.keys(l.away).length ? `<p class="muted">${h(elsewhere(l.away))}</p>` : ''}${l.n > l.shown.length ? `<p>${to(l.shown[0].work, { shots: { pid: l.pid, task: l.task } }, `All ${l.n} pictures that its agents opened`)}</p>` : ''}` };
  },
  async shots([, { shots: q }]) {
    const d = await read('/read/pictures', q), by = new Map(); for (const x of d.pictures) { const f = x.file.slice(0, x.file.lastIndexOf('/')); by.set(f, [...by.get(f) || [], x]); }
    return { title: `All ${plural(d.pictures.length, 'picture')} that agents of this task opened`, facts: ['The newest first'], html: `<p>${MOMENT} Many of them are checks of a detail or of something else.</p>${Object.keys(d.away).length ? `<p class="muted">${h(elsewhere(d.away))}</p>` : ''}${[...by].map(([f, l], i) => `<details${i ? '' : ' open'}><summary>${h(f.split('/').slice(-2).join('/'))} <span class="fact">${plural(l.length, 'picture')}</span></summary><ul class="shots">${l.map(x => `<li>${to(x.work, { shot: x }, `<img src="${h(shotOf(x))}" alt="" loading="lazy">${h(x.file.split('/').pop())}`)}<br><span class="fact">${at(x.t)}${d.pictures.length < 2 ? '' : x === d.pictures[0] ? ', the latest' : x === d.pictures.at(-1) ? ', the first' : ''}</span></li>`).join('')}</ul></details>`).join('')}` };
  },
  async shot([, { shot: x }]) { return { title: x.file.split('/').pop(), facts: [`An agent opened it ${at(x.t)}`], path: x.file, html: `<p>${MOMENT}</p>${shot(x)}` }; },
  /** An address that only the other computer can open. This page cannot make the connection, a terminal can. */
  async port([, x]) {
    const cmd = `ssh -N -L ${+x.port}:127.0.0.1:${+x.port} ${x.on}`;
    return { title: `A page on ${x.on}`, facts: [x.url0], html: `<p>This address works only on ${h(x.on)} itself. To see it in this browser, type this in a terminal and leave it open:</p><p><code>${h(cmd)}</code> <button class="link" data-copy="${h(cmd)}">Copy</button></p><p>Then <a class="thing" href="${h(x.url0)}" target="_blank" rel="noopener noreferrer">open ${h(x.url0)}</a>. It shows nothing when the program behind it does not run any more.</p>` };
  },
  async commit([work, x]) {
    const { commit: c, links } = await read('/read/commit', { id: work, name: x.commit }); if (!c) return views.rec([work, x]); learn(work, links); x.rec ??= (await read('/read/where', { id: work, name: x.commit })).rec;
    const { records, links: more } = await read('/read/around', { id: work, n: x.rec.n, agent: x.rec.agent || '' }), l = records.map(e => ({ ...e, work })); learn(work, more);
    return { title: c.title, facts: [c.branch ? `The newest commit of the branch ${c.branch}, ${c.id}` : `Commit ${c.id}`, at(c.t)], html: `${c.text ? doc(c.text, work) : ''}<h2 class="label">${c.n ? `Changed in ${plural(c.n, 'file')}` : 'It joins two branches and changes no file by itself'}</h2>${c.begins ? '<p>This copy of the repository begins with this commit. So git counts every file as new, and these numbers are not what the commit changed.</p>' : ''}${c.files.some(f => !f.there) ? `<p class="muted">${c.files.some(f => f.there) ? `${plural(c.files.filter(f => f.there).length, 'of them opens', 'of them open')} here and ${c.files.filter(f => f.there).length === 1 ? 'stands' : 'stand'} first. The others are` : c.files.length === 1 ? 'It does not open here: it is' : 'They do not open here: they are'} gone, or no agent of this session read or wrote ${c.files.length === 1 ? 'it' : 'them'}.</p>` : ''}<ul class="folder">${[...c.files].sort((a, b) => b.there - a.there).map(f => `<li>${f.there ? to(work, { path: f.path }, h(f.name)) : h(f.name)} <span class="fact">${f.add === null ? 'not text' : delta(f.add, f.rem)}</span></li>`).join('')}</ul>${c.n > c.files.length ? `<p class="muted">${c.n - c.files.length} more files.</p>` : ''}<h2 class="label">Where the records name it</h2><div class="recs">${around(l, x)}</div>` };
  },
  async rec([work, x]) {
    if (x.gone && (!x.find || /^[/~]/.test(x.gone))) { const d = await read('/read/thing', { id: work, path: x.gone }).catch(() => null); if (d && d.kind !== 'GONE' && d.kind !== 'AWAY') { x.path = d.path; return views.path([work, x]); } }   // it was written after this text
    if (x.find || x.gone && !x.gone.endsWith('/')) { const w = await read('/read/where', { id: work, name: x.gone || x.commit }).catch(e => { if (!x.rec && e.status !== 404) throw e; return {}; }); x.rec ??= w.rec; x.lies = w.lies; x.up = w.folder; }   // looked for only now, because it takes a moment
    if (!x.rec && x.find) return { title: x.gone || x.commit, facts: [], html: `<p>${x.gone ? 'Only the text in which you pressed it names it. No record shows that an agent of this session opened it, and Agentview shows only files that an agent read or wrote. So its content is not shown here.' : 'No record of this session names this commit, and no copy of the repository on that computer has it.'}</p>` };
    if (!x.rec) throw new Error('The computer of this session does not answer now.');
    const { records, links } = await read('/read/around', { id: work, n: x.rec.n, agent: x.rec.agent || '' }), l = records.map(e => ({ ...e, work })); learn(work, links);
    return { title: x.what === 'commit' ? 'The commit, in the records' : x.gone ? x.gone : x.copy ? `The copy on ${x.copy}` : 'In the records', facts: ['What happened just before and after'], html: `${x.web ? `<p>This is where the branch was pushed. <a class="thing" href="${h(x.web)}" target="_blank" rel="noopener noreferrer">Open it on GitHub</a>, unless it was deleted there after the merge.</p>` : ''}${x.copy ? `<p>These words mean the file on ${h(x.copy)}, not the one in this folder. No agent of this session opened that copy as a file, so it cannot be shown. This is where the records name it last.</p>` : ''}${x.gone ? `<p class="why">${whyNot(x, work)}</p>` : ''}<div class="recs">${around(l, x, ' data-here')}</div>` };
  },
};

async function show(t) {
  const [work, x] = t, view = views[['look', 'shots', 'shot', 'path', 'port', 'commit'].find(k => x[k]) || 'rec'], w = S.P.works.find(w => w.id === work) || S.gone.get(work);
  box.hidden = false; cover(); document.getElementById('fresh').hidden = true; document.body.classList.add('reading'); box.innerHTML = '<p class="muted">Opening.</p>';
  let r; try { r = await view(t); } catch (e) { r = { title: 'This could not be opened', facts: [], html: `<p>${h(e.message)}</p><p><button class="btn" data-reader="new">Try again</button></p>` }; }
  if (trail.at(-1) !== t) return;
  box.innerHTML = `<header><div><h1 class="t">${h(r.title)}</h1><div class="fact">${r.facts.filter(Boolean).map(h).join(', ')}</div>${r.path ? `<div class="fact where" title="${h(r.path)}">${h(w && w.machine !== S.P.machines[0]?.name ? w.machine + ': ' : '')}${h(r.path)}</div>` : ''}</div>
    <div class="actions">${trail.length > 1 ? '<button class="btn" data-reader="back">Back <span class="fact">Esc</span></button>' : ''}<button class="btn" data-reader="close">Close${trail.length > 1 ? '' : ' <span class="fact">Esc</span>'}</button></div>${r.part ? '<p class="fact part">Opened at the part that fits. <button class="link" data-reader="top">Go to its beginning</button></p>' : ''}</header><div class="body">${r.html}</div>`;
  box.style.setProperty('--head', box.querySelector('header').offsetHeight + 'px'); box.querySelector('[data-here]')?.scrollIntoView({ block: 'start' }); box.focus({ preventScroll: true });
  shownAs = r.version || 0;
  if (r.edits) await edits(box.querySelector('[data-slot=edits]'), r.edits);
}
async function edits(slot, [work, list]) {
  if (slot.innerHTML) { slot.innerHTML = ''; return; }
  const all = await Promise.all(list.map(e => read('/read/diff', { id: work, n: e.n, agent: e.agent }).then(d => `<div class="rec"><span class="fact">${at(e.t)}, ${delta(e.add, e.rem)}</span>${showDiff(d)}</div>`, () => '')));
  slot.innerHTML = all.join('') || '<p class="muted">The changes are not in the records any more.</p>';
}
export const openThing = (t, from) => { if (trail.length) trail.at(-1).top = box.scrollTop; else { came = from; cameBack = sameAs(from); } trail.push(t); return show(t); };
export const reading = () => trail.length > 0;
export function closeReader() { trail.length = 0; box.hidden = true; box.innerHTML = ''; cover(); document.body.classList.remove('reading'); cameBack?.()?.focus({ preventScroll: true }); came = cameBack = null; }
async function back() { trail.pop(); const t = trail.at(-1); if (!t) return closeReader(); await show(t); if (trail.at(-1) === t) box.scrollTop = t.top; }   // where the person was reading

document.addEventListener('click', e => {
  const b = e.target.closest('[data-thing], [data-reader], [data-edits]'); if (!b) return; e.preventDefault();
  if (b.dataset.thing) openThing(JSON.parse(b.dataset.thing), b);
  else if (b.dataset.edits) edits(box.querySelector('[data-slot=edits]'), JSON.parse(b.dataset.edits));
  else if (b.dataset.reader === 'new') show(trail.at(-1));
  else if (b.dataset.reader === 'top') { box.scrollTop = 0; b.closest('.part').remove(); }
  else b.dataset.reader === 'back' ? back() : closeReader();
});
document.addEventListener('keydown', e => { if (e.key === ' ' && e.target.dataset?.thing) { e.preventDefault(); e.target.click(); } if (e.key === 'Escape' && trail.length) { e.preventDefault(); back(); } }, true);

let shownAs = 0, looked = 0;   // the file as it was when it was opened
document.addEventListener('news', async () => {
  const t = trail.at(-1); if (!t?.[1].path || !shownAs || Date.now() - looked < 5000 || box.querySelector('[data-reader=new]')) return; looked = Date.now();
  const d = await read('/read/thing', { id: t[0], path: t[1].path, near: '' }).catch(() => null); if (!d || trail.at(-1) !== t || d.t === shownAs) return;
  box.querySelector('header')?.insertAdjacentHTML('afterend', `<p class="stale">${d.t ? 'This file has changed since you opened it.' : 'This file is not there any more. You see it as it was.'} ${d.t ? '<button class="link" data-reader="new">Show it as it is now</button>' : ''}</p>`); if (!d.t) shownAs = 0;
});
