"""The code of the invented projects of `agentview demo`: how the files look before the agents begin, and what is said about the code of each task.

The demo writes these files into its own temporary folder. The invented agents then change them, so that the page reads their code as it reads yours."""

TEXTS = {   # name of the text: English, Spanish, French, German, Dutch
    'nav.teas': ('Our teas', 'Nuestros tés', 'Nos thés', 'Unsere Tees', 'Onze theesoorten'), 'nav.gifts': ('Gifts', 'Regalos', 'Cadeaux', 'Geschenke', 'Cadeaus'),
    'tea.quiet-morning': ('Quiet Morning',) * 5, 'tea.old-garden': ('Old Garden',) * 5, 'tea.north-window': ('North Window',) * 5,
    'cart.title': ('Your basket', 'Tu cesta', 'Votre panier', 'Dein Warenkorb', 'Je mandje'), 'cart.empty': ('Your basket is empty', 'Tu cesta está vacía', 'Votre panier est vide', 'Dein Warenkorb ist leer', 'Je mandje is leeg'),
    'cart.add': ('Add to basket', 'Añadir a la cesta', 'Ajouter au panier', 'In den Warenkorb', 'In het mandje'), 'cart.total': ('Total', 'Total', 'Total', 'Summe', 'Totaal'),
    'pay.now': ('Pay now', 'Pagar ahora', 'Payer maintenant', 'Jetzt bezahlen', 'Nu betalen'), 'pay.failed': ('The payment did not work', 'El pago no ha funcionado', "Le paiement n'a pas fonctionné", 'Die Zahlung hat nicht geklappt', 'De betaling is niet gelukt'),
    'order.sent': ('Your order is on its way', 'Tu pedido está en camino', 'Votre commande est en route', 'Deine Bestellung ist unterwegs', 'Je bestelling is onderweg'), 'order.thanks': ('Thank you!', '¡Gracias!', 'Merci !', 'Danke!', 'Dank je wel!')}
GERMAN_TEAS = {'tea.quiet-morning': 'Stiller Morgen', 'tea.old-garden': 'Alter Garten', 'tea.north-window': 'Nordfenster'}
LANGUAGES = ('en', 'es', 'fr', 'de', 'nl')

def texts(language, only=lambda key: True, other={}):
    """The file of one language. A text that `only` leaves out is still empty."""
    i = LANGUAGES.index(language); return '{\n' + ',\n'.join(f'  "{k}": "{other.get(k, v[i]) if only(k) else ""}"' for k, v in TEXTS.items()) + '\n}\n'

