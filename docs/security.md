# Security and privacy

## What runs, and what leaves your machine

**Runs:** one Python process for as long as the page is open, and your browser. Nothing else is started. The
plugin's `signoff` command (`plugin/bin/signoff`, on Windows `signoff.cmd`) starts the same Python program. On Windows,
`signoff.cmd` runs in cmd and tells cmd to look for `py` on `PATH` only, not in the working folder first. Without Git
Bash, a folder name with `&` can start a second command in cmd, and `%` or `^` can change the name that Signoff
gets. Git Bash is the safe way (see [Limits](limits.md)). The plugin's hooks (`plugin/hooks/`) run a short shell
script in every Claude Code session: at its start and end, at each prompt, when it asks for your permission or an answer, after each tool call and at the end
of each turn. Until the inbox has run, they only look for `inbox.lock` and stop, and the script starts no Python (with
`SIGNOFF_INBOX_HOME` set, the Python program looks). On Windows they look in `%LOCALAPPDATA%\signoff` (else
`%USERPROFILE%\AppData\Local\signoff`) the same way, and start Python through the `py` launcher found on `PATH`,
not in the working folder unless `PATH` holds `.` (see [Limits](limits.md)). One exception on macOS, at a new session's start (not a resumed, cleared or compacted one), while the Signoff app is in `/Applications` or
`~/Applications`: the script, still without Python, makes `launcher` in the Signoff home a link to the plugin's own
`bin/signoff` (the home made 0700 when absent; nothing when the home is a link or not yours), so the app finds
the plugin. It writes only when the link is missing or points elsewhere, as a new link renamed over the old one,
and not when the plugin runs from a git checkout (a `.git` beside the plugin folder: `--plugin-dir` or a
directory marketplace, which runs in place); for that setup, build the app with the fixed launcher. Once the inbox has run, the script starts the Python program for a moment at each session start, and at the
other events only while the inbox runs (`inbox.lock` touched within the last minute); after a tool
call only while some session may also wait on you (`waiting.flag`). They always
exit 0 and print nothing, so they never block or change a session; without Python they do nothing. The one
exception is the hand-over of messages from the inbox at a session's start, described in [the inbox's page](inbox.md#the-inbox). They
run in `sh`: on Windows that is Git Bash, which Claude Code uses for hooks when it is installed; without it Claude
Code uses PowerShell, where the part of each command after `#>` does the same checks with environment values only,
but has not run under a real Claude Code yet (see [Limits](limits.md); Claude Code then says once per session that a hook ran in PowerShell; for Signoff's hooks you can ignore it). On
Windows the session's Claude Code process id comes from `CLAUDE_PID`, which Claude Code sets. The plugin keeps no
background process in a session but a plan review's waiter while that review is open (below). The plugin's mod
(`plugin/hooks/register.tsx`, in a Claude Code
that runs plugin mods, interactive sessions, on Windows too) runs inside Claude Code and starts no process of its own
to look. Every five seconds it checks for `inbox.lock` in the default homes. Once one is there, it runs
`signoff inbox home` once each time Claude Code loads the mod (again only when an interrupt killed it). Then it
reads `inbox.lock`'s time, `projects/` and `state.json` in the home through Claude Code's file reads. It shows the
session's project count above the prompt, or in the status line, or nothing. The `hint` setting chooses, and with
`off` the mod reads no count. With every `hint` it also reads `inbox.json` when that file changed, and the plugin's
own `plugin.json` once per load, to tell an inbox older than the plugin. The band then says *inbox out of date*,
also at a count of 0.

While an inbox lives, the mod also reads the time of `requests/<project>/`, whatever the `hint`. It lists that
folder when the time changed, or at your next turn when Claude Code refused a message. Those lines then go again
with no command run, unless the session's root moved. Only for a request it has not handed over does it run
`signoff inbox requests <folder> <project> <id>…`. The arguments are fixed: the session's root, which the command
checks is in that project, and the project's and the requests' 16 hex digit ids. The mod checks that each line the
command prints is one line in the fixed frame, ending with its own id. It hands those lines to the session as one
prompt from the plugin. A line is not sent when it is too long or holds a control, format, line separator,
paragraph separator or lone surrogate character. A later session start with no other live session of the project
hands it over, when it is no older than 14 days and among the newest ten. Whoever can write the home's `requests/` folder can put such a line before the agent. That folder is
the user's own, in the 0700 home, as before.

On Windows the mod runs no `signoff` launcher, no `py`, no bare name, no `.cmd` and no shell. Every command it
runs (`inbox home`, `requests`, `rows`, `open`, `stop`) is the `python` that the inbox wrote into `inbox.json`, run
with `-I -S -B` and the plugin's own `signoff.py` (its real folder, a drive path), with the Signoff home as its
working folder. `-S` keeps `site-packages` out, so no `.pth` file there runs at a start; Signoff needs the standard
library only. `signoff inbox open` starts the inbox with `-S` on Windows too. The inbox writes that key only for its own interpreter: a full `X:\…\*.exe` path, not in a virtual
environment, not inside a project's root, and only when the file and every folder above it are owned by you,
SYSTEM, Administrators or TrustedInstaller, and give no one else the right to write it or its folder, to add a file
to the folder above (where Python looks for a `pyvenv.cfg` at every start), or to delete, rename, re-permission or
take over any of them; and only when no `pyvenv.cfg` sits in either of those two folders. The folders below the
`.exe`'s own (its `Lib`) are not checked: they usually inherit its permissions, but a folder with entries of its own keeps those; with `-S` no `site-packages` is read. When the inbox
leaves the key out, it writes one line saying why to its log. The mod checks the key again before every start: the same form, no
control or format character, no `.` or `..` segment, at most 4096 characters, a regular file and no link, not inside the session's root or
a project root, and under `%LOCALAPPDATA%`, `%USERPROFILE%` or `%ProgramFiles%`, where other users cannot make
folders. A Python outside those three it runs only while the inbox runs, as that `.exe` is then in use, and with it
the panel offers no Restart. It never takes a key from a home that `SIGNOFF_INBOX_HOME` named, as anyone may have
made that folder first. A key it refused it checks again only once `inbox.json`'s time or size changes, not at
every look; one refused only because the inbox did not run, also once the inbox runs again. The session's environment (`LOCALAPPDATA` and the others) is trusted, as the hooks trust it.
On Windows the mod finds the session's project only in the hooks' `projects/` notes, never by looking for `.git`.

A plan review needs the `plan` setting at `inbox`. If no inbox lives, the tool hook first runs `signoff inbox open
--no-open`, of which it reads only the exit code (see the inbox below). It does that only when the session is in a
project (a `.git` (a folder or a file) or a `.signoff` folder in it or above it, the home folder aside), and when
neither the session's folder nor the decisions folder setting holds a control or invisible format character. Plan
review is off by default, and while it is off these hooks are not registered at all. With it on, the mod has three hooks more:
- a tool hook on `ExitPlanMode`,
- a permission hook (Claude Code's `PermissionRequest`), which answers only the request described below,
- a prompt hook (`UserPromptSubmit`), which reads only the prompt's permission mode, to end a kept approval and
  stop a running review's process when you left plan mode, and passes the prompt on unchanged.

The tool hook refuses a main conversation's `ExitPlanMode` call with fixed text. It runs
`signoff plan --topic <date>-plan-<session> --folder <folder> [--resume]` in the session's root, with the plan on
stdin and never in an argument. That process waits until you answer. At a reload of the mod, the mod starts it again
with `--resume` in the root the review began in. If what it finds is an answer older than the review, the mod takes
no answer from it and starts a new round. Older is judged by the round's number, the file's time or its `saved`.
For the round's number, the mod lists the topic folder when the review begins. It finds the folder as the command
does: from the session's root up to the nearest folder with a `.git` (a folder or a file) or a `.signoff` folder. `/clear`, `/resume`,
a prompt you send outside plan mode, turning the Plan review setting off, or an approval in Claude Code's own dialog stops the process. It ends when you
quit or restart Claude Code. A root or folder setting with a control, format or separator character gets no plan
review.

On Windows the plan review trusts what the rest of the mod trusts there, and nothing more. It runs `signoff plan`
and `signoff inbox open` only through the checked `python` key above, with the Signoff home as the working folder,
never a `.git` look: the project and the root a relative folder setting goes under come from the hooks' notes, and
`--folder` is always absolute. It takes the call over only when the session's root resolves to a local drive path
(never `\\`), and before it lists the plan folder it checks each part below that root, and the topic folder, without
following a link: a link or junction there gets Claude Code's own dialog, so no listing reaches a share. The answers
path must be `X:\...\<topic>\round-NN.answers.json`; any other is not read. `signoff plan` checks its folder again
before its first file operation: a drive path, no link or junction on it, and no part that resolves to a share
(a mapped drive or a `subst`). It then holds the topic folder open with a handle that shares no delete, so the folder
and its parents cannot be renamed meanwhile, walks the path again and checks that it names the same folder, and
checks after each file it creates that the folder did not become a junction.

The mod takes one line from the process: the answers path, checked to be one line in that topic folder. From that
file it reads only `done`, `saved`, the plan item's `choice` and `source`, and whether its `comment` or `lines`,
or the round's `free_text` (Anything else), hold anything, never their text. It reads at most 4 MiB, and a larger
or unreadable file is no approval. Only `done: true` with `choice` `approve` and `source` `user` is an approval,
which is what the page saves when you press Done. It also needs that round's `plan-NN.md` to hold exactly the plan
the mod kept, which is what you saw. To the session the mod sends fixed text and that path, never your words.

An approval lets that exact plan text through once, in the session root the review began in. It is used up before
Claude Code's dialog opens. The mod then answers that dialog's permission request itself: `allow`, with the
request's own input less `allowedPrompts` (a Bash grant you never saw in Signoff) and no mode, so Claude Code picks the mode. The request names no tool call, so the mod binds it
by time. It answers only the one request that is for that exact plan, from the main conversation, with only the
tool's known keys, and that comes while the passing call waits. It does so only when no hook beneath it (your own
settings hooks, other mods) gives a decision or a block. A decision or block of theirs goes back unchanged, and
what else they return stays beside the allow. Claude Code did not stop on a `continue: false` there, measured
headless on 2.1.323 and 2.1.330. Any other request gets Claude Code's own dialog. Two calls of the same plan at the
same moment cannot be told apart, and either gets it once. Three things end a kept approval: a rejection in Claude
Code's own dialog (not an Esc there), a prompt you send outside plan mode, and turning the Plan review setting off.
A `/rewind` does not.

Under a managed guard that runs no `classic` hooks of a mod, the tool hook still takes the plan over, and Claude
Code's dialog asks after the approval. This was not measured. With `allowManagedModsOnly`, which runs no hook of a
mod you installed, nothing is taken over, and plans get Claude Code's own dialog. This was not measured either.

Whoever can write the answers or plan file, or get a start link of the inbox, can approve, and that approval ends
plan mode with no dialog. Such a writer can also put a comment or notes into that approval: the agent is told to
follow them while it builds, as yours. In plan mode Claude Code by default leaves a Bash write to the auto mode
classifier (`useAutoModeDuringPlan`). With that off, a Bash command you allowed by a rule can still write. This was
measured on Claude Code 2.1.323 and 2.1.330, with rules for `python3`, `cp` and `tee`, for a write the prompt said
you asked for. Write and Edit did not write there, in a run that answered no prompt, so an ask was not told from a
deny. Claude Code's own plan file is written in plan mode with no ask. Other plugins' mods you installed are trusted.
They can write the mod's session state and rewrite a tool's input.

Its Open button and `/signoff:open` open a panel. They run `signoff inbox rows <session root>` once. That asks
the running inbox's control socket for the project's open rounds and their open questions (run and item numbers and
one-line titles, with the project's folder and your home replaced; no path, link or token of its own). A URL the
agent wrote in a title stays, and so does the project's folder when the agent wrote it through a link, as the inbox
knows only its real path. The command starts no inbox, and the mod makes each title one line again before it draws
it, so no terminal escape passes. Each row runs `signoff inbox open` (which starts the inbox when none runs), with
only that row's numbers as arguments (the inbox maps them to the question; a stale one opens the list). The mod
never reads its output, so no start link reaches the screen or the conversation. The mod writes nothing.
When the inbox is older than the plugin, the panel also has Restart the inbox. A press runs `signoff inbox stop`,
then `signoff inbox open`, and reads only their exit codes. The old inbox's open pages then stop saving. A session
never stops an inbox of the same or a newer version.

The inbox, when you start it, is one more Python process that runs until you stop it. With plan review on, the
mod starts it too when a plan comes, no inbox runs and the session is in a project (`signoff inbox open
--no-open`, of which it reads only the exit code; the conditions are in [Plan review](running.md#plan-review)). It touches `inbox.lock` every
two seconds, the mod's sign that it lives. The optional macOS app ([described here](inbox.md#the-macos-app)) is one more process while it runs. It runs
the plugin's `signoff` fixed when it was built, or, built with `SIGNOFF_LAUNCHER=link`, what the home's `launcher`
link points to: only an absolute link to a regular, executable file owned by you or root, in a home that is a
folder of yours closed to others. That command's `signoff inbox home` must then name the same home (a check
that both look at one home, not a limit on what runs). It serves
nothing, and every three seconds it reads the inbox's `state.json` and takes `inbox.lock` for a moment to see that
the inbox still runs.

**Leaves your machine:** nothing from Signoff. The server listens on `127.0.0.1` only. The page loads no fonts,
scripts or styles from anywhere, and neither can a board; their Content-Security-Policies block it. A board's own
script could still send data out over WebRTC, which no page policy blocks, so boards hold synthetic data only.
There is no telemetry and no update check.

**Written to disk:** the answers files, their Markdown copies and, when the folder has none, a `.gitignore`.
For a plan review, `signoff plan` writes the plan as `plan-NN.md` and its `round-NN.json` in the topic folder, each
created new and never through a link. It also writes an outcome file for each round of the topic it closes: its
older open rounds, or its own when the inbox is older than the plugin. Once the inbox has run, there are also the
round locks, the run notes, the hooks' project and session notes and `waiting.flag`, described under
[once the inbox has run](running.md#once-the-inbox-has-run). The inbox's own files and requests are described in
[the inbox's page](inbox.md#the-inbox), with the `.done` marks agents write. With the macOS app installed, the
hooks' `launcher` link is in the home too. The mod and `signoff inbox requests` write nothing. The
past-decisions page writes nothing. Nothing is deleted, with one narrow exception: a starting inbox removes the socket a stopped inbox left in the Signoff home, and only that.
The `launcher` link, when it points elsewhere, is replaced by renaming a new link over it.

## Security model

Signoff is a web server on your machine that writes files, and any other web page open in the same browser can
send requests to `127.0.0.1`. The rules, in short:

- **Loopback, a fresh port, a secret path:** it binds `127.0.0.1` on a port the OS picks (unless you set one,
  below), and every request must
  carry a random 256-bit token in its path, compared in constant time. The `Host` header must be exactly
  `127.0.0.1:<port>` or `localhost:<port>`. Both name this machine, as a forwarded port or a devcontainer's
  Ports tab can. This stops DNS rebinding. A save's `Origin` must be `http://` and that same Host. A request
  with two Host headers is refused. No cookies.
- **A fixed port only on request:** `--port` or `SIGNOFF_PORT` sets the port (1024 to 65535), for a tunnel over
  SSH or into a devcontainer that is set up once. Any process on the machine, another user's too, can bind a
  free port first. Before it binds, Signoff tries a connection to `127.0.0.1:<port>`. The bind itself also fails
  on a port another program holds on `127.0.0.1`. Either way Signoff exits 1 and says so. This is best effort,
  because Signoff does not see a program that starts listening between the look and the bind. A browser or tunnel
  pointed at that port while Signoff is not running reaches that other program. It could show a page of its own
  that looks like Signoff's and read what you type there.
- **What a fixed port can leave in your browser:** `http://127.0.0.1:<port>` and `http://localhost:<port>` are
  secure contexts, so a page that once held one of them can leave a service worker in your browser. That worker
  stays for the origin, which with a fixed port is also the next Signoff run's. It sees the later start links
  and page URLs, tokens included, the page's data and every save, and it can pass them on. Signoff cannot stop this
  from the server, because a worker answers before the network. So the port is random unless you set one. Set it
  only on a machine whose other users you trust. Pick a port that no other web app has used in that browser. If
  someone else might have held it, clear that browser's site data for `127.0.0.1:<port>` and `localhost:<port>`.
  Open only a start link Signoff printed for that run. Signoff still binds `127.0.0.1` only, never another
  address. Open that link with `127.0.0.1`, as printed. A browser can try `localhost` as `::1` first. Signoff never
  listens there and a forward may not either, so another program listening there would get the link, its token
  included.
- **A single-use start link:** the browser is opened with a second token, `/b/<start token>/`, which redirects
  once and is dead from then on; that link is what other programs can see in the browser's command line (over SSH
  with `BROWSER` set, that command runs on the remote machine, where its other users can see it). A
  second visit gets 410 and stops the run with exit code 1. A Done in the first 5 seconds after the link's
  first use ends the run only when those 5 seconds are up. A program that used the link first therefore cannot
  finish the run before your browser's visit is noticed, as long as your browser opens the link within that time.
- **The page URL in the macOS app:** every link to the inbox's own pages (a round's row, Open round, a picture,
  Past decisions) carries the page token in its URL. The app's window has no address bar, but WebKit's own menu on a
  link offers Open Link and Open Link in New Window (both stay in the app), Download Linked File (it wrote no
  file), Copy Link and Share. Copy Link, Share and dragging a link out hand out that URL with the token, as a
  browser's address bar and link menu do: dragging a row to the Desktop makes a `.webloc` with it. The token opens
  the inbox only on this Mac's `127.0.0.1`. Closing the window only hides it, and its page keeps asking for the
  count, so the token stays open while the app runs. The link preview (a Force Click on a link) is off: it showed
  the live page and could open its URL in the default browser.
- **No cross-site writes:** a save needs `Content-Type: application/json`, the page's own `Origin`, and, when the
  browser sends it, `Sec-Fetch-Site: same-origin`; its body is size-limited and checked against the round's file.
- **No stale writes:** each save carries the round's save count, and the server checks the answers file is the
  one it last read or wrote. When another tab or window of the same run has saved since, this tab's next save gets
  409, Done and acceptance included. The page then asks you to copy any text not saved yet and reload; the
  reloaded page shows the newer answers and saving goes on. A second Signoff run on the same folder is caught the
  same way on its next save, but only best effort, since two processes do not share a lock until the inbox has
  run: run one Signoff per topic at a time. An answers file that another run finished with Done stays done. While it runs, Signoff looks at
  its answers files about once a second: one that another program finished with Done closes that round, and when
  no round is left open the run ends as after Done on the page. A file it cannot check is not taken in: Signoff
  says so on stderr, keeps running and does not write over it.
- **Only the files it names:** pictures by number, never by path; each resolved inside the round's folder; no
  SVG, no directory listing. Attachments follow the same folder rule, `.md`, `.txt`, `.diff` or `.patch` only, and go inside the
  page as text; a `.md` one also as a tree of plain data the server makes from it, which the page builds with
  `textContent` (its HTML stays text, and only `http(s)` links become links). No route serves them.
- **Agent text is text:** everything reaches the page through `textContent`; a strict Content-Security-Policy
  with a per-request nonce; no inline styles or handlers.
- **Boards are sandboxed:** their own token, which opens nothing else; `Content-Security-Policy: sandbox
  allow-scripts`; an `<iframe sandbox="allow-scripts">` without `allow-same-origin`. A board cannot read the page,
  its storage or its token, and cannot save.
- **The Signoff home on Windows:** the home is also the control channel's access check. Before the inbox uses the home there, it checks it with the
  Windows security calls, and on anything it does not expect it stops with one line and exit 1:
  - The home must be a folder, not a link, junction or other reparse point. Its owner must be you, or the owner
    your process gives new files (in an elevated console that can be Administrators).
  - While the home's access list is not yet the inbox's own, the inbox reads every entry in it, at every depth, at
    most 10,000. Each must be yours and no reparse point (the inbox's own `inbox.sock` aside), and its allow rules
    may name only SYSTEM, Administrators, the owner and you. Deny rules are fine. This first walk reads only each
    entry's own rules: until the new list is on, entries still carry what they inherit from the folder above.
  - Then it puts the inbox's list on the home: full access for SYSTEM, Administrators and you, inherited by what is
    in it, nothing inherited from above. A folder in it that keeps its own protected list (Python 3.12.4 and newer
    make one for SYSTEM, Administrators and its owner; python.org's 3.9 to 3.11 installers do not) keeps that list,
    and the walks still check it. A second walk, over every rule this time, catches what came in between.
  - Nothing is removed. A refusal leaves the home as it was, except that a failing second walk leaves the new,
    stricter list on. The line names the entry and says what to do: restore the home's permissions, or move the
    home away.
  - Any error in the check is a refusal, never a pass. When the home already has the inbox's list, the inbox skips
    the walk; see [Limits](limits.md) for who else can put that list on.
  - `signoff inbox open` makes its log only after the same check. An orphan round's file is read only when its
    owner is you.

The full model, and what is in and out of scope: [SECURITY.md](../SECURITY.md). Report a vulnerability privately
there.
