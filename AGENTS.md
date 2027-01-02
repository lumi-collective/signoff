# AGENTS.md

Instructions for coding agents working on Signoff. The README says what it does for users.

## Layout

- `plugin/`: the plugin, and all an install gets. Nothing outside it may be needed at run time.
- `plugin/.claude-plugin/plugin.json`: the manifest, with the listing icon beside it. `.claude-plugin/marketplace.json`
  (repo root): this repo as its own marketplace, `source: ./plugin`.
- `plugin/README.md`: the directory listing's text: where it works, what it runs, reads and sends. Text
  only: no images, and no file of the plugin named in a code block. Keep it in step with the main README.
- `plugin/bin/signoff`, `plugin/bin/signoff.cmd`: launchers that run `signoff.py` with the given arguments
  (`signoff` with `py -3` in Git Bash when `py` is there, else `python3`; `signoff.cmd` with `py -3` looked up on
  `PATH` only). The `bin/` folder also keeps the
  directory listing to Claude Code.
- `plugin/hooks/hooks.json`, `plugin/hooks/hook.sh`: the plugin's hooks for the inbox, run by Claude Code in every
  session (SessionStart, UserPromptSubmit, Notification with the matcher `permission_prompt`, PostToolUse,
  PostToolUseFailure, Stop, StopFailure, SessionEnd). The command exits 0 when `hook.sh` is not there, else execs it;
  `hook.sh` runs `signoff.py inbox hook` with `python3` and always exits 0. On Windows `hook.sh` looks at
  `%LOCALAPPDATA%\signoff` (else `%USERPROFILE%\AppData\Local\signoff`, else it exits 0) with the same gate and runs
  `py -3 -I`; without Git Bash the part after `#>` does the same in PowerShell (`$env:` values only, an empty
  `LOCALAPPDATA` and `USERPROFILE` exit, always `exit 0`).
  PostToolUse and PostToolUseFailure run `hook.sh clear`; SessionStart has two groups: `startup` runs
  `hook.sh start`, `resume|clear|compact|fork` runs `hook.sh session`. The plugin declares no monitor (Claude Code's
  `/restart` refuses while one runs). Tests: `test_hooks.py::HooksFile+HookLauncher+HookFastPath+NoMonitor`; the gate
  that keeps `hook.sh` out of Python is in the hooks rule.
- `plugin/hooks/register.tsx`: the plugin's mod, the hooks module `hooks.json` names under `modules`: the band
  (`Signoff: N waiting · /signoff:open`, an older inbox's `inbox out of date`, Open, Hide), toast, status line, the hand-over of the inbox's requests, the plan
  review, the panel (the `signoff` pane) and the answer to `/signoff:open` (declared by `plugin/commands/open.md`). Its
  session values are declared in `plugin/types/index.d.ts`; the `hint` option (`band`, `status`, `off`) and `plan`
  (`inbox`, `off`; default `off`) list the values the mod accepts. Its test, `tests/register.test.tsx`, stays out of
  `plugin/`: `tests/mod_test.py` runs it with a copy of `plugin/`. It runs in CI on Claude Code's stable and latest
  channels, and on next, whose failure leaves the run green.
- `plugin/commands/demo.md`: `/signoff:demo`, typed only (`disable-model-invocation: true`); its body has the model
  copy `plugin/demo/` (round 1 of `examples/demo`, two mockups) into a `mktemp -d` folder, run Signoff on it, and
  give the user the `rm -r` command without running it.
- `plugin/skills/signoff/SKILL.md`: the skill that tells an agent when to use Signoff. Its description is in every
  session's skill list, so it stays short; the inbox's text is in `plugin/skills/signoff-inbox/SKILL.md`, whose
  description loads it only while the inbox is in play. SKILL.md loads whole on every use, so it stays under 9 KiB
  and holds the whole path of a plain round: write it, run it, read the answers, act. The files beside it are
  read only when SKILL.md says so: `fields.md` (the other keys), `answers.md` (a failed start, an exit other
  than 0, marks and line notes), `setup.md` (a shared repository, no browser), `withdraw.md` (a round no longer
  needed), `assume.md` (choices already made, for the user to undo) and `past.md` (`--history`). Their size is
  capped too. It links each by a relative path and they hold no `${...}`. It reads one option of `plugin.json`,
  `folder`. Tests:
  `test_skill.py::SkillTest`.
- `plugin/signoff/*.py`: the server and command line, seven files, Python 3.9+, standard library only. `signoff.py` is
  the command line (`main`) and the one file the launchers and hooks run; it puts its own folder first on `sys.path`
  (`-I` leaves it off) and turns off bytecode writing before it imports the others. `common.py` holds what they share
  (the Signoff home, locks, the atomic write, the project, request files, ports); `rounds.py` a run
  (`load_decisions`, `check_answers`, `make_server`, `markdown_blocks`, the waiter, `signoff plan`, `plan_round`);
  `history.py` the past-decisions page; `inbox.py` the inbox (`InboxServer`, `parse_todos`, `inbox_request`);
  `hooks.py` the hooks and `signoff inbox requests|done`. Each file imports names one by one and only from files
  below it (`hooks.py` and `rounds.py` from `common.py`, `history.py` also from `rounds.py`, `inbox.py` also from
  `history.py`, `signoff.py` from `common.py` and `hooks.py`), so a hook loads only `common` and `hooks`. Every
  importable name is still `signoff.<name>`.
  `oslayer.py` holds the Windows calls of the home check (its owner, walk and DACL), the `python` key's check and the control socket, loads `ctypes` inside its
  functions, reads no JSON and imports none of the others; only `inbox.py` imports it, on Windows.
  Test: `test_modules.py::Modules`.
- `plugin/signoff/page.html`: the page's template: its markup, the theme part, and a line `__PART:<name>__` for each
  part (`page.css`, then the script in `page-common.js`, `page-inbox.js`, `page-items.js` and `page-rounds.js`: one
  script cut where braces balance). The server puts it together once at start (`page_source()`, `PAGE_PARTS`) and
  stops (`cannot start`, exit 1) when the lines or a part are wrong. Each file stays under 256 KiB, as the plugin
  catalog holds a larger file for a reviewer. No build step, no external requests. The page's colours sit between the
  `<!-- theme: -->` and `<!-- /theme -->` markers, the output of `tests/theme_tokens.py`, pasted in by hand. Tests:
  `test_rounds.py::PageAssembly`, `test_theme.py::Theme`.
- `THIRD_PARTY_NOTICES` and `plugin/THIRD_PARTY_NOTICES`: the same text, the credits for the palettes' colours. The
  plugin copy is there because an install gets only `plugin/`; `test_theme.py::Theme` keeps the two equal.
- `plugin/signoff/schema.json`: the decisions file's JSON Schema, kept in step with `rounds.py` by
  `test_schema.py::SchemaFile`.
- `tests/theme_tokens.py`: the palettes' upstream colours mapped onto the page's tokens;
  `python3 -I -B tests/theme_tokens.py` prints the page's theme part. Not needed at run time.
- `tests/`: unittest suites, and the mod's test with its runner (`register.test.tsx`, `mod_test.py`; neither is a
  `test_*.py`, so discovery skips them). `support.py` makes a temporary topic folder (one file, or `round-NN.json`
  rounds) and runs a server on a thread. It points `SIGNOFF_INBOX_HOME` at a missing folder for every test and
  child process, so a run is the plain run unless a test passes its own home, and drops `SIGNOFF_PORT`,
  `SSH_CONNECTION` and `SSH_TTY`, so every run gets a random port and may open a browser unless a test says
  otherwise. Its `patch_all` and `patch_many` patch a name in every module that binds it; no test patches the
  `signoff` module itself, where a patch reaches no code. `line_rule.json` pins how a line note counts an
  attachment's lines, read by the server's tests; the page's count must match it. `test_contract_http.py` checks
  the security and run contract against the command line as a separate process, over HTTP, its exit code and
  stdout only; `SIGNOFF_CONTRACT_CMD` (POSIX shell words: forward slashes in a Windows path) swaps in another
  implementation. It must take the same arguments (`--no-open`, `--timeout`, `--history`, `--port`,
  and `plan --topic <t> --folder <f>` with the plan on stdin), print its
  `http://` start link on stderr, and honour `SIGNOFF_INBOX_HOME` and `SIGNOFF_PORT`. It must be the
  server process itself (a
  launcher that execs, as `plugin/bin/signoff` does): the suite stops it with kill, SIGINT, SIGTERM and SIGHUP.
  `docs/development.md` says what each of its classes checks. `test_cli.py` (`Cli*`, `WaiterVerdict`, `FixedPort`, `NoBrowser`), `test_inbox.py` (the inbox in
  process, with the process starters and the browser stubbed) and `test_hooks.py` cover the rest.
- `examples/demo/`: synthetic decisions with mockups: `decisions.json` as one round, and the same questions as
  `round-01.json` to `round-04.json`, the source of the screenshots in the README and `docs/`; `boards/` holds a board.
- `examples/history/`: a synthetic project for `--history`, its answers and outcome files committed.
- `scripts/release.py`: the release step, run on the pushed release branch. It pushes main and the signed tag
  `v<version>` together only when the newest `test` run of that branch on that commit succeeded (read with `gh`),
  then makes the GitHub Release; `tests/test_release.py` covers it with a local origin and a stand-in `gh`.
