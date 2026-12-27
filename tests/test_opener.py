import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from agentview.opener import *
M = 60_000; o = Opener(); bad = []
def want(name, got, right):
    if got != right: bad.append(f'{name}: {got}, should be {right}')
want('nothing runs', o.step(0, False, False), False)
want('work begins', o.step(1 * M, True, False), True)
want('still working, page closed by the owner', o.step(2 * M, True, False), False)
want('short pause', o.step(10 * M, False, False), False); want('state in the pause', o.state, RESTING)
want('work again after 5 minutes', o.step(15 * M, True, False), False)
want('rest', o.step(20 * M, False, False), False); want('29 minutes later', (o.step(49 * M, False, False), o.state), (False, RESTING))
want('30 minutes later', (o.step(50 * M, False, False), o.state), (False, IDLE))
want('new work period', o.step(60 * M, True, False), True)
o = Opener(); want('page is already open', o.step(0, True, True), False)
o = Opener(on=False); want('switched off', o.step(0, True, False), False)
o = Opener(**Opener(WATCHING, 5).saved()); want('server restarted while work runs', o.step(9, True, False), False)
print('opener:', 'all right' if not bad else bad); sys.exit(bool(bad))
