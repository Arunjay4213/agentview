// Answers and messages to a running session. Nothing goes out without a press on Send, Allow or Deny.
// A sending is DELIVERED only when the records of that session show it. The server decides that, not this page.
import { plural, S, h, act, toast, at, clean, now, read, place, Kept } from '/common.js';
import { to } from '/reader.js';
import { to as url, page } from '/state.js';
import { openWindow, windowBox, winKey } from '/window.js';

const picks = new Kept('picks', l => l.map(a => ({ ...a, options: new Set(a.of ? a.options : []) })));   // need id -> one for each question: {question, of: all that it offered, options: Set of what the owner chose, all in words, text, kept: own words that are not sent now, changed: {chosen} since the question changed under a choice, until the next choice}
const sent = new Kept('sent');    // need id, 'msg:<work>', or 'late:<id>' for a message that another one has followed before it was known whether it arrived -> the last sending: {id, state, why, carry, mine: {text, t, to} or {said}, ...}
const looks = new Map();   // need id -> what the window shows, when the records do not hold the question. state NO_ANSWER: nobody could look, and `why` says so. ASKED_AGAIN: the same, and the next look is on its way
const noAnswer = (id, why) => { looks.set(id, { kind: null, state: 'NO_ANSWER', why, next: Date.now() + 5000 }); setTimeout(again, 5100); };   // the card looks again when it is drawn after that
const drafts = new Kept('drafts');   // work id -> what is typed and not sent
const refused = new Set();
const again = () => document.dispatchEvent(new Event('again'));
const needs = new Map();   // need id -> [need, work], for the presses

// Two ways to reach a session. DIRECT: it runs in tmux and gets the text as if typed. CARRY: it is closed or open in an ordinary
// window, so the same conversation is opened again in tmux and gets the text there.
export const mode = w => w.send?.way === 'TMUX' ? 'DIRECT' : w.send?.carry_on?.can ? 'CARRY' : 'NONE';
const alive = w => !['ENDED', 'DIED', 'MACHINE_UNREACHABLE'].includes(w.decision.state) && !!w.pid;
const armed = new Map(), sure = { has: k => armed.get(k)?.href === location.href, add: k => armed.set(k, { href: location.href, t: Date.now() }), delete: k => armed.delete(k) };    // presses that need a second press, on the same page
/** The first press shows what will happen. The next one counts only when there was time to read that, so a double click is one press. */
const twice = k => { if (!sure.has(k)) { sure.add(k); again(); return false; } return Date.now() - armed.get(k).t > 700; };
export const disarm = () => armed.clear();   // the owner left that page: a press there is a first press again
export const openLine = o => o ? `<p class="fact">To see it in a terminal${o.where ? ` on ${h(o.where)}` : ''}: <code>${h(o.command)}</code> <button class="link" data-copy="${h(o.command)}">Copy</button></p>` : '';
/** What a press does with a session that this page cannot type into. */
const carryNote = (w, press = 'Send') => `<p class="muted small">${h(alive(w) ? `This session is open in a terminal window. ${press} closes it there and goes on with the same conversation in tmux.${w.send.carry_on.running ? ` It also stops ${w.send.carry_on.running}.` : ''} Text that you typed there and did not send is lost.` : `This session is closed. ${press} opens the same conversation again.`)}</p>`;
const goText = (key, w, plain) => mode(w) === 'CARRY' && sure.has(key) ? `Stop ${w.send.carry_on.running} and send` : plain;
const there = (w, words) => w.reach && w.reach !== 'HERE' ? '' : ` ${words} ${place(w)}.`;   // nobody can go to a computer that is off

const MOST = 50_000, SIGN = /^[^\p{L}\p{N}]/u, LEAVES = ['exit', 'quit', 'logout', 'bye'];   // the rules of deliver.py: clean() and _send_message()
const tooLong = text => { const n = [...(text || '').trim()].length; return n > MOST ? `This text has ${n.toLocaleString('en-US')} characters. One message holds ${MOST.toLocaleString('en-US')}.` : ''; };
/** Is this text a command of Claude Code ("/model") or one for its shell ("! git status")? The same rule stands in deliver.py. Only what is typed in a message box can be one. */
const isCommand = text => /^\/[A-Za-z][\w:.-]*(\s|$)/.test(text) || /^!\s*\S/.test(text), runs = (w, text) => isCommand(text) && mode(w) === 'DIRECT' && w.send.kinds.includes('COMMAND');
const aheadOf = w => { const t = drafts.get(w.id)?.trim() || ''; return tooLong(t) || mode(w) !== 'DIRECT' ? ahead(t) : runs(w, t) ? `<p class="muted small stays" role="status">${t[0] === '!' ? 'Runs in the shell of this session, and Claude reads what it prints.' : 'Runs as a command of Claude Code.'}</p>` : t === '/' ? `<p class="muted small stays" role="status">Write the command, such as /model or /compact. To see all of them, type / in its window.</p>` : ahead(t); };
/** What becomes of a text when it is sent, said while it is typed. */
export const ahead = text => { const t = (text || '').trim(), long = tooLong(t); return long ? `<p class="bad small" role="status">${long}</p>` : t && (SIGN.test(t) || LEAVES.includes(t.toLowerCase())) ? '<p class="muted small" role="status">It arrives as a sentence, with "Message: " in front.</p>' : ''; };
const keptWords = (text, words) => `<p class="muted small keptwords">${words}: "${h(text.length > 160 ? text.slice(0, 159) + '…' : text)}" <button class="link" data-copy="${h(text)}">Copy</button>`;

// SENDING, NO_ANSWER (Agentview is silent, so nobody knows), UNKNOWN (sent and not proved yet), ASKS_FIRST, and the ends DELIVERED, REFUSED, FAILED
const pending = s => ['SENDING', 'NO_ANSWER', 'ASKS_FIRST'].includes(s?.state);   // ASKS_FIRST: the text goes out when the question in the window is answered
const BACK = ['REFUSED', 'FAILED'];   // the text did not go out, so it stands in its box again
const stateLine = s => !s ? '' : s.key?.startsWith('stop:') && ['SENDING', 'DELIVERED'].includes(s.state) ? `<p class="fact ${s.state === 'DELIVERED' ? 'good' : ''}" role="status">${h(s.state === 'SENDING' ? 'Stopping.' : s.why || 'It stopped.')}</p>` : s.state === 'SENDING' ? `<p class="fact" role="status">${s.carry ? 'Opening the conversation again in tmux. This takes a few seconds.' : 'Sending.'}${s.more ? ' The message before is still on its way. Your new text goes out right after it.' : ''}</p>`
  : s.state === 'DELIVERED' ? `<p class="fact good" role="status">Delivered. ${h(s.why || (s.carry ? 'It goes on in tmux.' : ''))}</p>${openLine(s.open)}`
  : `<p class="fact bad" role="status">${{ REFUSED: 'Nothing was sent. ', FAILED: 'It did not get through. ', UNKNOWN: 'Not sure. ', NO_ANSWER: 'Agentview does not answer, so it is not known whether this arrived. The page keeps asking.', ASKS_FIRST: 'It is open, but asks something first. ' }[s.state] || ''}${h(s.why || '')}</p>${s.held ? `<blockquote class="held">${h(s.held.text)}</blockquote><div class="actions"><button class="btn" data-replace="${h(s.key)}">Remove that text and send mine</button></div>` : ''}${s.state === 'ASKS_FIRST' ? String(windowBox('s:' + s.id, { start: s.id, machine: s.machine }, true)) : openLine(s.open)}`;

