"""The past-decisions page: --history, and the listing the inbox serves."""
import datetime
import hashlib
import os
import re
import secrets
import sys
from pathlib import Path

from common import DEFAULT_FOLDER, EXIT_ERROR, EXIT_TIMEOUT, json_loads, read_regular
from rounds import (DecisionsError, IMAGE_TYPES, MAX_DECISIONS, MAX_MD_INPUT, MAX_MD_TREES, MAX_ROUND_BODY, ROUND_FILE,
                    _Server, _md_trees, _media_view, _page_size, _with_trees, _serve, answers_path_for, check_answers,
                    load_decisions, load_outcome, read_board, read_image)


HISTORY_BUDGET = 200 * 1024 * 1024
HISTORY_TEXT_BUDGET = 16 * 1024 * 1024  # all attachments on the past-decisions page
HISTORY_DATA_BUDGET = 32 * 1024 * 1024  # every round's own text there (decisions, answers, outcome), as sent
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}")


OVER_TEXT_BUDGET = "over the text budget for this page; narrow the list with --since"


def _files_size(path):
    """The bytes of a round's decisions, answers and outcome files on disk, by stat alone (0 for one not there)."""
    total = 0
    for p in (path, answers_path_for(path), path.with_name(path.stem + ".outcome.json")):
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return total


