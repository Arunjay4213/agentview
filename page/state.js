// Where the owner is, what is known about it, and what follows from the records. No drawing here.
import { S, read, now, at, Kept } from '/common.js';
import { ask, WAITS } from '/draw.js';
import { answeredHere, onItsWay, saidHere } from '/send.js';

// ---------- the address: #project/task/step~what-is-open-beside-it ----------
// Three pages of a project stand where the name of a task can stand. Behind `talk` comes the session whose conversation it is: #project/talk/session
export const PARTS = ['talk', 'team', 'code'];
export const parse = () => { const [a, b = ''] = decodeURIComponent(location.hash.slice(1)).split('~'), [pid, tid, step] = a.split('/'); return { pid: pid || null, tid: tid || null, step: tid === 'talk' ? step || null : step === 'code' ? 'code' : /^\d+$/.test(step || '') ? +step : null, side: b || null }; };
export const here = { ...parse() };
export const to = (o = {}) => { const r = { ...here, ...o }; if ('tid' in o && !('step' in o) && (o.tid === 'talk') !== (here.tid === 'talk')) r.step = null; let s = '#' + (r.pid || ''); if (r.pid && r.tid) s += '/' + r.tid; if (r.pid && r.tid && !['team', 'code'].includes(r.tid) && r.step != null) s += '/' + r.step; return s + (r.side ? '~' + r.side : ''); };

// ---------- what the owner did on this page ----------
export const page = {
  live: null,            // the newest picture. S.P is the one on the screen
  past: null,            // {times, i} while an earlier picture is shown
  open: new Set(),       // what the owner unfolded with a button
  since: new Map(),      // when that was, so that Escape closes what was opened last
  done: new Set(), let: new Set(),       // rows that the owner just closed. They keep their place until the pointer leaves
  tall: new Map(),       // the height of a card before it was settled, so that nothing below it moves
  whole: new Set(),      // cards that stand whole on this page. They stay there when the notes find the task that they belong to
  touched: new Kept('touched'),   // need id -> {x, pid, task, closed: by the owner, and it leaves when the pointer does}: cards that the owner touched stay until the owner closes them. After a reload only those with words that were not sent, see send.js
  tiles: new Set(),      // projects that had a tile since the owner came to the first page. A tile does not vanish by itself
  lost: new Map(),       // need id -> when this page saw that it is not open any more
  order: [],             // the projects on the first page. They keep their places while the window is open, see comeHome() in pages.js
  hot: new Set(),        // those of them that needed the owner when they came there last
  big: null,             // with three of them: {pids, pid} of the one that has the tall place
  talk: new Kept('talk'),   // project/task -> the session that the message box at the bottom writes to
  find: '',              // the word in the search field of the team
};

// ---------- projects and works ----------
export const workOf = id => S.P.works.find(w => w.id === id) || S.gone.get(id) || page.live?.works.find(w => w.id === id);
export const isFull = p => !!p?.tasks;
export const newest = () => page.past || !page.live ? S.P : page.live;   // the headline counts here, also while the page still shows an older picture
export const tiles = (d = S.P) => { for (const p of d.projects || []) if (p.open && isFull(p)) page.tiles.add(p.pid); return (d.projects || []).filter(p => isFull(p) && !p.put && (p.open || page.tiles.has(p.pid) && !page.past)); };
const again = new Map();   // how often something was asked for again, because its records were still being read
export const turn = key => again.get(key) || 0;
export const askLater = key => setTimeout(() => { again.set(key, turn(key) + 1); document.dispatchEvent(new Event('again')); }, 2000);
export function projectAt(pid) {   // {p, bad, away}: p is null while it is read for the first time. away: the computers that have it and do not answer
  const x = (S.P.projects || []).find(p => p.pid === pid);
  if (isFull(x) && x.open || page.past) return { p: isFull(x) ? x : null, bad: x && !isFull(x) ? 'The page did not keep this project at that time.' : null };
  const g = ask('p:' + pid, `${Math.floor(now() / 90e3)}:${x?.last}:${turn(pid)}:${S.P.machines?.map(m => m.reach)}`, () => read('/read/project', { pid }).then(d => { for (const w of d.shown || []) S.gone.set(w.id, w); if (d.state === 'READING' || d.reading) askLater(pid); return d; }));   // asked again while it is open, so that its tasks stay fresh
  return { p: isFull(x) ? x : isFull(g.d) ? g.d : null, bad: g.bad, away: g.d?.state === 'AWAY' ? g.d.away : null };
}
export const pidOf = work => (S.P.projects || []).find(p => p.works.includes(work))?.pid;

