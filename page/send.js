// Answers and messages to a running session. Nothing goes out without a press on Send, Allow or Deny.
// A sending is DELIVERED only when the records of that session show it. The server decides that, not this page.
import { plural, S, h, act, at, clean, now, read, place, Kept } from '/common.js';
import { to } from '/reader.js';
import { to as url } from '/state.js';

const picks = new Kept('picks', l => l.map(a => ({ ...a, options: new Set(a.options) })));   // need id -> [{options: Set of 1, 2, ..., text, kept: own words that an option took the place of}] one for each question
const sent = new Kept('sent');    // need id or 'msg:<work>' -> the last sending: {id, state, why, carry, mine: {text, t} or {said}, ...}
const looks = new Map();   // need id -> what the window shows, when the records do not hold the question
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

const MOST = 8000, SIGN = /^[^\p{L}\p{N}]/u, LEAVES = ['exit', 'quit', 'logout', 'bye'];   // the rules of deliver.py: clean() and _send_message()
const tooLong = text => { const n = [...(text || '').trim()].length; return n > MOST ? `This text has ${n.toLocaleString('en-US')} characters. One message holds ${MOST.toLocaleString('en-US')}.` : ''; };
/** What becomes of a text when it is sent, said while it is typed. */
export const ahead = text => { const t = (text || '').trim(), long = tooLong(t); return long ? `<p class="bad small" role="status">${long}</p>` : t && (SIGN.test(t) || LEAVES.includes(t.toLowerCase())) ? '<p class="muted small" role="status">It arrives as a sentence, with "Message: " in front. Commands work only in its own window.</p>' : ''; };
const keptWords = (text, words) => `<p class="muted small keptwords">${words}: "${h(text.length > 160 ? text.slice(0, 159) + '…' : text)}" <button class="link" data-copy="${h(text)}">Copy</button>`;

// SENDING, NO_ANSWER (Agentview is silent, so nobody knows), UNKNOWN (sent and not proved yet), ASKS_FIRST, and the ends DELIVERED, REFUSED, FAILED
const pending = s => ['SENDING', 'NO_ANSWER'].includes(s?.state);
const stateLine = s => !s ? '' : s.state === 'SENDING' ? `<p class="fact" role="status">${s.carry ? 'Opening the conversation again in tmux. This takes a few seconds.' : 'Sending.'}${s.more ? ' The message before is still on its way. Your new text stays here until you send it.' : ''}</p>`
  : s.state === 'DELIVERED' ? `<p class="fact good" role="status">Delivered. ${h(s.why || (s.carry ? 'It goes on in tmux.' : ''))}</p>${openLine(s.open)}`
  : `<p class="fact bad" role="status">${{ REFUSED: 'Nothing was sent. ', FAILED: 'It did not get through. ', UNKNOWN: 'Not sure. ', NO_ANSWER: 'Agentview does not answer, so it is not known whether this arrived. The page keeps asking.', ASKS_FIRST: 'It is open, but asks something first. ' }[s.state] || ''}${h(s.why || '')}</p>${s.held ? `<blockquote class="held">${h(s.held.text)}</blockquote><div class="actions"><button class="btn" data-replace="${h(s.key)}">Remove that text and send mine</button></div>` : ''}${openLine(s.open)}`;

