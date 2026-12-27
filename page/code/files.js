// All changed files of a project, task by task: one closed line at the end of its page "Code". They are read only when the owner opens it, because a large project takes seconds.
// A press on a file opens its change on the page of its task. view.js does that, see `wanted`.
import { h, S, read, plural, bringIn } from '/common.js';
import { html, raw, ask, sorry, offWords } from '/draw.js';
import { here, to, page, turn, askLater } from '/state.js';
import { to as thing } from '/reader.js';

const FIRST = 20, key = pid => 'list:files:' + pid;
let coming = false;   // the owner opened the list, or came back to it, and it is not in view yet
let left = null;      // the link in the list through which the owner went on. Whoever comes back finds the same place again
export const wanted = { file: null };   // {task: 'project/task', name}: the file whose change the owner wants to see
const row = (name, f) => html`<li>${name}<span class="fact">${f.new ? 'new, ' : f.gone ? 'removed, ' : ''}+${f.add} -${f.rem}</span></li>`;
function group(p, t, fs) {
  const k = `list:all:${p.pid}/${t.id}`, some = page.open.has(k) ? fs : fs.slice(0, FIRST), url = to({ tid: t.id, step: 'code', side: null });
  return html`<h3><a href="${url}">${t.title}</a> <span class="fact">${plural(fs.length, 'file')}</span></h3><ul class="files">${some.map(f => row(html`<a href="${url}" data-file="${f.name}" data-of="${p.pid}/${t.id}">${f.name}</a>`, f))}</ul>${fs.length > some.length && html`<button class="link muted" data-open="${k}">${fs.length - some.length} more</button>`}`;
}
function body(p, g) {
  const d = g.d; if (!d || g.busy && Object.keys(d.tasks).some(i => !p.tasks.find(t => t.id === i))) return g.bad ? sorry(g.bad) : html`<p class="muted">Reading the changed files. In a large project this can take a minute.</p>`;
  const ts = p.tasks.map(t => [t, d.tasks[t.id] || []]).filter(x => x[1].length).sort((a, b) => b[0].last - a[0].last);
  return html`${ts.map(([t, fs]) => group(p, t, fs))}${d.files.length > 0 && html`<h3>Changed, but not for one of these tasks <span class="fact">${plural(d.files.length, 'file')}</span></h3><ul class="files">${d.files.map(f => html`<li>${raw(thing(f.work, { path: f.path }, h(f.name)))}${f.machine && html`<span class="fact">on ${f.machine}</span>`}</li>`)}</ul>`}
    ${!Object.values(d.tasks).flat().length && !d.files.length && !d.reading.length && html`<p class="muted">The records show no changed file in this project.</p>`}${d.reading.length > 0 && html`<p class="muted">The files on ${d.reading.join(', ')} are still being read.</p>`}${d.away.length > 0 && html`<p class="muted">${offWords(d.away)} Its changed files are missing here.</p>`}`;
}
export function changedFiles(p) {
  if (page.past || !p.noted) return ''; const k = key(p.pid), on = page.open.has(k), id = 'changed:' + p.pid;
  const g = on ? ask(id, `${Math.floor(p.last / 300e3)}:${turn(id)}:${p.tasks.map(t => t.id)}:${S.P.machines?.map(m => m.reach)}`, () => read('/read/changed', { pid: p.pid }).then(d => { if (d.reading.length) askLater(id); return d; })) : {}, n = g.d && new Set([...Object.values(g.d.tasks).flat(), ...g.d.files].map(f => `${f.machine || ''}:${f.path}`)).size;
  if (coming && (g.d || g.bad)) { coming = false; setTimeout(show); }
  return html`<section class="sect allfiles" data-key="allfiles"><button class="unfold" data-${on ? 'close' : 'open'}="${k}" aria-expanded="${String(on)}">${raw('<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2.5L7.5 6 4 9.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>')}<span>${n ? `All ${plural(n, 'changed file')}` : 'All changed files'}</span></button>${on && html`<div>${body(p, g)}</div>`}</section>`;
}
function show() {
  const l = left && [...document.querySelectorAll('.allfiles a[data-file]')].find(a => a.dataset.of === left.task && a.dataset.file === left.name); left = null; if (l) { l.scrollIntoView({ block: 'center' }); return l.focus({ preventScroll: true }); }
  const e = document.querySelector('.allfiles'), b = e?.querySelector('.unfold'); if (b) bringIn(b.getBoundingClientRect(), e.getBoundingClientRect());
}
addEventListener('popstate', () => { coming = !!left; });
document.addEventListener('click', e => {   // before app.js goes to the other page
  const a = e.target.closest?.('a[data-file], a[data-loose], [data-open^="list:files:"]'); if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  if (a.dataset.file) left = wanted.file = { task: a.dataset.of, name: a.dataset.file };
  else { coming = true; left = null; if ('loose' in a.dataset) { page.open.add(key(here.pid)); page.since.set(key(here.pid), Date.now()); } else setTimeout(show); }
}, true);
