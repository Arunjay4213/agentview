"""The command `agentview`. Run `agentview --help` for the list."""
import argparse
import errno
import http.client
import json
import os
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time

from . import remote as L
from . import times
from .installer import say
from .state import NOT_ASKED, OFF, ON
from .version import VERSION

PORT = 4517
NOTES = {ON: 'A small model of your own Claude plan writes the short sentences. It gets parts of your sessions. To switch it off: agentview set small-model off', OFF: 'The small model is switched off, and nothing is sent to it. To switch it on: agentview set small-model on',
         NOT_ASKED: 'The first page asks you once whether a small model of your Claude plan may write the short sentences. It would get parts of your sessions. Until you answer, nothing is sent to it. To answer here: agentview set small-model on (or off)'}

def when(t): return times.at(t, '%b %-d, %-I:%M %p') if t else 'never'
def state(name=''):
    from .app import state_dir
    return os.path.join(state_dir(), name) if name else state_dir()

def unread(works):
    """Kinds of records that this version does not know, with their number."""
    out = {}
    for w in works:
        for k, n in [*w['unknown'].items(), ('damaged lines', w['bad'])]:
            if n: out[k] = out.get(k, 0) + n
    return out

# -- the page ----------------------------------------------------------------

def actions(app):
    """Everything the browser can ask for. A new action is one line here."""
    s, t = app.store, app.thinker
    def status(q):
        return dict(agentview=True, state=state(), folder=app.home.root, sessions=len(app.works), active=sum(w['decision']['state'] in L.S.ACTIVE for w in app.works), zone=app.zone, unread=unread(app.works),
                    model=dict(state=t.model.state, calls=t.model.calls, tokens=t.model.tokens, failures=t.model.failures, trouble=t.trouble), machines=[r.status() for r in app.remotes], problem=app.unread_why, opener=app.opener.on)
    d = app.actions(); d['read']['/status'] = status; return d

