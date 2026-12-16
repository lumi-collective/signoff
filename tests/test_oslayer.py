"""The inbox's home check on Windows (oslayer.py, AD-38): its pure parts on every OS, its wiring in inbox.py with a
stand-in, and the real check on NTFS (Windows only). Each refusal has a twin that passes, so neither a check that
refuses everything nor one that passes everything stays green."""
import contextlib
import io
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import support
from support import patch_all

import signoff
import inbox
import oslayer

WINDOWS = sys.platform == "win32"
CHANNEL = hasattr(socket, "AF_UNIX") or WINDOWS  # the control socket: Python's own, or oslayer's on Windows
SY, BA, OW, EVERYONE = "S-1-5-18", "S-1-5-32-544", "S-1-3-4", "S-1-1-0"
USER = "S-1-5-21-1004336348-1177238915-682003330-1001"
FULL = 0x1F01FF
OICI, INHERITED = 0x03, 0x10


def ace(kind, flags, sid, mask=FULL, guids=0):
    """One ACE's bytes; an object ACE (kinds 5, 11) gets its Flags word and as many GUIDs as guids's bits say."""
    body = struct.pack("<I", mask)
    if kind in (5, 11):
        body += struct.pack("<I", guids) + b"\x11" * 16 * bin(guids & 3).count("1")
    body += oslayer.sid_bytes(sid)
    return struct.pack("<BBH", kind, flags, 4 + len(body)) + body


def acl(*entries):
    body = b"".join(entries)
    return struct.pack("<BBHHH", 2, 0, 8 + len(body), len(entries), 0) + body


class Parsing(unittest.TestCase):
    """The bytes of SIDs and ACLs, read and built in plain Python: the same on every OS."""

    def test_a_sid_goes_to_bytes_and_back(self):
        for sid in (SY, BA, OW, EVERYONE, USER):
            self.assertEqual(oslayer.sid_text(oslayer.sid_bytes(sid)), sid)
        self.assertEqual(oslayer.sid_bytes(SY), b"\x01\x01\x00\x00\x00\x00\x00\x05\x12\x00\x00\x00")

    def test_a_short_or_bad_sid_is_an_error(self):
        good = oslayer.sid_bytes(USER)
        for bad in (good[:-1], good + b"\x00", b"\x02" + good[1:], b""):
            with self.assertRaises(ValueError):
                oslayer.sid_text(bad)

    def test_the_protected_dacl_is_ours_and_nothing_near_it_is(self):
        mine = oslayer.protected_acl(USER)
        self.assertEqual(oslayer.aces(mine), [(0, OICI, FULL, SY), (0, OICI, FULL, BA), (0, OICI, FULL, USER)])
        protected = oslayer.SE_DACL_PROTECTED
        self.assertTrue(oslayer.is_ours(protected, mine, USER))
        self.assertTrue(oslayer.is_ours(protected, acl(ace(0, OICI, USER), ace(0, OICI, SY), ace(0, OICI, BA)), USER))
        # Each twin: not protected, OW for the user (what mkdir(0o700) gives on 3.13), one more ACE, one less, a
        # narrower mask, other inheritance, no DACL.
        for control, other in ((0, mine),
                               (protected, acl(ace(0, OICI, SY), ace(0, OICI, BA), ace(0, OICI, OW))),
                               (protected, acl(ace(0, OICI, SY), ace(0, OICI, BA), ace(0, OICI, USER),
                                               ace(1, 0, EVERYONE))),
                               (protected, acl(ace(0, OICI, SY), ace(0, OICI, USER))),
                               (protected, acl(ace(0, OICI, SY), ace(0, OICI, BA), ace(0, OICI, USER, mask=0x1200A9))),
                               (protected, acl(ace(0, 0, SY), ace(0, OICI, BA), ace(0, OICI, USER))),
                               (protected, None)):
            self.assertFalse(oslayer.is_ours(control, other, USER), (control, other))

    def test_allow_aces_only_for_sy_ba_ow_or_the_user(self):
        for sid in (SY, BA, OW, USER):
            for kind in (0, 9, 5, 11):
                self.assertIsNone(oslayer.foreign(acl(ace(kind, 0, sid, guids=3)), USER, False), (sid, kind))
        for kind, guids in ((0, 0), (9, 0), (5, 0), (5, 1), (5, 2), (5, 3), (11, 3)):
            got = oslayer.foreign(acl(ace(0, OICI, SY), ace(kind, 0, EVERYONE, guids=guids)), USER, False)
            self.assertIn(EVERYONE, got, (kind, guids))

    def test_deny_aces_take_away_only(self):
        for kind in (1, 6, 10, 12):
            self.assertIsNone(oslayer.foreign(acl(ace(kind, 0, EVERYONE, guids=3), ace(0, 0, USER)), USER, False))

    def test_an_ace_type_it_does_not_know_is_refused(self):
        for kind in (2, 3, 4, 7, 8, 13, 17, 19):
            self.assertIn("type %d" % kind, oslayer.foreign(acl(ace(kind, 0, USER)), USER, False))

    def test_the_first_walk_reads_explicit_aces_only(self):
        inherited = acl(ace(0, INHERITED | OICI, EVERYONE), ace(0, 0, USER))
        self.assertIsNone(oslayer.foreign(inherited, USER, True))
        self.assertIn(EVERYONE, oslayer.foreign(inherited, USER, False))
        self.assertIn(EVERYONE, oslayer.foreign(acl(ace(0, 0, EVERYONE)), USER, True))  # its twin: explicit

    def test_no_dacl_opens_to_everyone(self):
        self.assertIn("no access list", oslayer.foreign(None, USER, True))

    def test_a_broken_acl_is_an_error(self):
        good = acl(ace(0, 0, USER))
        cut_sid = struct.pack("<BBHI", 0, 0, 16, FULL) + b"\x01\x05" + b"\x00" * 6  # says 5 parts, holds none
        for bad in (good[:-1], good[:8], struct.pack("<BBHHH", 2, 0, 8, 1, 0),
                    good[:10] + struct.pack("<H", 2) + good[12:], good[:10] + struct.pack("<H", 400) + good[12:],
                    acl(cut_sid), b"\x02\x00\x07"):
            with self.assertRaises((ValueError, struct.error)):
                oslayer.aces(bad)
        self.assertEqual(oslayer.aces(good), [(0, 0, FULL, USER)])


TI = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"  # TrustedInstaller
WD, AD, DC, DE, WDAC, WO = 0x2, 0x4, 0x40, 0x10000, 0x40000, 0x80000  # icacls's specific rights, as masks
GA, GW = 0x10000000, 0x40000000
IO = 0x08  # INHERIT_ONLY_ACE


