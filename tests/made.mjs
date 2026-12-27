// Opens the pages of test_made.py one after the other. What arrives outside is counted there.
import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const at = process.argv[2]; let bad = 0; const check = (what, got, right) => { if (JSON.stringify(got) !== JSON.stringify(right)) { bad++; console.log('WRONG', what, JSON.stringify(got), 'should be', JSON.stringify(right)); } };
const b = await chromium.launch(), c = await b.newContext(), errors = [];
const open = async name => { const p = await c.newPage(); p.setDefaultTimeout(5000); p.on('pageerror', e => errors.push(`${name}: ${e}`)); await p.goto(at + name); await p.waitForTimeout(400); return [p, p.frames().find(f => /\/made\//.test(f.url()))]; };
const [g, f] = await open('good.html'); await g.waitForTimeout(500);
check('styles, programs, modules, memory and pictures work', await f.evaluate(() => [getComputedStyle(document.querySelector('h1')).color, p.textContent, document.querySelector('img').naturalWidth]), ['rgb(1, 2, 3)', 'moduleplus'.replace('plus', '1') + 'ena1CSS1Compat', 90]);
check('and nothing is said about missing parts', await g.innerText('#out'), '');
const [r, rf] = await open('reads.html'); check('no other file is read', await rf.innerText('#p'), 'closed'); check('and the line above says so', await r.innerText('#out'), 'It wanted to read config.py, which is not allowed here. So a part of it can be missing.');
const [n, nf] = await open('next.html'); await nf.click('a'); await n.waitForTimeout(600); check('a page beside it opens', await n.frames().find(f => /second/.test(f.url()))?.innerText('h1'), 'Second');
const [v, vf] = await open('svg.html'); await vf.click('a').catch(() => {}); await v.waitForTimeout(600);
const [, cf] = await open('closed.html'); check('what stands in a closed shadow root is shown, without its frame', await cf.evaluate(() => [h.shadowRoot?.querySelector('b').checkVisibility(), h.shadowRoot?.querySelectorAll('iframe').length]), [true, 0]);
const [, bf] = await open('between.html'); check('also when the root comes later, and in a root inside of a root', await bf.evaluate(() => { const r = h.shadowRoot, d = r?.querySelector('#d')?.shadowRoot; return [r?.querySelector('b').checkVisibility(), d?.querySelector('i').checkVisibility(), (r?.querySelectorAll('iframe').length || 0) + (d?.querySelectorAll('iframe').length || 0)]; }), [true, true, 0]);
const [, mf] = await open('early-root.html'); check('the program of a page finds its root', await mf.title(), 'inside');
const [, wf] = await open('write.html'); check('a page can still write into itself', await wf.evaluate(() => [...document.querySelectorAll('#u > li')].map(e => e.textContent)), ['one', 'two']);
for (const x of ['itself', 'comment', 'early', 'srcdoc', 'blob', 'shadow', 'template', 'unsafe', 'copy', ...['ITER', 'KIND', 'ADDED', 'HAS', 'WATCH', 'FILTER'].map(x => 'trick-' + x)]) await open(x + '.html');
await g.waitForTimeout(3000); check('no errors', errors, []); await b.close(); process.exit(bad ? 1 : 0);
