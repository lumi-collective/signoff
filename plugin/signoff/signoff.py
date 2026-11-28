#!/usr/bin/env python3
"""Signoff: serve a decisions file as a local page, autosave the answers, exit when the user presses Done.

    python3 -I signoff.py <decisions.json | folder> [--no-open] [--timeout <minutes>] [--port <n>]

A folder holds one round-NN.json per round; each round is a tab. The answers go to <name>.answers.json beside
each decisions file. On Done (on the page, or in answers files another program wrote) the absolute path of each
answers file of a round open in this run is printed on stdout, one per line, and the exit code is 0; after the idle
timeout the ones written so far are printed and the exit code is 2.
Invalid input exits 1 with a message on stderr. Python 3.9+, standard library only.
"""
import argparse
import re
import sys
from pathlib import Path

# python3 -I keeps the script's folder off sys.path; the modules beside it are the plugin's own, found first.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True  # Signoff writes nothing in the plugin folder, so no __pycache__ either

from common import (BAD_ENV_PORT, CONTROL_CHARS, DEFAULT_FOLDER, DENSITIES, EXIT_DONE, EXIT_ERROR, EXIT_TIMEOUT, HEX16,
                    MAX_PREFS_FILE, MAX_REF, MAX_REQUEST_TEXT, PALETTES, PORT_HELP, REQUEST_KINDS, SAVED_PATTERN,
                    SESSIONS_MAX_AGE, SORTS, THEMES, _alive, _entry_ok, _json_object, _mtime, _one_line, _read_file,
                    _read_json, _recent, _same, env_port, inbox_alive, inbox_home, inbox_on, port_in_use, port_number,
                    project_id, project_name, project_root, read_prefs, read_regular, read_request, request_ids,
                    request_line, taken_port, try_lock, unlock, utc_now, write_atomic)
from history import (DATE_PATTERN, HISTORY_BUDGET, HISTORY_DATA_BUDGET, HISTORY_TEXT_BUDGET, HistoryServer,
                     OVER_TEXT_BUDGET, _History, _files_size, _history, make_history_server)
from hooks import (HANDOVER_HEAD, HOOK_CLEARS, HOOK_STATES, MAX_HANDOVER, MAX_HANDOVER_TEXT, WAITING_FLAG, WAIT_NOTICE,
                   _any_waits, _flag_off, _handover, _inbox_done, _inbox_requests, _may_wait, _say, _session_elsewhere,
                   inbox_hook)
from inbox import (ANSWER_TEXT, IDLE_AFTER, InboxServer, LATER_TEXT, MAX_CONTROL, MAX_HISTORY_RUNS, MAX_ITEM,
                   MAX_NUMBER, MAX_PANEL_TEXT, MAX_PARKED, MAX_PARKED_FILE, MAX_ROUND_LINKS, MAX_ROWS, MAX_ROW_ITEMS,
                   MAX_ROW_TEXT, MAX_SHOWN_REQUESTS, MAX_SOCKET_PATH, MAX_TODO, MAX_TODOS, PAGE_IDLE, RUN_ROUTE,
                   SENT_MAX_AGE, START_TTL, STATE_EVERY, TARGET, TODO_DEPTH, TODO_FILES, TODO_KEY_ERROR, TODO_KEY_FILE,
                   _Group, _ROUND_NAME, _RoundLocks, _TODO_ITEM, _control_socket, _decided, _epoch, _inbox_open,
                   _inbox_open_args, _inbox_rows, _inbox_serve, _inbox_stop, _none_picked, _project_in, _roots, _steps,
                   _task_items, _todo, _typed_line, _unpathed, _whole, inbox_request, parse_todos, project_todo,
                   read_todo_file, todo_file, write_request)
