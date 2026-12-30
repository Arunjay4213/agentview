# Contributing

Thank you for looking.
Good first steps are a report of something that confused you, or a repair of it.

## What to put into a report

What you did, what you saw, and what you had expected.
If the page says something untrue, copy that sentence.
The output of `agentview status`. Take out what is private first.

## Run it from the source

You need Python 3.9 or later. There is nothing to install or to build.

```sh
git clone https://github.com/Arunjay4213/agentview
cd agentview
python3 -m agentview demo     # invented work, on port 4527
python3 -m agentview serve    # your own sessions, on port 4517
```

If you have it installed too, stop that one first, because both use the same cache and the same saved port. Or work with the demo.

## Where things are

| Folder | What is in it |
|---|---|
| `agentview/` | The program. It reads the records, decides the state of each session and serves the page. |
| `page/` | The page: plain JavaScript modules and two style sheets, without a build step. |
| `ship/` | Two small scripts that start the installer (`agentview/installer.py`), and one that builds the package. |
| `install.sh` | The one line of the README. It loads the newest release and starts the installer. |
| `tests/` | The tests. They use invented records and never your own. |
| `tools/` | The test runner, the script that makes all pictures of the README, and the scripts for a release. |

## Test it

```sh
sh tools/test.sh               # all, several at once
sh tools/test.sh code names    # only these
```

The tests use invented sessions and no model, so they cannot find a page that is wrong about real work.
Before a release, and after a change to what the small model reads or is told, run this too:

```sh
python3 tools/replay.py        # does the page say about your own finished work what the agents said?
```

It asks your small model about 30 times. What it prints comes from your own sessions, so keep it to yourself.

The tests need git and tmux.
Those that press buttons in a real browser also need node and Chromium, see [tools/shot](tools/shot/README.md).
Without it, these tests are skipped and say so.
Some tests measure time, so one that fails runs a second time alone, and the result says so.

## Before you send a change

- Keep to the standard library of Python, and to code that Python 3.9 can read.
- No new connection to the internet, and nothing that writes into `~/.claude`.
- Text on the page is short, in simple English, and says only what the records show.
- Repair a fault together with a test that fails without the repair.
- Did the page change? Make the pictures again: `node tools/pictures/make.mjs`.
- Never put your own sessions, names or paths into a test, a picture or a report. Use invented ones, as in `tests/invented.py`.
