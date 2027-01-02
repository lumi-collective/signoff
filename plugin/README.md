# Signoff

Signoff gives a coding agent a local decision page. When the agent has several open decisions, it writes
them to a decisions file, with mockups or screenshots, highlight boxes, costs and its recommendation
preselected. Signoff opens that page in your browser. You choose an option for each decision, add a
comment where you want, and press Done. The page shows the project's name, and a Summary quotes your
comments before you finish. The agent reads your answers from a file next to the decisions and carries on.
Earlier rounds stay on the page, read only, and a past-decisions view lists every round in a
project, with a search over the answers. Ask the agent to look back at earlier rounds, and it opens that view.

## At a glance

1. The agent writes its open questions to a file, as a round.
2. You answer them on a page in your browser and press Done.
3. The agent reads your answers and carries on.

A round's page shows its own labels in English, or in Hungarian when the agent sets the round's language to hu.

| Mode | Use it when | How to turn it on | What changes |
|---|---|---|---|
| A round | An agent has a batch too big for Claude Code's own question prompt, or one with a picture. | Nothing. The skill tells the agent when to write one. | A page opens in your browser, and Signoff stops at Done. |
| The inbox | You work in several projects or sessions and want their questions in one tab. | Ask the agent to open the Signoff inbox. | Rounds wait in one tab with your todo items, instead of opening a page each. A line above each session's prompt counts what waits in its project. On Windows the line, its panel and a message were tried in one real Claude Code session, with Git Bash. Without Git Bash the hooks run in PowerShell, which has not run under a real Claude Code yet. |
| Plan review | You want to read and comment on Claude's plan before it builds. | Set the Plan review setting in /config to inbox. The plugin starts the inbox when it does not run. | When Claude leaves plan mode, its plan waits in the inbox as a round. On Windows it also needs an inbox that has run once and a project the plugin has noted. There it was tried in one real Claude Code session. |

## Where it works

Claude Code on your own computer only. Use Claude Code from the stable channel or newer. Signoff needs Python
3.9 or newer and a web browser on that computer. It asks for no newer Python because the Command Line Tools on
macOS bring 3.9. It does not work on claude.ai on the web or on mobile, or in Cowork. No Python yet? On Windows, install the
Python install manager from python.org; on a Mac, run xcode-select --install or use python.org's installer; on
Linux, install your distribution's python3 package.

## Install

At the prompt of a Claude Code session in a terminal:

```
/plugin install signoff --marketplace lumi-collective/signoff
```

Auto-update is off by default for a third-party marketplace. To turn it on, use `/plugin` → Marketplaces → Enable
auto-update.

The rest of this page says in detail what the plugin runs, reads and writes.

To try it, type `/signoff:demo` in a session. It copies a synthetic round with two
mockups, shipped with the plugin, into a temporary folder, outside your project, and runs only when you type it.

## What it runs

The skill tells the agent to run Signoff's Python program in the background. The program starts a small
web server on 127.0.0.1 only, on a free port, with a secret token, new for each run, in every link. For a
tunnel over SSH or into a devcontainer, the SIGNOFF_PORT environment variable sets one fixed port instead, which
you choose. It opens your default browser on a single-use start link. In an SSH session it only prints that link,
for you to open on your own computer, unless the BROWSER variable is set there (as VS Code's Remote - SSH
terminal sets it). It stops when you press Done, when another program
finishes its answers files with Done, when it sits idle too long, or when you stop it. While the Signoff
inbox is open, it starts no server and opens no page. It waits, with no time limit, for the answers the inbox
writes. The plugin also adds a signoff command that runs the same program. The agent asks a batch of up to four short
text-only questions, with 2 to 4 options each, in the terminal instead of on a page. A bigger batch, or one with a
picture, goes on the page.