class PythonKey(unittest.TestCase):
    """inbox.json's python on Windows (AD-44): the .exe and every folder above it, each owned by the user, SYSTEM,
    Administrators or TrustedInstaller, and no one else holding a right that could change what runs. The rights per
    level and the walk, in plain Python on every OS; PythonKeyOnNtfs runs it on real folders."""

    TRUSTED = (USER, BA, SY, BA, TI, OW)

    def test_near_the_exe_any_write_counts(self):
        for right in (WD, AD, DC, DE, WDAC, WO, GA, GW, FULL, 0x120116):  # 0x120116: icacls's (W)
            self.assertIn(EVERYONE, oslayer.gives(acl(ace(0, 0, EVERYONE, mask=right)), self.TRUSTED, oslayer.NEAR),
                          hex(right))
        self.assertIsNone(oslayer.gives(acl(ace(0, 0, EVERYONE, mask=0x1200A9)), self.TRUSTED, oslayer.NEAR))  # RX

    def test_above_it_only_what_renames_counts(self):
        for right in (DE, DC, WDAC, WO, GA, FULL):
            self.assertIn(EVERYONE, oslayer.gives(acl(ace(0, 0, EVERYONE, mask=right)), self.TRUSTED, oslayer.FAR),
                          hex(right))
        for right in (WD, AD, GW, 0x120116, 0x1200A9):  # C:\'s Authenticated Users (AD) keeps every Python
            self.assertIsNone(oslayer.gives(acl(ace(0, 0, EVERYONE, mask=right)), self.TRUSTED, oslayer.FAR),
                              hex(right))

    def test_the_folder_above_its_own_also_refuses_adding_a_file(self):
        # Python reads pyvenv.cfg from there at every start, -I or not: a file someone else adds there would set
        # where its standard library comes from. Adding a folder stays allowed (C:\'s Authenticated Users have it).
        for right in (WD, GW, 0x120116, DE, DC, WDAC, WO, GA):
            self.assertIn(EVERYONE, oslayer.gives(acl(ace(0, 0, EVERYONE, mask=right)), self.TRUSTED, oslayer.MID),
                          hex(right))
        for right in (AD, 0x1200A9):
            self.assertIsNone(oslayer.gives(acl(ace(0, 0, EVERYONE, mask=right)), self.TRUSTED, oslayer.MID),
                              hex(right))

    def test_a_pyvenv_cfg_beside_it_or_one_folder_up_is_a_no(self):
        exe = "C:\\Program Files\\Python313\\python.exe"
        for folder in ("C:\\Program Files\\Python313", "C:\\Program Files"):
            cfg = folder + "\\pyvenv.cfg"
            with mock.patch.object(oslayer.os.path, "lexists", side_effect=lambda p, cfg=cfg: p == cfg):
                got, seen = self.walk(exe)
            self.assertEqual((got, seen), ("%s holds a pyvenv.cfg" % folder, []))
        with mock.patch.object(oslayer.os.path, "lexists", side_effect=lambda p: p == "C:\\pyvenv.cfg"):
            self.assertIsNone(self.walk(exe)[0])  # two folders up is not read

    def test_the_trusted_four_the_owner_rights_inherit_only_and_deny_aces_pass(self):
        for sid in self.TRUSTED:
            self.assertIsNone(oslayer.gives(acl(ace(0, OICI, sid)), self.TRUSTED, oslayer.NEAR), sid)
        # CREATOR OWNER:(OI)(CI)(IO)(F), as C:\Program Files has it: no right on the folder itself.
        self.assertIsNone(oslayer.gives(acl(ace(0, OICI | IO, "S-1-3-0")), self.TRUSTED, oslayer.NEAR))
        self.assertIn("S-1-3-0", oslayer.gives(acl(ace(0, OICI, "S-1-3-0")), self.TRUSTED, oslayer.NEAR))  # its twin
        self.assertIsNone(oslayer.gives(acl(ace(1, 0, EVERYONE), ace(0, 0, USER)), self.TRUSTED, oslayer.NEAR))
        self.assertIn(EVERYONE, oslayer.gives(acl(ace(0, INHERITED, EVERYONE)), self.TRUSTED, oslayer.NEAR))

    def test_no_dacl_or_an_ace_kind_it_does_not_know_is_a_no(self):
        self.assertIn("no access list", oslayer.gives(None, self.TRUSTED, oslayer.FAR))
        self.assertIn("type 2", oslayer.gives(acl(ace(2, 0, USER)), self.TRUSTED, oslayer.FAR))

    def walk(self, path, top=None, problems=None, error=None):
        """python_problem with the Windows calls stood in: (its answer, [(level, rights)] as it looked)."""
        seen = []

        def level(api, at, trusted, rights):
            self.assertEqual(trusted, (USER, BA, SY, BA, TI, OW))
            seen.append((at, rights))
            if error:
                raise error
            return (problems or {}).get(at)

        with mock.patch.object(oslayer, "_api", return_value=None), \
                mock.patch.object(oslayer, "_token", return_value=[USER, BA]), \
                mock.patch.object(oslayer, "_level", side_effect=level):
            return oslayer.python_problem(path, top), seen

    def test_the_walk_goes_from_the_exe_to_the_drive_root(self):
        exe = "C:\\Program Files\\Python313\\python.exe"
        near, mid, far = oslayer.NEAR, oslayer.MID, oslayer.FAR
        self.assertEqual(self.walk(exe), (None, [(exe, near), ("C:\\Program Files\\Python313", near),
                                                 ("C:\\Program Files", mid), ("C:\\", far)]))
        self.assertEqual(self.walk(exe, top="C:\\Program Files\\Python313"),
                         (None, [(exe, near), ("C:\\Program Files\\Python313", near)]))
        got, seen = self.walk(exe, problems={"C:\\Program Files": "gives access to %s" % EVERYONE})
        self.assertEqual(got, "C:\\Program Files gives access to %s" % EVERYONE)
        self.assertEqual(len(seen), 3)  # the first no ends the walk
        got, _ = self.walk(exe, error=OSError(5, "CreateFileW failed (Windows error 5)"))
        self.assertIn("cannot be checked", got)  # any error is a no, never a pass or a traceback