// ---------- needs ----------
const settledAs = x => {   // what the records say. A press on this page is known sooner than the records show it
  const k = [...(page.live?.settled || []), ...(S.P.settled || [])].find(y => y.id === x.id)?.settled; if (!page.lost.has(x.id)) page.lost.set(x.id, now());
  if (onItsWay(x.id)) return { t: page.lost.get(x.id), how: 'Your answer is on its way.' };
  return k && (k.here || !answeredHere(x.id)) ? k : { t: page.lost.get(x.id), how: answeredHere(x.id) ? saidHere(x.id) : 'It is not open any more.' };
};
/** What the newest picture knows of a need: OPEN, AWAY (its computer does not answer, so nobody knows whether it is still open) or GONE. */
export function standsAs(x) {
  const d = page.live, w = d?.works.find(w => w.id === x.work), name = (w || workOf(x.work))?.machine; if (!d || w?.reach === 'HERE' && listed(x, d)) return 'OPEN';
  if (answeredHere(x.id) || (d.settled || []).some(y => y.id === x.id)) return 'GONE';
  return w && w.reach !== 'HERE' || (d.waited || []).some(y => y.id === x.id) || d.machines?.some(m => m.name === name && m.reach !== 'HERE') ? 'AWAY' : listed(x, d) ? 'OPEN' : 'GONE';
}
/** Why the computer of this session cannot be asked now, by the newest picture. One that answers can still be starting with some of its sessions. */
const silence = w => { const d = page.live, r = d.works.find(x => x.id === w?.id)?.reach || 'HERE', reach = r === 'HERE' ? d.machines?.find(m => m.name === w?.machine)?.reach : r; return `${w?.machine || 'Its computer'} ${WAITS[reach] || 'does not answer now'}`; };
const listed = (x, d) => { const w = d.works.find(w => w.id === x.work); return !!w && [...w.needs, ...w.ready].some(y => y.id === x.id); };
// The whole card for a need of a project. `settled` is set when it was closed meanwhile and only stays because the page holds still or the owner has it open, `away` says why its computer cannot be asked now.
export function cardOf(n) {
  const w = workOf(n.work), in_ = w => w && [...w.needs, ...w.ready].find(x => x.id === n.id), x = in_(w) || in_(page.live?.works.find(w => w.id === n.work)); if (!x) return null;
  if (page.past) return x; const st = standsAs(x); if (st === 'AWAY') return { ...x, away: silence(w) };
  const old = st === 'GONE' && page.live !== S.P && S.P.works.includes(w) && (!page.done.has(x.id) || page.let.has(x.id));   // one that was closed by hand stays closed, also while the page holds an older picture
  return old ? { ...x, settled: settledAs(x) } : x;
}
export const needsOf = (p, put = false) => p.needs.filter(n => put || !n.put).map(n => ({ n, x: cardOf(n) })).filter(c => c.x);
export const keptOf = (p, tid) => [...page.touched.values()].filter(k => k.pid === p.pid && (tid === undefined || (p.moved?.[k.task] || k.task) === tid) && !p.needs.some(n => n.id === k.x.id)).map(k => ({ n: { id: k.x.id, work: k.x.work, task: k.task, title: k.x.title, since: k.x.since, urgent: false, ready: k.x.kind === 'READY' }, x: page.done.has(k.x.id) && !page.let.has(k.x.id) ? k.x : { OPEN: () => k.x, AWAY: () => ({ ...k.x, away: silence(workOf(k.x.work)) }), GONE: () => ({ ...k.x, settled: settledAs(k.x) }) }[standsAs(k.x)]() }));   // one that was closed by hand keeps its Undo, also when a newer picture came. OPEN: its computer answers again, and the page still holds the picture from before
export const openNeeds = p => needsOf(p).filter(c => !c.x.settled && !c.n.ready && !page.done.has(c.n.id));
export const results = p => needsOf(p).filter(c => !c.x.settled && c.n.ready && !page.done.has(c.n.id));
/** Questions that the owner put away: of one task, or with null all of the project, without those of the tasks marked as done. They count nowhere and are never lost. */
export const putOf = (p, tid) => needsOf(p, true).filter(c => c.n.put && !c.n.ready && !c.x.settled && (tid ? c.n.task === tid : !p.tasks.some(t => t.id === c.n.task && t.closed)));
/** The question that a session waits with. One that was put away counts here only when the session cannot go on without it. */
export const askedBy = (p, work) => { const cs = needsOf(p, true).filter(c => c.n.work === work && !c.n.ready && !c.x.settled && !page.done.has(c.n.id)); return cs.find(c => !c.n.put) || cs.find(c => c.x.blocks); };
export const wants = x => x.kind === 'DO' ? 'you' : x.tool || x.permission || x.kind === 'ALLOW' ? 'a permission' : 'an answer';
/** What the session of a task that was marked as done still does. Empty when it rests or goes on with another task. */
export function stillOf(p, t) {
  if (!t.closed) return ''; const c = putOf(p, t.id).find(c => c.x.blocks); if (c) return `Its session still waits for ${wants(c.x)}.`;
  return { SESSION: 'Its session still works.', SUBAGENTS: 'Its subagents still work.', COMMANDS: 'Its commands still run.', NOTHING: '' }[atWork(p, t.works.filter(k => !p.tasks.some(o => o.state !== 'DONE' && o.works.includes(k))))];
}
/** What of these sessions goes on now: SESSION, SUBAGENTS or COMMANDS (then the session itself rests and waits for them), or NOTHING. */
export function atWork(p, works) {
  const ls = works.filter(k => p.leads[k]?.alive), waits = ls.filter(k => p.leads[k].state === 'WAIT'); if (ls.some(k => p.leads[k].state === 'NOW')) return 'SESSION';
  return !waits.length ? 'NOTHING' : Object.values(p.agents).some(a => waits.includes(a.lead) && a.st === 'NOW') ? 'SUBAGENTS' : 'COMMANDS';
}
/** Only a project in which nothing works and nothing waits can be put away from the first page. */
export const canPut = p => p.open && !page.past && ['REST', 'HALTED', 'PUT'].includes(stateOf(p)) && !openNeeds(p).length && !results(p).length;
export const isOpenNow = x => !!page.live && standsAs(x) !== 'GONE';   // while nobody knows, it is not called closed

