"""The inbox's home check on Windows (oslayer.py, AD-38): its pure parts on every OS, its wiring in inbox.py with a
stand-in, and the real check on NTFS (Windows only). Each refusal has a twin that passes, so neither a check that
refuses everything nor one that passes everything stays green."""
import contextlib
import io
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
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


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "the inbox server needs Unix sockets (14b lifts this)")
class Wiring(unittest.TestCase):
    """inbox.py with oslayer stood in for: a refusal stops InboxServer and inbox open before inbox.lock or the log;
    a pass lets them go on as today. sys.platform stays as it is."""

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
        return types.SimpleNamespace(check_home=check_home, owned=mock.Mock(return_value=answer))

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
            started.append(args)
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
