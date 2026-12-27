"""Install, update and uninstall for the current user. Standard folders only, no sudo, no questions.

What the install makes: the program folder, one command, and one service (or a plain background start).
It writes down which folders it had to make and what it switched on, so that uninstall removes exactly that.
"""
import io
import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time

from . import remote as L

HOME = os.path.expanduser('~')
PROGRAM = os.path.join(HOME, '.local/share/agentview')
COMMAND = os.path.join(HOME, '.local/bin/agentview')
NOTES = os.path.join(PROGRAM, 'installed.json')
PARTS = ('agentview', 'page', '__main__.py', 'install.sh', 'uninstall.sh')
SERVE, COLLECT = 'serve', 'collect'                       # what a service does
NAMES = {SERVE: 'agentview', COLLECT: 'agentview-collect'}
SYSTEMD, LAUNCHD, PLAIN = 'SYSTEMD', 'LAUNCHD', 'PLAIN'   # who keeps it running
UNIT = os.path.join(HOME, '.config/systemd/user')
AGENTS = os.path.join(HOME, 'Library/LaunchAgents')
MARK = '# Made by the installer of Agentview.'
ENTRY = "import sys\nfrom agentview.__main__ import main\nsys.exit(main())\n"

def say(*lines):
    try: print(*lines, sep='\n', flush=True)
    except BrokenPipeError: sys.stdout = open(os.devnull, 'w')   # for example `| head`: an install must still come to its end
def run(*cmd):
    env = dict(os.environ); own = f'/run/user/{os.getuid()}'
    if not env.get('XDG_RUNTIME_DIR') and os.path.isdir(own): env['XDG_RUNTIME_DIR'] = own   # after "su - sam" it is missing, and then systemctl does not find the services of this user
    try: return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', env=env)
    except FileNotFoundError as e: return subprocess.CompletedProcess(cmd, 127, '', str(e))
def short(p): return '~' + p[len(HOME):] if p.startswith(HOME + '/') else p

# -- the program as one file -------------------------------------------------------

def files():
    """{name: content} of everything that is shipped. Only these places are looked at."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); ship = os.path.join(root, 'ship') if os.path.exists(os.path.join(root, 'ship/install.sh')) else root
    paths = {f'agentview/{f}': os.path.join(root, 'agentview', f) for f in os.listdir(os.path.join(root, 'agentview')) if f.endswith('.py') and not f.startswith('.')}
    for d, ds, fs in os.walk(os.path.join(root, 'page')):
        ds[:] = [x for x in ds if not x.startswith('.')]
        paths.update((os.path.relpath(os.path.join(d, f), root), os.path.join(d, f)) for f in fs if not f.startswith('.'))
    paths.update((f, os.path.join(ship, f)) for f in ('install.sh', 'uninstall.sh')); out = {'__main__.py': ENTRY.encode()}
    if 'page/index.html' not in paths: raise SystemExit('page/index.html is missing. The program is not complete.')
    for name, p in sorted(paths.items()):
        with open(p, 'rb') as f: out[name] = f.read()
    return out

def archive():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w:gz') as t:
        for name, body in files().items(): i = tarfile.TarInfo(name); i.size, i.mode, i.mtime = len(body), 0o644, int(time.time()); t.addfile(i, io.BytesIO(body))
    return b.getvalue()

# -- the service ----------------------------------------------------------------------

def manager():
    if sys.platform == 'darwin': return LAUNCHD if shutil.which('launchctl') else PLAIN
    return SYSTEMD if shutil.which('systemctl') and run('systemctl', '--user', 'show-environment').returncode == 0 else PLAIN

def service_env():
    """A service does not get the settings of the shell. PATH is needed to find `claude`, and in WSL the Windows browser."""
    return {k: os.environ[k] for k in ('PATH', 'CLAUDE_CONFIG_DIR', 'AGENTVIEW_STATE', 'XDG_STATE_HOME') if os.environ.get(k)}

def unit(role, args):
    def q(s): return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'
    # The model runs inside this service as `claude`, about 250 MB for each of its at most 4 calls at a time. The collector starts no model.
    memory = 'MemoryHigh=1500M\nMemoryMax=2G' if role == SERVE else 'MemoryHigh=300M\nMemoryMax=500M'
    return f"""{MARK} Update: run install.sh again. Remove: run uninstall.sh.
