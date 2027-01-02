# On the page

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../media/page-dark.png">
  <img alt="A Signoff page with the project's name and monogram and when the round was opened in the header, and four rounds in a sidebar, the first accepted and the second open, its three items listed under them; a mockup with the agent's orange box and the user's blue mark, the agent's recommendation and the cost in the margin, and the options under the picture with the two recommended ones and one more ticked" src="../media/page-light.png">
</picture>

- **The project's name** and its two-letter monogram (the same as in the inbox) start the header, and the name
  starts the browser tab's title, so with several projects open you can tell which one is asking. It is the name
  of the nearest folder that has a `.git` (a folder or a file) or a `.signoff` folder (not a link) in it, never the home folder and never a
  path. A decisions folder with neither shows no name. The past-decisions page shows the name of its root folder
  instead. Where the round's title would get less than 260 px, the header's buttons move to a row of their own
  under it.
- **When the round was asked** is on the line under the name: `Opened <date> · 3 days ago`, the full time on
  hover. It is the round file's time, so a new run on the same rounds keeps it, and an agent's edit of the round
  moves it. A `touch`, a copy that does not keep file times (`cp` without `-p`) or a `git checkout` moves it too,
  which only makes a round look younger. An open round 2 days old or more says **Open 2+ days** there and, at the
  top of the round, that its questions can be out of date. Ask the agent if in doubt. A tab left open keeps its age
  text and warning as they were until it is reloaded.
- **The round's context**, when the agent wrote one (`context`: which session asks and what it was working on),
  is the first line of the round, in quieter text (after the outcome on the past-decisions page). On a phone in
  Focus it shows with the first item only.
- **Rounds are in the sidebar**, each with its state in a word: open, accepted, changed, done. A round answered
  with Done in an earlier run is read only. A round that depends on earlier answers comes as a new run on the same
  folder, so the earlier ones stay in view. Under the rounds, the open round's items are listed; a click goes to
  one. The sidebar button hides the sidebar; in a narrow window it opens it as a drawer, with a
  **Close** button at its top.
- **Pictures, boxes, costs.** Each item shows its question, its description and its pictures, with the relevant
  part boxed in orange and the rest dimmed, then the options and the comment. Click a picture to open it full
  size. When the options look different, the agent shows one picture per option, captioned with the option's
  name.
- **The recommendation is preselected** and labelled **Recommended**, and the margin beside the item says what
  the agent recommends (with the option's detail when it recommends one) and the cost under it (in a narrow window it sits between the
  question and the options). Change what you disagree with. **Accept all recommendations** in the header resets
  the open round to the recommendations, comments untouched; clicking it again undoes that, until you change an
  item's options.
- **Focus** (the button in the header, or `f`) shows one item at a time, with Previous and Next; the round's last
  box and its Accept or Done come after the last item. Esc leaves it. A phone opens the page in Focus. There an
  item shows its question, the recommendation, its commands, then its pictures as thumbnails, then the options. So
  the options start on the first screen. The question and the recommendation stay on the first screen. With
  commands or a long context, the options start below. Tap a thumbnail to open it full size. A picture you can mark
  starts small beside its caption, and **Larger** (and back **Smaller**) gives it the full width to draw on. On a
  touch screen a finger scrolls over such a picture; press **Draw on picture** first, and it draws one mark. The
  header keeps the round's title beside the project's mark. The bar at the foot takes two rows: why Done waits,
  then the save state and **Accept this round**. It takes three rows when the save state needs a line of its own,
  as after a reload.
- **Other and Skip** appear where the agent allows them: Other with its own text field, Skip on its own.
- **A number.** Where the answer is a number, the item has a slider and a number field that move together,
  between the agent's lowest and highest value and on its step, with the unit beside them. The recommended
  value is preselected and tagged **Recommended**. The arrow keys move the slider; a value typed between two
  steps goes to the nearest one when you leave the field. Moving either one unticks Skip. The Summary shows the
  value and its unit.
- **Cards or a table.** When the agent compares the options on criteria (effort, risk, the way back), each card
  shows its facts as small chips, and a **Cards / Table** toggle lays the options side by side, a row per
  criterion. Pick in either view: it is the same choice. The view itself is not saved. On a phone the table
  scrolls sideways in its own box, the criteria column staying in place.
