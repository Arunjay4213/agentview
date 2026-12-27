"""Opens the page by itself when work begins. One explicit state machine."""
IDLE = 'IDLE'            # nothing is being worked on
WATCHING = 'WATCHING'    # a work period runs. The page was opened once, or was already open
RESTING = 'RESTING'      # nothing runs, but the work period has not ended yet
PERIOD_MS = 30 * 60_000

class Opener:
    """step() is called with what is true now and returns True at the one moment when the page should be opened."""
    def __init__(self, state=IDLE, since=0, on=True): self.state, self.since, self.on = state, since, on
    def step(self, now, working, page_connected):
        if working:
            begins = self.state == IDLE
            if self.state != WATCHING: self.state, self.since = WATCHING, now
            return begins and self.on and not page_connected
        if self.state == WATCHING: self.state, self.since = RESTING, now
        elif self.state == RESTING and now - self.since >= PERIOD_MS: self.state, self.since = IDLE, now
        return False
    def saved(self): return dict(state=self.state, since=self.since, on=self.on)

def desktop():
    """Is there a screen that this user looks at? A service starts before the desktop, so it asks systemd, which was told about it later."""
    import os, shutil, subprocess
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'): return True
    if not os.environ.get('INVOCATION_ID') or not shutil.which('systemctl'): return False
    try: return 'DISPLAY=' in subprocess.run(['systemctl', '--user', 'show-environment'], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError): return False

def open_page(url, log=None):
    """Opens the default browser. In WSL that is the Windows browser. AGENTVIEW_OPEN_LOG replaces it with a line in a file."""
    import os, shutil, subprocess, sys
    stub = os.environ.get('AGENTVIEW_OPEN_LOG')
    if stub:
        with open(stub, 'a') as f: f.write(url + '\n')
        return 'LOGGED'
    wsl = 'microsoft' in os.uname().release.lower()
    tries = [['open', url]] if sys.platform == 'darwin' else ([['wslview', url], ['powershell.exe', '-NoProfile', '-Command', 'Start-Process', f"'{url}'"], ['explorer.exe', url]] if wsl else []) + [['xdg-open', url]]
    if os.environ.get('INVOCATION_ID') and not wsl and sys.platform == 'linux' and shutil.which('systemd-run'):
        # We run as a systemd service. A browser started from here would be part of the service: under its memory limit, and closed with it.
        # So systemd starts it separately. Only systemd knows the desktop too, because that came up after this service.
        tries = [['systemd-run', '--user', '--quiet', '--collect', '-p', 'KillMode=process', 'xdg-open', url]] if desktop() else []
    for cmd in tries:
        if not shutil.which(cmd[0]) or (cmd[0] == 'xdg-open' and not desktop()): continue
        try:
            code = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode
            if code == 0 or cmd[0] == 'explorer.exe': return 'OPENED'   # explorer.exe reports 1 even when it worked
        except (OSError, subprocess.SubprocessError): pass
    return 'NO_BROWSER'