// The window can show a request a moment before the records hold it. Until then only the visible part of its text is known.
function lookAgain(id, work, n) {
  if (!looks.get(id) || looks.get(id).call || n > 12) return;
  read('/read/on-screen', { id: work }).then(d => { if (d.kind === 'PERMISSION' && (d.call || d.mark !== looks.get(id)?.mark)) { looks.set(id, d); again(); } if (!d.call) setTimeout(lookAgain, 2500, id, work, n + 1); }, () => {});
}
const asks = text => { const m = (text || '').match(/^\s*Do you want to (.*)\?\s*$/m); return m && m[1] !== 'proceed' ? `May it ${m[1]}?` : null; };   // the question in the words of the window, "May it create two.txt?"
export function known(x, w) {   // the questions with their exact words, from the records or from the window
  const must = refused.has(x.id);   // the window asked for something else than the records say: from now on the window counts
  if (x.settled || w.send?.way !== 'TMUX' || !x.blocks || !(must || w.send.look && !x.questions?.length)) return x;
  const l = looks.get(x.id);
  const reading = { ...x, permission: false, reading: true };   // no button before it is known what the button allows
  if (!l) { looks.set(x.id, { wait: true }); read('/read/on-screen', { id: w.id }).then(d => { looks.set(x.id, d); if (d.kind === 'PERMISSION' && !d.call) setTimeout(lookAgain, 2500, x.id, w.id, 0); }, e => looks.set(x.id, { kind: null, why: e.message })).then(again); return reading; }
  if (l.wait) return reading;
  return l.kind === 'PERMISSION' && l.call ? { ...x, permission: true, tool: 'window', n: l.call.n, agent: l.call.agent, title: l.call.n === x.n ? x.title : asks(l.text) || `May it do this: ${l.call.title}?`, asked: l.call.whole.text, left: l.call.whole.left } : l.kind === 'PERMISSION' ? { ...x, permission: true, mark: l.mark, title: asks(l.text) || 'May it do this?', tool: 'window', asked: l.text, left: l.whole ? 0 : null } : l.kind ? { ...x, questions: l.questions, mark: l.mark, title: x.raw ? l.questions[0].question : x.title, options: l.questions[0].options.map(o => ({ label: o.label, leads_to: o.description || '' })) } : { ...x, unread: l.why };
}
const pick = (x, n) => { let p = picks.get(x.id); if (!p) picks.set(x.id, p = []); while (p.length < n) p.push({ options: new Set(), text: x.error ? 'go on' : '' }); return p; };

// Nobody knows for certain which session asks this. It stands above every place where an answer is given: where the answer goes, and who else perhaps asks it, with a link to that question. `what`: the question, where the sentence does not stand on its card.
const goesTo = (x, says = 'This answer', what = 'this') => !x?.doubt ? '' : `<p>${says} goes to <b>${h(x.doubt.here)}</b>. ${[['is', 'asks', x.doubt.of.filter(o => o.asks)], ['was', 'asked', x.doubt.of.filter(o => !o.asks)]].filter(l => l[2].length).map(([is, asks, of]) => `Perhaps it ${is} ${of.map(o => {
  const p = (S.P.projects || []).find(p => p.works.includes(o.work)), n = p?.needs?.find(n => n.work === o.work && !n.ready && !n.put);
  return n && o.asks ? `<a data-toneed="${h(n.id)}" href="${h(url({ pid: p.pid, tid: n.task || null, step: null, side: null }))}">${h(o.name)}</a>` : `<button class="link" data-side="lead:${h(o.work)}">${h(o.name)}</button>`; }).join(' or ')} that ${asks} ${h(what)}.`).join(' ')}</p>`;
