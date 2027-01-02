<h1>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/mark-dark.svg">
  <img src="docs/pictures/mark.svg" width="28" height="28" alt="">
</picture>
Agentview
</h1>

See what all your Claude Code sessions are doing, and which one needs you.

Agentview is a page on your own computer.
It reads the records that Claude Code writes, and you can answer your agents there.

Install it, or update it:

```sh
curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh | sh
```

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/home-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/home-phone.webp">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/pictures/home-dark.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/pictures/home.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/loop-dark.webp">
  <img src="docs/pictures/loop.webp" alt="The page shows four projects. One question needs an answer. It is answered on the page, and then the page says: Nothing needs you right now.">
</picture>
</p>

Free, for Linux, macOS and Windows with WSL. It needs Python 3.9 or later, and tmux if you want to answer from the page.
The page asks you once whether [a small Claude model may get parts of your sessions](#your-data).

## Try it first

The demo installs nothing and reads nothing of yours. All pictures here show it.

```sh
curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh | sh -s demo
```

## What needs you

Questions and permission requests come first, with what happens if you do nothing.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/needs-you-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/needs-you-phone.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/needs-you-dark.webp">
  <img src="docs/pictures/needs-you.webp" alt="An agent asks: May it put level 7 on the test page? Below stand the exact command, the buttons Allow once and Deny, and what happens if you do nothing.">
</picture>
</p>

## What happened

Each task is a line of steps. Open a step to see what was done, and by which agent.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/steps-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/steps-phone.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/steps-dark.webp">
  <img src="docs/pictures/steps.webp" alt="The task of translating a shop into four languages, as five steps. Two are done, two are being worked on, one has not started. Below are the subagents of the third step.">
</picture>
</p>

## The code of a task

The most important pieces, each with one sentence that says what it does.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/code-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/code-phone.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/code-dark.webp">
  <img src="docs/pictures/code.webp" alt="The three most important pieces of code of the task Sell gift vouchers, with removed and added lines.">
</picture>
</p>

## Write to a session

The page "Conversation" shows a session live, with each step. You can write to it there, and need no window of Claude Code.

- Messages, pictures, and commands such as `/compact`, `/model` or `! git status`.
- Answers to questions, permissions and plans.
- "Show its window" for everything else. It is the window itself, and you can type in it.

The session must run in tmux. "New session" on the page and `agentview start` open Claude Code that way.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/write-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/write-phone.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/write-dark.webp">
  <img src="docs/pictures/write.webp" alt="The conversation of a session: what was asked, what Claude said, and the steps between. In the message box below stands: Good. Show me the garden first.">
</picture>
</p>

## Your data

Everything stays on your computer, unless you let a small Claude model write the short sentences.
The page asks you that once, and nothing is sent before you say yes.

- **What it gets.** Parts of your messages, of the agents' work, and of the code they change. Known passwords and keys are removed first, but an unusual one can be missed.
- **How.** Through your own `claude` command and on your own Claude plan.
- **Change your mind.** In "Settings", or with `agentview set small-model off`. Without it the page works from the records alone.
- **What is read.** The records of Claude Code in `~/.claude`, and the files and git history of your projects. Nothing there is changed.
- **What is kept.** A cache in `~/.local/state/agentview`, only for your user. It holds the text of your sessions and copies of the files that agents worked on, with known passwords and keys removed.
- **Who can open the page.** Only this computer. On macOS and in WSL, that includes its other users.

No tracking, and no check for updates.
[Everything it reads, sends and keeps](SECURITY.md#what-it-reads-sends-and-keeps).

## How it works

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/pictures/how-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/pictures/how-phone.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/how-dark.webp">
  <img src="docs/pictures/how.webp" alt="Claude Code writes records on your computer. Agentview reads them and shows the page in your browser. Your answer goes back into the session. If you say yes, pieces of the sessions go to a small Claude model, which sends short sentences back.">
</picture>
</p>

States, times and code come from the records and your files.
Tasks and summaries come from the small model, and it can be wrong.

## Commands

| Command | What it does |
|---|---|
| `agentview open` | Open the page. It also opens by itself when work starts after a break. |
| `agentview start` | Start Claude Code in tmux, in the folder you are in. |
| `agentview status` | See what runs, how many tokens it used, and any problem. |
| `agentview add-machine studio` | Also show the sessions of the computer that ssh knows as `studio`. |
| `agentview uninstall` | Remove it. With `--all`, also the cache. |

## Questions

<details>
<summary>Can I say no to the small model before the install?</summary>

Yes. Then the page does not ask, and nothing goes to a model until you switch it on.

```sh
curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh |
  sh -s install --small-model off
```

</details>

<details>
<summary>Can I install it without piping a script into a shell?</summary>

Yes, with [uv](https://docs.astral.sh/uv/). To see only the demo, write `agentview demo` in place of `agentview install`.

```sh
uvx --from git+https://github.com/Arunjay4213/agentview agentview install
```

</details>

<details>
<summary>What does it cost?</summary>

The program is free. If you say yes to the small model, its sentences use your Claude plan, mostly while the page is open. `agentview status` shows how many tokens that was.

</details>

<details>
<summary>Does it work on Windows, or with other agents?</summary>

On Windows inside WSL, for the sessions that run there. Only with Claude Code.

</details>

<details>
<summary>My session does not run in tmux. Can I still answer?</summary>

Answer in its own window, or let Agentview continue the conversation in tmux.
That closes Claude Code in the old window: text that you did not send there is lost, and what still runs in it stops.

</details>

<details>
<summary>How do I leave out a private folder?</summary>

Put an empty file `.agentview-ignore` into it.
After a few seconds its sessions and files are no longer shown, kept or sent, and what was kept of them is deleted.
[A few traces](SECURITY.md#known-limits) can stay, for example of old sessions.
One gap stays: when a session elsewhere runs a command that prints everything, such as `find . | xargs cat`, text from the folder can come along.

</details>

<details>
<summary>How do I add a second computer?</summary>

Both computers must be in the same private network, such as Tailscale.
Agentview uses ssh only to install or update its reader there.
After that the two talk directly, with a secret token, and the text of those sessions is copied to this computer.
Agentview does not encrypt that connection itself. Tailscale does, an ordinary home network does not.

</details>

<details>
<summary>The page shows facts but no sentences.</summary>

`agentview status` names the reason. The small model writes them only after your yes, see "Settings".
If it is on, `claude` is most often not installed or not signed in.
Run `claude` once in a terminal, then run the install line again.

</details>

<details>
<summary>The port is taken, or <code>agentview</code> is not found.</summary>

Choose another port:

```sh
curl -fsSL https://github.com/Arunjay4213/agentview/releases/latest/download/install.sh |
  sh -s install --port 4600
```

If `agentview` is not found, open a new terminal. If that does not help, type `~/.local/bin/agentview`.

</details>

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) says how to run and test it, and what to put into a report.
Security problems go [here](SECURITY.md).

[MIT licence](LICENSE). The fonts and parsers that come with it have [their own](THIRD-PARTY.md).
Agentview is not made by Anthropic and has no connection to it.
