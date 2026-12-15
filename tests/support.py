"""Shared fixtures for the tests: temporary decision folders with tiny PNGs, and a server running in a thread."""
import contextlib
import http.client
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin" / "signoff"))

# Every run a test starts, in this process or a child, gets a Signoff home that does not exist: it runs as with no
# inbox set up, and never touches the user's real home or meets a real inbox. A test that needs a home makes one.
_NO_HOME = tempfile.TemporaryDirectory()
os.environ["SIGNOFF_INBOX_HOME"] = str(Path(_NO_HOME.name) / "home")
# A fixed port, an SSH session or a BROWSER in the shell that runs the tests would change every run: a test that
# wants one says so.
for _name in ("SIGNOFF_PORT", "SSH_CONNECTION", "SSH_TTY", "BROWSER"):
    os.environ.pop(_name, None)

import signoff  # noqa: E402
import common  # noqa: E402  (signoff.py put its folder on sys.path)
import hooks  # noqa: E402
import rounds  # noqa: E402
import history  # noqa: E402
import inbox  # noqa: E402
import oslayer  # noqa: E402  (no ctypes at its top: it loads on every OS)


# Before the split every reader of a name read the one global in signoff.py, so one patch reached them all. The
# modules import names one by one, so a patch goes to every module that binds the name.
MODULES = (signoff, common, hooks, rounds, history, inbox, oslayer)


@contextlib.contextmanager
def patch_all(name, *new, **kwargs):
    """mock.patch.object(signoff, name, ...) as it meant before the split: each module that binds name gets the one
    patch, so each reader sees it."""
    modules = [m for m in MODULES if name in vars(m)]
    if all(m is signoff for m in modules):  # a patch there would reach main() alone, never the code under test
        raise AssertionError("no module below signoff binds %s" % name)
    with contextlib.ExitStack() as stack:
        first = stack.enter_context(mock.patch.object(modules[0], name, *new, **kwargs))
        for m in modules[1:]:
            stack.enter_context(mock.patch.object(m, name, first))
        yield first


@contextlib.contextmanager
def patch_many(**values):
    """mock.patch.multiple(signoff, **values), through patch_all."""
    with contextlib.ExitStack() as stack:
        for name, value in values.items():
            stack.enter_context(patch_all(name, value))
        yield


def capitals(hex_id):
    """A hex id with a capital letter in it, for the checks that ids are lower case: the id in capitals, or, when it
    has no letter (about one id in 1800), its last digit made an A."""
    return hex_id.upper() if hex_id.upper() != hex_id else hex_id[:-1] + "A"


def free_port():
    """A port nothing listens on just now (another process may take it before the test does)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def unix_connect(path, timeout):
    """Windows only: an AF_UNIX stream socket connected to path through ws2_32, handed to Python as a socket with
    timeout set (Python on Windows has no socket.AF_UNIX). Its own ctypes, never the plugin's, so one bug cannot
    hide itself on both sides of the contract suite. The connect blocks with no timeout: call it where a hang cannot
    stall the run. A Winsock failure raises OSError with the Winsock error code as its errno; a failed wrap or
    settimeout raises OSError with the Python error's own text, and its message says which."""
    import ctypes  # here, not at the top: every test imports this file, on every OS

    class SockaddrUn(ctypes.Structure):
        _fields_ = (("sun_family", ctypes.c_ushort), ("sun_path", ctypes.c_char * 108))

    raw = os.fsencode(path)  # UTF-8 on Windows (PEP 529)
    if len(raw) >= 108 or b"\0" in raw:
        raise OSError("unix_connect: the path takes %d bytes, at most 107 fit" % len(raw))
    # An instance of its own, so its argtypes are nobody else's. use_last_error saves the error code (on NT,
    # WSAGetLastError is GetLastError) inside the call itself, before the GIL comes back.
    ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
    handle = ctypes.c_size_t  # SOCKET is pointer-sized; INVALID_SOCKET is all its bits set
    for name, restype, argtypes in (
            ("WSASocketW", handle, (ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint,
                                    ctypes.c_uint)),
            ("connect", ctypes.c_int, (handle, ctypes.c_void_p, ctypes.c_int)),
            ("closesocket", ctypes.c_int, (handle,))):
        getattr(ws2, name).restype = restype
        getattr(ws2, name).argtypes = argtypes
    # WSA_FLAG_OVERLAPPED | WSA_FLAG_NO_HANDLE_INHERIT, as the inbox opens its own (socket, imported at the top,
    # has called WSAStartup).
    h = ws2.WSASocketW(1, socket.SOCK_STREAM, 0, None, 0, 0x01 | 0x80)
    if h == handle(-1).value:
        code = ctypes.get_last_error()
        raise OSError(code, "unix_connect: WSASocketW failed, WSA error %d" % code)
    addr = SockaddrUn(1, raw)
    # The length passed is the struct's size (110), as Microsoft's AF_UNIX sample passes it.
    if ws2.connect(h, ctypes.byref(addr), ctypes.sizeof(addr)) != 0:  # SOCKET_ERROR
        code = ctypes.get_last_error()
        ws2.closesocket(h)
        raise OSError(code, "unix_connect: connect failed, WSA error %d" % code)
    try:
        sock = socket.socket(1, socket.SOCK_STREAM, 0, fileno=h)
    except Exception as e:  # not wrapped: the handle is still ours to close
        ws2.closesocket(h)
        raise OSError("unix_connect: wrapping the handle failed: %r" % (e,)) from e
    try:
        sock.settimeout(timeout)
    except Exception as e:
        sock.close()  # the wrapped socket owns the handle now
        raise OSError("unix_connect: settimeout on the wrapped socket failed: %r" % (e,)) from e
    return sock