// The window can show a request a moment before the records hold it. Until then only the visible part of its text is known.
function lookAgain(id, work, n) {
  if (!looks.get(id) || looks.get(id).call || n > 12) return;
  read('/read/on-screen', { id: work }).then(d => { if (d.kind === 'PERMISSION' && (d.call || d.mark !== looks.get(id)?.mark)) { looks.set(id, d); again(); } if (!d.call) setTimeout(lookAgain, 2500, id, work, n + 1); }, () => {});
}
const asks = text => { const m = (text || '').match(/^\s*Do you want to (.*)\?\s*$/m); return m && m[1] !== 'proceed' ? `May it ${m[1]}?` : null; };   // the question in the words of the window, "May it create two.txt?"
export function known(x, w) {   // the questions with their exact words, from the records or from the window
  const must = refused.has(x.id);   // the window asked for something else than the records say: from now on the window counts
  if (x.settled || x.away || w.send?.way !== 'TMUX' || !x.blocks || !(must || w.send.look && !x.questions?.length)) return x;
  const l = looks.get(x.id);
  const reading = { ...x, permission: false, reading: true };   // no button before it is known what the button allows
  if (!l || l.state === 'NO_ANSWER' && Date.now() >= l.next) { looks.set(x.id, l ? { ...l, state: 'ASKED_AGAIN' } : { wait: true }); read('/read/on-screen', { id: w.id }).then(d => { if (d.state === 'NO_ANSWER') return noAnswer(x.id, d.why); looks.set(x.id, d); if (d.kind === 'PERMISSION' && !d.call) setTimeout(lookAgain, 2500, x.id, w.id, 0); }, e => noAnswer(x.id, e.message)).then(again); if (!l) return reading; }
  if (l.wait) return reading;
  if (l.kind === 'PLAN') return { ...x, plan: true, tool: 'ExitPlanMode', mark: l.mark, choices: l.choices, asked: x.asked || l.text, left: x.asked ? x.left : l.whole ? 0 : null };
  return l.kind === 'PERMISSION' && l.call ? { ...x, permission: true, tool: 'window', n: l.call.n, agent: l.call.agent, title: l.call.n === x.n ? x.title : asks(l.text) || `May it do this: ${l.call.title}?`, asked: l.call.whole.text, left: l.call.whole.left } : l.kind === 'PERMISSION' ? { ...x, permission: true, mark: l.mark, title: asks(l.text) || 'May it do this?', tool: 'window', asked: l.text, left: l.whole ? 0 : null } : l.kind ? { ...x, questions: l.questions, mark: l.mark, title: x.raw ? l.questions[0].question : x.title, options: l.questions[0].options.map(o => ({ label: o.label, leads_to: o.description || '' })) } : { ...x, unread: l.why };
}
/** What the owner chose and wrote for the questions `qs` of a card. It belongs to the words of a question and of its options, not to their places. When these change, the choice is taken back, and own words for a question that is gone are only kept. */
function pick(x, qs) {
  const had = picks.get(x.id) || [], left = [...had], alike = (a, b) => a.length === b.length && a.every(o => b.includes(o));
  const p = qs.map(q => {
    const question = q.question || x.title, of = q.options.map(o => o.label), k = left.findIndex(a => (a.question ?? question) === question); if (k < 0) return { question, of, options: new Set(), text: x.error ? 'go on' : '' };
    const [a] = left.splice(k, 1); return a.of && alike(a.of, of) ? a : { ...a, question, of, options: new Set(), changed: a.options.size ? { chosen: [...a.options].join(', ') } : a.changed };
  });
  if (!p.length || !left.length && p.every((a, i) => a === had[i])) return p;
  for (const a of left) {
    const to = p.find(b => !had.includes(b)) || p[0], text = x.error && a.text === 'go on' ? '' : a.text.trim(), both = (...l) => l.filter(Boolean).join(', ');
    if (a.options.size || text || a.changed) to.changed = { chosen: both(to.changed?.chosen, a.changed?.chosen, ...a.options) }; to.kept = both(to.kept, a.kept, text);
  }
  picks.set(x.id, p); return p;
}
const chosen = (q, a) => [...new Set(q.options.map(o => o.label))].filter(l => a?.options.has(l));
const takenBack = p => { const l = p.filter(a => a.changed), was = l.map(a => a.changed.chosen).filter(Boolean).join(', '); return !l.length ? '' : `<p class="fact bad says" role="status">What it asks has changed. ${was ? `Your choice "${h(was)}" was taken back. Choose again.` : 'Read it again.'}</p>`; };
const anew = p => { for (const a of p) delete a.changed; };   // the owner chose or wrote again
/** Remembers the cards as they stand on the screen, before another picture is only tried. The function that it returns brings that back. */
export function holdCards() {
  const n = [...needs], p = [...picks].map(([k, l]) => [k, l.map(a => ({ ...a, options: new Set(a.options) }))]);
  return () => { needs.clear(); for (const [k, v] of n) needs.set(k, v); picks.clear(); for (const [k, v] of p) picks.set(k, v); };
}

// Nobody knows for certain which session asks this. It stands above every place where an answer is given: where the answer goes, and who else perhaps asks it, with a link to that question. `what`: the question, where the sentence does not stand on its card.
const goesTo = (x, says = 'This answer', what = 'this') => !x?.doubt ? '' : `<p>${says} goes to <b>${h(x.doubt.here)}</b>. ${[['is', 'asks', x.doubt.of.filter(o => o.asks)], ['was', 'asked', x.doubt.of.filter(o => !o.asks)]].filter(l => l[2].length).map(([is, asks, of]) => `Perhaps it ${is} ${of.map(o => {
  const p = (S.P.projects || []).find(p => p.works.includes(o.work)), n = p?.needs?.find(n => n.work === o.work && !n.ready && !n.put);
  return n && o.asks ? `<a data-toneed="${h(n.id)}" href="${h(url({ pid: p.pid, tid: n.task || null, step: null, side: null }))}">${h(o.name)}</a>` : `<button class="link" data-side="lead:${h(o.work)}">${h(o.name)}</button>`; }).join(' or ')} that ${asks} ${h(what)}.`).join(' ')}</p>`;
