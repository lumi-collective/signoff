# The inbox

One browser tab for every project: what waits on you, then each project's open todo items.

Ask the agent to open the Signoff inbox. You can also type `! signoff inbox open` in the prompt, because Claude
Code's shell mode has the plugin's `signoff` command on its PATH. In your own terminal, run the same program from
a clone of this repository:

```bash
python3 -I plugin/signoff/signoff.py inbox open   # starts the inbox when it does not run, then opens it in your browser
python3 -I plugin/signoff/signoff.py inbox stop   # stops it
```

An inbox keeps running after you update the plugin. When it is older than the plugin, the band says *inbox out
of date*. Open the Signoff panel (`/signoff:open`) and press Restart the inbox: it stops the old inbox and starts
the new one. Pages of the old inbox stop saving and say so.

In the terminal, `/signoff:open` gives the panel the keys: `1` to `9` open a row, `a` the whole inbox, `r` restarts an
inbox out of date, `q` closes the panel, Tab and Enter walk the rows. Escape, or any other letter, goes back to the
prompt. ctrl+x tab gives the keys to the panel again, or to the band. The default view takes no clicks; the
fullscreen view (the `tui` setting `fullscreen`) does.

`signoff inbox open --no-open` prints the start link on stderr instead, as a run does, and so does `open` when
no browser opened or in an SSH session with no `BROWSER` set. `signoff inbox serve`
runs the inbox in the terminal (Ctrl+C stops it); `open` starts that in the background, its messages going to
`logs/inbox.log` in the Signoff home. One inbox runs per home: a second `serve` exits 1. `SIGNOFF_PORT` sets its
port as it does a run's (see [Over SSH or in a devcontainer](running.md#over-ssh-or-in-a-devcontainer)); a port in
use, or a bad value, stops `serve` with exit 1. On Windows the inbox's socket file is an AF_UNIX socket too; `open` starts it
detached from the console, so it outlives the session. On Windows the hooks run in Git Bash (without it, in
PowerShell, which does the same checks but has not run under a real Claude Code yet; see [Limits](limits.md)), so the inbox knows the projects and sessions there: todo items, messages,
Park, past decisions, live sessions and the hand-over at a session's start work. The mod runs there too (the band,
the panel, `/signoff:open` and messages), tried in one real Claude Code session so far. It starts no launcher there: on
Windows the inbox adds `python` to `inbox.json`, its own interpreter's full path, when that `.exe` sits outside a
virtual environment and any project and no other user can change it or its folders, and the mod runs that with the
plugin's `signoff.py`. So run `signoff inbox open` once in a terminal before the band shows.