def unix_listen(path):
    """Windows only: an AF_UNIX stream socket bound and listening at path through ws2_32, bound as the W1 test
    binds its server side, so a live socket file is there. Returns the function that closes it (the file stays).
    Its own ctypes, never the plugin's."""
    import ctypes  # here, not at the top: every test imports this file, on every OS

    raw = os.fsencode(path)
    if len(raw) >= 108 or b"\0" in raw:
        raise OSError("unix_listen: the path takes %d bytes, at most 107 fit" % len(raw))
    ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
    handle = ctypes.c_size_t
    for name, restype, argtypes in (
            ("WSASocketW", handle, (ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint,
                                    ctypes.c_uint)),
            ("bind", ctypes.c_int, (handle, ctypes.c_char_p, ctypes.c_int)),
            ("listen", ctypes.c_int, (handle, ctypes.c_int)),
            ("closesocket", ctypes.c_int, (handle,))):
        getattr(ws2, name).restype = restype
        getattr(ws2, name).argtypes = argtypes
    h = ws2.WSASocketW(1, socket.SOCK_STREAM, 0, None, 0, 0x01 | 0x80)  # OVERLAPPED | NO_HANDLE_INHERIT
    if h == handle(-1).value:
        code = ctypes.get_last_error()
        raise OSError(code, "unix_listen: WSASocketW failed, WSA error %d" % code)
    addr = ctypes.create_string_buffer(b"\x01\x00" + raw, 110)  # sun_family 1, then sun_path
    for call, args in (("bind", (addr, 110)), ("listen", (1,))):
        if getattr(ws2, call)(h, *args) != 0:
            code = ctypes.get_last_error()
            ws2.closesocket(h)
            raise OSError(code, "unix_listen: %s failed, WSA error %d" % (call, code))
    return lambda: ws2.closesocket(h)


