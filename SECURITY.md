# Security

Please do not write a security problem into a public issue.
Use [Report a vulnerability](https://github.com/Arunjay4213/agentview/security/advisories/new) in the tab "Security" of the repository.
Only the maintainer sees it there.

Say what you did, what happened, your system, and the version of Agentview.
Leave out your real sessions and keys. An invented example is enough.
Only the newest version gets repairs.

## What counts as a problem

- Another website, another computer or another user of the same computer can read the page or press its buttons.
- Text from a record, a web page or a file starts a command, or is typed into a session without a press of yours.
- A usual form of a password or key reaches the small model or the page.
- The installer changes something outside of your own user folder. There is one exception: on a second computer it can switch on `linger`, so that the service also runs while you are not logged in. It tells you so.

## What it reads, sends and keeps

**It reads**

- The records of Claude Code in `~/.claude`: by itself those of the last 3 days, older ones when you ask for them.
- Your `CLAUDE.md` files, the list of running programs, and the tmux windows of sessions that wait for you.
- The tmux window of a session while "Show its window" is open on the page. Nothing of it is kept.
- The code, text files and git history in the folders of your sessions, and files and repositories elsewhere that an agent used or named.

**It sends to the small model**, only after you said yes, and after known passwords and keys are removed

- What you write to the agents, and what they write, think and report. This includes the orders and results of subagents, plans, and questions with your answers.
- Commands and the end of their output, changed code with the lines around it, and commit messages.
- Your `CLAUDE.md` rules, the file that your first message names, and up to two files that an agent names in its last message.
- What you type into "Ask", with the text that is needed to answer it. This can come from all your sessions.
- The same from a second computer, if you added one. It goes through the `claude` of this computer.

It sends this also while the page is closed.
After you switch the model off, a request that is already running still ends, and no new one starts.
Sentences from before stay.

**It keeps in `~/.local/state/agentview`**

- The text of your sessions. It is deleted 30 days after the last record of a session. A session that you opened stays until Agentview is started again. The text from a second computer stays as long as that computer is linked.
- The sentences, what you asked and sent on the page, and earlier states of the page. They stay until you delete the cache.
- Copies of code and text files that an agent changed or named. A copy goes after 30 days, apart from the last one of a file that still exists. `.env` files, key files and files with a name such as `secrets.yml` are not copied.
- Pictures that you put into a message, for 7 days. Claude Code reads them from there.
- Which keys you pressed in the window of a session, but of letters only how many.
- The list of the folders that you left out.
- The secret token for a second computer.

Known passwords and keys are removed from the text and the copies before they are written.
What you type on the page and do not send stays in that browser tab until you close it.

**A second computer**

- The token of that computer lets its holder read the sessions there, type into them, and start and end them.
- When you remove Agentview here, the part there goes on. `agentview remove-machine` says how to remove it.

## Known limits

- When you leave out a folder, these traces stay in the cache: the notes of a session that Claude Code has deleted and that had no new record for 30 days, and what you sent to it, the name and the steps of a task that another session worked on too, what other sessions say about it, and a damaged database that was put aside. `agentview uninstall --all` deletes the whole cache.
- When you leave out a folder, a command of another session that prints everything without naming files, such as `find . | xargs cat`, can still bring text from it into a session that is shown.
- On Linux it refuses other users of the same computer, except root. macOS does not tell the program which user opened a connection, and in WSL all users of Windows look the same. Another user of the same computer could open the page and press its buttons.
- A notification shows the project and the question on your screen. You can switch notifications off in "Settings".
- In the window of a session you can press every key that you could press in a terminal. So whoever can press the buttons of the page can do there what you can do in Claude Code.
- A command that you send with `!` runs in the shell of the session at once, as in Claude Code.
- Secrets are removed by known patterns. A password of several words, or one in an unusual form, can stay in the text, in the cache and in what the small model gets.
- The connection to a second computer is not encrypted by Agentview. Use a private network that encrypts, such as Tailscale.
