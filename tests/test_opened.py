"""What the owner opens beside the page: words that look like tags, a folder with an odd link, a closed folder and a damaged picture. python3 tests/test_opened.py [PATH of pictures]"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('opened: SKIPPED, there is no node or no browser here'); sys.exit(0)
from invented import MIN, NOW, Session, live
from agentview.app import App
from agentview.projects import short_id
from agentview.server import Server
from agentview.sources import Home
from agentview.store import Store
tmp = tempfile.mkdtemp(); os.environ['AGENTVIEW_STATE'] = tmp + '/state'; os.makedirs(tmp + '/state'); root, home = tmp + '/claude', tmp + '/soap'; os.makedirs(home + '/closed')

s = Session(root, home); s.title('custom-title', 'soap'); s.ask(NOW - 30 * MIN, 'Put the <img> inside the <table> and make the <a> tag blue. Remove <b> from the title.')
for name, text in (('loop.py', 'a = 1\n'), ('list.py', 'b = 2\n'), ('closed/inner.py', 'c = 3\n'), ('photo.png', 'This is no picture.'), ('README.md', '<div align="center">\n<h1>Soap</h1>\n</div>\n\nA shop for soap.<br>It is small.\n')):
    open(f'{home}/{name}', 'w').write(text); s.tool(NOW - 20 * MIN, NOW - 19 * MIN, 'Write', data=dict(type='create', filePath=f'{home}/{name}', content=text, structuredPatch=[], originalFile=None), file_path=f'{home}/{name}', content=text)
s.say(NOW - 10 * MIN, 'I wrote closed/inner.py, photo.png and README.md. A line break is written <br> there.\n\nShould the <h1> be a <span> or a <div>?'); live(root, s, name='soap', pid=os.getpid())
os.remove(home + '/loop.py'); os.symlink('loop.py', home + '/loop.py'); os.chmod(home + '/closed', 0)
q = Session(root, tmp + '/quiet'); q.title('custom-title', 'quiet'); q.ask(NOW - 40 * MIN, 'Paint the door.'); q.say(NOW - 35 * MIN, 'I begin.'); q.ask(NOW - 30 * MIN, 'Go on.'); live(root, q, 'busy', name='quiet', pid=os.getpid())
n = Session(root, tmp + '/newer'); n.title('custom-title', 'newer'); n.ask(NOW - 30 * MIN, 'Paint the wall.'); live(root, n, 'busy', name='newer', pid=os.getpid()); [n.f.write(json.dumps(dict(type='turn', words=f'Part {i} is painted.')) + '\n') for i in range(6)]; n.f.flush()
store = Store(tmp + '/db'); app = App(Home(root, store=store), store, '', opener=False); app.may_open = False; web = Server(0, app, app.actions())
for f in (web.serve_forever, app.run): threading.Thread(target=f, daemon=True).start()
while not app.works or app.home.unread: time.sleep(.05)
pid = lambda x: short_id(app.find(x.id)['project']['key'])
p = subprocess.run(['node', ROOT + '/tests/opened.mjs', f'http://127.0.0.1:{web.port}/', pid(s), json.dumps([[pid(x), x.id] for x in (q, n)]), *sys.argv[1:2]], timeout=95); app.stopping = True; app.wake.set(); os.chmod(home + '/closed', 0o700)
print('opened:', 'wrong' if p.returncode else 'all right'); sys.exit(bool(p.returncode))