def running(port):
    """The status of our own Agentview on this port, 'OTHER' for any other program, None when the port is free."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        c.request('GET', '/status'); d = json.loads(c.getresponse().read(1_000_000))
        return d if isinstance(d, dict) and d.get('agentview') and d['state'] == state() else 'OTHER'   # on a shared computer it can be the one of another user
    except ConnectionRefusedError: return None
    except (OSError, http.client.HTTPException, ValueError): return 'OTHER'
    finally: c.close()

def saved_port():
    try:
        with open(state('port')) as f: return int(f.read())
    except (OSError, ValueError): return PORT

END_WITHIN = 4   # seconds
def stop_on_signal(stop):
    """Ends the program in an orderly way, and in any case soon: an update waits for it. What was not written then is read again from the records after the next start."""
    def end(*_): stop(); t = threading.Timer(END_WITHIN, os._exit, (0,)); t.daemon = True; t.start()
    for s in (signal.SIGTERM, signal.SIGINT): signal.signal(s, end)

def serve(a):
    from .codeview import few_areas; few_areas()
    from .app import App
    from .mind import Model
    from .opener import open_page
    from .server import Server
    from .sources import Home, rules_of
    from .store import LOST, open_store, trouble
    from .thinker import Thinker
    port = a.port or PORT; url = f'http://127.0.0.1:{port}/'; there = running(port)
    if there == 'OTHER': say(f'Port {port} is used by another program. Choose another one, for example: agentview serve --port {port + 10}'); return 2
    if there:
        say(f"Agentview {'is already starting' if there.get('starting') else 'already runs'}: {url}")
        if not a.no_open: open_page(url)
        return 0
    try: server = Server(port, None, {'read': {'/status': lambda q: dict(agentview=True, state=state(), starting=True)}, 'do': {}})   # first: opening the store can take minutes, and the page says so meanwhile
    except OSError as e: say(f'Port {port} cannot be used: {e.strerror}.'); return 2
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try: store = open_store(state('agentview.db'))
    except (sqlite3.Error, OSError) as e: say(trouble(e, state('agentview.db')).split('. ')[0] + '. Agentview does not start.'); return 1
    if (aside := store.get('put aside')) and not aside['told']: say(LOST.format('', aside['file']) + '.')
    home = Home(store=store)
    # The work of another machine brings its own rules: the same path on this machine can hold something else.
    thinker = Thinker(store, Model(), rules=lambda p: rules_of(p['folder'], home.root) if p.get('local', True) else p.get('rules', ''),
                       looked=lambda: app.looked())
    app = App(home, store, url, thinker, opener=not a.no_open)
    with open(state('port'), 'w') as f: f.write(str(port))
    links = L.Links(state('machines.json'), store, app.remotes, app.wake.set)
    def follow():
        while not app.stopping: links.look(); time.sleep(5)
    def stop(): store.ending = app.stopping = True; app.wake.set()
    stop_on_signal(stop)
    server.begin(app, actions(app)); threading.Thread(target=follow, daemon=True).start()
    say(f'Agentview runs: {url}', f'It reads {home.root} and changes nothing there. Stop it with Ctrl+C.', NOTES[app.model_state()])
    app.run(); store.flush()
    shutil.rmtree(thinker.model.dir, ignore_errors=True)
    return 0

def demo(a):
    from .demo import demo
    return demo(a)

def start(a):
    from .manage import start_in_terminal
    why = start_in_terminal(os.getcwd()); why and say(why); return 1 if why else 0

def open_it(a):
    from .opener import open_page
    port = a.port or saved_port(); url = f'http://127.0.0.1:{port}/'
    if not isinstance(running(port), dict): say('Agentview does not run. Start it with: agentview serve'); return 1
    if open_page(url) == 'NO_BROWSER': say(f'No browser was found. Open this address: {url}')
    return 0

def recaps(a):
    """The one number that says whether the page saves you questions."""
    from .recaps import DAYS, count, messages
    db = state('agentview.db'); zone = None
    if os.path.exists(db):
        with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as d: zone = json.loads((d.execute("select v from kv where k='zone'").fetchone() or ['null'])[0])
        d.close()
    times.use(zone); span = DAYS * 86400_000; now = int(time.time() * 1000)
    try: mid = times.day(a.day) if a.day else now - span
    except ValueError: say(f'"{a.day}" is not a day. Write it like 2026-12-27.'); return 2
    rows = messages(os.path.expanduser('~/.claude'), mid - span, min(now, mid + span)); on = times.at(mid, '%b %-d')
    say('How often you asked an agent on this computer where things stand, for each 100 messages that you typed:')
    for name, x in ((f'{DAYS} days before {on}', count(rows, mid - span, mid)), (f'{on} to {times.at(min(now, mid + span), "%b %-d")}', count(rows, mid, mid + span))):
        n, m = x['all'], x['calm']; say(f'  {name}: ' + (f"{n['rate']} ({n['asked']} of {n['messages']:,})." + (f" Without the three sessions that asked most: {m['rate']}." if n['asked'] and m['messages'] else '') if n['messages'] else 'no messages.'))
    say('A plain rule counts this and finds a little more than half of such questions. Compare the two lines as a hint, not as a proof.'); return 0

def status(a):
    from .store import damaged
    port = a.port or saved_port(); d = running(port); problems = []; say(f'Version:      {VERSION}')
    if isinstance(d, dict) and d.get('starting'): say(f'Agentview is still starting: http://127.0.0.1:{port}/', 'After an update this can take some minutes.')
    elif isinstance(d, dict):
        d['model'].setdefault('state', ON if d['model'].get('on', True) else OFF)   # the one that runs can still be an earlier version
        say(f'Agentview runs: http://127.0.0.1:{port}/', f"Reads:        {d['folder']} ({d['sessions']} recent session{'' if d['sessions'] == 1 else 's'}, {d['active']} active, other machines included)")
        for m in d['machines']:
            say(f"Machine:      {m['name']}: " + {L.HERE: 'answers', L.OFF: f"does not answer, last seen {when(m['last_seen'])}", L.NEVER_REACHED: 'was never reached', **L.WAITS}[m['reach']])
            if m['problem']: problems.append(f"{m['name']}: {m['problem']}")
        m = d['model']; say(f"Small model:  { {ON: '', OFF: 'switched off, ', NOT_ASKED: 'not asked yet: nothing is sent to it before you say yes on the first page. '}[m['state']]}{m['calls']:,} calls, {m['tokens']:,} tokens so far", f"Opens itself: {'yes' if d['opener'] else 'no, it is switched off on the page'}")
        times.use(d.get('zone'))
        if d.get('unread'): say('Not known:    ' + ', '.join(f'{n} x {k}' for k, n in sorted(d['unread'].items(), key=lambda i: -i[1])[:12]) + ' (kinds of records that this version skips)')
        if d['problem']: problems.append(d['problem'])
        if m['trouble']: problems.append(f"The small model: {m['trouble']['why']}")
    else:
        say(f'Agentview does not run at port {port}. Start it with: agentview serve')
        if d == 'OTHER': problems.append(f'Another program uses port {port}.')
        if os.path.exists(state('agentview.db')):
            try:
                db = sqlite3.connect(f"file:{state('agentview.db')}?mode=ro", uri=True); n, = db.execute('select count(distinct sid) from fold').fetchone(); m = db.execute("select v from kv where k='model'").fetchone(); m = json.loads(m[0]) if m else {}; db.close()
                say(f"Remembered:   {n} sessions, {m.get('calls', 0):,} calls of the small model, {m.get('tokens', 0):,} tokens")
            except sqlite3.Error as e: problems.append(f"The database {state('agentview.db')} is damaged. The next start of Agentview puts it aside and reads the records anew." if damaged(e) else f'The database cannot be read: {e}')
    from .tidy import left_behind
    problems += left_behind(os.path.dirname(state('x')))
    if not shutil.which('claude') and not (isinstance(d, dict) and d.get('model', {}).get('state', ON) != ON): problems.append('The command `claude` was not found here, so there are no plain-English notes.')
    say('Problems:     ' + ('none' if not problems else ''), *(f'  - {p}' for p in problems)); return 0

SETTINGS = {'time-zone': 'the zone of all times, such as America/Chicago. "system" means the one of this computer',
            'small-model': 'on or off. Before you have said one of them, and when it is off, `claude` is never started for notes and nothing is sent. The page then shows only what stands in the records',
            'model-processes': 'how many small model processes may run at once, 1 to 6. The default is 2',
            'leave-out': 'folders on this computer that Agentview leaves out, with ":" between them. "none" means no folder. A file .agentview-ignore in a folder does the same. What was stored of them is deleted'}

def settings(a):
    from . import private
    from .store import Store, trouble
    v = a.value
    try: s = Store(state('agentview.db'))
    except sqlite3.Error as e: say(trouble(e, state('agentview.db')) + '.'); return 1
    if a.name and a.name not in SETTINGS: say(f'There is no setting {a.name}. There are: ' + ', '.join(SETTINGS)); return 2
    if a.name and v is not None:
        if a.name == 'time-zone':
            if v != 'system' and not times.valid(v): say(f'The time zone {v} is not known. An example: America/Chicago'); return 2
            s.set('zone', None if v == 'system' else v)
        elif a.name == 'small-model':
            if v not in ('on', 'off'): say('Give on or off.'); return 2
            s.set('small model', v)
        elif a.name == 'model-processes':
            if v not in tuple('123456'): say('Give a number from 1 to 6.'); return 2
            s.set('model processes', int(v))
        else: private.leave_out([] if v == 'none' else [os.path.abspath(os.path.expanduser(f)) for f in v.split(':') if f])
    now = {'time-zone': s.get('zone') or f"system ({times.use(None) or 'not known'})", 'small-model': {NOT_ASKED: 'not asked yet'}.get(x := s.get('small model'), x), 'model-processes': s.get('model processes') or 2, 'leave-out': ':'.join(private.left_folders()) or 'none'}
    for n in [a.name] if a.name else SETTINGS: say(f'{n}: {now[n]}', f'    {SETTINGS[n]}')
    if a.name and v is not None: say('A running Agentview uses it within a few seconds.')
    return 0

# -- the second machine ----------------------------------------------------------

def link_line(a):
    """Everything the owner's machine has to know, as one line."""
    return f"agentview-link {L.private_address(a.listen)} {a.port or L.PORT} {L.read_token(state('collect-token'), create=True)}"