// ---------- tasks, steps, agents ----------
const RANK = { NEEDS: 0, ASKS: 0, STILL: 1, LIMIT: 1, WORKING: 2, WAITING: 3, AWAY: 4, HALTED: 5, PAUSED: 5, DONE: 6 };
export const currentStep = t => { const i = t.steps.findIndex(s => ['NEEDS', 'STILL', 'LIMIT', 'AWAY', 'NOW', 'WAIT'].includes(s.st)); if (i >= 0) return i; const k = t.steps.findIndex(s => s.st === 'NEXT'); return k > 0 ? k - 1 : k === 0 ? 0 : t.steps.length - 1; };
// The order comes from the picture alone. A question that is settled while the picture is held must not move its row.
export const tasksOf = p => { const hot = t => p.needs.some(n => n.urgent && !n.put && n.task === t.id); return p.tasks.filter(t => !t.old).map((t, i) => [t, i]).sort((a, b) => hot(b[0]) - hot(a[0]) || RANK[a[0].state] - RANK[b[0].state] || a[1] - b[1]).map(x => x[0]); };
export function stateOf(p) {
  if (!p.open) return p.running ? 'STILL_RUNNING' : 'CLOSED';
  if (openNeeds(p).some(c => c.n.urgent)) return 'NEEDS';
  const ts = p.tasks.filter(t => !t.old).map(t => t.state), ls = Object.values(p.leads).filter(l => l.alive).map(l => l.state);
  if (ls.includes('NOW') || ts.includes('WORKING')) return 'WORKING';
  if (ls.includes('LIMIT')) return 'LIMIT';
  const qs = openNeeds(p); if (ls.includes('HALTED') && (qs.length ? qs.every(c => p.leads[c.n.work]?.state === 'HALTED') : !ls.some(l => ['REST', 'WAIT', 'STILL', 'NEEDS'].includes(l)))) return 'HALTED';   // also when the stopped session has a question: that has a row of its own
  if (!ls.includes('STILL') && qs.length) return 'ASKS';   // it can wait, but it is a question and not a pause
  if (ls.includes('WAIT') || ts.includes('WAITING')) return 'WAITING';
  if (ts.includes('AWAY')) return 'AWAY';
  if (ls.includes('NEEDS') && needsOf(p, true).some(c => c.n.put && c.x.blocks && !c.x.settled)) return 'PUT';   // it cannot go on, and the owner put its question away
  return ls.includes('STILL') ? 'STILL' : 'REST';
}
const isNew = s => { const t = s.end || s.seen; return ['DONE', 'LOST'].includes(s.st) && t && t > S.P.looked && t <= now() + 6e4; };   // seen: when the notes first had it as finished. It counts as new, but it is no time of its end
export const newStep = isNew;
/** From when on something is new here: only "Empty this list" moves that time, and no look at the page does. */
export const fromWhen = (end = ',') => `${at(S.P.looked)}${S.P.emptied === undefined ? '' : S.P.emptied ? ', when you last emptied this list' : ', where this list begins until you empty it'}${end}`;
export const newsOf = ps => ps.flatMap(p => p.tasks.flatMap(t => t.steps.map((s, i) => ({ p, t, s, i })).filter(x => isNew(x.s))));
export const leadsOfTask = (p, t) => { const c = {}; t.agents.forEach(i => { const l = p.agents[i]?.lead; if (l) c[l] = (c[l] || 0) + 1; }); const alive = t.works.filter(w => p.leads[w]?.alive); return Object.keys(c).sort((a, b) => c[b] - c[a]).concat(t.works).filter((x, i, l) => p.leads[x] && l.indexOf(x) === i).sort((a, b) => alive.includes(b) - alive.includes(a)); };
