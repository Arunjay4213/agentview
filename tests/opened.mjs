import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const [url, pid, others, pictures] = process.argv.slice(2); let bad = 0; const check = (what, ok, got = '') => { if (!ok) { bad++; console.log('WRONG', what + ':', String(got).replace(/\s*\n\s*/g, ' / ').slice(0, 700)); } };
const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1366, height: 768 } }), errors = []; p.on('pageerror', e => errors.push(String(e))); p.setDefaultTimeout(8000);
const shot = async name => { if (pictures) await p.screenshot({ path: `${pictures}-${name}.png` }); };
const open = async name => { await p.goto(`${url}#${pid}`); await p.locator('#main a.thing', { hasText: name }).first().click(); await p.locator('#reader h2, #reader h1').first().waitFor(); await p.waitForTimeout(600); await shot(name.replace(/\W/g, '-')); return p.innerText('#reader'); };

// what a person or an agent wrote stays as it was written
await p.goto(`${url}#${pid}`); await p.locator('#main', { hasText: 'closed/inner.py' }).waitFor(); let t = await p.innerText('#main'); check('a tag in a message is a word', /A line break is written <br> there/.test(t), t);
await p.locator('a', { hasText: 'Read the conversation' }).first().click(); await p.locator('.conv', { hasText: 'Put the' }).waitFor(); await p.waitForTimeout(500); await shot('talk'); t = await p.innerText('.conv');
check('the words of the owner', /Put the <img> inside the <table> and make the <a> tag blue\. Remove <b> from the title\./.test(t), t); check('the words of the agent', /Should the <h1> be a <span> or a <div>\?/.test(t), t); check('and none of them is a real tag', !await p.locator('.conv .doc :is(img, table, h1)').count());
// in a file the tags are there for its looks
t = await open('README.md'); check('a README has no tags', /Soap/.test(t) && /A shop for soap\.\s+It is small\./.test(t) && !/<(div|h1|br)/.test(t.split('What changed')[0]), t);
t = await open('photo.png'); check('a damaged picture is said in words', /This file cannot be shown as a picture\. It may be damaged\./.test(t) && !await p.locator('#reader img').count(), t);
t = await open('closed/inner.py'); check('a file in a closed folder is still there', /Your user may not read this file\./.test(t) && !/not there any more/.test(t), t);
// the folder of the session
await p.goto(`${url}#${pid}`); await p.locator('a', { hasText: 'Read the conversation' }).first().click(); await p.locator('.talkdo [data-side^="lead:"]').click(); { const d = p.locator('#side details:has(a.thing)').first(); if (await d.count() && !await d.evaluate(e => e.open)) await d.locator('summary').first().click(); } await p.locator('#side a.thing', { hasText: 'soap' }).first().click(); await p.locator('#reader').waitFor(); await p.waitForTimeout(700); await shot('folder'); t = await p.innerText('#reader'); check('one link that leads to itself does not close the folder', /list\.py/.test(t) && /photo\.png/.test(t) && !/could not be opened/.test(t), t);
// one state has one name, on the tile and beside the page
const [quiet, newer] = JSON.parse(others); await p.goto(url); await p.locator('.tile', { hasText: 'quiet' }).waitFor(); t = await p.locator('.tile', { hasText: 'quiet' }).innerText(); check('the tile', /No sign of work/.test(t), t);
const side = async ([pid, id], name) => { await p.goto(`${url}#${pid}~lead:${id}`); await p.locator('#side h1').waitFor(); await p.waitForTimeout(600); await shot(name); return p.innerText('#side'); };
t = await side(quiet, 'quiet'); check('the panel says the same', /No sign of work/.test(t) && !/silent/i.test(t) && !/form that this version/.test(t), t);
t = await side(newer, 'newer'); check('records that nobody can read here are named', /Its newest records have a form that this version of Agentview does not know/.test(t) && /Working/.test(t), t); t = await p.innerText('.dock').catch(() => ''); check('and the message box has no third name', !/for a long time/.test(t), t);
check('no errors in the page', !errors.length, errors); await b.close(); process.exit(bad ? 1 : 0);
