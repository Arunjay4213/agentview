// Opens every page and panel of the demo, unfolds what can be unfolded, and reads the font of every text. "DO word" asks for the next event of the story.
import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const SIZES = [28, 20, 15, 13], CODE = 'pre, code, .box, .ln, .lines, .code, #ruler, .diff';   // the only places for the mono font
const url = process.argv[2], b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1683, height: 970 }, reducedMotion: 'reduce', timezoneId: 'America/Chicago' }), found = new Set(); let texts = 0, pages = 0;
p.setDefaultTimeout(8000); p.on('pageerror', e => found.add(`error in the page: ${e}`));

/** Runs in the page. */
function fonts([SIZES, CODE]) {
  const out = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), seen = e => e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest('.heard, .skip, noscript, script'); let n = 0;
  const name = e => `${e.nodeName.toLowerCase()}${e.id ? '#' + e.id : e.classList[0] ? '.' + e.classList[0] : ''} "${(e.innerText || e.value || e.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 50)}"`;
  const one = (e, s = getComputedStyle(e)) => { n++; const px = parseFloat(s.fontSize), mono = /^"?Geist Mono/.test(s.fontFamily), code = !!e.closest(CODE); if (!SIZES.some(x => Math.abs(x - px) < .01)) out.push(`${px} px: ${name(e)}`); if (mono && !code) out.push(`the mono font outside of code: ${name(e)}`); if (code && px < 13) out.push(`code smaller than 13 px: ${name(e)}`); };
  for (let t; (t = walk.nextNode());) if (t.data.trim() && seen(t.parentElement)) one(t.parentElement);
  for (const e of document.querySelectorAll('input, textarea, select')) if (seen(e)) one(e);
  for (const e of document.querySelectorAll('button, a, summary, label, h1, h2, h3, .label, .counts li')) if (seen(e) && !e.closest(CODE) && /(^|[\s(+-])0(?![\d.,:%\w/-])/.test(e.innerText.trim())) out.push(`a zero is shown: ${name(e)}`);
  return { out, n };
}
const still = async () => { let was = ''; for (let i = 0; i < 50; i++) { const is = await p.evaluate(() => `${document.body.innerText.length}/${document.documentElement.scrollHeight}/${/Reading the|Opening\.|Looking through/.test(document.body.innerText)}`); if (is === was && /false$/.test(is)) return; was = is; await p.waitForTimeout(100); } };
async function look(where) { await still(); const r = await p.evaluate(fonts, [SIZES, CODE]); pages++; texts += r.n; if (!r.n) found.add(`${where}: no text`); for (const x of r.out) found.add(`${where}: ${x}`); }
/** Presses everything that unfolds something in this part of the page, one after the other, also what comes out of it. */
async function unfold(part, most = 40) {
  for (let i = 0; i < most; i++) {
    const did = await p.evaluate(([part, words]) => { window.pressed ||= new Set(); for (const e of document.querySelectorAll(part)) { if (e.nodeName === 'DETAILS') { if (!e.open) { e.open = true; return true; } continue; } const k = location.hash + (e.dataset.pic || e.dataset.open || e.dataset.proof || e.dataset.diff || e.dataset.answer || e.dataset.edits); if (e.checkVisibility() && !pressed.has(k)) { pressed.add(k); e.click(); return true; } } return false; }, [part]);
    if (!did) return; await p.waitForTimeout(60);
  }
}
const go = async hash => { await p.evaluate(h => { document.querySelector('#toast').hidden = true; location.hash = h; }, hash || '#'); await still(); };
const MORE = '[data-open], [data-proof]:not([aria-expanded=true]), [data-diff], [data-answer], details', INSIDE = s => MORE.split(', ').map(x => `${s} ${x}`).join(', ');
try {
  await p.goto(url); await p.locator('.foot').waitFor(); await p.evaluate(() => document.fonts.ready);
  const P = await p.evaluate(async () => (await import('/common.js')).S.P.projects.map(x => ({ pid: x.pid, name: x.name, tasks: x.tasks.map(t => t.id), leads: Object.keys(x.leads), agents: Object.keys(x.agents) })));
  await look('all projects');
  for (const x of P) {
    for (const part of ['', '/talk', '/code', '/team']) { await go(`#${x.pid}${part}`); await unfold(INSIDE('#main')); await look(`${x.name}${part}`); }
    for (const t of x.tasks) { await go(`#${x.pid}/${t}`); await unfold(INSIDE('#main'), 12); await look(`${x.name}, a task`); await go(`#${x.pid}/${t}/code`); if (t === x.tasks[0]) { await unfold('#picture [data-pic]:is([data-pic^="fold:"], [data-pic^="rest:"], [data-pic^="users:"], [data-pic^="steps:"], [data-pic^="who:"], [data-pic="support"], [data-pic="worth"], [data-pic^="name:"]):not([aria-expanded=true])', 24); } await look(`${x.name}, the code of a task`); }
    for (const l of x.leads) { await go(`#${x.pid}~lead:${l}`); await unfold(INSIDE('#side')); await look(`${x.name}, a session`); }
    for (const a of x.agents.slice(0, 4)) { await go(`#${x.pid}~agent:${a}`); await unfold(INSIDE('#side')); await look(`${x.name}, a subagent`); }
    await go(`#${x.pid}~new`); await look(`${x.name}, a new session`);
  }
  // one piece side by side, with real presses
  const K = P.find(x => x.name === 'Kettle & Leaf'); await go(`#${K.pid}/${K.tasks[0]}/code`); for (const t of K.tasks) { await go(`#${K.pid}/${t}/code`); const pair = p.locator('[data-pic^="pair:"]').first(); if (!await pair.count()) continue; await pair.click(); await p.locator('#pair .two').first().waitFor(); await look('side by side'); await p.keyboard.press('Escape'); await p.locator('#pair').waitFor({ state: 'hidden' }); break; }
  // the reader: a file, a folder and a record
  await go(`#${K.pid}~lead:vouchers`); await unfold(INSIDE('#side')); const links = await p.locator('#side [data-thing]').evaluateAll(l => { const kinds = {}; l.forEach((e, i) => { const x = JSON.parse(e.dataset.thing)[1]; kinds[x.path ? /\/$/.test(x.path) ? 'folder' : x.path.split('.').pop() : Object.keys(x)[0]] ??= i; }); return Object.entries(kinds); });
  if (links.length < 3) found.add(`the reader: only ${links.length} kinds of links`); for (const [kind, i] of links) { await p.locator('#side [data-thing]').nth(i).evaluate(e => e.click()); await p.locator('#reader header').waitFor(); await unfold('#reader [data-edits], #reader [data-diff]', 6); await look(`the reader, ${kind}`); await p.keyboard.press('Escape'); await p.locator('#reader').waitFor({ state: 'hidden' }); }
  await go('#~news'); await unfold(INSIDE('#side')); await look('what is new'); await go('#~ask'); await look('ask'); await p.locator('.sugg button').first().click(); await p.locator('#side [data-answer]').waitFor(); await unfold('#side [data-answer]'); await look('an answer');
  await go(`#${K.pid}`); await p.locator('[data-wrong]').click(); await p.locator('.title h1').click(); await p.locator('#toast [data-undo]').waitFor(); await look('marked as wrong'); await go('#~set'); await p.locator('.wrongs li').waitFor(); await look('settings');
  // what is offered while the page is open says how many, and never zero
  await go(`#${K.pid}`); await p.mouse.move(700, 300); console.log('DO level_asks'); await p.waitForFunction(() => !document.getElementById('fresh').hidden); await look('a new question'); const says = await p.innerText('#fresh'); if (says !== 'Show 1 new question in Snail Mail') found.add(`the button for what is new says "${says}"`);
} catch (e) { found.add(`could not go on: ${String(e).replace(/\s+/g, ' ').slice(0, 300)}`); }
await b.close(); for (const x of [...found].slice(0, 60)) console.log('WRONG', x); console.log(`${pages} pages and panels, ${texts} texts`);