BEFORE = {
    'kettle-and-leaf': {
        'src/codes.js': """import { randomInt } from 'node:crypto';

const LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';

/** A code without letters that look alike. */
export function randomCode(length) {
  return Array.from({ length }, () => LETTERS[randomInt(LETTERS.length)]).join('');
}
""",
        'src/cart/pay.js': """import { charge } from '../bank.js';
import { sendMail } from '../mail.js';
import { saveOrder } from './orders.js';

/** Takes the money and saves the order. */
export async function pay(cart, card) {
  const price = cart.items.reduce((sum, item) => sum + item.price * item.count, 0);
  const paid = await charge(card, price);
  if (!paid.ok) return { ok: false, why: paid.why };
  const order = await saveOrder(cart, price);
  await sendMail(cart.email, 'order', { order });
  return { ok: true, order };
}
""",
        'src/mail.js': """import { readFile } from 'node:fs/promises';
import { post } from './post.js';

export async function sendMail(to, name, words) {
  const page = await readFile(`mails/${name}.html`, 'utf8');
  return post(to, page.replace(/{{(\\w+)}}/g, (_, key) => words[key]));
}
""",
        'src/header.js': """import { t } from './texts.js';

export function Header({ user }) {
  const links = ['teas', 'gifts'].map(name => <a href={`/${name}`}>{t(`nav.${name}`)}</a>);
  return (
    <header>
      <a className="logo" href="/">Kettle &amp; Leaf</a>
      <nav>{links}</nav>
      <a href="/cart">{t('cart.title')}</a>
    </header>
  );
}
""",
        'texts/en.json': texts('en'), **{f'texts/{l}.json': texts(l, lambda key: key.startswith('nav.')) for l in LANGUAGES[1:]}},
    'ride-diary': {
        'src/rides.py': """from climb import climbed
from database import connect

def ride(id):
    row = connect().execute('select * from ride where id = ?', (id,)).fetchone()
    return dict(row, climbed=climbed(row['heights']))
""",
        'src/map.py': """from pathlib import Path
from urllib.request import urlopen

STORE = Path('~/.ride-diary/maps').expanduser()

def download(area):
    return urlopen(f'https://maps.example/{area}.tiles').read()

def draw_map(ride):
    area = ride['area']
    tiles = download(area)
    return dict(tiles=tiles, line=ride['points'])
""",
        'backup/rides.csv': 'date,km,minutes,route\n2019-04-02,31.4,96,forest\n2019-04-05,18.0,51,river\n'},
    'night-sky': {
        'src/sky.js': """import { height } from './angles.js';
import { STARS } from './stars.js';

/** The stars that stand above the roofs at this hour. */
export function visible(place, time) {
  return STARS.filter(star => height(star, place, time) > 10);
}
""",
        'src/page.js': """import { dot } from './draw.js';
import { visible } from './sky.js';

export function drawSky(canvas, place, time) {
  for (const star of visible(place, time)) dot(canvas, star, star.light);
}
"""},
    'snail-mail': {
        'src/water.js': """import { wet } from './snail.js';

/** Moves all sprinklers one step on. Called 60 times a second. */
export function water(level, snail, seconds) {
  for (const sprinkler of level.sprinklers) {
    sprinkler.on = true;
    if (sprinkler.on) wet(snail);
  }
}
""",
        'src/save.js': """import { VERSION } from './version.js';

const EMPTY = { level: 1, letters: 0 };

export function saveGame(game) {
  const key = `save-${VERSION}`;
  localStorage.setItem(key, JSON.stringify(game));
}

export function loadGame() {
  const key = `save-${VERSION}`;
  return JSON.parse(localStorage.getItem(key)) || EMPTY;
}
""",
        'levels/06-pond.json': '{\n  "name": "The pond",\n  "sprinklers": []\n}\n'}}

CREATE = """import { randomCode } from '../codes.js';
import { db } from '../db.js';
import { sendMail } from '../mail.js';

/** Makes a voucher after it was paid, and sends its code to the customer. */
export async function createVoucher(amount, email) {
  if (amount < 10 || amount > 200) throw new Error('A voucher is worth 10 to 200 euros.');
  const voucher = newVoucher(amount);
  await db.run('insert into vouchers (code, amount, used) values (?, ?, 0)', voucher.code, voucher.amount);
  await sendMail(email, 'voucher', voucher);
  return voucher;
}

function newVoucher(amount) {
  return { code: randomCode(12), amount, used: false };
}
"""
USE = """import { db } from '../db.js';

/** Takes the value of a voucher off the price. Each code counts only once. */
export async function useVoucher(code, price) {
  const v = await find(code);
  if (!v) return { ok: false, price };
  if (!v.used) await markUsed(code);
  return { ok: true, price: Math.max(0, price - v.amount) };
}

function find(code) {
  return db.get('select * from vouchers where code = ?', code);
}

function markUsed(code) {
  return db.run('update vouchers set used = 1 where code = ?', code);
}
"""
USED_TWICE = """  if (!v.used) await markUsed(code);
"""
USED_ONCE = """  const changed = await db.run('update vouchers set used = 1 where code = ? and used = 0', code);
  if (changed !== 1) return { ok: false, price };
"""
MARK = """
function markUsed(code) {
  return db.run('update vouchers set used = 1 where code = ?', code);
}
"""
PAY = """  const price = cart.items.reduce((sum, item) => sum + item.price * item.count, 0);
"""
PAY_WITH = """  let price = cart.items.reduce((sum, item) => sum + item.price * item.count, 0);
  if (cart.voucher) {
    const used = await useVoucher(cart.voucher, price);
    if (!used.ok) return { ok: false, why: 'This voucher is not valid any more.' };
    price = used.price;
  }
"""
VOUCHER_TEST = """import { createVoucher } from '../src/vouchers/create.js';
import { useVoucher } from '../src/vouchers/use.js';

test('a code works only once', async () => {
  const { code } = await createVoucher(25, 'test@shop.example');
  const both = await Promise.all([useVoucher(code, 40), useVoucher(code, 40)]);
  expect(both.filter(x => x.ok)).toHaveLength(1);
});
"""
def valid(years):
    """What the answer about the end date changes: (file, old text, new text). years: None when a voucher has no end."""
    test = """
test('%s', async () => {
  const { code } = await createVoucher(25, 'test@shop.example');
  jest.useFakeTimers({ now: new Date('2099-01-01') });
  expect((await useVoucher(code, 40)).ok).toBe(%s);
});
"""
    last = "  expect(both.filter(x => x.ok)).toHaveLength(1);\n});\n"; tests = lambda name, ok: ('tests/vouchers.test.js', last, last + test % (name, ok))
    if not years: return [('mails/voucher.html', '<p>Valid until {{end}}</p>', '<p>It has no end date.</p>'), tests('a code has no end date', 'true')]
    made = "  return { code: randomCode(12), amount, used: false };\n}\n"
    return [('src/vouchers/create.js', "'insert into vouchers (code, amount, used) values (?, ?, 0)', voucher.code, voucher.amount)", "'insert into vouchers (code, amount, valid_until, used) values (?, ?, ?, 0)', voucher.code, voucher.amount, voucher.end)"),
        ('src/vouchers/create.js', made, f"""  return {{ code: randomCode(12), amount, used: false, end: yearsFromNow({years}) }};
}}

function yearsFromNow(years) {{
  const day = new Date();
  day.setFullYear(day.getFullYear() + years);
  return day;
}}
"""), ('src/vouchers/use.js', "  if (!v) return { ok: false, price };\n", "  if (!v || new Date() > new Date(v.valid_until)) return { ok: false, price };\n"), tests('a code stops after its end date', 'false')]

