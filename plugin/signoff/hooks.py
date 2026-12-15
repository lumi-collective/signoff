"""The hooks (signoff inbox hook) and the hand-over commands (signoff inbox requests, signoff inbox done)."""
import json
import os
import re
import sys
import time

from common import (EXIT_DONE, EXIT_ERROR, HEX16, RUNS_MAX_AGE, SAVED_PATTERN, SESSIONS_MAX_AGE, _alive, _mtime,
                    _read_json, _recent, inbox_home, inbox_on, json_loads, project_id, project_root, read_request,
                    request_ids, request_line, utc_now, write_atomic)


MAX_HANDOVER = 10  # pending requests a SessionStart hands over, and the mod asks `inbox requests` for at once
MAX_HANDOVER_TEXT = 8000  # characters of request lines a SessionStart hands over, and `inbox requests` prints
HANDOVER_HEAD = ("Signoff inbox: the user left the messages below for this project in the Signoff inbox, and they are "
                 "not handled yet. Tell the user about them in your first reply, and handle each once the user says "
                 "so.")


def _say(lines):
    """Lines on stdout as UTF-8, whatever the console's code page: this stdout goes into a model's context."""
    sys.stdout.buffer.write("".join(x + "\n" for x in lines).encode("utf-8"))
    sys.stdout.buffer.flush()


# "working" comes from UserPromptSubmit alone, no PreToolUse: it also fires on the turn that wakes the agent when its
# background Signoff run exits (verified 2026-11-06, CLI 2.1.319, background-exit wake fires UserPromptSubmit).
HOOK_STATES = {"SessionStart": "idle", "UserPromptSubmit": "working", "Stop": "idle", "StopFailure": "idle",
               "SessionEnd": "ended"}
# A wait on the user is a Notification of this type, 6 s after a permission prompt or an AskUserQuestion that is still
# open (CLI 2.1.319, probes/notification-hook). Every event that writes a state ends it, and so does a tool's result;
# after a deny nothing comes, and the session does wait on the user until its next prompt.
WAIT_NOTICE = "permission_prompt"
HOOK_CLEARS = ("PostToolUse", "PostToolUseFailure")  # end a wait, leave the state as it was
WAITING_FLAG = "waiting.flag"  # in the home: a byte while some session may wait, else empty (hook.sh reads its size)


def _may_wait(s):
    """Whether a session file says its session waits on the user and may still live. No pid (Windows) counts: a
    stale "yes" costs a Python start at a tool call, a stale "no" would keep a row that is no longer true."""
    # shortcut: on POSIX a reused pid keeps a killed session's wait (and the flag) on until its file is
    # SESSIONS_MAX_AGE old; Windows compares the process's start with the file's at.
    pid = s.get("pid") if isinstance(s, dict) else None
    return (isinstance(s, dict) and s.get("waiting") == "permission" and s.get("state") != "ended"
            and (pid is None or (type(pid) is int and pid > 0 and _alive(pid, s.get("at")))))


def _any_waits(home):
    folder = home / "sessions"
    return any(_may_wait(_read_json(p, 4096)) for p in (folder.glob("[!.]*.json") if folder.is_dir() else ())
               if _recent(p, SESSIONS_MAX_AGE))


def _flag_off(home):
    """Empty waiting.flag once no session may wait. Each empty write is followed by a look of its own, so a wait
    that began meanwhile (its flag written before ours) turns it back on: it never stays off under a waiting row."""
    flag = home / WAITING_FLAG
    try:
        if flag.stat().st_size == 0:
            return
    except OSError:
        return  # no flag: no session ever waited here
    if _any_waits(home):
        return
    write_atomic(flag, b"")
    if _any_waits(home):
        write_atomic(flag, b"1")


def _claude_pid():
    """Claude Code's pid. hooks/hook.sh passes $PPID on macOS and Linux; on Windows Git Bash's $PPID is 1 and
    PowerShell passes none, so Claude Code's own CLAUDE_PID. Missing or not a number: no pid, not a wrong one."""
    claude = os.environ.get("CLAUDE_PID" if sys.platform == "win32" else "SIGNOFF_CLAUDE_PID", "")
    return int(claude) if claude.isdecimal() else None


