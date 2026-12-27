// Makes all pictures of the README from the invented demo.   node tools/pictures/make.mjs [part of a name]
// Needs: npm ci in tools/shot, its browser, and ffmpeg for the loop. Nothing of your own sessions is read.
import { createRequire } from 'module';
import { spawn, execFileSync } from 'child_process';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from 'fs';
import { tmpdir } from 'os';
import { fileURLToPath } from 'url';
import path from 'path';
const here = path.dirname(fileURLToPath(import.meta.url)), root = path.resolve(here, '../..'), out = path.join(root, 'docs/pictures');
const { chromium } = createRequire(path.join(root, 'tools/shot/'))('playwright-core');
const only = process.argv[2] || '', wanted = n => n.includes(only), tmp = mkdtempSync(path.join(tmpdir(), 'pictures-')); mkdirSync(out, { recursive: true });
const PORT = +(process.env.PORT || 4590), SCALE = 2, rest = ms => new Promise(r => setTimeout(r, ms));
const browsers = [], browser = async () => { const b = await chromium.launch(); browsers.push(b); return b; };   // one for each page: pages of the same browser wait for each other

const demos = new Set(); process.on('exit', () => demos.forEach(d => d.kill('SIGTERM')));   // also after an error
/** A new demo for each story, so that every picture begins at the same moment. */
async function demo(size, run) {
  const port = PORT + (demo.n = (demo.n || 0) + 1), d = spawn('python3', ['-B', '-m', 'agentview', 'demo', '--port', String(port), '--no-open'], { cwd: root, stdio: ['ignore', 'pipe', 'inherit'] }); demos.add(d);
  try {
    await new Promise((r, no) => { d.stdout.once('data', r); d.once('exit', () => no(new Error(`The demo did not start. Is port ${port} in use? Choose others with PORT=4700.`))); });
    const b = await browser(), p = await b.newPage({ viewport: size, deviceScaleFactor: SCALE, reducedMotion: 'reduce' }); p.setDefaultTimeout(20_000);
    await p.goto(`http://127.0.0.1:${port}/`); await p.locator('.tile').first().waitFor(); await rest(3000); await p.evaluate(() => document.fonts.ready); await run(p); await b.close();
  } finally { d.kill('SIGINT'); demos.delete(d); }
}
const uri = file => `data:image/png;base64,${readFileSync(file).toString('base64')}`;
/** An empty drawing board of its own for each part, so that all parts can be made at the same time. */
async function board() {
  const p = await (await browser()).newPage({ viewport: { width: 1400, height: 1200 }, deviceScaleFactor: SCALE }); await p.goto('file://' + path.join(here, 'stage.html')); await p.evaluate(() => Promise.all(['400 16px Archivo', '700 16px Archivo', '16px "Geist Mono"'].map(f => document.fonts.load(f))));
  const draw = async (o, file) => { await p.evaluate(o => show(o), o); await p.evaluate(() => Promise.all([...document.images].map(i => i.decode()))); await p.locator('#stage').screenshot({ path: file, omitBackground: !o.solid }); };
  return { pointer: (x, y, down) => p.evaluate(([x, y, d]) => pointer(x, y, d), [x, y, down]), draw };
}
const webp = (png, name) => execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', png, '-map_metadata', '-1', '-c:v', 'libwebp', '-quality', '90', '-compression_level', '6', path.join(out, name)]);

const kit = { demo, uri, board, webp, rest, out, tmp, root, SCALE };
const parts = Object.entries(await import('./parts.mjs')).filter(([name]) => wanted(name)), film = parts.filter(([name]) => name === 'loop');
for (const [name, part] of film) { await part(kit); console.log(name); }   // alone and first, because its scenes have to come at the right moment
await Promise.all(parts.filter(x => !film.includes(x)).map(async ([name, part]) => { await part(kit); console.log(name); }));
await Promise.all(browsers.map(b => b.close())); rmSync(tmp, { recursive: true, force: true });
