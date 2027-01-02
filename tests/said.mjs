// What test_said.py drives: does the page say only what is true? "DO word" asks for the next event of the story of the demo.
import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const [url, part] = process.argv.slice(2), b = await chromium.launch(), errors = [], check = (what, ok, got = '') => { if (!ok) console.log('WRONG', `${part}: ${what}`, String(got).replace(/\n+/g, ' / ').slice(0, 400)); }, DO = x => console.log('DO ' + x);
const p = await b.newPage({ viewport: { width: 1440, height: 900 } }); p.on('pageerror', e => errors.push(String(e))); p.setDefaultTimeout(10000);
const txt = s => p.innerText(s).catch(() => 'nothing'), tile = n => p.locator('.tile', { hasText: n }), until = (f, a) => p.waitForFunction(f, a, { timeout: 10000 }).then(() => true, () => false), home = async () => { await p.goto(url + '#'); await p.locator('.tile').first().waitFor(); };
const PARTS = {
  async demo() {
    // "Message" on the card of a project leads to the session that waits
    DO('level_asks'); await tile('Snail Mail').locator('.ask', { hasText: 'level 7' }).waitFor(); await tile('Snail Mail').locator('[data-dock]').click(); await p.locator('.dock').waitFor();
    check('the conversation of the session that waits opens', await until(() => /Answer the question above/.test(document.querySelector('.dock')?.innerText) && /level 7/.test(document.querySelector('#main .need')?.innerText)), await txt('.dock'));
    // a question that was put away has its line on the page of its project too
    await home(); await tile('Ride Diary').locator('.askrow', { hasText: 'test database' }).locator('[data-dismiss]').click(); await tile('Ride Diary').locator('h2 a').click(); await p.locator('.dock').waitFor(); check('the way back stands on the page of the project', /1 question put away\. Show it/.test(await txt('main')), await txt('main'));
    await p.locator('[data-showput]').click(); check('and brings it back', await until(() => /Start the test database/.test(document.querySelector('.ask')?.innerText)), await txt('main'));
    // a stop is no message, and it says what goes on
    await p.locator('.dock [data-stop]').click(); check('what is stopped, and what is not', await until(() => /The session ".+" stops in the middle of its step.*Subagents and commands in the background go on\./.test(document.querySelector('.dock').innerText)), await txt('.dock'));
    await p.waitForTimeout(900); await p.locator('.dock [data-stop]').click(); check('stopped, and nothing was delivered', await until(() => /stopped/i.test([...document.querySelectorAll('.dock [role=status]')].map(e => e.innerText).join(' '))) && !/Delivered/.test(await txt('.dock')), await txt('.dock'));
    // words that only stand in a box were not sent
    await home(); await tile('Kettle').locator('h2 a').click(); await p.locator('.tabs a', { hasText: 'Sessions' }).click(); await p.locator('.people button', { hasText: 'Check the German' }).click(); const tell = p.locator('#side [data-tell]'); await tell.waitFor(); check('the button writes, it asks nobody', /^Write a message to stop it$/.test(await tell.innerText()), await tell.innerText());
    await tell.click(); check('and the box says when it goes', await until(() => /goes to this session when you press Send/.test(document.querySelector('#side .manage')?.innerText)), await txt('#side .manage'));
  },
  async closed() {   // its last words say that something is open, and nobody has named its tasks
    await p.goto(url); await p.locator('.foot a', { hasText: 'bread' }).click(); await p.locator('.sect').waitFor(); const t = await txt('main'); check('a closed session is not called finished work', !/Finished|No task is open/i.test(t) && /Sessions that do not work now, 1/i.test(t), t);
  },
};
await p.goto(url); await p.locator(part === 'demo' ? '.tile' : '.foot').first().waitFor(); try { await PARTS[part](); } catch (e) { console.log('WRONG', part, String(e).split('\n').slice(0, 3).join(' ')); }
if (errors.length) console.log('WRONG', part, errors.join(' ')); await b.close();
