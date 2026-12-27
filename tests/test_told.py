#!/usr/bin/env python3
"""What the page of the demo tells a person who answers, looks at the code, and marks a task as done. Needs node and the browser under tools/shot."""
import os, shutil, subprocess, sys, tempfile, threading
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, ROOT)
from agentview.demo import DemoApp
from agentview.server import Server
if not shutil.which('node') or not os.path.isdir(ROOT + '/tools/shot/node_modules/playwright-core'): print('told: SKIPPED, there is no node or no browser here'); sys.exit(0)
with tempfile.TemporaryDirectory(prefix='agentview-test-') as d:
    app = DemoApp(d); server = Server(0, app, app.actions())
    for run in (server.serve_forever, app.run, lambda: app.story.play(app)): threading.Thread(target=run, daemon=True).start()
    code = subprocess.run(['node', ROOT + '/tests/told.mjs', f'http://127.0.0.1:{server.port}/']).returncode; app.stopping = True; app.wake.set()
sys.exit(code)
