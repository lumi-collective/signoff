# Customize it with Claude

Signoff is three things that matter: the code in `plugin/signoff/*.py`, the page (`plugin/signoff/page.html` and the
parts it names, beside it) and the skill. Fork it, then:

```
git clone https://github.com/<you>/signoff && cd signoff
claude --plugin-dir plugin
```

The session loads your copy. `AGENTS.md` lists the rules the code keeps. A prompt to start from:

> Read AGENTS.md. Add an optional `deadline` text to the decisions file, shown in the page header. Add it to
> schema.json and the table in docs/decisions-file.md, write the failing tests first, then run them on Python 3.9.

# Development and tests

```
claude plugin validate plugin
claude plugin validate .claude-plugin/marketplace.json
python3 -I -B -m unittest discover -s tests
```

`plugin/` is the plugin: what an install gets. The tests, examples, media and the macOS app stay outside it.
The app has Go tests of its own (macOS):

```
cd app && go vet ./... && go test -count=1 ./...
```

The tests use the standard library only. They start real servers on `127.0.0.1` and run the command line as
real processes. CI runs them on Linux, macOS and Windows with Python 3.9 and 3.13, and
validates the plugin on Claude Code's stable and latest channels.

`tests/e2e_browser.py` is a separate check that needs Chrome (set `CHROME` to its path if it is not found); the
unit-test discovery does not pick it up. It opens the start link in headless Chrome over the DevTools protocol, drives
the page with real mouse clicks, and checks the exit code, stdout and the answers files. The cases: every round
in `examples/` (its items, options, recommendations and answers, light and dark); a phone opening in Focus; one
round (the comment quoted above Done, the filter, Private, one-click Done); the project name in the header and the
tab title; the `--history` search; the table view; an attachment; and two rounds (the sidebar, the margin
recommendation, Focus, a non-recommended pick, both accepted, the Summary's filter and sign-off sheet, Done, exit 0,
exactly the two answers paths on stdout). CI runs it on Linux and Windows.
That proves the server and the page together in headless Chrome on those systems. It does not prove a real Claude
Code session, and it does not run on macOS in CI.

```
python3 -I -B tests/e2e_browser.py
```

Everything in `media/` is synthetic. The screenshots come from `examples/demo/` and `examples/history/` in
headless Chrome, en-US, UTC. They and the two demos are made from the repository root:

```
python3 media/demo/screenshots.py      # media/*.png: the page, the Summary, marks, a board, the past decisions
python3 media/demo/record_page.py      # media/demo-page.gif: the real page, driven over the DevTools protocol
vhs media/demo-agent.tape              # media/demo-agent.gif: needs vhs; media/demo/setup.sh builds its folder
```

# Where it was tried

The README's table says where Signoff works. This page says what was tried, and when.

- **Windows.** Tried in a real Claude Code session. The page opened in Chrome and the answer reached the session.
  The test suite and the browser check also run in CI.
- **Linux.** The test suite runs in CI, with Python 3.9 and 3.13. A browser check runs there too: the server and
  the page in headless Chrome, with real mouse clicks, from the start link to Done (see
  [Development and tests](#development-and-tests)). Not tried in a real Claude Code session yet.
- **Desktop app and VS Code extension.** The mod was tried on macOS on 2026-11-15, in the desktop app's Code tab
  and the VS Code extension's own panel. The line above the prompt, the panel beside the chat, the notice and the
  status line all showed, and the mod ran Signoff's command (`signoff inbox home`). A round run from there was
  not tried yet.
- **Plan review in the terminal.** Tried by hand on macOS. On 2026-11-22, on Claude Code 2.1.323, the plan was held
  back and put on a round, the answer woke the agent, and Ask for changes worked. An Esc during the review,
  `/clear`, and quitting with a review open were tried too. On 2026-11-23, on 2.1.323 and 2.1.330, an approved
  plan went through with no second dialog. It went back to the mode from before plan mode: default and auto on
  both, accept edits on 2.1.323. A script wrote those approvals, not the page.
- **Plan review in the desktop app and VS Code.** Tried by hand on macOS on 2026-11-24. In the desktop app's Code
  tab (Claude Code 2.1.330) and in the VS Code extension's panel (2.1.331), one approval went through with no
  dialog. It was written to the answers file. The mode from before plan mode came back: Auto in the app, Manual
  in VS Code. Ask for changes was not tried there.
- **Chrome.** Tested headless, driven over the DevTools protocol.
- **Firefox and Safari.** Tested on macOS on 2026-11-14: the inbox page, a synthetic round, and the answers file
  written with `done: true`. Not tried on other systems.
