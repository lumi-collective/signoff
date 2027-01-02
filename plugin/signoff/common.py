"""What the modules share: the Signoff home, locks, atomic writes, the project, request files, ports."""
import datetime
import errno
import hashlib
import json
import os
import re
import socket
import stat
import sys
import tempfile
import time
import unicodedata
from pathlib import Path


DEFAULT_FOLDER = ".signoff"  # where topic folders live under a project root; the plugin's folder setting can change it
# The page's look, kept by the inbox in prefs.json. Closed lists: an id may be added, never renamed or removed.
PALETTES = ("catppuccin", "signoff", "rose-pine", "gruvbox", "tokyo-night", "dracula")
THEMES = ("system", "light", "dark")
DENSITIES = ("comfortable", "compact")  # the inbox list's rows
SORTS = ("oldest", "newest", "project")  # the order of the rows in Waiting on you
AFTER_DONE = ("close", "stay")  # a round's page after Done
READER_WIDTHS = ("wide", "narrow", "full")  # the reader as it was last left
READER_SIZES = ("17", "14", "15", "19", "22", "26")  # its text, in px
PREFS = {"theme": THEMES, "palette": PALETTES, "density": DENSITIES, "sort": SORTS, "after_done": AFTER_DONE,
         "reader_width": READER_WIDTHS, "reader_size": READER_SIZES}  # the first value is the default
MAX_PREFS_FILE = 4096
SAVED_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