@unittest.skipUnless(WINDOWS, "the python key's ACL check runs on Windows")
class PythonKeyOnNtfs(unittest.TestCase):
    """The check on real NTFS, only below a folder whose DACL the test sets: what lies above it on the runner is not
    known. One run logs what the check says about this very Python, with no assert."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.user = Home.whoami()[0]
        self.addCleanup(shutil.rmtree, str(self.base), True)

    def tree(self, name):
        """top (a protected DACL: SY, BA and the user), top\\py (protected the same way), top\\py\\python.exe."""
        top = self.base / name
        folder = top / "py"
        folder.mkdir(parents=True)
        exe = folder / "python.exe"
        exe.write_bytes(b"")
        for path in (top, folder):
            p = Home.run_tool("icacls", str(path), "/inheritance:r", "/grant:r", "*%s:(OI)(CI)F" % SY,
                              "*%s:(OI)(CI)F" % BA, "*%s:(OI)(CI)F" % self.user)
            self.assertEqual(p.returncode, 0)
        return top, folder, exe

    def problem(self, exe, top):
        got = oslayer.python_problem(str(exe), str(top))
        Home.log("python_problem(%s): %r" % (exe.relative_to(self.base), got))
        return got

    def grant(self, path, how):
        self.assertEqual(Home.run_tool("icacls", str(path), "/grant", "*%s:%s" % (EVERYONE, how)).returncode, 0)

    def test_a_clean_tree_passes(self):
        top, _, exe = self.tree("clean")
        self.assertIsNone(self.problem(exe, top))

    def test_each_right_at_its_level(self):
        near = ("(WD)", "(AD)", "(DE)", "(WDAC)", "(WO)")
        cases = [(level, how, True) for level in ("exe", "folder") for how in near]
        # top is the folder above the .exe's own: adding a file there (WD) is refused, as Python reads pyvenv.cfg
        # from it at every start; adding a folder (AD) is not.
        cases += [("top", how, True) for how in ("(DE)", "(DC)", "(WDAC)", "(WO)", "(WD)")]
        cases += [("top", how, False) for how in ("(AD)", "(RX)")] + [("exe", "(RX)", False)]
        results = []
        for n, (level, how, refused) in enumerate(cases):
            top, folder, exe = self.tree("t%d" % n)
            self.grant({"exe": exe, "folder": folder, "top": top}[level], how)
            results.append((level, how, refused, self.problem(exe, top)))
        for level, how, refused, got in results:
            self.assertEqual(got is not None, refused, (level, how, got))
            if refused:
                self.assertIn(EVERYONE, got, (level, how))

    def test_an_inherit_only_entry_is_skipped(self):
        top, _, exe = self.tree("io")  # top\py is protected, so top's inheritable entry stays on top alone
        self.grant(top, "(OI)(CI)(IO)(F)")
        self.assertIsNone(self.problem(exe, top))
        top, _, exe = self.tree("io-twin")
        self.grant(top, "(OI)(CI)(F)")
        self.assertIn(EVERYONE, self.problem(exe, top))

    def test_a_pyvenv_cfg_in_its_folder_or_the_one_above_is_refused(self):
        results = []
        for name, where in (("venv-folder", "folder"), ("venv-top", "top")):
            top, folder, exe = self.tree(name)
            ({"folder": folder, "top": top}[where] / "pyvenv.cfg").write_bytes(b"home = C:\\x\r\n")
            results.append((where, self.problem(exe, top)))
        top, _, exe = self.tree("venv-none")  # the twin: the same tree with no pyvenv.cfg passes
        results.append(("none", self.problem(exe, top)))
        self.assertIn("pyvenv.cfg", results[0][1] or "")
        self.assertIn("pyvenv.cfg", results[1][1] or "")
        self.assertIsNone(results[2][1])

    def test_an_owner_outside_the_four_is_refused(self):
        top, _, exe = self.tree("owner")
        users = "S-1-5-32-545"
        if Home.run_tool("icacls", str(exe), "/setowner", "*%s" % users).returncode:
            self.skipTest("icacls /setowner to Users failed on this runner")
        self.assertIn("owned by %s" % users, self.problem(exe, top))

    def test_this_python_logged(self):
        # Logged only: the runner's interpreter, its folders' DACLs not known. Each level as the walk sees it.
        api = oslayer._api()
        trusted = tuple(oslayer._token(api)) + (SY, BA, TI, OW)
        level, depth = sys.executable, 0
        while True:
            try:
                rights = oslayer.NEAR if depth < 2 else oslayer.MID if depth == 2 else oslayer.FAR  # as the walk
                got = oslayer._level(api, level, trusted, rights)
            except OSError as e:
                got = "error %s" % e
            Home.log("python key, level %d %s: %r" % (depth, level, got))
            up = os.path.dirname(level)
            if up == level:
                break
            level, depth = up, depth + 1
        Home.log("python_problem(sys.executable): %r; prefix == base_prefix: %s"
                 % (oslayer.python_problem(sys.executable), sys.prefix == sys.base_prefix))


class SocketPath(unittest.TestCase):
    """The control socket's path is checked inside oslayer's own calls, before any Winsock call: Winsock cuts a long
    path without an error (W1), so a client could reach another file. Every OS: the check needs no ctypes."""

    def test_the_limit_is_the_inbox_s(self):
        self.assertEqual(oslayer.MAX_SOCKET_PATH, inbox.MAX_SOCKET_PATH)

    def test_a_long_path_or_a_nul_is_refused_before_winsock(self):
        fits = "C:\\" + "é" * ((oslayer.MAX_SOCKET_PATH - 3) // 2)  # two bytes each in UTF-8, as Winsock reads it
        self.assertLessEqual(len(fits.encode("utf-8")), oslayer.MAX_SOCKET_PATH)
        for path in (fits + "éé", "C:\\" + "a" * oslayer.MAX_SOCKET_PATH, "C:\\home\0\\inbox.sock"):
            for call in (lambda p: oslayer.listen(p), lambda p: oslayer.connect(p, 1.0)):
                with mock.patch.object(oslayer, "_api", side_effect=AssertionError("Winsock reached")):
                    with self.assertRaises(OSError) as caught:
                        call(path)
                self.assertNotIsInstance(caught.exception, ConnectionRefusedError)  # never read as a dead socket
                self.assertIn("control socket", str(caught.exception))
        with mock.patch.object(oslayer, "_api", side_effect=RuntimeError("Winsock reached")):
            for call in (lambda p: oslayer.listen(p), lambda p: oslayer.connect(p, 1.0)):
                with self.assertRaises(RuntimeError):  # the twin: a path that fits goes on to Winsock
                    call(fits)


class ConnectArms(unittest.TestCase):
    """Each way oslayer.connect can end, with the Winsock calls and select stood in for, so the wait and its limit
    run on every OS: Socket on Windows cannot choose which way a real connect takes."""

    class Sock:
        def __init__(self, so_error):
            self.so_error, self.timeout, self.closed = so_error, None, False

        def settimeout(self, t):
            self.timeout = t

        def fileno(self):
            return 7

        def getsockopt(self, level, name):
            assert (level, name) == (socket.SOL_SOCKET, socket.SO_ERROR)
            return self.so_error

        def close(self):
            self.closed = True

    def connect(self, result, code=0, ready=True, so_error=0, failed=False):
        sock, selected = self.Sock(so_error), []
        api = types.SimpleNamespace(connect=lambda *a: result, ctypes=types.SimpleNamespace(
            get_last_error=lambda: code, create_string_buffer=lambda raw, n: raw))

        def select(r, w, x, timeout):
            selected.append(timeout)
            return [], (w if ready else []), (x if failed else [])
        error = None
        with mock.patch.object(oslayer, "_api", return_value=api), \
                mock.patch.object(oslayer, "_new_socket", return_value=sock), \
                mock.patch.object(oslayer.select, "select", select):
            try:
                got = oslayer.connect("C:\\home\\inbox.sock", 1.5)
                self.assertIs(got, sock)
            except OSError as e:
                error = e
        self.assertEqual(sock.timeout, 1.5)
        self.assertEqual(sock.closed, error is not None)  # closed on every error, kept open on success
        return error, selected

    def test_an_immediate_connect_waits_on_nothing(self):
        self.assertEqual(self.connect(0), (None, []))

    def test_an_immediate_refusal_is_connection_refused(self):
        error, selected = self.connect(-1, oslayer.WSAECONNREFUSED)
        self.assertIsInstance(error, ConnectionRefusedError)
        self.assertEqual((error.errno, selected), (10061, []))

    def test_an_immediate_other_error_is_a_plain_oserror(self):
        error, selected = self.connect(-1, 10013)
        self.assertNotIsInstance(error, ConnectionRefusedError)
        self.assertEqual((type(error), error.errno, selected), (OSError, 10013, []))

    def test_would_block_then_ready_returns_the_socket(self):
        self.assertEqual(self.connect(-1, oslayer.WSAEWOULDBLOCK), (None, [1.5]))

    def test_would_block_then_nothing_is_a_timeout_within_the_limit(self):
        error, selected = self.connect(-1, oslayer.WSAEWOULDBLOCK, ready=False)
        self.assertIsInstance(error, socket.timeout)
        self.assertEqual(selected, [1.5])

    def test_would_block_then_a_refusal_in_so_error(self):
        error, selected = self.connect(-1, oslayer.WSAEWOULDBLOCK, so_error=10061)
        self.assertIsInstance(error, ConnectionRefusedError)
        self.assertEqual((error.errno, selected), (10061, [1.5]))

    def test_would_block_then_a_failed_socket_is_a_refusal_not_a_timeout(self):
        # Windows reports a failed non-blocking connect in select's exception list, not as writable.
        error, selected = self.connect(-1, oslayer.WSAEWOULDBLOCK, ready=False, so_error=10061, failed=True)
        self.assertIsInstance(error, ConnectionRefusedError)
        self.assertEqual((error.errno, selected), (10061, [1.5]))

    def test_would_block_then_another_code_in_so_error(self):
        error, selected = self.connect(-1, oslayer.WSAEWOULDBLOCK, so_error=10060)
        # Not a refusal. On Windows OSError(10060) is a TimeoutError: Python maps the Winsock codes itself.
        self.assertIsInstance(error, OSError)
        self.assertNotIsInstance(error, ConnectionRefusedError)
        self.assertEqual((error.errno, selected), (10060, [1.5]))


@unittest.skipUnless(CHANNEL, "the inbox needs its control socket")
class Wiring(unittest.TestCase):
    """inbox.py with oslayer stood in for: a refusal stops InboxServer, inbox serve and inbox open before inbox.lock
    or the log; a pass lets them go on as today. sys.platform stays as it is, and on Windows the stand-in keeps the
    real control socket."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name).resolve() / "home"
        self.seen = []

    def tearDown(self):
        self._tmp.cleanup()

    def layer(self, answer):
        def check_home(path):
            self.seen.append((path, (self.home / "logs").exists(), (self.home / "inbox.lock").exists()))
            return answer
        return types.SimpleNamespace(**dict(vars(oslayer), check_home=check_home, owned=mock.Mock(return_value=answer)))

    def test_a_refused_home_starts_no_inbox(self):
        with patch_all("oslayer", self.layer("the Signoff home is not yours; move it")):
            with self.assertRaises(signoff.DecisionsError) as caught:
                signoff.InboxServer(self.home)
        self.assertEqual(str(caught.exception), "the Signoff home is not yours; move it")
        self.assertEqual(self.seen, [(str(self.home), False, False)])
        self.assertFalse((self.home / "inbox.lock").exists())
        self.assertFalse((self.home / "inbox.sock").exists())

    def test_a_home_that_passes_starts_the_inbox(self):
        with patch_all("oslayer", self.layer(None)):
            server = signoff.InboxServer(self.home)
        try:
            self.assertEqual(self.seen, [(str(self.home), False, False)])
            self.assertTrue((self.home / "inbox.lock").exists())
        finally:
            server.close()

    def open(self, answer):
        out, err, started = io.StringIO(), io.StringIO(), []

        def popen(*args, **kwargs):
            started.append((args, kwargs))
            raise OSError("no child in this test")
        with patch_all("oslayer", self.layer(answer)), mock.patch.object(subprocess, "Popen", popen), \
                mock.patch.dict(os.environ, SIGNOFF_INBOX_HOME=str(self.home)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = signoff.main(["inbox", "open", "--no-open"])
        return code, out.getvalue(), err.getvalue(), started

    def test_inbox_open_on_a_refused_home_makes_no_log(self):
        code, out, err, started = self.open("the Signoff home is not yours; move it")
        self.assertEqual((code, out, err, started), (1, "", "signoff: the Signoff home is not yours; move it\n", []))
        self.assertEqual(self.seen, [(str(self.home), False, False)])
        self.assertFalse((self.home / "logs").exists())

    def test_inbox_open_on_a_home_that_passes_makes_its_log_after_the_check(self):
        code, out, err, started = self.open(None)
        self.assertEqual((code, out, len(started)), (1, "", 1), err)  # the stand-in Popen fails: that is all
        self.assertIn("no child in this test", err)
        self.assertEqual(self.seen, [(str(self.home), False, False)])
        self.assertTrue((self.home / "logs" / "inbox.log").is_file())

    def test_inbox_open_starts_the_inbox_detached(self):
        # AD-40: start_new_session does nothing on Windows; there the child gets its own console-less process group,
        # and leaves every job that lets it (PC-2: an Orca tab's job ends with the tab; LeavesTheTabsJob).
        kwargs = self.open(None)[3][0][1]
        if WINDOWS:
            self.assertEqual(kwargs.get("creationflags"), subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                             | subprocess.CREATE_BREAKAWAY_FROM_JOB)
            self.assertNotIn("start_new_session", kwargs)
        else:
            self.assertIs(kwargs.get("start_new_session"), True)
            self.assertNotIn("creationflags", kwargs)

    @unittest.skipUnless(WINDOWS, "a job's refusal of breakaway is Windows'")
    def test_a_job_that_refuses_breakaway_still_gets_the_inbox(self):
        # CreateProcess refuses CREATE_BREAKAWAY_FROM_JOB with ERROR_ACCESS_DENIED in a job without BREAKAWAY_OK:
        # then the child starts in it, as before AD-40 took breakaway. Any other error is not tried again.
        for first, calls in ((OSError(None, "Access is denied", None, 5), 2), (OSError(None, "not found", None, 2), 1)):
            started = []

            def popen(*args, **kwargs):
                started.append(kwargs.get("creationflags"))
                raise first if len(started) == 1 else OSError("no child in this test")
            with patch_all("oslayer", self.layer(None)), mock.patch.object(subprocess, "Popen", popen), \
                    mock.patch.dict(os.environ, SIGNOFF_INBOX_HOME=str(self.home)), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(signoff.main(["inbox", "open", "--no-open"]), 1)
            plain = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            self.assertEqual(started, [plain | subprocess.CREATE_BREAKAWAY_FROM_JOB, plain][:calls], first)

    def test_inbox_serve_on_a_refused_home_exits_1(self):
        err = io.StringIO()
        with patch_all("oslayer", self.layer("the Signoff home is not yours; move it")), \
                mock.patch.dict(os.environ, SIGNOFF_INBOX_HOME=str(self.home)), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(err):
            code = signoff.main(["inbox", "serve"])
        self.assertEqual((code, out.getvalue(), err.getvalue()), (1, "", "signoff: the Signoff home is not yours; move it\n"))
        self.assertEqual(self.seen, [(str(self.home), False, False)])
        for name in ("inbox.lock", "inbox.sock", "inbox.json", "logs"):
            self.assertFalse((self.home / name).exists(), name)

    def test_an_orphan_round_is_read_only_when_the_owner_check_says_so(self):
        self.home.mkdir()
        path = self.home / "round-01.json"
        path.write_text("{}", encoding="utf-8")
        server = types.SimpleNamespace(done_cache={})
        for owned in (False, True):
            layer = self.layer(owned)
            with patch_all("oslayer", layer):
                self.assertIs(inbox.InboxServer._open_round(server, path), owned)
            layer.owned.assert_called_once_with(str(path))


@unittest.skipUnless(WINDOWS, "job objects are Windows'")
class LeavesTheTabsJob(unittest.TestCase):
    """W5 under Orca (PC-2, 12-16): an inbox started from an Orca tab ended when the tab closed. The tab's job allows
    breakaway (LimitFlags BREAKAWAY_OK), and the inbox started without it. Here a job of the test's own stands for
    the tab, and a nested one for Claude Code's (BREAKAWAY_OK | SILENT_BREAKAWAY_OK | KILL_ON_JOB_CLOSE, PC-1).
    `inbox open` runs in them as the mod runs it (python.exe -I -S -B), and the tab's close is TerminateJobObject.
    Beside it a control child starts with the old flags, so a test shows that its jobs hold such a child. Real
    processes, so every step goes to stderr first."""

    TAB, CLAUDE_CODE, PY_LAUNCHER = 0x800, 0x800 | 0x1000 | 0x2000, 0x1000 | 0x2000  # BREAKAWAY_OK, SILENT, KILL_ON_CLOSE
    # Waits for "go", so the test can put it in its jobs first; then starts the control child with the flags the
    # inbox had before, prints its pid, and is `signoff inbox open --no-open`.
    HELPER = "\n".join((
        "import runpy, subprocess, sys",
        "if sys.stdin.readline().strip() != 'go':",
        "    sys.exit(3)",
        "control = subprocess.Popen([sys.executable, '-I', '-S', '-c', 'import time; time.sleep(120)'],",
        "    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,",
        "    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)",
        "print(control.pid, flush=True)",
        "sys.argv = [sys.argv[1], 'inbox', 'open', '--no-open']",
        "runpy.run_path(sys.argv[0], run_name='__main__')"))

    @classmethod
    def setUpClass(cls):
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)  # its own object: nobody else's argtypes change
        handle, dword, bool_ = ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL
        for name, restype, argtypes in (
                ("CreateJobObjectW", handle, (ctypes.c_void_p, wintypes.LPCWSTR)),
                ("SetInformationJobObject", bool_, (handle, ctypes.c_int, ctypes.c_void_p, dword)),
                ("AssignProcessToJobObject", bool_, (handle, handle)),
                ("TerminateJobObject", bool_, (handle, wintypes.UINT)),
                ("IsProcessInJob", bool_, (handle, handle, ctypes.POINTER(bool_))),
                ("OpenProcess", handle, (dword, bool_, dword)),
                ("TerminateProcess", bool_, (handle, wintypes.UINT)),
                ("WaitForSingleObject", dword, (handle, dword)),
                ("CloseHandle", bool_, (handle,))):
            f = getattr(k, name)
            f.restype, f.argtypes = restype, argtypes
        cls.k, cls.ctypes = k, ctypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", dword), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", dword),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", dword), ("SchedulingClass", dword)]

        class Extended(ctypes.Structure):  # BREAKAWAY_OK, SILENT and KILL_ON_JOB_CLOSE need the extended form
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", ctypes.c_uint64 * 6),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
        cls.Extended = Extended

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(support.cleanup_held, tmp)  # runs last: after `inbox stop`, the inbox still holds its log
        self.home = Path(tmp.name).resolve() / "home"
        self.env = dict(os.environ, SIGNOFF_INBOX_HOME=str(self.home))
        self.env.pop("SIGNOFF_PORT", None)
        self.script = str(Path(signoff.__file__).resolve())
        self.addCleanup(lambda: subprocess.run([sys.executable, "-I", "-B", self.script, "inbox", "stop"], env=self.env,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60))

    def fail_on(self, ok, call):
        if not ok:
            code = self.ctypes.get_last_error()
            print("  W5 %s failed (Windows error %d)" % (call, code), file=sys.stderr, flush=True)
            raise OSError(code, "%s failed (Windows error %d)" % (call, code))

    def job(self, flags):
        job = self.k.CreateJobObjectW(None, None)
        self.fail_on(job, "CreateJobObjectW")
        self.addCleanup(self.k.CloseHandle, job)
        info = self.Extended()
        info.BasicLimitInformation.LimitFlags = flags
        self.fail_on(self.k.SetInformationJobObject(job, 9, self.ctypes.byref(info), self.ctypes.sizeof(info)),
                     "SetInformationJobObject")  # 9: JobObjectExtendedLimitInformation
        return job

    def process(self, pid, terminate=False):
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, and PROCESS_TERMINATE for the control
        handle = self.k.OpenProcess(0x00100000 | 0x1000 | (0x0001 if terminate else 0), False, pid)
        self.fail_on(handle, "OpenProcess")
        self.addCleanup(self.k.CloseHandle, handle)
        if terminate:
            self.addCleanup(self.k.TerminateProcess, handle, 1)  # before the close (LIFO); fails once it has ended
        return handle

    def in_job(self, process, job):
        result = self.ctypes.c_long()
        self.fail_on(self.k.IsProcessInJob(process, job, self.ctypes.byref(result)), "IsProcessInJob")
        return bool(result.value)

    def open_in(self, *jobs):
        """Runs `inbox open --no-open` in the jobs given, outermost first: the inbox's and the control's handles."""
        helper = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", self.HELPER, self.script], env=self.env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(helper.kill)  # a helper left waiting when an assign failed; nothing once it has exited
        for job in jobs:
            self.fail_on(self.k.AssignProcessToJobObject(job, int(helper._handle)), "AssignProcessToJobObject")
        out, err = helper.communicate(b"go\n", timeout=60)
        err = re.sub(rb"http://127\.0\.0\.1:\S+", b"<link>", err)  # a start link holds a token: never in a CI log
        print("  W5 inbox open: exit %s, stdout %r, stderr %r" % (helper.returncode, out, err[-300:]), file=sys.stderr,
              flush=True)
        self.assertEqual(helper.returncode, 0, err)
        self.assertRegex(out, rb"^\d+\r?\n$")  # the control's pid, and nothing from `inbox open`
        control = self.process(int(out), terminate=True)
        log, found, deadline = self.home / "logs" / "inbox.log", [], time.monotonic() + 10
        while not found and time.monotonic() < deadline:  # its pid line comes after the control socket answers
            found = re.findall(r"\(pid (\d+)\)", log.read_text(encoding="utf-8", errors="replace"))
            time.sleep(0 if found else 0.1)
        self.assertTrue(found, "no pid line in the inbox's log")
        return self.process(int(found[-1])), control

    def alive_after(self, process, ms):
        return self.k.WaitForSingleObject(process, ms) == 0x102  # WAIT_TIMEOUT: it has not ended

    def test_the_inbox_outlives_the_tab(self):
        tab = self.job(self.TAB)
        inbox_process, control = self.open_in(tab, self.job(self.CLAUDE_CODE))
        in_tab = (self.in_job(inbox_process, tab), self.in_job(control, tab))
        self.fail_on(self.k.TerminateJobObject(tab, 1), "TerminateJobObject")
        alive = (self.alive_after(inbox_process, 3000), self.alive_after(control, 3000))
        print("  W5 tab + Claude Code: (inbox, control) in the tab's job %s, alive after its end %s" % (in_tab, alive),
              file=sys.stderr, flush=True)
        # The control stays in the tab's job and ends with it, as the inbox did on PC-2; the inbox leaves it.
        self.assertEqual((in_tab, alive), ((False, True), (True, False)))

    def test_the_py_launchers_job_is_measured(self):
        # signoff.cmd starts Python through py, which keeps it in a job of its own (SILENT_BREAKAWAY_OK |
        # KILL_ON_JOB_CLOSE, PC-1). Whether an explicit breakaway leaves a job that has SILENT but not BREAKAWAY_OK is
        # not in Microsoft's text: recorded, not asserted; the inbox starts either way.
        tab = self.job(self.TAB)
        inbox_process, control = self.open_in(tab, self.job(self.PY_LAUNCHER))
        print("  W5 tab + py launcher: (inbox, control) in the tab's job %s"
              % ((self.in_job(inbox_process, tab), self.in_job(control, tab)),), file=sys.stderr, flush=True)

    def test_a_job_without_breakaway_still_gets_the_inbox(self):
        # The fallback: the inbox starts in the job, and ends with it (a known limit of such a host).
        strict = self.job(0)
        inbox_process, control = self.open_in(strict)
        in_strict = (self.in_job(inbox_process, strict), self.in_job(control, strict))
        self.fail_on(self.k.TerminateJobObject(strict, 1), "TerminateJobObject")
        alive = (self.alive_after(inbox_process, 3000), self.alive_after(control, 3000))
        print("  W5 a job without breakaway: (inbox, control) in it %s, alive after its end %s" % (in_strict, alive),
              file=sys.stderr, flush=True)
        self.assertEqual((in_strict, alive), ((True, True), (False, False)))