The plugin also has hooks: in every Claude Code session, when the session starts or ends, when you send a
prompt, when it asks for your permission or an answer, after each tool call and when a turn ends, Claude Code
runs a short shell script. Until the Signoff inbox has run on your
computer, the script only checks for the inbox's lock file and stops, writing nothing and starting no Python. On
a Mac with the Signoff app installed, a new session's start also keeps one link in the inbox's folder, pointing
to the plugin's signoff command, so the app finds the plugin; still no Python, and no link when the plugin runs
from a git checkout. On
Windows it checks the inbox's folder in your local app data the same way. Once the inbox has run, it
starts that program for a moment when a session starts, and at the other times only while the inbox runs (its
lock file touched within the last minute); after a tool call, only while some session may also be waiting on
you. It never changes or blocks the session, and without Python it does
nothing. On Windows it runs in Git Bash and starts Python through the py launcher; without Git Bash, Claude Code
runs it in PowerShell, which does the same checks but has not run under a real Claude Code yet (Claude Code then says once per session that a hook ran in
PowerShell; you can ignore it). One
exception: when a session starts and no other session of that project is open, the hook hands the new session what is not handled yet, from the last 14 days, the newest ten at most. That means the messages you sent the project from the inbox, and the inbox's notes on rounds you finished after their run had ended.

The plugin also has a mod, where Claude Code runs plugin mods. It is code that runs inside Claude Code in
interactive sessions, on Windows too. Every five seconds it checks whether the inbox's lock file is there, and
starts no process for that. Once the inbox has run, the mod runs the signoff command once each time Claude Code
loads it (again only when an interrupt killed it), to learn the inbox's folder. From then on it reads three small
files there through Claude Code: the lock file's time (the inbox touches it every two seconds while it runs), the
project notes the hooks keep, and the
inbox's count of what waits on you. That count covers open rounds, waiting todo items, and the project's sessions
waiting on a permission or an answer, this one included. The mod also checks whether the inbox is older than the
plugin. For that it reads the inbox's inbox.json when that file changed, and the plugin's own plugin.json once a load.
On Windows it runs no launcher: each time, it runs the Python that the inbox wrote into inbox.json, with the
plugin's signoff.py and without that Python's site-packages, and only after it checks that Python again: a full path to an .exe in your local app data,
your user folder or Program Files, not inside a project. A Python elsewhere it runs only while the inbox runs.
Without one it runs nothing and says to run signoff inbox open once in a terminal. This was tried in one real
Claude Code session so far.

While the inbox runs and something waits on you in the session's project, a line above the prompt says how many
and names /signoff:open, with Open and Hide (hidden until the number changes). A notice comes once a session when the number rises from
none, and stays up for a second look. When the inbox is older than the plugin, the line says inbox out of date,
also when nothing waits.

The messages you send this project from the inbox, and the inbox's notes on rounds you finished after their run had
ended, reach the session through the mod. At each look it also checks the time of the project's request folder in
the inbox's folder, and lists that folder when the time changed. After you stop the agent with Esc, Claude Code
takes no message from a plugin until you send something: at your next turn the mod lists the folder again and sends
what Claude Code refused, with no command run for that unless the session's root moved. Only for a message it has
not handed over yet does it run the signoff command's inbox requests, which prints each message as one line for the
agent (at most ten at once); the mod hands those lines to the session as one message from the plugin, which Claude
Code runs as a turn of its own once the session is idle. It never reads what the command prints on its error
stream. It keeps which messages it handed over in Claude Code's session state, so a reload of the mod sends none
twice.

