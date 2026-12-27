// The page of a task in a tab that nobody looks at. test_light.py counts how often it asks for the task.
import { createRequire } from 'module'; import { createInterface } from 'readline';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const [url, hash] = process.argv.slice(2), lines = createInterface({ input: process.stdin })[Symbol.asyncIterator](), DO = async w => { console.log('DO ' + w); return +(await lines.next()).value; };
let bad = 0; const check = (what, ok, got = '') => { if (!ok) { bad++; console.log('WRONG', what, got); } };
const b = await chromium.launch(), c = await b.newContext(), p = await c.newPage(); p.setDefaultTimeout(6000); p.on('pageerror', e => check('no error', false, String(e)));
await p.addInitScript(() => { let h = false; Object.defineProperty(document, 'hidden', { get: () => h }); Object.defineProperty(document, 'visibilityState', { get: () => h ? 'hidden' : 'visible' }); window.hide = x => { h = x; document.dispatchEvent(new Event('visibilitychange')); }; });
const rest = ms => p.waitForTimeout(ms), title = () => p.title();
await p.goto(url + hash); await p.waitForSelector('.walk'); await rest(1500); const open = await DO('count'); check('an open page asks', open > 0, open);
await DO('work 8'); await rest(2500); const seen = await DO('count'); check('again when its task changed', seen > open, [open, seen]);
await p.evaluate(() => hide(true)); for (const i of [9, 10, 11]) { await DO('work ' + i); await rest(1500); } const hidden = await DO('count'); check('a hidden page asks for nothing', hidden === seen, [seen, hidden]);
await DO('asks'); await rest(3000); check('its tab still says that something waits', /^\(1\) /.test(await title()), await title()); check('and only once', !/\) \(/.test(await title()));
await p.evaluate(() => hide(false)); await rest(1500); check('when it is looked at, it is new', /Which rose/.test(await p.innerText('body'))); check('and it asked', await DO('count') > hidden);
await b.close(); process.exit(bad ? 1 : 0);
