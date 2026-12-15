"""The Windows calls of the inbox's home check (AD-38): the home's owner, a walk of all it holds, and its protected
DACL; a file's owner; the interpreter inbox.json names for the mod (AD-44); and the inbox's control socket (AD-37),
an AF_UNIX socket that Python on Windows cannot make. ctypes loads inside the functions, so the file loads on every
OS; only inbox.py imports it, on Windows. It reads no
JSON and imports none of the plugin's other files. The SID and ACL bytes are read and built in plain Python, so the
tests check that part on every OS."""
import ntpath  # the python key's walk splits a Windows path, the same on every OS for the tests
import os
import select
import socket  # also runs WSAStartup, which Winsock needs before WSASocketW
import struct

MAX_SOCKET_PATH = 100  # inbox.py's own (a test keeps them equal): Winsock cuts a longer path without an error (W1)
MAX_ENTRIES = 10000  # the walk's limit, on each walk
SOCKET_TAG = 0x80000023  # IO_REPARSE_TAG_AF_UNIX: inbox.sock reads through lstat as a regular file, so the tag decides
SE_DACL_PROTECTED = 0x1000
FULL = 0x1F01FF  # FILE_ALL_ACCESS, SDDL's FA
INHERIT = 0x03  # OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE
INHERITED = 0x10  # INHERITED_ACE
SYSTEM, ADMINS, OWNER_RIGHTS = "S-1-5-18", "S-1-5-32-544", "S-1-3-4"
TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
INHERIT_ONLY = 0x08  # INHERIT_ONLY_ACE
GENERIC_ALL, GENERIC_WRITE = 0x10000000, 0x40000000
# The python key's rights (AD-44). On the .exe and its folder: write data or add a file, append or add a folder,
# delete a child, delete, WRITE_DAC, WRITE_OWNER. Above them what renames a folder or takes it over, and on the
# folder above its own (MID) also adding a file: Python reads pyvenv.cfg there at every start, -I or not.
NEAR = 0x2 | 0x4 | 0x40 | 0x10000 | 0x40000 | 0x80000 | GENERIC_ALL | GENERIC_WRITE
FAR = 0x40 | 0x10000 | 0x40000 | 0x80000 | GENERIC_ALL
MID = FAR | 0x2 | GENERIC_WRITE
ALLOW = (0, 5, 9, 11)  # ACCESS_ALLOWED, its object, callback and callback object kinds
DENY = (1, 6, 10, 12)  # the same for deny: they only take rights away
TODO = "restore the home's permissions or move the home away (nothing in it was removed)"