class _History:
    """The past-decisions listing: every round in the topic folders of the given decisions folders, newest first.
    Nothing is written. Broken files are listed with their error; pictures and boards are read when the page asks for
    them. `--history` lists one folder; the inbox lists a project's (see InboxServer.history)."""
    read_only = True
    inbox = False  # the inbox's copy drops its entries once the page has them: it lives on

    def _list(self, name, bases, since=None, budget=HISTORY_BUDGET):
        self.name = name
        self.board_token = getattr(self, "board_token", None) or secrets.token_urlsafe(32)
        self.rounds = []
        used = [0]
        if not self.inbox:  # the inbox's lists outlive a build: a number names one file while the inbox lives
            self.pictures, self.boards = [], []
        topics, seen = [], set()
        for base in bases:
            real_base, here = base.resolve(), set()
            for topic in (base.iterdir() if base.is_dir() else ()):
                try:
                    real = topic.resolve()
                except RuntimeError:  # a link loop, on Python before 3.13 (later ones fail is_dir below)
                    continue
                # A link out of the decisions folder is skipped. One folder lists a topic under each of its names; a
                # topic an earlier folder listed is not listed again (only the inbox passes more than one folder).
                if topic.is_dir() and real_base in real.parents and real not in seen:
                    here.add(real)
                    m = DATE_PATTERN.match(topic.name)
                    date = m.group(0) if m else datetime.date.fromtimestamp(topic.stat().st_mtime).isoformat()
                    if since is None or date >= since:
                        topics.append((date, topic.name, real))
            seen |= here

        def rounds():
            for date, name, folder in sorted(topics, reverse=True):
                files = []
                try:
                    found = list(folder.iterdir())
                except OSError as e:  # one line, no path: the page goes on with the other topics
                    print("%s: cannot read the topic %s (%s); it is left out"
                          % ("signoff inbox" if self.inbox else "signoff", name, e.strerror or e),
                          file=sys.stderr, flush=True)
                    continue
                for p in found:
                    if p.suffix == ".json" and not p.name.endswith((".answers.json", ".outcome.json")) and p.is_file():
                        m = ROUND_FILE.fullmatch(p.name)
                        files.append((int(m.group(1)) if m else 0, p.name, p))
                for _, _, p in sorted(files):
                    yield name, date, p

        def admit(path, kind):
            size = path.stat().st_size
            if used[0] + size > budget:
                return "over the image budget; narrow the list with --since"
            used[0] += size
            if self.inbox:  # an older tab's numbers keep naming the same files after a new build
                got = self.boards[0] if kind == "board" else self.pictures
                n = self.numbers.setdefault((kind, str(path)), len(got))
                if n == len(got):
                    got.append(path)
                if n > 9999:  # shortcut: past what IMG_ROUTE and BOARD_ROUTE take; a restart numbers anew
                    return "not shown: restart the inbox"
                return "/%s/0/%d" % (self.board_token, n) if kind == "board" else "img/%d" % n
            if kind == "board":
                self.boards[-1].append(path)
                return "/%s/%d/%d" % (self.board_token, len(self.boards) - 1, len(self.boards[-1]) - 1)
            self.pictures.append(path)
            return "img/%d" % (len(self.pictures) - 1)

        text_used, text_budget = 0, HISTORY_TEXT_BUDGET
        data_used = 0
        entries = []
        # Each round is read, then held to the budgets at once, so one over them is let go before the next is read.
        for topic, date, p in rounds():
            # The inbox lives on and keeps what a build took from the OS, so it reads no round whose files would
            # pass the budget: by their sizes, half again for the page's escaping and keys (1.0 to 1.5 measured on
            # the examples). Text heavy in "<", ">" or "&", or long lists of small numbers, can take 6 times its size
            # or more: such a round is read and then dropped by the exact check below, one at a time, so memory stays bounded; later, smaller rounds still
            # show. An item's attachments are known only once its file is read; one round's are capped
            # (MAX_ATTACHMENTS).
            fits = not self.inbox or data_used + _files_size(p) * 3 // 2 <= HISTORY_DATA_BUDGET
            e = self._entry(topic, date, p, read=fits)
            entries.append(e)
            if not self.inbox:
                self.boards.append([])
            media = e.pop("media")
            # Newest topic first, so the newest topics fit; attachments are left out here, they have their own budget.
            items = e["decisions"]["items"] if e["decisions"] is not None else []
            texts = [(att, att.pop("text")) for item in items for att in item.get("attachments", []) if "text" in att]
            size = _page_size(e)
            for att, text in texts:
                att["text"] = text
            if data_used + size > HISTORY_DATA_BUDGET:
                e.update(status="error", error=OVER_TEXT_BUDGET, title=None, tab=None, decisions=None, answers=None,
                         saved=None, outcome=None, warning=None)
                continue
            data_used += size
            if e["decisions"] is not None:
                e["decisions"]["items"] = _media_view(e["decisions"]["items"], media,
                                                      lambda path: admit(path, "picture"),
                                                      lambda path: admit(path, "board"))
                # Attachments go inside the page, every copy of them: their own budget, at their size there.
                for item in e["decisions"]["items"]:
                    for att in item.get("attachments", []):
                        if "text" in att:
                            size = _page_size(att["text"])
                            if text_used + size > text_budget:
                                del att["text"]
                                att["missing"] = "over the attachment budget; narrow the list with --since"
                                note = "Attachment %r not shown: %s." % (att["src"], att["missing"])
                                e["warning"] = "%s %s" % (e["warning"], note) if e["warning"] else note
                            else:
                                text_used += size
        # Then the .md trees, newest first, in what every text left of that budget: as in 0.5.0, no tree takes an
        # older round's text. One budget for the whole build, as for a round's page, so its time and memory follow it.
        left = [MAX_MD_INPUT, MAX_MD_TREES]
        for e in entries:
            items = e["decisions"]["items"] if e["decisions"] is not None else []
            trees = _md_trees(items, left, text_budget - text_used)
            text_used += sum(size for _, size in trees.values())
            if trees:
                e["decisions"]["items"] = _with_trees(items, trees)
        self.entries = entries

    def _entry(self, topic, date, path, read=True):
        e = {"topic": topic, "file": path.name, "date": date, "title": None, "tab": None, "status": "new",
             "error": None, "warning": None, "outcome": None, "readonly": True, "decisions": None, "answers": None,
             "saved": None, "media": []}
        if not read:
            e.update(status="error", error=OVER_TEXT_BUDGET)
            return e
        if path.resolve().parent != path.parent.resolve():
            e.update(status="error", error="%s: a link to a file outside this folder" % path.name)
            return e
        try:
            decisions, media = load_decisions(path, lenient=True)
            sha = hashlib.sha256(read_regular(path, MAX_DECISIONS)).hexdigest()
        except (DecisionsError, OSError) as err:
            e.update(status="error", error=str(err).replace(str(path), path.name))  # no local paths on the page
            return e
        e.update(decisions=decisions, media=media, title=decisions["title"], tab=decisions.get("tab"))
        warnings = ["Attachment %r not shown: %s." % (att["src"], att["missing"])
                    for item in decisions["items"] for att in item.get("attachments", []) if "missing" in att]
        folder = path.parent.resolve()

        def local(err):  # error text without local paths
            return str(err).replace(str(folder) + os.sep, "").replace(str(path.parent) + os.sep, "")

        def inside(side):
            if side.resolve().parent != folder:
                warnings.append("%s links outside its folder and was not read." % side.name)
                return False
            return True

        answers = answers_path_for(path)
        if answers.exists() and inside(answers):
            try:
                stored = json_loads(read_regular(answers, MAX_ROUND_BODY).decode("utf-8"))
                e["answers"] = check_answers(stored, decisions, stored=True)
                e["saved"] = stored["saved"]
                e["status"] = "done" if e["answers"]["done"] else "open"
                link = stored.get("decisions")
                if link and link != {"file": path.name, "sha256": sha}:
                    warnings.append("The decisions changed after these answers were saved; they may not match.")
            except (OSError, ValueError, RecursionError) as err:
                warnings.append("The answers file cannot be read: %s" % local(err))
        outcome = path.with_name(path.stem + ".outcome.json")
        if outcome.exists() and inside(outcome):
            try:
                e["outcome"] = load_outcome(outcome)
            except (OSError, ValueError, RecursionError) as err:
                warnings.append("The outcome file cannot be read: %s" % local(err))
        e["warning"] = " ".join(warnings) or None
        return e

    def picture(self, n):
        if n >= len(self.pictures):
            return None
        path = self.pictures[n]
        try:
            return IMAGE_TYPES[path.suffix.lower()], read_image(path)
        except (DecisionsError, OSError):
            return None

    def board(self, r, k):
        if r >= len(self.boards) or k >= len(self.boards[r]):
            return None
        try:
            return read_board(self.boards[r][k])
        except (DecisionsError, OSError):
            return None

    def view(self):
        entries = self.entries
        if self.inbox:
            self.entries = None  # held only while one page is built: pictures and boards stay listed by number
            return {"mode": "history", "root": self.name, "timeout": None, "entries": entries, "inbox": True}
        return {"mode": "history", "root": self.name, "timeout": self.timeout, "entries": entries}