def inbox_hook():
    """The plugin's hook, run by Claude Code at these events in every session: note in the Signoff home which project
    a session runs in and what it last did, so the inbox shows "working" or "idle" from the session itself, never a
    guess, and whether it waits on the user (a permission prompt or a question). Nothing at all while the inbox is
    off. Of the hook's input it keeps the session id, the event, the notification's type and the project root (from
    cwd): the prompt, the transcript path, the messages and the tools' input and output are never written. Claude
    Code adds a SessionStart or UserPromptSubmit hook's stdout to the model's context, so it prints only the
    hand-over: at SessionStart, with no other live session of the project, its pending requests (_handover)."""
    home = inbox_home()
    if not inbox_on(home):
        return
    try:
        event = json_loads(sys.stdin.buffer.read())
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    name, session, cwd = event.get("hook_event_name"), event.get("session_id"), event.get("cwd")
    # The session id becomes a file name, so only plain ids pass (Claude Code's are UUIDs).
    if (not isinstance(name, str) or name not in HOOK_STATES and name not in HOOK_CLEARS and name != "Notification"
            or not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session)
            or not isinstance(cwd, str) or not os.path.isabs(cwd)):
        return
    if name == "Notification" and event.get("notification_type") != WAIT_NOTICE:
        return  # hooks.json asks for permission prompts only; any other type is no wait
    root = project_root(cwd)
    if root is None:
        return
    pid = project_id(root)
    file = home / "sessions" / (session + ".json")
    old = _read_json(file, 4096) if name not in HOOK_STATES else None
    if name in HOOK_CLEARS and not (old and "waiting" in old):
        return  # a tool call with no wait to end: nothing is written
    for folder in ("projects", "sessions"):
        (home / folder).mkdir(mode=0o700, exist_ok=True)
    path = home / "projects" / (pid + ".json")
    if not path.exists():  # on any event: an inbox turned on mid-session still gets the project
        write_atomic(path, json.dumps({"schema": 1, "id": pid, "root": str(root), "name": root.name}, indent=2) + "\n")
    if name == "SessionStart" and event.get("source") == "compact":
        return  # a compaction happens mid-turn: the session is still what it was
    s = {"schema": 1, "session": session, "project": pid, "pid": _claude_pid(),
         "state": HOOK_STATES.get(name, "working"), "at": utc_now()}
    if name not in HOOK_STATES and old and old.get("state") in HOOK_STATES.values() and isinstance(old.get("at"), str) \
            and SAVED_PATTERN.fullmatch(old["at"]):
        s["state"] = old["state"]  # a wait starts or ends mid-turn: the state stays
        if old.get("pid") == s["pid"]:  # and its time, for the same process only: _alive() checks pid against at
            s["at"] = old["at"]
    # Claude Code's environment, inherited through hook.sh, says a session runs in the background (claude --bg), the
    # only kind `claude attach` reaches (CLI 2.1.319: ATTENDED 0 and a job folder there, 1 and none interactively).
    # ATTENDED decides when it is set: a claude started from a background session's shell inherits its job folder.
    attended = os.environ.get("CLAUDE_CODE_SESSION_ATTENDED")
    if attended == "0" or (attended in (None, "") and os.environ.get("CLAUDE_JOB_DIR")):
        s["bg"] = True
    if name == "Notification":
        s["waiting"], s["waiting_at"] = "permission", utc_now()
        write_atomic(home / WAITING_FLAG, b"1")  # first: no waiting session file without the flag on
    write_atomic(file, json.dumps(s, indent=2) + "\n")
    if name == "Notification":
        write_atomic(home / WAITING_FLAG, b"1")  # again: a clearing hook may have emptied it in between
    else:
        _flag_off(home)
    if name == "SessionStart" and not _session_elsewhere(home, pid, session, s["pid"]):
        _say(_handover(home, pid))


def _session_elsewhere(home, project, session, claude):
    """Whether another session of the project lives, so its mod gets new requests: its file is recent, it has
    not ended, and its Claude Code process is there and is not this one (a /clear starts a new session in it)."""
    folder = home / "sessions"
    for path in folder.glob("[!.]*.json") if folder.is_dir() else ():
        s = _read_json(path, 4096) if path.stem != session and _recent(path, SESSIONS_MAX_AGE) else None
        pid = s.get("pid") if s else None
        if (s and s.get("project") == project and s.get("state") != "ended" and type(pid) is int and pid > 0
                and pid != claude and _alive(pid, s.get("at"))):
            return True
    return False