# Windows constants
READ_CONTROL, WRITE_DAC, READ_ATTRIBUTES = 0x00020000, 0x00040000, 0x80
OPEN_REPARSE, BACKUP = 0x00200000, 0x02000000  # FILE_FLAG_OPEN_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS
REPARSE_POINT, DIRECTORY = 0x400, 0x10  # FILE_ATTRIBUTE_*
OWNER_INFO, DACL_INFO, PROTECTED_DACL_INFO = 0x1, 0x4, 0x80000000  # *_SECURITY_INFORMATION
SE_FILE_OBJECT, FILE_ATTRIBUTE_TAG_INFO, TOKEN_QUERY = 1, 9, 0x8
AF_UNIX, SOCKADDR_UN = 1, 110  # sockaddr_un: a 2-byte family, then 108 bytes of path
NO_INHERIT = 0x01 | 0x80  # WSA_FLAG_OVERLAPPED | WSA_FLAG_NO_HANDLE_INHERIT: no child process gets the socket
WSAECONNREFUSED, WSAEWOULDBLOCK = 10061, 10035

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
    """kernel32, advapi32 and ws2_32 with their own argtypes, loaded once. use_last_error keeps each call's error
    code (Winsock's too: on NT, WSAGetLastError is GetLastError) before the GIL comes back."""
    global _API
    if _API is None:
        import ctypes
        import types
        c, dword, ptr = ctypes, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)
        sock = c.c_size_t  # SOCKET is pointer-sized; INVALID_SOCKET is all its bits set
        kernel32 = c.WinDLL("kernel32", use_last_error=True)
        advapi32 = c.WinDLL("advapi32", use_last_error=True)
        ws2 = c.WinDLL("ws2_32", use_last_error=True)
        api = types.SimpleNamespace(ctypes=c, dword=dword, invalid=c.c_void_p(-1).value, no_socket=sock(-1).value)
        for dll, name, restype, argtypes in (
                (ws2, "WSASocketW", sock, (c.c_int, c.c_int, c.c_int, c.c_void_p, c.c_uint, c.c_uint)),
                (ws2, "bind", c.c_int, (sock, c.c_char_p, c.c_int)),
                (ws2, "listen", c.c_int, (sock, c.c_int)),
                (ws2, "accept", sock, (sock, c.c_void_p, c.c_void_p)),
                (ws2, "connect", c.c_int, (sock, c.c_char_p, c.c_int)),
                (ws2, "closesocket", c.c_int, (sock,)),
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


def gives(acl, trusted, rights):
    """What in a DACL gives anyone outside trusted one of rights, or None. An inherit-only ACE gives nothing on the
    entry itself, and a deny ACE only takes away."""
    if acl is None:
        return "has no access list, so everyone may use it"
    for kind, flags, mask, sid in aces(acl):
        if kind in DENY or flags & INHERIT_ONLY:
            continue
        if kind not in ALLOW:
            return "has an access entry of a kind the check does not know (type %d)" % kind
        if mask & rights and sid not in trusted:
            return "gives access to %s" % sid
    return None


def _level(api, path, trusted, rights):
    """One entry of the walk: no reparse point, owned by one of trusted, and gives no one else any of rights."""
    h = _open(api, path, READ_CONTROL, OPEN_REPARSE | BACKUP)
    try:
        attributes, _ = _attributes(api, h)
        owner, _, acl = _security(api, h)
    finally:
        api.CloseHandle(h)
    if attributes & REPARSE_POINT:
        return "is a link or another reparse point"
    if owner not in trusted:
        return "is owned by %s" % owner
    return gives(acl, trusted, rights)


def python_problem(path, top=None):
    """None when inbox.json may name the interpreter at path (AD-44), else what fails. No pyvenv.cfg in the .exe's
    folder or the one above (Python would read its home from it). The .exe and every folder above it, up to top (a
    test's own folder) or the drive root, owned by the user, SYSTEM, Administrators or TrustedInstaller, and no one
    else holding: on the .exe and its own folder any write or create (a new DLL there loads too); on the folder above
    also adding a file (a pyvenv.cfg); higher up the rights that rename or take a folder over. What lies below the
    .exe's folder (Lib, site-packages) is not walked. Fails closed: any error is a no."""
    try:
        for folder in (ntpath.dirname(path), ntpath.dirname(ntpath.dirname(path))):
            if os.path.lexists(ntpath.join(folder, "pyvenv.cfg")):
                return "%s holds a pyvenv.cfg" % folder
        api = _api()
        trusted = tuple(_token(api)) + (SYSTEM, ADMINS, TRUSTED_INSTALLER, OWNER_RIGHTS)
        level, depth = path, 0
        while True:
            problem = _level(api, level, trusted, NEAR if depth < 2 else MID if depth == 2 else FAR)
            if problem:
                return "%s %s" % (level, problem)
            up = ntpath.dirname(level)
            if level == top or up == level:
                return None
            level, depth = up, depth + 1
    except Exception as e:
        return "%s cannot be checked (%s)" % (path, e)


def _socket_path(path):
    """The control socket's path as Winsock reads it (UTF-8), checked before any Winsock call: a longer one is cut
    without an error (W1), and a NUL would end it early, so either could reach another file."""
    raw = os.fsencode(path)
    if len(raw) > MAX_SOCKET_PATH or b"\0" in raw:
        raise OSError("the control socket's path %s takes %d bytes or holds a NUL; at most %d bytes fit"
                      % (path, len(raw), MAX_SOCKET_PATH))
    return raw


def _winsock_error(code, call):
    """10061 as Python's own connect gives it, so the callers' branches stay as on POSIX; any other code an OSError."""
    kind = ConnectionRefusedError if code == WSAECONNREFUSED else OSError
    return kind(code, "%s failed (Winsock error %d)" % (call, code))


def _new_socket(api):
    """A new AF_UNIX stream socket, not inherited, handed to Python: socket.socket with the family given reads no
    address, and settimeout, sendall and recv work on it (W1). The Python socket owns the handle from then on."""
    h = api.WSASocketW(AF_UNIX, socket.SOCK_STREAM, 0, None, 0, NO_INHERIT)
    if h == api.no_socket:
        raise _winsock_error(api.ctypes.get_last_error(), "WSASocketW")
    return _wrap(api, h)


def _wrap(api, h):
    try:
        return socket.socket(AF_UNIX, socket.SOCK_STREAM, 0, fileno=h)
    except BaseException:
        api.closesocket(h)
        raise


def _address(api, raw):
    return api.ctypes.create_string_buffer(b"\x01\x00" + raw, SOCKADDR_UN)  # the family, then the path and NULs


def _check_socket_file(api, path):
    """The socket file just bound: the AF_UNIX reparse point, owned by the user, every ACE (inherited ones too) only
    for SY, BA, OW or the user (I1: the file's own DACL decides who may connect, not the home's)."""
    user, token_owner = _token(api)
    h = _open(api, path, READ_CONTROL, OPEN_REPARSE | BACKUP)
    try:
        _, tag = _attributes(api, h)
        owner, _, acl = _security(api, h)
    finally:
        api.CloseHandle(h)
    if tag != SOCKET_TAG:
        problem = "is not the socket just bound (reparse tag %#x)" % tag
    elif owner not in (user, token_owner):
        problem = "is owned by %s, not by you" % owner
    else:
        problem = foreign(acl, user, False)
    if problem:
        raise Refused("the inbox's control socket %s %s; the inbox does not start (nothing was removed)"
                      % (path, problem))


class Listener:
    """The control socket's listening side, as inbox.py uses it: accept() and close(). Python's own accept cannot
    read an AF_UNIX address on Windows (getsockaddrlen refuses family 1), so Winsock accepts and Python gets the
    new socket. close() frees an accept blocked on another thread, which then raises OSError."""

    def __init__(self, api, sock):
        self.api, self.sock = api, sock

    def fileno(self):
        return self.sock.fileno()

    def accept(self):
        h = self.sock.fileno()
        if h == -1:  # closed: never an accept on a handle number that another socket may have now
            raise OSError("the control socket is closed")
        conn = self.api.accept(h, None, None)
        if conn == self.api.no_socket:
            raise _winsock_error(self.api.ctypes.get_last_error(), "accept")
        sock = _wrap(self.api, conn)
        try:
            sock.set_inheritable(False)  # not left to the listener's flag: no child process gets a client
        except BaseException:
            sock.close()
            raise
        return sock, None

    def close(self):
        self.sock.close()


def listen(path):
    """The inbox's control socket at path: bound, its file checked, then listening with a backlog of 8. The check
    comes before listen, so no client connects to a socket file that fails it. Refused when the file is not the
    user's alone (the socket is closed; the file stays, a dead socket the next start replaces); OSError when
    Winsock fails."""
    raw = _socket_path(path)
    api = _api()
    sock = _new_socket(api)
    try:
        if api.bind(sock.fileno(), _address(api, raw), SOCKADDR_UN) != 0:
            raise _winsock_error(api.ctypes.get_last_error(), "bind")
        _check_socket_file(api, path)
        if api.listen(sock.fileno(), 8) != 0:
            raise _winsock_error(api.ctypes.get_last_error(), "listen")
    except BaseException:
        sock.close()
        raise
    return Listener(api, sock)


def connect(path, timeout):
    """A client of the control socket, with timeout set, the connect bounded by it as Python's own connect is: a
    Winsock connect on a blocking socket has no limit. So settimeout first makes the socket non-blocking, the connect
    starts (WSAEWOULDBLOCK when it cannot finish at once), select waits at most timeout for it to be writable or
    failed, and SO_ERROR says how it ended. Refused (10061) is ConnectionRefusedError, no answer in time
    socket.timeout, any other failure an OSError."""
    raw = _socket_path(path)
    api = _api()
    sock = _new_socket(api)
    try:
        sock.settimeout(timeout)
        if api.connect(sock.fileno(), _address(api, raw), SOCKADDR_UN) != 0:
            code = api.ctypes.get_last_error()
            if code != WSAEWOULDBLOCK:
                raise _winsock_error(code, "connect")
            _, writable, failed = select.select([], [sock], [sock], timeout)
            if not writable and not failed:
                raise socket.timeout("connect to the control socket timed out")
            code = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if code:
                raise _winsock_error(code, "connect")
    except BaseException:
        sock.close()
        raise
    return sock
