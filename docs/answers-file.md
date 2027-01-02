# The answers file

Beside each round, `round-NN.answers.json`, from the first change on the page:

```json
{
  "version": 1,
  "done": true,
  "saved": "2026-01-01T12:34:58Z",
  "accepted": true,
  "accepted_at": "2026-01-01T12:34:40Z",
  "changed_after_accept": false,
  "decisions": {"file": "round-01.json", "sha256": "9f2c…"},
  "answers": {
    "settings-layout": {"choice": "one", "comment": "not now", "source": "user",
                        "marks": [{"image": 0, "box": [49.4, 9, 6.6, 6], "comment": "Drop this button."}]},
    "filters": {"choice": ["date", "_other"], "other": "Colour", "comment": "", "source": "user"},
    "sidebar": {"choice": "_skip", "comment": "", "source": "user"},
    "theme": {"choice": "system", "comment": "", "source": "recommended"}
  },
  "free_text": ""
}
```

- `choice` is an option id or `null` for `one`, a list for `many`, and a JSON number for `number` (such as
  `12.5`, and `0` is a value too). It is `null` for `number` when nothing was saved. Where it differs from `recommended`, you
  overruled the agent. `_other` means you picked Other and wrote `other`; `_skip` means you skipped the item.
  Neither can clash with an option id, which starts with a letter or digit. An answers file holding a number
  needs Signoff 0.5.0 or newer to be read.
- `source`: `recommended` (the preselected recommendation, never touched), `accept_all` (set by **Accept all
  recommendations**), `user`, `notification` (the recommendation, accepted with Done from the macOS app's
  notification). Signoff 0.3.0 and 0.4.0 wrote `notification`, and later versions still read it. Signoff also reads
  `elsewhere`, which a development build of 0.5.0 wrote. The page shows such an item as any answer with no
  choice and its comment, and the Markdown copy names its source `unknown`.
- `marks`: your rectangles, `image` being the picture's position in the item's `images` (from 0) and `box` in
  percent like `boxes`.
- `lines`: your notes on lines of the item's attachments (an item with `lines: true`), at most 50, each
  `{att, line, quote, comment}`, and `instead` when you suggested other text for the line. `att` is the attachment's position in the item's `attachments` (from 0). `line` is
  the line's number in the file, from 1 to 262,144. The text is split at each line feed, a carriage return at a
  line's end is dropped, and there is no line after a final line feed. `quote` is that line's first 300 characters
  as the page showed it. `comment` is your note (up to 20,000 characters, empty only
  beside an `instead`). `instead` is the text you would put in the line's place (1 to 2,000 characters, line breaks
  allowed; for a diff, without the sign; needs Signoff 0.7.0 or newer). Signoff never changes the file. A save checks a new or changed note
  against the file as Signoff read it at start. A note saved before is kept as it is, so a `quote` that no longer
  matches the file's line means the file changed since. This needs Signoff 0.5.0 or newer. An older one refuses an
  answers file with `lines`: it cannot resume it, and the past-decisions page shows the round as broken.
- `private`: `true` when you marked the item Private. Its comment, Other text, mark comments, line note
  comments and `instead` texts stay in this file; the Markdown copy shows `(private)` in their place (`(privát)` in a Hungarian
  round).
- `accepted`, `accepted_at`: you accepted this round, and when; Done counts as accepting a single round.
  `changed_after_accept` is `true` while the round was changed after an earlier acceptance and not accepted
  again. The agent sees nothing of this until Done.
- `decisions` names the round file the answers belong to and its SHA-256 when they were saved.

Every save from the page also writes `round-NN.answers.md`, the same answers as Markdown
for people, all text escaped. An answers file another program wrote has no fresh copy. The copy is written before
the JSON. A GFM viewer shows each text as written: none
of the GFM spec's formatting, HTML, character references (`&amp;`) or links from a bare URL. One exception: it
still links an email address. No Markdown escape stops that, nor GitHub's own extensions (`$math$`, `:+1:`
emoji, `@user` mentions). A control character (but tab), a format character (a bidi override, a zero-width mark,
also the joiner inside an emoji sequence and a soft hyphen) and a lone surrogate show as their code, such as
`U+202E`, so nothing reverses or hides the rest of a line. Of viewers' own extras, only Obsidian's `%%` comment
is handled (checked in Obsidian 1.15.1): a `%` after a `%` is escaped. The others were not checked. Its
labels follow the round's `lang` (`en` or `hu`; anything else gets English), and an empty comment leaves no
line. An item's commands get a line each, for reading, not for pasting: the copy drops their indentation and
blank lines. Each line note gets a line too: the attachment's name, the line's number, its quote and the comment,
with the text to put instead on a line under it.
Agents read the JSON.

**Done is final:** a round whose answers say `done: true` is shown read only from then on and never written
again. If its round file has changed since (the SHA-256 no longer matches), Signoff refuses to start (exit code
1). An existing answers file that is not finished is resumed, so running the same command again after a timeout
or a closed terminal loses nothing.

## Keeping answers out of git

Comments can hold things that should not be committed. When a topic folder has no `.gitignore`, Signoff
writes one with `*.answers.json`, `*.answers.md` and `*.json.lock`; it never changes an existing one. On macOS
and Linux the answers files are readable by your user only. The decision files and pictures are not covered: in a shared
repository the skill has the agent check with `git check-ignore` and tell you when the folder would be
committed. The skill also tells the agent to move durable decisions into the project's own decision log, in its
own words, rather than committing raw answers.

A private answer is no safer on disk: its text is in the answers file in plain text, because the agent needs
it. What Private changes is what the agent is told: the skill forbids it to put that text into a commit, its
memory, a cloud service or a decision log, and the Markdown copy leaves it out.
