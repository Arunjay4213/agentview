// Each export makes one kind of picture. `k` is the kit of make.mjs.
import { execFile, execFileSync } from 'child_process';
import { promisify } from 'util';
import { writeFileSync, statSync, rmSync } from 'fs';
import path from 'path';

const DESK = { name: '', width: 1040, height: 770 }, PHONE = { name: '-phone', width: 400, height: 557 };
const frame = (img, s) => `<div class="window" style="left:0;top:0;width:${s.width}px;height:${s.height}px"><img src="${img}"></div>`;
const middle = async l => { const b = await l.boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
const quiet = async (k, p, s) => { await p.evaluate(() => document.activeElement?.blur()); await p.mouse.move(s.width - 2, s.height - 2); await k.rest(250); };

/** The demo goes on by itself, so a slow computer can miss the right moment. */
const must = async (p, ok, why) => { if (!ok(await p.evaluate(() => document.body.innerText))) throw new Error(`The film: ${why}. Run it again when the computer is less busy.`); };

/** A question comes, you answer it, and nothing needs you any more. */
export async function loop(k) {
  const s = DESK, shots = [], at = {}, NAMES = ['home', 'question', 'chosen', 'sending', 'answered', 'calm'], [HOME, QUESTION, CHOSEN, SENDING, ANSWERED, CALM] = NAMES.keys();
  await k.demo(s, async p => {
    const take = async () => { await quiet(k, p, s); const f = path.join(k.tmp, `film-${NAMES[shots.length]}.png`); await p.screenshot({ path: f }); shots.push(k.uri(f)); };
    const answer = p.getByRole('link', { name: 'Answer' }).or(p.getByRole('button', { name: 'Answer' })).first();
    await take(); at.answer = await middle(answer); await answer.click(); await k.rest(1200);
    await take(); const pick = p.getByRole('button', { name: '3 years' }); at.pick = await middle(pick); await pick.click();
    await take(); const send = p.getByRole('button', { name: 'Send' }).first(); at.send = await middle(send); await send.click(); await k.rest(200); await take();
    await p.waitForFunction(() => /You answered it here/.test(document.querySelector('main').innerText)); await k.rest(300); await must(p, t => !/new question/.test(t), 'another question came too early'); await take(); at.all = await middle(p.getByRole('link', { name: 'All projects' }).first()); await p.goto(p.url().split('#')[0]); await p.locator('.tile').first().waitFor(); await k.rest(1500); await must(p, t => /Nothing needs you right now/.test(t), 'the last scene is not calm'); await take();
  });
  const FPS = 20, frames = []; let pos = { x: s.width * .45, y: 24 };
  const hold = (shot, ms, down = false) => frames.push({ shot, ...pos, ms, down });
  const move = (shot, to, ms) => { const from = pos, n = Math.round(ms / 1000 * FPS); for (let i = 1; i <= n; i++) { const t = i / n, e = t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2; pos = { x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e }; hold(shot, 1000 / FPS); } };
  const click = shot => hold(shot, 120, true), rest = { x: s.width * .45, y: 24 };
  hold(HOME, 2000); move(HOME, at.answer, 700); hold(HOME, 150); click(HOME); hold(QUESTION, 2000); move(QUESTION, at.pick, 550); click(QUESTION); hold(CHOSEN, 450); move(CHOSEN, at.send, 400); click(CHOSEN); hold(SENDING, 700); hold(ANSWERED, 900); move(ANSWERED, at.all, 600); hold(ANSWERED, 120); click(ANSWERED); hold(CALM, 500); move(CALM, rest, 500); hold(CALM, 2900);
  await Promise.all([false, true].map(async dark => {
    const b = await k.board(), lines = [], mode = dark ? '-dark' : '', png = i => path.join(k.tmp, `film${mode}-${String(i).padStart(3, '0')}.png`);
    for (const [i, f] of frames.entries()) {
      await b.draw({ dark, width: s.width, height: s.height, html: frame(shots[f.shot], s) + await b.pointer(f.x, f.y, f.down) }, png(i)); lines.push(`file '${png(i)}'`, `duration ${(f.ms / 1000).toFixed(3)}`);
    }
    lines.push(lines.at(-2)); const list = path.join(k.tmp, `film${mode}.txt`), to = path.join(k.out, `loop${mode}.webp`); writeFileSync(list, lines.join('\n'));
    await promisify(execFile)('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', list, '-fps_mode', 'vfr', '-map_metadata', '-1', '-c:v', 'libwebp_anim', '-quality', '84', '-compression_level', '4', '-loop', '0', to]);
    console.log(' ', path.basename(to), Math.round(statSync(to).size / 1024), 'KB');
  }));
}