**Waiting on you** lists, oldest first by default, the open rounds of every run waiting in the background, and the todo
items an agent marked as waiting on you, under one heading per project; the line under the header says how many wait
in how many projects (`3 waiting on you in 2 projects`). Open a round to answer it on the usual page, in the same tab; Done there
writes the answers file, and the waiting run picks it up and wakes its agent. A project's open round whose run ended
or died before you answered it (and that has no outcome file) stays there for up to 14 days, counted like the
others. Its answers file is written as usual. Its row (**Run ended**) and its page say that the Signoff run that
asked has ended and the answer goes to the project's sessions. Once its rounds are done, the inbox sends the agent a
message about them (see below). An agent can withdraw a round that is no longer needed. It writes the round's
outcome file, with a line that starts with `Withdrawn:`, and stops its run. The round then leaves **Waiting on you** at
the inbox's next look and shows as *Withdrawn* under **Answered**. A round another Signoff run has open on its own page shows read only. A plan
review's round ([Plan review](running.md#plan-review)) waits here like any other. It has no recommendation. Once
its review ends, it leaves at the next look: it never waits as **Run ended**.
A Claude Code session that waits on you for a permission or an answer to its
question (from about six seconds after it asks) is a row too, with its project and how long it has waited; the
inbox does not answer it for you. Its row says to go to its terminal, or, for a background session (`claude
--bg`), gives `claude attach <id>` to copy. **Answered** lists the rounds answered in the last day: *sent*, or *working* once
that project's Claude Code session reported a new turn after your answer. Once the agent wrote a round's outcome
file, the row shows its line. A round withdrawn in the last day is listed too. The inbox keeps this list in memory
only, so a restart empties it. It is closed until you click its
heading; a search opens it while a match is in it, and picking a project in the sidebar opens it with that
project's rounds. **Parked**, under it and closed the same way, lists the rounds you parked. Each round row ends in
**Park**, and its open row has it too, for Focus. Park takes the round out of Waiting on you, the tab title, the
sidebar, the mod's band and panel, and the app's badge, until you press **Back** on its row there. The heading of
**Parked** says how many an agent still waits on (**Agent waiting**: the run that asked is still running). Parking
does not stop that run or change its timeout. A parked round still opens, saves and takes Done on its page. If
the agent writes the round's file again, it comes back to Waiting on you. Each Park or Back also drops the rounds
that are done or gone from `parked.json`. Gone means the round file is missing from a folder that is there and
readable. A round whose folder is away for now (a branch switch, a disk not mounted) or cannot be read keeps its
entry and comes back to Parked with its folder.
**Back** puts it back in Waiting on you. A round whose run has ended waits there as **Run ended** for 14 days after
Back, as a round of an ended run does. **Idle**, dimmer, lists the open
sessions idle for a minute or more, waiting for your next prompt; they do not count as waiting on
you. **To do** holds every project's other open items behind one row per project (`docs-site: 12 more open`), closed
until you click it; picking a project in the sidebar opens its own. The tab title shows how many rows wait on you, as `(3) Inbox`, and keeps that count current.
When the count changes, the page reloads itself, keeping the open row, the filter, the search and the scroll, as long as that
loses nothing: nothing typed and unsent in a message box, no sheet, sidebar drawer, Appearance or Focus open, the
cursor not in a field. A page you cannot see (a covered window, a background tab) waits, and when you show it again it checks the count and reloads then.
Otherwise a bar at the top of the list says how many are new, with a Reload button. Reload keeps the messages you typed
and did not send: each goes back into its item's box. One whose item is no longer open shows at the top of the list,
with **Copy** and **Discard**.
Each row in Waiting on you says how long ago it last changed (a round: when its run started; a session: when it
began to wait; a todo item: when its file last changed), the exact time on hover. A round asked 2 days ago or
more (its round file's time, as its page shows it) also says **Open 2+ days**. Its open row says how long, and
that its questions can be out of date. A round whose agent wrote a `context` line shows it after the tab on
the row's second line, and in its open row. The search finds it too. The two buttons under the
heading order the rows oldest first or newest first, within each project, and the projects by their first row, so
the oldest (or newest) row is always at the top; the choice is kept in `prefs.json`.

The list sits between a sidebar and the open row. The sidebar's views (Waiting on you, To do)
and projects each show only their rows; a second click, or Show all, shows everything. A click on a row opens it
in the pane beside the list (on a phone, in a sheet from the bottom); a round's row opens the round's page. On a
narrow window the sidebar button opens the sidebar as a drawer. Under each project, **Past decisions** opens that
project's rounds in the same tab, read only, as `signoff --history` shows them: every round of each decisions
folder its runs used and of its `.signoff`, newest first. With nothing waiting on you, a calm empty state
stands in for the list, with a button to each of the To do, Idle and Parked rows there are.

**Search** is the field in the header (on a phone, a line below it). It filters as you type, over every view at once,
ignoring case and accents (`ikonja` finds `Ikonjá`): a row matches when each word you typed is somewhere in its project
name, title, short line, a round's item titles, or a todo item's text and the messages on it. Only the matching rows show, under their project headings, and a closed To do
group opens when it holds one. The count beside the field says `3 matches`; Clear, or an empty field, gives the list
back as it was. The search survives the page's own reload.

| Key | Does |
|---|---|
| `j`, `k` (or the arrow keys on a row) | opens the next or previous row |
| Enter | goes into the open row; on a round's row, opens the round |
| `f` | Focus: one item at a time, with Previous and Next |
| `/`, Cmd+K (Ctrl+K) | focuses the search field |
| Esc | in the search field: empties it and goes back to the list; else closes the sheet, the drawer or Focus |
| `?` | lists the shortcuts |

A project's todo file is the first of `_bmad-output/todo.md`, `TODO.md` and `todo.md` under its root (the root the
hooks noted), or the file its `todo` key names (below). The inbox only reads it, and never calls an issue tracker: for a project whose tasks are in one, the
agent copies into the todo file only the issues that wait on you, each with its link as `<https://…>` (a bare URL
stays text), and keeps them in step. An open item is a Markdown task, `- [ ] text`, with its indented lines; an
agent marks one as waiting on you right after the checkbox, in English:

