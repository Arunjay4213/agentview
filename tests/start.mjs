import { createRequire } from 'module';
import { createInterface } from 'readline';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const [url, pictures] = process.argv.slice(2), b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1366, height: 768 } }); p.setDefaultTimeout(15000); let n = 0;
const kept = async () => { const t = await p.locator('textarea').first().inputValue(); if (t !== 'Make it round') throw new Error(`The field holds: ${t}`); };
const has = (where, t) => p.locator(where, { hasText: t }).first().waitFor(), gone = (where, t) => p.locator(where, { hasText: t }).first().waitFor({ state: 'detached' });
const STEPS = {
  'the page starts': async () => { await p.goto(url); await has('#main', 'Agentview is still starting.'); },
  'box starts for the first time': () => has('body', 'box is still starting'),
  'soap is there': async () => { await has('#main', 'soap'); await gone('body', 'still starting'); await gone('body', 'answers too slowly'); },
  'box starts again': async () => { await has('body', 'box is still starting'); await has('#main', 'soap'); await gone('body', 'does not answer'); },
  'box is busy': async () => { await has('body', 'box answers too slowly now'); await has('#main', 'soap'); },
  'its code waits': async () => { await p.locator('#main a, #main button', { hasText: /^Code$/ }).first().click(); await p.locator('.dock', { hasText: 'box is still starting.' }).waitFor(); await p.locator('#main a', { hasText: /^soap$/ }).first().click(); await has('#main', 'box is still starting'); },
  'its code comes': () => has('#main', 'bubbles.py'),
  'the owner writes': async () => { await p.goto(url); await p.locator('#main button, #main a', { hasText: /^Message$/ }).first().click(); await p.locator('textarea').first().fill('Make it round'); },
  'box is off, and the words stay': async () => { await p.locator('body', { hasText: /box (is off|does not answer)/ }).waitFor({ timeout: 4000 }); await kept(); },
  'box is back, and the words stay': async () => { await p.locator('body', { hasText: /box (is off|does not answer)/ }).waitFor({ state: 'detached', timeout: 4000 }); await kept(); },
  'box is being asked': async () => { await p.goto('about:blank'); await p.goto(url); await p.locator('h1', { hasText: 'box is being asked' }).waitFor(); },
  'the page starts again': async () => { await has('#notice', /Agentview is still starting\. This is the picture from \d+:\d\d/); await has('#main', 'soap'); },
};
for await (const step of createInterface({ input: process.stdin })) {
  let said = 'ok'; try { await STEPS[step](); } catch (e) { said = `${e.message.split('\n')[0]} The page: ${(await p.innerText('body')).replace(/\s*\n\s*/g, ' / ').slice(0, 500)}`; }
  if (pictures) await p.screenshot({ path: `${pictures}-${++n}.png` }); console.log(said);
}
await b.close();