def collect(a):
    from .codeview import few_areas; few_areas()
    from .sources import Home
    from .store import open_store, trouble
    port = a.port or L.PORT
    try:
        address = L.private_address(a.listen); token = L.read_token(state('collect-token'), create=True)
        if a.link: say(link_line(a)); return 0
    except (OSError, ValueError) as e: say(str(e)); return 2
    server = None; waiting = False   # until its store is open, a signal ends the program at once
    while not server:
        try: server = L.CollectServer(address, port, token)   # first: opening the store can take minutes, and it says so meanwhile
        except OSError as e:
            if e.errno == errno.EADDRNOTAVAIL:   # after a start of the machine, a private network needs some seconds
                if not waiting: say(f'This machine does not have the address {address} yet. Waiting for it.'); waiting = True
                time.sleep(5); continue
            try: L.ask(address, port, token); say('The collector already runs.'); return 0
            except L.Starting: say('The collector already runs.'); return 0
            except (L.NotUsable, OSError, http.client.HTTPException, ValueError): say(f'Port {port} at {address} cannot be used: {e.strerror}.'); return 2
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try: store = open_store(state('collect.db'))   # its own file: the page can run on this machine too
    except (sqlite3.Error, OSError) as e: say(trouble(e, state('collect.db')).split('. ')[0] + '. The collector does not start.'); return 1
    collector = L.Collector(Home(store=store)); stop_on_signal(collector.stop); server.collector = collector
    say(f'The collector answers at {address} port {port}, only with the token. It reads only while somebody asks.')
    collector.run(); collector.store.flush(); return 0

