"""The time zone in which every time is written, on the page and in the notes. The zone of the computer, or the one the owner chose."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

_zone = None

def of_system():
    """The name of the computer's zone, such as America/Chicago, or None when it cannot be told."""
    names = [os.environ.get('TZ', '').lstrip(':')]
    try: names.append(open('/etc/timezone').read().strip())
    except OSError: pass
    path = os.path.realpath('/etc/localtime')
    if 'zoneinfo/' in path: names.insert(1, path.split('zoneinfo/')[1])
    return next((n for n in names if n and valid(n)), None)

def valid(name):
    try: ZoneInfo(name); return True
    except (KeyError, ValueError, OSError): return False

def use(name):
    """name: what the owner chose, or None for the zone of the computer."""
    global _zone
    name = name if name and valid(name) else of_system(); _zone = ZoneInfo(name) if name else None; return name

def at(t, form='%b %-d %-I:%M %p'): return datetime.fromtimestamp(t / 1000, _zone).strftime(form)

def day(text): return int(datetime.strptime(text, '%Y-%m-%d').replace(tzinfo=_zone).timestamp() * 1000)   # the first moment of a day such as 2026-12-27
