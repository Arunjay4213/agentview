# Changes

## Not released yet

Repaired:

- The end of a long last message did not reach the small model. So finished work could stand there as "not checked yet", with a step that never ended.
- The same for your own messages, plans and the reports of subagents: a long one keeps its beginning and its end, and the model is told where Agentview left out a part.
- A finished phase of a workflow was shown as "Working" while the next phase ran.
- A finished task could vanish into the next task of the same session.
- "Needs you" kept a request that the agent had taken back in its newest message.
- "Next: ..." is no longer shown when all sessions of a project rest, because then nobody does it.
- A project said that it works, or waits for a subagent, after that subagent had ended. Newer versions of Claude Code end a subagent in another way, and a second end of the same subagent was not counted.
- A subagent that was cut off when its session closed does not count as running after the session is opened again.
- After a command such as `! ls`, "Working for" counts from that command and not from the message before it.

New:

- The page "Conversation" shows a whole session live: what you wrote, what Claude said, and each step between. You can work with a session there without the window of Claude Code.
- Commands such as `/compact` or `/model`, and `! git status` for the shell, work in the message box. A menu opens its window in the page.
- "Show its window" shows the window of a session live. Click in it and type as in a terminal.
- Accept a plan, or say what it should change. Allow a request for longer than once.
- Put a picture into a message: paste it, drop it, or press "Add a picture".
- Start a session in any folder. When it asks whether the folder is trusted, answer in the page, and then your first message is sent.
- A message can have 50,000 characters. Before, it was 8,000.

When you have a second computer, run `agentview add-machine` with its name again. That installs this version there too.

New, for those who work on Agentview:

- `python3 tools/replay.py` compares the page with what your own finished sessions said.

## 0.3.0

Update with the install line of the README. Your notes, marks and settings stay.

Repaired:

- What you type right after a press on "Send" stays complete.
- A chosen answer belongs to its words. When the question or its options change, the page takes the choice back and says so.
- When a second computer does not answer for some seconds, its questions and your text stay on the page.
- The last change of an agent could stay missing on the code page of its task until something new happened.
- An old session that you opened could lose its beginning in Agentview after a day. The files of Claude Code were never touched.
- Your own messages are shown as you typed them. HTML words, list numbers and line breaks could be missing.
- A second click right after "Mark done" or "Not now" no longer presses what stands there next.

New:

- The page has a new look: another font, square corners, grey tones, and one yellow that only marks what needs you.
- While Agentview or a second computer starts, the page opens at once and says so.
- The field for a message takes several lines. Shift and Enter makes a new line, Enter sends.
- A task title that is cut off shows as a whole when you point at it.
- After "Not now" you can always bring the question back.
- The part on a second computer needs about half of the memory.

Known faults:

- `agentview set leave-out B` replaces the folder A that you left out before. Name both: `agentview set leave-out A:B`.
- For code on a second computer, the last change can stay missing on the code page until something new happens there.
- The code page of a task with a very large change stops for some seconds while it opens.

## 0.2.0

The first public version.

- One page for all Claude Code sessions on this computer: what needs you, what happened, what runs now.
- Answer questions, allow or deny permission requests, and write to sessions that run in tmux.
- The code of each task as a few main pieces, with one sentence for each.
- Sessions of a second computer in the same private network.
- A demo with invented work.
- One line to install, update and remove, for Linux, macOS and WSL.
- The page asks once whether a small model may get parts of your sessions. Nothing is sent before a yes.
- A file `.agentview-ignore` leaves out a folder.

Known faults:

- What you type right after a press on "Send" can be lost or joined to the sent text. Wait for "Delivered".
- When a question is read again with its options in another order, your choice can point to another option. Look at the words on the "Send" button before you press it.
- When a second computer does not answer for some seconds, its questions are shown as no longer open, and a text that you type there can be lost.