MAIL = """<h1>A gift from Kettle &amp; Leaf</h1>
<p>It is worth {{amount}} euros.</p>
<p>Your code: {{code}}</p>
<p>Type it in when you pay for your tea.</p>
"""
LANGUAGE = """import { LANGUAGES, setLanguage, t } from './texts.js';

/** The language of the last visit. On the first visit the browser says which one it is. */
export function firstLanguage() {
  const wanted = localStorage.getItem('language') || navigator.language.slice(0, 2);
  return LANGUAGES.includes(wanted) ? wanted : 'en';
}

export function LanguageMenu({ remember }) {
  const choose = language => {
    if (remember) localStorage.setItem('language', language);
    setLanguage(language);
  };
  return (
    <select value={firstLanguage()} onChange={e => choose(e.target.value)}>
      {LANGUAGES.map(l => <option value={l}>{t(`language.${l}`)}</option>)}
    </select>
  );
}
"""
IMPORT = """import csv
import sys

from database import connect

def rides(path):
    with open(path) as f:
        for row in csv.DictReader(f):
            yield row['date'], float(row['km']), int(row['minutes']), row['route']

def bring_in(path, database):
    with connect(database) as db:
        db.executemany('insert into ride (date, km, minutes, route) values (?, ?, ?, ?)', rides(path))

if __name__ == '__main__':
    if '--only-read' in sys.argv: print(sum(1 for _ in rides('backup/rides.csv')), 'rides read')
    else: bring_in('backup/rides.csv', database='test')
"""
CLIMB = '''def climbed(heights):
    """Meters up. Bumps under 3 meters are mistakes of the phone."""
    total, low = 0, heights[0]
    for h in heights:
        if h - low >= 3:
            total += h - low
            low = h
        low = min(low, h)
    return total
'''
STORED = """
def saved(area):
    file = STORE / f'{area}.tiles'
    return file.read_bytes() if file.exists() else None

def save(area, tiles):
    STORE.mkdir(parents=True, exist_ok=True)
    (STORE / f'{area}.tiles').write_bytes(tiles)
    return tiles

def draw_map(ride):
"""
GARDEN = """{
  "name": "Night garden",
  "light": 0.3,
  "sprinklers": [
    { "x": 12, "on": 3, "off": 2 },
    { "x": 31, "on": 4, "off": 1 }
  ],
  "mailbox": { "x": 48 }
}
"""
SWITCH = """    sprinkler.time = (sprinkler.time || 0) + seconds;
    sprinkler.on = sprinkler.time % (sprinkler.on_for + sprinkler.off_for) < sprinkler.on_for;
"""
NEAR = """
/** The water reaches 2 fields to each side. */
function near(sprinkler, snail) {
  return Math.abs(sprinkler.x - snail.x) <= 2;
}
"""
STARS_DRAWN = """  for (const star of visible(place, time)) dot(canvas, star, star.light);
"""
PLANETS_DRAWN = """  for (const planet of planets(place, time)) dot(canvas, planet, planet.light, planet.name);
"""
PLANETS = """import { height } from './angles.js';
import { ORBITS, placeOn } from './orbits.js';

/** The planets that stand above the roofs at this hour. */
export function planets(place, time) {
  const all = ORBITS.map(orbit => ({ name: orbit.name, light: orbit.light, ...placeOn(orbit, time) }));
  return all.filter(planet => height(planet, place, time) > 10);
}
"""
OLD_SAVES = """
/** Before version 10 the name of a saved game held the version. The newest one is taken over. */
export function moveOldSaves() {
  if (localStorage.getItem(KEY)) return;
  const old = Object.keys(localStorage).filter(k => k.startsWith('save-')).sort(byVersion).pop();
  if (old) localStorage.setItem(KEY, localStorage.getItem(old));
}

const byVersion = (a, b) => a.slice(5).localeCompare(b.slice(5), 'en', { numeric: true });
"""