- **Attachments.** Where an item lists text files (`.md`, `.txt`, `.diff` or `.patch`) the detail behind a choice shows under the
  options in a box that starts closed (open when the agent marks it `open`), as plain text. HTML in it is never
  rendered.
  - A `.md` file shows rendered from the server's tree, as todo items do in the inbox: headings (under the item's
    own, in three sizes), lists, quotes, tables, links (`http` and `https` only) and code blocks with Copy. Its inline
    code has no Copy button. A **Rendered / Lines** switch above it shows the file as text instead, or as numbered
    lines on an item whose lines take notes: notes are made there only, and a file that has one opens in Lines.
    Rendered says how many notes there are, with a button to Lines. The choice is kept per file while the page is
    open. In Rendered, **Zoom** opens the file at its full length in a reader over the page: three widths (Narrow,
    Wide, Full; on a phone it fills the screen), A− and A+ for six text sizes, closed by Esc, Close or a click
    outside. From three headings up, **Contents** lists them. It opens as you last left it, Wide at 17 px at first:
    the inbox keeps the width and the size for every page, a run's own page only until you reload it. A page renders up to 1 MiB of `.md` text and 3 MiB of trees, all its rounds together; past that a file
    shows as lines only, and the box says so.
  - A `.diff` or `.patch` shows as a unified diff, a row per line: the old line's number, the new line's, the sign
    and the text. Added and removed lines have backgrounds of their own (the palette's green and red, Rose Pine's
    foam and love). The `+` and `-` are always shown, and read out as "added" and "removed". File and hunk headers
    are set apart.
  - A file that is not a unified diff shows as numbered lines, and so does a `.md` or `.txt` on an item whose lines
    take notes (`lines`). A hunk counts only after a `+++` line. A file also shows as numbered lines in these
    cases: it has no such hunk, a hunk has fewer lines than its `@@` counts, a hunk has a stray line inside, or a
    `+`, `-` or space line comes straight after a full hunk or its `\ No newline` line (a line starting with
    `+++ `, `--- ` or `-- ` aside).
  - A line is what the answers file counts as one: the text split at each line feed. A carriage return, vertical
    tab, form feed, next line (U+0085), line or paragraph separator inside a line shows as `↵`, so you can see it.
    A line's number never wraps.
  - The rows are drawn when the box opens (an open box: when its round is shown). The first screen comes at once
    and the rest after it, so even a 256 KiB file leaves the page answering.
  - A round you leave, here or on the past-decisions page, lets go of its rows. Its open boxes draw them again when
    you come back, with every note, including one typed and not yet saved. A box comes back from its top, and a
    note field's undo history is not kept.
- **Line notes.** On an item whose lines take notes (`lines`), each row of its attachments leads with the line's
  number in the file. In a diff it comes before the old and new numbers, which come from the diff's own headers. On
  a phone those two are left out, so the text has room. A line above the attachments says the numbers can be
  pressed. A box's numbers are one Tab stop, the one last focused (else the first that can be pressed). Up, Down,
  Page Up, Page Down, Home and End move between them, skipping those that are off. A box with none to press is a Tab
  stop itself. Press one (Enter or Space) and a field opens under that line, with **Remove**. A second
  press goes back to the field, and Esc in the field goes back to the number. A field left empty saves nothing. An
  item takes up to 50 notes. Past that, the numbers of the other lines are off, and the line above the attachments
  says why. The notes save with the round, each with its line's first 300 characters, and a box that holds one
  starts open. A note can go stale when the file has changed since it was saved: its line is gone, or its first 300
  characters are no longer the same. The note then shows under the box, read only, below "This file changed since.
  Line N said:" and the saved text. It goes back to the agent as it was. Remove drops it, and the line's number
  takes a new note. **Private** covers the notes. The Summary lists each note under its item (file, line and
  comment). The past-decisions search finds their comments and suggested texts. A done round and the past-decisions page show them
  without the numbers to press or the fields.
