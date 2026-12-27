// Goes through every kind of page at five window sizes and measures what a person would see as a fault of looks. look.mjs SITES [PICTURES]
import { createRequire } from 'module';
const { chromium } = createRequire(new URL('../tools/shot/', import.meta.url))('playwright-core');
const sites = JSON.parse(process.argv[2]), pictures = process.argv[3], only = process.env.ONLY && new RegExp(process.env.ONLY), found = new Map();
const SIZES = [['1683x970', 1683, 970, 1], ['1366x768', 1366, 768, 1], ['1920x1080', 1920, 1080, 1], ['390x800', 390, 800, 1], ['200 percent', 842, 485, 2]].filter(s => !process.env.SIZE || s[0] === process.env.SIZE);
const wrong = (size, page, what) => { const k = `${page}: ${what}`; found.set(k, [...(found.get(k) || []), size]); };

/** Runs in the page: everything that can be measured in one picture. */
function measure() {
  const out = new Set(), W = document.documentElement.clientWidth, H = innerHeight, box = e => e.getBoundingClientRect(), css = new Map(), style = e => css.get(e) || css.set(e, getComputedStyle(e)).get(e), seen = e => e.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const name = e => { const t = (e.innerText || e.ariaLabel || '').trim().replace(/\s+/g, ' ').replace(/\d+/g, '#').slice(0, 40), c = String(e.className?.baseVal ?? e.className).trim().split(/\s+/)[0]; return `${e.id ? '#' + e.id : e.nodeName.toLowerCase() + (c ? '.' + c : '')}${t ? ` "${t}"` : ''}`; };
  const layer = e => { for (; e && e !== document.body; e = e.parentElement) if (/fixed|sticky/.test(style(e).position)) return e; return null; }, reader = document.querySelector('#reader:not([hidden]), #pair:not([hidden])'), covers = reader || (document.body.classList.contains('side-open') && W <= 1000 ? document.getElementById('side') : null), counts = e => seen(e) && !e.closest('.heard, .skip, noscript') && (!covers || covers.contains(e));
  if (document.documentElement.scrollWidth > W) out.add(`the page is wider than the window, ${document.documentElement.scrollWidth} px`);
  /** The part of a place that the boxes around it let through, and the box that cuts it although nothing says so. */
  function through(e, r) {
    let { left, right, top, bottom } = r, cut = null;
    for (let a = e, free = false; a && a !== document.documentElement; a = a.parentElement) {
      const s = style(a); if (!free && s.display !== 'inline' && (s.overflowX !== 'visible' || s.overflowY !== 'visible')) {
        const b = box(a), x0 = b.left + a.clientLeft, y0 = b.top + a.clientTop, x1 = x0 + a.clientWidth, y1 = y0 + a.clientHeight, held = v => /hidden|clip/.test(v);
        if (held(s.overflowX) && (right > x1 + 1.5 || left < x0 - 1.5) && s.textOverflow !== 'ellipsis' && s.webkitLineClamp === 'none') cut ||= a; if (held(s.overflowY) && bottom > y1 + 4 && s.webkitLineClamp === 'none' && !a.matches('.clip')) cut ||= a;
        left = Math.max(left, x0); right = Math.min(right, x1); top = Math.max(top, y0); bottom = Math.min(bottom, y1);
      }
      if (s.position === 'fixed') break; free = false;
    }
    return { left, right, top, bottom, cut, there: right - left > 1 && bottom - top > 1 };
  }
  // every line of text: where it stands, and what is visible of it
  const texts = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), range = document.createRange();
  for (let n; (n = walk.nextNode());) {
    const e = n.parentElement; if (!n.data.trim() || e.closest('option, script, style, #ruler') || !counts(e)) continue; range.selectNodeContents(n); const rs = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1), fs = parseFloat(style(e).fontSize), l = layer(e); let shown = 0;
    for (const r of rs) {
      const p = through(e, r); if (p.cut) out.add(`text is cut without a sign: ${name(e)} in ${name(p.cut)}`); if (!p.there) continue; shown = Math.max(shown, p.right - p.left);
      if (p.right > W + 1 || p.left < -1) out.add(`text outside the window: ${name(e)}`); if (l && style(l).position === 'fixed' && (p.top < -1 || p.bottom > H + 1) && !/auto|scroll/.test(style(l).overflowY)) out.add(`text above or below the window: ${name(e)}`);
      const mid = (r.top + r.bottom) / 2; if (texts.length < 6000) texts.push({ e, l, left: p.left, right: p.right, top: Math.max(p.top, mid - fs * .38), bottom: Math.min(p.bottom, mid + fs * .32), line: r });
    }
    if (shown && shown < 30 && n.data.trim().length > 5 && rs.some(r => r.width > shown + 10)) out.add(`almost nothing is left of ${name(e)}`);
    if (rs.length > 6 && Math.max(...rs.map(r => r.width)) < 80) out.add(`text in a narrow column: ${name(e)}`);
  }
  texts.sort((a, b) => a.top - b.top); const crossing = (a, b, by = 2) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > by;
  for (let i = 0; i < texts.length; i++) for (let k = i + 1; k < texts.length && texts[k].top < texts[i].bottom - 2; k++) if (texts[i].l === texts[k].l && crossing(texts[i], texts[k]) && texts[i].e !== texts[k].e) out.add(`text on text: ${name(texts[i].e)} and ${name(texts[k].e)}`);
  // lines: the borders of all elements
  const lines = [], bare = c => /, 0\)$|transparent/.test(c);
  for (const e of document.body.querySelectorAll('*')) { const s = style(e); if (s.borderTopWidth === '0px' && s.borderBottomWidth === '0px' || !counts(e) || s.display === 'inline') continue; const r = box(e), l = layer(e); for (const [w, c, y] of [[s.borderTopWidth, s.borderTopColor, r.top], [s.borderBottomWidth, s.borderBottomColor, r.bottom - parseFloat(s.borderBottomWidth)]]) if (parseFloat(w) && !bare(c) && r.width > 24) { const p = through(e.parentElement, { left: r.left, right: r.right, top: y, bottom: y + parseFloat(w) }); if (p.right - p.left > 24 && p.bottom > p.top) lines.push({ e, l, left: p.left, right: p.right, top: y, bottom: y + parseFloat(w), box: !!parseFloat(s.borderLeftWidth) }); } }
  for (const t of texts) for (const l of lines) if (t.l === l.l && crossing(t, l, 3)) { if (l.top > t.top && l.bottom < t.bottom) out.add(`a line runs through ${name(t.e)}, of ${name(l.e).split(' "')[0]}`); else if (!l.box && !l.e.contains(t.e) && t.line.top - l.bottom < 1 && t.line.top - l.bottom > -3) out.add(`text sticks to the line above it: ${name(t.e)}`); }
  const buttons = [...document.querySelectorAll('.btn, .find, select, textarea, input')].filter(e => counts(e) && box(e).width && through(e, box(e)).there);
  for (const b of buttons) { const r = box(b), l = layer(b); for (const x of lines) if (x.l === l && !b.contains(x.e) && !x.box && crossing(r, x) && r.top - x.bottom < 3 && r.top - x.bottom > -r.height) out.add(`a line touches ${name(b)}`); for (const t of texts) if (t.l === l && !b.contains(t.e) && !t.e.contains(b) && crossing(r, t) && r.top - t.line.bottom < 1.5 && r.top - t.top > 0) out.add(`text touches the button below it: ${name(t.e)} and ${name(b)}`); }
  const long = lines.filter(l => l.right - l.left > 200 && !l.box).sort((a, b) => a.top - b.top); for (let i = 0; i < long.length; i++) for (let k = i + 1; k < long.length; k++) { const a = long[i], b = long[k], gap = b.top - a.bottom; if (gap > 40) break; if (gap < 1 || a.l !== b.l || !crossing(a, b, 200)) continue; const inside = r => r.bottom > a.bottom && r.top < b.top && crossing(r, a) && crossing(r, b); if (!texts.some(inside) && ![...document.querySelectorAll('svg, img, input, textarea, .mark, .dots')].some(e => counts(e) && inside(box(e)))) out.add(`two lines with nothing between them: ${name(a.e).split(' "')[0]} and ${name(b.e).split(' "')[0]}`); }
  for (const e of document.querySelectorAll('section')) if (counts(e) && e.childElementCount === 1 && e.firstElementChild.matches('.label') && e.innerText.trim() === e.firstElementChild.innerText.trim()) out.add(`a heading with nothing under it: ${name(e)}`);
  // a list of choices shows its words whole or with dots
  const pen = document.createElement('canvas').getContext('2d'); for (const e of document.querySelectorAll('select')) if (counts(e)) { const s = style(e); pen.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`; if (pen.measureText(e.selectedOptions[0]?.text || '').width > e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - 14 && s.textOverflow !== 'ellipsis') out.add(`the chosen words are cut in ${name(e).split(' "')[0]}`); }
  // what stands below each other begins on the same pixel
  const same = (what, es, side = 'left') => { const v = [...new Set(es.filter(counts).map(e => Math.round(box(e)[side] * 10) / 10))]; if (v.length > 1 && Math.max(...v) - Math.min(...v) > .3) out.add(`not in one line: ${what}, ${v.slice(0, 4).join(' and ')}`); }, all = (q, r = document) => [...r.querySelectorAll(q)];
  same('the parts of the page', all('#main > *')); same('the right columns of the tasks', all('.task > div:nth-child(2)')); same('the right columns of the finished tasks', all('.sect .row > span:nth-child(2)')); same('what the code does', all('.codelist > li > div:nth-child(2)')); for (const q of all('.need .q')) same('the explanations of the choices', all('.opt:not(.short) > .muted', q).filter(e => e.innerText)); same('the right edges of the lists and the message box', all('#main > :is(.tabs, .tasklist, .codelist, .sect, .dock, .walk)'), 'right');
  if (W > 760 && !document.body.classList.contains('side-open')) same('the titles of the step and of its code', all('.under.pic:not(.only) .sw > :first-child'), 'top');
  // the code: it begins on the first screen of a large window when no question stands above it, and a line of up to 100 characters stays one line
  const code = all('#picture .ln').filter(e => counts(e) && box(e).height), dock = document.querySelector('.dock');
  if (W >= 1683 && H >= 970 && code.length && !document.body.classList.contains('side-open')) { const one = Math.min(...code.map(e => box(e).height)); if (!document.querySelector('.need') && box(code[0]).bottom + scrollY > (dock ? box(dock).top : H)) out.add('the first line of code is not on the first screen'); for (const e of code) if (e.textContent.length <= 100 && box(e).height > one * 1.5) out.add(`a short line of code is broken: ${name(e)}`); }
  const tabs = document.querySelector('.tabs');
  if (tabs && counts(tabs)) { const end = box(tabs).bottom, near = Math.min(...[...texts.filter(t => t.l === layer(tabs) && tabs.parentElement.contains(t.e)).map(t => t.line.top), ...all('#main svg, #main .btn, #main input, #main .need, #main .walk, #main .under > section, #main .seg').filter(e => counts(e) && layer(e) === layer(tabs)).map(e => box(e).top)].filter(y => y > end - 3)) - end; if (near < 12 || near > 30) out.add(`${near < 12 ? 'no' : 'too much'} space under the tabs`); }
  if (W <= 760) for (const e of all('button, a, summary')) { const r = box(e); if (counts(e) && style(e).pointerEvents !== 'none' && !e.innerText.trim() && !e.closest('.code, .box') && r.width && (r.width < 24 || r.height < 24)) out.add(`too small for a finger: ${name(e).split(' "')[0]}, ${Math.round(r.width)} px`); }
  return { out: [...out], tabs: tabs && counts(tabs) ? [...tabs.children].map(e => { const r = box(e); return [r.left, r.top + scrollY, r.width].map(x => Math.round(x * 10) / 10).join('/'); }).join(' ') : null };
}
/** Goes to everything that can be pressed, as the Tab key does, and looks whether something else lies on it there. Then the end of the page. */
function pressable() {
  const out = new Set(), W = document.documentElement.clientWidth, box = e => e.getBoundingClientRect(), covers = document.querySelector('#pair:not([hidden]), #reader:not([hidden])') || (document.body.classList.contains('side-open') && W <= 1000 ? document.getElementById('side') : null), name = e => e ? `${e.nodeName.toLowerCase()}${e.id ? '#' + e.id : e.classList?.[0] ? '.' + e.classList[0] : ''} "${(e.innerText || e.ariaLabel || '').trim().replace(/\s+/g, ' ').replace(/\d+/g, '#').slice(0, 30)}"` : 'nothing', y0 = scrollY;
  let l = [...document.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex="0"]')].filter(e => e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.disabled && !e.matches('.skip') && getComputedStyle(e).pointerEvents !== 'none' && (!covers || covers.contains(e))); if (l.length > 140) l = [...l.slice(0, 110), ...l.slice(-30)];
  for (const e of l) {
    e.scrollIntoView({ block: 'nearest', inline: 'nearest' }); const r = [...e.getClientRects()].find(r => r.width > 1 && r.height > 1); if (!r) continue; let a = e.parentElement, gone = false; for (; a && a !== document.body; a = a.parentElement) { const s = getComputedStyle(a), b = box(a); if (/hidden|clip/.test(s.overflowY) && (r.top + 2 > b.bottom || r.left + 2 > b.right)) { gone = true; break; } if (s.position === 'fixed') break; } if (gone) continue;
    const x = Math.min(r.left + r.width / 2, r.left + 40), y = r.top + Math.min(r.height / 2, 40), hit = document.elementFromPoint(x, y); if (x < 0 || x > W || y < 0 || y > innerHeight) out.add(`cannot be reached: ${name(e)}`); else if (hit !== e && !e.contains(hit) && !(e.href && hit?.closest('a')?.href === e.href) && !(hit?.contains(e) && hit.matches('a, button, label, summary'))) out.add(`${name(e)} is covered by ${name(hit?.closest('[id], section, .dock, .bar') || hit)}`);
  }
  scrollTo(0, 1e6); const f = box(document.getElementById('frame')), d = document.querySelector('.dock'), end = Math.max(innerHeight, document.documentElement.scrollHeight - scrollY); if (!covers && Math.abs(f.bottom - end) > .6) out.add(`the frame ends ${Math.round(end - f.bottom)} px above the edge`); if (!covers && d && Math.abs(box(d).bottom - innerHeight) > .6) out.add(`the message box ends ${Math.round(innerHeight - box(d).bottom)} px above the edge`);
  scrollTo(0, y0); return [...out];
}

const b = await chromium.launch(), jobs = SIZES.flatMap(s => sites.map(site => ({ s, site })));
async function run({ s: [size, width, height, deviceScaleFactor], site }) {
  const c = await b.newContext({ viewport: { width, height }, deviceScaleFactor, reducedMotion: 'reduce', timezoneId: 'America/Chicago' }), p = await c.newPage(); p.setDefaultTimeout(8000); p.on('pageerror', e => wrong(size, site.name, `error in the page: ${e}`)); let tabs = {}, hash = '';
  const still = async () => { let was = ''; for (let i = 0; i < 40; i++) { const is = await p.evaluate(() => `${document.body.innerText.length}/${document.documentElement.scrollHeight}/${/Reading the code|Reading the records|Opening the/.test(document.body.innerText)}`); if (is === was && /false$/.test(is)) return; was = is; await p.waitForTimeout(110); } };
  try {
    await p.goto(site.url); await p.locator('.foot').waitFor({ timeout: 20000 }); await p.mouse.move(1, 1);
    for (const x of site.pages) {
      const page = `${site.name}, ${x.name}`; if (only && !only.test(page)) continue;
      try {
        if (x.hash !== undefined) { await p.evaluate(h => { document.querySelector('#toast').hidden = true; location.hash = h; }, x.hash || '#'); hash = x.hash; } await still();
        for (const q of x.press || []) { if (q.startsWith('wait:')) await p.locator(q.slice(5)).first().waitFor(); else if (q.startsWith('js:')) await p.evaluate(q.slice(3)); else { await p.locator(q).first().click(); await p.mouse.move(1, 1); } await still(); }
        const m = await p.evaluate(measure); for (const w of m.out) wrong(size, page, w); if (pictures) await p.screenshot({ path: `${pictures}-${size.replace(/ /g, '')}-${site.name}-${x.name.replace(/\W+/g, '-')}.png`, fullPage: !!process.env.FULL });
        if (x.tabs && m.tabs) { const k = x.tabs; if (tabs[k] && tabs[k] !== m.tabs) wrong(size, page, `the tabs jump, from ${tabs[k]} to ${m.tabs}`); tabs[k] ||= m.tabs; }
        if (!x.look) for (const w of await p.evaluate(pressable)) wrong(size, page, w); for (const q of x.after || []) { await p.locator(q).first().click(); await still(); }
      } catch (e) { wrong(size, page, `could not be opened: ${String(e).replace(/\s+/g, ' ').slice(0, 200)}`); }
    }
  } catch (e) { wrong(size, site.name, String(e).replace(/\s+/g, ' ').slice(0, 300)); } await c.close();
}
const go = async () => { for (let j; (j = jobs.shift());) { const t = Date.now(); await run(j); if (process.env.TIME) console.log(j.s[0], j.site.name, Date.now() - t); } }; await Promise.all([go(), go(), go()]); await b.close();
for (const [k, sizes] of found) console.log('WRONG', k, `(${sizes.length === SIZES.length ? 'all sizes' : [...new Set(sizes)].join(', ')})`);