Plan review is off by default. To turn it on, set the Plan review setting in /config to inbox. With it on, the mod
also takes a plan over when Claude leaves plan mode in the main conversation. If no inbox runs then, it first runs
the signoff command's inbox open once, without a browser, which starts the inbox. It does that only when the
session is in a project: a folder with a .git (a folder or a file) or a .signoff folder in it or above it, the home
folder aside. The session's folder and the decisions folder setting must also hold no control or invisible format
character. The mod reads only that command's exit code, and a notice says the inbox was started, or that it did not start and Claude
Code asks. It refuses that
call with a fixed text and starts the signoff command's plan, with the plan on that command's standard input. That
command writes the plan and a Plan review round into your decisions folder and waits until you answer in the inbox.
After a reload of the mod, the mod starts it again on that round, or on a new one when the round was not written yet.
An answer from before the review began, by its round's number or its time, is not taken. For the number, when a
review begins, the mod looks from the session's folder up for the project's .git (a folder or a file) or .signoff
folder and lists the review's topic folder there. Of your answers file the mod reads only whether it is done, when it was saved, whether
you approved and whether you wrote a comment, line notes or text under Anything else, never their text. For an
approval it also checks that the round's plan file holds the plan it kept. It sends the session one message from the
plugin, with fixed text and that file's path, and none of your words. The agent reads your notes from the file. After an approval
with notes, the message asks it to keep the approved plan as it is and follow them while it builds.

After an approval the same plan goes on once. The mod answers Claude Code's permission request for it, so no dialog
asks, and Claude Code picks the mode. In the terminal and the desktop app that is the mode from before plan mode,
because the mod sets none. That request names no tool call, so the mod takes only the one request for that exact
plan, from the main conversation, while the call it let through waits. It does so only when no hook beneath it (your
own settings hooks, other mods) gives a decision or a block. A decision or block of theirs goes back unchanged, and
any other request gets Claude Code's own dialog. The approval is then used up, also when the plan is rejected. Three
things end a kept approval: a rejection in Claude Code's own dialog (not an Esc there), a prompt you send outside
plan mode, and turning the Plan review setting off. Otherwise it waits as long as plan mode does.

Whoever can write your answers or plan file, or get a start link of the inbox, can approve, and that approval ends
plan mode with no dialog. In plan mode Claude Code by default leaves a Bash write to its auto mode classifier. With
that off, a Bash command you allowed by a rule can still write. This was measured on Claude Code 2.1.323 and 2.1.330,
with rules for python3, cp and tee, for a write the prompt said you asked for. Write and Edit did not write there, in
a run that answered no prompt, so an ask was not told from a deny. Claude Code's own plan file is written in plan mode
with no ask. Other installed plugins' mods are trusted.

After an Esc, the message waits for your next turn, and a notice says so. The mod stops that command at /clear, at
/resume, at a prompt you send outside plan mode, when you turn the Plan review setting off and when you approve a plan in Claude Code's own dialog. Quitting
or restarting Claude Code ends it too. The mod keeps the plan's text in Claude Code's session state until the review
is over and an approved plan went to that dialog. It sends one message at a time, so a message from the inbox waits
while the plan review's message does. Only the main conversation's plan is reviewed, and a subagent's goes to Claude
Code's own dialog. The plan review was tried by hand on macOS in the terminal, in the desktop app's Code tab and in
the VS Code extension. In the app and in VS Code, one approval went through with no dialog, and Ask for changes was
not tried there. The repository's page "Where it was tried" has the details.

Open and the /signoff:open command open a panel beside the chat. They run the signoff command's inbox rows once,
which asks the running inbox for this project's open rounds and their open questions (numbers and one-line titles;
it never starts the inbox). The panel lists them, with a row for all projects in the inbox (Open the inbox, when no
inbox answered). Each row runs the signoff command's inbox open, which starts the inbox when needed and opens it in
your browser. A question's row opens at that question, a round's row at its first open question (its last when all
are answered), and the row for all projects at the list. The mod never reads what that prints. When the inbox is
older than the plugin, the panel also has Restart the inbox. A press runs the signoff command's inbox stop, then its
inbox open. The old inbox's open pages then stop saving and say so.

The Waiting hint setting in /config moves the number to the status line, or hides it (off). Off, the mod reads no
count; it still hands over your messages from the inbox, reads inbox.json and its own plugin.json to tell an older
inbox, and reads what the panel needs when you open it (the rows). It writes nothing.