def add_machine(a):
    from . import installer
    if not L.NAME.fullmatch(a.name): say('A name has letters, digits, "-" and "_", and at most 40 of them.'); return 2
    path = state('machines.json'); port = a.port or L.PORT; host = a.ssh or a.name; address = a.address or 'auto'
    try: machines = L.load_machines(path); address == 'auto' or L.private_address(address)
    except (OSError, ValueError) as e: say(str(e)); return 2
    if a.by_hand:
        say(f'1. Copy agentview.tar.gz to {a.name} and unpack it there in an empty folder.', f'2. Run there: sh install.sh --collect {address} --port {port}', '3. It prints a line that starts with "agentview-link". Paste that line here and press Enter:'); out = sys.stdin.readline()
    else:
        if host.startswith('-'): say('That is not the name of a machine.'); return 2
        script = f'd=$(mktemp -d) && tar xzf - -C "$d" && sh "$d/install.sh" --collect {address} --port {port}; r=$?; rm -rf "$d"; exit $r'
        say(f'Connecting once to {host} with ssh, to install the part that reads the sessions there.', 'Later Agentview uses no ssh: it asks that part over the private network.', '')
        p = subprocess.run(['ssh', '--', host, 'sh -c ' + shlex.quote(script)], input=installer.archive(), stdout=subprocess.PIPE); out = p.stdout.decode('utf-8', 'replace')
        say(*(f'  {host}: {l}' for l in out.splitlines() if l.strip() and not l.startswith('agentview-link ')))
        if p.returncode: say('', 'It did not work. Nothing was changed on this machine.', *([f'The last lines from {a.name} are above.'] if out.strip() else [f'ssh ended with code {p.returncode}, and nothing came from {a.name}. What ssh says about it stands above.' ]), f'To do it by hand: agentview add-machine {a.name} --by-hand'); return 1
    line = next((l.split() for l in out.splitlines() if l.startswith('agentview-link ')), [])
    try: _, address, port, token = line; address, port = L.private_address(address), int(port)
    except ValueError: say('There was no usable line that starts with "agentview-link". Nothing was changed on this machine.'); return 1
    machines[a.name] = dict(address=address, port=port, token=token); L.save_machines(path, machines); say('', f'{a.name} is in the list. A running Agentview starts to follow it within 5 seconds.')
    if not address.startswith('100.') and ':' not in address and not address.startswith('127.'): say(f'{address} does not look like a Tailscale address. On an ordinary network the text travels without encryption.')
    till = time.time() + installer.PATIENCE
    while True:
        try: L.ask(address, port, token, after=2 ** 60); break
        except L.Starting:
            if time.time() > till: say('It runs there and is still starting. The page shows its sessions as soon as it is ready.'); return 0
            time.sleep(1)
        except (L.NotUsable, OSError, http.client.HTTPException, ValueError): break
    try: L.ask(address, port, token, after=2 ** 60); say('Checked: it answers.')
    except (L.NotUsable, OSError, http.client.HTTPException, ValueError) as e: say(f'It does not answer yet: {e or type(e).__name__}', 'Check that both machines are in the same private network, then run: agentview status'); return 1
    return 0

