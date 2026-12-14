"""The Windows calls of the inbox's home check (AD-38): the home's owner, a walk of all it holds, and its protected
DACL; and a file's owner. ctypes loads inside the functions, so the file loads on every OS; only inbox.py imports
it, on Windows. It reads no JSON and imports none of the plugin's other files. The SID and ACL bytes are read and
built in plain Python, so the tests check that part on every OS."""
import os
import struct

MAX_ENTRIES = 10000  # the walk's limit, on each walk
SOCKET_TAG = 0x80000023  # IO_REPARSE_TAG_AF_UNIX: inbox.sock reads through lstat as a regular file, so the tag decides
SE_DACL_PROTECTED = 0x1000
FULL = 0x1F01FF  # FILE_ALL_ACCESS, SDDL's FA
INHERIT = 0x03  # OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE
INHERITED = 0x10  # INHERITED_ACE
SYSTEM, ADMINS, OWNER_RIGHTS = "S-1-5-18", "S-1-5-32-544", "S-1-3-4"
ALLOW = (0, 5, 9, 11)  # ACCESS_ALLOWED, its object, callback and callback object kinds
DENY = (1, 6, 10, 12)  # the same for deny: they only take rights away
TODO = "restore the home's permissions or move the home away (nothing in it was removed)"

# Windows constants
READ_CONTROL, WRITE_DAC, READ_ATTRIBUTES = 0x00020000, 0x00040000, 0x80
OPEN_REPARSE, BACKUP = 0x00200000, 0x02000000  # FILE_FLAG_OPEN_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS
REPARSE_POINT, DIRECTORY = 0x400, 0x10  # FILE_ATTRIBUTE_*
OWNER_INFO, DACL_INFO, PROTECTED_DACL_INFO = 0x1, 0x4, 0x80000000  # *_SECURITY_INFORMATION
SE_FILE_OBJECT, FILE_ATTRIBUTE_TAG_INFO, TOKEN_QUERY = 1, 9, 0x8

_API = None


class Refused(Exception):
    """The home fails its check: the one line that says what and what to do."""


def sid_text(raw):
    """A SID's bytes as S-1-..., all of them used; else ValueError."""
    if len(raw) < 8 or raw[0] != 1 or len(raw) != 8 + 4 * raw[1]:
        raise ValueError("a malformed SID")
    parts = struct.unpack("<%dI" % raw[1], raw[8:])
    return "S-1-%d%s" % (int.from_bytes(raw[2:8], "big"), "".join("-%d" % p for p in parts))


def sid_bytes(text):
    parts = text.split("-")
    if parts[:2] != ["S", "1"] or len(parts) < 3:
        raise ValueError("a malformed SID")
    subs = [int(p) for p in parts[3:]]
    return bytes([1, len(subs)]) + int(parts[2]).to_bytes(6, "big") + struct.pack("<%dI" % len(subs), *subs)


def aces(acl):
    """An ACL's bytes as [(type, flags, mask, SID or None)]: the SID of the allow kinds, None for the others. Bytes
    that do not hold together are a ValueError."""
    _, _, size, count, _ = struct.unpack_from("<BBHHH", acl, 0)
    if not 8 <= size <= len(acl):
        raise ValueError("a malformed ACL")
    found, at = [], 8
    for _ in range(count):
        if at + 8 > size:
            raise ValueError("a malformed ACL")
        kind, flags, length, mask = struct.unpack_from("<BBHI", acl, at)
        if length < 8 or at + length > size:
            raise ValueError("a malformed ACL")
        ace, sid = acl[at:at + length], None
        if kind in ALLOW:
            start = 8
            if kind in (5, 11):  # an object ACE: its Flags word says which of two GUIDs come before the SID
                guids = struct.unpack_from("<I", ace, 8)[0] if length >= 12 else 0
                start = 12 + 16 * bin(guids & 3).count("1")
            if start + 8 > length:
                raise ValueError("a malformed ACL")
            sid = sid_text(ace[start:start + 8 + 4 * ace[start + 1]])
        found.append((kind, flags, mask, sid))
        at += length
    return found


def foreign(acl, user, explicit_only):
    """What in an entry's DACL gives anyone but SY, BA, OW or the user a right, or None. The first walk passes
    explicit_only: before the DACL, children carry the parent's inherited ACEs."""
    if acl is None:
        return "has no access list, so everyone may use it"
    for kind, flags, _, sid in aces(acl):
        if (explicit_only and flags & INHERITED) or kind in DENY:
            continue
        if kind not in ALLOW:
            return "has an access entry of a kind the check does not know (type %d)" % kind
        if sid not in (SYSTEM, ADMINS, OWNER_RIGHTS, user):
            return "gives access to %s" % sid
    return None