const inBox = w => { const x = w.needs?.find(x => x.doubt && !x.put); return goesTo(x, 'An answer that you write here', x && `"${x.title}"`); };
// `full` is level 2: every question with its explanations and a line for own words.
export function answerBar(x0, w, full) {
  const x = known(x0, w), s = sent.get(x.id), way = w.send || { way: 'COPY_ONLY', kinds: [] }, how = mode(w), can = how !== 'NONE'; needs.set(x.id, [x, w]);
  if (s?.state === 'DELIVERED' && rest.has(x.id)) return full ? leftover(x.id) : `${stateLine(s)}${last(x.id) ? `<div class="actions"><a class="btn main" href="/work/${h(w.id)}">Decide the other ${last(x.id)}</a></div>` : ''}`;
  if (pending(s) || s?.state === 'DELIVERED') return stateLine(s);
  if (x.reading) return '<p class="fact" role="status">Reading in its window what exactly it asks.</p>';
  const id = h(x.id), link = /^https?:/.test(x.copy), copy = x.copy ? `<button class="btn" data-copy="${h(x.copy)}">${link ? 'Copy the link' : 'Copy the command'}</button>` : '', todo = !x.copy || !full ? '' : `<p class="fact">${link ? 'Open this, then tell the agent.' : `Run this in a terminal in ${h(w.folder || 'its folder')}${w.local === false ? ` on ${h(w.machine)}` : ''}, then tell the agent.`}</p><pre class="ask0" tabindex="0">${h(x.copy)}</pre>`;
  if (can && x.permission && (how === 'CARRY' || way.kinds.includes('PERMISSION'))) return `<div class="actions"><button class="btn main" data-allow="${id}">${how !== 'CARRY' ? 'Allow once' : sure.has(x.id) ? h(`Stop ${way.carry_on.running} and say yes`) : 'Reopen it here and say yes'}</button><button class="btn" data-deny="${id}">${how === 'CARRY' ? 'Reopen it here and say no' : 'Deny'}</button></div>${how === 'CARRY' ? `${carryNote(w, 'The press')}<p class="muted small">After a yes Claude asks again, and you press Allow once here.</p>` : full ? '<p class="muted small">After Deny it stops and waits. Then tell it what to do instead.</p>' : ''}${stateLine(s)}`;
  const qs = x.questions?.length ? x.questions : x.decisions?.length ? [...x.decisions].sort((a, b) => b.needs_you - a.needs_you).map(d => ({ question: d.title, options: d.options.map(o => ({ label: o })), read: x.open?.[0] && w.links?.[x.open[0].name.replace(/\.$/, '')], about: `${d.needs_you ? 'Yours to decide. ' : 'The agent can settle this itself. '}${d.depends}`, loose: true, many: true })) : x.options.length || (full && (!x.blocks || way.kinds.includes('MESSAGE') || how === 'CARRY')) ? [{ options: x.options.map(o => ({ label: o.label, description: o.leads_to })), loose: true }] : [];
  if (!can || (how === 'DIRECT' && x.blocks && !x.questions?.length && !way.kinds.includes('MESSAGE'))) {
    const where = full ? `<p class="fact">${h((x.unread || way.carry_on?.why || way.why || '') + there(w, 'Answer in'))}</p>` : x.blocks ? `<p class="fact" title="${h(x.unread || way.why || '')}">${h(there(w, 'Answer in') || way.why)}</p>` : '';
    return `${todo}${goesTo(x)}<div class="actions">${copy}${qs.length === 1 && qs[0].options.length ? `<span class="muted">Copy:</span>${qs[0].options.map(o => `<button class="btn" data-copy="${h(o.label)}" title="${h(o.label)}. ${h(o.description || '')}">${h(o.label)}</button>`).join('')}` : ''}</div>${where}`;
  }
  if (!full && !qs.length) return `${goesTo(x)}<div class="actions">${copy}<a class="btn main" href="/work/${h(w.id)}">Answer it</a></div>${stateLine(s)}`;
  if (!full && (qs.length > 1 || qs[0]?.multiSelect)) return `${goesTo(x)}<div class="actions">${copy}<a class="btn main" href="/work/${h(w.id)}">Answer ${qs.length > 1 ? `the ${qs.length} questions` : 'it'}</a></div>${stateLine(s)}`;
  const p = pick(x, qs.length), filled = (a, i) => i >= qs.length || a.options.size || a.text.trim(), ready = qs.length && (qs[0].many ? p.some((a, i) => i < qs.length && filled(a, i)) : p.every(filled)); x.asks = qs;
  const chips = (q, i) => q.options.map((o, k) => `<button class="btn chip2" aria-pressed="${p[i].options.has(k + 1)}" data-pick="${id}" data-q="${i}" data-k="${k + 1}" title="${h(o.label)}${o.description ? `. ${h(o.description)}` : ''}">${h(o.label)}</button>`).join('');
  const own = i => `<input class="own" data-own="${id}" data-q="${i}" placeholder="${qs[i].options.length ? 'or in your own words' : x.error ? 'go on' : x.copy ? 'Tell it when it is done' : x.tool === 'ExitPlanMode' ? 'Say yes, or what it should change' : 'Your answer'}" aria-label="Your own words" value="${h(p[i].text)}">${p[i].kept ? keptWords(p[i].kept, 'Your own words are kept').replace(/$/, ` <button class="link" data-ownback="${id}" data-q="${i}">Use them</button></p>`) : ''}${(x.error || tooLong(p[i].text)) && ahead(p[i].text)}`;
  const one = qs.length === 1 && how === 'DIRECT' && p[0].options.size === 1 && !p[0].text.trim() ? qs[0].options[[...p[0].options][0] - 1]?.label : '';
  const go = `<button class="btn main" data-send="${id}" ${ready ? '' : 'disabled'}>${h(qs[0]?.many && ready && p.filter((a, i) => i < qs.length && filled(a, i)).length < qs.length && how === 'DIRECT' ? `Send ${p.filter((a, i) => i < qs.length && filled(a, i)).length} of ${qs.length} answers` : one ? `Send "${one.length > 40 ? one.slice(0, 38) + '…' : one}"` : goText(x.id, w, 'Send'))}</button>${(ready || full) && how === 'CARRY' ? carryNote(w) : ''}`;
  if (!full) return `${goesTo(x)}<div class="actions">${copy}${qs.length ? chips(qs[0], 0) : ''}${ready ? go : ''}</div>${ready && qs[0].loose ? `<p class="fact">Sends: ${h(words(x, qs[0].many ? p : p[0]))}</p>` : ''}${stateLine(s)}`;
  return `${todo}${qs[0]?.many && qs.length > 1 ? '<p class="muted">You can decide only some of them now. Only those are sent.</p>' : ''}${qs.map((q, i) => `<div class="q">${q.question && q.question !== x.title ? `<p class="strong">${h(q.question)}</p>` : ''}${q.about ? `<p class="muted">${h(q.about)}${q.read?.path ? ` ${to(w.id, q.read, 'Read about it')}` : ''}</p>` : ''}${q.multiSelect ? '<p class="fact">You can choose more than one.</p>' : ''}${q.options.map((o, k) => `<div class="opt ${q.options.some(o => o.description) ? '' : 'short'}">${chips({ options: [o] }, i).replace('data-k="1"', `data-k="${k + 1}"`).replace(/aria-pressed="\w+"/, `aria-pressed="${p[i].options.has(k + 1)}"`)}<span class="muted">${h(o.description || '')}</span></div>`).join('')}${own(i)}</div>`).join('')}${goesTo(x)}<div class="actions">${copy}${go}</div>${ready && qs[0].loose && !(x.error && ahead(p[0].text)) ? `<p class="fact">Sends: ${h(words(x, qs[0].many ? p : p[0]))}</p>` : ''}${stateLine(s)}`;
}
/** How to stop what a session does: {button, about}. Its own turn can be interrupted. When only its subagents or commands still run, only the session itself can stop them, so the page offers the message for that. */
function stopping(w, cls) {
  const s = w.send?.stop, armed = sure.has(`stop:${w.id}:${w.turn}`), about = words => `<p class="muted small">${h(words)}</p>`;
  if (s?.can) return { button: `<button class="${cls}" data-stop="${h(w.id)}">${armed ? 'Yes, stop it now' : 'Stop what it does now'}</button>`, about: armed ? about('It stops in the middle of its step and waits for your next message. Commands in the background go on.') : '' };
  return s?.tell ? { button: `<button class="${cls}" data-tell="${h(w.id)}" data-words="${h(s.tell)}">Ask it to stop them</button>`, about: `<p class="muted small stays">${h(s.why)}</p>` } : { button: '', about: '' };
}
export const stopButton = (w, cls = 'btn') => { const s = stopping(w, cls); return w.send?.stop?.can ? `${stateLine(sent.get('stop:' + w.id))}${s.about}<button class="${cls}" data-stop="${h(w.id)}">${sure.has(`stop:${w.id}:${w.turn}`) ? 'Yes, stop it now' : 'Stop its session'}</button>` : stateLine(sent.get('stop:' + w.id)); };
const unsent = w => { const t = drafts.get(w.id)?.trim(), s = sent.get('msg:' + w.id); return !t ? '' : t === s?.text && s.state === 'REFUSED' ? '<p class="muted small">Your text is kept and stands here again when it can be sent.</p>' : pending(s) && t === s.text ? '' : keptWords(t, 'Your text is kept and was not sent') + '</p>'; };   // the field is not there now
const wayTo = w => `${w.send?.carry_on?.why || w.send?.why || 'It cannot be reached from here.'}${there(w, 'Write to it in')}`;
// It stands at the lower edge of the panel and grows upwards. So what a press adds comes above the button that was pressed.
export function messageBox(w) {
  const how = mode(w), k = 'msg:' + w.id, st = stopping(w, 'btn'), blocked = how === 'DIRECT' && !w.send.kinds.includes('MESSAGE'), head = '<section class="askbox"><h2 class="label">Tell the agent something</h2>';
  const stop = `${stateLine(sent.get('stop:' + w.id))}${st.about}${st.button && `<div class="actions">${st.button}</div>`}`;
  if (how === 'NONE' || blocked) return `${head}${stateLine(sent.get(k))}${unsent(w)}<p class="muted">${h(blocked ? 'It waits for an answer now.' : wayTo(w))}${blocked ? ' <button class="link" data-tobox>Go to the question</button>' : ''}</p>${openLine(w.send?.open)}${stop}</section>`;
  return `${head}${stateLine(sent.get(k))}${ahead(drafts.get(w.id))}${inBox(w)}<form data-msg="${h(w.id)}" class="askform"><input name="m" required data-draft="${h(w.id)}" autocomplete="off" placeholder="A message to this session" aria-label="A message to this session" value="${h(drafts.get(w.id) || '')}"><button class="btn">${h(goText(k, w, 'Send'))}</button></form>${how === 'CARRY' ? carryNote(w) : `<p class="muted small" title="${h(place(w))}">It arrives in this session.</p>`}${stateLine(sent.get(k)).includes('data-copy') ? '' : openLine(w.send.open)}${stop}</section>`;
}