/** The first page as a still picture: for phones, and for people who switched movement off. */
async function still(k, s) {
  const f = path.join(k.tmp, `home${s.name}.png`); let img;
  await k.demo(s, async p => { await quiet(k, p, s); await p.screenshot({ path: f }); img = k.uri(f); });
  const b = await k.board();
  for (const dark of [false, true]) { await b.draw({ dark, width: s.width, height: s.height, html: frame(img, s) }, f); k.webp(f, `home${s.name}${dark ? '-dark' : ''}.webp`); }
}
export const home = k => still(k, DESK);
export const homePhone = k => still(k, PHONE);

/** The page behind a title on the first page. Its address is another one after each start. */
const address = (p, title) => p.evaluate(t => [...document.querySelectorAll('.tile a')].find(a => a.innerText.trim() === t).getAttribute('href'), title);

const AIR = 10;   // the page under the last card of a picture
/** One picture for each section, for wide pages and for phones: the page `title` + `more`, in a plain window. It begins at the top or above the card `from`, and ends under the card `end`, so that no card is cut. */
async function section(k, name, { title, more = '', wait, then }, wide, phone) {
  await Promise.all([[1040, '', wide], [400, '-phone', phone]].map(async ([width, form, { view = 1700, from, end }]) => {
    let img, height;
    await k.demo({ width, height: view }, async p => {
      if (wait) await p.getByText(wait).first().waitFor({ timeout: 120_000 });
      const to = await address(p, title); await p.goto(p.url().split('#')[0] + to + more); await k.rest(2500); if (then) await then(p, width);
      await p.mouse.move(width - 2, view - 2); await k.rest(250); const box = q => p.locator(q).first().boundingBox(), y = from ? Math.round((await box(from)).y) - AIR : 0;
      if (end) { const e = await box(end); height = Math.round(e.y + e.height) + AIR - y; } else height = view - y;
      const f = path.join(k.tmp, name + form + '.png'); await p.screenshot({ path: f, clip: { x: 0, y, width, height } }); img = k.uri(f);
    });
    const b = await k.board();
    for (const dark of [false, true]) { const n = `${name}${form}${dark ? '-dark' : ''}`, f = path.join(k.tmp, 'done-' + n + '.png'); await b.draw({ dark, width, height, html: frame(img, { width, height }, 0) }, f); k.webp(f, n + '.webp'); }
  }));
}
export const needs = k => section(k, 'needs-you', { title: 'Build level 7, a garden at night', wait: 'May it put level 7 on the test page?' }, { end: '.walk' }, { from: '.need', end: '.need' });
export const steps = k => section(k, 'steps', { title: 'Offer the shop in four more languages' }, { end: '.walk ~ section, .walk ~ * section' }, { end: '.walk ~ section, .walk ~ * section' });
export const code = k => section(k, 'code', { title: 'Sell gift vouchers in the shop', more: '/code' }, { end: 'article.card >> nth=1' }, { view: 2100, from: 'section:has(.maphead)', end: 'article.card >> nth=1' });
export const write = k => section(k, 'write', { title: 'Build level 7, a garden at night', then: async p => { await p.getByText('Read the conversation').click(); await k.rest(1500); await p.locator('.dock [data-draft]').first().fill('Good. Show me the garden first.'); } }, { view: 730 }, { view: 720 });