- `app/`: Signoff, an optional macOS app (Go, Wails v3.2.0 pinned in `go.mod`, cgo) around the inbox. Not part of the
  plugin; the plugin never needs it. `build.sh` builds `app/bin/Signoff.app` (git-ignored), ad-hoc signed, without
  npm. The Homebrew cask (`lumi-collective/homebrew-signoff`) runs it with `SIGNOFF_LAUNCHER=link` from a release's
  source tarball; no prebuilt app is shipped. The app runs the plugin's command: fixed at build time
  (`SIGNOFF_LAUNCHER`, default this checkout's `plugin/bin/signoff`), or with `link` what the home's `launcher` link
  points to. It asks the control socket for a start link first, and starts `signoff inbox serve` (when no inbox holds
  `inbox.lock`) only when none answers; a click on a visible window shows it before it looks at the inbox. It shows
  the count of `state.json` as a Dock badge, a menu bar item and a notification when it rises. Closing the window
  hides it. macOS only; notifications work only when the app runs from an Applications folder, the badge from
  anywhere. The icon is `app/icon/Signoff.icns`, made from `icon/icon.svg` by `icon/build-icon.sh icns`, and
  `icon/menubar.png` from `icon/menubar.svg` by `icon/build-icon.sh menubar`; run the one whose SVG changed, by
  hand. The page's header and sidebar mark is a CSS sketch of the icon (no check mark). Its security rules are in
  the app rule.

## Tests

Run all of them before you finish:

```
claude plugin validate plugin
claude plugin validate .claude-plugin/marketplace.json
python3 -I -B tests/mod_test.py
python3 -I -B -m unittest discover -s tests
python3 -I -B tests/e2e_browser.py
```

`python3 -I -B tests/e2e_browser.py` drives the server and the page in headless Chrome (real mouse clicks, start
link to Done) and checks the exit code, stdout and the answers files. It is not a `test_*.py`, so discovery skips
it. CI runs it on Linux and Windows; run it yourself after a change to the page or the run flow (needs Chrome,
`CHROME=<path>` if not found). It proves the server and the page in a browser, not a Claude Code session.

To run the contract suite alone against another command:
`SIGNOFF_CONTRACT_CMD='<command>' python3 -I -B -m unittest discover -s tests -p test_contract_http.py`.

They must also pass on Python 3.9. Write the failing test first, then the fix. Do not weaken a test to make
it pass.

After a change to `app/`, or to where the page switches at 760 px (`main_test.go::TestWindowKeepsTheDesktopLayout`
counts the media queries and `matchMedia` calls), also run these (macOS, Go 1.26 or newer):

```
cd app && go vet ./... && go test -count=1 ./...
```

`TestRealInbox` runs the plugin's own inbox in a temporary home through the app's steps, so a change to the
control socket, `inbox.json` or `state.json` shows there too. `-count=1` because the plugin is outside the Go
module: the test cache does not see a change to the plugin's Python files. CI runs these on macOS, then builds the app as the
cask does (`SIGNOFF_LAUNCHER=link sh build.sh`), in the `test` workflow that `scripts/release.py` waits for.

## Invariants

- **Security rules are not optional.** Bind `127.0.0.1` only, on port 0 unless the user asks for one: `--port N`
  on a run or `--history`, else `SIGNOFF_PORT` (also for `inbox serve`), N plain ASCII digits from 1024 to 65535
  (below, a browser leaves `:80` out of Host and Origin); `0`, or an empty `SIGNOFF_PORT`, a random port
  (`--port ""` is a bad value); it is read only by what binds (a run, `--history`, `inbox serve`, and `inbox open`
  before it starts one), never by the hooks or `inbox requests`. Never a fixed port by default, never another address.
  Before a fixed port's bind, `port_in_use()` tries a connection to `127.0.0.1:<port>` (it catches a same-user
  `0.0.0.0` listener that macOS's `SO_REUSEADDR` would bind beside); best effort, a listener that starts between
  the look and the bind is not seen. `inbox serve` looks before it makes `inbox.lock`. On Windows without
  `SO_REUSEADDR`, which there lets a second socket bind a port in use, and with `SO_EXCLUSIVEADDRUSE`;
  `SO_REUSEPORT` nowhere (a test pins both).
  Every link Signoff prints or hands out names `127.0.0.1`. A fresh token in the path on every
  request; exactly one `Host` header, equal to `127.0.0.1:<port>` or `localhost:<port>` (no other name, case,
  port or form: not `LOCALHOST`, `localhost.`, `127.1`, `0.0.0.0`, `localhost.example`, `[::1]`, a missing or
  empty Host, nor two Host headers in either order); a save (`POST /<token>/save/<round>`) needs
  `application/json`, the page's own `Origin` (`http://` and the request's own Host, so a page loaded by either
  name saves and an Origin of the other name is refused), and `Sec-Fetch-Site: same-origin` when present; a body within its round's limit,
  checked against that round's decisions file. Each rule has a test that sends the bad request, in process and
  in `tests/test_contract_http.py` against a separate process; a new route gets the same tests in both.
- **The browser opens a single-use start link** (`/b/<start token>/`, a second token), never the page URL. Its
  first use redirects to the page; a second use gets 410 (its text tells the user to ask the agent to open
  Signoff again), stores nothing more and stops the run with exit code 1 (stderr tells the agent to run the same
  command again). A Done within `DONE_GRACE` seconds of the first use ends the run only when that time is up. No cookies.