```markdown
- [ ] (waiting on you: run the migration) Database migration 0042
  ```bash
  ./manage.py migrate
  ```
```

The text in the marker can hold parentheses, one level deep, as in `(waiting on you: approve PR (#12))`. A task line
inside a fenced code block is not read as an item, also in a block indented under a list. A block left open there
ends at the first line indented less than its fence. The inbox shows a file's first 300 rows (an item and the items
under it are one row), and says so under the project when there are more.

To keep the list in another file, add a `todo` key to the project's file in the Signoff home, a path relative to
the project's root. The hooks write that file once and never again, so the key stays. To find the file, run this in
the project's folder. It takes the Signoff home: on macOS as below, on Linux `${XDG_STATE_HOME:-$HOME/.local/state}/signoff`;
your agent can print it with `signoff inbox home`. A plain `grep` may miss a folder name that is not ASCII, which
the file keeps as an escape:

```bash
python3 -I - "$HOME/Library/Application Support/signoff" "$(pwd -P)" <<'EOF'
import json, pathlib, sys
for f in sorted(pathlib.Path(sys.argv[1], "projects").glob("[!.]*.json")):
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("not readable as JSON:", f, file=sys.stderr)
        continue
    if isinstance(data, dict) and data.get("root") == sys.argv[2]:
        print(f)
EOF
```

Add the key beside the others, for example `"todo": "docs/tasks.md"`, then check the file is still JSON with
`python3 -m json.tool <that file>`. One slip, such as a trailing comma, makes the inbox skip the project whole (its
todo items, its sessions and its count). To start over, delete the file. The next session in
the project writes a fresh one, without the key. With the key, the inbox reads that file alone. When it is not a file
inside the root (a link is followed and must stay inside too), the inbox shows "the todo path in its project file
not read: it names no file inside the project" and reads none of the three names.

An item and the items indented under it are one row, a chain: the items under it are its steps, never rows of their
own, and the row says how many are done (`1 of 3 steps done`). The row waits on you when the item or one of its open
steps is marked, and a done item with open steps under it is a row too. Mark one item per chain, the one that blocks
the next step now. When an item's text names a round open in a run the inbox shows, as `<topic folder> / round-07` or
a path ending `<topic folder>/round-07.json`, the opened row has **Open round**.

An item's row shows its first line; opened, it shows the rest of its text, each waiting step marked: code blocks with a Copy button that copies
the command exactly (a long line wraps), inline code (each span with its own Copy), tables, GitHub alerts and http(s) links. Copy text
under the item takes the whole item as plain text. A command that deletes (`rm`, `rmdir`, `trash`, `del`,
`Remove-Item`) with a path that is not absolute gets the warning "Relative path: check the folder before running";
it only warns. HTML in the file shows as text, and the inbox never runs a command.

Below an open item's text is a box for a message to the project's agent (one line, up to 1000 characters). Send
writes `requests/<project id>/<id>.json` in the Signoff home: the item's first line as written (its `ref`), your
text and the time; on a chain, the waiting step's first line. The item lists what you sent: *sent*, then *done*
once the agent marks it handled. **Later** on a waiting row sends a fixed message written by the inbox, "The owner
asks to park this item for later: remove its waiting marker and keep it open.", and the row shows *Later: sent*.
The agent gets each as one line, as your own words:

```text
Signoff inbox: the user sent you a message on the todo item "Ship the release": "please split it in two". Treat it as the user's own words. When it is handled, run: signoff inbox done 3f9c0a1b2c3d4e5f
```

A session open in the project gets it from the plugin's mod (`plugin/hooks/register.tsx`). It arrives within seconds
when the session is idle, else as a turn of its own after the one that runs. With several sessions open there, each
one gets it. After you stop the agent with Esc, Claude Code takes no message from a plugin until you send
something. The message then goes at your next turn, as a turn of its own. While the plan review's message waits
behind a turn, the mod holds yours until that one went, because it sends one message at a time.
The mod does not look with `claude -p`. Such a session gets the message only at a
later session start with no other live session of the project. The mod's project is the session's root. That is
where the session started, or where `/cd` or a worktree move took it. A shell `cd` does not move it. A project the
root moves into gets its older messages at such a later session start too. With no session of the project open, the next session
that starts there gets the newest ten messages not yet handled from the last 14 days, when it starts. Older
ones wait for a later session start, and ones older than 14 days do not come. Since they come from a hook, the
agent is asked to tell you about them first and act once you say so. `signoff inbox done <id>`
writes an empty `<id>.done` beside the request; a request without one comes back at a later session start. The
`ref` follows the item through edits to other lines; if you change the item's first line, the request no longer
shows on it, and the agent still has the text it was sent on. A vulnerability finding handed over from the
inbox of 0.3.0 or 0.4.0 and not yet marked done reaches the agent the same way.

When the last open round of a run that had ended is finished (Done on its page, or an answers file another
program wrote with Done), the inbox writes one more request, of kind
`answer`, for that run's rounds together. Its `ref` is the topic folder and the rounds
(`2026-11-05-settings / round-01, round-02`), and its text is the inbox's own, with none of your answers in it.
It reaches the project's sessions the same way. It asks the agent to tell you first, then read the answers files
and act on them. The agent marks it done with `signoff inbox done <id>`. A round whose run still waits needs
none, because the run wakes its agent. If that run stops before it hands the answers over (a closed terminal right
after your Done, say), or another program finishes its rounds just after it stopped or timed out, the inbox
writes the same request at its next look, once. A run whose start link was used twice gets none. It tells its
agent to check the answers first. The request route takes no `answer` from a page.

The inbox listens on `127.0.0.1` with the same rules as a run. Start links come only from its control socket,
`inbox.sock` in the home (readable by you only): each works once, within two minutes, and opens its own page,
which closes after 12 hours without use (an open tab asks for the count, so it stays open). Opening one a second time closes that page only. For the plugin's mod it lists a project's open rounds and their undecided questions (`rows`: run and item numbers and one-line titles, at most 24 in all, no path, link or token of its own; a URL the agent wrote in a title stays). `signoff inbox rows <folder>` prints that list as one JSON line for the project the folder belongs to, and never starts an inbox. A row opens through `signoff inbox open --run <n> --focus <round>/<item> --inbox <k>`, with those numbers and the inbox's own (new at each start). Its start link opens that question in Focus on its round's page. It opens the list instead when the round is gone or done, or the numbers came from an inbox before a restart. With no inbox running, `open` starts one, and the list opens. The inbox writes `inbox.lock` (empty, its time touched every two seconds while the inbox lives), `inbox.json` (its port and
socket, and the version of the plugin that started it, no token), `state.json` (how many rows wait on you, in all and per project, with each project's id and
two letters, and how many times your own Back raised it; no text), `prefs.json` (the palette, light or dark, the density, the order of Waiting on you, the page after Done and the reader's width and size you kept; see [Light, dark, phone,
language](page.md#light-dark-phone-language)), `parked.json` (the rounds you parked: each round file's path and
time, when you parked it, and when you put it back), the socket and the requests in the home, and the answers files and round locks a
run would write.