def _handover(home, project):
    """The lines a new session gets for the project's pending requests (not marked done) written within
    RUNS_MAX_AGE, as the inbox's list shows them: the newest, at most MAX_HANDOVER of them and MAX_HANDOVER_TEXT
    characters, oldest first, then how many more wait. By file time, which is when the inbox wrote them; the newest
    first, so old requests never handled do not keep a new one out."""
    folder = home / "requests" / project
    ids, done = request_ids(folder)
    cutoff = (time.time() - RUNS_MAX_AGE) * 1e9
    left = sorted(((_mtime(folder / (i + ".json")) or 0, i) for i in ids if i not in done), reverse=True)
    left = [x for x in left if x[0] >= cutoff]
    lines, size = [], 0
    while left and len(lines) < MAX_HANDOVER:
        r = read_request(folder / (left[0][1] + ".json"))
        line = request_line(r) if r else ""
        if lines and size + len(line) > MAX_HANDOVER_TEXT:
            break
        left.pop(0)
        if line:
            lines.append(line)
            size += len(line)
    lines.reverse()  # oldest first
    if left:
        lines.append("Signoff inbox: %d more messages from the user wait for this project; they come at a later "
                     "session start, once these are done." % len(left))
    # A model takes hook output for someone else's words (seen 2026-11-07, haiku): it is asked to tell the user first.
    return [HANDOVER_HEAD] + lines if lines else []


def _inbox_requests(args):
    """`signoff inbox requests <folder> <project> <id>…`: the lines the mod hands its session for the requests it
    found new, as one JSON line. Each pending one's line as request_line() builds it, oldest first, within
    MAX_HANDOVER_TEXT (what that cuts is in neither list: the mod asks again at its next look); the ids done,
    unreadable or of a kind this plugin does not know are gone. Only when the folder (the mod's session root) is in
    that project: the mod picks it from the roots the hooks noted, which may not hold a nested one yet. It asks no
    inbox and writes
    nothing."""
    home, (cwd, project), ids = inbox_home(), (args[:2] + ["", ""])[:2], args[2:]
    if not (home.is_absolute() and os.path.isabs(cwd) and HEX16.fullmatch(project) and 0 < len(ids) <= MAX_HANDOVER
            and len(set(ids)) == len(ids) and all(HEX16.fullmatch(i) for i in ids)):
        print("signoff: inbox requests takes an absolute folder, a project id and 1 to %d request ids, each 16 hex "
              "digits and given once, and needs an absolute Signoff home" % MAX_HANDOVER, file=sys.stderr)
        return EXIT_ERROR
    root = project_root(cwd)
    if root is None or project_id(root) != project:
        print("signoff: inbox requests: that folder is not in that project", file=sys.stderr)
        return EXIT_ERROR
    folder = home / "requests" / project
    found, gone = [], []
    for i in ids:
        r = None if os.path.lexists(str(folder / (i + ".done"))) else read_request(folder / (i + ".json"))
        if r:
            found.append(r)
        else:
            gone.append(i)
    lines, size = [], 0
    for r in sorted(found, key=lambda r: (r["at"], r["id"])):
        line = request_line(r)
        if lines and size + len(line) > MAX_HANDOVER_TEXT:  # the first always goes, as in _handover
            break
        lines.append({"id": r["id"], "line": line})
        size += len(line)
    print(json.dumps({"requests": lines, "gone": gone}), flush=True)  # ASCII-escaped: no code page can change it
    return EXIT_DONE


def _inbox_done(rid):
    """`signoff inbox done <id>`: the agent marks a request handled with an empty <id>.done beside it."""
    home = inbox_home()
    found = (sorted(p for p in (home / "requests").glob("*/%s.json" % rid) if HEX16.fullmatch(p.parent.name))
             if home.is_absolute() and HEX16.fullmatch(rid) else [])
    if not found:
        print("signoff: no request %s in the Signoff inbox" % rid, file=sys.stderr)
        return EXIT_ERROR
    try:
        os.close(os.open(str(found[0].with_suffix(".done")),
                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
    except FileExistsError:
        pass  # marked before
    except OSError as e:
        print("signoff: cannot mark %s done (%s)" % (rid, e.strerror or e), file=sys.stderr)
        return EXIT_ERROR
    return EXIT_DONE
