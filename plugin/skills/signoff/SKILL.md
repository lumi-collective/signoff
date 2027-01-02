---
name: signoff
description: Put your open decisions on a local web page for the user - mockups, highlight boxes, costs, your recommendation preselected; the answers come back as a file. Use for open decisions and tasks that wait on the user, batched in one round. A go or skip that blocks your next step, a few short text questions, or a remote session, stays AskUserQuestion. The user's own instructions win.
---

# Signoff

## When to use it

- **Signoff:** every other open decision, and every task that waits on the user (a command to run, a click in a
  GUI), goes on one round: collect them, one page per batch. Put a picture on each option where you can.
- **AskUserQuestion:** a gate that blocks your next step (go or skip on a commit, a push, a publish); a remote or
  mobile session where no browser page can open; and a batch of at most 4 short questions, each text only (no
  picture, board, attachment or marks) and not `sensitive`, with 2 to 4 options. A bigger batch, or one with a
  picture, goes whole on the page.
- Nothing at all when the answer is obvious: do the obvious step and say so. Look up each fact that a file, a
  command or the docs can give, instead of asking the user.
- If you went ahead on a choice you would have asked about, because it is cheap to undo, read
  [assume.md](assume.md).
- The user's own instructions win: if they would rather answer in chat, or set another threshold, follow that.
- A task on a round never also gets a todo marker. While the Signoff inbox is on, a task on no round (a command for
  after Done) gets one: the `signoff-inbox` skill says how.

## 1. Write the round

Keep one folder per topic, `<decisions folder>/<YYYY-MM-DD>-<slug>/`, with the start date and a short English
slug. The decisions folder is `${user_config.folder}`; when that is empty or not
a path, it is `.signoff`. It is relative to the project root unless it is an absolute path.

Each round of questions is one file in that folder: `round-01.json`, `round-02.json` and so on. Put every image
in the same folder or below it, shared by all rounds (for example `mockups/`). Use English file names.

How to batch:

- Put independent rounds in one run: one page with the rounds in its sidebar, and one wake at Done. At most 3
  open rounds per run, about 12 items each.
- To act on a round before the others are answered, run each alone in the background:
  `signoff <folder>/round-NN.json`.
- An item or round that needs other answers first goes in a new round, run once those are in (next number).
  While other rounds of the folder are open, run it alone, because a folder run takes them in.
- Never edit a round that is done (its answers file says `done: true`). Ask again in a new round.

```json
{
  "version": 1, "title": "What goes into the settings redesign?", "tab": "Layout", "lang": "en",
  "intro": "My recommendation is preselected on each item.",
  "items": [{
    "id": "settings-layout", "group": "Layout", "title": "Settings in two columns",
    "description": "The settings page is one long column today.", "cost": "About 60 lines of CSS.",
    "images": [{"src": "mockups/settings.png", "caption": "Proposed", "boxes": [[20, 10, 40, 50]]}],
    "select": "one", "recommended": "two",
    "options": [{"id": "two", "label": "Two columns"}, {"id": "one", "label": "Keep one column", "detail": "no work"}]
  }]
}
```

- `id` (item and option): unique and stable, made of letters, digits, `-`, `_` and `.`.
- `select`: `"one"` (radio buttons, at least two options), `"many"` (checkboxes) or `"number"`. Default `"one"`.
- `recommended`: an option id for `"one"`, a list of option ids for `"many"`. It is preselected and labelled
  "Recommended". Always give one when you have a view, and say why in `description` or `cost`.
- **One picture per option** when the options look different: one image per option in `images`, in option
  order, its `caption` the option's `label`. Never one picture for all.
- Images must be PNG, JPEG, WebP or GIF. Render an SVG or an HTML mockup to PNG first.
- `sensitive: true` when the answer can hold personal data (health, money, family, other people, the user's
  own setup). The item starts marked Private. It acts only on a text field.
- `tab` labels the round in the sidebar, and `group` starts a heading. `lang` (`"en"` or `"hu"`) sets the
  page's own labels. `notice` is a banner for what the user must know first.
- `other: true` adds Other with a text field, `skippable: true` adds Skip, and `comment` (on by default) adds a
  comment box. Offer Other when your options may not cover what the user wants, and Skip when not answering
  is a valid answer.