def remove_machine(a):
    path = state('machines.json'); machines = L.load_machines(path)
    if a.name not in machines: say(f'There is no machine {a.name} in the list.'); return 1
    del machines[a.name]; L.save_machines(path, machines)
    say(f'{a.name} is no longer followed. What was copied from it is deleted by the running Agentview, or at its next start.', 'The part on that machine still runs. To remove it, run there: sh ~/.local/share/agentview/uninstall.sh'); return 0

# --------------------------------------------------------------------------------

def main():
    from . import installer
    top = argparse.ArgumentParser(prog='agentview', description='See and understand what your coding agents are doing.'); top.add_argument('--version', action='version', version=f'agentview {VERSION}'); subs = top.add_subparsers(metavar='COMMAND', required=True)
    def command(name, run, help, *options):
        p = subs.add_parser(name, help=help, description=help); p.set_defaults(run=run)
        for flags, more in options: p.add_argument(*flags.split(), **more)
    def flag(names, help): return names, dict(action='store_true', help=help)
    port = ('--port', dict(type=int, metavar='N', help='another port'))
    command('serve', serve, 'start the page on this computer', port, flag('--no-open', 'never open the browser'))
    command('demo', demo, 'show the page with invented work. Reads none of your sessions and asks no model', port, flag('--no-open', 'do not open the browser'))
    command('start', start, 'start claude in this folder, in tmux, so that you can also answer it on the page')
    command('open', open_it, 'open the page in the browser', port)
    command('status', status, 'show what is read, what the small model used, and problems', port)
    command('recaps', recaps, 'how often you still ask an agent where things stand, before and after a day', ('day', dict(nargs='?', metavar='DAY', help='for example the day of the install, 2026-12-27')))
    command('set', settings, 'show or change a setting: time-zone, small-model, model-processes, leave-out', ('name', dict(nargs='?', metavar='NAME')), ('value', dict(nargs='?', metavar='VALUE')))
    command('add-machine', add_machine, 'also follow the sessions of another machine. Uses ssh once', ('name', dict(metavar='NAME', help='the name on the page, and the name for ssh')), ('--ssh', dict(metavar='HOST', help='the name for ssh, when it is another one')),
            ('--address', dict(metavar='ADDRESS', help='its private address. Without this, its Tailscale address is used')), port, flag('--by-hand', 'print the steps instead of using ssh'))
    command('remove-machine', remove_machine, 'stop following another machine', ('name', dict(metavar='NAME')))
    command('collect', collect, 'on the other machine: answer the questions of the page', ('--listen', dict(metavar='ADDRESS', required=True, help='one private address of this machine')), port, flag('--link', 'only print the line that the other side needs. It holds the token'))
    command('install', installer.install, 'install or update for the current user. Used by install.sh', ('--collect', dict(metavar='ADDRESS', help='install the part for another machine. "auto" takes the Tailscale address')), port, ('--small-model', dict(metavar='on|off', dest='small_model', help='may a small model of your Claude plan write the short sentences? It gets parts of your sessions. Without this the first page asks once')))
    command('uninstall', installer.uninstall, 'remove what the install made', flag('--all', 'also delete the cache'))
    a = top.parse_args(); os.umask(0o077) if a.run in (serve, collect) else None; return a.run(a)   # what it writes is only for this user

if __name__ == '__main__': sys.exit(main())