def protected_acl(user):
    """The home's DACL: full access for SY, BA and the user, inherited by files and folders."""
    body = b""
    for sid in (SYSTEM, ADMINS, user):
        raw = sid_bytes(sid)
        body += struct.pack("<BBHI", 0, INHERIT, 8 + len(raw), FULL) + raw
    return struct.pack("<BBHHH", 2, 0, 8 + len(body), 3, 0) + body


def is_ours(control, acl, user):
    return bool(control & SE_DACL_PROTECTED) and acl is not None and \
        sorted(aces(acl)) == sorted(aces(protected_acl(user)))


def _api():
    """kernel32 and advapi32 with their own argtypes, loaded once."""
    global _API
    if _API is None:
        import ctypes
        import types
        c, dword, ptr = ctypes, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)
        kernel32 = c.WinDLL("kernel32", use_last_error=True)
        advapi32 = c.WinDLL("advapi32", use_last_error=True)
        api = types.SimpleNamespace(ctypes=c, dword=dword, invalid=c.c_void_p(-1).value)
        for dll, name, restype, argtypes in (
                (kernel32, "CreateFileW", c.c_void_p, (c.c_wchar_p, dword, dword, c.c_void_p, dword, dword,
                                                       c.c_void_p)),
                (kernel32, "CloseHandle", c.c_int, (c.c_void_p,)),
                (kernel32, "GetFileInformationByHandleEx", c.c_int, (c.c_void_p, c.c_int, c.c_void_p, dword)),
                (kernel32, "GetCurrentProcess", c.c_void_p, ()),
                (kernel32, "LocalFree", c.c_void_p, (c.c_void_p,)),
                (advapi32, "OpenProcessToken", c.c_int, (c.c_void_p, dword, ptr)),
                (advapi32, "GetTokenInformation", c.c_int, (c.c_void_p, c.c_int, c.c_void_p, dword,
                                                            c.POINTER(dword))),
                (advapi32, "GetSecurityInfo", dword, (c.c_void_p, c.c_int, dword, ptr, ptr, ptr, ptr, ptr)),
                (advapi32, "SetSecurityInfo", dword, (c.c_void_p, c.c_int, dword, c.c_void_p, c.c_void_p,
                                                      c.c_void_p, c.c_void_p)),
                (advapi32, "GetSecurityDescriptorControl", c.c_int, (c.c_void_p, c.POINTER(c.c_ushort),
                                                                     c.POINTER(dword)))):
            f = getattr(dll, name)
            f.restype, f.argtypes = restype, argtypes
            setattr(api, name, f)
        _API = api
    return _API


def _failed(api, call):
    code = api.ctypes.get_last_error()
    return OSError(code, "%s failed (Windows error %d)" % (call, code))


def _sid_at(api, address):
    if not address:
        raise OSError("no SID")
    return sid_text(api.ctypes.string_at(address, 8 + 4 * api.ctypes.string_at(address, 2)[1]))


def _token(api):
    """The process's TokenUser and TokenOwner SIDs."""
    c, token = api.ctypes, api.ctypes.c_void_p()
    if not api.OpenProcessToken(api.GetCurrentProcess(), TOKEN_QUERY, c.byref(token)):
        raise _failed(api, "OpenProcessToken")
    try:
        sids = []
        for kind, name in ((1, "TokenUser"), (4, "TokenOwner")):  # each starts with a pointer to its SID
            buf, size = c.create_string_buffer(512), api.dword()
            if not api.GetTokenInformation(token, kind, buf, len(buf), c.byref(size)):
                raise _failed(api, "GetTokenInformation(%s)" % name)
            sids.append(_sid_at(api, c.cast(buf, c.POINTER(c.c_void_p))[0]))
        return sids
    finally:
        api.CloseHandle(token)


def _open(api, path, access, flags):
    # FILE_READ_ATTRIBUTES: the reparse tag's query needs it. Share read, write, delete; OPEN_EXISTING.
    h = api.CreateFileW(path, access | READ_ATTRIBUTES, 7, None, 3, flags, None)
    if not h or h == api.invalid:
        raise _failed(api, "CreateFileW")
    return h


def _attributes(api, h):
    """(attributes, reparse tag) from the handle itself."""
    info = (api.dword * 2)()
    if not api.GetFileInformationByHandleEx(h, FILE_ATTRIBUTE_TAG_INFO, info, 8):
        raise _failed(api, "GetFileInformationByHandleEx")
    return info[0], info[1]