# session: (what its code does, (file, name of the piece, what the piece does), ...)
SAYS = {
    'vouchers': ('A customer buys a voucher, gets its code by mail, and pays with it once.', ('src/vouchers/create.js', 'createVoucher', 'Makes a voucher with a secret code, saves it, and mails it.'),
        ('src/vouchers/use.js', 'useVoucher', 'Marks the code as used in one step, so two orders cannot share it.'), ('src/cart/pay.js', 'pay', 'Takes the value of the voucher off the price before the card is charged.')),
    'languages': ('The shop shows its texts in the language of the customer and remembers a choice.', ('src/language.js', 'firstLanguage', 'Takes the language of the last visit, or else the one of the browser.'), ('src/language.js', 'LanguageMenu', 'Lets the customer choose a language and remembers it.'),
        ('src/header.js', 'Header', 'Puts the menu for the language into the header of every page.')),
    'old-rides': ('Your old rides are read from the backup and saved in the diary.', ('tools/import.py', 'import.py', 'Reads date, kilometers, minutes and route of each ride, and saves all rides at once.')),
    'climb': ('Each ride shows its climbed meters, and its map is kept on this computer.', ('src/climb.py', 'climbed', 'Adds up all ways up and leaves out bumps under 3 meters.'), ('src/map.py', 'saved', 'Looks for the map on this computer first.'), ('src/map.py', 'draw_map', 'Draws the saved map, and downloads it only when it is missing.')),
    'level-7': ('Sprinklers switch on and off at night, and the snail gets wet only near one.', ('src/water.js', 'water', 'Switches each sprinkler on and off and wets a snail that is near.'), ('src/water.js', 'near', 'Says whether the snail is within 2 fields of a sprinkler.')),
    'planets': ('The page draws the planets like stars, with their names.', ('src/planets.js', 'planets', 'Calculates where each planet stands and keeps those above the roofs.'), ('src/page.js', 'drawSky', 'Draws the stars first, then the planets with their names.')),
    'saved-games': ('A saved game keeps its name when the game gets a new version.', ('src/save.js', 'moveOldSaves', 'Finds the newest game that was saved under an old name and keeps it.'), ('src/save.js', 'loadGame', 'Loads the game under the name that never changes.'), ('src/save.js', 'saveGame', 'Saves the game under the name that never changes.'))}
def says(session, valid):
    """valid: how long a voucher is valid, as soon as its code holds that."""
    if session != 'vouchers' or not valid: return SAYS[session]
    about, create, use, pay = SAYS['vouchers']
    if valid == 'No end': return about + ' A voucher has no end date.', create, use, pay
    return about + f' A voucher is valid for {valid}.', ('src/vouchers/create.js', 'newVoucher', f'Gives each voucher an end date, {valid} after it was bought.'), (*use[:2], 'Refuses a code after its end date, and marks a used one in one step.'), create, pay