/** The message box at the lower edge of a project and of a task. It says first what a press does when the session is open in an ordinary window. `name`: the receiver, when there are several. */
export function dockBox(w, pick, read_, question, name) {
  const how = mode(w), k = 'msg:' + w.id, s = sent.get(k), said = w.said && `<p class="lastsaid"><span class="label">It said, ${h(at(w.said.t))}</span> ${h(clean(w.said.text))}</p>`, mine = s?.text && `<p class="mine"><span class="label">You wrote${s.t ? ', ' + h(at(s.t)) : ''}</span> ${h(s.text)}</p>`, after = s?.t && w.said?.t > s.t, blocked = how === 'DIRECT' && !w.send.kinds.includes('MESSAGE');
  const row = how === 'NONE' || blocked ? `${unsent(w)}<p class="dockno">${blocked ? question || 'It waits for an answer first.' : h(wayTo(w))}</p>`
    : `${inBox(w)}<form data-msg="${h(w.id)}" class="dockform"><textarea name="m" rows="1" required data-draft="${h(w.id)}" placeholder="Write a message, then press Enter" aria-label="Message to the session">${h(drafts.get(w.id) || '')}</textarea><button class="btn main">${h(goText(k, w, name ? `Send to ${name.length > 32 ? name.slice(0, 31) + '…' : name}` : 'Send'))}</button></form>`;
  const st = stopping(w, 'link');
  // It stands at the lower edge and grows upwards: what comes and goes stands above the row of buttons, so that nothing moves while a button is pressed.
  return `${after ? '' : said || ''}${mine ? `${mine}${stateLine(s)}` : stateLine(s)}${after ? said : ''}${stateLine(sent.get('stop:' + w.id))}${how === 'CARRY' && !blocked ? carryNote(w) : ''}${how === 'NONE' || blocked ? '' : ahead(drafts.get(w.id))}${st.about}<p class="cnote" data-key="cnote" data-slot="cnote" role="status"></p><div class="dockwho">${pick}<span class="dockdo">${st.button}${read_}</span></div>${row}`;
}
/** The owner chose another session for the text in the box: the text goes along. False when that session has a text of its own, and then each one keeps its text. */
export function moveDraft(from, to) {
  const t = drafts.get(from); if (from === to || !t?.trim() || pending(sent.get('msg:' + from)) && t.trim() === sent.get('msg:' + from).text) return true;   // that one is being sent already
  if (drafts.get(to)?.trim()) return false; drafts.delete(from); drafts.set(to, t); return true;
}
/** Does this field hold words that were not in the last press on Send? */
export const unsaid = f => f.dataset.draft ? !!f.value.trim() && f.value.trim() !== sent.get('msg:' + f.dataset.draft)?.text : !!f.dataset.own && !!f.value.trim() && !sent.has(f.dataset.own);
export const drafted = id => !!drafts.get(id)?.trim();
document.addEventListener('keydown', e => { if (e.repeat && e.key === 'Enter' && !e.shiftKey && e.target.closest?.('button, [data-msg], [data-own]')) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);   // a held key is one press
document.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.shiftKey || e.isComposing || !e.target.matches?.('.dockform textarea')) return; e.preventDefault(); e.target.form.requestSubmit(); });

