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

from common import BAD_ENV_PORT, DEFAULT_FOLDER, EXIT_DONE, EXIT_ERROR, PORT_HELP, env_port, inbox_home, port_number
from hooks import _inbox_done, _inbox_requests, inbox_hook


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
    if sys.version_info < (3, 9):  # what loads before it runs on 3.7, so this line can speak (test_cli.OldPython)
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
    # Every other command loads the rest here, at its start: the hooks above never pay for it, and no module loads late
    # in a long run.
    from history import _history
    from inbox import _inbox_open_args, _inbox_rows, _inbox_serve, _inbox_stop
    from rounds import _plan, _run
    if argv == ["inbox", "serve"]:
        return _inbox_serve()
    if argv[:2] == ["inbox", "open"]:
        return _inbox_open_args(argv[2:])
    if argv == ["inbox", "stop"]:
        return _inbox_stop()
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


def __getattr__(name):
    """signoff.<name> for every name of the modules below (PEP 562), for the tests and tools that import signoff.
    The command line never asks: main() imports what it runs."""
    import common, history, hooks, inbox, rounds
    for module in (common, hooks, rounds, history, inbox):
        if name in vars(module):
            return vars(module)[name]
    raise AttributeError("module 'signoff' has no attribute %r" % name)


if __name__ == "__main__":
    sys.exit(main())