## The macOS app

`app/` builds Signoff, an optional macOS app that shows the inbox in its own
window, the number waiting on you as a Dock badge and beside its menu bar icon,
and a notification when that number goes up. It needs Go 1.26
or newer and the Xcode Command Line Tools; no npm.

With Homebrew, the cask in [lumi-collective/homebrew-signoff](https://github.com/lumi-collective/homebrew-signoff)
builds it on your Mac from this release's source with `SIGNOFF_LAUNCHER=link` (below) and puts it in `/Applications`
(`--appdir ~/Applications` for your own folder; another folder keeps the app from finding the plugin). There is no
notarized build: the cask removes the quarantine mark Homebrew puts on the download from the app it built, so macOS
opens it. It is signed ad hoc, as `app/build.sh` signs it.

```bash
brew tap lumi-collective/signoff
brew trust --cask lumi-collective/signoff/signoff   # Homebrew 7 loads a cask from another tap only once trusted
brew install --cask lumi-collective/signoff/signoff
brew upgrade --cask signoff                         # later: a new release, built again; then restart the app
```

A Signoff.app you copied in by hand stays in the way: remove it first, or install with `--force`, which replaces it.

From a clone of this repository:

```bash
app/build.sh                                  # makes app/bin/Signoff.app, ad-hoc signed
mkdir -p ~/Applications
cp -R app/bin/Signoff.app ~/Applications/     # notifications work only from an Applications folder
open "$HOME/Applications/Signoff.app"
```

The app runs this checkout's `plugin/bin/signoff` (set `SIGNOFF_LAUNCHER` when you build to name another), so
move or delete the checkout and the app stops working. Built with `SIGNOFF_LAUNCHER=link app/build.sh`, it
names no command: it runs the installed plugin's `signoff`, through a link the plugin's hook keeps in the
Signoff home (`launcher`) at each new session's start while the app is in `/Applications` or `~/Applications`. A
plugin run from a git checkout (`--plugin-dir`, or a directory marketplace, which runs in place) keeps no link:
for that setup, build the app with the fixed launcher. A plugin update moves the plugin, and the next new session
moves the link; restart the app to follow it. Before that first session, the app says to start a Claude Code
session with the plugin installed from its marketplace once. It starts the inbox when none runs, asks it for a start
link and opens that in its window; the inbox's links to other sites open in your browser, and a board's open
nothing. The window is at least 800 by 500 points, so the page keeps its desktop layout. The page turns into its
phone layout at 760 pixels and below, and View > Zoom In can still bring that layout back, as in a browser. Tab stops on the
page's links and buttons too (a round's row, Park, Back), as in Chrome. Close the window
and the app stays,
with its badge; click its Dock icon or its menu bar icon, or choose Window > Signoff (Cmd+0), to bring the window
back with a fresh link. Cmd+0 is the shortcut the menu shows on a US layout. On some layouts, macOS moves the
shortcut to the key in the US "0" position, and the menu shows that key. On a Hungarian layout it is Cmd+Ö, and the
Hungarian "0" key does nothing. The app's menu has Signoff (About Signoff with the version, Hide, Quit), File (Close,
Cmd+W), Edit, View (Reload, zoom, full screen) and Window. There is no Help menu. Actual Size has no shortcut,
because Cmd+0 belongs to Window > Signoff. A right click
on the menu bar icon offers Open Signoff and Quit Signoff. With many menu bar icons,
macOS may tuck it away with the others it hides. Quitting the app leaves the inbox running (`signoff inbox
stop` ends it). macOS asks once whether the app may send notifications. A notification says only how many wait,
and a click on it opens the window. A round you put back with **Back** raises the count but sends no
notification. Started from
the Dock, the inbox runs on the `python3` of `/usr/bin`, which on a Mac without the Command Line Tools offers to
install them.