const seen = (s, carry) => !carry ? s : { ...s, carry, state: s.state === 'STARTING' || (s.state === 'RUNNING' && s.message?.state === 'SENDING') ? 'SENDING' : s.state === 'RUNNING' ? s.message?.state || 'DELIVERED' : s.state, why: s.message?.why || s.why };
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
  const x = needs.get(id)?.[0], p = picks.get(id), said = p && x ? p.map((a, i) => [...a.options].map(k => (x.questions || x.asks)?.[i]?.options?.[k - 1]?.label || x.options?.[k - 1]?.label).concat(a.text.trim()).filter(Boolean).join('. ')).filter(Boolean).join('; ') : '', s = sent.get(id);
  return `${s && s.state !== 'SENDING' ? stateLine(s) : ''}${said ? `<p class="muted">You had chosen: ${h(said)} <button class="link small" data-copy="${h(said)}">Copy</button></p>` : ''}${(p || []).map(a => a.kept ? keptWords(a.kept, 'You had also written') + '</p>' : '').join('')}`;
}
// A long list of questions becomes one line when it was sent, and the page is suddenly much shorter. Then what became of it must not stand out of sight.
function comeInto(key) { const c = document.querySelector(`[data-need="${CSS.escape(key)}"]`), e = c?.querySelector('[role=status]') || c, r = e?.getBoundingClientRect(); if (r && (r.bottom < 0 || r.top > innerHeight)) e.scrollIntoView({ block: 'center' }); }
async function send(key, w, body, carry, path = '/do/send') {
  const old = sent.get(key), text = body.text || carry?.text;
  if (pending(old)) { if (key.startsWith('msg:') && text !== old.text && !old.more) { sent.set(key, { ...old, more: true }); again(); } return; }
  const go = path === '/do/send' && mode(w) === 'CARRY', running = go && w.send.carry_on.running;
  if (running && !twice(key)) return; sure.delete(key);
  const id = crypto.randomUUID(), who = w.pid ? { pid: w.pid, procStart: w.proc } : {}, mine = key.startsWith('msg:') ? { text, t: now() } : { said: 'allow' in body ? body.allow ? 'You allowed it.' : 'You said no.' : `You answered: ${(body.text || (body.answers || []).map((a, i) => [...a.options.map(k => needs.get(key)?.[0].questions?.[i]?.options?.[k - 1]?.label), a.text].filter(Boolean).join('. ')).filter(Boolean).join('; ')).replace(/^About "[^"]*": /, '')}` };
  sent.set(key, { ...mine, mine, id, key, carry: go, state: 'SENDING' }); for (const k of ['msg:' + w.id, 'stop:' + w.id]) if (k !== key && !pending(sent.get(k))) sent.delete(k); again();   // the result of an older press would stand beside the new one
  became(sent, key, id, await act(go ? '/do/carry-on' : path, { id, work: w.id, ...who, ...(go ? { ...carry, ...(running ? { even_if_running: true } : {}) } : body) }).then(s => seen(s, go), failed)); follow(sent, key);
}
/** What an error says about a press. Only a refusal proves that nothing was done. */
const failed = e => !e.status ? { state: 'NO_ANSWER' } : e.status === 500 ? { state: 'UNKNOWN', why: e.message } : { state: 'REFUSED', why: e.message };
const phase = s => s.state === 'STARTING' || s.state === 'RUNNING' && s.message?.state === 'SENDING' ? 'SENDING' : s.state, PAUSE = { SENDING: 500, NO_ANSWER: 1500, UNKNOWN: 6000, ASKS_FIRST: 6000 };   // the other states are final. A proof can come late
/** Asks what became of a press until that is known, also after a reload and after a restart of Agentview. It is only asked for by its id, and never sent again. */
async function follow(list, key) {
  const id = list.get(key)?.id;
  for (let late = 0; list.get(key)?.id === id;) {   // a newer press has taken its place otherwise
    const s = list.get(key), p = phase(s); if (!PAUSE[p] || PAUSE[p] === 6000 && list !== starts && ++late > 20) return;
    await new Promise(r => setTimeout(r, PAUSE[p])); became(list, key, id, await read('/read/sending', { id }).then(x => seen(x, s.carry), e => e.status === 404 ? { state: 'REFUSED', why: 'It did not reach Agentview. Send it again.' } : failed(e.status ? { status: 500, message: e.message } : e)));
  }
}
function became(list, key, id, s) {
  const old = list.get(key); if (old?.id !== id || old.state === s.state && (old.why || null) === (s.why || null) && old.message?.state === s.message?.state) return;
  if (list === starts) return began(key, { ...old, ...s, text: old.text, id });
  if (s.state === 'REFUSED' && !/^(msg|stop):/.test(key)) { refused.add(key); looks.delete(key); }
  sent.set(key, { ...s, ...old.mine, mine: old.mine, id, key, carry: old.carry });
  if (s.state === 'DELIVERED') { document.dispatchEvent(new Event('arrived')); picks.delete(key); const w = key.slice(4); if (key.startsWith('msg:') && drafts.get(w)?.trim() === old.text) drafts.delete(w); }   // what was typed since then stays
  if (s.state === 'REFUSED') document.dispatchEvent(new Event('refused'));   // something is not as the page showed it
  again(); if (old.state === 'SENDING') setTimeout(comeInto, 80, key);
}