const inBox = w => { const x = w.needs?.find(x => x.doubt && !x.put); return goesTo(x, 'An answer that you write here', x && `"${x.title}"`); };
// ---------- what only its window offers: to accept a plan in one of several ways, or to allow more than this once ----------
const planWords = new Kept('planwords'), more = new Map();   // need id -> what a plan should change; need id -> the other choices of a permission, {wait} until they are read
const TAKES_WORDS = /^(Tell Claude|No, and tell|No, keep planning|Type )/;   // the same rule stands in deliver.py
const planBar = (x, s) => { const id = h(x.id), words = x.choices.findIndex(l => TAKES_WORDS.test(l)) + 1, text = planWords.get(x.id) || ''; return `<div class="choices">${x.choices.map((l, i) => i + 1 === words ? '' : `<button class="btn ${i ? '' : 'main'}" data-choice="${i + 1}" data-of="${id}">${h(l)}</button>`).join('')}</div>${words ? `<div class="planwords"><input class="own" data-plan="${id}" placeholder="or say what it should change" aria-label="What it should change" value="${h(text)}"><button class="btn" data-choice="${words}" data-of="${id}" ${text.trim() ? '' : 'disabled'}>Send</button></div>` : ''}${stateLine(s)}`; };
function moreChoices(x, w) {
  const m = more.get(x.id), id = h(x.id); if (!w.send.kinds.includes('CHOICE')) return '';
  return !m ? `<button class="link" data-morechoices="${id}">Allow it for longer</button>` : m.wait ? '<span class="fact">Reading its window.</span>' : m.l.length ? `<span class="choices">${m.l.map((l, i) => `<button class="btn" data-choice="${i + 2}" data-of="${id}">${h(l)}</button>`).join('')}</span>` : `<span class="fact">${h(m.why || 'Its window offers nothing else.')}</span>`;
}
function askMore(x, w) {
  more.set(x.id, { wait: true }); again();
  read('/read/on-screen', { id: w.id }).then(d => { const same = d.kind === 'PERMISSION' && (x.mark ? d.mark === x.mark : d.call?.n === x.n); more.set(x.id, same ? { l: d.choices.slice(1, -1), mark: d.mark, all: d.choices } : { l: [], why: 'Its window does not show this request in a way that can be read.' }); }, e => more.set(x.id, { l: [], why: e.message })).then(again);
}
const inWindow = w => w.send?.way === 'TMUX' ? `<button class="btn" data-openwin="${h(winKey(w.id))}" data-towin="${h(w.id)}">Show its window here</button>` : '';
// `full` is level 2: every question with its explanations and a line for own words.
export function answerBar(x0, was, full) {
  const newer = was.reach === 'HERE' ? null : page.live?.works.find(y => y.id === was.id && y.reach === 'HERE'), w = newer || was;   // its computer answers again, and the page still holds the picture from before
  const x = known(x0, w), s = sent.get(x.id), way = w.send || { way: 'COPY_ONLY', kinds: [] }, how = mode(w), waits = !!x.away && !x.permission && picks.has(x.id), can = waits || how !== 'NONE';   // waits: what was chosen or written stays, and can be sent when its computer answers again
  needs.set(x.id, [x, w]);
  if (s?.state === 'DELIVERED' && rest.has(x.id)) return full ? leftover(x.id) : `${stateLine(s)}${last(x.id) ? `<div class="actions"><a class="btn main" href="/work/${h(w.id)}">Decide the other ${last(x.id)}</a></div>` : ''}`;
  if (pending(s) || s?.state === 'DELIVERED') return stateLine(s);
  if (x.reading) return '<p class="fact" role="status">Reading in its window what exactly it asks.</p>';
  const id = h(x.id), link = /^https?:/.test(x.copy), copy = x.copy ? `<button class="btn" data-copy="${h(x.copy)}">${link ? 'Copy the link' : 'Copy the command'}</button>` : '', todo = !x.copy || !full ? '' : `<p class="fact">${link ? 'Open this, then tell the agent.' : `Run this in a terminal in ${h(w.folder || 'its folder')}${w.local === false ? ` on ${h(w.machine)}` : ''}, then tell the agent.`}</p><pre class="ask0" tabindex="0">${h(x.copy)}</pre>`;
  const off = x.away ? `<p class="fact bad says" role="status">${h(x.away)}, so nobody knows whether this is still open.${waits ? ' What you choose or write here is kept until you can send it.' : ''}</p>` : ''; if (off && !waits && can) return `${todo}<div class="actions">${copy}</div>${off}`;
  if (x.plan && how === 'DIRECT') return planBar(x, s);
  if (can && x.permission && (how === 'CARRY' || way.kinds.includes('PERMISSION'))) return `<div class="actions"><button class="btn main" data-allow="${id}">${how !== 'CARRY' ? 'Allow once' : sure.has(x.id) ? h(`Stop ${way.carry_on.running} and say yes`) : 'Reopen it here and say yes'}</button><button class="btn" data-deny="${id}">${how === 'CARRY' ? 'Reopen it here and say no' : 'Deny'}</button>${full && how === 'DIRECT' ? moreChoices(x, w) : ''}</div>${how === 'CARRY' ? `${carryNote(w, 'The press')}<p class="muted small">After a yes Claude asks again, and you press Allow once here.</p>` : full ? '<p class="muted small">After Deny it stops and waits. Then tell it what to do instead.</p>' : ''}${stateLine(s)}`;
  const qs = x.questions?.length ? x.questions : x.decisions?.length ? [...x.decisions].sort((a, b) => b.needs_you - a.needs_you).map(d => ({ question: d.title, options: d.options.map(o => ({ label: o })), read: x.open?.[0] && w.links?.[x.open[0].name.replace(/\.$/, '')], about: `${d.needs_you ? 'Yours to decide. ' : 'The agent can settle this itself. '}${d.depends}`, loose: true, many: true })) : x.options.length || (full && (waits || !x.blocks || way.kinds.includes('MESSAGE') || how === 'CARRY')) ? [{ options: x.options.map(o => ({ label: o.label, description: o.leads_to })), loose: true }] : [];
  if (!can || (!waits && how === 'DIRECT' && x.blocks && !x.questions?.length && !way.kinds.includes('MESSAGE'))) {
    const where = full ? `<p class="fact">${h((x.unread || way.carry_on?.why || way.why || '') + there(w, 'Answer in'))}</p>` : x.blocks ? `<p class="fact" title="${h(x.unread || way.why || '')}">${h(there(w, 'Answer in') || way.why)}</p>` : '';
    return `${todo}${goesTo(x)}<div class="actions">${copy}${qs.length === 1 && qs[0].options.length ? `<span class="muted">Copy:</span>${qs[0].options.map(o => `<button class="btn" data-copy="${h(o.label)}" title="${h(o.label)}. ${h(o.description || '')}">${h(o.label)}</button>`).join('')}` : ''}${full ? inWindow(w) : ''}</div>${where}`;
  }
  if (!full && !qs.length) return `${goesTo(x)}<div class="actions">${copy}<a class="btn main" href="/work/${h(w.id)}">Answer it</a></div>${stateLine(s)}`;
  if (!full && (qs.length > 1 || qs[0]?.multiSelect)) return `${goesTo(x)}<div class="actions">${copy}<a class="btn main" href="/work/${h(w.id)}">Answer ${qs.length > 1 ? `the ${qs.length} questions` : 'it'}</a></div>${stateLine(s)}`;
  const p = pick(x, qs), filled = a => a.options.size || a.text.trim(), ready = qs.length && !waits && !p.some(a => a.changed) && (qs[0].many ? p.some(filled) : p.every(filled)); x.asks = qs;
  const chip = (o, i, k) => `<button class="btn chip2" aria-pressed="${p[i].options.has(o.label)}" data-pick="${id}" data-q="${i}" data-k="${k + 1}" title="${h(o.label)}${o.description ? `. ${h(o.description)}` : ''}">${h(o.label)}</button>`;
  const own = i => `<input class="own" data-own="${id}" data-q="${i}" data-asks="${h(p[i].question)}" placeholder="${qs[i].options.length ? 'or in your own words' : x.error ? 'go on' : x.copy ? 'Tell it when it is done' : x.tool === 'ExitPlanMode' ? 'Say yes, or what it should change' : 'Your answer'}" aria-label="Your own words" value="${h(p[i].text)}">${p[i].kept ? keptWords(p[i].kept, 'Your own words are kept').replace(/$/, ` <button class="link" data-ownback="${id}" data-q="${i}">Use them</button></p>`) : ''}${(x.error || tooLong(p[i].text)) && ahead(p[i].text)}`;
  const one = qs.length === 1 && how === 'DIRECT' && p[0].options.size === 1 && !p[0].text.trim() ? [...p[0].options][0] : '';
  const go = `<button class="btn main" data-send="${id}" ${ready ? '' : 'disabled'}>${h(qs[0]?.many && ready && p.filter(filled).length < qs.length && how === 'DIRECT' ? `Send ${p.filter(filled).length} of ${qs.length} answers` : one ? `Send "${one.length > 40 ? one.slice(0, 38) + '…' : one}"` : goText(x.id, w, 'Send'))}</button>${(ready || full) && !waits && how === 'CARRY' ? carryNote(w) : ''}`, says = takenBack(p) + off;
  if (!full) return `${goesTo(x)}<div class="actions">${copy}${qs.length ? qs[0].options.map((o, k) => chip(o, 0, k)).join('') : ''}${ready ? go : ''}</div>${says}${ready && qs[0].loose ? `<p class="fact">Sends: ${h(words(x, qs[0].many ? p : p[0]))}</p>` : ''}${stateLine(s)}`;
  return `${todo}${qs[0]?.many && qs.length > 1 ? '<p class="muted">You can decide only some of them now. Only those are sent.</p>' : ''}${qs.map((q, i) => `<div class="q" data-key="q:${h(p[i].question)}">${q.question && q.question !== x.title ? `<p class="strong">${h(q.question)}</p>` : ''}${q.about ? `<p class="muted">${h(q.about)}${q.read?.path ? ` ${to(w.id, q.read, 'Read about it')}` : ''}</p>` : ''}${q.multiSelect ? '<p class="fact">You can choose more than one.</p>' : ''}${q.options.map((o, k) => `<div class="opt ${q.options.some(o => o.description) ? '' : 'short'}" data-key="o:${h(o.label)}">${chip(o, i, k)}<span class="muted">${h(o.description || '')}</span></div>`).join('')}${own(i)}</div>`).join('')}${goesTo(x)}${says}<div class="actions">${copy}${go}</div>${ready && qs[0].loose && !(x.error && ahead(p[0].text)) ? `<p class="fact">Sends: ${h(words(x, qs[0].many ? p : p[0]))}</p>` : ''}${stateLine(s)}`;
}
/** How to stop what a session does: {button, about}. Its own turn can be interrupted. When only its subagents or commands still run, only the session itself can stop them, so the page offers the message for that. */
function stopping(w, cls) {
  const s = w.send?.stop, armed = sure.has(`stop:${w.id}:${w.turn}`), about = words => `<p class="muted small">${h(words)}</p>`;
  if (s?.can) return { button: `<button class="${cls}" data-stop="${h(w.id)}">${armed ? 'Yes, stop it now' : 'Stop what it does now'}</button>`, about: armed ? about(`The session "${w.name}" stops in the middle of its step and waits for your next message. Subagents and commands in the background go on.`) : '' };
  return s?.tell ? { button: `<button class="${cls}" data-tell="${h(w.id)}" data-words="${h(s.tell)}">Write to stop them</button>`, about: `<p class="muted small stays">${h(s.why)}</p>` } : { button: '', about: '' };
}
export const stopButton = (w, cls = 'btn') => { const s = stopping(w, cls); return w.send?.stop?.can ? `${stateLine(sent.get('stop:' + w.id))}${s.about}<button class="${cls}" data-stop="${h(w.id)}">${sure.has(`stop:${w.id}:${w.turn}`) ? 'Yes, stop it now' : 'Stop its session'}</button>` : stateLine(sent.get('stop:' + w.id)); };
const unsent = (w, shown) => { const t = drafts.get(w.id)?.trim(), s = sent.get('msg:' + w.id); return !t ? '' : t === s?.text && s.state === 'REFUSED' ? shown ? '<p class="muted small">Your text is kept and stands here again when it can be sent.</p>' : keptWords(t, 'Your text is kept and stands here again when it can be sent') + '</p>' : keptWords(t, 'Your text is kept and was not sent') + '</p>'; };   // the field is not there now
/** Messages that others have followed, while nobody knows whether they arrived. */
const lateOnes = w => [...sent].filter(([k, s]) => k.startsWith('late:') && s.to === w.id).map(([k, s]) => keptWords(s.text, 'It is not known whether this arrived') + ` <button class="link" data-latedone="${h(k)}">Close</button></p>`).join('');
const wayTo = w => `${w.send?.carry_on?.why || w.send?.why || 'It cannot be reached from here.'}${there(w, 'Write to it in')}`;
// It stands at the lower edge of the panel and grows upwards. So what a press adds comes above the button that was pressed.
export function messageBox(w) {
  const how = mode(w), k = 'msg:' + w.id, s = sent.get(k), out = lateOnes(w) + (pending(s) || s?.state === 'UNKNOWN' ? keptWords(s.text, 'You wrote') + '</p>' : '') + stateLine(s), st = stopping(w, 'btn'), blocked = how === 'DIRECT' && !w.send.kinds.includes('MESSAGE'), head = '<section class="askbox"><h2 class="label">Tell the agent something</h2>';
  const stop = `${stateLine(sent.get('stop:' + w.id))}${st.about}${st.button && `<div class="actions">${st.button}</div>`}`;
  if (how === 'NONE' || blocked) return `${head}${out}${unsent(w)}<p class="muted">${h(blocked ? 'It waits for an answer now.' : wayTo(w))}${blocked ? ' <button class="link" data-tobox>Go to the question</button>' : ''}</p>${openLine(w.send?.open)}${stop}</section>`;
  return `${head}${out}${pictureRow(w)}${aheadOf(w)}${inBox(w)}<form data-msg="${h(w.id)}" class="askform" novalidate><textarea name="m" rows="1" data-draft="${h(w.id)}" placeholder="A message to this session" aria-label="A message to this session">${h(drafts.get(w.id) || '')}</textarea><button class="btn">${h(goText(k, w, 'Send'))}</button></form>${how === 'CARRY' ? carryNote(w) : `<p class="muted small" title="${h(place(w))}">Your message goes to this session when you press Send.</p>`}${stateLine(sent.get(k)).includes('data-copy') ? '' : openLine(w.send.open)}${stop}</section>`;
}