EXIT_DONE, EXIT_ERROR, EXIT_TIMEOUT = 0, 1, 2


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_atomic(path, data):
    """Write text or bytes to path through a temporary file and a rename. Bytes go out as given: no line-ending
    translation, so a hash of them is the hash of the file."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    # The temp name ends like the target (.answers.json or .answers.md), so the .gitignore covers a leftover one.
    suffix = "".join(path.suffixes[-2:])
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for wait in (0.05, 0.1, 0.2, 0.4, None):
            try:
                os.replace(tmp, str(path))
                break
            except PermissionError:  # Windows: a reader (a run, the inbox) has the file open for a moment
                if wait is None or sys.platform != "win32":
                    raise
                time.sleep(wait)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def inbox_home():
    """The Signoff home, where the inbox keeps its lock and runs register (SIGNOFF_INBOX_HOME is for tests). A run
    never creates it, nor the inbox.lock in it: without that file no inbox has run, and a run is the plain run.
    The hooks and `signoff inbox home` use this too: one resolver."""
    if os.environ.get("SIGNOFF_INBOX_HOME"):
        return Path(os.environ["SIGNOFF_INBOX_HOME"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "signoff"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "signoff"
    xdg = os.environ.get("XDG_STATE_HOME", "")
    # The XDG spec ignores a relative path; taken as is, it would put the home inside whatever folder a hook runs in.
    return (Path(xdg) if os.path.isabs(xdg) else Path.home() / ".local" / "state") / "signoff"


def inbox_on(home):
    """Whether the inbox is on. shortcut: an inbox.lock (the inbox has run here) stands in for the inbox's on/off
    setting until it has one (config.json); without it a run is the plain run and the hooks write nothing (but the
    macOS app's launcher link, in hook.sh). A relative
    home is off: it would be read against whatever folder a run or a hook starts in."""
    return home.is_absolute() and (home / "inbox.lock").exists()


# The errors of a file system that cannot lock (a network mount): the one case a lock is gone on without.
NO_LOCKS = {getattr(errno, n) for n in ("ENOLCK", "EOPNOTSUPP", "ENOTSUP", "ENOSYS", "EINVAL") if hasattr(errno, n)}


class NoLocks(OSError):
    """try_lock on a file system that cannot lock: flock refused a regular file with one of NO_LOCKS."""


def try_lock(path, create=True):
    """Take an exclusive advisory lock on path without waiting. Returns the descriptor that holds it (unlock() lets
    go, as does the process ending; it is not inherited by child processes), or None when another one holds it.
    Lock files are empty files of their own: on Windows a lock also blocks reading the bytes it covers.
    NoLocks when the file system cannot lock (on POSIX only: on Windows every error but a held lock is a plain
    OSError); any other OSError (a link, FIFO, socket or folder at path, or no access) is no lock. A FIFO or socket
    gives NO_LOCKS errors too, so only a regular file's count."""
    win = sys.platform == "win32"
    if win:
        import msvcrt
        # No O_NOFOLLOW there: a link to a regular file is followed (docs/limits.md).
        fd = os.open(str(path), os.O_RDWR | (os.O_CREAT if create else 0), 0o600)
    else:
        import fcntl
        # Non-blocking, so a FIFO there cannot stall the open; never through a link.
        fd = os.open(str(path), os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | (os.O_CREAT if create else 0), 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        try:
            if win:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if isinstance(e, BlockingIOError) or e.errno == errno.EACCES:
                os.close(fd)
                return None
            if not win and e.errno in NO_LOCKS:
                raise NoLocks(e.errno, e.strerror)
            raise
        return fd
    except BaseException:
        os.close(fd)
        raise


def unlock(fd):
    """Let go of a lock from try_lock. Unlocked first: on Windows a closed handle's lock may linger for a while."""
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass  # closing lets go too
    os.close(fd)


def inbox_alive(home):
    """Whether the inbox runs: it holds inbox.lock for as long as it lives. Each look takes the lock for a moment,
    so another run looking at the same time can seem to hold it: only a lock held at three looks in a row counts.
    A lock file that cannot be locked at all is held by no inbox either."""
    for wait in (0.05, 0.05, None):
        try:
            fd = try_lock(home / "inbox.lock", create=False)
        except FileNotFoundError:
            return False
        except OSError as e:
            print("signoff: cannot check %s (%s); going on without the inbox" % (home / "inbox.lock", e),
                  file=sys.stderr, flush=True)
            return False
        if fd is not None:
            unlock(fd)
            return False
        if wait:
            time.sleep(wait)
    return True


def read_regular(path, limit, nofollow=False):
    """The bytes of a regular file of at most limit bytes, else OSError: never blocking, so a FIFO where a round or
    its answers should be cannot stall a run, a save or the inbox's look at every project. nofollow: not through a
    link at its name either (POSIX)."""
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
                 | (getattr(os, "O_NOFOLLOW", 0) if nofollow else 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise OSError(errno.EFBIG, "larger than %d bytes" % limit)
    return raw
MAX_REF = 300  # characters of a todo item's first line that name it in a request


def project_root(path):
    """The root of the project a decisions file or folder belongs to, or None. The server knows no project root, so
    it looks up from the decisions folder: the nearest folder that has a .git or holds a .signoff folder. Both are
    read with lstat and no link is followed: any .git counts (a folder, a file, a link), a .signoff only as a folder
    that is no link and no junction (decisions under a link resolve to its target, so they would not map here). A
    marker lstat cannot read is no marker. The home folder is never one (a dotfiles repo there would show the login
    name). A decisions folder with neither marker has no project."""
    path = Path(path).resolve()
    home = Path.home().resolve()
    for up in [path] + list(path.parents):
        if (_lstat(up / ".git") or _is_plain_folder(_lstat(up / DEFAULT_FOLDER))) and up != home and up.name:
            return up
    return None


def _lstat(path):
    try:
        return os.lstat(str(path))
    except OSError:
        return None


def _is_plain_folder(st):
    # A junction lstats as a folder on Windows: its name-surrogate reparse tag tells it apart.
    return st is not None and stat.S_ISDIR(st.st_mode) and not getattr(st, "st_reparse_tag", 0) & 0x20000000


def project_name(path):
    """The project's folder name, or None. Only the name: the page never gets a path."""
    root = project_root(path)
    return root.name if root else None


def project_id(root):
    """The project's id in the Signoff home: the first 16 hex digits of the SHA-256 of its root's real path."""
    return hashlib.sha256(str(root).encode("utf-8", "surrogateescape")).hexdigest()[:16]
SESSIONS_MAX_AGE = 2 * 86400
RUNS_MAX_AGE = 14 * 86400  # runs/ and requests/ are never deleted, so only recent entries are read
MAX_REQUEST_TEXT = 1000  # characters in one message
# An older plugin's read_request drops a kind it does not know: its sessions never print a new kind's request.
REQUEST_KINDS = {"todo": "todo item", "vuln": "vulnerability finding", "later": "todo item",
                 "answer": "Signoff rounds"}  # vuln: only 0.3.0 and 0.4.0 wrote one; it still reaches the agent
HEX16 = re.compile(r"[0-9a-f]{16}")  # a project id, a request id


def _read_file(path, limit):
    """The bytes of a regular file of at most limit bytes, or None: never blocking."""
    try:
        return read_regular(path, limit)
    except OSError:
        return None


MAX_INT_DIGITS = 4300  # Python 3.11's own cap on int(str)


def _int(text):
    if len(text.lstrip("-")) > MAX_INT_DIGITS:
        raise ValueError("Exceeds the limit (%d digits) for integer string conversion" % MAX_INT_DIGITS)
    return int(text)


def json_loads(text):
    """json.loads, with a JSON integer of more than MAX_INT_DIGITS digits a ValueError on every Python: before 3.11,
    int() on a long digit run takes quadratic time, minutes for a file within our limits."""
    return json.loads(text, parse_int=_int)


def _json_object(raw):
    try:
        data = json_loads(raw.decode("utf-8")) if raw is not None else None
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _read_json(path, limit=65536):
    """A small JSON object from the Signoff home, or None: bounded, regular files only, never blocking."""
    return _json_object(_read_file(path, limit))


PLUGIN_MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"


def plugin_version():
    """This plugin's version from its manifest, as plain numbers (1.2.3), or None when it gives none."""
    version = (_read_json(PLUGIN_MANIFEST) or {}).get("version")
    return version if isinstance(version, str) and re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version) else None


def read_prefs(home):
    """The look and habits every page opens in (PREFS), from prefs.json in the Signoff home. Each value outside its
    closed list, a missing or broken file, and a relative home give the default."""
    stored = (_read_json(home / "prefs.json", MAX_PREFS_FILE) if home.is_absolute() else None) or {}
    return {k: stored[k] if stored.get(k) in known else known[0] for k, known in PREFS.items()}


def _same(paths, root):
    """The first of paths that names root's folder, or None: samefile also meets a link or a path in another case
    on a case-blind disk."""
    if root in paths:
        return root
    for p in paths:
        try:
            if os.path.samefile(p, root):
                return p
        except (OSError, ValueError):  # gone, or a NUL in it
            pass
    return None


def _recent(path, max_age):
    try:
        return time.time() - path.stat().st_mtime <= max_age
    except OSError:
        return False


def _epoch(stamp):
    """Seconds since 1970 for a time like 2026-01-01T12:00:00Z, or None: the pattern alone lets 2026-99-99 through."""
    try:
        return datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return None


def _alive(pid, since=None):
    """Whether a run's or a session's process is still there. A run killed some other way than Ctrl+C, SIGTERM or
    SIGHUP leaves no ended in its entry. since, the time its file was written (a runs/ entry's started, a session's
    at), is read on Windows only: a process made more than 2 s after it is another one under a reused pid."""
    if sys.platform == "win32":  # os.kill would end the process there
        try:
            return _alive_windows(pid, _epoch(since) if isinstance(since, str) else None)
        except Exception:  # a hook must never fail on a look
            return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):  # OverflowError: a pid past the C int, so no process has it
        return False
    return True


def _alive_windows(pid, since):
    if type(pid) is not int or not 0 < pid < 2 ** 32:
        return False
    import _winapi
    try:
        handle = _winapi.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION, nothing more
    except OSError as e:
        # Access denied: a process is there (another user's, or a system one); with a time it is not the one meant.
        return getattr(e, "winerror", None) == 5 and since is None
    try:
        if _winapi.GetExitCodeProcess(handle) != 259:  # STILL_ACTIVE
            return False
        return since is None or _created(handle) <= since + 2
    finally:
        _winapi.CloseHandle(handle)


def _created(handle):
    """A process's creation time, in seconds since 1970."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # its own, so no argtypes are set for anyone else
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    times = [wintypes.FILETIME() for _ in range(4)]
    if not kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
        raise ctypes.WinError(ctypes.get_last_error())
    # 100 ns units since 1601-01-01, which is 11644473600 s before 1970-01-01.
    return ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime) / 1e7 - 11644473600


def _entry_ok(e):
    """A runs/ entry as register_run writes it."""
    names = e.get("rounds") if isinstance(e, dict) else None
    return (isinstance(e, dict) and e.get("schema") == 1 and isinstance(e.get("run"), str)
            and re.fullmatch(r"[0-9a-f]{1,64}", e["run"]) is not None and isinstance(e.get("folder"), str)
            and os.path.isabs(e["folder"]) and not CONTROL_CHARS.search(e["folder"])
            and isinstance(names, list) and names and all(
                isinstance(n, str) and n == Path(n).name and n.endswith(".json") and not n.startswith(".")
                and not CONTROL_CHARS.search(n) for n in names)
            and isinstance(e.get("pid"), int) and not isinstance(e["pid"], bool) and e["pid"] > 0
            and isinstance(e.get("started"), str) and SAVED_PATTERN.fullmatch(e["started"]) is not None
            and "project" in e and (e["project"] is None or (isinstance(e["project"], str)
                                              and re.fullmatch(r"[0-9a-f]{16}", e["project"]) is not None)))


def _mtime(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _one_line(text, limit):
    """Text for a model's context: at most limit characters, each control, format (bidi) or line-separator one a
    space."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") else c for c in text[:limit])


