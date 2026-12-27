"""One notification of the computer when an agent cannot go on without the owner. Everything else waits for the next look at the page."""
import base64
import json
import os
import shutil
import subprocess
import sys

from .opener import desktop

WAITS = 'WAITS'      # it cannot go on, but not for long enough to disturb anybody
TOLD = 'TOLD'        # the owner was told about it. That happens once
PATIENCE = 5 * 60_000      # most questions are answered sooner than this
GAP = 10 * 60_000          # two notifications are never closer together than this
OVER = 10 * 60_000         # a reason that was not there for so long has ended. A session that tries again every half hour is still the same reason

class Notifier:
    """step() is called with everything that cannot go on now, and returns what the owner should be told about at this moment."""
    def __init__(self, seen=None, told_at=-GAP, on=True): self.seen, self.told_at, self.on, self.fresh = seen or {}, told_at, on, True   # fresh: it has just started and does not know how long it was off
    def step(self, now, stuck, unknown=lambda k: False):
        """stuck: {reason: what to say about it}. A reason stays the same as long as the same thing is in the way. unknown: may this reason still be there, although nobody can look, because its computer does not answer?"""
        for k, s in self.seen.items():
            if self.fresh or unknown(k): s['last'] = now
        self.fresh = False
        for k in stuck: s = self.seen.setdefault(k, dict(state=WAITS, since=now)); s['last'] = now
        self.seen = {k: s for k, s in self.seen.items() if now - s['last'] < OVER}
        due = [k for k in stuck if self.seen[k]['state'] == WAITS and now - self.seen[k]['since'] >= PATIENCE]
        if not due or not self.on or now - self.told_at < GAP: return []
        for k in due: self.seen[k]['state'] = TOLD
        self.told_at = now; return [stuck[k] for k in due]
    def saved(self): return dict(seen={k: dict(s, last=s['last'] - s['last'] % 60_000) for k, s in self.seen.items()}, told_at=self.told_at, on=self.on)

def wording(due):
    """due: [{project, title}] -> the two lines of the notification."""
    a, more = {k: ''.join(c if c.isprintable() else ' ' for c in v) for k, v in due[0].items()}, len(due) - 1
    return f"{a['project']} cannot go on without you", a['title'] + (f' {more} other{"s wait" if more > 1 else " waits"} for you too.' if more else '')

# The texts come from records, so they are data for these programs and never a part of a command.
WINDOWS = """$ErrorActionPreference = 'Stop'
$say = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%s')) | ConvertFrom-Json
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast activationType="protocol"><visual><binding template="ToastGeneric"><text></text><text></text></binding></visual></toast>')
$xml.DocumentElement.SetAttribute('launch', $say.url)
$lines = $xml.GetElementsByTagName('text')
$lines.Item(0).AppendChild($xml.CreateTextNode($say.title)) | Out-Null
$lines.Item(1).AppendChild($xml.CreateTextNode($say.text)) | Out-Null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""
POWERSHELL = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
MAC = 'on run a\ndisplay notification (item 2 of a) with title (item 1 of a)\nend run'

def command(title, text, url):
    """The program that shows it here, or None."""
    if os.path.exists(POWERSHELL):
        say = base64.b64encode(json.dumps(dict(title=title, text=text, url=url)).encode()).decode()
        return [POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', base64.b64encode((WINDOWS % say).encode('utf-16-le')).decode()]
    if sys.platform == 'darwin': return ['osascript', '-e', MAC, title, text]
    if shutil.which('notify-send') and desktop(): return ['notify-send', '--app-name=Agentview', '--', title, text]

def notify(title, text, url):
    """Shows it, and says what came of it. AGENTVIEW_NOTIFY_LOG replaces it with a line in a file."""
    log = os.environ.get('AGENTVIEW_NOTIFY_LOG')
    if log:
        with open(log, 'a') as f: f.write(json.dumps([title, text, url]) + '\n')
        return dict(state='SHOWN')
    c = command(title, text, url)
    if not c: return dict(state='NO_WAY', why='This computer has no way to show notifications that Agentview knows.')
    try: r = subprocess.run(c, capture_output=True, text=True, errors='replace', timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e: return dict(state='FAILED', why=type(e).__name__)
    return dict(state='SHOWN') if r.returncode == 0 else dict(state='FAILED', why=(r.stderr or r.stdout).strip()[:300] or 'The program that shows it gave no reason.')