/** One drawing: what reads what, and the single arrow that leaves the computer. */
export async function how(k) {
  const b = await k.board(); let small = 15;   // two sizes of text and no others: the names, and this one
  const box = (x, y, w, h, title, text, strong) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="${strong ? 'var(--on)' : 'none'}" stroke="var(--${strong ? 'on' : 'frame'})"/><text x="${x + 20}" y="${y + 36}" font-size="20" font-weight="700" fill="var(--${strong ? 'back' : 'on'})">${title}</text>${text.map((t, i) => `<text x="${x + 20}" y="${y + 64 + i * 22}" font-size="${small}" fill="var(--${strong ? 'backmuted' : 'onmuted'})">${t}</text>`).join('')}`;
  const arrow = (d, hot) => `${hot ? `<path d="${d}" fill="none" stroke="var(--hot)" stroke-width="7"/>` : ''}<path d="${d}" fill="none" stroke="var(--on)" stroke-width="1.6" marker-end="url(#n)"/>`;
  const word = (x, y, t, anchor = 'middle', hot) => `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="${small}" fill="var(--${hot ? 'hot' : 'onmuted'})">${t}</text>`;
  const head = (id, c) => `<marker id="${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M1 1L9 5L1 9" fill="none" stroke="var(--${c})" stroke-width="1.6"/></marker>`;
  const style = dark => `--back:${dark ? '#0d1117' : '#ffffff'};--frame:${dark ? '#6e7681' : '#a9aeb4'};--backmuted:${dark ? '#57606a' : '#b4b9be'};font-family:Archivo`;
  for (const dark of [false, true]) {
    const f = path.join(k.tmp, 'how-phone.png');
    await b.draw({ dark, width: 400, height: 704, html: `<svg width="400" height="704" style="${style(dark)}"><defs>${head('n', 'on')}</defs>
      <rect x="1" y="1" width="398" height="478" rx="2" fill="none" stroke="var(--frame)" stroke-dasharray="3 5"/>${word(20, 28, 'YOUR COMPUTER', 'start')}
      ${box(64, 48, 272, 92, 'Claude Code', ['your sessions and their records'])}${arrow('M200 140V200')}${word(212, 175, 'reads', 'start')}${box(64, 202, 272, 92, 'Agentview', ['reads them, draws the page'], true)}${arrow('M200 294V352')}${word(212, 328, 'shows', 'start')}${box(64, 354, 272, 92, 'Your browser', ['the page, only on 127.0.0.1'])}
      ${arrow('M336 400H372V94H338')}<text transform="translate(389 247) rotate(-90)" text-anchor="middle" font-size="${small}" fill="var(--onmuted)">your answer</text>
      ${arrow('M64 232H22V640H62', true)}${arrow('M64 600H40V262H62')}${word(64, 504, 'pieces of your sessions go out,', 'start')}${word(64, 524, 'known secrets removed', 'start')}${word(64, 550, 'short sentences come back', 'start')}${word(64, 692, 'only after you say yes', 'start')}
      ${box(64, 574, 272, 92, 'A small Claude model', ['your own claude and plan'])}
    </svg>` }, f); k.webp(f, `how-phone${dark ? '-dark' : ''}.webp`);
  }
  small = 17;
  for (const dark of [false, true]) {
    const f = path.join(k.tmp, 'how.png');
    await b.draw({ dark, width: 1040, height: 412, html: `<svg width="1040" height="412" style="--back:${dark ? '#0d1117' : '#ffffff'};--frame:${dark ? '#6e7681' : '#a9aeb4'};--backmuted:${dark ? '#57606a' : '#b4b9be'};font-family:Archivo"><defs>${head('n', 'on')}</defs>
      <rect x="1" y="1" width="1038" height="246" rx="2" fill="none" stroke="var(--frame)" stroke-dasharray="3 5"/>${word(24, 30, 'YOUR COMPUTER', 'start')}
      ${box(24, 92, 250, 116, 'Claude Code', ['your sessions, and the', 'records that it writes'])}${box(395, 92, 250, 116, 'Agentview', ['reads the records and', 'draws the page'], true)}${box(766, 92, 250, 116, 'Your browser', ['the page, only on', '127.0.0.1'])}
      ${arrow('M274 134H393')}${word(334, 124, 'reads')}${arrow('M645 134H764')}${word(705, 124, 'shows')}
      ${arrow('M891 92V62H149V90')}${word(520, 50, 'your answer goes back into the session')}
      ${arrow('M480 208V316', true)}${arrow('M560 316V210')}${word(466, 280, 'pieces of your sessions, known secrets removed', 'end')}${word(574, 280, 'short sentences', 'start')}
      ${box(345, 318, 350, 92, 'A small Claude model', ['through your own claude and plan'])}${word(716, 369, 'only after you say yes', 'start')}
    </svg>` }, f); k.webp(f, `how${dark ? '-dark' : ''}.webp`);
  }
}

/** The picture that other pages show with a link to the repository: 1280x640. It cannot change with light and dark. */
export async function social(k) {
  const s = { width: 900, height: 560 }, shot = path.join(k.tmp, 'social-page.png'), f = path.join(k.out, 'social-preview.png');
  await k.demo(s, async p => { await quiet(k, p, s); await p.screenshot({ path: shot }); });
  const b = await k.board();
  await b.draw({ solid: true, width: 1280, height: 640, html: `<div style="position:absolute;inset:0;background:#ffffff;overflow:hidden"><div style="position:absolute;left:72px;top:48px;width:64px">${ring('#121416')}</div><div style="position:absolute;left:156px;top:42px;font:700 70px/1.1 Archivo;font-stretch:90%;letter-spacing:-.01em">Agentview</div><div style="position:absolute;left:74px;top:146px;font:400 31px/1.3 Archivo;color:var(--onmuted)">See what all your Claude Code sessions are doing, and which one needs you.</div><div class="window" style="left:72px;top:226px;width:1136px;height:800px"><img src="${k.uri(shot)}"></div></div>` }, f + '.big.png');
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', f + '.big.png', '-vf', 'scale=1280:640:flags=lanczos', '-map_metadata', '-1', f]); rmSync(f + '.big.png');
}

/** The mark: the sign that the page shows beside work that runs, with a yellow dot. */
const ring = line => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="13" fill="none" stroke="${line}" stroke-width="3.2"/><circle cx="16" cy="16" r="6.4" fill="#ffcc00"/></svg>\n`;
export function mark(k) { for (const [name, line] of [['mark', '#121416'], ['mark-dark', '#f0f6fc']]) writeFileSync(path.join(k.out, name + '.svg'), ring(line)); }
