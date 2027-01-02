"""The inbox: signoff inbox serve|open|stop|rows, the todo reader, the control socket, the request files it writes."""
import datetime
import json
import os
import re
import secrets
import socket
import stat
import sys
import threading
import time
import unicodedata
from pathlib import Path

from common import (BAD_ENV_PORT, CONTROL_CHARS, DEFAULT_FOLDER, DENSITIES, EXIT_DONE, EXIT_ERROR, EXIT_TIMEOUT, HEX16,
                    MAX_REF, MAX_REQUEST_TEXT, PALETTES, SAVED_PATTERN, NoLocks, SESSIONS_MAX_AGE, SORTS, THEMES, _alive,
                    _entry_ok, _epoch, _json_object, _mtime, _one_line, _read_file, _read_json, _recent, env_port,
                    inbox_alive, inbox_home, json_loads, plugin_version, port_in_use, project_id, project_name,
                    project_root, read_prefs, read_regular, read_request, taken_port, try_lock, unlock, utc_now, write_atomic)
from history import _History
from rounds import (DecisionsError, HISTORY_ROUTE, MAX_CONTEXT, MAX_ROUND_BODY, RUNS_MAX_AGE, Round, _Rounds, _Server,
                    _closes, _fence, _indent, _inline, _inside, _leading_tabs, _marker, _open_browser, _who,
                    answers_path_for, load_outcome, markdown_blocks, page_source, ssh_without_browser)

if sys.platform == "win32":
    import oslayer  # the home's owner, walk and DACL there (AD-38); None elsewhere, and a test may stand one in
else:
    oslayer = None


# The agent's open item: "- [ ] text"; an item waiting on the user starts "- [ ] (waiting on you: <what>) text".
_TODO_ITEM = re.compile(r"^( *)[-*+] \[([ xX])\](?: (.*))?$")
TODO_FILES = ("_bmad-output/todo.md", "TODO.md", "todo.md")  # where a project's todo.md is looked for, in order
# A bad `todo` key on the page ("<file> not read: <error>"): fixed text, as the key's value may be an agent's.
TODO_KEY_FILE, TODO_KEY_ERROR = "the todo path in its project file", "it names no file inside the project"
MAX_TODO = 1024 * 1024
MAX_TODOS = 300  # per project
TODO_CUT = "past its first %d open items" % MAX_TODOS  # the page shows it as "<file> not read: <this>"
MAX_ITEM = 64 * 1024  # an item's text turned into a tree; past it only the start of its first line
TODO_DEPTH = 12  # how deep todo items are looked for under other items (MD_DEPTH is how deep they render)
MAX_ROUND_LINKS = 5  # decisions rounds one todo item's text may name for its Open round link
# A round named in an item: "<topic folder> / round-NN", or a path ending "<topic folder>/round-NN.json". The
# lookbehind starts a name only where a run of name characters starts, so a long run is tried once, not per offset.
_ROUND_NAME = re.compile(r"(?<![\w.-])([\w.-]{1,200})(?: / |/)(round-\d{2,4})(?:\.json)?(?![\w.-])")


def _todo(first, rest, waiting, left):
    hint = None
    if waiting and waiting.group(1).strip():
        hint = waiting.group(1).strip()
        first = first[waiting.end() + 1:]
    # The tree is kept and sent: each row's item has a limit, and all rows together MAX_TODO (left[0] is what is
    # still to spend), so the total stays bounded.
    size = len(first) + sum(len(x) + 1 for x in rest)
    over = size > MAX_ITEM or size > left[0]
    if over:
        blocks = markdown_blocks(first[:512]) + [{"t": "p", "c": [{"t": "text", "v": "(The rest of this item is "
                                                                   "not shown here; read it in the file.)"}]}]
    else:
        left[0] -= size
        # The title is the first line only, the line the ref names; the rest of its paragraph (a lazy continuation)
        # opens the body. Only a table looks past a paragraph's first line, so two lines tell whether the first is
        # one, and the other lines then parse as they would after it. Only those two lines are parsed twice.
        if first.strip() and markdown_blocks("\n".join([first] + rest[:1]))[0]["t"] == "p":
            blocks = [{"t": "p", "c": _inline(first.strip())}] + markdown_blocks("\n".join(rest))
        else:
            blocks = markdown_blocks("\n".join([first] + rest))
    if blocks and blocks[0]["t"] == "p" and first.strip():
        title, body = blocks[0]["c"], blocks[1:]
    else:
        title, body = [{"t": "text", "v": hint or first[:512].strip()}], blocks
    # ref: the item's first line as written, so the agent can find it in the file; None for an empty one.
    return {"title": title, "body": body, "waiting": hint, "ref": first.strip()[:MAX_REF] or None}


def _task_items(lines):
    """Each task item among lines, outside code blocks and not inside another item: (its first line, its indented
    lines with that indent taken off, whether it is open). A fence indented 4 or more (under a plain list item) is a
    fence too: it ends at its closing line or at the first line indented less than it, which is then read as any
    other. CommonMark would keep a list item's code going to the item's content column; this reads less as code."""
    i, n, fence, at = 0, len(lines), None, 0
    while i < n:
        line = lines[i]
        lead = _indent(line)
        if fence:
            if line.strip() and lead < at:
                if fence.match(line[lead:]):  # a closer indented less than its opener still closes it
                    fence = None
                    i += 1
                    continue
                fence = None  # the block that held it ended: this line is read below
            else:
                if fence.match(line[at:]):
                    fence = None
                i += 1
                continue
        base = lead if lead > 3 else 0  # 0 to 3: a fence of its own, read from the line's start
        f = _fence(line[base:])
        if f:
            fence, at = _closes(f[1]), base
            i += 1
            continue
        m = _TODO_ITEM.match(line)
        if not m:
            i += 1
            continue
        col = len(m.group(1)) + 2
        j = i + 1
        while j < n and (not lines[j].strip() or _indent(lines[j]) >= col):
            j += 1
        end = j
        while end > i + 1 and not lines[end - 1].strip():
            end -= 1
        yield m.group(3) or "", [x[col:] for x in lines[i + 1:end]], m.group(2) == " "
        i = j


def _steps(lines, depth, chain):
    """The items under a chain's top item, TODO_DEPTH deep: counted [done, all], the open ones' refs kept, and the
    marked ones as (hint, ref or None). A step is never parsed on its own: its text is in the top item's body."""
    for first, rest, is_open in _task_items(lines):
        chain["steps"][1] += 1
        if not is_open:
            chain["steps"][0] += 1
        else:
            w = _marker(first)
            ref = (first[w.end() + 1:] if w else first).strip()[:MAX_REF]
            if ref:
                chain["refs"].append(ref)
            if w:
                chain["marks"].append((w.group(1).strip(), ref or None))
        if depth < TODO_DEPTH:
            _steps(rest, depth + 1, chain)


def parse_todos(text):
    """The chains of a todo.md: one row per top-level item that is open or has an open item under it, each {title,
    body, waiting, ref, open, steps, target, refs, waits, rounds}. The title is the item's first line as inline
    nodes (its first 512 characters past the item limit, the marker's text when the line holds only that), the
    body a markdown_blocks tree of its indented lines, the items under it included (and of the first line too when
    that line opens no paragraph, such as a heading). ref is its first line after its marker, trimmed and cut to
    MAX_REF characters (None when empty), as for every item. waiting is the (waiting on you: ...) hint of the first
    marked open item, itself first, that has a ref, else of the first marked one, or None; steps is [done, all] of
    the items under it. target is the ref a message or Later goes to: that marked item's, else its own when open,
    else the first open one's under it. refs are the refs of the chain's open items, waits those of its marked ones. rounds are
    the decisions rounds its text names, as "<topic folder>/round-NN.json". At most MAX_TODOS rows, in file order."""
    return _chains(text)[0]