def png_bytes():
    """A valid 2x2 PNG, made here so no binary fixture is needed."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x80\x40" * 2 for _ in range(2))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def sample_decisions():
    return {
        "version": 1,
        "title": "Pick the settings layout",
        "intro": "My recommendation is preselected.",
        "items": [
            {
                "id": "layout",
                "group": "Layout",
                "title": "Two columns or one?",
                "description": "The settings page today is one long column.",
                "cost": "About 40 lines.",
                "images": [{"src": "mockups/a.png", "caption": "Two columns", "boxes": [[10, 10, 40, 30], [55, 10, 40, 30]]}],
                "select": "one",
                "options": [{"id": "two", "label": "Two columns"}, {"id": "one", "label": "Keep one", "detail": "no work"}],
                "recommended": "two",
            },
            {
                "id": "filters",
                "title": "Which filters?",
                "select": "many",
                "options": [{"id": "date", "label": "Date"}, {"id": "owner", "label": "Owner"}, {"id": "tag", "label": "Tag"}],
                "recommended": ["date", "tag"],
                "comment": False,
            },
        ],
        "free_text": {"title": "Anything else", "placeholder": "e.g. naming"},
    }


class Folder:
    """A temporary decision folder: decisions.json plus mockups/a.png."""

    def __init__(self, decisions=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name).resolve()
        (self.path / "mockups").mkdir()
        (self.path / "mockups" / "a.png").write_bytes(png_bytes())
        self.decisions = self.path / "decisions.json"
        self.write(sample_decisions() if decisions is None else decisions)

    def write(self, data):
        self.decisions.write_text(json.dumps(data), encoding="utf-8")

    @property
    def target(self):
        return self.decisions

    @property
    def answers(self):
        return self.path / "decisions.answers.json"

    def cleanup(self):
        self._tmp.cleanup()


def done_record(answers=None):
    """An answers file as Signoff writes it after Done."""
    return {"version": 1, "done": True, "saved": "2026-01-01T12:00:00Z", "answers": answers or {}, "free_text": ""}


def cleanup_held(tmp):
    """tmp.cleanup(), waiting up to 10 s on Windows for a detached inbox that still holds its log."""
    # A detached inbox lets go of inbox.lock before it exits, still holding its log: Windows deletes no open
    # file, so the folder goes once that process has ended. The retry is rmtree on this test's own folder: on 3.9 a
    # second TemporaryDirectory.cleanup() does nothing, and the first raises NotADirectoryError for a held file.
    deadline = time.monotonic() + 10
    try:
        tmp.cleanup()
    except (PermissionError, NotADirectoryError):
        if sys.platform != "win32":
            raise
        while True:
            time.sleep(0.2)
            try:
                shutil.rmtree(tmp.name)
                break
            except FileNotFoundError:
                break
            except PermissionError:
                if time.monotonic() > deadline:
                    raise


def write_outside(path, record):
    """An answers file written by another program, the way Signoff writes one."""
    data = record if isinstance(record, str) else json.dumps(record)
    for _ in range(50):
        try:
            return signoff.write_atomic(path, data)
        except PermissionError:  # Windows: the run may have the file open for its once-a-second look
            time.sleep(0.05)
    raise AssertionError("could not write %s" % path)


class Rounds:
    """A temporary topic folder: round-NN.json files sharing mockups/a.png and mockups/b.png."""

    def __init__(self, count=2):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name).resolve()
        (self.path / "mockups").mkdir()
        (self.path / "mockups" / "a.png").write_bytes(png_bytes())
        (self.path / "mockups" / "b.png").write_bytes(png_bytes() + b"b")
        for n in range(1, count + 1):
            data = sample_decisions()
            data["title"] = "Round %d" % n
            data["tab"] = "R%d" % n
            if n % 2 == 0:
                data["items"][0]["images"][0]["src"] = "mockups/b.png"
            self.write(n, data)

    target = property(lambda self: self.path)

    def round(self, n):
        return self.path / ("round-%02d.json" % n)

    def write(self, n, data):
        self.round(n).write_text(json.dumps(data), encoding="utf-8")

    def answers(self, n):
        return self.path / ("round-%02d.answers.json" % n)

    def finish(self, n, answers=None):
        self.answers(n).write_text(json.dumps(done_record(answers)), encoding="utf-8")

    def cleanup(self):
        self._tmp.cleanup()


class Running:
    """A Signoff server on a background thread, as the tests drive it."""

    def __init__(self, folder):
        self.server = signoff.make_server(folder.target)
        self.port = self.server.server_address[1]
        self.token = self.server.token
        self.host = "127.0.0.1:%d" % self.port
        self.origin = "http://" + self.host
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        self.thread.start()

    def request(self, method, path, body=None, headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = {"Host": self.host if host is None else host}  # host="" sends an empty Host
        hdrs.update(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        # skip_host: the Host header always comes from hdrs, so a test can send a wrong one. A header set to None
        # is left out; a list sends the header once for each value.
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in hdrs.items():
            for one in v if isinstance(v, list) else [v]:
                if one is not None:
                    conn.putheader(k, one)
        if body is not None and "Content-Length" not in hdrs:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp, data

    def save(self, state, round_=0, **extra):
        headers = {"Content-Type": "application/json", "Origin": self.origin, "Sec-Fetch-Site": "same-origin"}
        headers.update(extra)
        return self.request("POST", "/%s/save/%d" % (self.token, round_), state, headers)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