from rounds import (ANSWER_KEYS, ATTACHMENT_KEYS, ATTACHMENT_TYPES, BLANK_CHARS, BOARD_CSP, BOARD_ROUTE, BOARD_TYPES,
                    COMMAND_KEYS, COMMAND_LANG, CRITERION_KEYS, DEFAULT_IGNORABLE, DONE_GRACE, DecisionsError,
                    EMOJI_JOINERS, FACT_KEYS, FREE_TEXT_KEYS, HERE, HIDDEN_CATEGORIES, HISTORY_ROUTE, Handler,
                    ID_PATTERN, IMAGE_KEYS, IMAGE_TYPES, IMG_ROUTE, ITEM_KEYS, ITEM_REQUIRED, LEADING_UNC,
                    LINE_NOTE_KEYS, MAX_ATTACHMENT, MAX_ATTACHMENTS, MAX_BOARD, MAX_BODY, MAX_COLUMNS,
                    MAX_COMMAND_LINES, MAX_COMMAND_TEXT, MAX_CONTEXT, MAX_DECISIONS, MAX_IMAGE, MAX_ITEM_ATTACHMENTS,
                    MAX_ITEM_COMMANDS, MAX_ITEM_LINE, MAX_LINE_NOTES, MAX_MARKS, MAX_MD_INPUT, MAX_MD_TREES,
                    MAX_PARK_BODY, MAX_PREFS_BODY, MAX_QUOTE, MAX_REQUEST_BODY, MAX_ROUND_ATTACHMENTS, MAX_ROUND_BODY,
                    MAX_SCALE, MAX_STEPS, MAX_TEXT, MAX_UNIT, MAX_VALUE, MD_DEPTH, MD_LABELS, OPTION_KEYS, OTHER,
                    OUTCOME_KEYS, PAGE_PARTS, PLAN_CAPTION, PLAN_CONTEXT, PLAN_DESCRIPTION, PLAN_LOG, PLAN_NOT_SHOWN,
                    PLAN_NUMBERED, PLAN_OPTIONS, PLAN_QUESTION, PLAN_REPLACED, PLAN_TAB, PLAN_TITLE, PLAN_TOPIC,
                    PLAN_TRIM, PLAN_USAGE, RANGE_KEYS, ROUND_FILE, RUNS_MAX_AGE, Round, SAVE_ROUTE, SELECT_VALUES,
                    SHA256_PATTERN, SKIP, SOURCE_VALUES, STAKES_VALUES, STORED_KEYS, SignoffServer, THEME_QUERIES,
                    TONE_VALUES, TOP_KEYS, TOP_REQUIRED, _ALERT, _AUTOLINK, _BULLET, _DELIM_CELL, _FENCE, _HEADING, _HR,
                    _LINK, _MD_INLINE, _MD_LINE_START, _PUNCT, _QUOTE, _Rounds, _SAFE_HREF, _SPECIAL, _Server, _TASK,
                    _TooLarge, _WAITING, _accepted_text, _attachment, _blocks, _box_ok, _cells, _check_lines,
                    _check_marks, _close_round, _closes, _command, _create, _facts, _fence, _finite, _hidden, _image,
                    _inbox_refused, _indent, _indent_bytes, _inline, _inside, _item, _keys, _leading_tabs, _line_ok,
                    _lock_time, _marker, _md_trees, _media_view, _not_taken_in, _num_text, _number, _number_item,
                    _on_grid, _open_browser, _open_folder, _page_size, _plan, _plan_reusable, _plan_round_bytes,
                    _reread, _run, _run_of, _said_done, _script_json, _serve, _server_id, _snap, _stop_on_signals,
                    _text, _wait, _waited_on, _who, _with_trees, answers_markdown, answers_path_for, attachment_lines,
                    check_answers, ensure_gitignore, load_decisions, load_outcome, load_rounds, lock_rounds,
                    make_server, markdown_blocks, md_labels, md_line, md_text, page_source, plan_round, read_board,
                    read_image, register_run, round_files, ssh_without_browser)


def _minutes(value):
    try:
        m = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of minutes")
    if m < 0 or m != m:
        raise argparse.ArgumentTypeError("must be 0 (no timeout) or more")
    return m


def _date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise argparse.ArgumentTypeError("must be a date like 2026-01-31")
    return value


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would exit 2, which here means "timed out"; a usage error is invalid input.
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, "signoff: %s\n" % message)