/** The message box at the lower edge of a project and of a task. It says first what a press does when the session is open in an ordinary window. `name`: the receiver, when there are several. */
export function dockBox(w, pick, read_, question, name, talk) {   // talk: the conversation stands above it, so its words are not repeated here
  const how = mode(w), k = 'msg:' + w.id, s = sent.get(k), said = !talk && w.said && `<p class="lastsaid"><span class="label">It said, ${h(at(w.said.t))}</span> ${h(clean(w.said.text))}</p>`, there_ = talk && s?.state === 'DELIVERED', mine = s?.text && !there_ && `<p class="mine"><span class="label">${BACK.includes(s.state) ? 'Not sent' : 'You wrote'}${s.t ? ', ' + h(at(s.t)) : ''}</span> ${h(s.text)}</p>`, after = s?.t && w.said?.t > s.t, blocked = how === 'DIRECT' && !w.send.kinds.includes('MESSAGE');
  if (talk && blocked && question) { pick = `<span>${question}</span>`; question = ''; }
  const row = talk && blocked && !question && pick ? unsent(w, true) : how === 'NONE' || blocked ? `${unsent(w, true)}<p class="dockno">${blocked ? question || 'It waits for an answer first.' : h(wayTo(w))}</p>`
    : `${inBox(w)}<form data-msg="${h(w.id)}" class="dockform" novalidate><textarea name="m" rows="1" data-draft="${h(w.id)}" placeholder="${talk && how === 'DIRECT' ? 'Write to it. / runs a command, ! runs one in its shell' : 'Write a message, then press Enter'}" aria-label="Message to the session">${h(drafts.get(w.id) || '')}</textarea><button class="btn main">${h(goText(k, w, name ? `Send to ${name.length > 32 ? name.slice(0, 31) + '…' : name}` : 'Send'))}</button></form>`;
  const st = stopping(w, 'link');
  // It stands at the lower edge and grows upwards: what comes and goes stands above the row of buttons, so that nothing moves while a button is pressed.
  return `${lateOnes(w)}${after ? '' : said || ''}${mine ? `${mine}${stateLine(s)}` : there_ ? s.cmd && !s.menu ? `<p class="fact" role="status">${h(s.why)}</p>` : '' : stateLine(s)}${after ? said || '' : ''}${stateLine(sent.get('stop:' + w.id))}${how === 'CARRY' && !blocked ? carryNote(w) : ''}${how === 'NONE' || blocked ? '' : pictureRow(w) + aheadOf(w)}${st.about}<p class="cnote" data-key="cnote" data-slot="cnote" role="status"></p><div class="dockwho">${pick}<span class="dockdo">${st.button}${how === 'NONE' || blocked ? '' : pictureButton(w)}${read_}</span></div>${row}`;
}
/** The owner chose another session for the text in the box: the text goes along. False when that session has a text of its own, and then each one keeps its text. */
export function moveDraft(from, to) {
  const t = drafts.get(from); if (from === to || !t?.trim()) return true;
  if (drafts.get(to)?.trim()) return false; drafts.delete(from); drafts.set(to, t); return true;
}
/** Does this field hold words that were not in a press on Send yet? */
export const unsaid = f => f.dataset.plan ? !!f.value.trim() : f.dataset.draft ? !!f.value.trim() && !(BACK.includes(sent.get('msg:' + f.dataset.draft)?.state) && f.value.trim() === sent.get('msg:' + f.dataset.draft).text) : !!f.dataset.own && !!f.value.trim() && !sent.has(f.dataset.own);
export const drafted = id => !!drafts.get(id)?.trim();
document.addEventListener('keydown', e => { if (e.repeat && e.key === 'Enter' && !e.shiftKey && e.target.closest?.('button, [data-msg], [data-own]')) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);   // a held key is one press
document.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.shiftKey || e.isComposing || !e.target.matches?.('[data-msg] textarea')) return; e.preventDefault(); e.target.form.requestSubmit(); });