The Signoff inbox runs only when you start it: ask your agent to open the Signoff inbox (or use the optional macOS
app, built from the repository and not part of the plugin), and until you stop it: one
Python program in the background, serving one page on 127.0.0.1 with the open questions of every project and
their todo items. It hands out its single-use start links only on a socket file readable by you alone. On Windows the line above the prompt, its
panel and a message were tried in one real Claude Code session, with Git Bash. Without Git Bash the hooks run in PowerShell, which does the same checks but
has not run under a real Claude Code yet. It never runs a command from a todo file; it only offers it to copy. On an open todo item
you can type a message to the project's agent; the agent gets it as your words. On one waiting on you, Later asks
the agent, in a fixed line the inbox writes, to take its waiting mark off and keep it open. An item and the items
indented under it show as one row with its steps counted, and an item that names a decisions round open in the
inbox links to it. Park takes a round out of the count into a Parked list until you put it back or the agent writes the round again; the inbox keeps
only the round file's path and the time, in its own folder, and leaves the round's files and its run as they
were. Each project links to its past decisions, read only, as the history command shows them.

## What it reads and writes

It reads the decisions files and the pictures, live mockups and text attachments they list, inside the topic
folder, and the settings of the Appearance window and the reader's size the inbox kept, when there is one.
It writes your answers next to them, as JSON and as Markdown, and a .gitignore in that folder if there is
none. For a plan review, the signoff command writes the plan (plan-NN.md) and its round in a topic folder of the
decisions folder, and an outcome file for each round of that topic it closes.
An answer you mark Private stays in the JSON for the agent, which is asked not to repeat it; the
Markdown copy leaves it out. It is not encrypted. The past-decisions view reads the decisions folder you
set (the Decisions folder setting; by default `.signoff` in the project) and writes nothing. Once the inbox has run on
your computer, a run also writes an empty lock file beside each open round, and a short note of the run in the
inbox's folder: the topic folder, a hash of the project folder's path, the round file names, its process id and
when it started and ended, with its exit code. Once the inbox has run, the hooks also keep small files there: one per
project (its folder's path and name), one per session (its id, the project, the Claude Code process id,
whether it is working, idle or ended, with the time, whether it runs in the background, and
since when it waits on you for a permission or an answer), and a flag that says whether any session may be
waiting. They never write your prompts, Claude's replies, Claude Code's messages, the tools' input or output, or
the transcript. The inbox reads each project's todo file (the first of
_bmad-output/todo.md, TODO.md and todo.md, or a file inside the project that you name in that project's file) and
never writes it. It writes the answers you give there the way a
run does, and in its folder a lock file, a note of its port and socket (no token), a count of what waits on you (numbers and two-letter project marks,
no text), the palette, light or dark, density, list order, what a page does after Done and the reader's width and size you kept, the rounds you parked (each round file's path and time, when you parked it and when you put it back; a Park or Back drops the rounds done or gone), the socket itself and a log. Each message you send on a todo item is a small file there (the item's
first line, your text, the time); the agent marks it handled with an empty file beside it. Later is the same
kind of file as a message (the item's first line and the inbox's fixed line), and so is the note the inbox writes once every round of a
run that had ended, or that stopped before it handed the answers over, is finished (the topic folder, the round names and the inbox's fixed text, none of your answers). The mod writes
nothing.
Signoff deletes nothing, except a socket file a stopped inbox left in that folder.

## What leaves your machine

Nothing from Signoff itself. The page loads nothing from the internet, Signoff sends no telemetry, and
the server answers only on 127.0.0.1. A live mockup is the agent's own HTML in a sandboxed frame; its
script could still send data out over WebRTC, so the skill tells the agent to put nothing secret in one.

Full documentation, the file format and source: https://github.com/lumi-collective/signoff
