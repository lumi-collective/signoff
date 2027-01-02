"""A run: the decisions file and its checks, the answers, the page and its server, the waiter, signoff plan."""
import argparse
import bisect
import datetime
import hashlib
import http.server
import json
import math
import os
import re
import secrets
import signal
import socket
import socketserver
import stat
import sys
import threading
import time
import unicodedata
from pathlib import Path, PureWindowsPath

from common import (CONTROL_CHARS, EXIT_DONE, EXIT_ERROR, EXIT_TIMEOUT, RUNS_MAX_AGE, SAVED_PATTERN, NoLocks, _alive,
                    _entry_ok,
                    _json_object, _mtime, _read_file, _read_json, _recent, _same, inbox_alive, inbox_home, inbox_on,
                    json_loads, port_in_use, project_id, project_name, project_root, read_prefs, read_regular,
                    taken_port, try_lock, unlock, utc_now, write_atomic)


HERE = Path(__file__).resolve().parent
MAX_BODY = 256 * 1024
MAX_TEXT = 20000
MAX_DECISIONS = 2 * 1024 * 1024
MAX_ROUND_BODY = 32 * 1024 * 1024
# After the start link is used, a Done ends the run only this many seconds later, so a program that used the link
# before the browser cannot finish the run before the browser arrives and finds the link spent.
DONE_GRACE = 5.0
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif"}
BOARD_TYPES = (".html", ".htm")
MAX_BOARD = 2 * 1024 * 1024
ATTACHMENT_TYPES = (".md", ".txt", ".diff", ".patch")
MAX_ATTACHMENT = 256 * 1024
# Attachments go inside the page, so these count their size there, escaped (a "<" takes 6 bytes).
MAX_ATTACHMENTS = 2 * 1024 * 1024  # one round's together
# A .md attachment also goes as a tree (_md_trees), built at a round page's first request, on its thread, and at
# each past-decisions build. A build's time follows the trees it makes: a plan-like file's is 6.3 times its size as
# sent, the worst shape's (lists nested MD_DEPTH deep on every line) 148 times. So both budgets are for the whole
# build, kept or not, and a tree stops being made once past what is left. Measured on an M4 Pro, 2026-11-28, with
# 12 shapes in files of 4 to 256 KiB, one a round: the worst build 0.08 s on Python 3.13, 0.12 s on 3.9 (with a
# budget per round instead, 3.0 and 3.8 s); 60 past rounds of hostile files 0.17 to 0.25 s (0.5.0: 0.14 to 0.16 s).
# The lower bound counts no empty table cell and no inline node inside another, so those shapes run to MAX_MD_INPUT:
# 1 MiB of empty table cells took 0.35 s on 3.13 and 0.51 s on 3.9 (the security review's probe).
# One hostile 256 KiB file took 12 to 37 MiB more while parsed (5 shapes; deep lists 12 to 14), was 33 to 97 MiB.
# A description_md has no size limit of its own: one of 1 MiB took up to 124 MiB more (the review's probe, 2027-01-02).
MAX_MD_INPUT = 1024 * 1024  # .md bytes one page build parses, charged before each parse
MAX_MD_TREES = 3 * 1024 * 1024  # bytes of trees one page build makes, as sent: room for 480 KiB of plan-like text
MAX_ITEM_ATTACHMENTS = 20
MAX_ROUND_ATTACHMENTS = 200  # each one is a file read at start
MAX_ITEM_COMMANDS = 10
MAX_COMMAND_TEXT = 4000  # characters; with the lines cap, a block the user can read before running it
MAX_COMMAND_LINES = 60
COMMAND_LANG = re.compile(r"^[A-Za-z0-9+#._-]{1,20}$")
HIDDEN_CATEGORIES = ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn")
BLANK_CHARS = (0x2800, 0xFFFC)  # draw nothing, yet are not white space: the Braille blank, the object replacement
# Variation selector 16 and the zero-width joiner build an emoji (the warning sign is U+26A0 U+FE0F). They are
# allowed in a caption only, which is shown and never pasted.
EMOJI_JOINERS = (chr(0xFE0F), chr(0x200D))
# Default_Ignorable_Code_Point from https://www.unicode.org/Public/16.0.0/ucd/DerivedCoreProperties.txt: drawn as
# nothing, yet still in the text (a combining grapheme joiner, variation selectors, Hangul fillers, tags).
# unicodedata has no such property.
DEFAULT_IGNORABLE = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                     (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                     (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3),
                     (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
MAX_CONTEXT = 120  # characters in a round's context line: room for a session and its task, not for a transcript
MAX_ITEM_LINE = 200  # characters in an item's irreversible and settled lines
MAX_STEPS = 10000  # a number item's values from min to max
MAX_SCALE = 10 ** 12  # a number item's largest value, in steps: a float holds the grid to a 500th of a step
MAX_VALUE = 10 ** 15  # a number item's largest value: a float holds every whole number up to it, and no sum overflows
MAX_UNIT = 16  # characters in a number item's unit
MAX_MARKS = 50
MAX_LINE_NOTES = 50  # an answer's notes on its item's attachment lines
MAX_QUOTE = 300  # code points of the noted line kept with a note, its anchor when the file changes
MAX_INSTEAD = 2000  # characters of the text a note puts in its line's place
LINE_NOTE_KEYS = {"att", "line", "quote", "comment"}  # and "instead", when the user wrote one
# A board is the agent's own HTML with scripts. Served with this header it runs in a sandbox with an opaque
# origin even when its URL is opened directly: it cannot read the page or send a save, and loads nothing from outside.
# WebRTC is beyond any page policy, so boards must hold nothing secret.
BOARD_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
             "img-src data:; font-src data:; media-src data:; base-uri 'none'; form-action 'none'")
THEME_QUERIES = ("theme=light", "theme=dark")
MAX_PREFS_BODY = 256  # the keys of PREFS a page sends at once
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
IMG_ROUTE = re.compile(r"^img/(0|[1-9][0-9]{0,3})$")
SAVE_ROUTE = re.compile(r"^save/(0|[1-9][0-9]{0,2})$")
# Boards live under their own token, which opens nothing else: a board can read its own URL.
BOARD_ROUTE = re.compile(r"^(0|[1-9][0-9]{0,3})/(0|[1-9][0-9]{0,3})$")
ROUND_FILE = re.compile(r"^round-([0-9]{1,4})\.json$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
LEADING_UNC = re.compile(r"^[\\/]{2}")
# Option ids start with a letter or digit, so these two choices can never clash with one of them.
OTHER, SKIP = "_other", "_skip"

TOP_KEYS = ("version", "title", "tab", "intro", "notice", "lang", "items", "free_text", "context")
TOP_REQUIRED = ("version", "title", "items")
ITEM_KEYS = ("id", "group", "title", "description", "description_md", "cost", "images", "select", "options", "recommended", "comment",
             "other", "skippable", "marks", "sensitive", "criteria", "attachments", "commands",
             "blocking", "range", "stakes", "irreversible", "settled", "lines")
ITEM_REQUIRED = ("id", "title")  # and options for one and many, range and recommended for number
RANGE_KEYS = ("min", "max", "step", "unit")
IMAGE_KEYS = ("src", "html", "caption", "alt", "boxes")
ATTACHMENT_KEYS = ("src", "caption", "open")
COMMAND_KEYS = ("text", "lang", "caption")
OUTCOME_KEYS = ("log", "line", "date")
OPTION_KEYS = ("id", "label", "detail", "facts")
CRITERION_KEYS = ("id", "label")
FACT_KEYS = ("text", "tone")
TONE_VALUES = ("good", "mid", "bad")  # the page uses them as class names, so the list stays closed
FREE_TEXT_KEYS = ("title", "placeholder")
SELECT_VALUES = ("one", "many", "number")
STAKES_VALUES = ("low", "medium", "high")
SOURCE_VALUES = ("recommended", "accept_all", "user", "notification", "elsewhere")
ANSWER_KEYS = ("answers", "free_text", "done", "accepted")
STORED_KEYS = ANSWER_KEYS + ("version", "saved", "decisions", "accepted_at", "changed_after_accept")

# signoff plan (AD-29): the mod's plan review. Every text of its round is here, in one place; the model gives only
# the plan.
PLAN_TOPIC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-plan-[A-Za-z0-9-]{1,8}")  # fullmatch: the mod's topic name
# Every file of a round's number (answers, Markdown copy, outcome, lock), so a new round never meets one left there.
PLAN_NUMBERED = re.compile(r"(?:round|plan)-([0-9]+)\.")
# The white space JavaScript's trimEnd() cuts (ECMAScript WhiteSpace and LineTerminator), which the mod cuts too, so
# both hold the same bytes. Python's rstrip() would cut U+001C to U+001F and U+0085 as well, and keep U+FEFF.
PLAN_TRIM = "".join(map(chr, (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20, 0xA0, 0x1680) + tuple(range(0x2000, 0x200B))
                         + (0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF)))
PLAN_USAGE = "usage: signoff plan --topic <YYYY-MM-DD-plan-id> --folder <decisions folder> [--resume], plan on stdin"
PLAN_TITLE, PLAN_TAB, PLAN_CONTEXT, PLAN_QUESTION, PLAN_CAPTION = (
    "Plan review", "Plan", "Plan mode", "Approve this plan?", "The plan")
PLAN_DESCRIPTION = ("The agent's plan is attached below. Approve it, or choose \"Ask for changes\" and say what in the "
                    "comment or in notes on the plan's lines: they go back to the agent. After an approval, Claude "
                    "Code leaves plan mode with no dialog and, where tried, goes back to the mode you were in before "
                    "plan mode, auto mode too. On some setups Claude Code may ask once more.")
PLAN_OPTIONS = (("approve", "Approve the plan"), ("revise", "Ask for changes"))
PLAN_LOG = "signoff plan"  # an outcome file's log: the past-decisions page shows "logged in <log>"
PLAN_REPLACED = "replaced by round-%02d"
PLAN_NOT_SHOWN = "not shown: the inbox is older than this plugin; restart it"


class DecisionsError(ValueError):
    """The decisions file, or the answers file beside it, cannot be used. The message says where."""


def _keys(obj, allowed, required, where):
    if not isinstance(obj, dict):
        raise DecisionsError("%s: must be an object" % where)
    unknown = sorted(set(obj) - set(allowed))
    if unknown:
        raise DecisionsError("%s: unknown key %s (allowed: %s)" % (where, ", ".join(map(repr, unknown)), ", ".join(allowed)))
    missing = [k for k in required if k not in obj]
    if missing:
        raise DecisionsError("%s: missing %s" % (where, ", ".join(map(repr, missing))))


def _text(obj, key, where):
    if key in obj and not isinstance(obj[key], str):
        raise DecisionsError("%s: %r must be a string" % (where, key))


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _finite(v):
    """A number that is a value: json.loads also reads NaN, Infinity and 1e999 (inf), and an int past a float's
    range makes math.isfinite raise."""
    try:
        return _number(v) and math.isfinite(v)
    except OverflowError:
        return False


def _on_grid(rng, v):
    """v is a finite number in the range and a whole number of steps from min, give or take float rounding: the
    page sends the value its slider holds, as a decimal string turned into a float."""
    if not _finite(v) or abs(v) > MAX_VALUE or not rng["min"] <= v <= rng["max"]:
        return False
    try:  # the loader's bounds keep these finite; a range built some other way must still only say no
        k = round((v - rng["min"]) / rng["step"])
        return abs(v - rng["min"] - k * rng["step"]) <= 1e-9 * rng["step"] + 2e-15 * max(abs(rng["min"]), abs(v))
    except (ArithmeticError, ValueError):
        return False


def _snap(rng, v):
    """The grid point nearest v, as a decimal reader of min and step has it: 0.1 + 2 * 0.1 is 0.30000000000000004
    in floats, so a float is rounded to the decimal places min and step are written with."""
    k = round((v - rng["min"]) / rng["step"])
    if isinstance(rng["min"], int) and isinstance(rng["step"], int):
        return rng["min"] + k * rng["step"]
    from decimal import Decimal  # here, not at the top: the hooks run in every session and never get here

    places = max(-Decimal(repr(float(x))).as_tuple().exponent for x in (rng["min"], rng["step"]))
    return round(rng["min"] + k * rng["step"], max(places, 0))


def _num_text(item, v, unit_text=str):
    """A number item's value as people read it, then the unit: a whole number without a point or an exponent,
    within MAX_VALUE, so at most 16 digits and a sign."""
    text = "%d" % v if float(v).is_integer() else repr(float(v))
    unit = item["range"].get("unit")
    return text + " " + unit_text(unit) if unit else text


def _number_item(item, where):
    """select "number": a range, and a recommendation on it, which the page's slider always holds. No options."""
    for key in ("options", "criteria"):
        if key in item:
            raise DecisionsError("%s: a number item takes no %r" % (where, key))
    for key in ("other", "marks"):
        if item[key]:
            raise DecisionsError("%s: a number item takes no %r" % (where, key))
    if "range" not in item:
        raise DecisionsError("%s: missing 'range'" % where)
    rng, rwhere = item["range"], where + ", 'range'"
    _keys(rng, RANGE_KEYS, ("min", "max"), rwhere)
    rng.setdefault("step", 1)
    for key in ("min", "max", "step"):
        if not _finite(rng[key]):
            raise DecisionsError("%s: %r must be a finite number" % (rwhere, key))
    if not rng["min"] < rng["max"]:
        raise DecisionsError("%s: 'min' must be less than 'max'" % rwhere)
    if not rng["step"] > 0:
        raise DecisionsError("%s: 'step' must be more than 0" % rwhere)
    # _on_grid's float slack grows with the values: past this it is no longer a small part of a step.
    if max(abs(rng["min"]), abs(rng["max"])) > MAX_SCALE * rng["step"]:
        raise DecisionsError("%s: 'step' is too small for values this large: 'min' and 'max' must be within %d "
                             "steps of 0" % (rwhere, MAX_SCALE))
    try:
        steps = (rng["max"] - rng["min"]) / rng["step"]  # floats overflow to inf, ints raise
    except OverflowError:
        steps = math.inf
    if steps > MAX_STEPS:
        raise DecisionsError("%s: more than %d steps from 'min' to 'max'" % (rwhere, MAX_STEPS))
    if max(abs(rng["min"]), abs(rng["max"])) > MAX_VALUE:
        raise DecisionsError("%s: 'min' and 'max' must lie between -1e15 and 1e15" % rwhere)
    _text(rng, "unit", rwhere)
    unit = rng.get("unit", "")
    if len(unit) > MAX_UNIT or any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in unit):
        raise DecisionsError("%s: 'unit' must be one line of up to %d characters" % (rwhere, MAX_UNIT))
    if "recommended" not in item:
        raise DecisionsError("%s: a number item needs 'recommended'" % where)
    if not _on_grid(rng, item["recommended"]):
        raise DecisionsError("%s: 'recommended' must be a number from %s to %s, on a step of %s"
                             % (where, rng["min"], rng["max"], rng["step"]))
    snapped = _snap(rng, item["recommended"])  # what the page's slider saves for it
    if _on_grid(rng, snapped):  # past a max that is off the grid it is not: the value stays as written
        item["recommended"] = snapped


def _box_ok(box):
    """[x, y, w, h] in percent of the picture, inside it."""
    if not (isinstance(box, list) and len(box) == 4 and all(_number(v) for v in box)):
        return False
    x, y, w, h = box
    return 0 <= x <= 100 and 0 <= y <= 100 and 0 < w and 0 < h and x + w <= 100.01 and y + h <= 100.01


def _inside(folder, src, where):
    """Resolve a file named in the decisions inside their folder. The text is checked first, on every OS: on
    Windows a UNC path (\\\\host\\share) would open a network connection and send the user's NTLM hash, and a
    drive-relative one (C:foo) reaches another folder. An absolute local path passes, as in 0.1.0, and must then
    lead inside the folder. The control-character and drive or network messages leave the path out; the resolve and
    folder errors show it as written."""
    if CONTROL_CHARS.search(src):
        raise DecisionsError("%s: the path holds a control character" % where)
    # A drive without a root is drive-relative (C:foo); C:\x is an absolute path, left to the folder check. Two
    # leading separators cover every UNC form, also the one-part \\host that Python 3.9 gives no drive.
    win = PureWindowsPath(src)
    if LEADING_UNC.match(src) or (win.drive and not win.root):
        raise DecisionsError("%s: the path must be relative to the decisions file's folder; a drive or network "
                             "path points outside it" % where)
    try:
        path = (folder / src).resolve()
    except (ValueError, RuntimeError, OSError) as e:  # a link loop on Python before 3.13, a name too long
        raise DecisionsError("%s: %r cannot be resolved (%s)" % (where, src, type(e).__name__))
    if path != folder and folder not in path.parents:
        raise DecisionsError("%s: %r is outside the decisions file's folder (links are followed)" % (where, src))
    return path


def _image(img, folder, where, lenient=False):
    """Check one entry of an item's images: a picture (src) or a board (html). Returns its resolved path, or None
    when lenient and the file is missing."""
    _keys(img, IMAGE_KEYS, (), where)
    if ("src" in img) == ("html" in img):
        raise DecisionsError("%s: needs exactly one of 'src' (a picture) or 'html' (a board)" % where)
    for key in ("src", "html", "caption", "alt"):
        _text(img, key, where)
    board = "html" in img
    if board and "boxes" in img:
        raise DecisionsError("%s: 'boxes' are for pictures; a board draws its own highlights" % where)
    boxes = img.get("boxes", [])
    if not isinstance(boxes, list):
        raise DecisionsError("%s: 'boxes' must be a list of [x, y, w, h] in percent" % where)
    for box in boxes:
        if not _box_ok(box):
            raise DecisionsError("%s: 'boxes' entry %r must be [x, y, w, h] in percent of the image, inside 0-100"
                                 % (where, box))
    src = img["html" if board else "src"]
    path = _inside(folder, src, where)
    suffix = path.suffix.lower()
    if board:
        if suffix not in BOARD_TYPES:
            raise DecisionsError("%s: %r must be an HTML file (.html)" % (where, src))
    elif suffix == ".svg":
        raise DecisionsError("%s: %r is SVG, which can carry scripts; render it to PNG first" % (where, src))
    elif suffix not in IMAGE_TYPES:
        raise DecisionsError("%s: %r must be PNG, JPEG, WebP or GIF" % (where, src))
    if not path.is_file():
        if lenient:
            return None
        raise DecisionsError("%s: %r not found" % (where, src))
    return path


def _attachment(att, folder, where, used, lenient=False):
    """Check one attachment and read its text into it, as 'text'. A path rule broken fails in both modes, as for
    pictures; a file that cannot be read fails too, except with lenient (the history page), where it gets
    'missing', the reason. used[0] counts the round's bytes so far, as they go into the page. Messages name src
    as written, never a local path."""
    _keys(att, ATTACHMENT_KEYS, ("src",), where)
    for key in ("src", "caption"):
        _text(att, key, where)
    if not isinstance(att.get("open", False), bool):
        raise DecisionsError("%s: 'open' must be true or false" % where)
    src = att["src"]
    if PureWindowsPath(src).anchor:  # a new key, and the page shows src: no local path, not even a rooted one
        raise DecisionsError("%s: the path must be relative to the decisions file's folder" % where)
    path = _inside(folder, src, where)
    if path.suffix.lower() not in ATTACHMENT_TYPES:
        raise DecisionsError("%s: %r must be a text file, .md, .txt, .diff or .patch" % (where, src))
    reason = None
    try:
        if not path.exists():
            reason = "not found"
        elif not path.is_file():
            reason = "not a file"
        elif path.stat().st_size > MAX_ATTACHMENT:
            reason = "larger than %d KiB" % (MAX_ATTACHMENT >> 10)
        else:
            text = read_image(path, MAX_ATTACHMENT).decode("utf-8-sig")
            size = _page_size(text)
            if used[0] + size > MAX_ATTACHMENTS:
                reason = "over the %d MiB limit for one round's attachments in the page" % (MAX_ATTACHMENTS >> 20)
            else:
                att["text"] = text
                used[0] += size
    except OSError as e:
        reason = "cannot be read (%s)" % (e.strerror or type(e).__name__)  # str(e) would hold the path
    except UnicodeDecodeError:
        reason = "not UTF-8 text"
    except (DecisionsError, RuntimeError):  # RuntimeError: a link loop swapped in, on Python before 3.13
        reason = "changed while Signoff was reading it"
    if reason is None:
        return
    if not lenient:
        raise DecisionsError("%s: %r: %s" % (where, src, reason))
    att["missing"] = reason


def _facts(facts, criteria, where):
    """An option's facts: {criterion id: {text, tone}}, only for the item's own criteria."""
    if not criteria:
        raise DecisionsError("%s: 'facts' needs the item's 'criteria'" % where)
    if not isinstance(facts, dict):
        raise DecisionsError("%s: 'facts' must be an object keyed by criterion id" % where)
    for cid, fact in facts.items():
        if cid not in criteria:
            raise DecisionsError("%s: 'facts': %r is not one of this item's criteria (%s)"
                                 % (where, cid, ", ".join(criteria)))
        fwhere = "%s, fact %r" % (where, cid)
        _keys(fact, FACT_KEYS, ("text",), fwhere)
        _text(fact, "text", fwhere)
        if "tone" in fact and fact["tone"] not in TONE_VALUES:
            raise DecisionsError("%s: 'tone' must be one of %s" % (fwhere, ", ".join(TONE_VALUES)))


def _item(item, n, folder, images, used, lenient=False):
    where = "item %d" % n
    if isinstance(item, dict) and isinstance(item.get("id"), str):
        where = "item %d (%s)" % (n, item["id"])
    _keys(item, ITEM_KEYS, ITEM_REQUIRED, where)
    if not isinstance(item["id"], str) or not ID_PATTERN.fullmatch(item["id"]):
        raise DecisionsError("%s: 'id' must match %s" % (where, ID_PATTERN.pattern))
    for key in ("group", "title", "description", "description_md", "cost"):
        _text(item, key, where)
    if "description" in item and "description_md" in item:
        raise DecisionsError("%s: give 'description' or 'description_md', not both" % where)
    item.setdefault("select", "one")
    item.setdefault("comment", True)
    item.setdefault("other", False)
    item.setdefault("skippable", False)
    item.setdefault("marks", False)
    item.setdefault("sensitive", False)
    item.setdefault("blocking", False)
    if item["select"] not in SELECT_VALUES:
        raise DecisionsError("%s: 'select' must be \"one\", \"many\" or \"number\"" % where)
    for key in ("comment", "other", "skippable", "marks", "sensitive", "blocking"):
        if not isinstance(item[key], bool):
            raise DecisionsError("%s: %r must be true or false" % (where, key))
    criteria = {}  # criterion ids as keys: in order for the error text, and a fast lookup for each fact
    if "criteria" in item:
        if not isinstance(item["criteria"], list) or not item["criteria"]:
            raise DecisionsError("%s: 'criteria' must be a non-empty list of {id, label}" % where)
        for k, crit in enumerate(item["criteria"], 1):
            cwhere = "%s, criterion %d" % (where, k)
            _keys(crit, CRITERION_KEYS, CRITERION_KEYS, cwhere)
            if not isinstance(crit["id"], str) or not ID_PATTERN.fullmatch(crit["id"]):
                raise DecisionsError("%s: 'id' must match %s" % (cwhere, ID_PATTERN.pattern))
            if crit["id"] in criteria:
                raise DecisionsError("%s: duplicate criterion id %r" % (cwhere, crit["id"]))
            criteria[crit["id"]] = None
            _text(crit, "label", cwhere)
    if item["select"] == "number":
        _number_item(item, where)
    elif "range" in item:
        raise DecisionsError("%s: 'range' is only for select \"number\"" % where)
    elif "options" not in item:
        raise DecisionsError("%s: missing 'options'" % where)
    else:
        options = item["options"]
        if not isinstance(options, list) or len(options) < (2 if item["select"] == "one" else 1):
            raise DecisionsError("%s: 'options' needs at least %s"
                                 % (where, "two" if item["select"] == "one" else "one"))
        seen = set()
        for k, opt in enumerate(options, 1):
            owhere = "%s, option %d" % (where, k)
            _keys(opt, OPTION_KEYS, ("id", "label"), owhere)
            if not isinstance(opt["id"], str) or not ID_PATTERN.fullmatch(opt["id"]):
                raise DecisionsError("%s: 'id' must match %s" % (owhere, ID_PATTERN.pattern))
            if opt["id"] in seen:
                raise DecisionsError("%s: duplicate option id %r" % (owhere, opt["id"]))
            seen.add(opt["id"])
            _text(opt, "label", owhere)
            _text(opt, "detail", owhere)
            if "facts" in opt:
                _facts(opt["facts"], criteria, owhere)
        if "recommended" in item:
            rec = item["recommended"]
            if item["select"] == "one":
                if not isinstance(rec, str) or rec not in seen:
                    raise DecisionsError("%s: 'recommended' must be one option id (%s)"
                                         % (where, ", ".join(sorted(seen))))
            elif not (isinstance(rec, list) and all(isinstance(r, str) and r in seen for r in rec)
                      and len(set(rec)) == len(rec)):
                raise DecisionsError("%s: 'recommended' must be a list of option ids (%s)"
                                     % (where, ", ".join(sorted(seen))))
    shots = item.get("images", [])
    if not isinstance(shots, list):
        raise DecisionsError("%s: 'images' must be a list" % where)
    for k, img in enumerate(shots, 1):
        images.append(_image(img, folder, "%s, image %d" % (where, k), lenient))
    attachments = item.get("attachments", [])
    if not isinstance(attachments, list) or len(attachments) > MAX_ITEM_ATTACHMENTS:
        raise DecisionsError("%s: 'attachments' must be a list of up to %d" % (where, MAX_ITEM_ATTACHMENTS))
    used[1] += len(attachments)
    if used[1] > MAX_ROUND_ATTACHMENTS:
        raise DecisionsError("%s: more than %d attachments in this round" % (where, MAX_ROUND_ATTACHMENTS))
    for k, att in enumerate(attachments, 1):
        _attachment(att, folder, "%s, attachment %d" % (where, k), used, lenient)
    if not isinstance(item.get("lines", False), bool):
        raise DecisionsError("%s: 'lines' must be true or false" % where)
    if item.get("lines") and not attachments:
        raise DecisionsError("%s: 'lines' needs at least one attachment, whose lines the user notes" % where)
    if "commands" in item:
        commands = item["commands"]
        if not isinstance(commands, list) or not 1 <= len(commands) <= MAX_ITEM_COMMANDS:
            raise DecisionsError("%s: 'commands' must be a list of 1 to %d" % (where, MAX_ITEM_COMMANDS))
        for k, cmd in enumerate(commands, 1):
            _command(cmd, "%s, command %d" % (where, k))
    if "stakes" in item and item["stakes"] not in STAKES_VALUES:
        raise DecisionsError("%s: 'stakes' must be \"low\", \"medium\" or \"high\"" % where)
    for key in ("irreversible", "settled"):
        if key in item and not _line_ok(item[key], MAX_ITEM_LINE):
            raise DecisionsError("%s: %r must be one line of 1 to %d characters, with no control or invisible "
                                 "character" % (where, key, MAX_ITEM_LINE))
    if "settled" in item and "recommended" not in item:
        raise DecisionsError("%s: 'settled' needs 'recommended', the choice settled before" % where)


def _line_ok(line, limit):
    """One line the page shows whole: not blank, at most limit characters, no line break or tab, and none of the
    characters a command refuses as invisible. Never cut, so the agent learns at once that it is too long."""
    return isinstance(line, str) and bool(line.strip()) and len(line) <= limit and "\t" not in line \
        and "\n" not in line and _hidden(line) is None


def _hidden(text, allowed=()):
    """The first character of text that may show as nothing, or not as it runs: a control character but tab and
    newline, a format, separator, surrogate, private-use or unassigned one, a default-ignorable one, or a blank
    one. Unassigned is as this Python's Unicode knows it, so an older Python refuses a character a newer Unicode
    assigned. allowed: characters let through all the same."""
    for c in text:
        if c in "\t\n" or c in allowed:
            continue
        n = ord(c)
        if (unicodedata.category(c) in HIDDEN_CATEGORIES or n in BLANK_CHARS
                or any(lo <= n <= hi for lo, hi in DEFAULT_IGNORABLE)):
            return c
    return None


def _command(cmd, where):
    """A command the user pastes into a terminal. The page wraps it; the known invisible and blank characters are
    refused here, and its size is capped, so the user can read it before running it."""
    _keys(cmd, COMMAND_KEYS, ("text",), where)
    for key in COMMAND_KEYS:
        _text(cmd, key, where)
        hidden = _hidden(cmd.get(key, ""), EMOJI_JOINERS if key == "caption" else ())
        if hidden is not None:
            raise DecisionsError("%s: %r holds an invisible character, U+%04X" % (where, key, ord(hidden)))
    text = cmd["text"]
    if not text.strip():
        raise DecisionsError("%s: 'text' is empty" % where)
    if text != text.strip():  # a trailing line break would run it on paste
        raise DecisionsError("%s: 'text' must not start or end with a space or line break" % where)
    if len(text) > MAX_COMMAND_TEXT:
        raise DecisionsError("%s: 'text' has more than %d characters" % (where, MAX_COMMAND_TEXT))
    if text.count("\n") >= MAX_COMMAND_LINES:
        raise DecisionsError("%s: 'text' has more than %d lines" % (where, MAX_COMMAND_LINES))
    if "lang" in cmd and not COMMAND_LANG.fullmatch(cmd["lang"]):
        raise DecisionsError("%s: 'lang' must match %s" % (where, COMMAND_LANG.pattern))


def load_decisions(path, lenient=False):
    """Read and check a decisions file. Returns (decisions with defaults filled, the paths of its pictures and
    boards in page order). Attachments are read into the decisions. With lenient=True a missing picture or board
    is None, and an attachment that cannot be read is marked missing, instead of an error."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as e:
        raise DecisionsError("%s: cannot read it (%s)" % (path, e.strerror or e))
    if size > MAX_DECISIONS:
        raise DecisionsError("%s: larger than %d bytes" % (path, MAX_DECISIONS))
    try:
        data = json_loads(read_regular(path, MAX_DECISIONS).decode("utf-8"))
    except OSError as e:
        raise DecisionsError("%s: cannot read it (%s)" % (path, e.strerror or e))
    except ValueError as e:
        raise DecisionsError("%s: not valid JSON (%s)" % (path, e))
    except RecursionError:
        raise DecisionsError("%s: not valid JSON (nested too deeply)" % path)
    try:
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise DecisionsError("%s: contains an invalid character (a lone UTF-16 surrogate escape)" % path)
    folder = path.resolve().parent
    _keys(data, TOP_KEYS, TOP_REQUIRED, "decisions file")
    if data["version"] != 1 or isinstance(data["version"], bool):
        raise DecisionsError("decisions file: 'version' must be 1")
    for key in ("title", "tab", "intro", "notice", "lang"):
        _text(data, key, "decisions file")
    if "context" in data:
        if not _line_ok(data["context"], MAX_CONTEXT):  # the inbox row shows it whole
            raise DecisionsError("decisions file: 'context' must be one line of 1 to %d characters, with no control "
                                 "or invisible character" % MAX_CONTEXT)
    free = data.setdefault("free_text", {})
    _keys(free, FREE_TEXT_KEYS, (), "free_text")
    for key in FREE_TEXT_KEYS:
        _text(free, key, "free_text")
    items = data["items"]
    if not isinstance(items, list) or not items:
        raise DecisionsError("decisions file: 'items' must be a non-empty list")
    images, ids, used = [], set(), [0, 0]  # attachments: bytes in the page, count
    for n, item in enumerate(items, 1):
        _item(item, n, folder, images, used, lenient)
        if item["id"] in ids:
            raise DecisionsError("item %d: duplicate id %r" % (n, item["id"]))
        ids.add(item["id"])
    return data, images


def check_answers(state, decisions, stored=False, previous=None):
    """Check a save body (or, with stored=True, the answers file) against the decisions. Raises ValueError.
    previous: the round's stored answers, for a save: a line note found there unchanged is not matched against its
    attachment's text again, so a file changed since never blocks a save. A stored read matches no note."""
    if not isinstance(state, dict):
        raise ValueError("answers must be an object")
    extra = set(state) - set(STORED_KEYS if stored else ANSWER_KEYS)
    if extra:
        raise ValueError("unknown key %s" % ", ".join(sorted(map(repr, extra))))
    if stored:
        if state.get("version") != 1 or isinstance(state.get("version"), bool):
            raise ValueError("'version' must be 1")
        if not isinstance(state.get("saved"), str) or not SAVED_PATTERN.fullmatch(state["saved"]):
            raise ValueError("'saved' must be a time like 2026-01-01T12:00:00Z")
        link = state.get("decisions", {"file": "", "sha256": "0" * 64})
        if not (isinstance(link, dict) and set(link) == {"file", "sha256"} and isinstance(link["file"], str)
                and isinstance(link["sha256"], str) and SHA256_PATTERN.fullmatch(link["sha256"])):
            raise ValueError("'decisions' must be {file, sha256}")
        at = state.get("accepted_at", "2026-01-01T00:00:00Z")
        if not isinstance(at, str) or not SAVED_PATTERN.fullmatch(at) \
                or not isinstance(state.get("changed_after_accept", False), bool):
            raise ValueError("'accepted_at' must be a time and 'changed_after_accept' true or false")
    if not isinstance(state.get("accepted", False), bool):
        raise ValueError("'accepted' must be true or false")
    answers, free, done = state.get("answers", {}), state.get("free_text", ""), state.get("done", False)
    if not isinstance(answers, dict) or not isinstance(free, str) or not isinstance(done, bool):
        raise ValueError("'answers' must be an object, 'free_text' a string, 'done' true or false")
    if len(free) > MAX_TEXT:
        raise ValueError("'free_text' is longer than %d characters" % MAX_TEXT)
    items = {it["id"]: it for it in decisions["items"]}
    clean = {}
    for key, ans in answers.items():
        item = items.get(key)
        if item is None:
            raise ValueError("answer for unknown item %r" % key)
        if not isinstance(ans, dict) or set(ans) - {"choice", "comment", "source", "other", "marks", "private",
                                                     "lines"}:
            raise ValueError("answer %r must be {choice, comment, source, other, marks, private, lines}" % key)
        if not isinstance(ans.get("private", False), bool):
            raise ValueError("answer %r: private must be true or false" % key)
        choice, comment = ans.get("choice"), ans.get("comment", "")
        if "source" in ans and ans["source"] not in SOURCE_VALUES:
            raise ValueError("answer %r: source must be one of %s" % (key, ", ".join(SOURCE_VALUES)))
        valid = {o["id"] for o in item.get("options", [])}
        if item["other"]:
            valid.add(OTHER)
        if item["skippable"]:
            valid.add(SKIP)
        if item["select"] == "number":
            ok = choice is None or (isinstance(choice, str) and choice in valid) or _on_grid(item["range"], choice)
        elif item["select"] == "one":
            ok = choice is None or (isinstance(choice, str) and choice in valid)
        else:
            ok = isinstance(choice, list) and all(isinstance(c, str) and c in valid for c in choice) \
                and len(set(choice)) == len(choice)
        if not ok:
            raise ValueError("answer %r: choice %r is not an option of this item" % (key, choice))
        if not isinstance(comment, str) or len(comment) > MAX_TEXT:
            raise ValueError("answer %r: comment must be a string up to %d characters" % (key, MAX_TEXT))
        picked = choice if isinstance(choice, list) else [choice]
        if SKIP in picked and len(picked) > 1:
            raise ValueError("answer %r: skip cannot be combined with another choice" % key)
        clean[key] = {"choice": choice, "comment": comment}
        if OTHER in picked:
            other = ans.get("other", "")
            if not isinstance(other, str) or len(other) > MAX_TEXT:
                raise ValueError("answer %r: other must be a string up to %d characters" % (key, MAX_TEXT))
            clean[key]["other"] = other
        elif "other" in ans:
            raise ValueError("answer %r: other text without the Other choice" % key)
        if "marks" in ans:
            clean[key]["marks"] = _check_marks(ans["marks"], item, key)
        if "lines" in ans:
            old = None if stored else ((previous or {}).get("answers") or {}).get(key, {}).get("lines", [])
            clean[key]["lines"] = _check_lines(ans["lines"], item, key, old)
        if "source" in ans:
            clean[key]["source"] = ans["source"]
        if "private" in ans:
            clean[key]["private"] = ans["private"]
    result = {"answers": clean, "free_text": free, "done": done, "accepted": state.get("accepted", False)}
    try:
        json.dumps(result, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("text contains an invalid character (a lone UTF-16 surrogate)")
    return result


def _check_marks(marks, item, key):
    if not item["marks"]:
        raise ValueError("answer %r: this item takes no marks" % key)
    if not isinstance(marks, list) or len(marks) > MAX_MARKS:
        raise ValueError("answer %r: marks must be a list of up to %d" % (key, MAX_MARKS))
    pictures = [i for i, img in enumerate(item.get("images", [])) if "src" in img]
    for mark in marks:
        ok = isinstance(mark, dict) and set(mark) == {"image", "box", "comment"}
        ok = ok and isinstance(mark["image"], int) and not isinstance(mark["image"], bool) and mark["image"] in pictures
        ok = ok and _box_ok(mark["box"]) and isinstance(mark["comment"], str) and len(mark["comment"]) <= MAX_TEXT
        if not ok:
            raise ValueError("answer %r: a mark must be {image: <picture index>, box: [x, y, w, h] in percent, "
                             "comment: <text>}" % key)
    return marks


def attachment_lines(text):
    """An attachment's lines as a line note counts them (the page counts alike): split on LF only, one CR cut off
    each line's end, no line after a final LF. A lone CR or U+2028 stays inside its line, so not splitlines()."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _check_lines(notes, item, key, old):
    """An answer's line notes. Each names an attachment of the item by index, a line from 1 and that line's first
    MAX_QUOTE code points. old: the notes stored for this item, whose unchanged ones are not matched again; None
    (a stored read) matches none. Errors name a note's position only, never its text."""
    if not item.get("lines"):
        raise ValueError("answer %r: this item takes no line notes" % key)
    if not isinstance(notes, list) or len(notes) > MAX_LINE_NOTES:
        raise ValueError("answer %r: lines must be a list of up to %d" % (key, MAX_LINE_NOTES))
    atts = item.get("attachments", [])
    for n, note in enumerate(notes, 1):
        ok = isinstance(note, dict) and set(note) - {"instead"} == LINE_NOTE_KEYS
        ok = ok and type(note["att"]) is int and 0 <= note["att"] < len(atts)
        # No file within MAX_ATTACHMENT bytes has more lines; a larger line a page would round past 2^53.
        ok = ok and type(note["line"]) is int and 1 <= note["line"] <= MAX_ATTACHMENT
        ok = ok and isinstance(note["quote"], str) and len(note["quote"]) <= MAX_QUOTE
        ok = ok and isinstance(note["comment"], str) and len(note["comment"]) <= MAX_TEXT
        ok = ok and (isinstance(note["instead"], str) and 1 <= len(note["instead"]) <= MAX_INSTEAD if "instead" in note
                     else note["comment"] != "")
        if not ok:
            raise ValueError("answer %r: line note %d must be {att: <attachment index>, line: <line from 1>, quote: "
                             "<the line, up to %d characters>, comment: <text>}, with instead: <1 to %d characters> or "
                             "a comment that is not empty" % (key, n, MAX_QUOTE, MAX_INSTEAD))
    if old is None:
        return notes
    found = {}
    for n, note in enumerate(notes, 1):
        if note in old:  # the types are checked above, so True never equals 1 here
            continue
        if note["att"] not in found:
            found[note["att"]] = attachment_lines(atts[note["att"]].get("text", ""))  # no text: a file not read
        lines = found[note["att"]]
        if note["line"] > len(lines) or lines[note["line"] - 1][:MAX_QUOTE] != note["quote"]:
            raise ValueError("answer %r: line note %d does not match its line in the attachment" % (key, n))
    return notes


def load_outcome(path):
    """The agent's note of what a round led to: {log, line, date}, all text."""
    data = json_loads(read_regular(path, MAX_DECISIONS).decode("utf-8"))
    if not (isinstance(data, dict) and set(data) == set(OUTCOME_KEYS)
            and all(isinstance(data[k], str) and len(data[k]) <= MAX_TEXT for k in OUTCOME_KEYS)):
        raise ValueError("must be {log, line, date}, all text")
    try:
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("text contains an invalid character (a lone UTF-16 surrogate)")
    return data


def answers_path_for(decisions_path):
    p = Path(decisions_path).resolve()
    return p.with_name(p.stem + ".answers.json")


def ensure_gitignore(folder):
    """Keep raw answers and round locks out of git: write a .gitignore only when the folder has none. Never
    overwrites."""
    try:
        with open(Path(folder) / ".gitignore", "x", encoding="utf-8") as f:
            f.write("*.answers.json\n*.answers.md\n*.json.lock\n")
        return True
    except FileExistsError:
        return False


MAX_IMAGE = 20 * 1024 * 1024


def read_image(path, limit=MAX_IMAGE):
    """Read a picture or board and make sure the file read is the one that was checked: a link swapped in
    between the check and the read would point outside the folder. Non-blocking, and only a regular file: a FIFO
    swapped in after the checks would otherwise block the open or the read for good."""
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise DecisionsError("%s: not a regular file" % path)
        try:
            real = path.resolve()
        except RuntimeError:  # a link loop swapped in after the open, on Python before 3.13
            real = None
        same = os.stat(str(real)) if real == path else None
        if same is None or (st.st_dev, st.st_ino) != (same.st_dev, same.st_ino):
            raise DecisionsError("%s: changed while Signoff was reading it" % path)
        with os.fdopen(fd, "rb") as f:
            fd = None
            data = f.read(limit + 1)
        if len(data) > limit:
            raise DecisionsError("%s: larger than %d MiB" % (path, limit >> 20))
        return data
    finally:
        if fd is not None:
            os.close(fd)


def read_board(path):
    data = read_image(path, MAX_BOARD)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise DecisionsError("%s: a board must be UTF-8 text" % path)
    return data


# Inline markup, HTML, a quote, a code fence, strikethrough, an & that could start a character reference, a #
# run that would close a heading, what makes a bare URL a link in GFM: the colon of "<scheme>://" and the dot of
# "www.", and a % after a %: Obsidian (a notes vault) hides the text between two %% as a comment.
_MD_INLINE = re.compile(
    r"([\\`*_\[\]<>|~]|&(?=[#A-Za-z0-9])|(?<=\s)#(?=#*$)|(?<=[A-Za-z0-9]):(?=//)|(?<=www)\.|(?<=%)%)")
# At the start of a line: a heading, a list item (an empty one too), a thematic break, setext underline or a
# table's delimiter row (only -, : and spaces, with a -), an ordered list item.
_MD_LINE_START = re.compile(r"^(#|[-+](?=\s|$)|(?=[-:\s]*-)[-:](?=[-:\s]*$)|=(?==*$)|\d+(?=[.)]))")


MD_LABELS = {
    "en": {"choice": "Choice", "source": "Source", "comment": "Comment", "mark": "Mark %d, picture %d at %s "
           "(x, y, w, h in %%): %s", "attachment": "Attachment", "saved": "Saved", "accepted": "Accepted",
           "done": "Done", "yes": "yes", "no": "no", "skipped": "Skipped", "other": "Other", "rec": "recommended",
           "not_rec": "not recommended", "nothing": "nothing chosen", "none": "(none)", "private": "(private)",
           "anything": "Anything else", "recommended": "recommendation, not changed", "accept_all": "Accept all",
           "user": "the user", "notification": "recommendation, accepted from a notification", "unknown": "unknown", "yes_at": "yes, %s", "changed": "no, changed after it was accepted",
           "command": "Command", "stakes": "Stakes",
           "low": "low", "medium": "medium", "high": "high", "irreversible": "Cannot be undone",
           "settled": "Settled earlier, says the agent", "line": "Line note, %s line %d, “%s”: %s",
           "instead": "Instead"},
    "hu": {"choice": "Választás", "source": "Forrás", "comment": "Megjegyzés", "mark": "Jelölés %d, %d. kép, %s "
           "(x, y, sz, m, %%-ban): %s", "attachment": "Melléklet", "saved": "Mentve", "accepted": "Elfogadva",
           "done": "Kész", "yes": "igen", "no": "nem", "skipped": "Kihagyva", "other": "Egyéb", "rec": "javasolt",
           "not_rec": "nem javasolt", "nothing": "nincs választás", "none": "(nincs)", "private": "(privát)",
           "anything": "Bármi más", "recommended": "a javaslat, változatlanul", "accept_all": "Javaslatok elfogadása",
           "user": "a felhasználó", "notification": "a javaslat, értesítésből elfogadva", "unknown": "ismeretlen", "yes_at": "igen, %s",
           "changed": "nem, elfogadás után módosítva", "command": "Parancs", "stakes": "Tét", "low": "alacsony",
           "medium": "közepes", "high": "magas", "irreversible": "Nem vonható vissza",
           "settled": "Korábban eldőlt, az ágens szerint", "line": "Sor-megjegyzés, %s %d. sora, „%s”: %s",
           "instead": "Helyette"},
}


def md_labels(decisions):
    """The Markdown copy's labels in the round's language (the page's rule: the part before "-" or "_"; a language
    without labels gets English)."""
    code = re.split(r"[-_]", decisions.get("lang", "en").strip().lower())[0]
    return MD_LABELS.get(code, MD_LABELS["en"])


def md_text(text, none="(none)"):
    """Plain text for Markdown. Inline markup characters and HTML brackets are backslash-escaped everywhere;
    block markers only at the start of a line. Leading spaces are dropped (no code blocks), and line breaks
    become hard breaks inside the same block. A control (but tab), format or lone surrogate character shows as
    U+XXXX: a bidi override would reverse the rest of the line, and a zero-width one would hide."""
    out = []
    for line in text.splitlines():
        line = "".join("U+%04X" % ord(c) if c != "\t" and unicodedata.category(c) in ("Cc", "Cf", "Cs") else c
                       for c in line.strip())
        line = _MD_INLINE.sub(r"\\\1", line)
        m = _MD_LINE_START.match(line)
        if m:
            # Escape the marker itself; for "1." or "1)" the escape goes before the dot or bracket.
            cut = m.end() if m.group(1)[0].isdigit() else 0
            line = line[:cut] + "\\" + line[cut:]
        if line:
            out.append(line)
    return "  \n  ".join(out) or none


def md_line(text, none="(none)"):
    """md_text for a heading or list line: every line break that splitlines() honours (CR, U+2028, NEL, ...) is a
    space, so the field cannot split its line and leave a second part as body text."""
    return md_text(" ".join(text.splitlines()), none)


def answers_markdown(decisions, record):
    """The answers as a Markdown page for people, its labels in the round's language; the JSON stays the source of
    truth. Agent text is never translated."""
    lb = md_labels(decisions)
    out = ["# " + md_line(decisions["title"]), ""]
    group = None
    for n, item in enumerate(decisions["items"], 1):
        if item.get("group") and item["group"] != group:
            group = item["group"]
            out += ["## " + md_line(group), ""]
        ans = record["answers"].get(item["id"], {})
        choice = ans.get("choice")
        picked = choice if isinstance(choice, list) else ([] if choice is None else [choice])
        rec = item.get("recommended", [])
        rec = rec if isinstance(rec, list) else [rec]
        # A private answer keeps its text in the JSON for the agent; this copy for people only says it is there.
        private = ans.get("private") is True

        def text(value):
            return lb["private"] if private and value.strip() else md_text(value, lb["none"])
        labels = {o["id"]: md_line(o["label"]) for o in item.get("options", [])}
        if item["select"] == "number" and _number(choice):  # the value is ours to write; the unit is the agent's
            labels[choice] = _num_text(item, choice, lambda unit: md_line(unit, ""))
        labels[SKIP] = lb["skipped"]
        labels[OTHER] = lb["other"] + ": " + text(ans.get("other", ""))
        # Whether a choice was the recommendation only means something when there was one.
        shown = ", ".join(labels[c] + ("" if not rec else " (%s)" % (lb["rec"] if c in rec else lb["not_rec"]))
                          for c in picked) or lb["nothing"]
        out += ["### %d. %s" % (n, md_line(item["title"])), "",
                "- %s: %s" % (lb["choice"], shown),
                "- %s: %s" % (lb["source"], lb.get(ans["source"], lb["unknown"]) if ans.get("source") in SOURCE_VALUES
                              else lb["unknown"])]  # elsewhere: a source kept only for an old file, with no label
        if "stakes" in item:
            out.append("- %s: %s" % (lb["stakes"], lb[item["stakes"]]))
        out += ["- %s: %s" % (lb[k], md_line(item[k])) for k in ("irreversible", "settled") if k in item]
        if ans.get("comment", "").strip():  # no empty line for a comment nobody wrote
            out.append("- %s: %s" % (lb["comment"], text(ans["comment"])))
        for k, mark in enumerate(ans.get("marks", []), 1):
            out.append("- " + lb["mark"] % (k, mark["image"] + 1, ", ".join("%g" % v for v in mark["box"]),
                                            text(mark["comment"])))
        for note in ans.get("lines", []):
            # The quote is the agent's file text (a stored one unchecked), so md_line.
            out.append("- " + lb["line"] % (md_line(item["attachments"][note["att"]]["src"]), note["line"],
                                            md_line(note["quote"], ""), text(note["comment"])))
            if "instead" in note:
                out.append("  - %s: %s" % (lb["instead"], text(note["instead"])))
        # Each attachment by its name only: its text stays in its file, but for a noted line's quote above.
        for att in item.get("attachments", []):
            name = md_line(att["src"])
            caption = att.get("caption", "")
            out.append("- %s: %s" % (lb["attachment"], "%s (%s)" % (md_line(caption), name) if caption.strip() else name))
        for cmd in item.get("commands", []):  # for reading, not pasting: md_text drops indentation and blank lines
            caption = cmd.get("caption", "")
            out.append("- %s%s: %s" % (lb["command"], " (%s)" % md_line(caption) if caption.strip() else "",
                                       md_text(cmd["text"])))
        out.append("")
    title = decisions["free_text"].get("title") or lb["anything"]
    out += ["## " + md_line(title), "", md_text(record["free_text"], lb["none"]), "",
            "%s: %s  " % (lb["saved"], record["saved"]), "%s: %s  " % (lb["accepted"], _accepted_text(record, lb)),
            "%s: %s" % (lb["done"], lb["yes"] if record["done"] else lb["no"]), ""]
    return "\n".join(out)


def _accepted_text(record, lb):
    if record.get("accepted"):
        return lb["yes_at"] % record["accepted_at"]
    if record.get("changed_after_accept"):
        return lb["changed"]
    return lb["no"]


def _script_json(obj, compact=False):
    # Inside <script type="application/json"> only "</" could end the block; escaping <, > and & rules it out.
    # compact: the inbox list, whose todo trees are many small nodes, which indentation would make 4 times larger.
    text = json.dumps(obj, ensure_ascii=False, **({"separators": (",", ":")} if compact else {"indent": 1}))
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e") \
        .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _page_size(text):
    """The bytes a text takes in the page's data, escaped."""
    return len(_script_json(text).encode("utf-8"))


# ---- todo.md: the agent's file, read only (AD-5), shown in the inbox as a tree the page builds with DOM methods ----
# The file is the agent's: every pattern here must stay linear on a long hostile line (no nested or adjacent
# quantifiers over the same characters), since the inbox reads it while holding its lock.
_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")  # .* never fails, so nothing backtracks; _fence checks the rest
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$")
_HR = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_QUOTE = re.compile(r"^ {0,3}> ?(.*)$")
_BULLET = re.compile(r"^( {0,3})([-*+]|[0-9]{1,9}[.)])(?:( +)(.*))?$")
_TASK = re.compile(r"^\[([ xX])\](?: |$)")
_DELIM_CELL = re.compile(r":?-+:?")
_ALERT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$")
_SPECIAL = re.compile(r"[\\`*\[<]")
_LINK = re.compile(r"\[([^\[\]\n]*)\]\(<?([^\s()<>]+)>?\)")
_AUTOLINK = re.compile(r"<([^\s<>]+)>")
# Only http(s) becomes a link: javascript:, data:, file: and relative paths stay text.
_SAFE_HREF = re.compile(r"^https?://[^\s\x00-\x1f\x7f]+$", re.I)
_PUNCT = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
# <what> may hold one level of parentheses ("approve PR (#12)"); else it ends at its first ")", as before. Linear:
# the balanced branch's two parts start with different characters and its inner run holds no parenthesis, and the
# flat branch is tried once, after it.
_WAITING = re.compile(r"^\(waiting on you: ((?:[^()\n]|\([^()\n]*\))+|[^)\n]+)\)(?= |$)")
MD_DEPTH = 6  # nested quotes and lists; past it the rest is text (each level adds nodes for the same few bytes)
MAX_COLUMNS = 64  # a table's columns


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _leading_tabs(line):
    """Tabs in the indentation count as 4 spaces; the rest of the line is kept as it is."""
    body = line.lstrip(" \t")
    return line[:len(line) - len(body)].expandtabs(4) + body


def _fence(line):
    """(indent, fence, language) for a line that opens a code block, or None. A backtick fence's info may hold no
    backtick."""
    m = _FENCE.match(line)
    if not m or (m.group(2)[0] == "`" and "`" in m.group(3)):
        return None
    words = m.group(3).split()
    return len(m.group(1)), m.group(2), words[0] if words else ""


def _closes(fence):
    return re.compile(r"^ {0,3}%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)))


def _run_of(text, i):
    """How many backticks start at i."""
    j = i
    while j < len(text) and text[j] == "`":
        j += 1
    return j - i


def _inline(text, depth=0):
    """Inline Markdown as nodes: text, code, b (bold) and link (http and https only). Anything else, HTML
    included, stays text."""
    out, buf, i, n, runs = [], [], 0, len(text), None

    def flush():
        if "".join(buf):
            out.append({"t": "text", "v": "".join(buf)})
        del buf[:]
    while i < n:
        m = _SPECIAL.search(text, i)
        if not m:
            buf.append(text[i:])
            break
        buf.append(text[i:m.start()])
        i = m.start()
        c = text[i]
        if c == "\\" and i + 1 < n and text[i + 1] in _PUNCT:
            buf.append(text[i + 1])
            i += 2
            continue
        if c == "`":
            if runs is None:  # every backtick run, by length, found once: a scan per run would be quadratic
                runs = {}
                for r in re.finditer(r"`+", text):
                    runs.setdefault(r.end() - r.start(), []).append(r.start())
            run = _run_of(text, i)
            later = runs.get(run, [])
            k = bisect.bisect_right(later, i)
            end = later[k] if k < len(later) else -1  # the closing run is exactly as long as the opening one
            if end >= 0:
                code = text[i + run:end].replace("\n", " ")
                if len(code) > 1 and code[0] == code[-1] == " " and code.strip():
                    code = code[1:-1]
                flush()
                out.append({"t": "code", "v": code})
                i = end + run
                continue
            buf.append("`" * run)
            i += run
            continue
        if c == "*" and text.startswith("**", i) and depth < 4:
            end = text.find("**", i + 2)
            if end > i + 2:
                flush()
                out.append({"t": "b", "c": _inline(text[i + 2:end], depth + 1)})
                i = end + 2
                continue
        if c == "[" and depth < 4:
            m = _LINK.match(text, i)
            if m and _SAFE_HREF.match(m.group(2)):
                flush()
                out.append({"t": "link", "href": m.group(2), "c": _inline(m.group(1), depth + 1)})
                i = m.end()
                continue
        if c == "<":
            m = _AUTOLINK.match(text, i)
            if m and _SAFE_HREF.match(m.group(1)):
                flush()
                out.append({"t": "link", "href": m.group(1), "c": [{"t": "text", "v": m.group(1)}]})
                i = m.end()
                continue
        buf.append(c)
        i += 1
    flush()
    return out


def _cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


class _TooLarge(Exception):
    """A tree past the room it was given, given up while it was built."""


def _blocks(lines, depth, marks, room=None):
    out, para, i, n = [], [], 0, len(lines)

    def spend(nodes, text=""):
        # room[0]: bytes left in the page's indented data, at 8 deeper. A node there takes 3 lines at least, each
        # indented 9 and more, 4 more each level down; a text half its length at least (an escape's \ goes).
        if room is not None:
            room[0] -= nodes * (40 + 12 * depth) + len(text) // 2
            if room[0] < 0:
                raise _TooLarge

    def flush():
        if para:
            text = "\n".join(para)
            spend(1, text)  # before its inline nodes are made: a paragraph can be the whole file
            out.append({"t": "p", "c": _inline(text)})
            spend(len(out[-1]["c"]))
            del para[:]
    while i < n:
        line = lines[i]
        if not line.strip():
            flush()
            i += 1
            continue
        if depth >= MD_DEPTH:
            para.append(line.strip())
            i += 1
            continue
        f = _fence(line)
        if f:
            flush()
            ind, close, lang, code = f[0], _closes(f[1]), f[2], []
            i += 1
            while i < n and not close.match(lines[i]):
                code.append(lines[i][min(ind, _indent(lines[i])):])
                i += 1
            if i == n:  # no closing fence: the block runs to the end, without the blank lines it ends with
                while code and not code[-1].strip():
                    code.pop()
            out.append({"t": "code", "lang": lang, "text": "\n".join(code)})
            spend(1, out[-1]["text"])
            i += 1
            continue
        m = _HEADING.match(line)
        if m:
            flush()
            text = (m.group(2) or "").rstrip()
            bare = text.rstrip("#")
            if bare != text and (not bare or bare[-1] in " \t"):  # a closing run of #s is not part of the heading
                text = bare.rstrip()
            spend(1, text)
            out.append({"t": "h", "level": len(m.group(1)), "c": _inline(text)})
            spend(len(out[-1]["c"]))
            i += 1
            continue
        if _HR.match(line):
            flush()
            out.append({"t": "hr"})
            spend(1)
            i += 1
            continue
        if _QUOTE.match(line):
            flush()
            inner = []
            while i < n and _QUOTE.match(lines[i]):
                inner.append(_QUOTE.match(lines[i]).group(1))
                i += 1
            alert = _ALERT.match(inner[0].strip())
            spend(1)
            if alert:
                out.append({"t": "alert", "kind": alert.group(1).lower(),
                            "c": _blocks(inner[1:], depth + 1, marks, room)})
            else:
                out.append({"t": "quote", "c": _blocks(inner, depth + 1, marks, room)})
            continue
        m = _BULLET.match(line)
        if m:
            flush()
            ordered = m.group(2)[-1] in ".)"
            items = []
            while i < n:
                m = _BULLET.match(lines[i])
                if not m or (m.group(2)[-1] in ".)") != ordered or _HR.match(lines[i]):
                    break
                spaces, first = m.group(3) or "", m.group(4) or ""
                if len(spaces) > 4:  # a code-like indent after the marker: the content starts after one space
                    first, spaces = spaces[1:] + first, " "
                col = len(m.group(1)) + len(m.group(2)) + max(1, len(spaces))
                j = i + 1
                while j < n and (not lines[j].strip() or _indent(lines[j]) >= col):
                    j += 1
                end = j
                while end > i + 1 and not lines[end - 1].strip():
                    end -= 1
                check, task = None, _TASK.match(first)
                if task:
                    check, first = task.group(1) != " ", first[task.end():]
                spend(1 + (not items))  # the item, and the list with its first
                item ={"check": check, "c": _blocks([first] + [x[col:] for x in lines[i + 1:end]], depth + 1, marks,
                                                     room)}
                if marks and check is False and _marker(first):
                    item["wait"] = True  # an open todo step marked waiting on the user: the page marks it
                items.append(item)
                i = j
            out.append({"t": "list", "ordered": ordered, "items": items})
            continue
        if ("|" in line and i + 1 < n and "|" in lines[i + 1] and _indent(lines[i + 1]) < 4
                and all(_DELIM_CELL.fullmatch(c) for c in _cells(lines[i + 1]))):
            flush()
            head = _cells(line)[:MAX_COLUMNS]
            i += 2
            rows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                cells = _cells(lines[i])[:len(head)]  # not padded: a short row just ends early on the page
                spend(1, lines[i])
                rows.append([_inline(c) for c in cells])
                spend(sum(len(c) for c in rows[-1]))
                i += 1
            out.append({"t": "table", "head": [_inline(c) for c in head], "rows": rows})
            spend(1 + len(head), line)
            continue
        para.append(line.strip())
        i += 1
    flush()
    return out


def markdown_blocks(text, marks=True, room=None):
    """Markdown as a tree of plain data the page turns into elements with textContent: paragraphs, headings (with
    their level), fenced code (its text exactly the lines between the fences, without a final newline, so a pasted
    command does not run by itself), lists with checkboxes, quotes, GitHub alerts, tables, rules. HTML is never
    parsed: it stays text. marks: a todo file's tree, whose open steps marked waiting on the user get 'wait'.
    room: an attachment's [bytes left in the page], charged a lower bound of each node as it is made; past them the
    build stops and the tree is None."""
    lines = [_leading_tabs(x) for x in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if lines and lines[-1] == "":
        lines.pop()
    try:
        return _blocks(lines, 0, marks, room)
    except _TooLarge:
        return None


DESC = -1  # a description's place among its item's attachments in _md_trees


def _md_trees(items, left, room=MAX_MD_TREES):
    """The tree of each description_md and .md attachment of one round that the budgets leave room for, as {(item,
    attachment, or DESC): (tree, bytes as sent)}, the descriptions first. left: [bytes of text, bytes of trees] the
    page build may still parse and make, shared by its rounds: the text is charged before its parse, the tree as it is made, both whether it is kept or not, so a
    build's time and memory follow them. room: what else the round's trees may add (the past-decisions page's text
    budget). Bytes of trees are as the page's indented data holds them, a tree's lines 8 deeper, a description's 6 (under view >
    rounds or entries > decisions > items > attachments)."""
    trees = {}
    texts = [(i, DESC, item["description_md"], 6) for i, item in enumerate(items) if "description_md" in item]
    texts += [(i, k, att["text"], 8) for i, item in enumerate(items) for k, att in enumerate(item.get("attachments", []))
              if "text" in att and att["src"].lower().endswith(".md")]
    for i, k, text, level in texts:
        size, cap = len(text.encode("utf-8")), min(left[1], room)
        if size > left[0] or cap <= 0:
            continue
        left[0] -= size
        made = [cap]
        tree = markdown_blocks(text, marks=False, room=made)
        left[1] -= min(cap - made[0], left[1])  # what it made, kept or not
        if tree is None:  # past the room while it was built
            continue
        # Its size indented, without that encoding, which json does in Python (2.3 s for a round measured on
        # 3.9): the compact one in C, then what the indentation adds, given up past the room left.
        sent = len(_script_json(tree, compact=True).encode("utf-8"))
        extra = _indent_bytes(tree, level, cap - sent)
        if extra is not None:
            left[1] -= sent + extra - (cap - made[0])  # the rest of its size
            room -= sent + extra
            trees[i, k] = (tree, sent + extra)
        tree = None  # a tree let go is freed before the next parse: Python's collector would walk it there
    return trees


def _indent_bytes(obj, level, limit):
    """The bytes indent=1 adds to obj's compact JSON with obj at that nesting level, or None past limit: a space
    after each key's colon, a line break and indent before each member, and before each closing bracket."""
    extra, stack = 0, [(obj, level)]
    while extra <= limit and stack:
        o, at = stack.pop()
        members = o.values() if isinstance(o, dict) else o if isinstance(o, list) else ()
        if members:
            extra += (len(o) if isinstance(o, dict) else 0) + len(members) * (at + 2) + at + 1
            stack.extend((x, at + 1) for x in members)
    return extra if extra <= limit else None


def _with_trees(items, trees):
    """The items with each tree in its attachment's copy, as 'blocks', or for a description_md as
    'description_blocks' of the item's."""
    out = [dict(item) for item in items]
    for (i, k), (tree, _) in trees.items():
        if k == DESC:
            out[i]["description_blocks"] = tree
        else:
            out[i]["attachments"] = [dict(att, blocks=tree) if n == k else att
                                     for n, att in enumerate(out[i]["attachments"])]
    return out


def _marker(first):
    """The (waiting on you: ...) marker at the start of an item's first line, or None."""
    m = _WAITING.match(first)
    return m if m and m.group(1).strip() else None


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "signoff"
    sys_version = ""
    timeout = 60  # a connection that sends nothing is dropped

    def log_message(self, *args):
        pass  # stderr carries only the URL and errors

    def send_error(self, code, message=None, explain=None):
        # http.server's own errors (unknown method, bad request line) get the same headers and no HTML.
        self.close_connection = True
        self._send(code, ("%d %s\n" % (code, message or self.responses.get(code, ("",))[0])).encode("utf-8", "replace"))

    def _refuse(self, code, text):
        """Answer a refused POST, then read and drop up to 1 MiB of the unread body, so the client gets the
        answer instead of a connection reset."""
        self._send(code, text)
        try:
            self.connection.settimeout(0.2)
            left = 1 << 20
            while left > 0:
                chunk = self.rfile.read1(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _host(self):
        """The request's Host when it is exactly one of this server's names, sent once (two Host headers are
        refused, whichever comes first), else None."""
        given = self.headers.get_all("Host") or []
        return given[0] if len(given) == 1 and given[0] in self.server.hosts else None

    def _route(self):
        """Host and token checks for every request. Returns the path after /<token>/, or None after an error."""
        srv = self.server
        if self._host() is None:
            self._send(403, ("wrong host: Signoff answers only to %s or %s; over SSH, forward the same port number\n"
                             % srv.hosts).encode("utf-8"))
            return None
        path, mark, query = self.path.partition("?")
        if not path.startswith("/") or "#" in self.path or (mark and query not in THEME_QUERIES):
            self._send(404, b"not found\n")
            return None
        self.query = query if mark else None  # only a board takes one: ?theme=light or ?theme=dark
        token, slash, rest = path[1:].partition("/")
        given = token.encode("utf-8", "surrogateescape")
        self.board_request = srv.board_for(given) if slash else None
        if self.board_request:
            return rest  # not activity: a board could reload itself to keep the server alive
        if not slash or not srv.page_for(given):
            self._send(404, b"not found\n")
            return None
        srv.touch()  # only requests that carry the token keep the server alive
        return rest

    def _start(self):
        """The single-use start link: the first visit is sent on to the page, any later one is refused and stops
        the run, since Signoff cannot tell whose visit was first."""
        srv = self.server
        given = self.path[3:]
        token = given[:-1] if given.endswith("/") else ""
        if srv.inbox:
            used = srv.use_start(token.encode("utf-8", "surrogateescape")) if token and "/" not in token else None
            if used is None:
                return self._send(404, b"not found\n")
            if used:
                return self._send(303, b"", headers=[("Location", "/" + used)])
            # Only this pair dies: the inbox and every other open tab go on.
            return self._send(410, b"This start link was already used or has expired, so the page it opened is "
                                   b"closed. For a new link, ask your agent to open the Signoff inbox again.\n")
        if not token or "/" in token or not secrets.compare_digest(token.encode("utf-8", "surrogateescape"),
                                                                    srv.start_token.encode()):
            return self._send(404, b"not found\n")
        with srv.lock:
            used, srv.start_used = srv.start_used, True
            if used:
                srv.start_reused = True  # from now on nothing is stored
            else:
                srv.start_used_at = time.monotonic()
        if not used:
            srv.touch()
            return self._send(303, b"", headers=[("Location", "/%s/" % srv.token)])
        try:
            self._send(410, b"This start link was already used, so Signoff has stopped to be safe. Your saved answers "
                            b"are kept: ask your agent to open Signoff again for a new link.\n")
        finally:  # a reply the browser did not take must still stop the run
            srv.finish(now=True)

    def do_GET(self):
        if self._host() and self.path.startswith("/b/"):
            return self._start()
        rest = self._route()
        if rest is None:
            return
        srv = self.server
        if self.board_request:
            board = BOARD_ROUTE.fullmatch(rest)
            html = self.board_request.board(int(board.group(1)), int(board.group(2))) if board else None
            if html is None:
                return self._send(404, b"not found\n")
            return self._send(200, html, "text/html; charset=utf-8", [("Content-Security-Policy", BOARD_CSP)])
        if self.query is not None:  # only a board takes one; checked first, so no page is built for it
            return self._send(404, b"not found\n")
        target, rest = srv.rounds_at(rest)
        if target is None:
            return self._send(404, b"not found\n")
        if rest == "":
            nonce = secrets.token_urlsafe(18)
            view = target.view()
            # Every page opens in the kept theme; only the inbox can keep a new one (POST prefs), and not from its
            # past-decisions page, where no POST answers.
            view["prefs"] = dict(read_prefs(srv.home if srv.inbox else inbox_home()),
                                 keep=srv.inbox and view["mode"] != "history")
            name = view.get("project") if view.get("mode") == "rounds" else view.get("root")
            if name and view.get("mode") in ("rounds", "history"):  # the header's monogram, as the inbox shows it
                who = _who(None, name)
                view["mono"] = {"mono": who["mono"], "color": who["color"]}
            data = _script_json(view, compact=target is srv and srv.inbox)
            body = srv.page.replace("__NONCE__", nonce).replace("__DATA__", data).encode("utf-8")
            csp = ("default-src 'none'; script-src 'nonce-%s'; style-src 'nonce-%s'; img-src 'self'; "
                   "connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
                   % (nonce, nonce))
            return self._send(200, body, "text/html; charset=utf-8", [("Content-Security-Policy", csp)])
        if rest == "state" and target is srv and srv.inbox:  # the list page's count, as in state.json
            if srv.state is None:
                return self._send(503, b"not counted yet\n")
            return self._send(200, json.dumps(srv.state).encode("utf-8"), "application/json")
        m = IMG_ROUTE.fullmatch(rest)
        found = target.picture(int(m.group(1))) if m else None
        if found:
            return self._send(200, found[1], found[0])
        self._send(404, b"not found\n")

    def do_POST(self):
        rest = self._route()
        if rest is None:
            return
        srv = self.server
        if self.board_request:
            return self._refuse(404, b"not found\n")
        if srv.read_only or srv.inbox and HISTORY_ROUTE.fullmatch(rest):  # past decisions, here or in the inbox
            return self._refuse(405, b"read only\n")
        target, rest = srv.rounds_at(rest)
        m = SAVE_ROUTE.fullmatch(rest) if target is not None else None
        # The list page: a message on a todo item or Later on one; the theme kept; a round parked or put back.
        message = srv.inbox and target is srv and rest in ("request", "prefs", "park")
        if self.query is not None or not (m or message) or (m and int(m.group(1)) >= len(target.rounds)):
            return self._refuse(404, b"not found\n")
        index = int(m.group(1)) if m else None
        limit = target.rounds[index].max_body if m else {"prefs": MAX_PREFS_BODY, "park": MAX_PARK_BODY}.get(
            rest, MAX_REQUEST_BODY)
        # The page's own origin is the name it was loaded by, which _route took as one of this server's.
        if self.headers.get("Origin") != "http://" + self._host():
            return self._refuse(403, b"wrong origin\n")
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site != "same-origin":
            return self._refuse(403, b"not same-origin\n")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._refuse(415, b"JSON only\n")
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not (length.isascii() and length.isdigit()):
            return self._refuse(411, b"length required\n")
        if len(length) > 9 or int(length) > limit:  # 9 digits: int() stays cheap and in range
            return self._refuse(413, b"too large\n")
        if message:
            add = {"request": srv.add_request, "prefs": srv.add_prefs, "park": srv.park}[rest]
            code, reply = add(self.rfile.read(int(length)))
            return self._send(code, reply, "application/json" if code == 200 else "text/plain; charset=utf-8")
        round_ = target.rounds[index]
        try:
            body = json_loads(self.rfile.read(int(length)).decode("utf-8"))
            # rev: how many saves of this round the page has seen. The page always sends it; absent, nothing is checked.
            rev = body.pop("rev", None) if isinstance(body, dict) else None
            if rev is not None and (not isinstance(rev, int) or isinstance(rev, bool) or rev < 0):
                raise ValueError("'rev' must be a count of saves")
            state = check_answers(body, round_.decisions, previous=round_.saved)
        except (ValueError, RecursionError) as e:  # bad JSON, bad UTF-8, too deep, bad answers
            return self._send(400, ("bad answers: %s\n" % str(e)[:200]).encode("utf-8", "replace"))
        try:
            result = target.store(index, state, rev)
        except OSError as e:
            return self._send(500, ("could not write the answers file (%s); is it open in another program?\n"
                                    % (e.strerror or e)).encode("utf-8", "replace"))
        if isinstance(result, tuple):
            return self._send(result[0], (result[1] + "\n").encode("utf-8", "replace"))
        try:
            self._send(200, json.dumps({"ok": True, "rev": result}).encode("utf-8"), "application/json")
        finally:  # the Done is stored: a reply the browser did not take must not keep the run waiting for ever
            if state["done"] and target.finished.is_set():
                target.finish()


class Round:
    """One decisions file, its answers file beside it, and whether it is still open."""

    def __init__(self, path):
        # The answers, their Markdown copy and the lock go beside the resolved file, and runs/ names its folder: a
        # link out of the folder would put them, and the round's project, elsewhere. The history page has this rule.
        # Resolved once: a link swapped in after the check moves no write (answers, Markdown copy, lock, .gitignore,
        # runs/) out of the folder, though reading the round then follows it.
        try:
            self.path, folder = Path(path).resolve(), Path(path).parent.resolve()
        except RuntimeError:  # a link loop, on Python before 3.13 (later ones fail the read below)
            raise DecisionsError("%s: a link loop" % Path(path).name)
        if self.path.parent != folder:
            raise DecisionsError("%s: a link to a file in another folder; put the round file itself in this folder"
                                 % Path(path).name)
        try:
            self._load()
        except DecisionsError as e:
            msg = str(e)
            raise DecisionsError(msg if msg.startswith(str(self.path)) else "%s: %s" % (self.path.name, msg))

    def _load(self):
        self.answers_path = answers_path_for(self.path)
        self.markdown_path = self.answers_path.with_name(self.answers_path.stem + ".md")
        self.saved = self.saved_at = None
        self.meta = {}  # accepted, accepted_at, changed_after_accept as last written
        self.rev = 0  # saves stored in this run; a page that saw fewer is out of date
        self.disk = None  # SHA-256 of the answers file as this run last read or wrote it
        self.bad = None  # the last outside content (or read error) reported as not taken in, so it is said once
        stored = None
        if self.answers_path.exists():
            try:
                raw = read_regular(self.answers_path, MAX_ROUND_BODY)
                self.disk = hashlib.sha256(raw).digest()
                stored = json_loads(raw.decode("utf-8"))
            except (OSError, ValueError, RecursionError) as e:
                raise DecisionsError("%s: cannot resume from this answers file (%s); move it away to start fresh"
                                     % (self.answers_path, e))
        # A round done is never written again: a picture, board or attachment of it gone since shows as not found.
        done = isinstance(stored, dict) and stored.get("done") is True
        self.decisions, self.images = load_decisions(self.path, lenient=done)
        self.sha256 = hashlib.sha256(read_regular(self.path, MAX_DECISIONS)).hexdigest()
        # When the round was asked: its file's time, which no re-run moves (Signoff never writes a round file).
        at = (_mtime(self.path) or 0) / 1e9
        self.opened = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)) if 0 < at <= time.time() else None
        if self.disk is not None:  # the file was read: whatever it holds, null too, goes through the check
            try:
                self.saved = check_answers(stored, self.decisions, stored=True)
                self.saved_at = stored["saved"]
                self.meta = {k: stored[k] for k in ("accepted", "accepted_at", "changed_after_accept") if k in stored}
            except (OSError, ValueError, RecursionError) as e:
                raise DecisionsError("%s: cannot resume from this answers file (%s); move it away to start fresh"
                                     % (self.answers_path, e))
            link = stored.get("decisions")
            if self.saved["done"] and link and link != {"file": self.path.name, "sha256": self.sha256}:
                raise DecisionsError("%s changed after it was answered with Done (the answers in %s belong to an "
                                     "earlier version); restore it, or ask again in a new round"
                                     % (self.path.name, self.answers_path.name))
        # Done is final: a round answered with Done is shown read only and never written again.
        self.readonly = self.finished = bool(self.saved and self.saved["done"])
        items = self.decisions["items"]
        texts = 1 + sum(it["comment"] for it in items) + sum(it["other"] for it in items) \
            + MAX_MARKS * sum(it["marks"] for it in items)
        notes = MAX_LINE_NOTES * (MAX_TEXT + MAX_QUOTE + MAX_INSTEAD) * sum(bool(it.get("lines")) for it in items)
        # Room for every text field full: up to 6 bytes a character once JSON-escaped, plus the rest of the body.
        self.max_body = min(MAX_ROUND_BODY, max(MAX_BODY, (texts * MAX_TEXT + notes) * 6 + 64 * 1024))


def _not_taken_in(r, key, why):
    if r.bad != key:
        r.bad = key
        print("signoff: %s is not taken in: %s" % (r.answers_path, why), file=sys.stderr, flush=True)


def _reread(r):
    """Take in an answers file that another run, an editor or another program wrote since this run last read or
    wrote it, so a reloaded page shows it and saving can go on. A file that says done closes the round here too."""
    if r.finished:
        return
    try:
        # This runs every second under the lock: a FIFO or a huge file at this path must not stall the saves.
        raw = read_image(r.answers_path, MAX_ROUND_BODY)
    except FileNotFoundError:
        return
    except (OSError, DecisionsError) as e:
        return _not_taken_in(r, str(e), "cannot read it (%s); trying again" % (getattr(e, "strerror", None) or e))
    digest = hashlib.sha256(raw).digest()
    if digest in (r.disk, r.bad):  # unchanged, or already found invalid: not parsed again
        return
    try:
        stored = json_loads(raw.decode("utf-8"))
        saved = check_answers(stored, r.decisions, stored=True)
        link = stored.get("decisions")
        if saved["done"] and link and link != {"file": r.path.name, "sha256": r.sha256}:
            raise ValueError("done for another version of %s" % r.path.name)
    except (ValueError, RecursionError) as e:
        # Saves keep being refused rather than writing over it.
        return _not_taken_in(r, digest, "%s; saves to this round are refused until it is valid" % str(e)[:200])
    r.saved, r.saved_at, r.disk, r.bad = saved, stored["saved"], digest, None
    r.meta = {k: stored[k] for k in ("accepted", "accepted_at", "changed_after_accept") if k in stored}
    r.rev += 1  # every page of this run that saw the old state is out of date now
    r.finished = saved["done"]


def round_files(folder):
    found = []
    for p in Path(folder).iterdir():
        m = ROUND_FILE.fullmatch(p.name)
        if m:
            found.append((int(m.group(1)), p.name, p))
    if not found:
        raise DecisionsError("%s: no round files; name them round-01.json, round-02.json and so on" % folder)
    return [p for _, _, p in sorted(found)]


def load_rounds(target):
    """The rounds of a decisions file or a folder of round-NN.json files; DecisionsError when none is open."""
    target = Path(target)
    paths = round_files(target) if target.is_dir() else [target]
    rounds = [Round(p) for p in paths]
    if all(r.readonly for r in rounds):
        raise DecisionsError("nothing to answer: %s already done (Done is final). Put new questions in a new "
                             "round-NN.json or decisions file" % ", ".join(str(r.answers_path) for r in rounds))
    folder = rounds[0].path.parent
    # Before any port, lock or runs/ entry: every save would fail. Best effort: on Windows a folder always passes.
    if not os.access(str(folder), os.W_OK | os.X_OK):
        raise DecisionsError("cannot write in %s: the answers go there; make it writable, or put the rounds in a "
                             "folder you can write in" % folder)
    return rounds


def lock_rounds(rounds):
    """Take the lock of each open round, so this run is its one writer. Returns the descriptors that hold them;
    DecisionsError, holding none, when another run or the inbox holds one."""
    held = []
    for r in rounds:
        if r.readonly:
            continue
        # round-01.json.lock: the full name, so a yarn.json never meets yarn.lock, and *.json.lock ignores only these.
        path = r.path.with_name(r.path.name + ".lock")
        try:
            fd = try_lock(path)
        except NoLocks as e:
            # Some file systems cannot lock (network mounts): the round is then as it was before locks, best effort.
            print("signoff: cannot lock %s (%s); going on without the lock" % (path, e.strerror or e),
                  file=sys.stderr, flush=True)
            continue
        except OSError as e:  # a link, FIFO, socket or folder there: never a run without the lock
            for f in held:
                unlock(f)
            raise DecisionsError("cannot lock %s (%s); move it away and run the same command again"
                                 % (path, e.strerror or e))
        if fd is None:
            for f in held:
                unlock(f)
            raise DecisionsError("%s is open in another Signoff run or in the inbox; answer it there, or stop that "
                                 "run first" % r.path.name)
        held.append(fd)
    return held


# The page's source: page.html holds the markup, the theme part and a line __PART:<name>__ for each of these, once
# and in this order; each line is replaced by that file's text. Fixed here, never taken from a request or a folder.
PAGE_PARTS = ("page.css", "page-common.js", "page-inbox.js", "page-items.js", "page-rounds.js")


def page_source():
    """The page as served, before __NONCE__ and __DATA__. OSError when it cannot be put together: a server then
    says it cannot start, as for any file it cannot read."""
    page = (HERE / "page.html").read_text(encoding="utf-8")
    marks = ["__PART:%s__\n" % name for name in PAGE_PARTS]
    # Each line holding a placeholder, whole: checked on the template, before any part is in.
    if re.findall(r"[^\n]*__PART:[^\n]*\n?", page) != marks:
        raise OSError("page.html must hold the lines %s, once each and in this order"
                      % " ".join(m.strip() for m in marks))
    for name, mark in zip(PAGE_PARTS, marks):
        text = (HERE / name).read_text(encoding="utf-8")
        for spot in ("__PART:", "__NONCE__", "__DATA__"):  # the nonce and the agent's data go only where page.html says
            if spot in text:
                raise OSError("%s holds %s, which only page.html may" % (name, spot))
        page = page.replace(mark, text)
    return page


class _Server(http.server.ThreadingHTTPServer):
    """What every Signoff server shares: loopback, the tokens, the start link, the idle clock."""
    daemon_threads = True
    read_only = False
    inbox = False
    # On Windows SO_REUSEADDR lets a second socket bind a port that is in use, so a fixed port could be shared.
    # Elsewhere it lets a run take a fixed port that the run before left in TIME_WAIT, and on macOS also bind
    # 127.0.0.1 beside another program's 0.0.0.0 listener: port_in_use() looks for that first (best effort).
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False  # SO_REUSEPORT would share the port anywhere; pinned against a new stdlib default

    def server_bind(self):
        # http.server would look up 127.0.0.1's name here, which nothing uses; on a macOS CI machine that lookup
        # took 35 s in every new process.
        if sys.platform == "win32":  # I22: no other socket, another user's included, binds the port beside this one
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        # The default prints a traceback on the agent's stderr for every connection the browser dropped.
        print("signoff: a request failed (%s)" % sys.exc_info()[0].__name__, file=sys.stderr, flush=True)

    def _listen(self, port=0):
        """Bind 127.0.0.1 on port (0: a random one, the default)."""
        self.page = getattr(self, "page", None) or page_source()  # the inbox puts it together before its lock
        self.token = secrets.token_urlsafe(32)
        self.board_token = getattr(self, "board_token", None) or secrets.token_urlsafe(32)
        self.start_token = secrets.token_urlsafe(32)
        self.start_used = self.start_reused = False
        self.start_used_at = None
        self.lock = threading.Lock()
        self.finished = threading.Event()
        self.last_activity = time.monotonic()
        if port and port_in_use(port):
            raise taken_port(port)
        try:
            http.server.ThreadingHTTPServer.__init__(self, ("127.0.0.1", port), Handler)
        except OSError as e:
            if not port:
                raise
            raise OSError(e.errno, "port %d: %s" % (port, e.strerror or e)) from None  # say which port is taken
        port = self.server_address[1]
        self.host = "127.0.0.1:%d" % port  # the name every link Signoff hands out uses
        # A forwarded port or a devcontainer's Ports tab may name the machine localhost: the same machine and port.
        self.hosts = (self.host, "localhost:%d" % port)
        self.url = "http://%s/%s/" % (self.host, self.token)
        self.start_url = "http://%s/b/%s/" % (self.host, self.start_token)

    def touch(self):
        self.last_activity = time.monotonic()

    def page_for(self, given):
        """Whether a path's first part is this page's token."""
        return secrets.compare_digest(given, self.token.encode())

    def board_for(self, given):
        """What serves the boards under this token, or None."""
        return self if secrets.compare_digest(given, self.board_token.encode()) else None

    def rounds_at(self, rest):
        """The rounds a path under the page token is about, and the rest of the path."""
        return self, rest

    def finish(self, now=False):
        # shutdown() waits for serve_forever(), so it must run on another thread than the request.
        wait = 0.0
        if not now and self.start_used_at is not None:
            wait = max(0.0, self.start_used_at + DONE_GRACE - time.monotonic())
        timer = threading.Timer(wait, self.shutdown)
        timer.daemon = True
        timer.start()


def _media_view(items, media, picture, board):
    """The items as the page gets them: each picture or board path swapped for a route by number, or for a note
    when it is missing. picture(path) and board(path) return the route, or a reason it is not shown."""
    shown_items, k = [], 0
    for item in items:
        shown = dict(item, images=[])
        for img in item.get("images", []):
            path = media[k]
            k += 1
            entry = {key: img[key] for key in ("caption", "alt", "boxes") if key in img}
            route = "not found" if path is None else (board(path) if "html" in img else picture(path))
            if route.startswith(("img/", "/")):
                entry["board" if "html" in img else "src"] = route
            else:
                entry["missing"] = route
            shown["images"].append(entry)
        shown_items.append(shown)
    return shown_items


class _Rounds:
    """Rounds shown on one page and saved from it: a run's own server, and in the inbox the rounds of each run."""
    writable = True  # in the inbox: False while another run holds a round's lock, so the rounds are only shown

    def _read_media(self, rounds):
        self.rounds = rounds
        self.md_trees = None  # each round's .md trees, built at the page's first request (view)
        self.folder = self.rounds[0].path.parent
        self.project = project_name(self.folder)
        # Pictures and boards are read once, here, and served from memory.
        self.image_data, self.board_data = [], []
        held = {}  # resolved path -> its bytes: a file listed many times is read and held once
        for r in self.rounds:
            boards = []
            for k, path in enumerate(r.images):
                if path is None:  # gone from a done round: the page says not found
                    continue
                board = path.suffix.lower() in BOARD_TYPES
                if path not in held:
                    try:
                        held[path] = read_board(path) if board else read_image(path)
                    except (DecisionsError, OSError):
                        if not r.readonly:
                            raise
                        r.images[k] = None  # a done round's file that cannot be read now: not found, as gone
                        continue
                if board:
                    boards.append(held[path])
                else:
                    self.image_data.append((IMAGE_TYPES[path.suffix.lower()], held[path]))
            self.board_data.append(boards)

    def picture(self, n):
        return self.image_data[n] if n < len(self.image_data) else None

    def board(self, r, k):
        return self.board_data[r][k] if r < len(self.board_data) and k < len(self.board_data[r]) else None

    def editable_answers(self):
        return [r.answers_path for r in self.rounds if not r.readonly]

    def closing(self):
        pass  # the last open round is being done, under self.lock: the inbox hands an orphan answer over here

    def check_disk(self):
        """Take in answers files written from outside this run; end the run when that leaves no round open."""
        with self.lock:  # with store(), so a file it is writing is never mistaken for an outside one
            for r in self.rounds:
                _reread(r)
            if all(r.finished for r in self.rounds) and not self.finished.is_set():
                try:
                    self.closing()
                except OSError as e:  # the done file is final already: say so, and go on
                    print("signoff inbox: cannot hand over the answers of %s (%s)" % (self.folder.name,
                                                                                     e.strerror or e),
                          file=sys.stderr, flush=True)
                self.finished.set()  # another program finished the last open round: nothing is left to answer here
                self.finish()

    def view(self):
        """What the page gets: each round's decisions with picture and board paths swapped for routes by number
        (one picture index across all rounds), its saved answers, and whether it is read only."""
        rounds, count = [], [0]

        def picture(path):
            count[0] += 1
            return "img/%d" % (count[0] - 1)

        self.check_disk()
        if self.md_trees is None:  # on this request's thread, not in the inbox's look; two at once just build twice
            left = [MAX_MD_INPUT, MAX_MD_TREES]  # for all the rounds of the page
            self.md_trees = [_md_trees(r.decisions["items"], left) for r in self.rounds]
        with self.lock:
            for ri, r in enumerate(self.rounds):
                boards = iter(range(len(self.board_data[ri])))
                items = _media_view(_with_trees(r.decisions["items"], self.md_trees[ri]), r.images, picture,
                                    lambda path, ri=ri, boards=boards: "/%s/%d/%d" % (self.board_token, ri,
                                                                                      next(boards)))
                # A round closed by Done in this run is read only too, even when the run goes on.
                closed = r.readonly or r.finished or not self.writable
                rounds.append({"decisions": dict(r.decisions, items=items), "answers": r.saved, "saved": r.saved_at,
                               "readonly": closed, "accepted": bool(r.meta.get("accepted")) or closed,
                               "changed": bool(r.meta.get("changed_after_accept")), "rev": r.rev,
                               "opened": r.opened})
        return {"mode": "rounds", "project": self.project, "rounds": rounds}

    def store(self, index, state, rev=None):
        """Write one round's answers. Returns the round's new save count, or (status, message) when the save is
        refused. rev, when given, is the save count the page last saw: an older one means another tab saved since."""
        r = self.rounds[index]
        now = utc_now()
        record = {"version": 1, "done": state["done"], "saved": now,
                  "decisions": {"file": r.path.name, "sha256": r.sha256},
                  "answers": state["answers"], "free_text": state["free_text"]}
        with self.lock:
            if r.finished or self.start_reused:
                return 409, "already done"  # Done is final: a late save from another tab must not undo it
            if not self.writable:
                return 409, "open in another Signoff run; answer it there"
            stale = "changed in another tab or window since this page last saved; reload the page"
            if rev is not None and rev != r.rev:
                return 409, stale
            # Another run on the same folder may have written the file since: never write over what it wrote.
            try:
                on_disk = hashlib.sha256(read_regular(r.answers_path, MAX_ROUND_BODY)).digest()
            except FileNotFoundError:
                on_disk = None  # nothing there to overwrite
            if on_disk is not None and on_disk != r.disk:
                return 409, stale
            if state["done"]:
                # The page gates Done on every round being accepted; the server holds to that too. Done accepts its
                # own round, which keeps a single round to one click.
                missing = [x for x in self.rounds if x is not r and not x.finished and not x.meta.get("accepted")]
                if missing:
                    return 409, "not accepted yet: %s; accept every round before Done" % ", ".join(
                        x.decisions.get("tab") or x.decisions["title"] for x in missing)
            if state["accepted"] or state["done"]:
                # Accepting again without a change keeps the first time; a change in between started over.
                at = (r.meta.get("accepted_at") if r.meta.get("accepted") else None) or now
                meta = {"accepted": True, "accepted_at": at, "changed_after_accept": False}
            else:
                meta = {"accepted": False,
                        "changed_after_accept": bool(r.meta.get("accepted") or r.meta.get("changed_after_accept"))}
            record.update(meta)
            # The JSON file is the record agents trust, so it goes last: if the Markdown copy fails, nothing is final.
            write_atomic(r.markdown_path, answers_markdown(r.decisions, record))
            if state["done"] and all(x.finished for x in self.rounds if x is not r):
                self.closing()  # before the JSON: once that says done, the round is final and no longer orphan
            data = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            write_atomic(r.answers_path, data)
            r.disk = hashlib.sha256(data).digest()  # the bytes written, not a read-back
            r.saved, r.saved_at, r.meta = state, record["saved"], meta
            r.rev += 1
            if state["done"]:
                r.finished = True
                if all(x.finished for x in self.rounds):
                    self.finished.set()
            return r.rev


class SignoffServer(_Rounds, _Server):
    def __init__(self, target, port=0):
        self._read_media(load_rounds(target))
        self._listen(port)
TOUCH_EVERY = 3600  # seconds between a waiter's touches of its runs/ entry
HISTORY_ROUTE = re.compile(r"^history/([0-9a-f]{16})/(.*)$", re.S)
MAX_PARK_BODY = 256  # {"run", "round", "park"} as the page sends it
MAX_REQUEST_BODY = 32 * 1024  # a message on a todo item, as the page sends it


def _who(project, name):
    """How a project shows on a row: its id, its name, two letters, and a colour that only adds to them."""
    letters = [c for c in name if c.isalnum()]
    return {"project": project, "name": name, "mono": "".join(letters[:2]).upper() or "?",
            "color": int(hashlib.sha256(name.encode("utf-8", "surrogateescape")).hexdigest()[:4], 16) % 6}


def ssh_without_browser():
    """In an SSH session a browser would open on the remote machine, away from the user: as with --no-open. A set
    BROWSER wins: VS Code's Remote-SSH terminal sets it to a helper that opens the link on the user's computer."""
    return bool((os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")) and not os.environ.get("BROWSER"))


def _open_browser(url):
    """webbrowser.open with each of fds 1 and 2 that is not a terminal on /dev/null for the call. A browser it starts
    (xdg-open or gio on Linux) inherits them: on a pipe it would hold the caller's pipe open (the mod waits for its
    end) or write on a run's stdout, which holds answers paths only. A terminal stays, for a console browser. The swap is
    for the whole process: a line another thread writes to stderr during the call is lost."""
    import webbrowser  # here, not at the top: the hooks run in every session and never get here

    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.flush()
    saved, null = [], os.open(os.devnull, os.O_WRONLY)
    try:
        for fd in (1, 2):
            if not os.isatty(fd):
                try:
                    saved.append((fd, os.dup(fd)))  # not inheritable: the browser never gets the copy
                except OSError:  # closed: nothing to inherit
                    continue
                os.dup2(null, fd)
        return webbrowser.open(url)
    finally:
        for fd, copy in saved:
            os.dup2(copy, fd)
            os.close(copy)
        os.close(null)


def make_server(target, port=0):
    """A server for one decisions file, or for a folder of round-NN.json files, on 127.0.0.1 (port 0: a random
    one)."""
    return SignoffServer(target, port)


def _serve(server, args, what):
    """Run until the page is done, the idle timeout passes or Ctrl+C. Returns 'done', 'timeout', 'reused' or
    'stopped'."""
    def watch():
        limit = args.timeout * 60
        while not server.finished.wait(min(1.0, limit / 4 or 1.0)):
            if time.monotonic() - server.last_activity > limit:
                server.shutdown()
                return

    if args.timeout:
        threading.Thread(target=watch, daemon=True).start()
    print("signoff: open %s  (the link works once; Ctrl+C stops it; %s)" % (server.start_url, what),
          file=sys.stderr, flush=True)
    # The line below is the agent's cue to hand the user the link: over SSH too, though no browser is tried there.
    if not args.no_open and (ssh_without_browser() or not _open_browser(server.start_url)):  # False: headless, WSL
        print("signoff: no browser opened; give the user the link above (it works once)", file=sys.stderr, flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        return "stopped"
    finally:
        server.server_close()
    if server.start_reused:
        print("signoff: the start link was used twice, so another program may have opened the page; stopped. To go "
              "on, run the same command again: it opens a new link and keeps the saved answers.",
              file=sys.stderr, flush=True)
        return "reused"
    return "done" if server.finished.is_set() else "timeout"


def _lock_time(home):
    try:
        return os.stat(str(home / "inbox.lock")).st_mtime_ns
    except OSError:
        return None


def _server_id(home):
    """The running inbox's id in inbox.json. An inbox writes it before its first touch of inbox.lock, so read after
    _lock_time it never pairs a new inbox's touch with the inbox before it."""
    return (_read_json(home / "inbox.json", 4096) or {}).get("server_id")


def _inbox_refused(rounds, home):
    """Whether the live inbox shows none of these open rounds: it locks every round of a run it takes in, and a
    round it refuses (one from before a key the round uses) gets no lock. Any lock held, a file system
    that cannot lock (on POSIX only: on Windows that is 'unlockable'), or an inbox gone since: no, as the waiter
    then waits as before. Returns None, 'refused', or
    'unlockable' (said on stderr) for a lock that is no lock file: the inbox shows this run's rounds read only for
    good. Every lock is looked at, as a held one before it does not keep the inbox from refusing a bad one."""
    held = False
    for r in rounds:
        path = r.path.with_name(r.path.name + ".lock")
        try:
            fd = try_lock(path, create=False)
        except FileNotFoundError:
            continue
        except NoLocks:
            held = True
            continue
        except OSError as e:  # a link, FIFO, socket or folder there
            print("signoff: cannot lock %s (%s), so the inbox shows this run's rounds read only; move it away and run "
                  "the same command again" % (path, e.strerror or e), file=sys.stderr, flush=True)
            return "unlockable"
        if fd is None:
            held = True
            continue
        unlock(fd)  # held for a moment only: the inbox took its locks at the look that saw this run, or never
    return "refused" if rounds and not held and inbox_alive(home) else None


def _wait(rounds, home, touch=None):
    """Waiter mode: the inbox serves the page and writes the answers, so this run only looks at its answers files,
    once a second, with no idle timeout. With the inbox's home (None when the run's entry could not be written, which
    no inbox can see), once inbox.lock's time has changed twice since the run noted itself, with the same inbox in
    inbox.json (the inbox touches it at each look, before it reads runs/, so a whole look has seen the entry), it
    checks once that the inbox took the rounds in. No look, no verdict: a slow inbox only makes it later. touch,
    every TOUCH_EVERY seconds, keeps the run's entry recent. Returns 'done', 'refused', 'unlockable' or 'stopped'."""
    stamp, looks = (_lock_time(home), 0) if home else (None, None)
    owner = _server_id(home) if home else None
    touched = time.time()
    try:
        while not all(r.finished for r in rounds):
            time.sleep(1.0)
            if touch and time.time() - touched >= TOUCH_EVERY:  # by the wall clock: the first poll after a sleep
                touch()
                touched = time.time()
            for r in rounds:
                _reread(r)
            if looks is not None:
                now, sid = _lock_time(home), _server_id(home)  # in this order: see _server_id
                if sid != owner:  # another inbox started since: only its own looks count
                    owner, stamp, looks = sid, now, 0
                elif now is not None and now != stamp:
                    stamp, looks = now, looks + 1
                if looks >= 2:
                    looks = None
                    verdict = _inbox_refused([r for r in rounds if not r.finished], home)
                    if verdict:
                        return verdict
    except KeyboardInterrupt:
        return "stopped"
    return "done"


def _stop_on_signals():
    """Make SIGTERM and SIGHUP stop this run as Ctrl+C does (on macOS and Linux: Windows stops a process with no
    signal it can catch), so a closed terminal, for one, still gets its entry ended, its locks freed and exit code
    130. Returns the handlers to put back, and a list: once it holds anything, the handler does nothing (the cleanup
    has begun). A signal already ignored (nohup) stays ignored; off
    the main thread (main() called by another program) nothing changes, as Python allows none."""
    stopping = []
    if threading.current_thread() is not threading.main_thread():
        return {}, stopping

    def stop(signum, frame):
        # Only the first of SIGTERM and SIGHUP raises, so a second (SIGHUP, then SIGTERM) does not cut the cleanup
        # short; a second Ctrl+C still does, as before.
        if not stopping:
            stopping.append(signum)
            raise KeyboardInterrupt

    sigs = [s for s in (signal.SIGTERM, getattr(signal, "SIGHUP", None))
            if s is not None and signal.getsignal(s) == signal.SIG_DFL]
    return {s: signal.signal(s, stop) for s in sigs}, stopping


def register_run(home, rounds, mode):
    """Write runs/<run>.json in the Signoff home, so the inbox knows which rounds this run waits on, and whether on
    its own page or as a waiter. Returns a function that marks the entry ended, with the exit code when given (0: its
    answers paths are on stdout), and whether the entry was written. A failed write is said on stderr. A run killed some other
    way, or whose paths could not reach stdout, leaves no ended: a reader checks pid and started."""
    folder = rounds[0].path.parent
    root = project_root(folder)
    entry = {"schema": 1, "run": secrets.token_hex(8), "project": project_id(root) if root else None,
             "folder": str(folder), "rounds": [r.path.name for r in rounds if not r.readonly], "mode": mode,
             "pid": os.getpid(), "started": utc_now()}
    path = home / "runs" / (entry["run"] + ".json")

    def write():
        try:
            path.parent.mkdir(mode=0o700, exist_ok=True)
            write_atomic(path, json.dumps(entry, indent=2) + "\n")
            return True
        except OSError as e:
            print("signoff: could not write %s (%s); the inbox will not see this run" % (path, e), file=sys.stderr,
                  flush=True)
            return False

    def end(code=None):
        entry["ended"] = utc_now()
        if code is not None:
            entry["exit"] = code
        write()

    def touch():  # a reader takes an entry only while its file is under RUNS_MAX_AGE old
        try:
            os.utime(str(path))
        except OSError:
            pass

    end.touch = touch  # an attribute, so the callers that take (end, written) stay as they are
    return end, write()


def plan_round(n):
    """signoff plan's round n: fixed texts around plan-NN.md, Approve or Ask for changes, and no recommendation."""
    return {"version": 1, "title": PLAN_TITLE, "tab": PLAN_TAB, "context": PLAN_CONTEXT, "lang": "en",
            "items": [{"id": "plan", "title": PLAN_QUESTION, "description": PLAN_DESCRIPTION, "select": "one",
                       "options": [{"id": i, "label": label} for i, label in PLAN_OPTIONS],
                       "blocking": True, "comment": True, "lines": True,
                       "attachments": [{"src": "plan-%02d.md" % n, "caption": PLAN_CAPTION, "open": True}]}]}


def _said_done(path):
    """Whether a round's answers file says done, as the inbox reads it for an orphan round."""
    data = _json_object(_read_file(answers_path_for(path), MAX_ROUND_BODY))
    return bool(data) and data.get("done") is True


def _waited_on(home, folder):
    """The round files in folder that a live run waits on: a recent runs/ entry with no ended and its pid alive."""
    names, runs = set(), home / "runs"
    for path in runs.glob("[!.]*.json") if runs.is_dir() else ():
        e = _read_json(path) if _recent(path, RUNS_MAX_AGE) else None
        if _entry_ok(e) and "ended" not in e and _alive(e["pid"], e["started"]) and _same([e["folder"]], str(folder)):
            names.update(e["rounds"])
    return names


def _plan_round_bytes(n):
    return (json.dumps(plan_round(n), indent=2) + "\n").encode("utf-8")


def _plan_reusable(path, n, plan):
    """Round n as --resume may take it again, or None: its round file holds the fixed round's bytes and its plan
    file the plan's, both regular files read not through a link (POSIX), and it loads as a run loads it (its answers
    checked, and linked to this version when done)."""
    try:
        if read_regular(path, MAX_DECISIONS, nofollow=True) != _plan_round_bytes(n) \
                or read_regular(path.with_name("plan-%02d.md" % n), MAX_ATTACHMENT, nofollow=True) != plan:
            return None
        return Round(path)
    except (OSError, DecisionsError):
        return None


PINNED = os.name == "nt"  # Windows has no dir_fd: the folder is pinned by a handle, and files are made by path
NAME_SURROGATE = 0x20000000  # a reparse tag's bit for a link or a junction (MS-FSCC); OneDrive's tags lack it
SWAPPED = "a link swapped in since the check"


def _local_folder(topic):
    """Windows: why topic is not a folder signoff plan may write in, or None. It must be drive-absolute, with no
    link or junction on any part of it that exists. lstat follows no link; realpath, which does, runs only once none
    was found, so a link to a share never gets a connection. A mapped drive or a subst of a share resolves to \\\\."""
    text = str(topic)
    if len(topic.drive) != 2 or topic.drive[1] != ":" or topic.root != "\\" or ":" in text[2:]:
        return "not a local drive path"
    nearest = path = Path(topic.anchor)
    for part in topic.parts[1:]:
        path = path / part
        try:
            st = os.lstat(str(path))
        except (FileNotFoundError, NotADirectoryError):
            break
        if getattr(st, "st_reparse_tag", 0) & NAME_SURROGATE:
            return "a link or junction"
        nearest = path
    return "on another computer" if os.path.realpath(str(nearest)).startswith("\\\\") else None


def _pin(topic):
    """Windows: a descriptor of the topic folder, opened at its own name with no link followed there, and shared with
    no delete, so while it is open the folder and its parents cannot be renamed or removed. The path is walked again
    after the open, and it must name the same folder."""
    import _winapi
    import msvcrt
    handle = _winapi.CreateFile(str(topic), 0x0001 | 0x00100000,  # FILE_LIST_DIRECTORY | SYNCHRONIZE
                                0x1 | 0x2, 0,  # FILE_SHARE_READ | FILE_SHARE_WRITE: no FILE_SHARE_DELETE
                                3,  # OPEN_EXISTING
                                0x02000000 | 0x00200000, 0)  # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        _winapi.CloseHandle(handle)
        raise
    try:
        st = os.fstat(fd)
        if st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or _local_folder(topic):
            raise OSError(SWAPPED)
        here = os.lstat(str(topic))
        if (here.st_dev, here.st_ino) != (st.st_dev, st.st_ino):
            raise OSError(SWAPPED)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _open_folder(path):
    """A descriptor of the folder at path, opened not through a link at its name (on Windows the pin), or None
    where a folder cannot be opened so."""
    if PINNED:
        return _pin(path)
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_DIRECTORY"):
        return None
    return os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def _create(fd, folder, name, data):
    """Create name in folder with data: never over a file, never through a link, inside the folder's descriptor
    when there is one. On Windows by path, in the pinned folder, which must still be no reparse point after it:
    FSCTL_SET_REPARSE_POINT needs only a right the pin shares."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    by_path = fd is None or PINNED
    out = os.open(str(folder / name), flags, 0o666) if by_path else os.open(name, flags, 0o666, dir_fd=fd)
    with os.fdopen(out, "wb") as f:
        f.write(data)
    if fd is not None and PINNED and os.fstat(fd).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError(SWAPPED)


def _close_round(fd, path, line):
    """Close an open round with an outcome file of Signoff's own (AD-24: no longer an orphan). Never over a file:
    one there already closed it."""
    record = {"log": PLAN_LOG, "line": line, "date": datetime.date.today().isoformat()}
    try:
        _create(fd, path.parent, path.stem + ".outcome.json", (json.dumps(record) + "\n").encode("utf-8"))
    except FileExistsError:
        pass


def _plan(argv):
    """`signoff plan --topic <t> --folder <f> [--resume]`, the plan on stdin: the mod's plan review (AD-29). Closes
    the topic's older open rounds, writes plan-NN.md and the fixed round-NN.json in <folder>/<topic>/, and waits on
    that one round beside the live inbox, as a waiter. Every check comes before the first write; each file is
    created, never written over."""
    def say(text):
        print("signoff: plan: " + text, file=sys.stderr, flush=True)
        return EXIT_ERROR

    opts, words = {}, list(argv)
    while words:
        w = words.pop(0)
        if w in opts or w not in ("--topic", "--folder", "--resume") or (w != "--resume" and not words):
            return say(PLAN_USAGE)
        opts[w] = True if w == "--resume" else words.pop(0)
    if "--topic" not in opts or not opts.get("--folder"):
        return say(PLAN_USAGE)
    if not PLAN_TOPIC.fullmatch(opts["--topic"]):
        return say("--topic must be a date, -plan- and 1 to 8 letters, digits or hyphens (YYYY-MM-DD-plan-id)")
    stream = getattr(sys.stdin, "buffer", None)
    raw = stream.read(MAX_DECISIONS + 1) if stream else b""
    try:
        plan = raw.decode("utf-8").rstrip(PLAN_TRIM).encode("utf-8") if len(raw) <= MAX_DECISIONS else None
    except UnicodeDecodeError:
        return say("the plan on stdin must be UTF-8 text")
    if not plan or len(plan) > MAX_ATTACHMENT:
        return say("the plan on stdin must be 1 byte to %d KiB once the white space at its end is cut"
                   % (MAX_ATTACHMENT >> 10))
    home = inbox_home()
    if not (inbox_on(home) and inbox_alive(home)):
        return say("no Signoff inbox is running, so the plan has nowhere to show; Claude Code's own dialog asks")
    folder = Path(opts["--folder"])
    if not folder.is_absolute():
        root = project_root(Path.cwd())
        if root is None:
            return say("a relative --folder needs a project around the current folder; give an absolute one")
        folder = root / folder
    topic = folder / opts["--topic"]
    if PINNED:  # before any other look at the path: a link on it may lead to a share
        try:
            why = _local_folder(topic)
        except OSError as e:
            return say("cannot read %s (%s)" % (topic, e.strerror or e))
        if why:
            return say("%s must be a folder on this computer, with no link or junction on its path" % topic)
    if os.path.lexists(str(topic)) and (topic.is_symlink() or not topic.is_dir()):
        return say("%s must be a folder, not a link or a file" % topic)
    nums, rounds = [0], []
    try:
        for p in topic.iterdir() if topic.is_dir() else ():
            m = PLAN_NUMBERED.match(p.name)
            if m:
                nums.append(int(m.group(1)))
            m = ROUND_FILE.match(p.name)
            if m:
                rounds.append((int(m.group(1)), p))
    except OSError as e:
        return say("cannot read %s (%s)" % (topic, e.strerror or e))
    rounds.sort()

    def closed(p):
        return p.with_name(p.stem + ".outcome.json").exists()

    def refused(p):  # the inbox did not take the round in: nobody will answer it
        fd = None
        try:
            fd = _open_folder(p.parent)
            _close_round(fd, p, PLAN_NOT_SHOWN)
        except OSError as e:
            say("could not close %s (%s)" % (p.name, e.strerror or e))
        finally:
            if fd is not None:
                os.close(fd)

    if opts.get("--resume") and rounds:
        n, newest = rounds[-1]
        r = _plan_reusable(newest, n, plan)
        if r is not None and r.finished:
            print(r.answers_path, flush=True)
            return EXIT_DONE
        if r is not None and not closed(newest):
            return _run(argparse.Namespace(decisions=str(newest)), waiter=True,
                        on_refused=lambda: refused(newest), mode="plan")
    n = max(nums) + 1
    if n > 9999:
        return say("%s has no round number left" % topic)
    older = [p for _, p in rounds if not closed(p) and not _said_done(p)]
    held = _waited_on(home, topic.resolve()) if older else ()
    if any(p.name in held for p in older):
        return say("a plan review is still open in another process; answer it there, or stop that process first")
    path = topic / ("round-%02d.json" % n)
    try:
        topic.mkdir(parents=True, exist_ok=True)
    except OSError as e:  # a read-only decisions folder, say: no link
        return say("cannot write in %s (%s)" % (topic, e.strerror or e))
    try:
        fd = _open_folder(topic)  # the folder written in is this one, with no link swapped in since the check
    except OSError as e:
        return say("cannot open %s as a folder of its own, not a link (%s)" % (topic, e.strerror or e))
    try:
        for p in older:
            _close_round(fd, p, PLAN_REPLACED % n)
        _create(fd, topic, "plan-%02d.md" % n, plan)
        _create(fd, topic, path.name, _plan_round_bytes(n))
    except OSError as e:
        return say("cannot write in %s (%s)" % (topic, e.strerror or e))
    finally:
        if fd is not None:
            os.close(fd)
    return _run(argparse.Namespace(decisions=str(path)), waiter=True, on_refused=lambda: refused(path), mode="plan")


def _run(args, waiter=False, on_refused=None, mode=None):
    """A run on args.decisions: a page run, or a waiter while the inbox lives. waiter=True (signoff plan, which
    checked the inbox) is a waiter even if the inbox stops meanwhile, never a page run; on_refused is called when the
    inbox did not take the rounds in. mode, when given, is the runs/ entry's mode (signoff plan's "plan")."""
    home = inbox_home()
    inbox = inbox_on(home)
    locks = []
    try:
        # While the inbox lives, it serves the page and is the one writer: this run only waits for the answers.
        waiter = waiter or inbox and inbox_alive(home)
        if waiter:
            rounds = load_rounds(args.decisions)
            # The inbox reads the pictures and boards when it takes the rounds in: a bad one fails here, as on a page.
            _Rounds()._read_media(rounds)
        else:
            server = make_server(args.decisions, args.port)
            rounds = server.rounds
    except DecisionsError as e:
        print("signoff: %s" % e, file=sys.stderr)
        return EXIT_ERROR
    except OSError as e:
        print("signoff: cannot start the server (%s)" % e, file=sys.stderr)
        return EXIT_ERROR
    if inbox and not waiter:
        try:
            locks = lock_rounds(rounds)  # held until this run ends, so the inbox only reads these rounds
        except DecisionsError as e:
            server.server_close()
            # The inbox may have started since the look above and locked these rounds (orphan rounds): wait on it.
            waiter = inbox_alive(home)
            if not waiter:
                print("signoff: %s" % e, file=sys.stderr)
                return EXIT_ERROR
    folder = rounds[0].path.parent
    try:
        ensure_gitignore(folder)
    except OSError as e:
        print("signoff: could not write .gitignore (%s); keep *.answers.json, *.answers.md and *.json.lock in %s "
              "out of git" % (e, folder), file=sys.stderr)
    end, noted = (lambda code=None: None), False
    if inbox:
        end, noted = register_run(home, rounds, mode or ("waiter" if waiter else "page"))
    previous, stopping = _stop_on_signals()
    result = None  # an unexpected error ends the entry with no exit code, as before the key came
    try:
        if waiter:
            print("signoff: the inbox is open, so the questions are there; waiting for the answers in %s (Ctrl+C "
                  "stops it)" % folder, file=sys.stderr, flush=True)
            # No inbox sees an entry never written: no verdict, nothing to touch.
            result = _wait(rounds, home if noted else None, end.touch if noted else None)
        else:
            def poll():  # an answers file another program finished with Done ends the run, as a Done on the page does
                while not server.finished.wait(1.0):
                    server.check_disk()

            threading.Thread(target=poll, daemon=True).start()
            result = _serve(server, args, "answers go to %s" % folder)
    except KeyboardInterrupt:  # one that came before _serve's or _wait's own loop
        result = "stopped"
    finally:
        stopping.append(None)
        if result != "done":  # a Done ends the entry only once its paths are out, below
            end({"reused": EXIT_ERROR, "refused": EXIT_ERROR, "unlockable": EXIT_ERROR, "timeout": EXIT_TIMEOUT,
                 "stopped": 130}.get(result))
        if locks:
            server.lock.acquire()  # kept until exit: a save in flight ends, and none starts, before the inbox may write
        for fd in locks:
            unlock(fd)
        for s, handler in previous.items():
            signal.signal(s, handler)
    if result == "stopped":
        print("signoff: stopped; the answers so far are kept", file=sys.stderr)
        return 130
    if result == "unlockable":  # _inbox_refused said which lock
        return EXIT_ERROR
    if result == "refused":
        if on_refused:
            on_refused()
        print("signoff: the Signoff inbox that is running did not take this round in, so the user cannot see it; it "
              "is likely older than this Signoff. Restart it (signoff inbox stop, then signoff inbox open) and run "
              "the same command again", file=sys.stderr, flush=True)
        return EXIT_ERROR
    paths = [r.answers_path for r in rounds if not r.readonly]
    if result == "reused":
        print("signoff: the answers so far are kept, but read them before you trust them. If an answers file now says "
              "done: true, the first visitor pressed Done: check it, and move it away before running the same command "
              "again for a new link", file=sys.stderr, flush=True)
        return EXIT_ERROR
    if result == "done":
        for path in paths:
            print(path, flush=True)
        # Not before: a stdout nobody reads (BrokenPipeError) leaves no ended, as a killed run, so the inbox tells.
        end(EXIT_DONE)
        return EXIT_DONE
    paths = [p for p in paths if p.exists()]
    print("signoff: timed out after %g idle minutes; %s" % (args.timeout, "the answers so far are kept" if paths
                                                            else "nothing was answered"), file=sys.stderr, flush=True)
    for path in paths:
        print(path, flush=True)
    return EXIT_TIMEOUT