const seen = (s, carry) => !carry ? s : { ...s, carry, state: s.state === 'STARTING' || (s.state === 'RUNNING' && s.message?.state === 'SENDING') ? 'SENDING' : s.state === 'RUNNING' ? s.message?.state || 'REFUSED' : s.state, why: s.message?.why || s.why };
// body: what deliver needs for a direct answer. carry: the same for a conversation that is opened again.
// What was typed or chosen for a card that was settled before it could be sent.
export const titleOf = x => needs.get(x.id)?.[0].title || x.title;   // the window can know more than the records
export const onItsWay = id => pending(sent.get(id));
export const saidHere = id => sent.get(id)?.said || 'You answered it here.';
export const answeredHere = id => sent.get(id)?.state === 'DELIVERED';
const rest = new Map();   // key of a list of decisions -> the ones that were not in the answer. They can still be decided, in the same place
const undecided = (x, p) => { const left = x.asks?.[0]?.many ? x.asks.filter((q, i) => !(p[i]?.options.size || p[i]?.text.trim())).map(q => q.question) : []; return left.length ? { ...x, id: x.id + '+', settled: undefined, asks: undefined, decisions: x.decisions.filter(d => left.includes(d.title)) } : null; };
const last = id => { const r = rest.get(id); return !r ? 0 : answeredHere(r.id) ? last(r.id) : r.decisions.length; };   // how many are still open
export function leftover(id) {
  const r = rest.get(id); if (r && answeredHere(id)) { const w = S.P.works.find(w => w.id === r.work); return `${stateLine(sent.get(id))}${answeredHere(r.id) ? leftover(r.id) : w ? `<p class="strong">${plural(r.decisions.length, 'decision')} ${r.decisions.length === 1 ? 'is' : 'are'} still open.</p>${answerBar(r, w, true)}` : ''}`; }
  const p = picks.get(id), said = p ? p.map(a => [...a.options].concat(a.text.trim()).filter(Boolean).join('. ')).filter(Boolean).join('; ') : '', s = sent.get(id);
  return `${s && s.state !== 'SENDING' ? stateLine(s) : ''}${said ? `<p class="muted">You had chosen: ${h(said)} <button class="link small" data-copy="${h(said)}">Copy</button></p>` : ''}${(p || []).map(a => a.kept ? keptWords(a.kept, 'You had also written') + '</p>' : '').join('')}`;
}
// A long list of questions becomes one line when it was sent, and the page is suddenly much shorter. Then what became of it must not stand out of sight.
function comeInto(key) { const c = document.querySelector(`[data-need="${CSS.escape(key)}"]`), e = c?.querySelector('[role=status]') || c, r = e?.getBoundingClientRect(); if (r && (r.bottom < 0 || r.top > innerHeight)) e.scrollIntoView({ block: 'center' }); }
/** The next press takes the place of the last message. As long as nobody knows whether that one arrived, its text stays in sight, and comes back when it did not. */
function overtake(work) { const s = sent.get('msg:' + work); if (!s || pending(s)) return; sent.delete('msg:' + work); if (s.state === 'UNKNOWN') { const key = 'late:' + s.id; sent.set(key, { ...s, key }); follow(sent, key); } }
/** A text that did not go out stands in its box again, in front of what was typed since. The cursor stays with the letters before it. */
function giveBack(work, text) {
  const since = drafts.get(work) || '', all = !since.trim() ? text : text + (/^\s/.test(since) ? '' : ' ') + since, f = document.activeElement; drafts.set(work, all);
  if (f?.dataset?.draft === work) { const { selectionStart: a, selectionEnd: z, value } = f; f.value = all; const by = f.value.length - value.length; since.trim() ? f.setSelectionRange(a + by, z + by) : f.setSelectionRange(f.value.length, f.value.length); }
}
async function send(key, w, body, carry, path = '/do/send') {
  const old = sent.get(key), text = body.text || carry?.text;
  if (pending(old)) { if (key.startsWith('msg:') && text !== old.text && text !== old.more) { sent.set(key, { ...old, more: text }); again(); } return; }   // more: the words of this press. They go out when the message before has arrived, if they still stand in the box as they were
  const go = path === '/do/send' && mode(w) === 'CARRY', running = go && w.send.carry_on.running;
  if (running && !twice(key)) return; sure.delete(key);
  const id = crypto.randomUUID(), who = w.pid ? { pid: w.pid, procStart: w.proc } : {}, mine = key.startsWith('msg:') ? { machine: w.machine, text, t: now(), to: w.id, ...(body.pictures && { pictures: body.pictures }), ...(body.kind === 'COMMAND' && { cmd: true }) } : { machine: w.machine, said: body.kind === 'CHOICE' ? `You chose: ${body.label}${body.text ? `. ${body.text}` : ''}` : 'allow' in body ? body.allow ? 'You allowed it.' : 'You said no.' : `You answered: ${(body.text || (body.answers || []).map((a, i) => [...a.options.map(k => needs.get(key)?.[0].questions?.[i]?.options?.[k - 1]?.label), a.text].filter(Boolean).join('. ')).filter(Boolean).join('; ')).replace(/^About "[^"]*": /, '')}` };
  overtake(w.id); if (!pending(sent.get('stop:' + w.id))) sent.delete('stop:' + w.id);   // the result of an older press would stand beside the new one
  sent.set(key, { ...mine, mine, id, key, carry: go, state: 'SENDING' }); if (key.startsWith('msg:')) { document.dispatchEvent(new Event('wrote')); drafts.delete(w.id); pics.delete(w.id); } again();   // the text leaves its box at the press, so the next one begins in an empty box. It is kept in `mine`
  became(sent, key, id, await act(go ? '/do/carry-on' : path, { id, work: w.id, ...who, ...(go ? { ...carry, ...(running ? { even_if_running: true } : {}) } : body) }).then(s => seen(s, go), failed)); follow(sent, key);
}
/** What an error says about a press. Only a refusal proves that nothing was done. */
const failed = e => !e.status ? { state: 'NO_ANSWER' } : e.status === 500 ? { state: 'UNKNOWN', why: e.message } : { state: 'REFUSED', why: e.message };
const phase = s => s.state === 'STARTING' || s.state === 'RUNNING' && s.message?.state === 'SENDING' ? 'SENDING' : s.state, PAUSE = { SENDING: 400, NO_ANSWER: 1500, UNKNOWN: 6000, ASKS_FIRST: 1500 };   // the other states are final. A proof can come late
/** Does the other computer not answer now? As long as that is so, nobody can say what became of a press there, and the question stays open. */
const silent = machine => !!page.live?.machines?.some(m => m.name === machine && m.reach !== 'HERE');
/** Asks what became of a press until that is known, also after a reload and after a restart of Agentview. It is only asked for by its id, and never sent again. */
async function follow(list, key) {
  const id = list.get(key)?.id;
  for (let late = 0; list.get(key)?.id === id;) {   // a newer press has taken its place otherwise
    const s = list.get(key), p = phase(s); if (!PAUSE[p] || p === 'UNKNOWN' && list !== starts && !silent(s.machine) && ++late > 20) return;
    await new Promise(r => setTimeout(r, PAUSE[p])); became(list, key, id, await read('/read/sending', { id }).then(x => seen(x, s.carry), e => e.status === 404 ? { state: 'REFUSED', why: 'It did not reach Agentview. Send it again.' } : failed(e.status && e.status !== 503 ? { status: 500, message: e.message } : {})));
  }
}
function became(list, key, id, s) {
  const old = list.get(key); if (old?.id !== id || old.state === s.state && (old.why || null) === (s.why || null) && old.message?.state === s.message?.state) return;
  if (list === starts) return began(key, { ...old, ...s, text: old.text, id });
  if (key.startsWith('late:')) { if (BACK.includes(s.state)) giveBack(old.mine.to, old.mine.text); if (s.state === 'DELIVERED' || BACK.includes(s.state)) sent.delete(key); return again(); }
  if (s.state === 'REFUSED' && !/^(msg|stop):/.test(key)) { refused.add(key); looks.delete(key); }
  sent.set(key, { ...s, ...old.mine, mine: old.mine, id, key, carry: old.carry, ...(pending(s) && old.more && { more: old.more }) });
  if (key.startsWith('msg:') && BACK.includes(s.state) && !BACK.includes(old.state)) { giveBack(key.slice(4), old.mine.text); if (old.mine.pictures) pics.set(key.slice(4), [...old.mine.pictures, ...(pics.get(key.slice(4)) || [])]); }
  if (s.menu) openWindow(winKey(key.slice(4)), 'MENU');
  if (s.next) document.dispatchEvent(new CustomEvent('goeson', { detail: { from: key.slice(4), to: s.next } }));
  if (s.state === 'DELIVERED') { document.dispatchEvent(new Event('arrived')); picks.delete(key); planWords.delete(key); }
  if (s.state === 'REFUSED') document.dispatchEvent(new Event('refused'));   // something is not as the page showed it
  const id_ = key.slice(4), w = old.more && key.startsWith('msg:') && s.state === 'DELIVERED' && !s.menu && !s.next && workAt(id_); if (w && drafts.get(id_)?.trim() === old.more) return message(w);
  again(); if (old.state === 'SENDING') setTimeout(comeInto, 80, key);
}