- **The inbox hands out start links only on its control socket.** `inbox.sock` in the Signoff home: a Unix
  socket, 0600, in the 0700 home (on Windows an AF_UNIX socket made through `ctypes`, not inherited, its own DACL
  read back after the bind: the user's, allow ACEs only for SY, BA, OW or the user, else the inbox stops); one JSON line in (`{"op": "open"}`, `{"op": "stop"}`,
  `{"op": "rows", "project": <id>}`,
  or `{"op": "open", "run": <n>, "round": <n>, "item": <n>, "inbox": <n>}`; at
  most 4 KiB), one out. Any other op gets the unknown-request reply, `{error}` with no link or token: so do
  `offer` and `accept`, which a 0.3.0 or 0.4.0 app still sends, and `app_target` and `app_open`, which a 0.4.0
  panel's App button and its app send, and `elsewhere`, which only a 0.5.0 development build sent. A plain `open` ignores keys it does not know, so
  such an app's `{"op": "open", "offer": <id>}` gets the list's link. Each `open`
  makes a pair: a start link that works once within `START_TTL` seconds, and the page token it
  opens, closed after `PAGE_IDLE` seconds without a request. A second use, or a late first one, gets 410 (404 once
  the inbox has dropped the closed pair) and closes that pair only (its page token opens nothing more); the inbox
  and other pairs go on. Each connection gets its own thread and 5 seconds in all. After `stop` the inbox closes
  its control socket before it answers, and a request already taken gets `{error}`, never a link. Tests:
  `test_inbox.py::InboxStopping`, `test_contract_http.py::InboxPort`. The home must be a folder of
  the user's own, not a link. On Windows the home must also be no reparse point and owned by the user (`TokenUser`
  or `TokenOwner`). Until its DACL is the inbox's protected one (SY, BA, the user), the inbox walks it (at most
  10,000 entries, any reparse point but the home's own AF_UNIX `inbox.sock` refused, each entry the user's with
  allow ACEs only for SY, BA, OW or the user: explicit ones first, all on the second walk), writes that DACL, and walks it again; a failure, or any
  error in the check, is one stderr line and exit 1, nothing removed or changed but that DACL when the second walk
  fails. `signoff inbox open` makes `logs/inbox.log` only after the same check. Tests:
  `test_oslayer.py::Home+Wiring+Parsing`. No route, log line or file ever holds a link or a token. Its routes,
  all under a live page token with the same Host rule: `GET /<page>/` (the list), `GET /<page>/state` (the
  count as in `state.json`, JSON), `GET /<page>/run/<n>/` (a
  run's rounds on today's page), `GET /<page>/run/<n>/img/<k>`, `POST /<page>/run/<n>/save/<round>` (today's
  save rules), `POST /<page>/request` (a message on a todo item or Later on one, today's save rules with
  `MAX_REQUEST_BODY`; see the request rule), `POST /<page>/prefs` (the theme kept, the same rules with `MAX_PREFS_BODY`; see the theme rule),
  `POST /<page>/park` (Park and Back, the same rules with `MAX_PARK_BODY`; see the parking rule),
  `GET /<page>/history/<project id>/` (that project's past-decisions page, see its rule) and its `img/<k>`, and
  each run's boards under that run's own board token, a project's past-decisions boards under that project's
  own. The list page asks for `state` every 5 seconds, and a round's page and the past-decisions page under the
  inbox every 60 seconds and when shown again, so an open tab keeps its page token alive; a closed one expires
  after `PAGE_IDLE`.
- **The mod's panel list is numbers and one-line titles.** `rows` takes `project`, a project id (16 hex digits;
  anything else gets `{error}`), and answers `{rounds: [{run, round, title, item, items: [{item, title}]}], more,
  inbox}`: each
  open round of that project's live runs and orphan rounds (held ones too, parked ones never), oldest run first, `run` its number (`run/<n>/`),
  `round` its index in the run, `title` its `tab` or else its `title`, `item` the index its own row opens (its
  first item not yet decided, else its last, whose Focus shows the round's tail with its Accept and Done), and its
  items not yet decided by their index in the round (decided, `_decided`: a saved `choice` that is not null or an
  empty list, with a `source` other than `recommended`; an empty list with `source` `user` on an item with
  `recommended`, the recommendation the user unticked; or an item with `settled` whose
  saved choice (or, unsaved, its recommendation) equals `recommended`, a `many` list in any order). Titles are the
  decisions file's own texts, each one line (every control, format and line-separator character a space), cut to
  `MAX_PANEL_TEXT`. Signoff replaces the project's folder with its name and the user's home with `~`, but does
  not filter the agent's text otherwise: a URL in it stays, and so does the folder written through a link (the
  inbox knows only its real path). At most `MAX_ROWS` rounds
  and items in all, so the reply fits the 64 KiB line `inbox_request` reads (a test checks the worst case);
  `more` counts the rest. No path, link, token or item id of its own (a URL the agent wrote in a title stays).
  `signoff inbox rows <folder>` asks it for the project `project_root()` finds for that absolute folder (the
  hooks' project) and prints the reply as one JSON line; for a folder outside any project it prints the empty
  list without asking an inbox. It never starts an inbox. `inbox` is the inbox's own number, drawn at its start
  (1 to 2^31 - 1): a run's number is never reused while an inbox lives, but a restart numbers the runs anew.
- **A panel row opens its item and nothing else.** `open` with `run`, `round`, `item` and `inbox` (all four or
  none; each a whole number from 0 below 2^31, never a bool, and no `offer` beside them; else `{error}`) gives a
  start link whose first use opens `run/<run>/#focus=<round>/<item id>` when `inbox` is this inbox's number, that
  run is live or holds orphan rounds, that round is open in it (held too) and the item index exists; the server maps the index to the id.
  Otherwise, the list's link, as a plain `open` gets. It waits for the inbox's look; a plain one never does. `signoff inbox open --run <n> --focus <round>/<item> --inbox <k>` (with `--no-open` or not, each
  once, in any order; plain decimal numbers) asks for it, starting an inbox as `open` does (a new one has another
  number, so its link is the list's). The mod runs it for a row:
  an item's row opens that item, a round's row its `item`, All projects the plain `open`. A rows reply that lists
  a round without `item`, or rounds without `inbox`, is another shape to the mod. `--app` (which 0.4.0's panel
  sent) is an argument it does not know: the usage error, before anything runs.
- **`state.json` counts what waits, with no text.** The inbox alone writes it in the home, atomically, 0600:
  `schema, at, waiting, projects[{id, monogram, waiting}], backs`. `backs` is a whole number, kept in the
  inbox's memory and written with every count: how many times the user's own Back raised `waiting` since this
  inbox started (one per Back whose write counted more than the count before it; 0 at a start). It holds no text,
  path or id, and `schema` stays 1: a reader that does not know it (the 0.4.0 app, the mod) skips it.
  `waiting` is the number of rows in Waiting on you
  (open rounds of live runs, orphan rounds, todo chains whose top item or a step is marked waiting, each once, and live sessions waiting on the
  user; never an Idle session or a parked round), the same list the page shows; `id` is null for a run
  outside any project. It is written at start and whenever the count changes, from the inbox's own look every
  `STATE_EVERY` seconds, and at once after a Park or a Back; `at` says when. Never a title, path, todo text, link or token. It stays when the inbox
  stops: a reader trusts it only while `inbox.lock` is held. A reader that cannot lock (the mod) trusts it only
  while `inbox.lock`'s time is within `LIVE_WITHIN` (15 s) of now: the inbox touches it at each look, every
  `STATE_EVERY` seconds, and a stopped, killed or stuck inbox does not.
- **A parked round waits in the home's `parked.json`, never in the project.** `POST /<page>/park` takes exactly
  `{run, round, park}`: `run` and `round` whole numbers below 2^31 (never a bool) that name a round open on the
  list now (`run/<run>/`, its index there; 409 otherwise), `park` a bool; the client never sends a path. The
  server maps the numbers to the round file's real path and writes `parked.json` in the home (`schema, rounds:
  [{path, at, back?, mtime?}]`, paths and times only), atomically, 0600, under the look's lock, so two posts keep both. A
  round is parked while its entry has no `back`: Back keeps the entry and sets `back` to its time, a Park after it
  takes `back` off and sets `at` anew; a repeat Park, or a Back on a round not parked, is a 200 with no write. A
  Park or a Back first drops the entries of rounds no longer open (gone: no file in a folder it can read; a folder
  away keeps its entries, toward `MAX_PARKED`) or put back over `RUNS_MAX_AGE` ago. A Park keeps
  the round file's `mtime`; an entry whose `mtime` no longer matches counts as put back at the file's time. It leaves the file alone (409) when it is a link,
  not that JSON, or over `MAX_PARKED_FILE` bytes (such a file reads as nothing parked), and refuses (409) a write
  that would make it hold more than `MAX_PARKED_FILE` bytes (a Back too, as it adds a time) or a new Park past
  `MAX_PARKED` rounds: its text says to move the file out of the
  home. A Park of a round inside no known project's
  root is 409 too (a look would drop it). Each look reads the file again and takes an entry only when its path
  passes the checks of a round (absolute, real, no control character, a `.json` name that is no answers or outcome
  file, inside a known project's root, and, for a round no live run lists, `_open_round`: a regular file of the
  user's own); anything else counts as
  nothing parked. A parked round no recent run lists is read in as an orphan round of its own, so it still opens,
  saves and takes Done. The list shows it in Parked, never in Waiting on you, `state.json`, `rows` or the tab
  title, until Back or a change to its file, which put it back. A Park or a Back writes `state.json` at
  once. Tests: `test_inbox.py::InboxParked`, `test_contract_http.py::InboxPastAndParked`.
- **The mod costs a session nothing and shows no link.** It runs in every interactive session of everyone who
  installs the plugin, so it starts no process to look (the one it starts for a request it found new is the
  mod's hand-over rule's, and `signoff plan` and `signoff inbox open --no-open` are the plan review's, below): it
  checks `inbox.lock` in the homes `hook.sh` mirrors (or `SIGNOFF_INBOX_HOME`; no test keeps this copy in step,
  and a wrong one only keeps the band empty) through `$.fs`, and only once one is there it runs
  `${$.plugin.root}/bin/signoff inbox home`, once per load of the mod (again after an interrupt).
  Then it reads, through `$.fs` only, `inbox.lock`'s
  time, `projects/*.json` (the session's project is the longest `root` holding the session's root: where it
  started, or where `/cd` or a worktree move took it, never a Bash `cd`) and `state.json` (`schema` 1, a whole
  `waiting` for its project id, files over 64 KiB skipped), `inbox.json` (again only when its time or size changed:
  `schema` 1, its `version`), and once per load the plugin's own `plugin.json` `version`, also with `hint` `off`.
  An inbox whose `inbox.json` has no `version`, or a lower one than the plugin's, is out of date: the band says so
  (also at 0; the status line with `status`), and the panel adds Restart the inbox, which runs `signoff inbox stop`,
  then `signoff inbox open` (one at a time with the rows, exit codes only), unless a fresh read finds it no longer
  older. It never restarts an inbox of the same or a newer version. Any failure shows nothing. It shows that number,
  fixed text and the panel's titles, nothing else; it writes no file; to the model it sends only the request lines
  (the mod's hand-over rule) and the plan review's fixed denies and messages, each message with the answers path
  at most. Open and `/signoff:open` (also with `hint` `off`) open the panel: one run of
  `signoff inbox rows <session root>` per opening, never on a look, whose stdout is read as JSON of that shape
  (anything else: the panel says no inbox answered). Each row runs `signoff inbox open` with its target (see the
  panel row rule), one at a time; the mod reads only its exit code, never its stdout or stderr (a start link may be
  there), and an error only by its name, and the command's line goes to a toast, not the conversation. Every title
  is one line (no control, format or line-separator character). A test gives `inbox open` and `inbox rows` a link on stderr and terminal escapes in the titles, and
  checks every text the mod shows. Tests: `register.test.tsx` "the band shows the
  project count while the inbox lives", `register.test.tsx` "Open opens the panel: the rounds and their questions",
  `register.test.tsx` "a toast once per session, when the count rises from 0 for two looks",
  `register.test.tsx` "the band says an older inbox is out of date", `register.test.tsx` "Restart the inbox: stop,
  then open".
  On Windows the mod never starts `bin/signoff`, a bare name, a `.cmd` or a shell: every start runs `inbox.json`'s
  `python` (a drive-absolute `.exe`) with `-I -S -B <root>\signoff\signoff.py` (`-S` also where `open` starts
  `inbox serve` there: no `.pth` runs), the home as its working folder. It takes
  that key only under `%LOCALAPPDATA%`, `%USERPROFILE%` or `%ProgramFiles%` (never `%SystemRoot%`), not under the
  session's root or a project root, as a regular file, and never from `SIGNOFF_INBOX_HOME`; the session's environment
  is a trusted input. A key outside those three it takes only while the inbox is live; else nothing starts and a fixed
  toast says to run `signoff inbox open` in a terminal, and with such a key the panel shows no Restart, only a fixed
  toast to stop and open the inbox by hand. With no key nothing starts, and `/signoff:open` says to run `signoff inbox
  open` once. A refused key is checked again only once `inbox.json`'s time or size changes, or, refused as not
  live, once the inbox is live again. The inbox writes `python` only for its own `sys.executable` outside a venv, with no `pyvenv.cfg` in its folder or the one above, whose file
  and folders no other principal can write or take back (inherit-only ACEs skipped; on the folder above its own
  adding a file counts too, higher up only the rights that rename), and not under a project root, else one stderr
  line says why. Paths on Windows: absolute only as `X:\` with no `:` after it and no `.` or `..` segment, `\\`
  never a candidate, root or answers path; compared with `\`, no trailing `\`, lower case; A holds B only when equal
  or B starts with A + `\`. The session's project comes from `projects/` only (no `projectRoot`, no `.git`). Tests:
  `register.test.tsx` "Windows: the mod starts only the inbox's checked python, in the home", `register.test.tsx`
  "Windows paths", `test_oslayer.py::PythonKey+PythonKeyOnNtfs`, `test_inbox.py::PythonKey`,
  `test_hooks.py::WindowsPaths+HooksFile`.

  Plan review (AD-29): its hooks, registered only with `plan` `inbox` at the load (a change reloads the mod), are
  `tool.call` on `ExitPlanMode`, `classic.UserPromptSubmit` and `classic.PermissionRequest`, which answers that
  call's permission request for an approved plan. It takes a call
  over only when the `plan` option is `inbox` (off by default; any other value is off), it has armed, the inbox is live or it started one (below), the session's project found (one the hooks noted in
  `projects/`, else by `projectRoot`, the copy of `project_root()`, as a gate only: the root stays the session's)
  (checked at the call, also with `hint` `off`), the session id's first 8 characters are letters, digits or
  hyphens, the session root and the `folder` setting hold no control, format or separator character (the answers
  path would be refused there), and the call is in the main loop and carries a plan (`e.plan`, not empty once
  `trimEnd()` cut it) of at most `MAX_ATTACHMENT` in UTF-8; else `next(e)`, also with a review open.
  It then denies with fixed text (no path), keeps `{topic, text, phase, wake}` in
  `$.state` (`plan`), the topic being `<local date>-plan-<those 8>`, and
  starts `signoff plan` in the session's root with the plan on stdin and never in argv.
  With no live inbox (no `inbox.lock`, or one not touched within `LIVE_WITHIN`), a session in a project by
  `projectRoot` and a root and folder of one line, and no failure with no `server_id`, interrupt or lapse
  (`look.lapses`) before it, it first runs `signoff inbox open --no-open` once, with a 5 s limit, and reads only
  its exit code (its stderr holds a start link); a kept review and a running child get it too. With a live inbox
  after it the call goes on as above, and a deny comes with a fixed toast that the inbox was started (that the plan
  waits there only with the plain deny, a new review or a kept one of the same text); else `next(e)` and a fixed
  toast that names `signoff inbox open`. A lapse or an interrupt seen after the start gives `next(e)`, with no
  state, child or toast. On Windows it also needs a session root whose real path is a local drive path (`X:\...`,
  never `\\`), starts `signoff plan` through the checked `python` (see the mod rule) with the home as its working
  folder and an absolute `--folder` under the noted project's root, and takes the answers path only as
  `X:\...\<topic>\round-NN.answers.json`; no `projectRoot`. It starts an inbox there only with a lock in a default
  home, a `python` the panel could start and a noted project, else that toast; with no noted project (or a failed
  look for it), `next(e)` and, once per load, a fixed toast that the project is not noted yet and what to do. A key
  refused at a respawn is a failed start. Before it lists the plan folder it checks each part below the root (below
  the drive for an absolute setting) and the topic folder with `$.fs.stat` without `resolve`: a link or junction
  is `next(e)`. Tests: `register.test.tsx` "Plan review on Windows".
  On exit 0 its stdout must be one line, an absolute path ending `/<topic>/round-NN.answers.json` with no control,
  format or separator character, at most 4096 characters; stderr is never kept. Of that file (at most 4 MiB, what
  `$.fs.read` takes) it uses only `done`, `saved`, the `plan` item's `choice` and `source`, and whether its
  `comment` or `lines`, or the round's `free_text`, hold anything (never their text): `done`, `approve` and `user`
  are an approval when that round's `plan-NN.md` holds exactly the kept
  text, what the user saw (else the unread message), and anything else is none (revise, another source, a file
  too large, not done or unreadable), which is no failure either. An `answer` request never moves the phase.
  It sends `$.prompt.submit` (never `asUser`) with fixed text that names Signoff as its sender and the user in the
  third person, and that path only, as a JSON string: never the user's text or the plan's. A refused
  wake stays for the next main turn, with no timer and no other channel. An approval lets that exact text through
  once, in its root only: the state is made idle and the wake dropped before
  `await next(e)`, so two calls or a reload during the dialog get no second pass, and it passes only when that write
  took the approval and no interrupt came after it. While the passing call's `next(e)` runs, its window is open, in
  the module's memory only. The binding is by time, not by id: the permission request carries no `tool_use_id`. The
  window's first `classic.PermissionRequest` for `ExitPlanMode` with no `agent_id`
  takes the window, matching or not. It gets the `allow` only with the keys `plan`, `planFilePath` and
  `allowedPrompts` (left out of the allow) and no other, the plan equal to the approved text after the same trim and `planFilePath` as the passing call carried
  it, and only when the hooks beneath it (mods below, the user's settings hooks) give no `decision` and no
  `block` of their own, which go back unchanged; anything else they return (a `preventContinuation`) stays beside
  the allow. Any other request, a later one and one with no window open get `next(e)`, Claude Code's own dialog.
  Any other end (a non-zero exit, a signal, a failed start, another stdout) sends the fixed did-not-run message
  and a fixed toast (no path), ends the review, and takes no plan over for the rest of the load or until `inbox.json`'s `server_id` changes. A
  prompt outside plan mode ends a kept approval, and a review whose child runs in this load, as a native success does.
  It writes no file and shows no link. Other installed mods are trusted, as they can write `$.state` and rewrite the
  tool's input; whoever can write the answers or plan file, or get a start link of the inbox, can approve, and that
  approval ends plan mode with no dialog and has its notes followed while building. Tests: `register.test.tsx` "Plan review: an ExitPlanMode waits for the user in Signoff.",
  `register.test.tsx` "The review's root:
  a move of the session's root", `test_cli.py::CliPlan`, `test_contract_http.py::Plan`, `test_inbox.py::InboxPlan`.
  The measured limits of the review are in `docs/limits.md`.
- **The inbox writes a round only while it holds its lock.** It takes `<round file>.lock` for the open rounds
  of each live run in `runs/`, each file once however many runs wait on it; when another process holds one, that
  run's rounds are shown read only and saves get 409 until a look takes the lock, never for good (a file system
  that cannot lock: one stderr line, best effort, as for a run, and read only on Windows; a lock that is no regular
  file or cannot be opened: read only). It lets go at its next look after the run ended or died, unless the open
  rounds are orphan rounds (open rounds in a regular file of the user's own, with no outcome file, of no plan
  review's run), which stay (an orphan row has `orphan: true`, its page says the run that asked has ended and the
  answer goes to the project's sessions, and once every round of the group is done the inbox writes its answer
  request: see the request rule). Saves go through `check_answers` and the run's own writer, so a waiter wakes on
  the answers file. One inbox per home: it holds `inbox.lock` while it lives, trying for about half a second first
  (no test). Tests: `test_inbox.py::InboxHeld+InboxOrphan+InboxLife+InboxPlan`, `test_cli.py::CliInbox`.
- **The inbox reads a project's todo file and never writes it.** The first of `_bmad-output/todo.md`, `TODO.md`,
  `todo.md` under the root in `projects/<id>.json` that is a file inside the root, at most `MAX_TODO` bytes; or,
  when that file has a `todo` key (set by hand), the file it names and no other (`project_todo`): a string, checked
  as a picture's path is (`_inside`: no control character, no drive or network path, inside the resolved root
  with links followed, an absolute path too), and a regular file. A bad key, or one naming no file, keeps the
  project on the list with fixed text for `file` and `error` (`TODO_KEY_FILE`, `TODO_KEY_ERROR`), never the
  value; a message or Later on that project gets 409. An
  open item is `- [ ] text` (`*` and `+` too) with its indented lines; one waiting on the user starts
  `- [ ] (waiting on you: <what>) text`, exactly so (English only; `<what>` may hold one level of parentheses).
  A chain is one row: a top-level item that is
  open, or done with an open item under it, with every item under it (`TODO_DEPTH` deep) as its steps, never a row
  of their own; the row is in Waiting on you when the item or any open step is marked, and a round it names (at most
  `MAX_ROUND_LINKS`) that is open in a live run of the same project gets that run's page path (`run/<n>/`), never the
  round's path. The server turns the Markdown into a tree of plain data (`markdown_blocks`), with patterns that stay
  linear on a hostile line (a test times hostile lines in a full-size file, and another bounds what one todo file
  adds to the page data at 28 times `MAX_TODO`). The
  page builds it with DOM methods: HTML stays text, only `http(s)` links become links
  (`rel="noopener noreferrer"`), and a code block's Copy button copies its text exactly. A code block or inline
  code span, never one inside a link, whose command is `rm`, `rmdir`, `trash`, `del` or `Remove-Item` with a path that
  is not absolute gets a warning line, only a hint (a word starting with `~`, `$`, `%`, `/`, `\` or a drive letter
  counts as absolute; no test pins the `~`, `\` and drive-letter cases). The inbox never runs a
  command. It reads `sessions/` files no older than `SESSIONS_MAX_AGE` and shows "working" only when the
  project's session said so at or after the answer. Tests:
  `test_inbox.py::TodoReader+TodoPathKey+InboxTodoKey+MarkdownTree+Adversarial+InboxChains+InboxPage`,
  `test_contract_http.py::InboxTodoPath`, `e2e_browser.py::run_inbox+run_commands`.
- **A message on a todo item is a request file, never a todo file write.** `POST /<page>/request` takes exactly
  `{project, ref, text}` as strings: `text` one line of 1 to `MAX_REQUEST_TEXT` characters after trimming (no
  control, line-separator or lone surrogate character), `project` a project in `projects/`, `ref` the ref of an
  item open in its todo file now, a chain's step too (409 otherwise). An item's `ref` is its first line as written, after the waiting
  marker, trimmed and cut to `MAX_REF` characters: it survives edits to other lines and to the item's body, not to
  that line (the page then no longer shows the request on the item; the agent still has the text), and two open
  items with the same first line share their requests. The same route takes exactly `{kind: "later", project, ref}`
  for Later on a waiting row: `ref` must be an open item marked waiting now (409 otherwise), and the text is the
  server's own `LATER_TEXT` (park the item: take its marker off, keep it open). Any other shape gets 400, a
  `kind` of `vuln` or `vulns` too. The route takes no `kind:
  "answer"` (400): the inbox alone writes one, once every round of an orphan group is done (by Done, `accept`, or
  an answers file another program wrote that it takes in), one per group; and at a look that lets go of a group
  that has every round done and handed over none yet, when the newest (by `started`) gone `runs/` entry listing
  exactly the rounds of the run it came from stopped (a dead pid without `ended`, or `ended` with `exit` 2 or 130, never 1, 0, another value
  or none) and no entry on them `ended` with `exit` 0 at or after that entry's `started`. `ref` `<topic folder> / <round>, <round>` (cut to `MAX_REF`),
  the text the server's own `ANSWER_TEXT` (tell the user first; no answer, path, link or token), the file
  ASCII-escaped. It writes it after the round's Markdown copy and before its answers JSON, so a request that cannot
  be written fails the save (500, `failed`). A live run's Done writes none (its run hands over). A Done save to a
  group that the look lets go gets 404 (`gone` for `accept`), writing nothing. The inbox
  writes `requests/<project>/<id>.json` (`schema, id, kind, ref, text, at`; `id` 16
  hex digits, `kind` `todo`, `later` or `answer`), atomically, 0600 in 0700 folders. A reader also takes
  `vuln`, the kind 0.3.0 and 0.4.0 wrote for a vulnerability finding handed over (the inbox writes none and shows
  none), and skips a file of a kind it does not know (so a session on an older plugin drops an `answer` request).
  The list page shows each item's recent requests (text, time, done) and never an id or a path. The agent marks one
  handled with `signoff inbox done <id>`, which writes an empty `<id>.done` beside it; nothing else writes there.
  Tests: `test_inbox.py::InboxRequests+InboxChains+InboxOrphan`, `test_hooks.py::HandOver+InboxRequests+InboxDone`,
  `test_contract_http.py::InboxRequests`.
- **A request reaches the model as one line.** `signoff inbox requests` and the SessionStart hook build it with
  `request_line()`, and the mod sends it as the command printed it: a fixed frame, the ref and the text as JSON strings (cut to `MAX_REF` and `MAX_REQUEST_TEXT`,
  every control, format and line-separator character a space), and the id. Neither string can end its quotes,
  start a line or change the id. Never a path, a token or another project's request.
- **The mod hands each request to its session once.** It runs in every interactive session (see the mod
  rule), so a request costs no process until there is one to hand over: at each look it reads the time of
  `requests/<project>/` in the home through `$.fs` and lists the folder only when that time changed, when its
  last listing was less than 2 seconds after that time, for a retry, while a cut batch waits, or at a turn's resend. A request is
  new when its `<id>.json` (16 hex digits, a regular file, not a link) has a time at or after the session's mark
  (`SINCE_MARGIN`, 10 s before its first live look), has no `<id>.done` beside it, and is not among the ids it
  handed over (past 1000 the oldest is dropped, which can bring a duplicate, never a loss). Only with a new request
  it runs `signoff inbox requests <folder> <project> <id>…` (the session root the project was found for) with at
  most `MAX_HANDOVER` ids, one at a time, and reads only its stdout, as one JSON line
  `{requests: [{id, line}], gone: [id]}`. Anything else (a non-zero exit, a cut stdout, another shape, an id it did
  not ask for, or a line that does not start `Signoff inbox: ` or does not end with its id) sends nothing, and it
  tries again after 60 seconds, three times in a row per load. A line with a control, format or line or paragraph
  separator character or a lone surrogate, or over 4096 characters, is marked and not sent. It marks the reply's
  ids handed over first, then sends the lines, one per line, as one `$.prompt.submit` (framed as the plugin's, never
  `asUser`); a submit that did not enter unmarks them and sends them again at the next main turn; one out at a reload
  (`requests.out`) is let go at a turn holding its line, else unmarked at the second. It never works
  around the Stop: no `asUser`, no tighter timer, no other channel. Every live session of the project gets each
  request. Nothing else goes into the prompt: no path, token, link or other project's request; it writes no file. A
  session whose mod does not look (`claude -p`, the SDK, `allowManagedModsOnly`) gets requests only at a later
  session start. Tests: `register.test.tsx` "The
  requests: request(w, k, at) writes requests/<ID>/<R(k)>.json as the inbox does", `register.test.tsx` "a new
  request goes to the session once", `test_hooks.py::InboxRequests`, `test_contract_http.py::InboxRequests`.
- **Only listed files are served.** Pictures and boards by number, each resolved inside the decisions file's
  folder; read into memory at start for a decisions run, read on request (with the same link check) for the
  past-decisions page. No SVG, no directory listing, no path from the request ever touches the disk.
  Attachments (`.md`, `.txt`, `.diff`, `.patch`) follow the same folder rule, are read at start, on both pages, and go inside
  the page data as text; no route serves them. A `.md` one also goes as `blocks`, its `markdown_blocks(text,
  marks=False)` tree (no `wait`), built by `_md_trees`: on a round's page at its first request, on the
  past-decisions page at each build. All the rounds of one page build parse at most `MAX_MD_INPUT` bytes of text
  and make at most `MAX_MD_TREES` bytes of trees (a test pins both pages' count), so a build's time and memory
  follow the two budgets, not the number of rounds. A file past them gets no tree, and its box says so.
  An item's `description_md` (never beside a `description`) goes the same way, as `description_blocks`, its tree made
  first; past the budgets the page shows its text as plain text.
  Every such path is checked as text before it is resolved: no
  control character, and no drive-relative or network path in Windows syntax (`C:foo`, `\\host`, `//host`), on
  every OS. An absolute local path still works for pictures and boards inside the folder, as in 0.1.0; attachments
  take only relative paths. Tests: `test_attachments.py::AttachmentFile+AttachmentOnPage+AttachmentInHistory`,
  `test_contract_http.py::Refusals`, `test_extras.py::BoardRoute`.
- **Boards stay sandboxed.** Boards are served under their own token (`board_token`), which opens nothing else.
  Every board response carries `BOARD_CSP` (`sandbox allow-scripts`, nothing loaded from outside),
  and the page embeds it with `sandbox="allow-scripts"` and never `allow-same-origin`.
- **The past-decisions page is read only.** No POST route answers there (405), nothing is written. `--history`
  serves it on a server of its own; the inbox serves it under a live page token as `history/<project id>/` (a
  project in `projects/`, else 404; every POST under it 405), built anew on each load from `_History`, the listing
  `--history` uses. It keeps only folders strictly inside the project's root (a `.signoff` linked out of it is not
  listed) and reads no round past `HISTORY_DATA_BUDGET` (listed by name, its text not read). One listing is built at a
  time, however many tabs load it (no test). Pictures and boards are
  read on request with the same checks, its boards under that project's own board token. A decisions folder it cannot
  read, or a link loop in its place, gives 404 and one stderr line; a topic it cannot read is left out, with one
  stderr line, on both pages. The page data gets `inbox: true`, `prefs` with `keep`
  false, and `mono`, nothing more than `--history` sends. Tests: `test_contract_http.py::History+InboxPastAndParked`,
  `test_inbox.py::InboxHistory`, `test_extras.py::History`, `test_cli.py::CliHistory`, `e2e_browser.py::run_history`.
- **Agent text is never HTML.** The page uses `textContent` and DOM methods only: no `innerHTML`, no inline
  `style` attribute, no inline event handler. A test greps the assembled page, every part in, for these.
- **The CSP stays strict.** Every executable script and style element carries the nonce (the inert JSON data
  block is the exception). These elements are in `page.html` itself, never in a part (a test checks). Nothing
  loads from outside.
- **Colours are theme tokens.** The page's colours are CSS custom properties, set only in the theme part (in
  `page.html`): one
  nonce'd style element per palette and mode, keyed on `data-palette` and `data-mode` on `<html>`, never an inline
  style or `cssText`. Every block sets the same tokens. The palette ids are a
  closed list that only grows: `catppuccin`, `signoff`, `rose-pine`, `gruvbox`, `tokyo-night`, `dracula`. Each
  palette and mode passes WCAG 2.x contrast for the pairs in `test_theme.py` (text 4.5:1; the focus ring, the
  marks and the orange frame 3:1; text 7:1 under `prefers-contrast: more` and `forced-colors: active`), its upstream
  colours moved within the palette where they miss. A new rule
  that puts a token on a new background adds that pair. Every token is used, and only these are used. Rule text
  outside the theme part sets no token and no hex colour (the product icon in the header and the sidebar aside).
  Boards get only `?theme=light|dark`, never a palette. Tests: `test_theme.py::Theme`, `test_extras.py::BoardRoute`.
- **The theme is the inbox's to keep.** `POST /<page>/prefs` on the inbox takes only the keys of `PREFS` (`theme`,
  `palette`, `density`, `sort`, `after_done`, `reader_width`, `reader_size`), at least one, `theme` and `palette`
  together or neither (a picker sends `density` and `after_done` only when changed there; the sort buttons send
  `{sort}` alone, the reader what changed in it, at its close; a key left out keeps its stored value): `theme` one of `system`, `light`, `dark` (`THEMES`), `palette` one of the palette ids
  (`PALETTES`, kept in step with the page and `theme_tokens.py` by a test), `density` one of `comfortable`,
  `compact` (`DENSITIES`), `sort` one of `oldest`, `newest`, `project` (`SORTS`: the order of Waiting on you), `after_done` one of `close`,
  `stay` (`AFTER_DONE`), `reader_width` one of `wide`, `narrow`, `full` and `reader_size` one of `"14"`, `"15"`, `"17"`,
  `"19"`, `"22"`, `"26"` (strings), else 400. It writes `prefs.json` in the home (`schema`, those keys, `at`), atomically, 0600; no text of the request goes into it. Only the
  list page's route takes it (404 under `run/<n>/`, on a run, on a board token; 405 on the past-decisions page).
  Every page gets `prefs` (those keys and `keep`) in its data, read from the home on each load: `keep`
  is true on the inbox's pages only. A run and the past-decisions page read `prefs.json` when it is there and
  write nothing; a missing or broken file, a value outside its list, or a relative home gives
  each list's first value, the default, value by value (`close`, `wide` and `"17"` for the last three). The page sets `data-palette`, `data-mode` and (for compact)
  `data-density` from it before the rest of its script (the `#light`/`#dark` hash still wins, and with no
  `data-palette` the page is Catppuccin, with no `data-mode` it follows `prefers-color-scheme`).
  Tests: `test_inbox.py::InboxPrefs`, `test_contract_http.py::Inbox`, `e2e_browser.py::main`.
- **The inbox list is one screen** (sidebar, pane, drawer and bottom sheet, keys, Focus, the search). The rows on
  the page change only on a reload, which the page makes itself: the 5-second `state` poll keeps the tab title's
  count and, when it differs from the rows, the page reloads its own URL (never the single-use start link) if that
  loses nothing: no typed text in any row's view, no sheet, drawer, picker, help or Focus, no selected text, the
  focus not in a field, the page not hidden (a covered app window, a background tab: the poll goes on and the bar
  shows; shown again, the page looks at once and that look decides, by the same rules, so a dead token says lost),
  and not within 15 seconds of this page's own load. A failed poll hides the bar's state and
  says in the bar at the top that the inbox is lost (no Reload); a 404 ends the poll, a refused connection keeps it,
  and its first success puts the bar back. The open row, the filter, the search and
  both scrolls come back from `sessionStorage`, once (no test pins these two), as do a visible
  focus and typed messages, by project and `ref` (one with no box: on top of the list). Reload looks at
  `state` first and never drops typed text. A round's `context` is one line, cut
  to `MAX_CONTEXT`, the project's folder and the user's home replaced; Answered rows, `rows`, `state.json` and the
  app never get it. Answered, Parked and Idle rows count nowhere (not in `state.json`, the tab title, the sidebar
  or the Dock badge). A live session that waits on the user is a row in Waiting on you; for a `bg` session it shows
  `claude attach <short id>` (the session id's first 8 characters, sent only when they are lowercase hex). The page
  data gets the short id, never the session id, a message or the prompt. Tests:
  `e2e_browser.py::run_inbox+run_first_screen+run_phone+run_round_age+run_header+run_readonly+run_parked+run_parked_typed+run_inbox_search+run_live+run_connection+run_hidden+run_drafts`,
  `test_inbox.py::InboxPage+InboxLive+InboxRows+InboxParked+InboxPrefs`.
- **A round's page uses the same shell** (`shell()` in the page: sidebar, drawer, key bar, Focus's bar; one copy
  for both pages): the rounds as a vertical WAI-ARIA tablist, each item's margin, the number item, the `settled`
  fold, Focus (a page loaded at 760 px or less opens in it; a `#focus=<round>/<item>` hash opens that item), the
  Summary. An item's commands are the inbox's code blocks (`codeBlock`) with Copy and the relative-delete hint
  whatever their `lang`, and `_command()` refuses the known invisible and blank characters, white space at a text's
  ends and a text over `MAX_COMMAND_TEXT` or `MAX_COMMAND_LINES`. This catches the known tricks, not every one: the
  user reads a command before running it. A `.md` attachment shows rendered or as lines; line notes are made in
  Lines only, and the choice is kept in page memory (`attState`), never in `prefs.json`; Zoom opens it in a reader
  dialog, as it was last left, which saves no answer. After Done the page counts down 3 seconds with a Cancel, then
  closes itself (`window.close()`; a browser that refuses: a sentence) or, under the inbox, goes back to the list,
  never `window.close()` there (the app's webview); not with `after_done` `stay`, an open dialog, selected text or an orphan round.
  A box's numbers are one Tab stop (roving `tabIndex`, kept as a line, never an element): the first enabled number from
  that line on, else the table itself (every number off: the 50-note cap, a Done), which is out of the Tab order
  only while a number holds the stop. Up, Down, Page Up, Page Down, Home and End (not with Ctrl, Alt or Cmd) move
  between the enabled numbers; j, k, f, the digits and `?` wait there. A round's `context` is its
  panel's first line (as text). A failed save shows in the banner too; under the inbox a 404 or no answer says
  the inbox was lost. The page data gets `mono` (`mono`, `color`: the inbox's monogram for the project's
  name) on a run and the past-decisions page, never more. Every label a round's page uses has English and Hungarian
  (a test reads the page for each `L.name`; a key built at run time, such as `L['st_' + s]`, it does not see). Tests:
  `e2e_browser.py::run_first_screen+run_single+run_open_rounds+run_blocking+run_phone+run_number+run_settled+run_settled_views+run_commands+run_commands_elsewhere+run_markdown+run_reader+run_attachment+run_line_notes+run_line_stops+run_focus_link+run_round_age+run_header+run_connection+run_save_states+run_done_warns+run_links+run_touch_marks+run_leave`,
  `test_schema.py::NumberItem+NumberAnswers`, `test_rounds.py::Page`.
- **Nothing is deleted.** Signoff writes the answers file and its Markdown copy (both atomically) and, only
  when absent, a `.gitignore`. `signoff plan` writes `plan-NN.md`, `round-NN.json` and, for a
  round it replaces or the inbox did not take in, `round-NN.outcome.json` in its topic folder
  (`<YYYY-MM-DD>-plan-<session>`), each created exclusively, never over a file or through a link, and its run writes the
  `.gitignore` there as a run does. Once an inbox has run, it also writes an empty `<round file>.lock` (such as
  `round-01.json.lock`) beside each open round and `runs/<run>.json` in the Signoff home (see the next rule),
  and its hooks write `projects/<id>.json`, `sessions/<session>.json` and `waiting.flag` there (see the hooks
  rule). With the macOS app installed, a new session's SessionStart keeps `launcher` in the home, a link it replaces by a rename
  of a new one (see the hooks rule). The inbox
  writes, in the home, `inbox.lock` (empty; its time touched at each look), `inbox.json` (`schema, server_id, port, control, version`: the
  version of the plugin that started it, `null` when its manifest gave none; on Windows also `python`, see the mod
  rule; 0600, no token),
  `state.json` (see the state rule), `inbox.sock`, `requests/<project>/<id>.json` (see the request rule),
  `prefs.json` (see the theme rule), `parked.json` (see the parking rule; an entry goes only at a Park or a Back, Back adds its
  time, and a round's own files are never touched by it), and
  `logs/inbox.log` when `signoff inbox open` or the app starts it (the app makes the home and `logs/` for it,
  0700, when absent); `signoff inbox done` writes `<id>.done`. The one thing Signoff removes is a
  dead `inbox.sock`: only when it is a socket in the inbox's own home (on Windows its reparse tag
  `IO_REPARSE_TAG_AF_UNIX`, the connect refused with 10061), the starting inbox holds `inbox.lock`, and
  a connect to it is refused. Anything else at that path stops the inbox with an error. A test checks both.
  Tests: `test_oslayer.py::Socket`.
- **One writer per round, once an inbox has run.** The switch is `inbox.lock` in the Signoff home
  (`inbox_home()`; `SIGNOFF_INBOX_HOME` is for tests), which only the inbox creates; a relative home counts as
  off for runs and hooks, and `signoff inbox home` exits 1 for one. Without it a run is the plain
  run, with no new file. A first start, also the mod's own for a plan review (see the mod rule), creates it: from
  then on the hooks write and the round locks are on, as after any inbox. With it, a page run holds an exclusive
  lock on `<round file>.lock` for each open round until it ends, and exits 1 when another process holds one,
  unless a second look finds the inbox alive: it is then a waiter (a file system that cannot lock: a stderr line,
  no lock; a lock that is no regular file or cannot be opened: exit 1; on Windows every error but a busy lock is
  that exit 1, and a lock file that links to a regular file is followed, a same-user limit in `docs/limits.md`).
  While the inbox holds `inbox.lock`, a run is a waiter: no port, no browser, no idle timeout, no lock; it looks
  at its answers files once a second and exits as a run does. It reads its pictures and boards at start, as a
  page run does, so a bad one of an open round is a load error (exit 1). It also checks once that the inbox took its rounds in: when
  every open round's lock is free or absent and the inbox is still alive (one an older Signoff started refuses a
  round with a key it does not know), it prints one stderr line saying to restart the inbox
  and run the command again, and exits 1 with nothing on stdout.
  Every run and waiter writes `runs/<run>.json`
  (`schema, run, project, folder, rounds, mode, pid, started`; `mode` `page`, `waiter` or `plan`; never a token or a
  link) at start and adds
  `ended` when it exits by itself, on Ctrl+C, SIGTERM or SIGHUP, with `exit`, its exit code (1 start link reused
  or rounds not taken in;
  2 timeout; 130 stopped; 0 Done, written only once its answers paths are on stdout), unless an unexpected error
  ended it; an entry without `exit` (that, or an older plugin) counts as handed over. One killed some other way,
  or whose paths could not reach stdout (no reader: `BrokenPipeError`), leaves none, and so does a Done run that
  gets SIGTERM or SIGHUP while it prints its paths (its handlers are back to the defaults by then, so the signal
  kills it: the inbox may then hand over answers the agent got, never lose them). A waiter touches its entry
  every hour, so a long wait stays recent. Readers check `pid` and `started` (on Windows with `OpenProcess` and
  `PROCESS_QUERY_LIMITED_INFORMATION` only, for 0 < pid < 2**32: gone or exited is dead, access denied is dead
  beside an entry's time and alive without one, and a process made more than 2 s after that time is dead;
  `sessions/` give `at`), and skip `.tmp-*` files. Tests: `test_cli.py::CliInbox+WaiterVerdict`,
  `test_contract_http.py::InboxWaiter`, `test_hooks.py::Home+Alive`, `test_cli.py::WindowsLock`.
- **`signoff plan` puts a plan on one fixed round and waits on it beside the inbox.** The mod runs it (AD-29),
  never the agent: `signoff plan --topic <t> --folder <f> [--resume]`, each flag once in any order, each value as
  the next word (a `--topic=…` form is no flag of this command), the plan on stdin; a decisions folder named `plan`
  still runs. `--topic` matches `[0-9]{4}-[0-9]{2}-[0-9]{2}-plan-[A-Za-z0-9-]{1,8}` in full; `--folder` is absolute or relative
  to `project_root()` of the current folder (none: exit 1). The plan: at most `MAX_DECISIONS` read, strict UTF-8,
  the white space at its end cut by `PLAN_TRIM` (what JavaScript's `trimEnd()` cuts, so the mod holds the same
  bytes; not Python's `rstrip()`), then 1 byte to `MAX_ATTACHMENT`. All of that, a live inbox (`inbox_on` and
  `inbox_alive`), a topic folder that is no link or file, and no older open round of the topic a live run waits on
  (a recent `runs/` entry with no `ended`, its pid alive, its folder the same folder by `os.path.samefile`: "a plan
  review is still open in another process") come before the first write; any refusal is exit 1, one stderr line,
  nothing written. Then it makes the topic folder as `mkdir -p` does (one it cannot make: exit 1, "cannot write
  in") and opens it with `O_DIRECTORY | O_NOFOLLOW`
  (a link swapped in since the check: exit 1; either exit writes no file, but folders the `mkdir` made can stay
  behind, empty), and through that descriptor (`dir_fd`; on Windows by path, in the folder pinned by a handle that
  shares no delete) creates,
  each `O_EXCL | O_NOFOLLOW`: for every older open round (no outcome file, no answers file that says done)
  `round-NN.outcome.json` `{log: "signoff plan", line: "replaced by round-MM", date}`, then `plan-MM.md` (the cut
  bytes) and `round-MM.json` (`plan_round`: every text a `PLAN_*` constant; one item `plan`, Approve and Ask for
  changes, `blocking`, `comment`, `lines`, the plan attached with `open`, and no `recommended`). MM is the next number after every `round-NN.*` and `plan-NN.*` name there (answers files, Markdown
  copies, outcome files and locks too), so a new round never meets an answers or outcome file left at its number.
  Without `--resume` it always writes a new round, so no approval is ever reused. With it, only the newest round
  is looked at, and reused only when its `round-NN.json` holds the bytes `plan_round` gives for its number and its
  `plan-NN.md` the cut bytes: done, its answers path at once (exit 0); open, waited on; anything else: a new
  round. It waits as a waiter on that one round, never a page run, its `runs/` entry's `mode` `plan`: once
  that run ended or died, its round counts nowhere, parked too, gets no answer request (the mod's wake is its way
  back) and stays until the topic's next plan replaces it. When the inbox does not take the round in, it closes it (`not shown: the inbox is older than this plugin;
  restart it`) and exits 1. On Windows, before its first file operation (`--resume` too), it refuses with exit 1,
  nothing written, a `--folder` that is not drive-absolute, has a name-surrogate reparse point on its path, or whose
  nearest existing folder resolves to `\\`; after the pin it walks the path again and matches the folder's
  `(st_dev, st_ino)`, and after each create it checks that the pin is no reparse point. Two swaps racing the checks,
  and a junction set on the still empty pin (one file lands there before exit 1), are same-user limits (`docs/limits.md`). Tests: `test_cli.py::CliPlan+CliPlanWindows`,
  `test_contract_http.py::Plan`, `test_inbox.py::InboxPlan`, `e2e_browser.py::run_plan`.
- **The hooks cost a session nothing.** They run in every Claude Code session of everyone who installs the
  plugin, so `inbox hook` always exits 0 (exit 2 would block a prompt or a stop), prints nothing (SessionStart and
  UserPromptSubmit stdout goes into the model's context) but the hand-over below, and writes nothing while
  `inbox_on()` is false, nor for
  input it cannot read, a session id that is not a plain id, or a `cwd` outside any project.
  `project_root()` reads markers by `lstat`: any `.git` counts, a `.signoff` only as a folder (no link, no junction).
  Otherwise it writes,
  atomically, 0600 in 0700 folders, `projects/<id>.json` (`schema, id, root, name`; when absent, so an optional `todo` the user set,
  which the hooks never write, stays) and
  `sessions/<session>.json` (`schema, session, project, pid, state, at`; `state` is `idle`, `working` or
  `ended`; `pid` is Claude Code's, from `hook.sh` (`CLAUDE_PID` on Windows, never `SIGNOFF_CLAUDE_PID`), or null; and, only when they hold, `bg: true` when Claude
  Code's environment has `CLAUDE_CODE_SESSION_ATTENDED=0`, or a `CLAUDE_JOB_DIR` when
  `CLAUDE_CODE_SESSION_ATTENDED` is unset or empty, and `waiting: "permission"` with
  `waiting_at` while the session waits on the user). Never the prompt, the transcript path, a message, a tool's
  input or output, or a token. A compaction (SessionStart `source: compact`) leaves the state alone. The project id is `project_id()`,
  the same as in `runs/`. Readers skip `.tmp-*` files (a hook stopped at its timeout can leave one).
  A wait: a Notification of type `permission_prompt` (any other type writes nothing) adds `waiting` and
  `waiting_at`, keeping `state` and `at`; the next prompt, Stop, StopFailure, SessionEnd or tool result writes the file without
  them. A tool result keeps `state` and `at`, and writes nothing when there is no wait. After a deny
  nothing comes, so the wait stays until the next prompt. `waiting.flag` in
  the home (0600) holds one byte while some session may wait (a recent file with `waiting`, not `ended`, its pid
  alive or null) and is empty otherwise; it is replaced atomically, never removed, and never empty under a wait.
  With the inbox off (no `inbox.lock` in either default home), `hook.sh` starts no Python and no other process but
  the launcher link's `uname`. The live gate, for the default homes only (not with `SIGNOFF_INBOX_HOME`): `hook.sh` runs `inbox hook` at
  SessionStart while `inbox.lock` is there, at a tool result only while `waiting.flag` has a byte and the lock was
  touched within a minute, and at the other events only while it was touched within a minute. `inbox hook` itself has
  no such gate. Known limits of the hooks are in `docs/limits.md`.
  The hand-over: at SessionStart (not a compaction), with the inbox on and no other live session of the project (a
  `sessions/` file no older than `SESSIONS_MAX_AGE`, not `ended`, its `pid` alive and not this Claude Code's), the
  hook prints the project's pending requests (no `<id>.done`, written within `RUNS_MAX_AGE`), the newest `MAX_HANDOVER`, printed
  oldest first: one head line (`HANDOVER_HEAD`: tell
  the user first, act once the user says so; a model takes hook output for someone else's words), at most
  `MAX_HANDOVER` request lines and `MAX_HANDOVER_TEXT` characters of them, then one line with how many older wait.
  Nothing else: no path, no token, no other
  project's request.
  The launcher link: at a new session's SessionStart, on macOS with `/Applications/Signoff.app` or
  `~/Applications/Signoff.app` a folder, `hook.sh` makes `<home>/launcher` a link to the plugin's own `bin/signoff`
  (an absolute path). Never when a `.git` sits beside the
  plugin folder (a plugin run from a git checkout keeps no link). The home is made 0700 when absent, and nothing
  is written when it is a link or not the user's own folder; the link is replaced by a rename of a new
  `.tmp-launcher-<pid>`. It prints nothing and does not turn the inbox on
  (`inbox.lock` does).
  Tests: `test_hooks.py::Hook+LiveWaiting+HookFastPath+HookLauncher+HooksFile+HandOver+LauncherLink`.
- **The Markdown copy escapes everything.** Agent and user text go through `md_text`; nothing in it may render
  as Markdown or HTML (GFM: no element, link, strikethrough or character reference), and a control (but tab),
  format or lone surrogate character shows as `U+XXXX`; a `%` after a `%` is escaped (Obsidian's comment). Known
  limits, which no Markdown escape stops: a GFM viewer still links an email address, and GitHub's own extensions
  (`$math$`, `:+1:`, `@user`) still render. Its test pins the output, checked against GitHub's renderer in `gfm`
  mode.
- **The app is a client of the inbox and nothing more.** It binds no Go method to the webview: no Wails service,
  raw message handler or transport of its own. What Wails keeps is its
  `external` message handler, which takes only drag, resize and ready messages, and from the main frame only; its
  `wails://` scheme, behind which sits Wails' runtime (browser, clipboard, dialogs) with no origin check, is shut
  (`nav_darwin.m`), and the inbox's CSP (`connect-src 'self'`, boards `default-src 'none'`) keeps pages from it
  as well. The app runs the plugin's command, never a copy of `signoff.py`: the one fixed at build time, else the
  target of the home's `launcher` link, taken only as an absolute link to a regular, executable file owned by the
  user or root, in the user's own home; that command's `signoff inbox home` must then name the same home. The file
  checks look at the file that is executed, not at the `signoff.py` beside it or the `python3` on PATH it runs (the
  user's own files). It trusts the home only as a folder of
  the user's own, not a link, closed to others; `inbox.json` only with `schema` 1; and a start link only as
  `http://127.0.0.1:<that port>/b/<token>/`. Every window it opens comes from one call site, `newWindow`, and every
  one has the navigation policy, the shut scheme and no link preview (Force Click). The link goes to its webview and nowhere else: no log, file,
  stdout, window title or process argument, and no error message holds it. The webview stays
  on the inbox's origin. Only the inbox page itself (not a board) opens anything outside: an http(s) link for a
  new window, clicked, goes to the default browser; a `127.0.0.1` URL never does (it may hold a page token), and
  anything else loads nothing. A link of the inbox's own for a new window opens in a window of the app. The badge
  and the count beside the menu bar item (the number and nothing else) come from `state.json`'s count only, read
  only while an inbox holds `inbox.lock`. A rise of that count, less what `backs` rose by
  since the app's last trusted read (the user's own Backs), triggers a notification. Its text is the number and nothing else: no link, token
  or path in its title, body or identifier (`waiting`), and no user info (no `Data`). It has no actions, and the
  app registers no category. Any response to a banner, also one to a banner a 0.3.0 or 0.4.0 app left in
  Notification Center, only opens the window (a hidden one gets a fresh start link): the app
  never asks the inbox for `offer` or `accept`. Coming up (its start, and a reopen) only shows the window: it asks
  the inbox for `open` and nothing else, never `app_open`. The app never sends a choice. Quitting the app leaves
  the inbox running. Tests: `nobind_test.go::TestNoGoMethodReachesTheWebview`,
  `nav_test.go::TestDecideKeepsTheWebviewOnTheInbox`, `tray_test.go::TestOneWebviewWindow+TestCountLabelIsTheNumberOnly`,
  `notify_test.go::TestRespondOnlyOpensTheWindow+TestNoNotificationCarriesData`,
  `inbox_test.go::TestTheAppSendsOnlyOpen+TestResolveLauncher+TestCheckLink+TestRiseLeavesOutTheUsersOwnBacks`,
  `real_inbox_test.go::TestRealInbox`.
- **stdout is answers paths and nothing else**, one per line, in tab order. Agents parse it. Messages go to
  stderr. The exceptions: `signoff inbox home` prints the Signoff home (`inbox_home()`, never creating it),
  `signoff inbox hook` prints nothing but the SessionStart hand-over, `signoff inbox requests <folder> <project> <id>…` prints one JSON line, its
  reply, for the mod, and `signoff inbox rows <folder>` prints one JSON line, the `rows` reply (for a folder outside any
  project `{"rounds": [], "more": 0}`), for the mod. `signoff inbox serve|open|stop|done`
  print nothing on stdout; `open --no-open` prints its start
  link on stderr, as a run does, and so does `open` when no browser opened (`webbrowser.open` False; a run then
  says `no browser opened` under its link). In an SSH session (`SSH_CONNECTION` or `SSH_TTY` set and not empty)
  with no `BROWSER` set (VS Code's Remote-SSH terminal sets one that opens the link on the user's computer),
  a run, `--history` and `inbox open` try no browser (`ssh_without_browser()`) and print the link on stderr with
  the `no browser opened` line the skills key on. Nothing else changes there; the mod's panel rows never read `inbox open`'s stderr, so over SSH a row opens
  nothing visible (a known limit, as on any machine without a browser). A browser a run or `open` starts gets `/dev/null` for each of
  stdout and stderr that is not a terminal (`_open_browser`), so it writes nothing there and holds no caller's
  pipe open (on Linux the stdlib starts `xdg-open` or `gio` with them). `signoff plan` is no exception: its one
  answers path, or nothing.
- **Exit codes are a contract:** 0 Done, 1 invalid input (a usage error, a bad `--port` or `SIGNOFF_PORT` (one
  line, checked after argparse, without the usage), a port in use (one line that names the port, before any
  `runs/` entry or round lock: something answered a connection to `127.0.0.1:<port>`, or the bind failed; best
  effort, see the security rules), every round already done, a decisions folder it cannot write in (best effort:
  not on Windows), a round file linked from another folder, a round locked by another run or whose lock (a waiter's too) is no regular file or cannot be opened or, on Windows, locked, the start link used twice, a waiter whose rounds the running inbox did not take in (see
  the one writer rule), or a Python older than 3.9: one stderr line, from the first
  lines of `main()`; `inbox hook` then exits 0 silently; for that, every file must keep compiling on 3.7, which a
  test checks, and the top of `signoff.py`, `common.py` and `hooks.py`, which load before the check, must run
  there), 2 idle timeout (never for a waiter), 130 Ctrl+C, SIGTERM or SIGHUP (a run and a waiter, on macOS and Linux: they stop as on Ctrl+C; a signal ignored at start
  stays ignored; on Windows a stopped process gets no signal it can catch; `--history` and the `inbox` commands
  keep the default for both). `signoff inbox home` exits 0, or 1 for a relative home; `signoff inbox hook` always
  exits 0. `signoff inbox
  serve` exits 0 when stopped, 1 when it cannot start (another inbox, a home that fails its check, a bad `SIGNOFF_PORT` or a
  port in use, each one line), 130 on Ctrl+C; `open`
  and `stop` exit 0, or 1 when no inbox answers (`open` also for a bad `SIGNOFF_PORT` when it would start one, and at once,
  not after its 15 s, when the inbox it started has ended and none other holds `inbox.lock`, as on a taken port); `open` with a target also exits 1 for a malformed target, and
  `open --app` (with a target or none) exits 1 as a usage error. `stop` exits 0 once the inbox let go of
  `inbox.lock` (it waits up to 5 s, then says so on stderr); `open` starts a new inbox when the one it asked stopped
  meanwhile. `signoff inbox done <id>` exits 0 (also when marked before), or
  1 when there is no such request. `signoff inbox rows <folder>` exits 0 with its line (outside any project
  without asking an inbox, which need not run), or 1 with nothing on
  stdout for a relative folder or home, when no inbox answers, or when the inbox answers without `rounds`.
  `signoff inbox monitor` is no command any more: a usage error, exit 1. `signoff inbox requests
  <folder> <project> <id>…` exits 0 with its line (no requests folder: every id gone), or 1 with nothing on stdout
  for a relative folder or home, a folder whose project (`project_id(project_root(folder))`) is not that one, a
  project or id that is not 16 hex digits, no id, more than `MAX_HANDOVER`, or one given twice. `signoff elsewhere
  <round file> <item id> [<note>]` is no command: a run of a folder named `elsewhere` with arguments it does not
  take, a usage error, exit 1, nothing written. `signoff plan` exits as a waiter does (0 Done, 130 Ctrl+C, SIGTERM or SIGHUP; also 0 at once for a
  `--resume` whose round is done), and 1 for bad input (a usage error, stdin not UTF-8, empty or over
  `MAX_ATTACHMENT` once cut, a `--topic` off its pattern, a relative `--folder` outside any project, a topic folder
  that is a link or a file, a `--folder` not on this computer, or with a link or junction on its path (Windows)),
  when no inbox is live, or when a live run waits on an older open round of the topic,
  each with one stderr line and nothing written; 1 when the topic folder cannot be made (a read-only decisions
  folder, say) or opened as a folder of its own (a link swapped in, say), with no file written, though an empty
  folder the `mkdir` made can stay behind; 1 when a file it creates is already there (another writer since its
  look), leaving the older rounds' outcome files and, when the round file was the one there, `plan-MM.md`; and 1
  when the inbox does not take its round in, which it then closes with an outcome file.
- **Done waits for acceptance.** With several rounds open, a Done save is refused (409) until every other open
  round is accepted; Done accepts its own round, so a single round stays one click.
- **No stale writes.** Every save from the page carries `rev`, the round's save count it last saw; an older one
  gets 409 and the page asks for a reload. The server also refuses (409) to write over an answers file that changed
  on disk since it last read or wrote it (the hash of the bytes it wrote, never a read-back), for example from a
  second run on the same folder; loading the page, and the run's own look about once a second, take such a file in,
  so a reload lets saving go on, and a file that says done closes the round. A file that fails `check_answers` (or
  says done for another version of the round) is not taken in: one message on stderr, and saves stay refused.
  Within a run this is exact; across runs the round lock keeps a second writer out once an inbox has run, and
  before that it is best effort. A round closed by Done shows read
  only on reload, even while the run goes on.
- **Done is final.** Once a round's save with `done: true` is stored, later saves to it get 409, and a later
  run shows it read only, a picture, board or attachment of it gone or unreadable since as missing (a picture or
  board not found, an attachment with its reason), never a load error. The run ends when every round that was open is done, by Done on the page or by an
  answers file another program wrote with `done: true`.
- **The file formats only grow.** Add optional keys; never rename or remove one. A new key goes into `schema.json`
  (its constraint or its `description`) and the table in `docs/decisions-file.md` in one change. It goes into
  the skill only when an agent must know when to use it: into `plugin/skills/signoff/SKILL.md` when most rounds
  use it, else into `fields.md`, never both. The exact limits stay in the schema. A new key of the answers file
  goes into `plugin/skills/signoff/answers.md` and `docs/` in the same change, and into SKILL.md's "3. Read the
  answers" too when every Done needs it.

## Style

Plain, short sentences in docs and comments. A comment says why, not what. No new dependencies.