- `context` (when several sessions or projects may ask at once) is one line of at most 120 characters: which
  session asks, and on what. Never put a prompt, a transcript, a secret or a path in it.
- `stakes` (`"low"`, `"medium"` or `"high"`) when the items differ in weight. `blocking: true` on the few items
  your next step waits on.
- If you use any other key, read [fields.md](fields.md) first: `description_md`, `boxes`, boards, `marks`, `criteria`, `facts`,
  `attachments`, `lines`, `commands`, `irreversible`, `settled` and `range`.
- Other text is plain: line breaks are kept; HTML and Markdown show as typed.
- A ticket or issue number never stands alone: give its title or a few words beside it.
- The full format is in `${CLAUDE_PLUGIN_ROOT}/signoff/schema.json`.

## 2. Run it in the background

From the main session, with the Bash tool and `run_in_background: true`:

```
python3 -I "${CLAUDE_PLUGIN_ROOT}/signoff/signoff.py" "<folder>"
```

- Windows: `py -3` for `python3`.
- In a repository other people share, or on a machine with no browser, read [setup.md](setup.md) first.
- Signoff opens the browser itself, with a link that works once. Output says `no browser opened`: give the user
  that link. Over SSH, also the port to forward.
- Only the main session runs it: a subagent's background command dies with it. A subagent may write the round
  files.
- stderr says the inbox is open: no page opens. The questions wait in the user's Signoff inbox, with no idle
  timeout, and you are woken the same way. The `signoff-inbox` skill covers the inbox.
- Then tell the user in a line or two that the page is open and what it asks.
- Do not wait in a loop or poll the answers file: work on what does not depend on the answers, or end your turn.
  Signoff's exit wakes you.

## 3. Read the answers

- If Signoff fails to start or exits with a code other than 0, read [answers.md](answers.md) first. Also when an
  item has `marks` or `lines`.
- Exit code 0 means Done. stdout: one answers file path per line. Read each one, the JSON, not the Markdown copy.
- `answers`: a `choice` per item id. An option id, a list for `"many"`, a number or `null`. `_other`: the user's
  own text is in `other`. `_skip`: the user skipped it.
- A `source` of `recommended` or `accept_all`: the user left your recommendation as it was. After Done it counts
  as accepted.
- A choice that differs from your recommendation: the user overruled you.
- Read every `comment` and the `free_text`.

Then:

- Tell the user in a few lines what is decided, where they overruled you, and what in the comments you need to
  clarify.
- A new fact from a comment: say back that you took it in, and record it as you would a fact told in chat. Not
  from a Private answer: its text stays with you.
- Do the work, or add it to the task list or tracker as `<topic folder> / round-NN / <item id>`.
- Each lasting decision goes to the project's decision log in your own words: decision, context, consequence.
- Do not commit the answers files.
- Last, write `<round>.outcome.json` beside the round:
  `{"log": "<path of the decision log>", "line": "<the line you wrote there>", "date": "YYYY-MM-DD"}`.

## Other cases

- If a waiting round is no longer needed (the user answered in chat, or the work changed direction), read
  [withdraw.md](withdraw.md).
- If the user asks about earlier rounds or what was decided before, read [past.md](past.md).

## Rules

- **Never delete anything**, including old decision folders and answers files. If something should go,
  tell the user and give them the exact command to run.
- **Sensitive data stays local.** Signoff sends nothing out. Do not copy a decisions file, its images or its
  answers into a cloud service, an issue, a pull request or a chat that leaves the machine. Crop secrets and
  personal data out of screenshots of real systems, or use a mockup. Put nothing secret in a board or an
  attachment.
- **Private text stays with you.** Use the text of an answer with `private: true` (its comment, `other` text,
  mark and line notes) to decide and act. It never goes into a commit, your memory, a cloud service, the decision
  log or the outcome `line`. Record only the decision, in your own words. Signoff does not enforce this.
- **Names stay out unless the user says yes.** A person's name or e-mail address goes into a decision log or a
  commit only after the user agrees, whether the item was Private or not.
- Keep the recommendation honest: preselecting it makes it easy to accept, so put the downside in `cost`.