// ---------- a new session ----------
export const starts = new Kept('starts'), first = new Kept('first');   // project -> the last start asked for here: {id, state, text, folder, ...}; project -> what is typed for the next one
const began = (pid, s) => { starts.set(pid, s); if (s.state === 'RUNNING' && s.message?.state === 'DELIVERED' && first.get(pid)?.trim() === s.text) first.delete(pid);
  if (s.state === 'RUNNING' && s.work && s.text && (!s.message || ['REFUSED', 'FAILED'].includes(s.message.state)) && !s.moved) { starts.set(pid, { ...s, moved: true }); if (!drafted(s.work)) drafts.set(s.work, s.text); first.delete(pid); } again(); };   // the text that did not go out stands in the message box of the new session
export async function start(pid, text, at_) {   // at_: {folder, machine, typed: the owner wrote the folder}
  if (pending({ state: starts.has(pid) && phase(starts.get(pid)) })) return; const id = crypto.randomUUID(); began(pid, { id, state: 'STARTING', text, folder: at_.folder, machine: at_.machine });
  became(starts, pid, id, await act('/do/start', { id, folder: at_.folder, machine: at_.machine, text, ...(at_.typed && { typed: true }) }).catch(failed)); follow(starts, pid);
}
// The page was loaded again. A question can be gone by now, and what was written for it must not go with it. A text that version 0.2.0 sent stands in the box and also on its way: it stays only there.
setTimeout(() => {
  for (const [k, c] of [...page.touched]) if (c.closed || !picks.get(k)?.some(a => a.text.trim() || a.kept)) page.touched.delete(k);
  for (const [k, s] of sent) if (k.startsWith('msg:') && s.mine && !s.mine.to && !BACK.includes(s.state) && drafts.get(k.slice(4))?.trim() === s.text) drafts.delete(k.slice(4));
  for (const [k, s] of sent) if (s.more) sent.set(k, { ...s, more: null });   // a press from before the page was loaded is too old to go out by itself
  for (const list of [sent, starts]) for (const k of list.keys()) follow(list, k);   // what was on its way
});
const words = (x, p) => x.asks?.[0]?.many ? x.asks.map((q, i) => [q.question, chosen(q, p[i]).concat(p[i]?.text.trim() || []).filter(Boolean).join('. ')]).filter(a => a[1]).map(([q, a]) => `${q.replace(/[.?]$/, '')}: ${a}`).join('\n') : `${x.kind === 'READY' || x.error || !x.title ? '' : `About "${x.title}": `}${chosen(x.asks?.[0] || x, p).concat(p.text.trim() || []).join('. ')}`;   // the message for a question that was asked in plain text
/** Sends what stands in the box now. replace: the mark of a text in the input line of the session that may go. */
function message(w, replace) {
  const k = 'msg:' + w.id, text = drafts.get(w.id)?.trim() || replace && sent.get(k)?.text || '', pictures = pics.get(w.id), p = pictures?.length ? { pictures: pictures.slice() } : {}; if (loading.has(w.id)) return;   // the picture is on its way here, and goes with the message
  if ((text || p.pictures) && !tooLong(text)) send(k, w, { kind: !p.pictures && runs(w, text) ? 'COMMAND' : 'MESSAGE', text, ...p, ...(replace && { replace }) }, { text, ...p });
}
// ---------- pictures in a message ----------
const pics = new Kept('pics'), loading = new Map(), seenAs = new Map();   // work id -> names of the pictures that the next message takes along; work id -> how many are on their way to Agentview; name -> how it looks
const pictureButton = w => S.P.demo ? '' : `<button class="link" data-addpicture="${h(w.id)}">Add a picture</button>`;
const pictureRow = w => { const l = pics.get(w.id) || [], n = loading.get(w.id); return !l.length && !n ? '' : `<div class="pics">${l.map((x, i) => `<span class="pic0" data-key="pic${h(x)}">${seenAs.has(x) ? `<img src="${seenAs.get(x)}" alt="">` : ''}Picture ${i + 1} <button class="link" data-droppicture="${h(x)}" data-work="${h(w.id)}">Remove</button></span>`).join('')}${n ? '<span class="fact" role="status">Reading the picture.</span>' : ''}</div>`; };
async function addPictures(id, files) {
  for (const f of [...files].filter(f => f.type.startsWith('image/'))) {
    loading.set(id, (loading.get(id) || 0) + 1); again();
    try { const src = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(f); }), { picture } = await act('/do/picture', { work: id, data: src.split(',')[1] }); seenAs.set(picture, src); pics.set(id, [...(pics.get(id) || []), picture]); }
    catch (e) { toast(e.message || 'This picture cannot be read.'); }
    const n = loading.get(id) - 1; n ? loading.set(id, n) : loading.delete(id); again();
  }
}
document.addEventListener('paste', e => { const id = e.target.dataset?.draft, l = [...(e.clipboardData?.files || [])].filter(f => f.type.startsWith('image/')); if (id && l.length) { e.preventDefault(); addPictures(id, l); } });
for (const k of ['dragover', 'drop']) document.addEventListener(k, e => { const id = e.target.closest?.('.dock, .askbox')?.querySelector('[data-draft]')?.dataset.draft; if (!id || ![...(e.dataTransfer?.types || [])].includes('Files')) return; e.preventDefault(); if (k === 'drop') addPictures(id, e.dataTransfer.files); });
function answer(x, w, replace) {
  const p = picks.get(x.id); if (!p || !x.asks || p.some(a => a.changed || tooLong(a.text))) return;
  const took = x.asks.map((q, i) => ({ question: p[i].question, options: p[i].of, chosen: chosen(q, p[i]) })).filter(c => c.chosen.length), words_ = took.length && !x.mark ? { chosen: took } : {};   // the server compares them with what is asked now
  if (x.questions?.length) { const answers = x.questions.map((q, i) => ({ options: q.options.flatMap((o, k) => p[i].options.has(o.label) ? k + 1 : []), text: p[i].text.trim() || null })); return send(x.id, w, { kind: p.some(a => a.text.trim()) ? 'TEXT' : 'OPTION', answers, ...ref(x), ...words_ }, { answer: { n: x.n, agent: x.agent || '', answers }, ...words_ }); }
  const text = words(x, x.asks?.[0]?.many ? p : p[0]), left = undecided(x, p), of = x.error ? {} : { n: x.n, question: x.title, ...words_ }; left ? rest.set(x.id, left) : rest.delete(x.id);   // after an error nothing was asked, so it is an ordinary message
  send(x.id, w, { kind: 'MESSAGE', text, ...of, ...(replace && { replace }) }, { ...(x.blocks && !x.error ? { answer: { text } } : { text }), ...of });
}
const workAt = id => S.P.works.find(w => w.id === id) || S.gone.get(id);
const ref = x => x.mark ? { mark: x.mark } : { n: x.n, agent: x.agent || '' };
document.addEventListener('focusin', e => { const f = e.target; if (f.matches?.('input:not([type]), input[type=text], textarea') && f.value && !f.selectionStart && !f.selectionEnd) f.setSelectionRange(f.value.length, f.value.length); });   // typing goes on behind what was typed before
document.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || !e.target.dataset?.own && !e.target.dataset?.plan) return; e.preventDefault(); (e.target.dataset.plan ? e.target.parentElement.querySelector('button:not([disabled])') : document.querySelector(`[data-send="${CSS.escape(e.target.dataset.own)}"]:not([disabled])`))?.click(); });
document.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset, [x, w] = needs.get(d.pick || d.send || d.allow || d.deny) || [];
  if (d.addpicture) { const f = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/png,image/jpeg,image/gif,image/webp', multiple: true }); f.onchange = () => addPictures(d.addpicture, f.files); return f.click(); }
  if (d.droppicture) { pics.set(d.work, pics.get(d.work).filter(x => x !== d.droppicture)); return again(); }
  if (d.morechoices) { const [y, v] = needs.get(d.morechoices) || []; return y && askMore(y, v); }
  if (d.choice) { const [y, v] = needs.get(d.of) || [], k = +d.choice, m = y?.plan ? y : more.get(d.of), label = (y?.plan ? y.choices : m?.all)?.[k - 1], text = y?.plan && TAKES_WORDS.test(label) ? planWords.get(y.id)?.trim() : ''; if (!label) return; more.delete(y.id); return send(y.id, v, { kind: 'CHOICE', choice: k, label, mark: m.mark, ...(text && { text }) }); }
  if ('tobox' in d) { const q = document.querySelector('.needbox:not(.ready)'); q?.scrollIntoView({ block: 'center' }); q?.querySelector('button, input')?.focus({ preventScroll: true }); return; }
  if (d.stop) { const w = workAt(d.stop), k = 'stop:' + d.stop, now_ = `${k}:${w.turn}`, fresh = !sure.has(now_); if (!twice(now_)) { if (fresh) setTimeout(() => { if (sure.delete(now_)) again(); }, 60_000); return; } sure.delete(now_); return send(k, w, {}, null, '/do/stop-turn'); }
  if (d.tell) { const old = drafts.get(d.tell)?.trim() || ''; if (!old.includes(d.words)) drafts.set(d.tell, `${old} ${d.words}`.trim()); overtake(d.tell); again(); return 'side' in d ? null : document.querySelector(`[data-draft="${CSS.escape(d.tell)}"]`)?.focus(); }   // the words stand in the box, and nothing is sent before Send
  if (d.latedone) { sent.delete(d.latedone); return again(); }
  if (d.ownback) { const x = needs.get(d.ownback)?.[0], p = picks.get(d.ownback), a = x && p?.[+d.q]; if (!a) return; [a.text, a.kept] = [a.kept, a.text]; a.options.clear(); anew(p); picks.save(); return again(); }
  if (d.replace) { const held = sent.get(d.replace)?.held, [y, v] = needs.get(d.replace) || []; if (held) d.replace.startsWith('msg:') ? message(workAt(d.replace.slice(4)), held.mark) : y && answer(y, v, held.mark); return; }
  if (!x) return;
  if (d.pick) {
    const q = x.asks[+d.q], p = picks.get(x.id), a = p[+d.q], k = q.options[+d.k - 1].label, had = a.options.has(k);
    if (had && !e.detail && !q?.multiSelect) return document.querySelector(`[data-send="${CSS.escape(d.pick)}"]:not([disabled])`)?.focus();   // Enter on what is chosen already goes on to the button, and does not take the choice back
    anew(p); if (!q?.multiSelect) { a.options.clear(); if (!had) { a.kept = a.text.trim() ? a.text : a.kept; a.text = ''; } else if (a.kept && !a.text) { a.text = a.kept; a.kept = ''; } } had ? a.options.delete(k) : a.options.add(k); picks.save(); again();   // one answer counts, and own words are only put aside
  } else if (d.allow || d.deny) send(x.id, w, { kind: 'PERMISSION', allow: !!d.allow, ...ref(x) }, { answer: { n: x.n, agent: x.agent || '', allow: !!d.allow } });
  else if (d.send) answer(x, w);
});
document.addEventListener('input', e => {
  const d = e.target.dataset; if (d.plan) { const was = !!planWords.get(d.plan)?.trim(); planWords.set(d.plan, e.target.value); if (was !== !!e.target.value.trim()) again(); return; } if (d.draft) { const to_ = workAt(d.draft), says = () => to_ ? aheadOf(to_) : '', was = says(); drafts.set(d.draft, e.target.value); const s = sent.get('msg:' + d.draft); if (s?.state === 'DELIVERED') { sent.delete('msg:' + d.draft); e.target.closest('.askbox')?.querySelector('.good[role=status]')?.remove(); } if (says() !== was) again(); }   // that was the message before this one
  if (d.own) { const [x] = needs.get(d.own), p = picks.get(d.own), a = p[+d.q]; a.text = e.target.value; anew(p); if (!x.asks[+d.q].multiSelect && a.text) a.options.clear(); picks.save(); again(); }
});
document.addEventListener('submit', e => { const f = e.target.closest('[data-msg]'); if (!f) return; e.preventDefault(); const m = f.elements.m; drafts.set(f.dataset.msg, m.value); m.focus({ preventScroll: true }); const w = workAt(f.dataset.msg); if (w) message(w); });   // the next words go into the box, also after a press with the mouse
