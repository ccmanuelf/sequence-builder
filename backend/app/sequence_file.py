"""Read and write sequence files, format version 1.

The Sequence builder owns this module and format/. ALB-SAM keeps an exact copy,
and format/CHECKSUMS.sha256 lets a test in each repository prove the copy matches.

The format has no field for allowed minutes: readers work them out from the
basic minutes and the settings, so no stored figure can drift from them.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

FORMAT_DIR = Path(__file__).resolve().parents[2] / "format"
SCHEMA_PATH = FORMAT_DIR / "sequence-v1.schema.json"

# Limits on what the reader takes in, so a hostile or broken file is refused
# with a message instead of using up memory or crashing the parser.
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_INTEGER_DIGITS = 15
MAX_ERRORS = 50

# Fields the schema types as integer. JSON Schema also accepts 2.0 there, which
# would not write back as 2, so the reader refuses a float in these fields.
_TOP_INTEGERS = ("format_version",)
_SEQUENCE_INTEGERS = ("version", "based_on_version")
_SETTINGS_INTEGERS = ("settings_version",)
_OPERATION_INTEGERS = ("step", "crew_size", "readings", "elements")


class SequenceFileError(ValueError):
    """The file is not a valid sequence file. `errors` lists the problems found, up to
    MAX_ERRORS: schema problems first; the id, phase, predecessor and loop checks run
    once the schema passes, and the first loop found is named."""

    def __init__(self, errors: list[str]):
        if len(errors) > MAX_ERRORS:
            errors = errors[:MAX_ERRORS] + [f"and {len(errors) - MAX_ERRORS} more problems"]
        self.errors = errors
        super().__init__("; ".join(errors))


def _show(value: Any, limit: int = 40) -> str:
    """A file value as it may appear in a message: escaped (no line breaks, terminal
    codes or half Unicode pairs reach a log) and cut to `limit` characters."""
    text = value if isinstance(value, str) else repr(value)
    cut = len(text) > limit
    text = json.dumps(text[:limit], ensure_ascii=True)[1:-1]
    return text + "..." if cut else text


def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _refuse_constant(name: str) -> Any:
    # The literals NaN, Infinity and -Infinity are refused.
    raise SequenceFileError([f"the number {name} is not allowed"])


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise SequenceFileError([f"the number {_show(text, 20)} is too large"])
    return value


def _parse_int(text: str) -> int:
    digits = text.lstrip("-")
    if len(digits) > MAX_INTEGER_DIGITS:
        raise SequenceFileError([f"a whole number has {len(digits)} digits; at most {MAX_INTEGER_DIGITS} are allowed"])
    return int(text)


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise SequenceFileError([f"the key {_show(key)} appears twice in one object"])
        obj[key] = value
    return obj


def _where(path: Any, data: dict[str, Any]) -> str:
    """Name the place of a schema error, by op_id when it is inside an operation."""
    parts = list(path)
    if len(parts) >= 2 and parts[0] == "operations" and isinstance(parts[1], int):
        ops = data.get("operations") or []
        op = ops[parts[1]] if parts[1] < len(ops) else None
        op_id = op.get("op_id") if isinstance(op, dict) else None
        rest = ".".join(str(p) for p in parts[2:])
        label = _show(op_id) if isinstance(op_id, str) else f"operation {parts[1] + 1}"
        return f"{label}: {_show(rest, 80)}" if rest else label
    return _show(".".join(str(p) for p in parts), 80) or "file"


def _message(error: Any) -> str:
    # jsonschema's own messages for these quote the whole value, which can be megabytes.
    if error.validator == "maxItems":
        return f"has more than {error.validator_value} items"
    if error.validator == "maxLength":
        return f"is longer than {error.validator_value} characters"
    message = error.message  # values in it are already quoted with repr, so escaped
    return message if len(message) <= 300 else message[:300] + "..."


def _schema_errors(data: Any) -> list[str]:
    validator = Draft202012Validator(_schema())
    found = []
    for error in validator.iter_errors(data):
        found.append(error)
        if len(found) > MAX_ERRORS:
            break
    found.sort(key=lambda e: [str(p) for p in e.absolute_path])
    if not isinstance(data, dict):
        return [f"file: {_message(e)}" for e in found]
    return [f"{_where(e.absolute_path, data)}: {_message(e)}" if list(e.absolute_path) else f"file: {_message(e)}" for e in found]


class _Full(Exception):
    """Raised once a check has found more problems than the cap keeps."""


class _Problems(list):
    def add(self, message: str) -> None:
        self.append(message)
        if len(self) > MAX_ERRORS:
            raise _Full


def _lone_surrogates(value: Any, where: str, found: "_Problems") -> None:
    """Text that holds half of a UTF-16 pair cannot be saved as UTF-8."""
    if isinstance(value, str):
        if any("\ud800" <= ch <= "\udfff" for ch in value):
            found.add(f"{_show(where, 80)}: text holds a character that is not valid Unicode")
    elif isinstance(value, dict):
        for k, v in value.items():
            _lone_surrogates(k, where, found)
            _lone_surrogates(v, f"{where}.{k}", found)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _lone_surrogates(v, f"{where}.{i}", found)


def _non_finite(value: Any, where: str, found: "_Problems") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        found.add(f"{_show(where, 80)}: the number {value} is not allowed")
    elif isinstance(value, dict):
        for k, v in value.items():
            _non_finite(v, f"{where}.{k}", found)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _non_finite(v, f"{where}.{i}", found)


def _float_integers(obj: dict[str, Any], fields: tuple[str, ...], label: str, found: "_Problems") -> None:
    for f in fields:
        if isinstance(obj.get(f), float):
            found.add(f"{label}: {f} must be a whole number written without a decimal point")


def _find_loop(graph: dict[str, list[str]]) -> list[str] | None:
    """Return one loop of predecessors as a list of op_ids, or None. No recursion,
    so a long chain is checked as safely as a short one."""
    remaining = {node: len(preds) for node, preds in graph.items()}
    followers: dict[str, list[str]] = {node: [] for node in graph}
    for node, preds in graph.items():
        for pred in preds:
            followers[pred].append(node)
    ready = [node for node, count in remaining.items() if count == 0]
    while ready:
        node = ready.pop()
        for follower in followers[node]:
            remaining[follower] -= 1
            if remaining[follower] == 0:
                ready.append(follower)
    stuck = [node for node in graph if remaining[node] > 0]
    if not stuck:
        return None
    # Every stuck node has a stuck predecessor, so walking back must repeat a node.
    walk, seen = [stuck[0]], {stuck[0]: 0}
    while True:
        nxt = next(p for p in graph[walk[-1]] if remaining[p] > 0)
        if nxt in seen:
            loop = walk[seen[nxt]:] + [nxt]
            return list(reversed(loop))
        seen[nxt] = len(walk)
        walk.append(nxt)


def _rule_errors(data: dict[str, Any]) -> list[str]:
    """Checks a schema cannot express. Stops just past MAX_ERRORS problems, so a
    crafted file cannot make it build a long list of messages."""
    found = _Problems()
    try:
        _check_rules(data, found)
    except _Full:
        pass
    return list(found)


def _check_rules(data: dict[str, Any], found: "_Problems") -> None:
    _non_finite(data, "file", found)
    _lone_surrogates(data, "file", found)
    _float_integers(data, _TOP_INTEGERS, "file", found)
    _float_integers(data["sequence"], _SEQUENCE_INTEGERS, "sequence", found)
    _float_integers(data["settings"], _SETTINGS_INTEGERS, "settings", found)
    try:
        stamp = datetime.fromisoformat(data["created_at"])
        if stamp.tzinfo is None:
            found.add("created_at: needs a time zone, such as Z or -06:00")
    except ValueError:
        found.add(f"created_at: '{_show(data['created_at'])}' is not a date and time")
    phases: set[str] = set()
    for phase in data["phases"]:
        if phase["key"] in phases:
            found.add(f"phases: key {_show(phase['key'])} appears more than once")
        phases.add(phase["key"])
    ops = data["operations"]
    seen: set[str] = set()
    for op in ops:
        if op["op_id"] in seen:
            found.add(f"{_show(op['op_id'])}: op_id appears more than once")
        seen.add(op["op_id"])
    for op in ops:
        label = _show(op["op_id"])
        _float_integers(op, _OPERATION_INTEGERS, label, found)
        count = (op.get("thread") or {}).get("count_per_piece")
        if isinstance(count, float):
            found.add(f"{label}: thread.count_per_piece must be a whole number written without a decimal point")
        if (op["method"] == "calculator") != ("calculator" in op):
            found.add(f"{label}: a step names its calculator when, and only when, its method is calculator")
        if op["phase"] not in phases:
            found.add(f"{label}: phase {_show(op['phase'])} is not in phases")
        if len(set(op["predecessors"])) != len(op["predecessors"]):
            found.add(f"{label}: a predecessor is listed more than once")
        for pred in op["predecessors"]:
            if pred == op["op_id"]:
                found.add(f"{label}: an operation cannot be its own predecessor")
            elif pred not in seen:
                found.add(f"{label}: predecessor {_show(pred)} is not in this file")
    for n, material in enumerate(data.get("materials") or [], start=1):
        if "op_id" in material and material["op_id"] not in seen:
            found.add(f"materials {n} ({_show(material['item'])}): step {_show(material['op_id'])} is not in this file")
    if found:
        return
    loop = _find_loop({op["op_id"]: op["predecessors"] for op in ops})
    if loop:
        shown = [_show(node, 20) for node in loop[:12]]
        more = " -> ..." if len(loop) > 12 else ""
        found.add(f"{shown[0]}: predecessors form a loop ({' -> '.join(shown)}{more})")


def validate(data: Any) -> None:
    """Raise SequenceFileError with the problems found, or return None when the file is valid."""
    errors = _schema_errors(data)
    if not errors:
        errors = _rule_errors(data)
    if errors:
        raise SequenceFileError(errors)


def read_sequence(text: str) -> dict[str, Any]:
    """Parse and check a sequence file's text. A blank ("") or null number is
    refused, never read as 0."""
    if not isinstance(text, str):
        raise SequenceFileError([f"file: expected text, got {type(text).__name__}"])
    if len(text.encode("utf-8", "surrogatepass")) > MAX_FILE_BYTES:
        raise SequenceFileError([f"file: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"])
    try:
        data = json.loads(text, parse_constant=_refuse_constant, parse_float=_parse_float,
                          parse_int=_parse_int, object_pairs_hook=_refuse_repeated_keys)
    except json.JSONDecodeError as exc:
        raise SequenceFileError([f"file: not valid JSON ({exc.msg}, line {exc.lineno})"]) from exc
    except RecursionError as exc:
        raise SequenceFileError(["file: nested too deeply to read"]) from exc
    try:
        validate(data)
    except RecursionError as exc:
        raise SequenceFileError(["file: nested too deeply to check"]) from exc
    return data


def read_sequence_file(path: str | Path) -> dict[str, Any]:
    """Read a sequence file from disk. A file over the size limit is refused before
    it is read, and bytes that are not UTF-8 are refused, not guessed."""
    path = Path(path)
    too_large = SequenceFileError([f"file: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"])
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise too_large
        # Read at most one byte past the limit, so a special or growing file is bounded too.
        with path.open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise SequenceFileError([f"file: cannot be read ({exc.strerror or type(exc).__name__})"]) from exc
    if len(raw) > MAX_FILE_BYTES:
        raise too_large
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SequenceFileError([f"file: not UTF-8 text (byte {exc.start})"]) from exc
    return read_sequence(text)


def write_sequence(data: dict[str, Any]) -> str:
    """Check the data, then return the file's text: two-space indent, keys in their given order."""
    validate(data)
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
