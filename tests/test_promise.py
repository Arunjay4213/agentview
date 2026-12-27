"""What the install promises: the command and the service speak of the same settings, and "Removed" is only said when nothing runs any more. In an invented home, without systemd."""
import os, shutil, signal, socket, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); bad = []; tmp = tempfile.mkdtemp(); home = tmp + '/home'; os.makedirs(home + '/.claude/projects'); os.makedirs(tmp + '/bin')
def want(what, got, right):
    if got != right: bad.append(what); print(f'WRONG {what}: {got!r}, and it should be {right!r}')
SHIP = next((d for d in (ROOT + '/ship/', os.path.dirname(ROOT) + '/ship/') if os.path.exists(d + 'install.sh')), None)
if not SHIP: print('promise: not tried, because the folder ship is missing'); sys.exit()
[os.symlink(shutil.which(x), f'{tmp}/bin/{x}') for x in ('sh', 'python3', 'id', 'dirname', 'sed', 'rm', 'uname', 'cat', 'env', 'nice', 'sleep') + (() if sys.platform == 'linux' else ('ps',))]   # no systemctl, and no ps where the program can do without it
tree = tmp + '/tree'; [shutil.copytree(f'{ROOT}/{d}', f'{tree}/{d}', ignore=shutil.ignore_patterns('__pycache__')) for d in ('agentview', 'page')]; os.makedirs(tree + '/ship'); [shutil.copy(SHIP + x, tree + '/ship/') for x in ('install.sh', 'uninstall.sh')]
k = socket.socket(); k.bind(('127.0.0.1', 0)); port = str(k.getsockname()[1]); k.close(); own = dict(HOME=home, PATH=tmp + '/bin', USER='sam')
def go(*cmd, **more): r = subprocess.run(cmd, env=dict(own, **more), cwd=tree, capture_output=True, text=True, timeout=60); return r.returncode, r.stdout + r.stderr
def answers():
    try: socket.create_connection(('127.0.0.1', int(port)), 1).close(); return True
    except OSError: return False
code, out = go('python3', '-m', 'agentview', 'install', '--port', port, XDG_STATE_HOME=home + '/.data'); want('it is installed', (code, answers()), (0, True)); command = home + '/.local/bin/agentview'
go(command, 'set', 'small-model', 'off'); out = go(command, 'set', 'small-model', XDG_STATE_HOME=home + '/.data')[1]
want('the switch is the one of the service, whatever the shell says', 'small-model: off' in out, True); want('and no second state is made', os.path.exists(home + '/.local/state/agentview'), False)
hand = subprocess.Popen([command, 'serve', '--port', str(int(port) + 1), '--no-open'], env=own, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(1.5); want('one that was started by hand runs too', hand.poll(), None)
other = subprocess.Popen(['python3', '-c', 'import time; time.sleep(60)', home + '/.local/share/agentview', 'serve'])   # another program that only has the name in its arguments
pid = home + '/.data/agentview/serve.pid'; os.unlink(pid)   # as when nothing tells how it was started
code, out = go('sh', home + '/.local/share/agentview/uninstall.sh', '--all'); hand.poll(); want('after "Removed" nothing runs any more', (code, 'Removed' in out, answers(), hand.poll() is not None), (0, True, False, True)); want('and nothing is left', os.path.exists(home + '/.local/share/agentview') or os.path.exists(command), False)
want('another program with the name in its arguments runs on', other.poll(), None); other.kill(); other.wait()
shutil.rmtree(tmp); print('promise:', 'all right' if not bad else f'{len(bad)} wrong'); sys.exit(bool(bad))