- **A Plan review round** is the one the plugin writes when Claude leaves plan mode with plan review turned
  on (the plugin starts the inbox first when it does not run) (see [Plan review](running.md#plan-review)). It has one question, marked **Agent waits on this**: the plan is attached
  and open, its lines take notes, and the two options are Approve the plan and Ask for changes, with a comment.
  There is no recommendation, so nothing is preselected. What you write goes back to the agent from the answers
  file; the message that wakes it holds none of your words.
- **Commands.** A command the agent asks you to run before you decide shows under the item's text as a code
  block, as in the inbox: its language, a **Copy** button that copies it exactly, and a hint under one that
  deletes with a relative path, whatever its language. A long line wraps, a command is at most 4000 characters
  and 60 lines, and the known invisible and blank characters are refused. Signoff never runs it: read a command
  before running it.
- **Agent waits on this.** An item the agent's next step waits on carries that badge after its title, and "agent
  waits" under its name in the sidebar, each with a ■ before the words. Answer those first.
- **Stakes and Cannot be undone.** The margin shows how much rides on an item when the agent says so, as a chip
  with a glyph and a word: ▲ **High stakes**, ● **Medium stakes**, ▼ **Low stakes**. An item that cannot be
  undone shows **Cannot be undone** and the agent's reason there. In the sidebar a high one gets "▲ high stakes"
  under its name and one that cannot be undone "! irreversible".
- **Settled earlier.** An item you decided in an earlier round starts folded: its title, **Settled earlier** with
  where and when, the choice it holds, and **Change**, which shows the options (and **Hide options** folds it
  again); the margin, with its stakes, still shows. Opened, it is answered like any other item; folding is a
  view, so a reload starts it folded again, with the choice saved. j, k and Focus visit it as any item; the digit
  keys pick nothing while it is folded. A done round shows the **Settled earlier** line above its answer.
- **Other text for a line.** Under a line note, **Suggest other text** opens a field with the line in it: write over
  it, and the agent gets your text for that line. Emptied, or left as it was, it says nothing: to have a line deleted, say so
  in the comment. A line over 2,000 characters has no such field. Signoff never changes the file.
- **Private** beside a comment (or an item's line notes) marks what you write on that item as private: the agent is asked not to
  repeat it, and the Markdown copy and the Summary hide it. The agent ticks it in advance where an answer may
  hold personal data; you can tick or untick it on any item. It is a request to the agent, not encryption.
- **Everything saves as you go**; the key bar at the bottom shows when it last saved. The box at the end of each
  round takes anything the list did not ask.
- **Accept each round.** With more than one round open, **Accept this round** in the key bar (or Ctrl+Enter,
  Cmd+Enter on a Mac) accepts the open round and moves on to the next round not accepted yet. The header counts
  them, "2/3 accepted". Change anything in an accepted round, a comment included, and the sidebar shows it as
  changed until you accept it again.
- **The Summary** is the sign-off sheet: every answer of every round beside its question, flags where you
  departed from the recommendation, chose Other or Skip, drew marks or wrote a comment, and a link back to each
  item; Done sits under a rule at its end. A comment is quoted in its row, cut to three lines,
  with a **Full text** button for the rest. The filter above the list shows **All**, **With comment** or **Not the
  recommendation**, each with its count, and **Agent waits** when an item is marked so. A Private comment shows as "Private comment, hidden here.", with a
  "private" badge.
- **One round left open.** When only one round is still open, the same list sits above a second **Done** button at
  the end of that round, so you check your answers and finish in one click.
- **Done waits.** Until every open round is accepted, Done says which one is missing and takes you there; the
  server refuses an early Done too (409). Then Done closes every round at once and tells the agent. With a single
  round there is nothing to accept: Done does both.
- **An `http(s)` address** in a round's intro or notice, or in an item's description, cost or irreversible line, is a
  link that opens in a new tab. It always shows the whole address it opens.
- **After Done the page closes itself** in 3 seconds, unless you press Cancel, have text selected or a dialog open; a round opened from the inbox goes
  back to the list. To keep the page open, pick **Keep it open** in Appearance: picked in the inbox it holds for
  every page, on a run's own page only for that page, as no run writes `prefs.json`. A browser may refuse to close a tab:
  the page then asks you to. A round whose run has ended stays open, as it says what happens next.
- **Done warns once** when an item the agent waits on has no answer: it goes to that item and says so. Press it
  again to close the round without an answer.
- **A notice** from the agent, such as "Synthetic data only", shows as a banner under the header.

![The Summary: every round accepted in the sidebar; each round with its state and every answer, flags where an answer departs from the recommendation or has a mark, a filter for All, With comment and Not the recommendation, and Done at the end](../media/summary.png)

## Marks

Where the agent asks for it (`"marks": true`), you can point at things: drag a rectangle over the part of a
picture you mean, in blue so it stands apart from the agent's orange boxes, and write a comment for it. Without a
mouse, **Add a mark** puts one in the middle of the picture; on the mark's button the arrow keys move it and
Shift with the arrow keys resizes it. **Remove** deletes it.

![An item: a mockup with the agent's orange box and the user's blue mark numbered 1 over a button, and the mark's comment under the options](../media/marks.png)

## Live mockups (boards)

Instead of a picture, an item can show a board: the agent's own HTML page, running sandboxed, with switches for
light or dark and for a 1280, 768 or 390 pixel wide view, scaled to fit. Toggles and menus in it work; it cannot
read the Signoff page or save anything.

![An item with a board shown dark at 768 pixels wide, the theme and width switches above it, the recommendation and cost in the margin, and the options under it](../media/board.png)

## Keyboard

The page works with the keyboard alone: Tab moves between fields, the arrow keys pick within a set of radio
buttons, Space ticks a checkbox. On top of that:

| Key | Does |
|---|---|
| `1` to `9` | picks that option in the current item (Other and Skip count last; nothing on a number item) |
| `j`, `k` | moves to the next or previous item |
| Up, Down, Home, End | on the rounds in the sidebar: switches rounds (Left and Right too) |
| arrow keys, Shift+arrow keys | on a mark: moves it, resizes it |
| Up, Down, Page Up, Page Down, Home, End | on a line's number: moves to another line's number (`j`, `k`, `f`, the digits and `?` wait there) |
| Ctrl+Enter (Cmd+Enter on a Mac) | accepts the open round; with a single round, Done |
| `f` | Focus: one item at a time, with Previous and Next |
| Esc | leaves Focus, or closes the sidebar's drawer |
| Ctrl+, (Cmd+, on a Mac) | opens Appearance: the palette, light or dark, the density, and the page after Done |
| `?` | lists the shortcuts |

The shortcuts do nothing while you type in a text field or hold Ctrl, Alt or Cmd (Ctrl+Enter and Ctrl+, aside), so
typing, browser shortcuts and screen reader commands work as usual.

## Light, dark, phone, language

The page follows your system's light or dark setting, keeps WCAG AA contrast in both, and fits a phone screen.
Its colours are [Catppuccin](https://github.com/catppuccin/palette) (Latte in light, Mocha in dark). Five more
palettes are built in and tested for contrast (Signoff's own earlier colours, Rosé Pine, Gruvbox, Tokyo Night,
Dracula). To change them, press Cmd+, (Ctrl+, elsewhere; some browsers keep Cmd+, for their own settings) or the
brush button at the top right: the arrow keys show each palette, or System, Light and Dark, on the page behind
it, Enter keeps it and Esc goes back. It also switches between Comfortable and Compact: the inbox's rows and a
round's items, tighter; and it says what a round's page does after Done.
In [the inbox](inbox.md#the-inbox) the choice is kept in `prefs.json` in the Signoff
home, and every Signoff page opens in it, a run's own page and Past decisions too. Without the inbox the picker
changes only the open tab, until you reload it. With your system's Increase contrast setting (or Windows' contrast
themes), the page uses a black and white high-contrast set instead. The palettes' credits are in
`THIRD_PARTY_NOTICES`.
Its own labels are in English, or in Hungarian when the decisions file's `lang` says `hu`; your content can be
in any language.

<img alt="The same page at phone width, in Focus: the header with the project and when the round was opened, the notice, item 1 of 3 with Previous and Next, the question, the recommendation and cost under it, the mockup with the mark small beside its caption with Larger under it, the first options, and Accept this round at the bottom" src="../media/page-phone.png" width="320">