def _security(api, h):
    """(owner SID, control bits, DACL bytes or None) of an open handle."""
    c = api.ctypes
    owner, dacl, sd = c.c_void_p(), c.c_void_p(), c.c_void_p()
    code = api.GetSecurityInfo(h, SE_FILE_OBJECT, OWNER_INFO | DACL_INFO, c.byref(owner), None, c.byref(dacl), None,
                               c.byref(sd))
    if code:
        raise OSError(code, "GetSecurityInfo failed (Windows error %d)" % code)
    try:
        control, revision = c.c_ushort(), api.dword()
        if not api.GetSecurityDescriptorControl(sd, c.byref(control), c.byref(revision)):
            raise _failed(api, "GetSecurityDescriptorControl")
        acl = None
        if dacl.value:
            acl = c.string_at(dacl.value, struct.unpack("<H", c.string_at(dacl.value + 2, 2))[0])
        return _sid_at(api, owner.value), control.value, acl
    finally:
        api.LocalFree(sd)


def _set_dacl(api, h, user):
    """The protected DACL, on the home's own handle: SetSecurityInfo carries the inherited part to what it holds."""
    acl = api.ctypes.create_string_buffer(protected_acl(user))
    code = api.SetSecurityInfo(h, SE_FILE_OBJECT, DACL_INFO | PROTECTED_DACL_INFO, None, None, acl, None)
    if code:
        raise OSError(code, "SetSecurityInfo failed (Windows error %d)" % code)


def _walk(api, home, user, owners, explicit_only):
    """Every entry at every depth, never through a reparse point: each one the user's, with no ACE for anyone else."""
    count, folders = 0, [""]
    while folders:
        rel = folders.pop()
        with os.scandir(os.path.join(home, rel)) as found:
            names = sorted(e.name for e in found)
        for name in names:
            count += 1
            if count > MAX_ENTRIES:
                raise Refused("the Signoff home %s holds more than %d entries, too many to check; %s"
                              % (home, MAX_ENTRIES, TODO))
            sub = os.path.join(rel, name)
            try:
                h = _open(api, os.path.join(home, sub), READ_CONTROL, OPEN_REPARSE | BACKUP)
                try:
                    attributes, tag = _attributes(api, h)
                    owner, _, acl = _security(api, h)
                finally:
                    api.CloseHandle(h)
            except OSError as e:
                raise Refused("the Signoff home %s holds %s, which cannot be checked (%s); %s" % (home, sub, e, TODO))
            if attributes & REPARSE_POINT and not (sub == "inbox.sock" and tag == SOCKET_TAG):
                problem = "is a link or another reparse point"
            elif owner not in owners:
                problem = "is owned by %s, not by you" % owner
            else:
                problem = foreign(acl, user, explicit_only)
            if problem:
                raise Refused("the Signoff home %s holds %s, which %s; %s" % (home, sub, problem, TODO))
            if attributes & DIRECTORY and not attributes & REPARSE_POINT:
                folders.append(sub)


def _check(home):
    api = _api()
    user, token_owner = _token(api)
    owners = (user, token_owner)
    h = _open(api, home, READ_CONTROL | WRITE_DAC, OPEN_REPARSE | BACKUP)  # never MAXIMUM_ALLOWED: no propagation
    try:
        attributes, _ = _attributes(api, h)
        owner, control, acl = _security(api, h)
        if attributes & REPARSE_POINT or not attributes & DIRECTORY:
            raise Refused("the Signoff home %s is a link, another reparse point or no folder; %s" % (home, TODO))
        if owner not in owners:
            raise Refused("the Signoff home %s is owned by %s, not by you; %s" % (home, owner, TODO))
        if is_ours(control, acl, user):
            # shortcut: no walk when the DACL already is ours. Another user who holds WRITE_DAC on the home (say,
            # inherited from a parent they can write) can put it on too; a marker file would tell, a user decision.
            return
        _walk(api, home, user, owners, True)
        _set_dacl(api, h, user)
        _walk(api, home, user, owners, False)  # what came between the walk and the DACL; that DACL stays on
    finally:
        api.CloseHandle(h)


def check_home(home):
    """None when the home passes, else the one line that refuses it. Fails closed: any error is a refusal, never a
    pass or a traceback (the opposite of _alive's default)."""
    try:
        _check(home)
        return None
    except Refused as e:
        return " ".join(str(e).split())
    except Exception as e:
        return " ".join(("cannot check the Signoff home %s (%s); %s" % (home, e, TODO)).split())


def owned(path):
    """Whether a file (through any link) is owned by the user (TokenUser or TokenOwner); any error is a no."""
    try:
        api = _api()
        h = _open(api, path, READ_CONTROL, BACKUP)
        try:
            return _security(api, h)[0] in _token(api)
        finally:
            api.CloseHandle(h)
    except Exception:
        return False
