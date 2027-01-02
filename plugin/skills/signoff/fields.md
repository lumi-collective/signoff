# More fields for a round

Each key's exact limits are in [schema.json](../../signoff/schema.json). This file says when to use a key.

- `boxes`: `[x, y, w, h]` in percent of the image (0 to 100), measured from the top left. Each box is drawn
  in orange and the rest of the image is dimmed. Several boxes per image are fine. From pixels:
  x = left ÷ image width × 100, y = top ÷ image height × 100, w = box width ÷ image width × 100,
  h = box height ÷ image height × 100.
- **A picture or a board.** Use a picture (`src`, a PNG) for a screen as it is or as it will look. Use a board
  (`{"html": "boards/x.html", "caption": "…"}` in `images`) when the user should try it: resize it, switch light
  and dark, click a toggle. A board is one self-contained HTML file inside the folder: inline CSS and JS, images
  as `data:` URLs (it runs sandboxed and cannot load anything). Put nothing secret in it: a
  script in a board could still send data out over WebRTC. The page passes the
  theme as `?theme=light` or `?theme=dark`; read it with
  `new URLSearchParams(location.search).get("theme")`. The user can view it 1280, 768 or 390 pixels wide, so
  make it responsive. Boards take no `boxes`; highlight inside the HTML.
- `description_md` in place of `description` (never both) when the text needs a list, a link with a name or a code
  block: Markdown, rendered. Keep it short; HTML shows as typed. It needs Signoff 0.7.0 or newer.
- `marks: true` lets the user draw rectangles on the item's pictures, each with a comment. Turn it on when
  "point at what you mean" is a likely answer, for example on a screenshot with several problems.
- `criteria` and `facts` when there is no picture to judge by but the options differ on several criteria
  (effort, risk, the way back, offline use): `"criteria": [{"id": "effort", "label": "Effort"}, …]` on the item,
  and on each option `"facts": {"effort": {"text": "M · 3 days", "tone": "mid"}, …}`. Leave `tone` out when there
  is no better or worse. Keep each text short. For a single criterion, `detail` is enough.
- `attachments` when the detail behind a choice is too long for `description`, such as a cut list or notes:
  `"attachments": [{"src": "notes/cut-list.md", "caption": "Cut list"}]`. The page shows it under the
  options in a box that starts closed; `"open": true` starts it open (for the one file the user
  must read). The whole file goes on the page, and the past-decisions
  view shows it again later, so attach nothing secret. `sensitive` does not hide it: it is your text.
- `"lines": true` on an item with attachments when the user should comment on single lines, such as a change for
  review: attach its unified diff, written into the topic folder by the shell (`git diff > <topic folder>/change.diff`),
  never typed out: that costs tokens, and a retyped diff can differ from the change. The user can note any line of it
  by pressing the line's number on the page. The
  notes come back in the answer's `lines` (see answers.md). `.diff`, `.patch`, `open` and `lines` need Signoff
  0.5.0 or newer.
- `commands` when the user should run something before deciding (a check, a preview):
  `"commands": [{"text": "make docs && open build/index.html", "lang": "bash", "caption": "Build the docs"}]`,
  1 to 10 an item. The page shows each under the description as a wrapped code block with Copy; Signoff never runs
  it. The round fails to load when `text` starts or ends with a space or line break, or holds a known invisible or
  blank character (the schema lists them). The user should read a command before running it, so keep it short. A
  command to run **after Done** goes in a todo item instead, where the inbox shows it with Copy.
- `"select": "number"` when the answer is a number (a budget, a share, a count), not made-up buckets:
  `"range": {"min": 0, "max": 50, "step": 5, "unit": "%"}` and `"recommended": 20`, with no `options`. The page
  shows a slider and a number field. `step` is more than 0 (default 1), with at most 10,000 steps between `min` and
  `max`. `recommended` (a number) is required. `skippable` and `comment` work as on any item; `other`, `marks` and `criteria` do not. The
  answer is a JSON number (see [answers.md](answers.md)). Needs Signoff 0.5.0 or newer; an inbox an older one
  started refuses the round, and the user restarts it (see [answers.md](answers.md)).
- `irreversible` when the decision cannot be undone: one line saying why, such as `"irreversible": "Drops the old
  table"`. Leave it out when it can be undone. Needs Signoff 0.5.0 or newer.
- `settled` when the user decided this in an earlier round: one line saying where and when (`"round-01, 11-14"`),
  never the choice itself (the Markdown copy shows the line even when the answer is private), and `recommended` set
  to that decision (required with it). The item starts folded with that choice and a Change button, and counts as
  decided while it holds that choice. Needs Signoff 0.5.0 or newer.