class HistoryServer(_History, _Server):
    """`--history`: the past-decisions page of one decisions folder, on a server of its own."""

    def __init__(self, root, since=None, budget=HISTORY_BUDGET, timeout=None, folder=DEFAULT_FOLDER, port=0):
        root = Path(root).resolve()
        if not root.is_dir():
            raise DecisionsError("%s: not a folder" % root)
        self.root, self.timeout = root, timeout
        self._list(root.name, [root / folder], since, budget)
        self._listen(port)


def make_history_server(root, since=None, budget=HISTORY_BUDGET, timeout=None, folder=DEFAULT_FOLDER, port=0):
    """A read-only server for every round in the decisions folder under a project root."""
    return HistoryServer(root, since, budget, timeout, folder, port)


def _history(args):
    if args.folder and not (Path(args.history) / args.folder).is_dir():
        print("signoff: %s: not a folder" % (Path(args.history) / args.folder), file=sys.stderr)
        return EXIT_ERROR
    try:
        server = make_history_server(args.history, args.since, timeout=args.timeout or None,
                                     folder=args.folder or DEFAULT_FOLDER, port=args.port)
    except DecisionsError as e:
        print("signoff: %s" % e, file=sys.stderr)
        return EXIT_ERROR
    except OSError as e:
        print("signoff: cannot start the server (%s)" % e, file=sys.stderr)
        return EXIT_ERROR
    result = _serve(server, args, "read only, %d rounds" % len(server.entries))
    if result == "stopped":
        print("signoff: stopped", file=sys.stderr)
        return 130
    if result == "timeout":
        print("signoff: stopped after %g idle minutes" % args.timeout, file=sys.stderr)
        return EXIT_TIMEOUT
    return EXIT_ERROR
