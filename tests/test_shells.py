"""A background command counts only while its process runs. Uses a small stand-in process, no Claude session."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from agentview.sources import shells_of
p = subprocess.Popen(['/bin/bash', '-c', 'bash -c "sleep 3; : shell-snapshots" & wait']); time.sleep(.5)
one = shells_of(p.pid); p.wait(); time.sleep(.2); none = shells_of(p.pid)
print('shells: running', one, 'after the end', none); sys.exit((one, none) != (1, 0))