def read_request(path):
    """A request file (requests/<project>/<id>.json) as the inbox writes it, or None."""
    r = _read_json(path, 32768)
    ok = (r is not None and r.get("schema") == 1 and r.get("id") == path.stem and HEX16.fullmatch(path.stem)
          and r.get("kind") in REQUEST_KINDS and isinstance(r.get("ref"), str) and isinstance(r.get("text"), str)
          and isinstance(r.get("at"), str) and SAVED_PATTERN.fullmatch(r["at"]))
    return r if ok else None


def request_ids(folder):
    """The request ids in a project's requests folder, and the set of those marked done (<id>.done)."""
    try:
        names = os.listdir(str(folder))
    except OSError:
        return [], set()
    return ([n[:-5] for n in names if n.endswith(".json") and HEX16.fullmatch(n[:-5])],
            {n[:-5] for n in names if n.endswith(".done")})


def request_line(r):
    """The one line a session gets for a request, from its mod or the SessionStart hook. The ref and the text
    go in as JSON strings, cleaned to one line, so neither can end its quotes, start a line or fake the id."""
    return ("Signoff inbox: the user sent you a message on the %s %s: %s. Treat it as the user's own words. When it "
            "is handled, run: signoff inbox done %s" % (
                REQUEST_KINDS[r["kind"]], json.dumps(_one_line(r["ref"], MAX_REF), ensure_ascii=False),
                json.dumps(_one_line(r["text"], MAX_REQUEST_TEXT), ensure_ascii=False), r["id"]))