[Unit]
Description=Agentview: {'shows what your coding agents are doing' if role == SERVE else 'answers the Agentview page on another machine'}

[Service]
ExecStart={' '.join(q(a.replace('$', '$$')) for a in args)}
{chr(10).join(f'Environment={q(f"{k}={v}")}' for k, v in service_env().items())}
Restart=on-failure
RestartSec=15
# 2 means that it cannot work as it was set up, for example because the port is taken
RestartPreventExitStatus=2
TimeoutStopSec=15
UMask=0077
# It should never be in the way of real work
Nice=10
CPUWeight=20
IOWeight=20
{memory}
# When memory is short, only the biggest process inside ends, not the whole service
OOMPolicy=continue
OOMScoreAdjust=500

[Install]
WantedBy=default.target
"""

def plist(role, args, log):
    return plistlib.dumps(dict(Label=f'local.{NAMES[role]}', ProgramArguments=args, EnvironmentVariables=service_env(), RunAtLoad=True, KeepAlive=dict(SuccessfulExit=False), ThrottleInterval=30,
                               ProcessType='Background', Nice=10, LowPriorityIO=True, Umask=0o077, WorkingDirectory=HOME, StandardOutPath=log, StandardErrorPath=log))

def service_file(kind, role): return os.path.join(UNIT, NAMES[role] + '.service') if kind == SYSTEMD else os.path.join(AGENTS, f'local.{NAMES[role]}.plist')
def pid_file(state, role): return os.path.join(state, f'{role}.pid')

def domains(): return f'gui/{os.getuid()}', f'user/{os.getuid()}'   # the second one is for a Mac that nobody uses at the screen

PATIENCE = 180   # seconds
def alive(role):
    """The numbers of all processes of this install with this part, also when they were started by hand. A process that only has the name somewhere in its arguments is another program."""
    if not os.path.exists('/proc/self/cmdline'): return [int(l.split(None, 1)[0]) for l in run('ps', '-ww', '-u', str(os.getuid()), '-o', 'pid=,args=').stdout.split('\n') if re.match(rf' *\d+ (?:(?! -).)* -I {re.escape(PROGRAM)} {role}( |$)', l)]
    out = []
    for d in os.listdir('/proc'):
        try:
            if not d.isdigit() or os.stat('/proc/' + d).st_uid != os.getuid(): continue
            with open(f'/proc/{d}/cmdline', 'rb') as f: args = f.read().decode(errors='replace').split('\0')
        except OSError: continue   # it ended just now
        if args[1:4] == ['-I', PROGRAM, role]: out.append(int(d))
    return out
def end(role, pids):
    """Ends these processes of ours, and says whether they are gone."""
    for sig, seconds in ((signal.SIGTERM, 10), (signal.SIGKILL, 2)):
        for p in set(pids) & set(alive(role)):
            try: os.kill(p, sig)
            except ProcessLookupError: pass
        till = time.time() + seconds
        while set(pids) & set(alive(role)):
            if time.time() > till: break
            time.sleep(.1)
        else: return True
    return False
def last_lines(kind, state, role, n=6):
    if kind == SYSTEMD: out = run('journalctl', '--user', '-u', NAMES[role], '-n', str(n), '-o', 'cat', '--no-pager').stdout
    else:
        try:
            with open(os.path.join(state, role + '.log'), errors='replace') as f: out = f.read()
        except OSError: out = ''
    return [l for l in out.split('\n') if l.strip()][-n:]

def stop(state, role):
    """Stops the service in every form in which an earlier install may have started it."""
    if os.path.exists(service_file(SYSTEMD, role)): run('systemctl', '--user', 'stop', NAMES[role])
    if os.path.exists(service_file(LAUNCHD, role)):
        for d in domains(): run('launchctl', 'bootout', f'{d}/local.{NAMES[role]}')
    try:
        with open(pid_file(state, role)) as f: pid = int(f.read())
    except (OSError, ValueError): return
    end(role, [pid]); os.unlink(pid_file(state, role))

def start(kind, state, role, args, log):
    """Returns what went wrong, or None."""
    if kind == PLAIN:
        with open(log, 'ab') as out: p = subprocess.Popen(['nice', '-n', '10'] + args, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True, cwd=HOME)
        with open(pid_file(state, role), 'w') as f: f.write(str(p.pid))
        return None
    if kind == SYSTEMD:
        run('systemctl', '--user', 'daemon-reload'); run('systemctl', '--user', 'reset-failed', NAMES[role]); r = run('systemctl', '--user', 'enable', '--now', NAMES[role])
        return (r.stderr.strip() or 'systemctl failed') if r.returncode else None
    for _ in range(5):   # right after a stop it can still be busy ending the old one
        for d in domains():
            r = run('launchctl', 'bootstrap', d, service_file(LAUNCHD, role))
            if r.returncode == 0: return None
        time.sleep(1)
    return r.stderr.strip() or 'launchctl failed'

def how_to_stop(kind, state, role):
    name = NAMES[role]
    if kind == SYSTEMD: return f'Stop it:   systemctl --user stop {name}', f'Never start it again:   systemctl --user disable {name}', f'See its messages:   journalctl --user -u {name}'
    if kind == LAUNCHD: return f'Stop it:   launchctl bootout gui/$(id -u)/local.{name}', f"See its messages:   {short(os.path.join(state, role + '.log'))}"
    return f'Stop it:   kill $(cat {short(pid_file(state, role))})', 'There is no systemd or launchd here, so it does not start by itself after a restart of the computer. Run the install again then.'

# -- install and uninstall ----------------------------------------------------------------

def load_notes():
    try:
        with open(NOTES) as f: return json.load(f)
    except (OSError, ValueError): return {}

def ours(path):
    try:
        with open(path, errors='replace') as f: return MARK in f.read(500)
    except OSError: return False

def tailscale_address():
    for c in ('tailscale', '/Applications/Tailscale.app/Contents/MacOS/Tailscale'):
        if shutil.which(c):
            r = run(c, 'ip', '-4')
            if r.returncode == 0 and r.stdout.split(): return r.stdout.split()[0]
    return None

def install(a):
    from .__main__ import PORT, link_line, running, state as state_file
    role = COLLECT if a.collect else SERVE; notes = load_notes(); state = notes.get('state') or os.path.abspath(state_dir_name()); made = list(notes.get('made', []))
    os.environ['AGENTVIEW_STATE'] = state; port = a.port or notes.get('ports', {}).get(role) or (L.PORT if a.collect else PORT)
    if os.path.lexists(COMMAND) and not ours(COMMAND): say(f'{short(COMMAND)} already exists and belongs to something else. Nothing was changed.'); return 1
    if a.collect:
        a.listen, a.port = (tailscale_address() if a.collect == 'auto' else a.collect), port
        if not a.listen: say('No Tailscale address was found on this machine. Name its private address: install.sh --collect ADDRESS'); return 1
        try: a.listen = L.private_address(a.listen)
        except ValueError as e: say(str(e)); return 1
    if getattr(a, 'small_model', None) and a.small_model not in ('on', 'off'): say('Give --small-model on or off. Nothing was installed.'); return 1
    body = files(); kind = manager(); python = getattr(sys, '_base_executable', None) or sys.executable   # not the one of a virtual environment, which may be deleted one day

    def folder(d, mode=0o755):
        new = []
        while not os.path.isdir(d): new.append(d); d = os.path.dirname(d)
        for x in reversed(new): os.mkdir(x, mode if x == new[0] else 0o755); made.append(x)
    roles = [r for r in NAMES if r == role or r in notes.get('ports', {})]   # an update also restarts the other part, when both are on this machine
    for r in roles: stop(state, r)
    till = time.time() + 15
    while role in notes.get('ports', {}) and role == SERVE and running(port) and time.time() < till: time.sleep(.3)   # launchd does not wait for the end of the old one
    if role == SERVE and running(port):
        say(f'Port {port} is in use: ' + ('Agentview was started by hand there. Stop it with Ctrl+C and run this again.' if isinstance(running(port), dict) else 'by another program. Run this again with another port, for example: --port ' + str(port + 10)), 'Nothing was installed.')
        for r in roles:
            if r in notes.get('ports', {}): start(kind, state, r, notes['args'][r], os.path.join(state, r + '.log'))
        return 1

    folder(state, 0o700)
    if role == SERVE and getattr(a, 'small_model', None):   # before it starts, so that nothing is sent against the wish of the owner
        from .store import open_store
        s = open_store(os.path.join(state, 'agentview.db')); s.set('small model', a.small_model); s.db.close()
    fresh = os.path.join(PROGRAM, '.new'); folder(PROGRAM); shutil.rmtree(fresh, ignore_errors=True)
    for name, content in body.items():
        p = os.path.join(fresh, name); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f: f.write(content)
    for x in PARTS: remove(os.path.join(PROGRAM, x)); os.rename(os.path.join(fresh, x), os.path.join(PROGRAM, x))
    shutil.rmtree(fresh)
    folder(os.path.dirname(COMMAND)); quoted = [x.replace("'", "'\\''") for x in (python, PROGRAM, state)]   # the state too: the command and the service must speak of the same settings, whatever the shell says
    if os.path.lexists(COMMAND): os.unlink(COMMAND)
    with open(COMMAND, 'w') as f: f.write(f"#!/bin/sh\n{MARK}\nexport AGENTVIEW_STATE='{quoted[2]}'\nexec '{quoted[0]}' -I '{quoted[1]}' \"$@\"\n")
    os.chmod(COMMAND, 0o755)
    notes.update(state=state, made=made, ports=dict(notes.get('ports', {}), **{role: port}), args=dict(notes.get('args', {}), **{role: [python, '-I', PROGRAM, role] + (['--listen', a.listen] if a.collect else []) + ['--port', str(port)]}))
    failed = None
    for r in roles:
        args = notes['args'][r]; log = os.path.join(state, r + '.log'); args[0] = python
        if kind != PLAIN:
            path = service_file(kind, r); folder(os.path.dirname(path))
            if kind == SYSTEMD and not os.path.isdir(os.path.join(UNIT, 'default.target.wants')): made.append(os.path.join(UNIT, 'default.target.wants'))   # systemctl makes it
            with open(path, 'wb') as f: f.write(unit(r, args).encode() if kind == SYSTEMD else plist(r, args, log))
        write_notes(notes)
        if r == COLLECT and kind == SYSTEMD and run('loginctl', 'show-user', str(os.getuid()), '-p', 'Linger', '--value').stdout.strip() != 'yes':
            # Without this, systemd ends the services of a user who is not logged in
            if run('loginctl', 'enable-linger').returncode == 0: notes['linger'] = True; write_notes(notes); say('Switched on "linger" for your user, so that it also runs while nobody is logged in.')
            else: say('It runs only while you are logged in here. To change that, run: sudo loginctl enable-linger ' + os.environ.get('USER', ''))
        failed = start(kind, state, r, args, log) or failed
    began = time.time(); told = answers = False; now = SILENT   # a big database is checked first, so as long as the program lives it is only not ready yet
    while not failed and not answers and time.time() - began < (PATIENCE if alive(role) else 5):
        now = page_state(running(port)) if role == SERVE else collector_state(a.listen, port, state); answers = now == ANSWERS
        if not answers and not told and time.time() - began > 8: told = True; say('It is still starting. After an update this can take some minutes.')
        answers or time.sleep(.3)

    in_path = os.path.dirname(COMMAND) in os.environ.get('PATH', '').split(':')
    say(f"Agentview is {'updated' if 'time' in notes else 'installed'}.", f'  Program:   {short(PROGRAM)}', f'  Command:   {short(COMMAND)}' + ('' if in_path else '   (this folder is not in your PATH, so type the whole name)'),
        f"  Service:   {short(service_file(kind, role)) if kind != PLAIN else 'started in the background'}", f'  Cache:     {short(state)}')
    notes['time'] = int(time.time()); write_notes(notes)
    if now == STARTING: say('', 'It is still starting and goes on by itself. Until then the page says so.')
    elif not answers: say('', 'But it does not answer.' + (f' {failed}' if failed else ''), *(['The last lines that it wrote:'] + ['  ' + l for l in ls] if (ls := last_lines(kind, state, role)) else []), *how_to_stop(kind, state, role)[1:]); return 1
    if role == SERVE: say('', f'The page:   http://127.0.0.1:{port}/', 'It opens by itself when an agent starts to work. To open it now:   ' + ('agentview' if in_path else short(COMMAND)) + ' open', '', *([] if now == STARTING else notes_line(state)))
    else: say('', f'It answers at {a.listen} port {port}, only with its token.', link_line(a))
    say(*how_to_stop(kind, state, role), f"Remove it:   sh {short(os.path.join(PROGRAM, 'uninstall.sh'))}"); return 0

def notes_line(state):
    from .__main__ import NOTES
    from .state import ON
    from .store import Store
    s = Store(os.path.join(state, 'agentview.db')); said = s.get('small model'); s.db.close(); return [NOTES[said].replace('agentview set', ('agentview' if os.path.dirname(COMMAND) in os.environ.get('PATH', '').split(':') else short(COMMAND)) + ' set')] + (['On the page the same switch is in "Settings".'] if said == ON else [])

def state_dir_name():
    return os.environ.get('AGENTVIEW_STATE') or os.path.join(os.environ.get('XDG_STATE_HOME') or os.path.join(HOME, '.local/state'), 'agentview')

def write_notes(notes):
    with open(NOTES, 'w') as f: json.dump(notes, f, indent=1)

ANSWERS, STARTING, SILENT = 'ANSWERS', 'STARTING', 'SILENT'   # SILENT: nothing that is ours answers
def page_state(d): return SILENT if not isinstance(d, dict) else STARTING if d.get('starting') else ANSWERS
def collector_state(address, port, state):
    try: L.ask(address, port, L.read_token(os.path.join(state, 'collect-token')), after=2 ** 60); return ANSWERS
    except L.Starting: return STARTING
    except Exception: return SILENT

def remove(path):
    if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)
    elif os.path.lexists(path): os.unlink(path)

CACHE = ('agentview.db', 'collect.db', 'collect-token', 'machines.json', 'port', 'left-out.json')

def uninstall(a):
    notes = load_notes(); state = notes.get('state') or os.path.abspath(state_dir_name()); gone = []
    def drop(path):
        if os.path.lexists(path): remove(path); gone.append(path)
    for role in NAMES: stop(state, role)
    left = [p for role in NAMES if not end(role, alive(role)) for p in alive(role)]
    if left: say(f"Agentview still runs (process {', '.join(map(str, left))}) and could not be stopped. Nothing was removed."); return 1
    for role in NAMES:
        for kind in (SYSTEMD, LAUNCHD):
            f = service_file(kind, role)
            if not os.path.exists(f): continue
            if kind == SYSTEMD: run('systemctl', '--user', 'disable', NAMES[role]); remove(os.path.join(UNIT, 'default.target.wants', NAMES[role] + '.service'))
            drop(f)
            if kind == SYSTEMD: run('systemctl', '--user', 'daemon-reload'); run('systemctl', '--user', 'reset-failed', NAMES[role])
        if os.path.exists(os.path.join(state, role + '.log')): os.unlink(os.path.join(state, role + '.log'))
    if notes.get('linger'): run('loginctl', 'disable-linger'); say('Switched "linger" off again.')
    if ours(COMMAND): drop(COMMAND)
    for x in PARTS + ('__pycache__', '.new', 'installed.json'): remove(os.path.join(PROGRAM, x))
    if os.path.isdir(PROGRAM):
        try: os.rmdir(PROGRAM); gone.append(PROGRAM)
        except OSError: say(f'{short(PROGRAM)} holds files that the install did not make. They stay.')
    if a.all:
        for x in CACHE:
            for y in ('', '-wal', '-shm', '.new'): remove(os.path.join(state, x + y))
        for x in os.listdir(state) if os.path.isdir(state) else (): x.startswith(tuple(c + '.damaged-' for c in CACHE if c.endswith('.db'))) and remove(os.path.join(state, x))   # a damaged database that was put aside
        if os.path.isdir(state):
            try: os.rmdir(state); gone.append(state)
            except OSError: say(f'{short(state)} holds files that Agentview did not make. They stay.')
    for d in sorted(notes.get('made', []), key=len, reverse=True):   # only folders that the install made, and only when they are empty
        try: os.rmdir(d)
        except OSError: pass
    say('Removed:', *(f'  {short(p)}' for p in gone)) if gone else say('Agentview is not installed. Nothing was removed.')
    if os.path.isdir(state): say(f'The cache stays: {short(state)}', 'It holds cleaned text of your sessions, and the notes about them. To delete it too, delete that folder.')
    elif a.all: say('The cache is deleted too.')
    return 0
