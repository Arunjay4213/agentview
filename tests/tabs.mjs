// Eight open pages at once. A browser allows six connections to one address: with one lasting connection for each page the seventh would never load.
import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const url = process.argv[2], check = (what, ok, got = '') => { if (!ok) { bad++; console.log('WRONG', what, got); } }; let bad = 0; const errors = [];
const b = await chromium.launch(), c = await b.newContext(), tabs = [], shows = p => p.locator('.tile h2').first().innerText({ timeout: 6000 }).catch(() => 'nothing');
for (let i = 1; i <= 8; i++) { const p = await c.newPage(); p.on('pageerror', e => errors.push(String(e))); p.setDefaultTimeout(6000); tabs.push(p); await p.goto(url, { timeout: 6000 }).catch(() => {}); const s = await shows(p); check(`page ${i} of 8 shows the projects`, /garden/.test(s), s); if (bad) break; }
if (!bad) {
  console.log('DO change'); await tabs[0].waitForTimeout(4000); for (const [i, p] of tabs.entries()) check(`page ${i + 1} has the news`, /tulips/.test(await p.evaluate(async () => JSON.stringify((await import('/state.js')).page.live))));
  for (const p of tabs.slice(0, 7)) await p.close(); console.log('DO again'); await tabs[7].waitForTimeout(4000); check('the last one goes on alone', /lilies/.test(await tabs[7].evaluate(async () => JSON.stringify((await import('/state.js')).page.live))));
  console.log('DO stop'); await tabs[7].waitForTimeout(3000); check('it says that the link is lost', /not answer|lost|not running|connect/i.test(await tabs[7].innerText('#notice').catch(() => '')), await tabs[7].innerText('#notice').catch(() => 'no notice'));
  console.log('DO start'); await tabs[7].waitForTimeout(8000); check('and comes back by itself', !await tabs[7].locator('#notice').isVisible() && /roses again/.test(await tabs[7].evaluate(async () => JSON.stringify((await import('/state.js')).page.live))), await tabs[7].innerText('#notice').catch(() => ''));
}
check('no errors in the page', !errors.length, errors.join(' | ')); console.log(bad ? `tabs: ${bad} wrong` : 'tabs: all right'); await b.close(); process.exit(bad ? 1 : 0);