def main(argv=None):
    if sys.platform == "win32":
        # A redirected stream gets the console's code page, which cannot hold every path; a non-English Windows also
        # localizes error text. Agents read both streams as UTF-8.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    argv = sys.argv[1:] if argv is None else argv
    if sys.version_info < (3, 9):  # the file still compiles on 3.7, so this line can speak (test_cli.OldPython)
        if argv != ["inbox", "hook"]:  # a hook always exits 0 and prints nothing
            print("signoff: needs Python 3.9 or newer; this is Python %d.%d" % sys.version_info[:2], file=sys.stderr)
            return EXIT_ERROR
        return EXIT_DONE
    # Two words were never a valid run, so a decisions folder named "inbox" still runs.
    if argv == ["inbox", "home"]:
        home = inbox_home()
        if not home.is_absolute():  # inbox_on() takes it as off: an inbox there would meet no run
            print("signoff: the Signoff home %s is not an absolute path; check HOME, LOCALAPPDATA or SIGNOFF_INBOX_HOME"
                  % home, file=sys.stderr)
            return EXIT_ERROR
        print(home, flush=True)
        return EXIT_DONE
    if argv == ["inbox", "serve"]:
        return _inbox_serve()
    if argv[:2] == ["inbox", "open"]:
        return _inbox_open_args(argv[2:])
    if argv == ["inbox", "stop"]:
        return _inbox_stop()
    if argv == ["inbox", "hook"]:
        try:
            inbox_hook()
        except BaseException as e:  # a hook must never fail or hold up the session
            print("signoff: hook: %s" % e, file=sys.stderr, flush=True)
        return EXIT_DONE
    if argv[:2] == ["inbox", "requests"]:
        return _inbox_requests(argv[2:])
    if len(argv) == 3 and argv[:2] == ["inbox", "done"]:
        return _inbox_done(argv[2])
    if len(argv) == 3 and argv[:2] == ["inbox", "rows"]:
        return _inbox_rows(argv[2])
    # A run takes none of these (--folder only with --history, which takes no decisions folder), so a decisions folder
    # named "plan" (with options after it) still runs.
    if argv[:1] == ["plan"] and any(w in argv for w in ("--topic", "--folder", "--resume")):
        return _plan(argv[1:])
    parser = _Parser(prog="signoff", description="Serve a decisions file, or a folder of round-NN.json files, as a "
                                     "local page and save the answers beside them. Prints the answers paths on exit.")
    parser.add_argument("decisions", nargs="?", help="a decisions JSON file, or a folder of round-NN.json files")
    parser.add_argument("--history", metavar="ROOT", help="instead: show every past round under this project root, "
                        "read only")
    parser.add_argument("--folder", metavar="PATH", help="with --history: the decisions folder, relative to ROOT "
                        "or absolute (default %s)" % DEFAULT_FOLDER)
    parser.add_argument("--since", type=_date, metavar="YYYY-MM-DD", help="with --history: only topics from this date")
    parser.add_argument("--no-open", action="store_true", help="print the start link but do not open a browser")
    parser.add_argument("--timeout", type=_minutes, default=120.0, metavar="MINUTES",
                        help="stop after this many idle minutes, exit code 2 (default 120; 0 = never)")
    parser.add_argument("--port", metavar="N", help="listen on this port of 127.0.0.1, for a tunnel "
                        "set up once (default: SIGNOFF_PORT, else 0 = a random port)")
    args = parser.parse_args(argv)
    if (args.decisions is None) == (args.history is None):
        parser.error("give a decisions file or folder, or --history ROOT")
    if args.since and not args.history:
        parser.error("--since goes with --history")
    if args.folder and not args.history:
        parser.error("--folder goes with --history")
    # Checked here, not by argparse, so a bad value is one line without the usage, as a bad SIGNOFF_PORT is.
    if args.port is not None:
        args.port, bad = port_number(args.port), "signoff: --port must be " + PORT_HELP
    else:
        args.port, bad = env_port(), BAD_ENV_PORT
    if args.port is None:
        print(bad, file=sys.stderr)
        return EXIT_ERROR
    if args.history:
        return _history(args)
    return _run(args)


if __name__ == "__main__":
    sys.exit(main())
