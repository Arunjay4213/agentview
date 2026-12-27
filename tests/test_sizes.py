#!/usr/bin/env python3
"""The text of the page, measured in a real browser on every page and panel of the demo: four sizes and no others, the mono font only for code, and never a zero in a count that asks for a press. sizes.mjs says what is measured."""
import os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
if not shutil.which('node') or not os.path.isdir(HERE + '/../tools/shot/node_modules/playwright-core'): print('sizes: SKIPPED, there is no node or no browser here'); sys.exit(0)
bad = 0
with tempfile.TemporaryDirectory(prefix='agentview-test-') as tmp:
    a = subprocess.Popen([sys.executable, HERE + '/test_hold.py', 'serve', '0', tmp], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)   # the demo whose story goes on only when the test says so
    try:
        p = subprocess.Popen(['node', HERE + '/sizes.mjs', f'http://127.0.0.1:{int(a.stdout.readline())}/'], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            if line.startswith('DO '): a.stdin.write(line[3:]); a.stdin.flush()
            else: print(line, end='', flush=True); bad += line.startswith('WRONG')
        bad += p.wait() != 0
    finally: a.kill(); a.wait()
print(f'sizes: {bad} wrong' if bad else 'sizes: all right'); sys.exit(1 if bad else 0)
