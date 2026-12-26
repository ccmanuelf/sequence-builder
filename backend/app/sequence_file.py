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

# Fields the schema types as integer. JSON Schema also accepts 2.0 there, which
# would not write back as 2, so the reader refuses a float in these fields.
_TOP_INTEGERS = ("format_version",)
_SEQUENCE_INTEGERS = ("version", "based_on_version")
_SETTINGS_INTEGERS = ("settings_version",)
_OPERATION_INTEGERS = ("step", "crew_size", "readings", "elements")


class SequenceFileError(ValueError):
    """The file is not a valid sequence file. `errors` lists the problems found:
    schema problems first; the id, phase, predecessor and loop checks run once the
    schema passes, and the first loop found is named."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _refuse_constant(name: str) -> Any:
    # The literals NaN, Infinity and -Infinity are refused.
    raise SequenceFileError([f"the number {name} is not allowed"])


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise SequenceFileError([f"the number {text} is too large"])
    return value


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise SequenceFileError([f"the key {key} appears twice in one object"])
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
        label = op_id if isinstance(op_id, str) else f"operation {parts[1] + 1}"
        return f"{label}: {rest}" if rest else label
    return ".".join(str(p) for p in parts) or "file"


def _schema_errors(data: Any) -> list[str]:
    validator = Draft202012Validator(_schema())
    found = sorted(validator.iter_errors(data), key=lambda e: [str(p) for p in e.absolute_path])
    if not isinstance(data, dict):
        return [f"file: {e.message}" for e in found]
    return [f"{_where(e.absolute_path, data)}: {e.message}" if list(e.absolute_path) else f"file: {e.message}" for e in found]


def _non_finite(value: Any, where: str) -> list[str]:
    if isinstance(value, float) and not math.isfinite(value):
        return [f"{where}: the number {value} is not allowed"]
    if isinstance(value, dict):
        return [e for k, v in value.items() for e in _non_finite(v, f"{where}.{k}")]
    if isinstance(value, list):
        return [e for i, v in enumerate(value) for e in _non_finite(v, f"{where}.{i}")]
    return []


def _float_integers(obj: dict[str, Any], fields: tuple[str, ...], label: str) -> list[str]:
    return [f"{label}: {f} must be a whole number written without a decimal point"
            for f in fields if isinstance(obj.get(f), float)]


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
    """Checks a schema cannot express."""
    errors: list[str] = _non_finite(data, "file")
    errors += _float_integers(data, _TOP_INTEGERS, "file")
    errors += _float_integers(data["sequence"], _SEQUENCE_INTEGERS, "sequence")
    errors += _float_integers(data["settings"], _SETTINGS_INTEGERS, "settings")
    try:
        stamp = datetime.fromisoformat(data["created_at"])
        if stamp.tzinfo is None:
            errors.append("created_at: needs a time zone, such as Z or -06:00")
    except ValueError:
        errors.append(f"created_at: {data['created_at']!r} is not a date and time")
    phases: set[str] = set()
    for phase in data["phases"]:
        if phase["key"] in phases:
            errors.append(f"phases: key {phase['key']} appears more than once")
        phases.add(phase["key"])
    ops = data["operations"]
    seen: set[str] = set()
    for op in ops:
        if op["op_id"] in seen:
            errors.append(f"{op['op_id']}: op_id appears more than once")
        seen.add(op["op_id"])
    for op in ops:
        errors += _float_integers(op, _OPERATION_INTEGERS, op["op_id"])
        count = (op.get("thread") or {}).get("count_per_piece")
        if isinstance(count, float):
            errors.append(f"{op['op_id']}: thread.count_per_piece must be a whole number written without a decimal point")
        if op["phase"] not in phases:
            errors.append(f"{op['op_id']}: phase {op['phase']} is not in phases")
        for pred in op["predecessors"]:
            if pred == op["op_id"]:
                errors.append(f"{op['op_id']}: an operation cannot be its own predecessor")
            elif pred not in seen:
                errors.append(f"{op['op_id']}: predecessor {pred} is not in this file")
    if errors:
        return errors
    loop = _find_loop({op["op_id"]: op["predecessors"] for op in ops})
    if loop:
        errors.append(f"{loop[0]}: predecessors form a loop ({' -> '.join(loop)})")
    return errors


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
    try:
        data = json.loads(text, parse_constant=_refuse_constant, parse_float=_parse_float,
                          object_pairs_hook=_refuse_repeated_keys)
    except json.JSONDecodeError as exc:
        raise SequenceFileError([f"file: not valid JSON ({exc.msg}, line {exc.lineno})"]) from exc
    validate(data)
    return data


def read_sequence_file(path: str | Path) -> dict[str, Any]:
    return read_sequence(Path(path).read_text(encoding="utf-8"))


def write_sequence(data: dict[str, Any]) -> str:
    """Check the data, then return the file's text: two-space indent, keys in their given order."""
    validate(data)
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