@unittest.skipUnless(WINDOWS, "the control socket through ws2_32 runs on Windows")
class Socket(unittest.TestCase):
    """14b: the inbox's control socket on Windows (AD-37, I1, I13). Every step goes to stderr with its error code
    before any assert, so a red on CI says which step failed; every call that can block runs on a daemon thread
    joined with a limit. Where the listener is under test, the other side is support.unix_connect or
    support.unix_listen, never oslayer."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.closers = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for close in reversed(self.closers):  # the inbox and the sockets first: Windows deletes no open file
            try:
                close()
            except Exception as e:
                self.log("cleanup: %r" % (e,))
        shutil.rmtree(self.tmp, ignore_errors=True)
        if os.path.exists(self.tmp):
            self.log("the temporary folder stayed")

    def log(self, text):
        sys.stderr.write("\n  14b %s\n" % text.replace(self.tmp, "<tmp>"))
        sys.stderr.flush()

    def call(self, name, fn, limit=10.0):
        """fn() on a daemon thread joined with limit: (value, error, seconds), logged; a hang fails the test."""
        box, started = {}, time.monotonic()

        def run():
            try:
                box["value"] = fn()
            except BaseException as e:
                box["error"] = e
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(limit)
        seconds = time.monotonic() - started
        if thread.is_alive():
            self.log("%s: hang, no return within %.0f s" % (name, limit))
            self.fail("%s: hang" % name)
        error = box.get("error")
        self.log("%s: %.2f s, %s" % (name, seconds, "ok" if error is None else "%s %r (errno %s, winerror %s)" % (
            type(error).__name__, error, getattr(error, "errno", None), getattr(error, "winerror", None))))
        return box.get("value"), error, seconds

    def stat(self, path):
        try:
            st = os.lstat(path)
        except OSError as e:
            self.log("lstat %s: %r" % (path, e))
            return None
        self.log("lstat %s: mode %o, reparse tag %#x, attributes %#x" % (
            path, st.st_mode, getattr(st, "st_reparse_tag", 0), getattr(st, "st_file_attributes", 0)))
        return st

    def listen(self, path):
        listener, error, _ = self.call("oslayer.listen", lambda: oslayer.listen(path))
        self.assertIsNone(error)
        self.closers.append(listener.close)
        return listener

    def dead(self, path):
        """A socket file nothing listens on: bound and closed through support.unix_listen."""
        close = support.unix_listen(path)
        close()
        self.assertEqual(getattr(self.stat(path), "st_reparse_tag", None), oslayer.SOCKET_TAG)

    def home(self):
        home = os.path.join(self.tmp, "home")
        os.mkdir(home, 0o700)
        return home

    def inbox(self, home):
        server, error, _ = self.call("InboxServer", lambda: inbox.InboxServer(Path(home)), limit=30)
        if server is not None:
            self.closers.append(server.close)
        return server, error

    def test_the_socket_file_is_the_user_s_alone(self):
        path = os.path.join(self.tmp, "inbox.sock")
        listener = self.listen(path)
        st = self.stat(path)
        api = oslayer._api()
        user, token_owner = oslayer._token(api)
        h = oslayer._open(api, path, oslayer.READ_CONTROL, oslayer.OPEN_REPARSE | oslayer.BACKUP)
        try:
            owner, control, acl = oslayer._security(api, h)
        finally:
            api.CloseHandle(h)
        entries = oslayer.aces(acl) if acl is not None else None
        inheritable = os.get_handle_inheritable(listener.fileno())
        self.log("socket file: owner %s (TokenUser %s, TokenOwner %s), control %#x, ACEs %r; listener inheritable %r"
                 % (owner, user, token_owner, control, entries, inheritable))
        p = subprocess.run(["icacls", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, errors="replace", timeout=120)
        self.log("icacls -> %d: %s" % (p.returncode, p.stdout.strip()))  # an outside view, logged only
        self.assertEqual(st.st_reparse_tag, oslayer.SOCKET_TAG)
        self.assertIn(owner, (user, token_owner))
        self.assertIsNotNone(acl)
        self.assertIsNone(oslayer.foreign(acl, user, False))
        self.assertIs(inheritable, False)

    def test_a_foreign_entry_on_the_socket_file_stops_the_inbox(self):
        path = os.path.join(self.tmp, "inbox.sock")
        with mock.patch.object(oslayer, "foreign", return_value="gives access to %s" % EVERYONE):
            _, error, _ = self.call("oslayer.listen, foreign stood in", lambda: oslayer.listen(path))
        self.assertIsInstance(error, oslayer.Refused)
        self.assertIn(EVERYONE, str(error))
        self.assertIn(path, str(error))
        self.stat(path)  # the file stays: nothing is removed, the next start finds it dead
        _, error, _ = self.call("unix_connect after the refusal", lambda: support.unix_connect(path, 5))
        self.assertEqual(getattr(error, "errno", None), 10061)  # the listener was closed

    def test_a_dead_socket_file_is_replaced(self):
        home = self.home()
        path = os.path.join(home, "inbox.sock")
        self.dead(path)
        server, error = self.inbox(home)
        self.assertIsNone(error)
        self.assertEqual(getattr(self.stat(path), "st_reparse_tag", None), oslayer.SOCKET_TAG)
        client, error, _ = self.call("unix_connect to the new inbox", lambda: support.unix_connect(path, 5))
        self.assertIsNone(error)
        with client:
            client.sendall(b'{"op": "open"}\n')
            line, error, _ = self.call("the reply", lambda: client.makefile("rb").readline(65536))
        self.log("reply: %d bytes" % len(line or b""))  # never the link itself
        self.assertTrue(json.loads(line.decode("utf-8"))["link"].startswith("http://127.0.0.1:"))
        reply, error, _ = self.call("inbox_request", lambda: inbox.inbox_request(home, "rows", project="0" * 16))
        self.assertIsNone(error)
        self.assertEqual(reply["rounds"], [])

    def test_anything_else_at_the_path_stops_the_inbox(self):
        home = self.home()
        path = os.path.join(home, "inbox.sock")
        with open(path, "wb") as f:
            f.write(b"keep")
        _, error = self.inbox(home)
        self.assertIsInstance(error, inbox.DecisionsError)
        self.assertIn("not the inbox's socket", str(error))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"keep")
        os.unlink(path)
        self.closers.append(support.unix_listen(path))  # a live listener: its socket file stays
        _, error = self.inbox(home)
        self.assertIsInstance(error, inbox.DecisionsError)
        self.assertIn("something listens", str(error))
        self.assertEqual(getattr(self.stat(path), "st_reparse_tag", None), oslayer.SOCKET_TAG)
        self.assertFalse(os.path.exists(os.path.join(home, "inbox.json")))

    def test_a_path_too_long_is_refused_before_winsock(self):
        folder = os.path.join(self.tmp, "d" * max(1, oslayer.MAX_SOCKET_PATH - len(self.tmp)))
        os.mkdir(folder)
        path = os.path.join(folder, "inbox.sock")
        self.log("path: %d bytes" % len(os.fsencode(path)))
        for name, fn in (("listen", lambda: oslayer.listen(path)), ("connect", lambda: oslayer.connect(path, 1))):
            _, error, _ = self.call(name, fn)
            self.assertIsInstance(error, OSError)
            self.assertNotIsInstance(error, ConnectionRefusedError)
        self.assertEqual(os.listdir(folder), [])

    def test_closing_the_listener_frees_a_blocked_accept(self):
        listener = self.listen(os.path.join(self.tmp, "inbox.sock"))
        box = {}

        def accept():
            try:
                box["value"] = listener.accept()
            except BaseException as e:
                box["error"] = e
        thread = threading.Thread(target=accept, daemon=True)
        thread.start()
        thread.join(0.5)
        self.log("accept after 0.5 s: %s" % ("blocked" if thread.is_alive() else "returned %r" % (box,)))
        self.assertTrue(thread.is_alive())
        listener.close()
        thread.join(5)
        error = box.get("error")
        self.log("accept after the close: %s, %r (errno %s)" % ("hang" if thread.is_alive() else "returned", error,
                                                                getattr(error, "errno", None)))
        self.assertFalse(thread.is_alive(), "accept: hang after the close")
        self.assertIsInstance(error, OSError)
        _, error, seconds = self.call("accept on the closed listener", listener.accept, limit=5)
        self.assertIsInstance(error, OSError)

    def test_a_connect_and_an_accept_carry_4096_bytes_each_way(self):
        path = os.path.join(self.tmp, "inbox.sock")
        listener = self.listen(path)
        client, error, _ = self.call("oslayer.connect", lambda: oslayer.connect(path, 5))
        self.assertIsNone(error)
        self.closers.append(client.close)
        accepted, error, _ = self.call("accept", listener.accept)
        self.assertIsNone(error)
        conn = accepted[0]
        self.closers.append(conn.close)
        self.log("client timeout %r, inheritable %r; accepted inheritable %r" % (
            client.gettimeout(), client.get_inheritable(), conn.get_inheritable()))
        conn.settimeout(5)
        data = os.urandom(4096)
        _, error, _ = self.call("client sendall", lambda: client.sendall(data))
        self.assertIsNone(error)
        got, error, _ = self.call("accepted recv", lambda: self.read(conn, 4096))
        _, error2, _ = self.call("accepted sendall", lambda: conn.sendall(data[::-1]))
        back, error3, _ = self.call("client recv", lambda: self.read(client, 4096))
        self.assertEqual((got, back), (data, data[::-1]))
        self.assertEqual(client.gettimeout(), 5)
        self.assertIs(client.get_inheritable(), False)
        self.assertIs(conn.get_inheritable(), False)

    @staticmethod
    def read(sock, count):
        got = b""
        while len(got) < count:
            part = sock.recv(count - len(got))
            if not part:
                break
            got += part
        return got

    def test_the_connect_errors_of_a_missing_and_a_dead_socket(self):
        missing, dead = os.path.join(self.tmp, "missing.sock"), os.path.join(self.tmp, "dead.sock")
        self.dead(dead)
        for path in (missing, dead):  # the independent client's codes, logged beside oslayer's
            self.call("unix_connect %s" % os.path.basename(path), lambda: support.unix_connect(path, 2))
        _, error, _ = self.call("oslayer.connect missing.sock", lambda: oslayer.connect(missing, 2))
        self.assertIsInstance(error, OSError)  # any OSError: the callers read it as no inbox
        _, error, _ = self.call("oslayer.connect dead.sock", lambda: oslayer.connect(dead, 2))
        self.assertIsInstance(error, ConnectionRefusedError)
        self.assertEqual(error.errno, 10061)

    def test_a_connect_is_bounded_by_its_timeout(self):
        # A listener that never accepts, its backlog 1: each connect must come back within its timeout, whether it
        # gets in, is refused or waits.
        path = os.path.join(self.tmp, "inbox.sock")
        self.closers.append(support.unix_listen(path))
        api, arms = oslayer._api(), []
        real_connect, real_select = api.connect, oslayer.select.select

        def spy_connect(*args):  # which arm the real connect takes: ConnectArms covers each on every OS
            result = real_connect(*args)
            arms.append("connect %d, code %d" % (result, api.ctypes.get_last_error() if result else 0))
            return result

        def spy_select(*args):
            ready = real_select(*args)
            arms.append("select: %s" % ("ready" if ready[1] or ready[2] else "nothing in time"))
            return ready
        for n in range(6):
            del arms[:]
            with mock.patch.object(api, "connect", spy_connect), mock.patch.object(oslayer.select, "select", spy_select):
                sock, error, seconds = self.call("oslayer.connect %d" % n, lambda: oslayer.connect(path, 1.0), limit=10)
            self.log("connect %d took: %s" % (n, "; ".join(arms)))
            if sock is not None:
                self.closers.append(sock.close)
            self.assertLess(seconds, 3)
            self.assertTrue(sock is not None or isinstance(error, OSError), error)


@unittest.skipUnless(WINDOWS, "the home's ACL check runs on Windows")
class Home(unittest.TestCase):
    """The check on real NTFS. Every measurement goes to stderr before any assert, so a red on CI says what was
    there. The read-backs use icacls, PowerShell and whoami, never oslayer."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp()
        cls.user, cls.user_name = cls.whoami()
        api = oslayer._api()
        token_user, token_owner = oslayer._token(api)
        cls.log("Python %s; whoami %s (%s); TokenUser %s; TokenOwner %s" % (
            sys.version.split()[0], cls.user, cls.user_name, token_user, token_owner))
        fresh = os.path.join(cls.base, "fresh")
        os.mkdir(fresh, 0o700)
        os.mkdir(os.path.join(fresh, "sub"), 0o700)
        for path in (fresh, os.path.join(fresh, "sub")):
            cls.read_acl(path)  # logged: a new folder and a subfolder, as this Python makes them

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)
        if os.path.exists(cls.base):
            cls.log("the temporary folder stayed")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=self.base)

    @classmethod
    def log(cls, text):
        sys.stderr.write("\n  15b %s\n" % text)
        sys.stderr.flush()

    @classmethod
    def run_tool(cls, *args, **kwargs):
        p = subprocess.run(list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                           errors="replace", timeout=120, **kwargs)
        cls.log("%s -> %d: %s" % (" ".join(args[:3]), p.returncode, p.stdout.strip()))
        return p

    @classmethod
    def whoami(cls):
        """(SID, DOMAIN\\name lower-cased) of the user running the tests."""
        p = cls.run_tool("whoami", "/user", "/fo", "csv", "/nh")
        return re.findall(r"S-1-[0-9-]+", p.stdout)[-1], p.stdout.split('","')[0].strip().strip('"').lower()

    @classmethod
    def read_acl(cls, path):
        """Two readings of path's DACL, neither through oslayer, each logged raw before anything is made of it:
        (powershell, icacls), each None when that reader failed. PowerShell's: (SDDL, protected, rules as (SID, Allow
        or Deny, rights, inherited, inheritance flags)). icacls's: its entries, lower-cased ("name:(oi)(ci)(f)"; an
        inherited one carries "(i)")."""
        script = ("$a = Get-Acl -LiteralPath $env:SIGNOFF_ACL_PATH; $a.Sddl; [string]$a.AreAccessRulesProtected; "
                  "foreach ($r in $a.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) { "
                  "'{0} {1} {2} {3} {4}' -f $r.IdentityReference.Value, $r.AccessControlType, [int]$r.FileSystemRights, "
                  "$r.IsInherited, ($r.InheritanceFlags -replace ' ', '') }")
        exe = shutil.which("powershell") or "powershell"
        # The CI step runs in pwsh 7, whose PSModulePath Windows PowerShell would inherit and then fail to load
        # Get-Acl's module: without it, Windows PowerShell builds its own.
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        env["SIGNOFF_ACL_PATH"] = path
        p = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", script], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True, errors="replace", timeout=120, env=env)
        cls.log("Get-Acl (%s) %s -> %d: %s" % (exe, path, p.returncode, p.stdout.strip()))
        lines, ps = p.stdout.strip().splitlines(), None
        if p.returncode == 0 and len(lines) >= 2 and lines[1] in ("True", "False") and lines[0].startswith("O:"):
            ps = (lines[0], lines[1] == "True", frozenset(tuple(line.split()) for line in lines[2:]))
        q = subprocess.run(["icacls", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                           errors="replace", timeout=120)
        cls.log("icacls %s -> %d: %s" % (path, q.returncode, q.stdout.strip()))
        lines, entries = q.stdout.splitlines(), []
        if q.returncode == 0 and lines and lines[0].startswith(path + " "):
            lines[0] = lines[0][len(path):]
            entries = [line.strip().lower() for line in lines
                       if line.strip() and not line.strip().startswith("Successfully processed")]
        return ps, frozenset(entries) or None

    def snapshot(self, path):
        """Both readings, for an unchanged-DACL compare: the test fails when neither reader worked."""
        got = self.read_acl(path)
        self.assertTrue(any(r is not None for r in got), "neither Get-Acl nor icacls read %s" % path)
        return got

    def assert_ours(self, path):
        """The inbox's DACL on path, by every reader that worked (one at least): protected, and exactly full access,
        inherited by files and folders, for SY, BA and the user. icacls shows no protection bit: no inherited entry
        there, under a parent with inheritable entries, says the same."""
        ps, entries = self.snapshot(path)
        if ps is not None:
            self.assertTrue(ps[1], ps[0])
            self.assertEqual(ps[2], {(sid, "Allow", str(FULL), "False", "ContainerInherit,ObjectInherit")
                                     for sid in (SY, BA, self.user)})
        if entries is not None:
            self.assertEqual(entries, {"%s:(oi)(ci)(f)" % name for name in
                                       ("nt authority\\system", "builtin\\administrators", self.user_name)})

    def assert_not_foreign(self, path):
        """No reader that worked (one at least) shows a rule for anyone but SY, BA, OW or the user."""
        ps, entries = self.snapshot(path)
        if ps is not None:
            self.assertFalse({r for r in ps[2] if r[0] not in (SY, BA, OW, self.user)}, ps[0])
        if entries is not None:
            names = {e.split(":(", 1)[0] for e in entries}
            self.assertFalse(names - {"nt authority\\system", "builtin\\administrators", "owner rights",
                                      self.user_name}, entries)

    def home(self, *files, name="home"):
        """A home made as the inbox makes it, with folders and empty files at the given relative paths."""
        home = os.path.join(self.tmp, name)
        os.mkdir(home, 0o700)
        for rel in files:
            path = os.path.join(home, rel)
            os.makedirs(os.path.dirname(path), 0o700, exist_ok=True)
            open(path, "wb").close()
        return home

    def grant_everyone(self, path, how="F"):
        self.assertEqual(self.run_tool("icacls", path, "/grant", "*%s:%s" % (EVERYONE, how)).returncode, 0)

    def check(self, home):
        line = oslayer.check_home(home)
        self.log("check_home(%s): %r" % (os.path.relpath(home, self.tmp), line))
        if line is not None:
            self.assertNotIn("\n", line)
            self.assertNotIn("Traceback", line)
            self.assertIn(home, line)
        return line

    def junction(self, link, target):
        self.assertEqual(self.run_tool("cmd", "/c", "mklink", "/J", link, target).returncode, 0)

    def test_a_home_that_is_a_junction_or_a_link_is_refused(self):
        target = self.home("runs\\x.json", name="target")
        before = self.snapshot(target)
        link = os.path.join(self.tmp, "junction")
        self.junction(link, target)
        line = self.check(link)
        self.assertIn("reparse point", line)
        self.assertEqual(self.snapshot(target), before)
        link = os.path.join(self.tmp, "symlink")
        try:
            os.symlink(target, link, target_is_directory=True)
        except OSError as e:
            self.log("no symlink could be made (%s): that case is skipped" % e)
        else:
            self.assertIn("reparse point", self.check(link))
            self.assertEqual(self.snapshot(target), before)
        self.assertIsNone(self.check(target))  # the twin: the plain folder passes

    def test_a_fresh_home_gets_the_protected_dacl_and_stays_usable(self):
        home = self.home("runs\\x.json", "inbox.lock")
        self.assertIsNone(self.check(home))
        self.assert_ours(home)
        for rel in ("runs\\x.json", "runs"):
            self.assert_not_foreign(os.path.join(home, rel))
        # The user can still use it: a DACL that locks the user out goes red here, and in the folder's cleanup.
        self.log("using the home as the user")
        for folder in (home, os.path.join(home, "runs"), os.path.join(home, "new")):
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "probe.txt")
            with open(path, "w") as f:
                f.write("probe")
            with open(path) as f:
                self.assertEqual(f.read(), "probe")
            self.assertIn("probe.txt", os.listdir(folder))
            os.remove(path)
            self.assertNotIn("probe.txt", os.listdir(folder))
            self.log("created, read, listed and deleted a file in %s" % os.path.relpath(folder, self.tmp))
        shutil.rmtree(home)
        self.assertFalse(os.path.exists(home))
        self.log("the home and all in it are gone again")

    def test_a_foreign_ace_anywhere_is_refused_and_the_dacl_stays(self):
        tree = ("requests\\x\\y.json", "runs\\x.json", "inbox.lock")
        for rel in tree:
            with self.subTest(rel):
                home = self.home(*tree, name="home-" + rel.replace("\\", "-"))
                self.grant_everyone(os.path.join(home, rel))
                before = self.snapshot(home)
                line = self.check(home)
                self.assertIn(rel, line)
                self.assertIn(EVERYONE, line)
                self.assertEqual(self.snapshot(home), before)
                self.assertTrue(os.path.exists(os.path.join(home, rel)))  # nothing removed
        self.assertIsNone(self.check(self.home(*tree, name="twin")))

    def test_a_junction_inside_the_home_is_refused_as_a_reparse_point(self):
        home, other = self.home("inbox.lock"), self.home("x.json", name="other")
        self.junction(os.path.join(home, "runs"), other)
        line = self.check(home)
        self.assertIn("runs", line)
        self.assertIn("reparse point", line)
        self.assertNotIn("x.json", line)  # not walked into
        self.assertIsNone(self.check(self.home("runs\\x.json", "inbox.lock", name="twin")))

    def test_a_live_inbox_sock_in_the_home_passes_and_one_anywhere_else_does_not(self):
        home = self.home("runs\\x.json")
        close = support.unix_listen(os.path.join(home, "inbox.sock"))
        try:
            st = os.lstat(os.path.join(home, "inbox.sock"))
            self.log("inbox.sock: mode %o, tag %#x, attributes %#x" % (st.st_mode, getattr(st, "st_reparse_tag", 0),
                                                                       getattr(st, "st_file_attributes", 0)))
            self.assertIsNone(self.check(home))
        finally:
            close()
        nested = self.home("runs\\x.json", name="nested")
        close = support.unix_listen(os.path.join(nested, "runs", "inbox.sock"))
        try:
            self.assertIn("runs\\inbox.sock", self.check(nested))
        finally:
            close()
        other = self.home("x.json", name="other")
        named = self.home(name="named")
        self.junction(os.path.join(named, "inbox.sock"), other)
        self.assertIn("inbox.sock", self.check(named))

    def test_more_than_ten_thousand_entries_are_refused_before_any_write(self):
        home = self.home()
        runs = os.path.join(home, "runs")
        os.mkdir(runs, 0o700)
        for n in range(oslayer.MAX_ENTRIES):  # with runs: one entry too many
            open(os.path.join(runs, "%05d.json" % n), "wb").close()
        before = self.snapshot(home)
        writes = []
        real = oslayer._set_dacl
        with mock.patch.object(oslayer, "_set_dacl", lambda *a: (writes.append(a), real(*a))):
            started = time.monotonic()
            line = self.check(home)
            self.log("%d entries: %.1f s" % (oslayer.MAX_ENTRIES + 1, time.monotonic() - started))
            self.assertIn("more than 10000", line)
            self.assertIn("move the home away", line)
            self.assertEqual((writes, self.snapshot(home)), ([], before))
            os.remove(os.path.join(runs, "00000.json"))  # the twin: exactly MAX_ENTRIES
            started = time.monotonic()
            line = self.check(home)
            self.log("%d entries: %.1f s" % (oslayer.MAX_ENTRIES, time.monotonic() - started))
        self.assertIsNone(line)
        self.assertEqual(len(writes), 1)

    def test_a_home_under_an_open_parent_passes_when_nothing_in_it_is_foreign(self):
        parent = os.path.join(self.tmp, "open")
        os.mkdir(parent)
        self.grant_everyone(parent, "(OI)(CI)F")
        for name, foreign in (("home", False), ("twin", True)):
            home = os.path.join(parent, name)
            os.mkdir(home)  # no mode: it inherits the open parent's ACEs on every Python
            os.mkdir(os.path.join(home, "runs"))
            for rel in ("runs\\x.json", "inbox.lock"):
                open(os.path.join(home, rel), "wb").close()
            if foreign:
                self.grant_everyone(os.path.join(home, "runs", "x.json"))
            for rel in ("", "runs", "runs\\x.json"):
                self.read_acl(os.path.join(home, rel))  # logged: before the check
            line = self.check(home)
            if foreign:
                self.assertIn("runs\\x.json", line)
                continue
            self.assertIsNone(line)
            self.assert_ours(home)
            for rel in ("runs", "runs\\x.json", "inbox.lock"):  # the inherited part was ours by the second walk
                self.assert_not_foreign(os.path.join(home, rel))

    def test_an_entry_made_between_the_walk_and_the_dacl_is_caught_by_the_second_walk(self):
        home = self.home("runs\\x.json")
        real = oslayer._set_dacl

        def racing(*args):
            late = os.path.join(home, "runs", "late.json")
            open(late, "wb").close()
            self.grant_everyone(late)
            return real(*args)
        with mock.patch.object(oslayer, "_set_dacl", racing):
            line = self.check(home)
        self.assertIn("runs\\late.json", line)
        self.assert_ours(home)  # the DACL is already on: only stricter
        self.assertIsNone(self.check(self.home("runs\\x.json", name="twin")))

    def test_a_home_with_our_dacl_is_not_walked(self):
        home = self.home("runs\\x.json", "inbox.lock")
        real = oslayer._security
        for expect in (1 + 2 * 3, 1):  # the first check: the home, then three entries twice; the second: the home
            with mock.patch.object(oslayer, "_security", side_effect=real) as reads:
                self.assertIsNone(self.check(home))
            self.log("GetSecurityInfo reads: %d" % reads.call_count)
            self.assertEqual(reads.call_count, expect)

    def test_a_round_file_is_owned_by_the_user(self):
        path = os.path.join(self.home(), "round-01.json")
        open(path, "wb").close()
        self.assertTrue(oslayer.owned(path))
        self.assertFalse(oslayer.owned(path + ".missing"))  # an error is a no
        # inbox.py's Windows arm with the real module: _open_round reads only done_cache, and only past an answers file.
        self.assertIs(inbox.oslayer, oslayer)
        server = types.SimpleNamespace(done_cache={})
        self.assertIs(inbox.InboxServer._open_round(server, Path(path)), True)
        self.assertIs(inbox.InboxServer._open_round(server, Path(path + ".missing")), False)

    def test_an_entry_or_a_home_owned_by_someone_else_is_refused(self):
        home = self.home("runs\\x.json")
        target = os.path.join(home, "runs", "x.json")
        if self.run_tool("icacls", target, "/setowner", "*%s" % SY).returncode:
            self.skipTest("icacls /setowner to SYSTEM failed on this runner: the foreign owner is left to W18")
        line = self.check(home)
        self.assertIn("runs\\x.json", line)
        self.assertIn("owned by %s" % SY, line)
        self.assertFalse(oslayer.owned(target))
        self.assertIs(inbox.InboxServer._open_round(types.SimpleNamespace(done_cache={}), Path(target)), False)
        self.assertTrue(oslayer.owned(os.path.join(home, "runs")))
        home = self.home("runs\\x.json", name="owned")
        if self.run_tool("icacls", home, "/setowner", "*%s" % SY).returncode == 0:
            self.assertIn("owned by %s" % SY, self.check(home))
        self.assertIsNone(self.check(self.home("runs\\x.json", name="twin")))

    def test_any_failure_inside_the_check_is_a_refusal(self):
        home = self.home("runs\\x.json")
        before = self.snapshot(home)
        real, calls = oslayer._api().GetSecurityInfo, []

        def entry_fails(*args):  # the home's read goes through; the first entry's fails
            calls.append(args)
            return 5 if len(calls) == 2 else real(*args)
        with mock.patch.object(oslayer._api(), "GetSecurityInfo", entry_fails):
            line = self.check(home)
        self.assertIn("runs, which cannot be checked", line)
        self.assertEqual(self.snapshot(home), before)
        with mock.patch.object(oslayer._api(), "GetSecurityInfo", mock.Mock(return_value=5)):
            self.assertIn("cannot check", self.check(home))
        with mock.patch.object(oslayer, "aces", side_effect=RuntimeError("a bug")):
            self.assertIn("a bug", self.check(home))
        with mock.patch.object(oslayer, "_token", side_effect=OSError(5, "no token")):
            self.assertIn("no token", self.check(home))
        self.assertIsNone(self.check(home))  # the twin: unpatched, it passes

    W11_READER = r"""
import json, os, sys, time
path, how, seconds = sys.argv[1], sys.argv[2], float(sys.argv[3])
sys.path.insert(0, sys.argv[4])
if how in ("regular", "slow"):  # the plugin's own reader
    from common import read_regular
    def read():
        read_regular(path, 1 << 20)
elif how == "share":  # FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, no ctypes
    import _winapi, msvcrt
    def read():
        h = _winapi.CreateFile(path, 0x80000000, 7, 0, 3, 0, 0)  # GENERIC_READ, OPEN_EXISTING
        with os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY), "rb") as f:
            f.read()
else:  # a plain open, as in the bare replace loop
    def read():
        with open(path, "rb") as f:
            f.read()
reads, errors, end = 0, {}, time.monotonic() + seconds
while time.monotonic() < end:
    try:
        read()
        reads += 1
    except OSError as e:
        key = "%s errno=%s winerror=%s" % (type(e).__name__, e.errno, getattr(e, "winerror", None))
        errors[key] = errors.get(key, 0) + 1
    if how == "slow":  # once a second, as a waiter looks
        time.sleep(1)
print(json.dumps({"reads": reads, "errors": errors}))
"""

    def w11(self, how, write, seconds, pause, count=2):
        """count readers of one kind against one writer: (writes, the writes' errors, each reader's counts)."""
        path = Path(self.tmp, "state-%s.json" % how)
        path.write_text("{}", encoding="utf-8")
        readers = [subprocess.Popen([sys.executable, "-I", "-B", "-c", self.W11_READER, str(path), how,
                                     str(seconds + 1), str(support.ROOT / "plugin" / "signoff")],
                                    stdout=subprocess.PIPE, universal_newlines=True) for _ in range(count)]
        time.sleep(0.5)
        done, errors, end = 0, {}, time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                write(path, '{"n": %d}' % done)
                done += 1
            except OSError as e:
                key = "%s errno=%s winerror=%s" % (type(e).__name__, e.errno, getattr(e, "winerror", None))
                errors[key] = errors.get(key, 0) + 1
            time.sleep(pause)
        return done, errors, [p.communicate(timeout=60)[0].strip() for p in readers]

    def test_w11_replace_while_others_read(self):
        # Logged only, no assert: whether a write through a rename fails while two processes read the file in a tight
        # loop. (a) and (b): common.write_atomic every 50 ms, with its retries; (c) the bare os.replace loop; (d) the
        # same writer with no reader, the runner's base rate; (e) readers that look once a second, as a waiter does.
        def bare(path, text):
            tmp = str(path) + ".tmp"
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, str(path))
        atomic = support.common.write_atomic
        for label, how, write, seconds, pause, count in (
                ("(a) write_atomic, readers through read_regular", "regular", atomic, 10, 0.05, 2),
                ("(b) write_atomic, readers sharing delete", "share", atomic, 10, 0.05, 2),
                ("(c) bare os.replace, plain open readers", "plain", bare, 5, 0, 2),
                ("(d) write_atomic, no reader", "none", atomic, 10, 0.05, 0),
                ("(e) write_atomic, read_regular readers once a second", "slow", atomic, 10, 0.05, 2)):
            done, errors, reads = self.w11(how, write, seconds, pause, count)
            self.log("W11 %s: %d writes, %d failed %r; readers: %s" % (label, done, sum(errors.values()), errors,
                                                                       reads))


if __name__ == "__main__":
    unittest.main()
