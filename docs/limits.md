# Limits

- The page's own labels are in English and Hungarian.
- Text is plain, but for an item's `description_md`; an `http(s)` address in some texts is a link.
- Attachments: up to 256 KiB each, 20 an item and 200 a round. A round's attachments together take up to 2 MiB of the page
  and the past-decisions page holds up to 16 MiB of them, both counted as sent, where `<`, `>` and `&` take
  6 bytes each; past that an attachment is not shown.
- A `.md` attachment shows rendered while its page has room: a page (a round's page with all its rounds, or the
  past-decisions page) parses up to 1 MiB of `.md` text and makes up to 3 MiB of rendered trees, counted as sent;
  past that a file shows as lines only, and its box says so. On the past-decisions page the trees also share its
  16 MiB with the attachments' text, which comes first.
- Commands: up to 10 an item, each at most 4000 characters and 60 lines. A command's text must not start or end
  with a space or line break. Its `lang` is up to 20 letters, digits or `+#._-`.
- A number item: one value, from -10^15 to 10^15, at most 10,000 steps from its lowest to its highest, both within
  10^12 steps of 0, and a unit of up to 16 characters. There is no range answer (from–to) and no logarithmic scale.
- A drive-relative or network path in a decisions file (`C:foo`, `\\host`, `//host`) is refused, on every OS.
  Attachments take only relative paths; a picture or board may still use an absolute path inside the folder.
- Pictures, boards and attachments are read at start; changing a round's files while the page is open needs a restart.
- The answers say what was chosen, not what you looked at: after a timeout, an untouched item shows the
  recommendation.
- Every round in a folder must be valid, done ones included: a broken earlier round stops the run. The
  past-decisions page is the lenient view.
- Marks are rectangles on pictures, not on boards.
- The inbox lists a todo file's first 300 rows (an item and the items under it are one row) and says so when there
  are more. The rows past them, waiting ones too, are not shown or counted.
- A closed app window counts as hidden. The app loads a fresh start link into it when it comes back, and the page's
  own reload may race that load.
- The inbox keeps one file open for each open round, so at start it raises its own open-file limit to 4096 where
  the system allows. Rounds past that limit are left off the list and the count.
- An inbox that cannot start leaves no `inbox.lock` when its page is broken or its port is taken. One that fails
  later (its control socket, the bind, or `inbox.json`) leaves `inbox.lock` in the home, and Signoff deletes nothing.

