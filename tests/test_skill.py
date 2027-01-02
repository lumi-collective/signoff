"""The signoff skill: SKILL.md loads whole on every use, so it stays small, and the files it sends the agent to are there."""
import json
import re
import unittest

from support import ROOT

SKILL = ROOT / "plugin" / "skills" / "signoff"
MAX_SKILL = 9 * 1024
MAX_BESIDE = 5 * 1024
COMMON = ("tab", "group", "lang", "notice", "comment", "other", "skippable", "context", "stakes", "blocking",
          "sensitive")
SETTINGS = json.loads((ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["userConfig"]


def linked():
    return re.findall(r"\]\(([^)]+\.md)\)", (SKILL / "SKILL.md").read_text(encoding="utf-8"))


class SkillTest(unittest.TestCase):
    def test_skill_md_stays_small(self):
        # Text, not raw bytes: a Windows checkout with CRLF line ends must not count more.
        self.assertLess(len((SKILL / "SKILL.md").read_text(encoding="utf-8").encode("utf-8")), MAX_SKILL)

    def test_the_settings_are_folder_hint_and_plan(self):
        self.assertEqual(sorted(SETTINGS), ["folder", "hint", "plan"])

    def test_short_questions_follow_a_fixed_rule(self):
        # No setting for it: at most 4 short text-only questions go to chat, a bigger batch goes whole on the page.
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("a batch of at most 4 short questions, each text only (no picture, board, attachment or marks) "
                      "and not `sensitive`, with 2 to 4 options. A bigger batch, or one with a picture, goes whole on "
                      "the page.", skill)
        self.assertIn("The user's own instructions win", skill)

    def test_a_task_goes_one_way(self):
        # A task that waits on the user is one row: on a round, or a marked todo item when it is on no round.
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("- A task on a round never also gets a todo marker. While the Signoff inbox is on, a task on no "
                      "round (a command for after Done) gets one: the `signoff-inbox` skill says how.", skill)
        inbox = ROOT / "plugin" / "skills" / "signoff-inbox" / "SKILL.md"
        self.assertIn("Never mark a task that is also on a Signoff round, and keep it out of the todo file.",
                      " ".join(inbox.read_text(encoding="utf-8").split()))

    def test_a_plain_round_needs_only_skill_md(self):
        # A plain round reads SKILL.md alone; each file beside it is read only when SKILL.md says so.
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        for line in ("If you use any other key, read [fields.md](fields.md) first:",
                     "If Signoff fails to start or exits with a code other than 0, read [answers.md](answers.md) first.",
                     "In a repository other people share, or on a machine with no browser, read [setup.md](setup.md) "
                     "first.",
                     "If the user asks about earlier rounds or what was decided before, read [past.md](past.md).",
                     "If you went ahead on a choice you would have asked about, because it is cheap to undo, read "
                     "[assume.md](assume.md).",
                     "Also when an item has `marks` or `lines`.",
                     "Output says `no browser opened`: give the user that link. Over SSH, also the port to forward.",
                     # SKILL.md asks for a picture per option, and an SVG fails the load (rounds.py).
                     "Images must be PNG, JPEG, WebP or GIF. Render an SVG or an HTML mockup to PNG first."):
            self.assertIn(line, skill)
        self.assertNotIn("must be PNG", (SKILL / "fields.md").read_text(encoding="utf-8"))
        self.assertEqual(sorted(linked()),
                         ["answers.md", "assume.md", "fields.md", "past.md", "setup.md", "withdraw.md"])
        self.assertNotIn("read it first", skill)
        self.assertNotIn("whatever its exit code", skill)

    def test_withdrawing_a_round_is_taught(self):
        # The waiter looks only at answers files (rounds.py _wait); the outcome file comes first, so a stop that
        # never happens leaves no orphan round.
        withdraw = " ".join((SKILL / "withdraw.md").read_text(encoding="utf-8").split())
        for words in ("starts with `Withdrawn: `",
                      "Then stop the background task that runs it, because an outcome file does not end a run.",
                      "never as a folder run"):
            self.assertIn(words, withdraw)
        self.assertLess(withdraw.index("write its outcome file"), withdraw.index("stop the background task"))
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("If a waiting round is no longer needed (the user answered in chat, or the work changed "
                      "direction), read [withdraw.md](withdraw.md).", skill)

    def test_a_round_of_choices_already_made_is_taught(self):
        # Only a choice already made and cheap to undo: a gate and any other open decision are still asked first.
        # The round stays open a long time, so it gets its own topic folder: a later folder run there would take it
        # in. The answer may reach a session that never read assume.md (an orphan round), so each item says how to
        # undo, and no item is marked as one the agent waits on.
        assume = " ".join((SKILL / "assume.md").read_text(encoding="utf-8").split())
        for words in ("Use it only for a choice you already made that is cheap to undo.",
                      "A gate and every other open decision still go where SKILL.md says, before you act.",
                      "in a topic folder of its own, before you build much on them, so that no folder run takes it in.",
                      "Run that round alone in the background.",
                      "put them on it as a group of their own",
                      "`notice` says that these are done already",
                      "`recommended` is what you did",
                      "how to undo it, so that a session that never read this file can act on the answer",
                      "Leave out `blocking`.",
                      "Then go on with the work.",
                      "A choice that differs is a veto: undo what you did",
                      "what you did stands, unless stdout lists the round with a choice that differs"):
            self.assertIn(words, assume)

    def test_exit_zero_is_handled_in_skill_md(self):
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        for words in ("Exit code 0 means Done", "`_other`", "`_skip`", "A `source` of `recommended`", "`free_text`",
                      "decision log", "`<round>.outcome.json`",
                      "record it as you would a fact told in chat. Not from a Private answer: its text stays with you.",
                      "what in the comments you need to clarify", "say back that you took it in", "`accept_all`",
                      "add it to the task list or tracker"):
            self.assertIn(words, skill)

    def test_a_ticket_number_never_stands_alone(self):
        # A bare number means nothing to the user on the page: the round says what it is.
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("A ticket or issue number never stands alone: give its title or a few words beside it.", skill)

    def test_each_common_key_is_taught_once(self):
        # One key, one place: a key most rounds use is in SKILL.md, and fields.md does not teach it again.
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        fields = (SKILL / "fields.md").read_text(encoding="utf-8").splitlines()
        for key in COMMON:
            self.assertRegex(skill, r"`%s[`:]" % key)  # `tab` or `other: true`
            for line in fields:
                self.assertNotRegex(line, r"^- `%s[`:]" % key)
        # A key moved here keeps its "when" condition, not only what it does.
        self.assertIn("`context` (when several sessions or projects may ask at once)", " ".join(skill.split()))

    def test_files_beside_it_stay_small(self):
        for path in sorted(SKILL.glob("*.md")):
            if path.name == "SKILL.md":
                continue
            size = len(path.read_text(encoding="utf-8").encode("utf-8"))
            self.assertLess(size, MAX_BESIDE, "%s is %d bytes, over %d. Put the excess into schema.json's descriptions "
                            "or docs/." % (path.name, size, MAX_BESIDE))

    def test_the_inbox_skill_names_files_that_exist(self):
        inbox = (ROOT / "plugin" / "skills" / "signoff-inbox" / "SKILL.md").read_text(encoding="utf-8")
        named = re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/skills/signoff/([\w.-]+\.md)", inbox)
        self.assertTrue(named)
        for name in named:
            self.assertTrue((SKILL / name).is_file(), name)
        self.assertNotIn("sections 3 and 4", " ".join(inbox.split()))

    def test_the_skill_reads_no_removed_setting(self):
        for path in sorted(SKILL.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            for gone in ("${user_config.chat}", "${user_config.notes}", "--notes", "signoff: notes:"):
                self.assertNotIn(gone, text, path.name)

    def test_no_text_for_old_versions(self):
        # Older clients wrote these; the reader still reads them (common.py) and the docs tell the user.
        paths = sorted(SKILL.glob("*.md")) + [ROOT / "plugin" / "skills" / "signoff-inbox" / "SKILL.md"]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for gone in ("notification", "0.3.0", "0.4.0", '"<package>@<version>"'):
                self.assertNotIn(gone, text, path.name)

    def test_no_setting_placeholder_sits_in_a_command(self):
        # Claude Code (2.1.325) fills ${user_config.X} only from saved options: an unsaved one stays as typed, and a
        # shell stops on it ("bad substitution"). So a placeholder stands alone in a code span, never in a command.
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for block in re.findall(r"```.*?```", text, re.S):
            self.assertNotIn("${user_config.", block)
        for span in re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S)):
            if "${user_config." in span:
                self.assertRegex(span, r"^\$\{user_config\.[a-z]+\}$")

    def test_every_setting_is_in_the_listing(self):
        # The directory listing's text says what the plugin does, so it names each setting by its title.
        listing = " ".join((ROOT / "plugin" / "README.md").read_text(encoding="utf-8").split())
        for name, field in SETTINGS.items():
            self.assertIn(field["title"] + " setting", listing, name)

    def test_every_linked_file_is_beside_it(self):
        # An install gets only plugin/, so each file the skill names must be in its own folder.
        for name in linked():
            path = (SKILL / name).resolve()
            self.assertEqual(path.parent, SKILL.resolve(), name)
            self.assertTrue(path.is_file(), name)

    def test_every_file_beside_it_is_linked(self):
        # A moved paragraph the agent is never sent to is lost.
        beside = {p.name for p in SKILL.glob("*.md")} - {"SKILL.md"}
        self.assertEqual(set(linked()), beside)
        self.assertTrue(beside)

    def test_linked_files_need_no_substitution(self):
        # Claude Code fills in ${...} in SKILL.md only; a file the agent reads beside it stays as written.
        for name in linked():
            self.assertNotIn("${", (SKILL / name).read_text(encoding="utf-8"), name)

    def test_line_notes_are_taught(self):
        # SKILL.md lists the key and sends the agent on; the rest is in the two files it reads.
        skill = " ".join((SKILL / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("`attachments`, `lines`, `commands`", skill)
        fields = " ".join((SKILL / "fields.md").read_text(encoding="utf-8").split())
        for words in ("`.diff`", "`.patch`", '"open": true', '"lines": true', "`git diff >", "never typed out"):
            self.assertIn(words, fields)  # the shell writes the diff: a typed one costs tokens and can drift
        answers = " ".join((SKILL / "answers.md").read_text(encoding="utf-8").split())
        for words in ("`lines`", "`att`", "`quote`"):
            self.assertIn(words, answers)


AGENTS = ROOT / "AGENTS.md"
# AGENTS.md is read whole by every session that works on Signoff. A rule it keeps in a sentence names the test that holds
# it; the rest belongs in docs/. The ceiling was the size after the 0.6.1 cut and about 1 KB of room; 0.6.2 set it
# from the measured contract text of the Windows inbox, with about 950 B of room. 0.7.0 raised it for
# the settings of the page after Done and the reader.
MAX_AGENTS = 82000


class AgentsMdTest(unittest.TestCase):
    def text(self):
        return AGENTS.read_text(encoding="utf-8")

    def test_every_test_it_names_exists(self):
        # `test_inbox.py::InboxHeld+InboxOrphan` names classes of one file, `e2e_browser.py::run_inbox` a function,
        # `nobind_test.go::TestX` a Go test. Read as source: nothing is imported.
        import ast
        found = re.findall(r"`(\w+)\.(py|go)::(\w+(?:\+\w+)*)`", self.text())
        self.assertGreaterEqual(len(found), 50)  # a broken pattern must not pass on nothing
        for stem, ext, names in found:
            if ext == "py":
                tree = ast.parse((ROOT / "tests" / (stem + ".py")).read_text(encoding="utf-8"))
                have = {n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
            else:
                src = (ROOT / "app" / (stem + ".go")).read_text(encoding="utf-8")
                have = set(re.findall(r"^func (\w+)\(", src, re.M))
            for name in names.split("+"):
                self.assertIn(name, have, "%s.%s::%s" % (stem, ext, name))

    def test_every_mod_test_section_it_quotes_is_in_the_mod_test(self):
        # `register.test.tsx` "text" quotes a heading or a test title of the mod's test, whole or its start.
        kit = (ROOT / "tests" / "register.test.tsx").read_text(encoding="utf-8")
        quoted = re.findall(r'`register\.test\.tsx` "([^"]+)"', self.text())
        self.assertGreaterEqual(len(quoted), 6)
        for text in quoted:  # a quote may break across lines in AGENTS.md
            self.assertIn(" ".join(text.split()), kit, "register.test.tsx has no %r" % text)

    def test_agents_md_stays_small(self):
        # Text, not raw bytes, as for SKILL.md.
        size = len(self.text().encode("utf-8"))
        self.assertLess(size, MAX_AGENTS, "AGENTS.md is %d bytes, over %d. A rule that a test holds goes in as one "
                        "sentence and the test's name. Put a long reason, a measurement or a known limit in docs/ "
                        "(docs/limits.md for a limit), a short why in a comment next to the code." % (size, MAX_AGENTS))


class DemoCommand(unittest.TestCase):
    """/signoff:demo copies a round the plugin ships; the model writes none."""

    def test_the_shipped_round_loads_with_its_pictures(self):
        from support import signoff
        decisions, images = signoff.load_decisions(ROOT / "plugin" / "demo" / "round-01.json")
        self.assertEqual(len(images), 2)
        self.assertIn("Synthetic data only", decisions["notice"])

    def test_the_command_copies_that_folder_and_stays_typed_only(self):
        text = " ".join((ROOT / "plugin" / "commands" / "demo.md").read_text(encoding="utf-8").split())
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/demo", text)
        self.assertIn("disable-model-invocation: true", text)
        # The contents, not the folder itself, and no round written by the model.
        self.assertIn('cp -R "${CLAUDE_PLUGIN_ROOT}/demo/."', text)
        self.assertIn("write no round yourself", text)
        # After Done it reads the answers and writes nothing.
        self.assertIn("read the answers", text)
        self.assertIn("Write nothing else", text)


if __name__ == "__main__":
    unittest.main()