// ---------- a new session ----------
export const starts = new Kept('starts'), first = new Kept('first');   // project -> the last start asked for here: {id, state, text, folder, ...}; project -> what is typed for the next one
const began = (pid, s) => { starts.set(pid, s); if (s.state === 'RUNNING' && s.message?.state === 'DELIVERED' && first.get(pid)?.trim() === s.text) first.delete(pid);
  if (s.state === 'RUNNING' && s.work && s.text && (!s.message || ['REFUSED', 'FAILED'].includes(s.message.state)) && !s.moved) { starts.set(pid, { ...s, moved: true }); if (!drafted(s.work)) drafts.set(s.work, s.text); first.delete(pid); } again(); };   // the text that did not go out stands in the message box of the new session
export async function start(pid, text, at_) {
  if (pending({ state: starts.has(pid) && phase(starts.get(pid)) })) return; const id = crypto.randomUUID(); began(pid, { id, state: 'STARTING', text, folder: at_.folder });
  became(starts, pid, id, await act('/do/start', { id, folder: at_.folder, machine: at_.machine, text }).catch(failed)); follow(starts, pid);
}
setTimeout(() => { for (const list of [sent, starts]) for (const k of list.keys()) follow(list, k); });   // what was on its way when the page was loaded again
const words = (x, p) => x.asks?.[0]?.many ? x.asks.map((q, i) => [q.question, [...(p[i]?.options || [])].map(k => q.options[k - 1]?.label).concat(p[i]?.text.trim() || []).filter(Boolean).join('. ')]).filter(a => a[1]).map(([q, a]) => `${q.replace(/[.?]$/, '')}: ${a}`).join('\n') : `${x.kind === 'READY' || x.error || !x.title ? '' : `About "${x.title}": `}${[...p.options].map(k => x.options[k - 1]?.label).filter(Boolean).concat(p.text.trim() || []).join('. ')}`;   // the message for a question that was asked in plain text
/** Sends what stands in the box now. replace: the mark of a text in the input line of the session that may go. */
function message(w, replace) { const k = 'msg:' + w.id, text = drafts.get(w.id)?.trim() || replace && sent.get(k)?.text; if (text && !tooLong(text)) send(k, w, { kind: 'MESSAGE', text, ...(replace && { replace }) }, { text }); }
function answer(x, w, replace) {
  const p = picks.get(x.id); if (!p || p.some(a => tooLong(a.text))) return;
  if (x.questions?.length) { const answers = p.slice(0, x.questions.length).map(a => ({ options: [...a.options], text: a.text.trim() || null })); return send(x.id, w, { kind: p.some(a => a.text.trim()) ? 'TEXT' : 'OPTION', answers, ...ref(x) }, { answer: { n: x.n, agent: x.agent || '', answers } }); }
  const text = words(x, x.asks?.[0]?.many ? p : p[0]), left = undecided(x, p), of = x.error ? {} : { n: x.n, question: x.title }; left ? rest.set(x.id, left) : rest.delete(x.id);   // after an error nothing was asked, so it is an ordinary message
  send(x.id, w, { kind: 'MESSAGE', text, ...of, ...(replace && { replace }) }, { ...(x.blocks && !x.error ? { answer: { text } } : { text }), ...of });
}
const workAt = id => S.P.works.find(w => w.id === id) || S.gone.get(id);
const ref = x => x.mark ? { mark: x.mark } : { n: x.n, agent: x.agent || '' };
document.addEventListener('focusin', e => { const f = e.target; if (f.matches?.('input:not([type]), input[type=text], textarea') && f.value && !f.selectionStart && !f.selectionEnd) f.setSelectionRange(f.value.length, f.value.length); });   // typing goes on behind what was typed before
document.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || !e.target.dataset?.own) return; e.preventDefault(); document.querySelector(`[data-send="${CSS.escape(e.target.dataset.own)}"]:not([disabled])`)?.click(); });
document.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset, [x, w] = needs.get(d.pick || d.send || d.allow || d.deny) || [];
  if ('tobox' in d) { const q = document.querySelector('.needbox:not(.ready)'); q?.scrollIntoView({ block: 'center' }); q?.querySelector('button, input')?.focus({ preventScroll: true }); return; }
  if (d.stop) { const w = workAt(d.stop), k = 'stop:' + d.stop, now_ = `${k}:${w.turn}`, fresh = !sure.has(now_); if (!twice(now_)) { if (fresh) setTimeout(() => { if (sure.delete(now_)) again(); }, 60_000); return; } sure.delete(now_); return send(k, w, {}, null, '/do/stop-turn'); }
  if (d.tell) { const old = drafts.get(d.tell)?.trim() || ''; if (!old.includes(d.words)) drafts.set(d.tell, `${old} ${d.words}`.trim()); if (!pending(sent.get('msg:' + d.tell))) sent.delete('msg:' + d.tell); again(); return 'side' in d ? null : document.querySelector(`[data-draft="${CSS.escape(d.tell)}"]`)?.focus(); }   // the words stand in the box, and nothing is sent before Send
  if (d.ownback) { const x = needs.get(d.ownback)?.[0], a = x && pick(x, +d.q + 1)[+d.q]; if (!a) return; [a.text, a.kept] = [a.kept, a.text]; a.options.clear(); picks.save(); return again(); }
  if (d.replace) { const held = sent.get(d.replace)?.held, [y, v] = needs.get(d.replace) || []; if (held) d.replace.startsWith('msg:') ? message(workAt(d.replace.slice(4)), held.mark) : y && answer(y, v, held.mark); return; }
  if (!x) return;
  if (d.pick) {
    const q = x.questions?.[+d.q], a = pick(x, +d.q + 1)[+d.q], k = +d.k, had = a.options.has(k);
    if (had && !e.detail && !q?.multiSelect) return document.querySelector(`[data-send="${CSS.escape(d.pick)}"]:not([disabled])`)?.focus();   // Enter on what is chosen already goes on to the button, and does not take the choice back
    if (!q?.multiSelect) { a.options.clear(); if (!had) { a.kept = a.text.trim() ? a.text : a.kept; a.text = ''; } else if (a.kept && !a.text) { a.text = a.kept; a.kept = ''; } } had ? a.options.delete(k) : a.options.add(k); picks.save(); again();   // one answer counts, and own words are only put aside
  } else if (d.allow || d.deny) send(x.id, w, { kind: 'PERMISSION', allow: !!d.allow, ...ref(x) }, { answer: { n: x.n, agent: x.agent || '', allow: !!d.allow } });
  else if (d.send) answer(x, w);
});
document.addEventListener('input', e => {
  const d = e.target.dataset; if (d.draft) { const was = ahead(drafts.get(d.draft)); drafts.set(d.draft, e.target.value); const s = sent.get('msg:' + d.draft); if (s?.state === 'DELIVERED') { sent.delete('msg:' + d.draft); e.target.closest('.askbox')?.querySelector('.good[role=status]')?.remove(); } if (ahead(e.target.value) !== was) again(); }   // that was the message before this one
  if (d.own) { const [x] = needs.get(d.own), a = pick(x, +d.q + 1)[+d.q]; a.text = e.target.value; if (!x.questions?.[+d.q]?.multiSelect && a.text) a.options.clear(); picks.save(); again(); }
});
document.addEventListener('submit', e => { const f = e.target.closest('[data-msg]'); if (!f) return; e.preventDefault(); drafts.set(f.dataset.msg, new FormData(f).get('m')); const w = workAt(f.dataset.msg); if (w) message(w); });