Plan review (how it works, and every case that gets Claude Code's own dialog: [Plan review](running.md#plan-review)):

- It takes only the main conversation's plan. A call that carries an agent id gets Claude Code's own dialog: a
  subagent's does, and so does a teammate's that runs inside the lead's session. A teammate in a split pane is a
  `claude` process of its own, so its plan can be taken over as that session's own. That was not tried.
- Whoever can write your answers or plan file, or get a start link of the inbox, can approve, and that approval
  ends plan mode with no dialog; the agent is told to follow its notes while it builds, as yours. In plan mode
  Claude Code by default leaves a Bash write to its auto mode classifier. See [the security model](security.md#what-runs-and-what-leaves-your-machine).
- Under an organization's managed guard that runs no `classic` hooks of a mod, Claude Code's dialog asks once more
  after an approval. How plan review behaves there was not measured.
- The plan review's measurements here were made on macOS and Linux. On Windows a real Claude Code (2.1.348) ran one
  review to its approval, in an Orca tab. A headless Claude Code there measured the same 40-second tool hook limit.
  `signoff plan` has also run on a Windows CI runner, as an administrator.
- On Windows, `signoff plan` checks its folder for links, pins it by a handle, checks the path again and that the
  pin is the same folder, and checks the pin after each file it creates. Two gaps are left, both open only to
  someone who can write the project's folders as you: a swap that is undone again between the second check and
  the identity check (two swaps that win a race), and a junction set on the pinned folder while it is still empty,
  which lets the first file it creates land where the junction points (a local folder) before it exits 1. A folder
  on a mapped network drive or a `subst` of a share is refused (exit 1): the plan then gets Claude Code's own
  dialog, or the review's did-not-run message.
- On Windows with long paths off, a topic folder whose path is over 260 characters may be refused as not on this
  computer (Python then keeps the `\\?\` prefix on its real path); the review then does not run for that load.
- When a review ends without an answer (the session ends, or the plan goes through another way), its round leaves
  the inbox at its next look. The round's files stay until the topic's next plan replaces it. A review that an
  older plugin (before 0.6.2) started still waits in the inbox for up to 14 days, as before.
- A look of the inbox while a reload restarts the review can drop its round for a moment. A save on the open page
  then fails (404). Open the round again from the inbox's list; the answers saved before stay.
- A `/rewind` does not end an approval that waits. Leaving plan mode with no prompt before the next plan does not
  end it either, because no event says so.
- A prompt outside plan mode ends an open review only when its command runs in this load of the mod. After a load
  with no inbox running, the review waits until the next plan resumes it.
- A message the engine already holds cannot be taken back. So a message can follow a plan that went through, a
  `/clear` or a new review.
- A call has a time budget in the hook, and that includes its wait for another call's decision. Past that, Claude
  Code's own dialog takes the call. In Claude Code's test kit the budget was 10 seconds up to 2.1.337 and 40 seconds
  from 2.1.339. We have not measured it in a live session.
- An interrupt after the approval was used up loses the approval. It is never restored.
- A second call at the same time as a pass opens a round. The pass leaves that round in the inbox.
- Two calls of the same plan text whose windows overlap cannot be told apart (seen once in three runs on 2.1.323).
  Either one gets the approved plan once.
- Claude Code's exit ends the review's child before `session.end`. The review then counts as did not run, and its
  message and toast reach no session.
- If the mod cannot list the topic folder at a take-over, or finds no project root, it keeps no `after`. After a
  reload the resumed answer is then refused, and a new round opens.
- If `project_root()` finds the topic folder somewhere else than the mod does, `after` is 0. Then only the clock
  checks stop an old answer. No ordinary case of this is known.
- A session root or folder that is a link to a path with a control, format or separator character is taken over,
  and its answer is lost, because the command prints the resolved path.
- A message that never settles holds the hand-over and the wake until a reload. If an answer that is no approval
  waits, every plan gets its deny until a reload, a `/clear` or a `/resume`.
- A reload forgets that an answer waited. Another text then drops it.
- With the auto mode classifier off in plan mode (`useAutoModeDuringPlan`), a Bash command that a rule of yours
  allows can still write there (measured on 2.1.323 and 2.1.330). Write and Edit did not write, but that run
  answered no prompt, so an ask was not told from a deny.

The band and the messages from the inbox:

- The toast fires once a session, after a count of 0 and two counts above it in a row. The mod reads no `backs`, so your own
  Back after a count of 0 can set it off.
- A session whose mod does not look (`claude -p`, the SDK, managed mods only) still counts as live. New sessions of
  the project get no hand-over while it runs.
- A project that the session root moves into gets its older requests at a later session start with no other live
  session of the project.
- A root move while `inbox requests` runs, which no look saw, still has that reply sent for the old root.
- Restart the inbox cannot stop an old inbox that is stuck and does not answer. Both steps then fail: the stop
  after 5 seconds and the open after 15. The toast says the inbox did not open, and the band still says
  *inbox out of date*. Stop that inbox's process yourself, then press Restart again.
- A message whose send was still waiting when the mod reloaded, and that an Esc then dropped, goes again at your
  second turn after the reload. A `/cd` into another project between the reload and the Esc leaves it to a later
  session start.
- The hooks note a session by each event's `cwd`. After a shell `cd` into another project, the inbox can count the
  session there while its mod hands over the requests of the root's project.

Sessions and the hooks:

- No hook comes between an approval and the end of the tool. A long tool you allowed stays a wait until it finishes.
- The Notification names no tool. Any tool result of the session ends its wait, and with parallel subagents it can
  be another agent's.
- A session's hooks do not lock its file. A result within the Notification hook's own run can leave the wait
  standing until the next tool result or Stop, and a Stop within it until the next prompt.
- A live pid counts as the session's (on Windows only when that process started at most 2 s after the file's time).
  A session killed while it waited, with its pid reused, stays a counted wait until its file is `SESSIONS_MAX_AGE`
  old.
- On Windows without Git Bash the hooks run their PowerShell part. That path has not run under a real Claude Code
  yet: CI runs each command in `powershell.exe` and `pwsh` as a stand-in, with a command line Claude Code may not
  use.
- While the inbox is not live, the events write nothing. A session file can be stale when an inbox starts, until the
  session's next event. A session that ended meanwhile is never marked `ended`, so only its pid tells.

Parking, past decisions and the app:

- An entry in `parked.json` for a round that is done stays in the file until your next Park or Back. An entry
  whose topic folder you deleted stays for good, as a Park cannot tell it from a folder away for now, and it counts
  toward the 200 parked rounds the file takes. A parked round whose file changed comes back as if put back at the
  file's time, so a file whose new time is over 14 days old (an old copy restored) shows nowhere. A round
  parked before 0.6.2 has no file time there, so a later round written at its path is parked at once.
- Text heavy in `<`, `>` or `&`, or long lists of small numbers, can take 6 times its size on the past-decisions
  page. Such a round passes the size estimate, is read, and is then dropped by the exact check.
- The past-decisions page finds a folder only through a run file. It misses a folder that only older runs used (past
  the newest `MAX_HISTORY_RUNS` run files), one that only runs before the inbox first ran used, and one that only the
  plugin's folder setting names.
- One hostile 256 KiB `.md` attachment can take about 37 MiB while it is parsed (measured on Python 3.9). Empty
  table cells and inline nodes inside another are stopped only by the 1 MiB parse limit. A whole 1 MiB of empty
  table cells took 0.35 s on Python 3.13 and 0.51 s on 3.9.
- The app's `backs` count counts the rise of a Back, not the fall of a Park. A new round that lands in the same read
  as a Park and its Back sends no notification. The badge still shows the count.

On Windows:

- The mod has run in one real Claude Code session there (2.1.348, in an Orca tab, with Git Bash): the band, the
  toast, the panel, a message handed over and a plan review. All else it does there has run only in the simulated
  Claude Code of its test kit.
- An inbox started from an Orca tab used to stop when the tab closed. Now `signoff inbox open` starts it out of
  the tab's job, and it keeps running. This was tried in a real Orca tab, from the shell and from the plugin's mod.
  Started through `py` (the agent's `signoff` command), it was tried only in CI. A terminal whose job allows no breakaway keeps
  the inbox in that job, and closing that terminal may stop it.
- With `SIGNOFF_INBOX_HOME` set, the mod starts nothing on Windows (a folder anyone may have made first). So a test
  that points the inbox at a temporary home cannot show the band or the panel there.
- Without Git Bash, an agent's `signoff` command runs in PowerShell, which starts `signoff.cmd` in cmd. There, a
  folder name with `&` can start a second command, and `%` or `^` can change the name that Signoff gets. Git Bash
  is the safe way.
- `signoff.cmd` tells cmd to look for `py` on `PATH` only, not in the working folder first. A `PATH` that holds `.`
  still gives the working folder.
- The hooks look for `py` on `PATH` only, not in the working folder. A `PATH` that holds `.` still gives them the
  working folder in Git Bash, and in PowerShell 5.1 and 7, which run a `py.cmd` or `py.bat` there (measured on
  CI). All three skip an empty element (`;;`).
- A hook in an elevated session (Run as administrator) may make a folder or file in the Signoff home that belongs to
  Administrators. An inbox that is not elevated may then not read it, and that project's items do not show. When the
  home itself was first made from an elevated window, it belongs to Administrators and an inbox started from a plain
  window may refuse it; then, in a plain window, move the folder away and run `signoff inbox open` again. Not
  measured.
- With a `PATH` that starts with an empty element (`;…`), cmd finds no `py` for `signoff.cmd` and says `'py' is
  not recognized`. Remove the leading `;` from `PATH`.
- A round's lock file that is a link to a regular file is followed there, because Python has no `O_NOFOLLOW`
  on Windows. Only someone who can already write in the topic folder can put one there.
- On a file system that cannot lock, a run stops with exit 1 and a line that does not help there. Keep the rounds
  on a local disk.
- Signoff writes a file to a temporary file and then renames it over the old one. Windows refuses that rename while
  another program has the old file open, so Signoff tries again four times within about 0.75 s. A program that
  reads a Signoff file without pause can still make a write fail: the page then shows an error, and the next change,
  Accept or Done saves the round again. On GitHub's Windows machines, two readers that each looked once a second
  made none of about 170 writes fail. Such a failure can also hit a run's entry in `runs/` (the inbox then does
  not see that run) or `state.json` (written again at the inbox's next look), with no error on a page.
- Windows checks access when a handle is opened. Another user who opened a folder in the Signoff home with the
  right to add files before the inbox put its access list on the home can still create files through that handle
  afterwards. That needs a home under a folder that user can write, such as one set with `SIGNOFF_INBOX_HOME` or a
  moved `LOCALAPPDATA`; the default home under your profile is not. With a home under such a folder, that user can
  also put a file in the home and then put the inbox's own access list on the home; the inbox then starts without
  walking it.
