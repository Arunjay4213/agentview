// asked.mjs ROOT PORT open|no|yes: the question about the small model, in the browser. "open" goes everywhere and does not answer.
import { createRequire } from 'module'; const [root, port, part] = process.argv.slice(2), { chromium } = createRequire(root + '/tools/shot/')('playwright-core');
const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1366, height: 768 } }); p.setDefaultTimeout(9000); let bad = 0; const errors = []; p.on('pageerror', e => errors.push(String(e)));
const ok = (w, x, got = '') => { console.log(x ? 'ok   ' : 'WRONG', w, x ? '' : JSON.stringify(got).slice(0, 400)); if (!x) bad++; }, url = `http://127.0.0.1:${port}/`, Q = 'May a small model of your Claude plan write the short sentences? It gets parts of your sessions.', card = p.locator('#main .mayi');
try {
  await p.goto(url); await p.locator('.tile').first().waitFor(); await card.waitFor(); ok('the question stands on the first page', (await card.locator('p').innerText()) === Q, await card.innerText()); ok('with two answers', (await card.locator('button').allInnerTexts()).join('|') === 'Yes|No, only the records', await card.innerText());
  const box = await card.boundingBox(); ok('it is in view and above the projects', box.y + box.height < 768 && box.y < (await p.locator('.tile').first().boundingBox()).y, box);
  if (part === 'open') {
    await p.setViewportSize({ width: 400, height: 800 }); ok('on a phone nothing is wider than the window', await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await p.setViewportSize({ width: 1366, height: 768 });
    await p.locator('#top [data-side=ask], #top button, #top a').filter({ hasText: /^Ask$/ }).first().click(); const side = p.locator('#side .mayi'); await side.waitFor(); ok('"Ask" shows the question and no field', await p.locator('#side textarea').count() === 0, await p.locator('#side').innerText()); await p.keyboard.press('Escape');
    await p.locator('#top button, #top a').filter({ hasText: /^Settings$/ }).first().click(); await p.locator('#side .sets').first().waitFor(); ok('"Settings" says that nobody has answered', /not before you say so/.test(await p.locator('#side').innerText()), await p.locator('#side').innerText()); await p.keyboard.press('Escape');
    for (const i of [0, 1]) { await p.goto(url); await p.locator('.tile h2 a').nth(i).click(); await p.locator('.tabs').waitFor(); const t = await p.locator('#main').innerText(); ok('a project says why its tasks have no names', !/being named/.test(t), t); await p.locator('.tabs a', { hasText: 'Code' }).first().click(); await p.waitForTimeout(1500); await p.goBack(); await p.locator('.tabs a', { hasText: 'Sessions' }).first().click(); await p.waitForTimeout(500); }
    await p.goto(url); ok('it still asks', await card.waitFor().then(() => true, () => false));
  } else {
    await card.locator('button', { hasText: part === 'yes' ? /^Yes$/ : /^No/ }).click(); ok('the question goes', await card.waitFor({ state: 'detached' }).then(() => true, () => false)); ok('the page says what is so now', /You can change this in Settings/.test(await p.locator('#toast').innerText()), await p.locator('#toast').innerText()); await p.reload(); await p.locator('.tile').first().waitFor(); ok('and does not come back', await card.count() === 0);
    await p.locator('#top button, #top a').filter({ hasText: /^Settings$/ }).first().click(); await p.locator('#side .sets').first().waitFor(); const t = await p.locator('#side').innerText(); ok('Settings shows the answer', part === 'yes' ? /short sentences: yes/.test(t) : /short sentences: no\b/.test(t), t);
  }
  ok('no error in the page', !errors.length, errors);
} catch (e) { ok(part, false, String(e).split('\n').slice(0, 4).join(' ')); }
await b.close(); process.exit(bad ? 1 : 0);
