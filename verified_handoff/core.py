"""Reconcile a trusted approval and independent review with a proposed journal."""

import hashlib
import json
import re
import unicodedata

MAX_BYTES = 4 * 1024 * 1024
MAX_CHARS = 32_000
MAX_FILES = 12
MAX_STEPS = 48
MAX_SUITES = 32
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
_DEVICE = re.compile(r"(?:CON|PRN|NUL|AUX|COM[0-9]|LPT[0-9])", re.I)


class Unverified(ValueError):
    """The supplied records do not meet the verification contract."""


def _require(condition, reason):
    if not condition:
        raise Unverified(reason)


def _fields(obj, names):
    _require(type(obj) is dict and obj.keys() == set(names.split()), "invalid fields")


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "duplicate key")
    return data


def _reject_number(value):
    raise Unverified("invalid number")


def _integer(value):
    _require(len(value) <= 7, "oversize integer")
    return int(value)


def digest(record):
    """SHA-256 over compact UTF-8 JSON with sorted keys and no extra whitespace."""
    data = json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _decode(data):
    _require(type(data) is bytes and 0 < len(data) <= MAX_BYTES, "invalid payload size")
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_int=_integer, parse_float=_reject_number,
                          parse_constant=_reject_number)
    except Unverified:
        raise
    except (ValueError, RecursionError):
        raise Unverified("invalid JSON") from None


def _identifier(value):
    _require(type(value) is str and _ID.fullmatch(value), "invalid label")
    return value


def _path(path):
    _require(type(path) is str and 1 <= len(path) <= 160, "invalid path")
    for part in path.split("/"):
        _require(_PART.fullmatch(part) and not part.endswith(".")
                 and not _DEVICE.fullmatch(part.split(".")[0]), "invalid path")
    return path.lower()


def _text(value):
    _require(type(value) is str and 0 < len(value) <= MAX_CHARS, "invalid source size")
    _require("\r" not in value.replace("\r\n", ""), "unsupported newline")
    for char in value:
        if char in "\t\r\n":
            continue
        _require(char.isprintable() and unicodedata.category(char)[0] != "C"
                 and char not in "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0"
                 and not 0xFE00 <= ord(char) <= 0xFE0F
                 and not 0xE0100 <= ord(char) <= 0xE01EF, "unsupported source character")


def _trees(before, after):
    _require(type(before) is dict and type(after) is dict
             and 1 <= len(before) <= MAX_FILES and before.keys() == after.keys(),
             "mismatched file scope")
    seen = set()
    for path, value in before.items():
        normalized = _path(path)
        _require(all(normalized != other and not normalized.startswith(other + "/")
                     and not other.startswith(normalized + "/") for other in seen),
                 "path collision")
        seen.add(normalized)
        _text(value)
        _text(after[path])


def _fragment(value):
    _require(type(value) is str and 1 <= len(value) <= 256 and value.strip()
             and value.isascii() and value.isprintable() and chr(96) not in value,
             "invalid literal")
    return value


def _replay(journal, include_text):
    before, after, edits = journal["before"], journal["after"], journal["edits"]
    _trees(before, after)
    _require(type(edits) is list and 1 <= len(edits) <= MAX_STEPS, "invalid edits")
    state = before.copy()
    changed = {}
    for edit in edits:
        _fields(edit, "path old new")
        path = edit["path"]
        _require(type(path) is str and path in state, "unapproved file")
        old, new = _fragment(edit["old"]), _fragment(edit["new"])
        text = state[path]
        start = text.find(old)
        # rfind also detects overlapping occurrences, e.g. 'aa' within 'aaa'.
        _require(start >= 0 and start == text.rfind(old) and old != new,
                 "ambiguous, missing or unchanged fragment")
        index = text.count("\n", 0, start)
        changed[path, index] = changed.get((path, index), 0) + 1
        state[path] = text[:start] + new + text[start + len(old):]
        _require(len(state[path]) <= MAX_CHARS, "oversize intermediate text")

    _require(state == after, "journal differs from reported output")
    details = []
    for (path, index), steps in changed.items():
        source = before[path].split("\n")[index].removesuffix("\r")
        result = after[path].split("\n")[index].removesuffix("\r")
        _require(source != result, "edit cancelled on a touched line")
        change = {"path": path, "line": index + 1, "steps": steps}
        if include_text:
            change.update(before=source, after=result)
        details.append(change)
    return details


def _suites(scope, evidence):
    required = scope["required_checks"]
    _require(type(required) is list and 1 <= len(required) <= MAX_SUITES,
             "invalid required checks")
    _require(len({_identifier(name).lower() for name in required}) == len(required),
             "duplicate check")
    checks = evidence["checks"]
    _require(type(checks) is dict and set(required) == checks.keys(),
             "check set differs from approval")
    total = 0
    for check in checks.values():
        _fields(check, "complete exit passed total")
        _require(check["complete"] is True and type(check["exit"]) is int
                 and check["exit"] == 0, "unsuccessful suite")
        _require(type(check["passed"]) is type(check["total"]) is int
                 and 1 <= check["total"] <= 1_000_000
                 and check["passed"] == check["total"], "incomplete counts")
        total += check["total"]
    return total


def verify(data: bytes, *, scope_sha256: str, evidence_sha256: str,
           include_text: bool = False) -> dict:
    """Return a checked report or raise Unverified. Pins must come from trusted sources."""
    _require(type(include_text) is bool, "invalid output option")
    _require(all(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin)
                 for pin in (scope_sha256, evidence_sha256)), "invalid pin")
    packet = _decode(data)
    _fields(packet, "scope journal evidence")
    scope, journal, evidence = packet["scope"], packet["journal"], packet["evidence"]
    _fields(scope, "schema task editor approved before_sha256 required_checks")
    _fields(journal, "executed before after edits")
    _fields(evidence, "scope_sha256 journal_sha256 after_sha256 reviewer reviewed checks")
    try:
        _require(scope_sha256 == digest(scope), "scope drift")
        _require(evidence_sha256 == digest(evidence), "evidence drift")
        journal_sha256 = digest(journal)
    except (UnicodeError, RecursionError):
        raise Unverified("invalid JSON value") from None

    _require(scope["schema"] == "handoff-v1", "unsupported schema")
    task = _identifier(scope["task"])
    _require(_identifier(scope["editor"]).lower() != _identifier(evidence["reviewer"]).lower(),
             "reviewer and editor labels match")
    _require(scope["approved"] is True and journal["executed"] is True
             and evidence["reviewed"] is True, "missing attestation")
    _require(scope_sha256 == evidence["scope_sha256"]
             and journal_sha256 == evidence["journal_sha256"], "unmatched review")
    _require(scope["before_sha256"] == digest(journal["before"]), "starting state drift")
    _require(evidence["after_sha256"] == digest(journal["after"]), "stale checks")

    count = _suites(scope, evidence)
    changes = _replay(journal, include_text)
    files = len({change["path"] for change in changes})
    steps = len(journal["edits"])
    summary = (f"Replayed {steps} edit{'s' if steps != 1 else ''} "
               f"in {files} file{'s' if files != 1 else ''}. "
               f"Reported checks passed {count}/{count}.")
    return {
        "status": "verified",
        "task": task,
        "summary": summary,
        "scope_sha256": scope_sha256,
        "journal_sha256": journal_sha256,
        "evidence_sha256": evidence_sha256,
        "before_sha256": scope["before_sha256"],
        "after_sha256": evidence["after_sha256"],
        "steps": steps,
        "changes": changes,
        "checks": evidence["checks"],
        "basis": "Caller-supplied attestations. No code or checks executed by the verifier.",
    }