def _chains(text):
    """(parse_todos' rows, whether a row past MAX_TODOS was left out). Looking for that row reads past the limit
    through done items, which costs no more than a file of done items does anyway."""
    lines = [_leading_tabs(x) for x in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out, left = [], [MAX_TODO]
    for first, rest, is_open in _task_items(lines):
        chain = {"steps": [0, 0], "refs": [], "marks": []}
        _steps(rest, 1, chain)
        if not is_open and chain["steps"][0] == chain["steps"][1]:
            continue  # done, with nothing open under it
        if len(out) >= MAX_TODOS:
            return out, True
        w = _marker(first) if is_open else None
        t = _todo(first, rest, w, left)
        own = [t["ref"]] if is_open and t["ref"] else []
        marks = ([(t["waiting"], t["ref"])] if w else []) + chain["marks"]
        waits = [ref for _, ref in marks if ref]
        # The hint shown and the ref a message or Later goes to are one item's: the first marked one with a ref.
        hint = next((h for h, ref in marks if ref), marks[0][0] if marks else None)
        rounds = []
        for m in _ROUND_NAME.finditer("\n".join([first] + rest)):
            name = "%s/%s.json" % m.groups()
            if name not in rounds and len(rounds) < MAX_ROUND_LINKS:
                rounds.append(name)
        t.update(waiting=hint, open=is_open,
                 steps=chain["steps"], refs=own + chain["refs"], waits=waits, rounds=rounds,
                 target=(waits + own + chain["refs"] + [None])[0])
        out.append(t)
    return out, False


def todo_file(root):
    """The project's todo file: the first of TODO_FILES under its root that is a file, or None."""
    for name in TODO_FILES:
        path = Path(root) / name
        # A link out of the project is not followed: the page would show whatever file it points to.
        if path.is_file() and Path(root).resolve() in path.resolve().parents:
            return path
    return None


def project_todo(p):
    """(path, file, error) for a project file from the home: the file its `todo` key names, a path inside its root,
    with no fallback to TODO_FILES (a typo shows an error, not another file); without the key, todo_file. `file` is
    the path the page shows, relative to the root. The key's value never goes into the error."""
    if "todo" not in p:
        path = todo_file(p["root"])
        return path, path.relative_to(p["root"]).as_posix() if path else None, None
    if not os.path.isdir(p["root"]):
        return None, None, None  # a project whose folder is gone shows no todo file, as without the key
    try:
        root = Path(p["root"]).resolve()
        path = _inside(root, p["todo"], "todo") if isinstance(p["todo"], str) else None
        # shortcut: the check and read_todo_file's open are two steps, as for TODO_FILES: a link swapped in between
        # can point out of the root. Open each part with O_NOFOLLOW if that bites.
        if path and stat.S_ISREG(path.stat().st_mode):
            # The name on disk (a link's target) skipped the key's check: a lone surrogate (a name not UTF-8 on
            # Linux) would fail the list page's UTF-8, and a control or bidi character is no use there.
            file = path.relative_to(root).as_posix()
            return path, _one_line(file, len(file)), None
    except (ValueError, OSError, RuntimeError):  # DecisionsError is a ValueError; a name too long for stat, OSError
        pass
    return None, TODO_KEY_FILE, TODO_KEY_ERROR


def read_todo_file(path):
    """(todos, error): the open items of a todo file, or none and why it was not read; past MAX_TODOS rows, the
    first rows and TODO_CUT. Bounded and non-blocking
    like every other file Signoff reads; a byte that is not UTF-8 shows as a replacement character."""
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return [], "not a file"
            data = f.read(MAX_TODO + 1)
    except OSError as e:
        return [], "cannot be read (%s)" % (e.strerror or type(e).__name__)
    if len(data) > MAX_TODO:
        return [], "larger than %d KiB" % (MAX_TODO >> 10)
    todos, cut = _chains(data.decode("utf-8-sig", "replace"))
    return todos, TODO_CUT if cut else None


# ---- The inbox: one page for the open rounds of every run and the todo items of every project ----
START_TTL = 120.0  # seconds a start link from the control socket waits for its first use
PAGE_IDLE = 12 * 3600.0  # a page token no request used for this long is closed: it may sit in browser history
IDLE_AFTER = 60  # seconds after its turn ended that a live session shows as Idle (never counted as waiting)
SENT_MAX_AGE = 86400  # how long an answered round stays listed as sent
STATE_EVERY = 2.0  # seconds between the inbox's own looks at runs, answers and todo files, for state.json
# Group numbers are never reused (an old tab must not save into another run's round), so they only grow.
RUN_ROUTE = re.compile(r"^run/(0|[1-9][0-9]{0,8})/(.*)$", re.S)
MAX_HISTORY_RUNS = 1000  # newest runs/ files a project's past-decisions page reads for its decisions folders
MAX_PARKED = 200  # rounds in parked.json
OPEN_FILES = 4096  # the soft open-file limit inbox serve raises itself to, within the hard one
LIST_AGAIN = 60.0  # seconds after which a look lists runs/, sessions/ and requests/ again though they did not change
MAX_PARKED_FILE = 256 * 1024
MAX_SOCKET_PATH = 100  # macOS takes 104 bytes for a Unix socket's path, Linux 108; Windows cuts past 108 (W1)
MAX_CONTROL = 4096
MAX_PANEL_TEXT = 200  # characters in each title of a rows reply (the mod's MAX_TEXT)
MAX_ROWS = 24  # rounds and items in a rows reply: at 12 bytes a character JSON-escaped, within one 64 KiB line
TARGET = ("run", "round", "item", "inbox")  # an open's target: the numbers a rows reply gives, each below MAX_NUMBER
MAX_NUMBER = 2 ** 31
MAX_SHOWN_REQUESTS = 200  # recent request files the list page reads per project
LATER_TEXT = "The owner asks to park this item for later: remove its waiting marker and keep it open."
# AD-28: the text the inbox hands over once an orphan group's rounds are done, or when it lets go of a group whose
# newest run stopped before handing them over. It asks the agent to tell the user first, since the mod's line
# has no hand-over head and the session may be at other work.
ANSWER_TEXT = ("These rounds are answered, but the Signoff run that asked them ended before it could hand the answers "
               "over (they came in the Signoff inbox, or from another program). Tell the user that the answers came "
               "in, and once the user says so, read each "
               "round's answers file in that topic folder under your decisions folder and act on it as the signoff "
               "skill says. A round that already has its outcome file (<round>.outcome.json), or whose answers file "
               "does not say done: true, needs nothing: just mark this done. Do not run Signoff on these rounds "
               "again.")
MAX_ROW_ITEMS = 60  # item titles a round's row carries for the list's search
MAX_ROW_TEXT = 200  # characters of each
MAX_OUTCOME_LINE = 500  # characters of an answered round's outcome line on the list


def _put_back(e, mtime):
    """A parked.json entry's back time: its own, or, once its round file changed since the Park (mtime, the file's
    time now, None when its stat failed), the file's time when later, as if Back came then."""
    back = e.get("back")
    if mtime is None or "mtime" not in e or e["mtime"] == mtime:
        return back
    if back is not None and (_epoch(back) or 0) >= mtime // 10 ** 9:
        return back
    return datetime.datetime.fromtimestamp(mtime // 10 ** 9, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _typed_line(text):
    """Whether text is one line as a person types it: no control, line-separator or lone surrogate character."""
    return not any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in text)


def _unpathed(folder, name, text):
    """A run's text as the list shows it: the project's folder by its name, the user's home as ~. A run
    outside any project has its decisions folder's name (the list's name for it), which for a folder that is the home
    itself is the login name; the home is then only ~."""
    root, home = str(project_root(folder) or folder), os.path.expanduser("~")
    if root != home:
        text = text.replace(root, name)
    if len(home) > 1:
        text = text.replace(home, "~")
    return text


def _none_picked(answer, item):
    """Whether the user unticked a many item's recommendation: an empty choice that is an answer, "none of these".
    The page saves an untouched item without a recommendation as an empty or null choice from the user too."""
    return answer.get("choice") == [] and answer.get("source") == "user" and item.get("recommended") is not None


def _roots(projects):
    """The known projects' real roots with their ids, a nested root before the one that holds it."""
    return sorted(((os.path.realpath(q["root"]), q["id"]) for q in projects.values()), reverse=True)


def _project_in(path, roots):
    """The id of the project whose root holds the real path (the innermost), or None."""
    return next((i for r, i in roots if path.startswith(r + os.sep)), None)


def _decided(answer, item):
    """Whether an item is decided: a choice that is not null or an empty list, and not the preselected
    recommendation left untouched (the page saves an untouched item without a recommendation as a null choice); or a
    recommendation the user unticked. A settled item is decided while its choice (unsaved: its recommendation) is
    the recommendation, the user's earlier answer."""
    if "settled" in item:
        choice, rec = (answer or {}).get("choice", item["recommended"]), item["recommended"]
        if choice == rec or isinstance(rec, list) and isinstance(choice, list) and sorted(choice) == sorted(rec):
            return True
    if not answer:
        return False
    if _none_picked(answer, item):
        return True
    return answer.get("choice") not in (None, []) and answer.get("source") != "recommended"


def _whole(n):
    """One of a target's numbers (TARGET) as JSON gave it: an int below MAX_NUMBER, never a bool (an int too)."""
    return type(n) is int and 0 <= n < MAX_NUMBER


def write_request(home, project, kind, ref, text):
    """requests/<project>/<id>.json in the home, atomically, 0600 in 0700 folders, for the project's sessions (their
    mods, or the next SessionStart hook). Returns the request; raises OSError when it cannot be written."""
    r = {"schema": 1, "id": secrets.token_hex(8), "kind": kind, "ref": ref, "text": text, "at": utc_now()}
    folder = home / "requests" / project
    folder.parent.mkdir(mode=0o700, exist_ok=True)
    folder.mkdir(mode=0o700, exist_ok=True)
    # ASCII-escaped: a folder name that is not UTF-8 (a lone surrogate on Linux) cannot fail the write.
    write_atomic(folder / (r["id"] + ".json"), json.dumps(r, indent=2) + "\n")
    return r


class _RoundLocks:
    """The round locks the inbox holds, each file locked once however many runs wait on its round: flock is per
    open file, so a second lock of the same file from this process would fail as if another run held it."""

    def __init__(self):
        self.mutex, self.held, self.said = threading.Lock(), {}, set()  # held: path -> [descriptor, groups using it]

    def take(self, paths):
        """Lock every path, or none: the paths taken, or None when another process holds one."""
        with self.mutex:
            got = []
            for path in paths:
                if path not in self.held:
                    try:
                        fd = try_lock(path)
                    except OSError as e:
                        if path not in self.said:  # each list load tries again: said once
                            self.said.add(path)
                            print("signoff inbox: cannot lock %s (%s); %s" % (
                                path, e.strerror or e, "going on without the lock" if isinstance(e, NoLocks) else
                                "its rounds stay read only until it is moved away"),
                                file=sys.stderr, flush=True)
                        if isinstance(e, NoLocks):  # a file system that cannot lock: as for a run, best effort
                            continue
                        self._drop(got)  # a link, FIFO, socket or folder there: as if another run held it
                        return None
                    if fd is None:
                        self._drop(got)
                        return None
                    self.held[path] = [fd, 0]
                self.held[path][1] += 1
                got.append(path)
            return got

    def drop(self, paths):
        with self.mutex:
            self._drop(paths)

    def _drop(self, paths):
        for path in paths:
            self.held[path][1] -= 1
            if not self.held[path][1]:
                unlock(self.held.pop(path)[0])


class _Group(_Rounds):
    """The rounds of one run (or of several runs on the same rounds) in the inbox, under run/<n>/; Done there waits
    for those rounds only, as on the run's own page. The inbox writes them only while it holds their round locks;
    another run holding one leaves them shown read only. An orphan group's rounds are listed by no live run (AD-24)."""
    start_reused = False
    orphan = gone = handed = False

    def __init__(self, entry, rounds, name, locks):
        self.entry, self.name, self.locks, self.held = entry, name, locks, []
        self.lock, self.finished = threading.Lock(), threading.Event()
        self.board_token = secrets.token_urlsafe(32)  # its boards open with it, and nothing else does
        self._read_media(rounds)
        self.project = name
        self.take_locks()

    def take_locks(self):
        # round-01.json.lock: the full name, as lock_rounds() takes it for a run.
        got = self.locks.take([r.path.with_name(r.path.name + ".lock") for r in self.rounds if not r.readonly])
        self.held, self.writable = got or [], got is not None

    def release(self):
        with self.lock:  # after a save in progress, and none after it
            self.writable = False
            self.locks.drop(self.held)
            self.held = []

    def finish(self, now=False):
        pass  # a Done ends the run that waits on it, never the inbox

    def store(self, index, state, rev=None):
        if state["done"]:
            self.look()  # whether the group is orphan as of now, not of the last look: a run may have ended since
            if self.gone:  # that look let the group go, as an old tab's next save would find
                return 404, "this round is no longer in the inbox; reload the page"
        return _Rounds.store(self, index, state, rev)

    def closing(self):
        """No run waits on an orphan group: its answers go to the project's sessions as one request (AD-28), with
        the topic folder and round names only. The run's rounds as runs/ lists them, so a round answered before
        this group was made (an inbox restarted in between) is named too."""
        if self.orphan:
            self.hand_over()

    def hand_over(self):
        if self.entry.get("project"):
            write_request(self.home, self.entry["project"], "answer", ("%s / %s" % (
                Path(self.entry["folder"]).name, ", ".join(Path(n).stem for n in self.entry["rounds"])))[:MAX_REF],
                ANSWER_TEXT)
            self.handed = True

    def view(self):
        data = _Rounds.view(self)
        data.update(inbox=True, held=not self.writable, orphan=self.orphan)
        return data


VENV = "it runs in a virtual environment; start the inbox with a Python installed outside one"


def python_key(exe, roots):
    """inbox.json's python on Windows (AD-44): exe, the inbox's own interpreter, when the mod may start it in every
    session; else None, and the key is left out. A drive-absolute .exe with no ':' past its drive (no stream), not a
    venv's (its .pth files would run), under no project root, and passing oslayer's ACL check last, as it is the
    slow one. A key left out says why on stderr (the inbox's log), in fixed words: the mod then asks the user to run
    `signoff inbox open`, which would not help."""
    def left_out(why):
        print("signoff inbox: python left out of inbox.json, so sessions start nothing on Windows: " + why,
              file=sys.stderr, flush=True)

    if not (re.match(r"[A-Za-z]:\\", exe) and "/" not in exe and ":" not in exe[2:] and exe.lower().endswith(".exe")
            and not re.search(r"\\\.\.?(\\|$)", exe)):  # a . or .. segment could step out of a checked folder
        return left_out("its path is not a plain drive path to an .exe")
    if sys.prefix != sys.base_prefix:
        return left_out(VENV)
    key = exe.lower()
    for root in roots:
        root = root.replace("/", "\\").rstrip("\\").lower()
        if key.startswith(root + "\\"):
            return left_out("it lies inside a project; start the inbox with a Python installed outside projects")
    problem = oslayer.python_problem(exe)
    if problem is not None and problem.endswith("holds a pyvenv.cfg"):  # a venv's python under -S (prefix check blind)
        return left_out(VENV)
    if problem is not None:
        return left_out("its file or a folder above it can be changed by another user")
    return exe


def _connect(path, timeout):
    """A client of the control socket, the connect bounded by timeout: Python's own on macOS and Linux, oslayer's on
    Windows, where Python has no AF_UNIX. A refused connect is ConnectionRefusedError on both."""
    if sys.platform == "win32":
        return oslayer.connect(str(path), timeout)
    s = socket.socket(socket.AF_UNIX)
    try:
        s.settimeout(timeout)
        s.connect(str(path))
    except BaseException:
        s.close()
        raise
    return s


def _control_socket(path):
    """The inbox's control socket: a Unix socket, 0600 in the 0700 home; on Windows an AF_UNIX socket whose file's
    own DACL oslayer reads back. Whoever can open it may ask for a start link; TCP never hands one out."""
    if len(os.fsencode(str(path))) > MAX_SOCKET_PATH:
        raise DecisionsError("%s is too long for a Unix socket (at most %d bytes); use a shorter Signoff home"
                             % (path, MAX_SOCKET_PATH))
    try:
        st = os.lstat(str(path))
    except FileNotFoundError:
        st = None
    if st is not None:
        # On Windows the socket file reads through lstat as a regular file: its reparse tag says what it is.
        if not (getattr(st, "st_reparse_tag", None) == oslayer.SOCKET_TAG if sys.platform == "win32"
                else stat.S_ISSOCK(st.st_mode)):
            raise DecisionsError("%s is there and is not the inbox's socket; move it away" % path)
        try:
            _connect(path, 2).close()
        except ConnectionRefusedError:
            # The one file Signoff removes: its own socket, in its own home, left by an inbox that is gone. This
            # inbox holds inbox.lock, and nothing listens on it. Any other error stops the inbox, removing nothing.
            os.unlink(str(path))
        else:
            raise DecisionsError("something listens on %s already" % path)
    if sys.platform == "win32":
        try:
            return oslayer.listen(str(path))
        except oslayer.Refused as e:
            raise DecisionsError(str(e))
    sock = socket.socket(socket.AF_UNIX)
    try:
        old = os.umask(0o077)
        try:
            sock.bind(str(path))
        finally:
            os.umask(old)
        os.chmod(str(path), 0o600)
        sock.listen(8)
    except BaseException:
        sock.close()
        raise
    return sock


STOPPING = "the inbox is stopping"  # the control socket's reply to a request taken just before a stop


def inbox_request(home, op, timeout=5.0, **fields):
    """Ask the running inbox over its control socket: "open" gives {"link": a new start link}, "stop" ends it;
    "rows" (with project=<id>) gives the mod's panel list, and "open" with its run, round, item and inbox numbers
    opens one of its rows. OSError when no inbox answers."""
    with _connect(Path(home) / "inbox.sock", timeout) as s:
        s.sendall((json.dumps(dict(fields, op=op)) + "\n").encode("utf-8"))
        line = s.makefile("rb").readline(65536)
    try:
        reply = json_loads(line.decode("utf-8"))
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise ConnectionError("the inbox gave no answer")
    return reply


class InboxServer(_Server):
    """The inbox (`signoff inbox serve`): one page with what waits on the user in every project: the open rounds of
    the runs in the registry, and the todo items marked (waiting on you: ...); then each project's open todo items.
    One per Signoff home, decided by inbox.lock. Start links come only from the control socket; each opens its own
    page token, and a second use of one closes only that pair. Answers go through the run's own checks and writer."""
    inbox = True
    rounds = ()

    def __init__(self, home, port=0):
        home = Path(home)
        if not home.is_absolute():
            raise DecisionsError("the Signoff home %s is not an absolute path" % home)
        # Before the home and inbox.lock are made: a page that cannot be put together must not turn the inbox on.
        self.page = page_source()
        home.mkdir(parents=True, mode=0o700, exist_ok=True)
        if oslayer:  # Windows: no getuid or chmod there
            refused = oslayer.check_home(str(home))
            if refused:
                raise DecisionsError(refused)
        else:
            st = os.lstat(str(home))
            if stat.S_ISLNK(st.st_mode) or st.st_uid != os.getuid():
                raise DecisionsError("%s is a link or is not yours; the inbox keeps its socket only in a folder of "
                                     "your own" % home)
            os.chmod(str(home), 0o700)  # one that already was there, made by hand, may be open to others
        self.home, self.held, self.control = home, None, None
        self.scan_lock, self.closed = threading.RLock(), threading.Event()
        self.stopping = False  # set by a stop, before its answer: no link from then on
        self.state = self.written = self.state_failed = None  # the count now, and the one state.json last got
        self.backs = 0  # rises of the count the user's own Back made, in state.json: a reader does not notify them
        # Before inbox.lock is made: it turns runs and hooks to the inbox's ways for good, and no inbox would run.
        if port and port_in_use(port):
            raise taken_port(port)
        # A run looks at inbox.lock by taking it for a moment, so a held lock is tried for a while before giving up.
        for wait in (0.05,) * 12 + (None,):
            self.held = try_lock(home / "inbox.lock")
            if self.held is not None:
                break
            if wait is None:
                raise DecisionsError("another inbox is already running for %s" % home)
            time.sleep(wait)
        try:
            self.pairs = {}  # start token -> {page token (None once the pair is closed), made or last used at, used,
            # the path after the page token its first use goes to}
            self.groups, self.group_index, self.sent, self.failed, self.todo_cache = [], {}, {}, {}, {}
            # A group's number is never reused while this inbox lives, but a restart numbers the runs anew: rows
            # gives this number with them and an open's target sends it back, so an old row opens the list.
            self.number = secrets.randbelow(MAX_NUMBER - 1) + 1
            self.done_cache = {}  # answers path -> (stat key, whether it says done), for the orphan look
            self.listings = {}  # folder -> (its time, when listed, the names recent then): see _recent_files
            self.parked = {}  # parked.json's rounds as of the last look: real path -> parked at
            # Each project's last past-decisions page, for its pictures and boards by number; one built at a time.
            self.histories, self.history_lock = {}, threading.Lock()
            self.round_locks = _RoundLocks()
            self.control = _control_socket(home / "inbox.sock")
            self._listen(port)
            info = {"schema": 1, "server_id": secrets.token_hex(16), "port": self.server_address[1],
                    # version: the plugin's that started it, so a newer session's mod can tell it is older.
                    "control": str(home / "inbox.sock"), "version": plugin_version()}
            # python: on Windows, what the mod starts (AD-44); nothing reads it elsewhere.
            if sys.platform == "win32":
                python = python_key(sys.executable, [p["root"] for p in self._projects().values()])
                if python:
                    info["python"] = python
            write_atomic(home / "inbox.json", json.dumps(info, indent=2) + "\n")
        except BaseException:
            self.close()
            raise
        threading.Thread(target=self.serve_control, daemon=True).start()
        self.refresh_state()
        threading.Thread(target=self._watch_state, daemon=True).start()

    def refresh_state(self, back=False):
        """Count the rows of Waiting on you, as the list page shows them, and write state.json when the count
        changed: the one number for the tab title and later the shell, the push and the phone. Numbers, project ids
        and monograms only: no title, path, todo text or token. With back (a Back just written), a rise of the count
        adds one to backs in the same write."""
        doing = "count what waits"
        try:
            with self.scan_lock:  # view() takes it too; close() waits for it. After close() no count is made, and
                # a page's look locks nothing (see _scan).
                if self.closed.is_set():
                    return
                # The plugin's mod cannot flock, and a dead inbox changes no file: inbox.lock's time is its sign of
                # life. Under scan_lock, so no touch comes after close().
                try:
                    os.utime(str(self.home / "inbox.lock"))
                except OSError:
                    pass  # the mod then shows no count, the safe side
                rows = self.view()["waiting"]
                projects = {}
                for w in rows:  # a run outside any project has no id: it counts under its monogram
                    p = projects.setdefault((w["project"], w["mono"]), {"id": w["project"], "monogram": w["mono"],
                                                                        "waiting": 0})
                    p["waiting"] += 1
                if back and self.state and len(rows) > self.state["waiting"]:
                    self.backs += 1
                counted = {"schema": 1, "waiting": len(rows), "projects": list(projects.values()), "backs": self.backs}
                if not self.state or dict(self.state, at=None) != dict(counted, at=None):
                    self.state = dict(counted, at=utc_now())  # the route serves it even when the write fails
                if self.state is self.written:
                    return
                doing = "write state.json"
                write_atomic(self.home / "state.json", json.dumps(self.state, indent=2) + "\n")
                self.written, self.state_failed = self.state, None
        except Exception as e:  # the next look tries again; said once per kind, and never the details
            why = "could not %s (%s)" % (doing, type(e).__name__)
            if why != self.state_failed:
                self.state_failed = why
                print("signoff inbox: " + why, file=sys.stderr, flush=True)

    def _watch_state(self):
        while not self.closed.wait(STATE_EVERY):
            self.refresh_state()

    def close(self):
        self.closed.set()
        with self.scan_lock:  # a look in progress ends first; a later one locks nothing (see _scan)
            for g in getattr(self, "groups", ()):
                if g:
                    g.release()
        self.close_control()
        if getattr(self, "socket", None) is not None:
            self.server_close()
        if self.held is not None:
            unlock(self.held)
            self.held = None

    def close_control(self):
        if self.control is not None:
            if sys.platform != "win32":  # on Windows the close alone frees the accept (test_oslayer.py::Socket)
                try:  # on Linux, close() alone leaves the socket listening while serve_control waits in accept()
                    self.control.shutdown(socket.SHUT_RDWR)
                except OSError:  # macOS: a listening socket is not connected
                    pass
            self.control.close()  # a second close does nothing

    def new_pair(self, to=""):
        """A new start link and the page token it opens; its first use goes to `to` under that token."""
        start, now = secrets.token_urlsafe(32), time.monotonic()
        with self.lock:
            for key, pair in list(self.pairs.items()):  # closed and stale pairs go, so the list stays short
                if not pair["page"] or now - pair["at"] > (PAGE_IDLE if pair["used"] else START_TTL):
                    del self.pairs[key]
            self.pairs[start] = {"page": secrets.token_urlsafe(32), "at": now, "used": False, "to": to}
        return "http://%s/b/%s/" % (self.host, start)

    def use_start(self, given):
        """A start link's visit: the path (page token first) it goes to the first time, "" once it was used or has
        expired (the pair is closed from then on), None for no such link."""
        with self.lock:
            for start, pair in self.pairs.items():
                if secrets.compare_digest(given, start.encode()):
                    if pair["used"] or time.monotonic() - pair["at"] > START_TTL:
                        pair["page"] = None
                        return ""
                    pair["used"], pair["at"] = True, time.monotonic()
                    return pair["page"] + "/" + pair["to"]
        return None

    def rows(self, project):
        """The mod's panel list for one project id: each open round of its live runs and orphan groups, oldest run
        first, by its run's number (run/<n>/) and its index there, with the items not decided yet by index. Titles
        are the decisions file's own, one line each, capped, with the project's folder and the user's home replaced
        (a URL in them stays); at most MAX_ROWS rounds and items in all, so the reply fits the control socket's line,
        and `more` counts the rest."""
        rounds, left, more, seen = [], MAX_ROWS, 0, set()
        with self.scan_lock:
            if self.closed.is_set():
                return {"rounds": [], "more": 0, "inbox": self.number}
            self._scan()
            for n, g in sorted([(n, g) for n, g in enumerate(self.groups) if g], key=lambda x: x[1].entry["started"]):
                if g.entry.get("project") != project:
                    continue
                with g.lock:
                    for ri, r in enumerate(g.rounds):
                        if r.finished or str(r.path) in self.parked or str(r.path) in seen:  # what waits, once
                            continue
                        seen.add(str(r.path))
                        saved = (r.saved or {}).get("answers", {})
                        items = [(k, it["title"]) for k, it in enumerate(r.decisions["items"])
                                 if not _decided(saved.get(it["id"]), it)]
                        if left < 1:
                            more += 1 + len(items)
                            continue
                        shown = items[:left - 1]
                        more += len(items) - len(shown)
                        left -= 1 + len(shown)
                        # item: what the round's row opens, its first item not decided, else its last, whose Focus
                        # shows the round's tail (Accept, Done) under it.
                        rounds.append({"run": n, "round": ri, "title": _one_line(_unpathed(
                            g.folder, g.name, r.decisions.get("tab") or r.decisions["title"]), MAX_PANEL_TEXT),
                            "item": items[0][0] if items else len(r.decisions["items"]) - 1, "items": [
                            {"item": k, "title": _one_line(_unpathed(g.folder, g.name, t), MAX_PANEL_TEXT)}
                            for k, t in shown]})
        return {"rounds": rounds, "more": more, "inbox": self.number}

    def _look(self):
        with self.scan_lock:
            if not self.closed.is_set():
                self._scan()

    def open_target(self, run, ri, k, number):
        """A start link: to item k of round ri in Focus on run/<run>/, the numbers a rows reply gave, while that
        round is open there and number is this inbox's own; else the list. The server maps the index to the item's
        id; the client sends no text."""
        to = ""
        if number == self.number:
            with self.scan_lock:  # the look lets go of a run that ended since
                if not self.closed.is_set():
                    self._scan()
                    g = self.groups[run] if run < len(self.groups) else None
                    if g:
                        with g.lock:
                            r = g.rounds[ri] if ri < len(g.rounds) else None
                            if r and not r.finished and k < len(r.decisions["items"]):
                                to = "run/%d/#focus=%d/%s" % (run, ri, r.decisions["items"][k]["id"])
        return self.new_pair(to)

    def page_for(self, given):
        now = time.monotonic()
        with self.lock:
            for pair in self.pairs.values():
                if pair["used"] and pair["page"] and secrets.compare_digest(given, pair["page"].encode()):
                    if now - pair["at"] > PAGE_IDLE:
                        pair["page"] = None
                        return False
                    pair["at"] = now
                    return True
        return False

    def board_for(self, given):
        for g in list(self.groups) + list(self.histories.values()):
            if g and secrets.compare_digest(given, g.board_token.encode()):
                return g
        return None

    def rounds_at(self, rest):
        h = HISTORY_ROUTE.fullmatch(rest)
        if h:  # the page is built anew on each load; its pictures come from the last one built
            return (self.history(h.group(1)) if h.group(2) == "" else self.histories.get(h.group(1))), h.group(2)
        m = RUN_ROUTE.fullmatch(rest)
        if not m:
            return self, rest
        n = int(m.group(1))
        return (self.groups[n] if n < len(self.groups) else None), m.group(2)

    def history(self, pid):
        """A project's past-decisions page: every round under each decisions folder its runs used, and the default
        one. A decisions folder is the parent of a runs/ entry's topic folder, strictly inside the project's root;
        the newest MAX_HISTORY_RUNS files of runs/ are read, of any age. None for a project the hooks did not note."""
        p = self._projects().get(pid)
        if p is None:
            return None
        root = os.path.realpath(p["root"])
        folders, found = [os.path.join(root, DEFAULT_FOLDER)], []
        try:
            for e in os.scandir(str(self.home / "runs")):
                if e.name.endswith(".json") and not e.name.startswith("."):
                    found.append((_mtime(Path(e.path)) or 0, e.path))
        except OSError:
            pass
        for _, path in sorted(found, reverse=True)[:MAX_HISTORY_RUNS]:
            e = _read_json(Path(path))
            if _entry_ok(e) and e["project"] == pid:
                folders.append(os.path.dirname(e["folder"]))
        # Each folder resolved once, kept only strictly inside the root (the default one too: it may be a link), and
        # listed by path, so the folder that lists a topic two of them reach is always the same one.
        bases = sorted({Path(b) for b in map(os.path.realpath, folders) if b.startswith(root + os.sep)})
        with self.history_lock:  # one listing built at a time, however many tabs load it
            h, old = _History(), self.histories.get(pid)
            h.inbox = True
            # The project's board token and numbers stay, so an older tab's pictures and boards still load as they
            # were listed; a file gone or changed since is read as it is now, with the same checks.
            h.board_token, h.pictures, h.boards, h.numbers = ((old.board_token, old.pictures, old.boards, old.numbers)
                                                             if old else (None, [], [[]], {}))
            try:
                for b in bases:  # a link loop fails here on every Python (resolve() raises RuntimeError before 3.13)
                    if os.path.lexists(str(b)):
                        os.stat(str(b))
                h._list(p["name"], bases)
            except (OSError, RuntimeError) as e:  # a folder it may not read: the page is not there, the inbox goes on
                # RuntimeError: a link loop swapped in after the stat above still reaches resolve() (before 3.13).
                why = "a link loop" if isinstance(e, RuntimeError) else e.strerror or e
                print("signoff inbox: cannot list the past decisions of %s (%s)" % (p["name"], why),
                      file=sys.stderr, flush=True)
                return None
            self.histories[pid] = h
        return h

    def picture(self, n):
        return None

    def serve_control(self):
        """Answer the control socket until it is closed, each connection on its own thread, so a client that sends
        slowly holds up no other. Any accept error ends it: on Windows the accept and the hand-over to Python are
        oslayer's, and a loop on a closed socket would spin."""
        while True:
            try:
                conn, _ = self.control.accept()
            except Exception:
                return
            threading.Thread(target=self._control_request, args=(conn,), daemon=True).start()

    def _control_request(self, conn):
        """One JSON line in, one out, within 5 seconds all told."""
        with conn:
            op, req, deadline, data = None, None, time.monotonic() + 5, b""
            try:
                while b"\n" not in data and len(data) <= MAX_CONTROL:
                    conn.settimeout(max(0.01, deadline - time.monotonic()))
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                if len(data) <= MAX_CONTROL:
                    req = json_loads(data.split(b"\n")[0].decode("utf-8"))
                    op = req.get("op") if isinstance(req, dict) else None
            except (OSError, ValueError, RecursionError):
                pass
            if self.stopping:  # a request taken before the stop closed the socket: a link would die at once
                reply = {"error": STOPPING}
            elif op == "stop":
                # The socket closes before the answer, so a client asking after it finds no inbox and starts one.
                self.stopping = True
                self.close_control()
                reply = {"ok": True}
            elif op == "open" and not any(k in req for k in TARGET):  # a plain open ignores keys it does not know
                reply = {"link": self.new_pair()}
            elif op == "open":
                target = [req.get(k) for k in TARGET]
                reply = ({"link": self.open_target(*target)} if "offer" not in req and all(map(_whole, target))
                         else {"error": "open takes run, round, item and inbox as whole numbers, all four or none"})
            elif op == "rows":
                project = req.get("project")
                reply = (self.rows(project) if isinstance(project, str) and HEX16.fullmatch(project)
                         else {"error": "rows needs a project id"})
            else:
                reply = {"error": 'unknown request; send {"op": "open"}, {"op": "stop"}, '
                                  '{"op": "rows", "project": <id>}, or {"op": "open", '
                                  '"run": <n>, "round": <n>, "item": <n>, "inbox": <n>}'}
            try:
                conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
            except OSError:
                pass
        if op == "stop":
            self.shutdown()  # this thread is not the one serve_forever runs on

    def handle_error(self, request, client_address):
        # The default prints a traceback to the log; a request's details have no place there.
        print("signoff inbox: a request failed (%s)" % sys.exc_info()[0].__name__, file=sys.stderr, flush=True)

    def _projects(self):
        found = {}
        folder = self.home / "projects"
        for path in sorted(folder.glob("[!.]*.json")) if folder.is_dir() else ():
            p = _read_json(path)
            if (p and p.get("schema") == 1 and p.get("id") == path.stem and isinstance(p.get("root"), str)
                    and os.path.isabs(p["root"]) and isinstance(p.get("name"), str)):
                found[p["id"]] = p
        return found

    def _recent_files(self, folder, max_age):
        """The files of folder (not .tmp-* or another dot name, .json) under max_age old, by name. runs/, sessions/
        and requests/ are never pruned, so a listing grows with them: a folder whose time stayed since its last
        listing is not listed again, only the names recent then are looked at. A file made, renamed in or removed
        changes the folder's time (write_atomic renames). It is listed again LIST_AGAIN seconds on, to see an old
        file touched back (a waiter's entry), while that listing was within 2 seconds of the folder's time (a coarse
        clock gives a write just after it the same time), and when the clock went back."""
        now = time.time()
        try:
            stamp = folder.stat().st_mtime_ns
        except OSError:
            return []
        known = self.listings.get(folder)
        if known and known[0] == stamp and known[1] - stamp / 1e9 >= 2 and 0 <= now - known[1] < LIST_AGAIN:
            names, listed = known[2], known[1]
        else:
            names, listed = sorted(p.name for p in folder.glob("[!.]*.json")), now
        names = [n for n in names if _recent(folder / n, max_age)]
        self.listings[folder] = (stamp, listed, names)
        return [folder / n for n in names]

    def _sessions(self):
        """The hooks' session files, recent and well formed ones only."""
        found = []
        for path in self._recent_files(self.home / "sessions", SESSIONS_MAX_AGE):
            s = _read_json(path, 4096)
            if (s and s.get("schema") == 1 and isinstance(s.get("project"), str) and isinstance(s.get("state"), str)
                    and isinstance(s.get("at"), str) and SAVED_PATTERN.fullmatch(s["at"])
                    and isinstance(s.get("session"), str)):
                found.append(s)
        return found

    @staticmethod
    def _live(sessions, projects):
        """Rows for the live sessions (not ended, their Claude Code process there): (waiting, idle). Waiting is one
        that said it waits on the user, oldest first; idle is one whose turn ended IDLE_AFTER seconds ago or more
        and that does not wait. `attach` is the session id's first 8 hex digits, for a background session only:
        `claude attach` reaches no other (CLI 2.1.319)."""
        waiting, idle, now = [], [], time.time()
        # shortcut: on POSIX a live pid is taken as the session's (Windows compares `at` with the process's start); a
        # session killed while it waited, its pid reused, stays a counted row until its file is SESSIONS_MAX_AGE old.
        for s in sessions:
            p, pid = projects.get(s["project"]), s.get("pid")
            if not p or s["state"] == "ended" or type(pid) is not int or pid <= 0 or not _alive(pid, s["at"]):
                continue
            short = s["session"][:8]
            row = dict(_who(s["project"], p["name"]),
                       attach=short if s.get("bg") is True and re.fullmatch(r"[0-9a-f]{8}", short) else None)
            stamp = s.get("waiting_at")
            if s.get("waiting") == "permission":
                if isinstance(stamp, str) and _epoch(stamp) is not None:
                    waiting.append(dict(row, kind="session", since=stamp))
            elif s["state"] == "idle" and (_epoch(s["at"]) or now) <= now - IDLE_AFTER:
                idle.append(dict(row, since=s["at"]))
        return sorted(waiting, key=lambda r: r["since"]), sorted(idle, key=lambda r: r["since"])

    def _todos(self, path):
        try:
            st = path.stat()
        except OSError:
            return [], "cannot be read"
        key = (st.st_mtime_ns, st.st_size)
        cached = self.todo_cache.get(path)
        if not cached or cached[0] != key:
            cached = self.todo_cache[path] = (key, read_todo_file(path))
        return cached[1]

    def add_prefs(self, raw):
        """The theme the user kept in the picker: prefs.json in the home, which every page reads. Every value comes
        from a closed list, so no text of the request reaches the file or a page. A body without density keeps the
        stored one, and likewise a body without sort; a body of only density and/or sort keeps the stored theme and
        palette. Returns (status, body)."""
        try:
            body = json_loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return 400, b"bad request: not JSON\n"
        if (not isinstance(body, dict) or not body or not set(body) <= {"theme", "palette", "density", "sort"}
                or ("theme" in body) != ("palette" in body)
                or body.get("theme", THEMES[0]) not in THEMES or body.get("palette", PALETTES[0]) not in PALETTES
                or body.get("density", DENSITIES[0]) not in DENSITIES or body.get("sort", SORTS[0]) not in SORTS):
            return 400, ('bad request: send "theme" with "palette", and/or "density" and "sort"; theme one of %s, '
                         'palette one of %s, density one of %s, sort one of %s\n'
                         % ("|".join(THEMES), "|".join(PALETTES), "|".join(DENSITIES), "|".join(SORTS))).encode("utf-8")
        prefs = dict(read_prefs(self.home), **body, schema=1, at=utc_now())
        try:
            write_atomic(self.home / "prefs.json", json.dumps(prefs, indent=2) + "\n")
        except OSError as e:
            return 500, ("could not write prefs.json (%s)\n" % (e.strerror or type(e).__name__)).encode("utf-8")
        return 200, b'{"ok": true}'

    def _requests(self, project):
        """(kind, ref) -> the project's recent requests on that todo item, oldest first: text, at, and done once the
        agent wrote <id>.done. shortcut: each look reads up to MAX_SHOWN_REQUESTS small files per project; cache
        them by id (they never change) if a project gathers many."""
        folder = self.home / "requests" / project
        recent = sorted(((_mtime(p) or 0, p) for p in self._recent_files(folder, RUNS_MAX_AGE)
                         if HEX16.fullmatch(p.stem)), reverse=True)
        found = {}
        for _, path in recent[:MAX_SHOWN_REQUESTS]:
            r = read_request(path)
            if r:
                found.setdefault((r["kind"], r["ref"]), []).append({"text": r["text"], "at": r["at"],
                                                                    "done": path.with_suffix(".done").exists()})
        for shown in found.values():
            shown.sort(key=lambda r: r["at"])
        return found

    def add_request(self, raw):
        """A message on an open todo item, or Later on one marked waiting, from the list page:
        requests/<project>/<id>.json in the home, for the project's session (its mod, or the next SessionStart
        hook). The todo file is never written. The text of Later is the server's own. Returns (status, body)."""
        try:
            body = json_loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return 400, b"bad request: not JSON\n"
        shape = sorted(body) if isinstance(body, dict) and all(isinstance(v, str) for v in body.values()) else None
        kind = "later" if shape == ["kind", "project", "ref"] and body["kind"] == "later" else "todo"
        if kind == "todo" and shape != ["project", "ref", "text"]:
            return 400, (b'bad request: send {"project", "ref", "text"}, or {"kind": "later", "project", "ref"}, '
                         b'as strings\n')
        text = body["text"].strip() if kind == "todo" else LATER_TEXT
        if kind == "todo" and (not text or len(text) > MAX_REQUEST_TEXT or not _typed_line(text)):
            return 400, b"bad request: a message is one line of 1 to 1000 characters\n"
        with self.scan_lock:  # _projects and the todo cache, as a look uses them
            p = self._projects().get(body["project"]) if HEX16.fullmatch(body["project"]) else None
            if p is None:
                return 404, b"no such project\n"
            # Any open item of a chain takes a message, its steps too; Later only one marked waiting.
            path = project_todo(p)[0]
            key = "waits" if kind == "later" else "refs"
            refs = {r for t in (self._todos(path)[0] if path else []) for r in t[key]}
            if body["ref"] not in refs:
                return 409, (b"that todo item no longer waits on you; reload the page\n" if kind == "later"
                             else b"that todo item is no longer open; reload the page\n")
            try:
                r = write_request(self.home, p["id"], kind, body["ref"], text)
            except OSError as e:
                return 500, ("could not write the request (%s)\n" % (e.strerror or type(e).__name__)).encode("utf-8")
        return 200, json.dumps({"ok": True, "id": r["id"], "at": r["at"]}).encode("utf-8")

    def _parked_file(self):
        """parked.json as the inbox writes it ({schema: 1, rounds: [{path, at, back?}]}), {} when absent, None when it
        is anything else: a link, not that JSON, or over MAX_PARKED_FILE bytes."""
        try:
            data = _json_object(read_regular(self.home / "parked.json", MAX_PARKED_FILE, nofollow=True))
        except FileNotFoundError:
            return {}
        except OSError:  # a link (ELOOP), a folder, a FIFO, too large
            return None
        rounds = data.get("rounds") if data else None
        ok = (data is not None and data.get("schema") == 1 and isinstance(rounds, list) and all(
            isinstance(e, dict) and isinstance(e.get("path"), str) and isinstance(e.get("at"), str)
            and isinstance(e.get("back", ""), str) for e in rounds))
        return data if ok else None

    def _read_parked(self, projects):
        """The rounds parked.json names that may be parked: an absolute real path with no control character, a round
        file's name (not an answers or outcome file), inside a known project's root, each as (at, back, project id);
        back is None while it is parked. Whether the file is there, the user's own and still open is the orphan
        look's (_open_round)."""
        # Read at each look: measured under 0.1 ms for one entry, about 2 ms of an 8 ms look for MAX_PARKED.
        data = self._parked_file() or {}
        roots = None
        found = {}
        for e in data.get("rounds", ())[:MAX_PARKED]:
            p = e["path"]
            if (p in found or not os.path.isabs(p) or CONTROL_CHARS.search(p) or not p.endswith(".json")
                    or p.endswith((".answers.json", ".outcome.json")) or os.path.basename(p).startswith(".")):
                continue
            try:
                if os.path.realpath(p) != p:  # a link on the way could lead out of the project
                    continue
            except (OSError, ValueError):
                continue
            if roots is None:  # read only when something is parked
                roots = _roots(projects)
            pid = _project_in(p, roots)
            if pid is not None:
                found[p] = (e["at"] if SAVED_PATTERN.fullmatch(e["at"]) else None, _put_back(e, _mtime(Path(p))), pid)
        return found

    def park(self, raw):
        """Park or Back from the list page: {run, round, park}, the numbers of a round the list shows now. The server
        maps them to the round file's real path and keeps it in parked.json in the home, with the time; the round's
        files, its lock and its run are left as they were. Returns (status, body)."""
        try:
            body = json_loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return 400, b"bad request: not JSON\n"
        if (not isinstance(body, dict) or sorted(body) != ["park", "round", "run"] or not _whole(body["run"])
                or not _whole(body["round"]) or type(body["park"]) is not bool):
            return 400, b'bad request: send {"run": <n>, "round": <n>, "park": true or false}\n'
        with self.scan_lock:  # the look, and parked.json's read and write, one request at a time
            if self.closed.is_set():
                return 409, b"the inbox is stopping\n"
            projects = self._scan()
            g = self.groups[body["run"]] if body["run"] < len(self.groups) else None
            r = g.rounds[body["round"]] if g and body["round"] < len(g.rounds) else None
            if r is None or r.finished:
                return 409, b"that round is no longer open here; reload the page\n"
            if body["park"] and _project_in(str(r.path), _roots(projects)) is None:  # a look would drop the entry
                return 409, b"that round is in no project the inbox knows, so it cannot be parked\n"
            data = self._parked_file()
            if data is None:
                return 409, b"parked.json in the Signoff home is not the inbox's; move it away\n"
            # A write drops what no look would show: rounds done or gone, or put back (or written anew since their
            # Park) over RUNS_MAX_AGE ago. The look itself never writes.
            rounds = [e for e in data.get("rounds", []) if self._parked_still(e)]
            path = str(r.path)
            mtime = _mtime(r.path)  # this round's file, so a round written at its path later is not parked
            # Parked while it has no back time (_put_back). Back keeps the entry and adds one: a round no live run
            # lists then waits as a Run ended row for RUNS_MAX_AGE after it; a Park again takes it off.
            entry = next((e for e in rounds if e["path"] == path), None)
            if body["park"] == (entry is not None and _put_back(entry, mtime) is None):
                return 200, b'{"ok": true}'  # as asked already: nothing to write
            now = utc_now()
            stamp = {"mtime": mtime} if mtime is not None else {}
            if entry is None:
                rounds = rounds + [dict({"path": path, "at": now}, **stamp)]
            else:
                kept = {k: v for k, v in entry.items() if k != "back"}
                rounds = [(dict(kept, at=now, **stamp) if body["park"] else dict(entry, back=now)) if e is entry
                          else e for e in rounds]
            text = json.dumps(dict(data, schema=1, rounds=rounds), indent=2) + "\n"
            # Back adds no entry, so only the size can refuse it.
            if len(rounds) > MAX_PARKED and entry is None or len(text) > MAX_PARKED_FILE:
                return 409, b"parked.json is full; move it out of the Signoff home to start over\n"
            try:
                write_atomic(self.home / "parked.json", text)
            except OSError as e:
                return 500, ("could not write parked.json (%s)\n" % (e.strerror or type(e).__name__)).encode("utf-8")
            self.refresh_state(back=not body["park"])  # the count now: the page that sent this reloads to it
        return 200, b'{"ok": true}'

    def _sent(self, g, r):
        """Keep a round that left the list for Answered: done, or withdrawn (closed by its outcome file alone; not a
        plan review's, which Signoff itself closes when the next plan replaces it)."""
        withdrawn = not r.finished
        if withdrawn and g.entry.get("mode") == "plan":
            return
        if withdrawn and not os.path.exists(self._outcome_path(r.answers_path)):  # False for a folder it cannot read
            return
        saved = utc_now() if withdrawn else r.saved_at
        if saved:
            self.sent[str(r.answers_path)] = dict(_who(g.entry.get("project"), g.name), title=r.decisions["title"],
                                                  saved=saved, withdrawn=withdrawn)

    @staticmethod
    def _outcome_path(answers):
        answers = Path(answers)
        return answers.with_name(answers.name[:-len(".answers.json")] + ".outcome.json")

    def _outcome_line(self, answers, s):
        """The line of a sent round's outcome file as the list shows it, "" when there is none to read. The agent
        writes it after the answers, so it is read at each view; an older one is of a withdrawal before them."""
        path = self._outcome_path(answers)
        try:
            # Never through a link: it could lead out of the project. `saved` has whole seconds.
            if path.is_symlink() or not s["withdrawn"] and int(path.stat().st_mtime) < _epoch(s["saved"]):
                return ""
            line = load_outcome(path)["line"]
        except (OSError, ValueError, RecursionError):
            return ""
        return _one_line(_unpathed(path.parent, s["name"], line), MAX_OUTCOME_LINE)

    def _parked_still(self, e):
        """Whether a Park or a Back keeps a parked.json entry: it goes only when its round is closed or gone for
        sure: done, put back over RUNS_MAX_AGE ago (a file written since its Park counts as put back then), or its
        file missing from a folder that is there and readable. A file it cannot reach now stays."""
        p = e["path"]
        if not os.path.isabs(p) or CONTROL_CHARS.search(p):
            return False
        path = Path(p)
        try:
            mtime = path.stat().st_mtime_ns
        except FileNotFoundError:  # a folder away (a branch switch, a disk) may come back with the round
            if os.path.isdir(path.parent) and os.access(str(path.parent), os.R_OK | os.X_OK):
                return False
            mtime = None
        except OSError:
            mtime = None
        back = _put_back(e, mtime)
        if back is not None and time.time() - (_epoch(back) or 0) > RUNS_MAX_AGE:
            return False
        return mtime is None or self._open_round(path)

    def _open_round(self, path):
        """Whether a round file is there with no outcome file and no answers file that says done: an orphan round
        needs all three before the inbox reads it in (AD-24)."""
        try:
            st = path.stat()
        except OSError:
            return False
        # The user's own file only: a folder gone and made again by another user in a shared place gets no answers.
        if not stat.S_ISREG(st.st_mode) or not (oslayer.owned(str(path)) if oslayer else st.st_uid == os.getuid()) \
                or path.with_name(path.stem + ".outcome.json").exists():
            return False
        answers = answers_path_for(path)
        try:
            st = answers.stat()
        except OSError:
            return True
        # shortcut: the cache keeps every answers path the look met while the inbox lives; prune it if a home
        # gathers thousands of runs.
        k = (st.st_mtime_ns, st.st_size)
        if self.done_cache.get(answers, (None,))[0] != k:
            data = _json_object(_read_file(answers, MAX_ROUND_BODY))
            self.done_cache[answers] = (k, bool(data) and data.get("done") is True)
        return not self.done_cache[answers][1]

    def _scan(self):
        """Match the groups to the runs that live now: a new run's rounds are read in (and locked), a run that ended
        or died lets go of its rounds' locks. Orphan rounds (AD-24: open, listed by a recent project run that is gone,
        no plan review's, and by no live run) stay in the group they were in, else go in a group of the newest gone run listing them;
        a parked round no recent run lists is an orphan round of its own. Returns the projects."""
        live, gone = {}, []  # (folder, rounds) -> the live runs on them, oldest first; the project runs gone
        planned = set()  # (folder, round) of the plan reviews gone: the mod's wake is their only way back
        for path in self._recent_files(self.home / "runs", RUNS_MAX_AGE):
            e = _read_json(path)
            if not _entry_ok(e):
                continue
            # shortcut: on POSIX a live pid is taken as the run's (Windows compares `started` with the process's
            # start); a pid reused by another process keeps a killed run listed until its entry is RUNS_MAX_AGE old.
            if "ended" not in e and _alive(e["pid"], e["started"]):
                live.setdefault((e["folder"], tuple(e["rounds"])), []).append(e)
            elif e["project"] is not None and e.get("mode") == "plan":
                planned.update((e["folder"], n) for n in e["rounds"])
            elif e["project"] is not None:
                gone.append(e)
        for runs in live.values():
            runs.sort(key=lambda e: e["started"])
        listed = {(f, n) for f, names in live for n in names}
        owner = {}  # (folder, round) of each orphan round -> the newest gone run that lists it
        for e in sorted(gone, key=lambda e: e["started"]):
            for n in e["rounds"]:
                if (e["folder"], n) not in listed and self._open_round(Path(e["folder"]) / n):
                    owner[e["folder"], n] = e
        projects = self._projects()
        parked = self._read_parked(projects)
        self.parked = {p: at for p, (at, back, _) in parked.items() if back is None}
        for p, (at, back, pid) in sorted(parked.items()):
            f, n = os.path.split(p)
            # A parked round stays until Back, also when no recent run lists it: an orphan of its own, by its path.
            # Put back, it waits as one for RUNS_MAX_AGE after Back, as a gone run's orphan round would.
            if back is not None and time.time() - (_epoch(back) or 0) > RUNS_MAX_AGE:
                continue
            if (f, n) not in listed and (f, n) not in owner and (f, n) not in planned and self._open_round(Path(p)):
                owner[f, n] = {"run": "parked:" + p, "project": pid, "folder": f, "rounds": [n],
                               "started": back or at or "1970-01-01T00:00:00Z"}
        for key, n in list(self.group_index.items()):
            g = self.groups[n]
            # An orphan group outlives its run, so it is read again once a round file changed or went: a Done there
            # must be for the version on disk, which a new run waits on. shortcut: by the file's time, so an edit
            # that keeps it (cp -p) is missed; compare the hash Round keeps if that bites.
            same = tuple(_mtime(Path(key[0]) / k) for k in key[1]) == g.stamp
            if key in live and (same or not g.orphan):
                g.orphan = False  # a live run on the same rounds goes on with the group, its number and its tabs
                continue
            g.check_disk()
            left = [k for k, r in zip(key[1], g.rounds) if not r.finished]
            if same and key not in live and left and all((key[0], k) in owner for k in left):
                g.orphan = True
                if not g.writable and not self.closed.is_set():  # a request still running at close() locks nothing
                    g.take_locks()
                continue
            # The runs on the rounds of the run the group came from: an orphan group's key may lack one done before.
            runs = [e for e in gone if (e["folder"], e["rounds"]) == (g.entry["folder"], g.entry["rounds"])]
            ran = max(runs, key=lambda e: e["started"], default=None)
            # A run that handed over while the newest lived (two waiters at once) did it for these answers too; one
            # that ended before the newest started handed over other ones (the times compare as text: one format).
            if ran and any("ended" in e and type(e.get("exit")) is int and e["exit"] == EXIT_DONE
                           and isinstance(e["ended"], str) and e["ended"] >= ran["started"] for e in runs):
                ran = None
            # Every round done and the newest run of them stopped without handing the answers over (a waiter stopped
            # just after a Done here, rounds finished from outside after the run ended or timed out): the inbox does,
            # once. Exit 1 never: a reused start link's answers are for the agent to doubt, not to act on.
            if not left and not g.handed and ran and ("ended" not in ran or (
                    type(ran.get("exit")) is int and ran["exit"] in (EXIT_TIMEOUT, 130))):
                try:
                    g.hand_over()
                except OSError as err:
                    print("signoff inbox: cannot hand over the answers of %s (%s)" % (g.folder.name,
                                                                                     err.strerror or err),
                          file=sys.stderr, flush=True)
            for r in g.rounds:
                self._sent(g, r)
            g.gone = True
            g.release()
            self.groups[n] = None
            del self.group_index[key]

        def add(key, runs, orphan=False):
            e, folder = runs[0], Path(key[0])
            tried = ({x["run"] for x in runs}, tuple(_mtime(folder / n) for n in key[1]))
            failed = self.failed.get(key)
            if self.closed.is_set() or (failed and tried[0] <= failed[0] and tried[1] == failed[1]):
                return  # said once; a new run on these rounds, or a round file changed since, tries again
            name = (projects.get(e.get("project")) or {}).get("name") or project_name(folder) or folder.name
            try:
                g = _Group(e, [Round(folder / n) for n in key[1]], name, self.round_locks)
            except (DecisionsError, OSError) as err:
                self.failed[key] = tried
                print("signoff inbox: cannot show %s: %s" % (folder, err), file=sys.stderr, flush=True)
                return
            g.orphan, g.stamp, g.home, g.look = orphan, tried[1], self.home, self._look
            self.group_index[key] = len(self.groups)
            self.groups.append(g)

        for key, runs in sorted(live.items(), key=lambda kv: kv[1][0]["started"]):
            if key in self.group_index:
                g = self.groups[self.group_index[key]]
                if not g.writable and not self.closed.is_set():  # a request still running at close() locks nothing
                    g.take_locks()
                g.check_disk()
                continue
            add(key, runs)
        # A round in a group already joins no other. shortcut: by the folder as runs/ spells it (register_run writes
        # it resolved), so a folder reached through a link may show a round twice; compare real paths if that bites.
        claimed = {(k[0], n) for k in self.group_index for n in k[1]}
        found = {}  # gone run -> its orphan rounds in no group yet
        for (f, n), e in owner.items():
            if (f, n) not in claimed:
                found.setdefault(e["run"], (e, set()))[1].add(n)
        for e, names in sorted(found.values(), key=lambda x: x[0]["started"]):
            add((e["folder"], tuple(n for n in e["rounds"] if n in names)), [e], orphan=True)
        return projects

    def view(self):
        """What the inbox page gets: the rows waiting on the user (open rounds, oldest first, then todo items marked
        waiting), the rounds answered or withdrawn lately with what their session did since, each project's open todo
        items, and the parked rounds (out of the count). Names, never paths."""
        with self.scan_lock:
            projects = self._scan()
            found = self._sessions()
            sessions = {}
            for s in found:
                sessions.setdefault(s["project"], []).append((s["at"], s["state"]))
            waiting, listed, opened, parked, seen = [], [], {}, [], set()
            for n, g in sorted([(n, g) for n, g in enumerate(self.groups) if g], key=lambda x: x[1].entry["started"]):
                for ri, r in enumerate(g.rounds):
                    if r.finished:
                        self._sent(g, r)
                    elif str(r.path) not in seen:  # a round two live runs wait on: in the older one's row, once
                        seen.add(str(r.path))
                        self.sent.pop(str(r.answers_path), None)  # withdrawn, then run again
                        row = dict(_who(g.entry.get("project"), g.name), kind="round", group=n, round=ri,
                                   title=r.decisions["title"], tab=r.decisions.get("tab"),
                                   since=g.entry["started"], opened=r.opened, held=not g.writable,
                                   orphan=g.orphan,
                                   **({"context": _one_line(_unpathed(g.folder, g.name, r.decisions["context"]),
                                                            MAX_CONTEXT)} if "context" in r.decisions else {}),
                                   items=[it["title"][:MAX_ROW_TEXT] for it in r.decisions["items"][:MAX_ROW_ITEMS]])
                        if str(r.path) in self.parked:  # counted nowhere, until Back
                            parked.append(dict(row, since=self.parked[str(r.path)]))
                        else:
                            waiting.append(row)
                        # What a todo item may name to link here: its topic folder and file, in its own project.
                        opened.setdefault((g.entry.get("project"), r.path.parent.name + "/" + r.path.name),
                                          "run/%d/" % n)
            for pid, p in sorted(projects.items(), key=lambda kv: kv[1]["name"].lower()):
                path, file, bad = project_todo(p)
                if file is None:
                    continue
                todos, error = self._todos(path) if path else ([], bad)
                who, asked = _who(pid, p["name"]), self._requests(pid)
                # An item has no time of its own: the list shows and sorts on when its file last changed.
                changed = datetime.datetime.fromtimestamp((_mtime(path) or 0) / 1e9, datetime.timezone.utc
                                                          ).strftime("%Y-%m-%dT%H:%M:%SZ") if path else None

                def row(t):  # a chain as the page gets it: ref is where a message goes; the requests of all its refs
                    shown = {"title": t["title"], "body": t["body"], "ref": t["target"], "steps": t["steps"],
                             "park": bool(t["waits"]),  # Later goes to ref: only a marked item's
                             "requests": sorted((dict(q, later=k == "later") for ref in set(t["refs"])
                                                 for k in ("todo", "later") for q in asked.get((k, ref), [])),
                                                key=lambda q: q["at"])}
                    link = next((opened[pid, x] for x in t["rounds"] if (pid, x) in opened), None)
                    return dict(shown, round=link) if link else shown
                waiting += [dict(who, kind="todo", waiting=t["waiting"], since=changed, **row(t))
                            for t in todos if t["waiting"]]
                listed.append(dict(who, id=pid, file=file, error=error, todos=[row(t) for t in todos if not t["waiting"]]))
            asking, idle = self._live(found, projects)
            waiting += asking
            sent = []
            for key, s in sorted(self.sent.items(), key=lambda kv: kv[1]["saved"], reverse=True):
                at = _epoch(s["saved"])
                if at is None or time.time() - at > SENT_MAX_AGE:
                    del self.sent[key]  # in memory only: an answered round listed long enough
                    continue
                working = any(state == "working" and t >= s["saved"] for t, state in sessions.get(s["project"], ()))
                row = dict(s, state="withdrawn" if s["withdrawn"] else "working" if working else "sent",
                           outcome=self._outcome_line(key, s))
                del row["withdrawn"]  # the state says it
                sent.append(row)
        return {"mode": "inbox", "waiting": waiting, "sent": sent, "projects": listed, "idle": idle,
                "parked": sorted(parked, key=lambda w: w["since"] or "")}


def _inbox_serve():
    home = inbox_home()
    port = env_port()
    if port is None:
        print(BAD_ENV_PORT, file=sys.stderr)
        return EXIT_ERROR
    # Each open round holds its lock file open, and launchd's soft limit is 256: raise it to OPEN_FILES when the hard
    # one allows. shortcut: past that, rounds are left off until some close; keep the last count if that bites.
    try:
        import resource  # POSIX only, so imported here: the tests import this file on Windows too
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = OPEN_FILES if hard == resource.RLIM_INFINITY else min(hard, OPEN_FILES)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except (ImportError, OSError, ValueError):
        pass  # the limit stays as it was
    try:
        server = InboxServer(home, port)
    except DecisionsError as e:
        print("signoff: %s" % e, file=sys.stderr)
        return EXIT_ERROR
    except OSError as e:
        print("signoff: cannot start the inbox (%s)" % e, file=sys.stderr)
        return EXIT_ERROR
    # No link here: this goes to the log. Links come from the control socket (signoff inbox open).
    print("signoff inbox: serving %s at %s (pid %d); signoff inbox open shows it, signoff inbox stop ends it"
          % (home, server.host, os.getpid()), file=sys.stderr, flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        return 130
    finally:
        server.close()
    print("signoff inbox: stopped", file=sys.stderr, flush=True)
    return EXIT_DONE


def _inbox_open_args(args):
    """`inbox open [--no-open] [--run <n> --focus <round>/<item> --inbox <k>]`, each once, in any order: the
    numbers of a rows reply, or none of them."""
    no_open, given, args = False, {}, list(args)
    while args:
        arg = args.pop(0)
        if arg == "--no-open" and not no_open:
            no_open = True
        elif arg in ("--run", "--focus", "--inbox") and arg not in given and args:
            given[arg] = args.pop(0)
        else:
            given = None
            break
    if given == {}:
        return _inbox_open(no_open)
    number = r"(0|[1-9][0-9]{0,9})"
    found = given and len(given) == 3 and [re.fullmatch(number, given["--run"]),
                                           re.fullmatch(number + "/" + number, given["--focus"]),
                                           re.fullmatch(number, given["--inbox"])]
    target = found and all(found) and [int(found[0].group(1)), int(found[1].group(1)), int(found[1].group(2)),
                                       int(found[2].group(1))]
    if not target or max(target) >= MAX_NUMBER:
        print("signoff: usage: signoff inbox open [--no-open] [--run <n> --focus <round>/<item> --inbox <k>]",
              file=sys.stderr)
        return EXIT_ERROR
    return _inbox_open(no_open, dict(zip(TARGET, target)))


def _inbox_open(no_open, target=None):
    """Start the inbox when it does not run (detached, its output to logs/inbox.log in the home), then open a new
    start link from it in the browser, or print it on stderr with --no-open. With a target (a rows reply's numbers)
    its link goes to that item, or to the list (a new inbox has another number, so it gives the list)."""
    home = inbox_home()
    if not home.is_absolute():
        print("signoff: the Signoff home %s is not an absolute path" % home, file=sys.stderr)
        return EXIT_ERROR
    log = home / "logs" / "inbox.log"

    def start():
        """The child inbox, or an exit code when it cannot be started."""
        if env_port() is None:  # the inbox it starts would only say so in its log
            print(BAD_ENV_PORT, file=sys.stderr)
            return EXIT_ERROR
        import subprocess  # here, not at the top: the hooks run in every session and never get here

        try:
            home.mkdir(parents=True, mode=0o700, exist_ok=True)
            refused = oslayer and oslayer.check_home(str(home))  # Windows: the log only in a home that passes
            if refused:
                print("signoff: %s" % refused, file=sys.stderr)
                return EXIT_ERROR
            log.parent.mkdir(mode=0o700, exist_ok=True)
            fd = os.open(str(log), os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            # -S on Windows: no site-packages, so no .pth file runs at its start (the mod starts it the same way).
            flags = ["-I", "-S", "-B"] if sys.platform == "win32" else ["-I", "-B"]
            argv = [sys.executable] + flags + [str(Path(__file__).resolve().with_name("signoff.py")), "inbox", "serve"]
            with os.fdopen(fd, "ab") as out:
                given = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, "close_fds": True}
                # Not stopped with this command or its terminal.
                if sys.platform != "win32":
                    return subprocess.Popen(argv, start_new_session=True, **given)
                # start_new_session does nothing on Windows; there the child gets no console and a process group of
                # its own, and leaves its jobs as far as they let it (AD-40): an inbox started from an Orca tab ended
                # with the tab, whose job allows breakaway (PC-2).
                plain = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                try:
                    return subprocess.Popen(argv, creationflags=plain | subprocess.CREATE_BREAKAWAY_FROM_JOB, **given)
                except OSError as e:
                    if getattr(e, "winerror", None) != 5:  # ERROR_ACCESS_DENIED: a job that allows no breakaway
                        raise
                    return subprocess.Popen(argv, creationflags=plain, **given)  # it then ends with that job
        except OSError as e:
            print("signoff: cannot start the inbox (%s)" % e, file=sys.stderr)
            return EXIT_ERROR

    child = None
    if not inbox_alive(home):
        child = start()
        if isinstance(child, int):
            return child
    deadline = time.monotonic() + 15
    while True:
        try:
            reply = inbox_request(home, "open", **(target or {}))
            # A stopping inbox is as good as gone: wait for its inbox.lock, as for a refused connection.
            if reply.get("error") != STOPPING:
                link = reply.get("link")
                break
        except OSError:
            pass
        if child is None and not inbox_alive(home):  # the one it asked has stopped since: start a new one
            child = start()
            if isinstance(child, int):
                return child
        # The one it started has ended (a taken SIGNOFF_PORT, say) and none other came up: no use waiting.
        if child is not None and child.poll() is not None and not inbox_alive(home):
            print("signoff: the inbox did not start; see %s" % log, file=sys.stderr)
            return EXIT_ERROR
        if time.monotonic() > deadline:
            print("signoff: the inbox does not answer; see %s" % log, file=sys.stderr)
            return EXIT_ERROR
        time.sleep(0.1)
    if not isinstance(link, str) or not link.startswith("http://127.0.0.1:"):
        print("signoff: the inbox gave no link", file=sys.stderr)
        return EXIT_ERROR
    if no_open:
        print("signoff: open %s  (the link works once)" % link, file=sys.stderr, flush=True)
    elif not ssh_without_browser() and _open_browser(link):
        print("signoff: the inbox is open in your browser", file=sys.stderr, flush=True)
    else:
        print("signoff: no browser opened; open %s yourself (it works once)" % link, file=sys.stderr, flush=True)
    return EXIT_DONE


def _inbox_rows(cwd):
    """The mod's panel list for the project a folder belongs to, as one JSON line on stdout. It never starts an
    inbox: without one answering, exit 1 and nothing on stdout."""
    home = inbox_home()
    if not os.path.isabs(cwd) or not home.is_absolute():
        print("signoff: inbox rows needs an absolute folder and an absolute Signoff home", file=sys.stderr)
        return EXIT_ERROR
    root = project_root(cwd)
    reply = {"rounds": [], "more": 0}
    if root is not None:
        try:
            reply = inbox_request(home, "rows", project=project_id(root))
        except OSError:
            print("signoff: no inbox is running", file=sys.stderr)
            return EXIT_ERROR
        if not isinstance(reply.get("rounds"), list):  # an error, said by its kind only
            print("signoff: the running inbox does not list rows; restart it", file=sys.stderr)
            return EXIT_ERROR
    # Only these keys: a folder outside any project gets no inbox number, as no inbox was asked.
    print(json.dumps({k: reply[k] for k in ("rounds", "more", "inbox") if k in reply}), flush=True)
    return EXIT_DONE


def _inbox_stop():
    home = inbox_home()
    try:
        inbox_request(home, "stop")
    except OSError:
        print("signoff: no inbox is running", file=sys.stderr)
        return EXIT_ERROR
    # It answers first and lets go of inbox.lock after its last look: wait, so an open right after starts a new one.
    deadline = time.monotonic() + 5
    while inbox_alive(home):
        if time.monotonic() > deadline:
            print("signoff: the inbox is still stopping", file=sys.stderr)
            break
        time.sleep(0.05)
    return EXIT_DONE