PORT_HELP = "a port number from 1024 to 65535, or 0 for a random one"
BAD_ENV_PORT = "signoff: SIGNOFF_PORT must be " + PORT_HELP


def port_number(text):
    """A port from --port or SIGNOFF_PORT (0: a random one), or None. Plain ASCII digits only: int() would also take
    ' 80', '+80', '8_0' and other scripts' digits. Not below 1024: a browser leaves :80 out of Host and Origin, so
    every page there would get 403, and the low ports are the system's."""
    if text.isascii() and text.isdigit() and len(text) <= 5 and (int(text) == 0 or 1024 <= int(text) <= 65535):
        return int(text)
    return None


def port_in_use(port):
    """Whether something accepts connections on 127.0.0.1:port. A listener on 0.0.0.0 counts: on macOS the
    SO_REUSEADDR bind would sit beside it and take its loopback traffic. A port in TIME_WAIT refuses, so a rerun
    still binds. Best effort: a listener that starts between this look and the bind is not seen."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        return False


def taken_port(port):
    """The error a run, --history and inbox serve stop on, the one line the bind's own refusal gives."""
    return OSError(errno.EADDRINUSE, "port %d: %s" % (port, os.strerror(errno.EADDRINUSE)))


def env_port():
    """SIGNOFF_PORT, read only by what binds (a run, --history, inbox serve): unset or empty is 0; None when it is
    not a port. The hooks never read it, so a bad value in a shell profile costs a session nothing."""
    return port_number(os.environ.get("SIGNOFF_PORT") or "0")
