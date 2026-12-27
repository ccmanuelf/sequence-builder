"""A step's time-system codes, worked out into TMU and basic minutes (SPEC S3, AC3).

A step whose method is MTM-1, MTM-SD, MTM-MEK or MTM-2 carries its codes as one line of text, separated by spaces.
A code may carry a count, written 2×CODE or 2xCODE: a whole number from 1 up, at most six digits. Each code is looked
up in the newest library loaded for the step's system, by its whole text: never by its first letter, never as the
start of a longer code. A code not there is refused, naming it, and no figure is given.

    TMU of a code  = (count) × (the library's TMU for the code)
    TMU sum        = the TMU of every code, added
    basic minutes  = (TMU sum) × (minutes per TMU at the file's pace level)    (app/time_base.py)

Every figure is exact and worked out again from its parts each time; nothing comes from the page.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app import time_base
from app.allowances import exact_arithmetic, text
from app.libraries import SYSTEMS, reads_as_count, show
from app.sequence_file import SequenceFileError

MAX_CODES_TEXT = 2000
# A count and its code are read by the grammar in app/libraries.py (reads_as_count), which a library's codes are
# checked against too; a count that reads is then a whole number from 1 to 999999.
COUNT = re.compile(r"[1-9][0-9]{0,5}")

# The newest library loaded for a system, or None: {"name", "version", "codes": {code: TMU}}.
Library = dict[str, Any] | None


class CodeError(ValueError):
    def __init__(self, errors: list[str], missing: list[str] | None = None):
        self.errors = errors
        # The codes that are not in the library, when that is why the codes were refused.
        self.missing = missing or []
        super().__init__("; ".join(errors))


def parse(codes: Any) -> list[tuple[int, str]]:
    """The codes as (count, code) pairs, in the order typed. Refuses a blank line, a blank or malformed count, and a
    count with no code."""
    if not isinstance(codes, str):
        raise CodeError(["codes must be text"])
    if len(codes) > MAX_CODES_TEXT:
        raise CodeError([f"codes are longer than {MAX_CODES_TEXT} characters"])
    tokens = codes.split()
    if not tokens:
        raise CodeError(["no codes: a step timed by a time system needs its codes"])
    found: list[tuple[int, str]] = []
    errors = []
    for token in tokens:
        counted = reads_as_count(token)
        if counted is None:
            found.append((1, token))
            continue
        count, code = counted.group(1), counted.group(3)
        if count == "":
            errors.append(f"{show(token)}: no count before {counted.group(2)}")
        elif not COUNT.fullmatch(count):
            errors.append(f"{show(token)}: the count {show(count)} must be a whole number from 1 to 999999")
        elif code == "":
            errors.append(f"{show(token)}: no code after the count")
        else:
            found.append((int(count), code))
    if errors:
        raise CodeError(errors)
    return found


def evaluate(system: Any, codes: Any, pace_level: Any, library: Library) -> dict[str, Any]:
    """Each code's TMU, the TMU sum and the basic minutes at the pace level, as exact decimal text."""
    if system not in SYSTEMS:
        raise CodeError([f"{show(system)} is not one of {', '.join(SYSTEMS)}"])
    if pace_level not in time_base.PACE_LEVELS:
        raise CodeError([f"pace level {show(pace_level)} is not one of {', '.join(time_base.PACE_LEVELS)}"])
    pairs = parse(codes)
    if library is None:
        raise CodeError([f"no {system} library is loaded: load one first"])
    table = library["codes"]
    missing = list(dict.fromkeys(code for _, code in pairs if code not in table))
    if missing:
        raise CodeError([f"{show(code)}: not in the {system} library {show(library['name'])} "
                         f"{show(library['version'])}" for _, code in pairs if code not in table], missing)
    with exact_arithmetic():
        items = [(count, code, table[code], count * table[code]) for count, code in pairs]
        total = sum((tmu for *_, tmu in items), Decimal(0))
    per_tmu = time_base.minutes_per_tmu(pace_level)
    basic = time_base.minutes(Fraction(total), pace_level)
    return {
        "system": system,
        "pace_level": pace_level,
        "library": {"name": library["name"], "version": library["version"]},
        "codes": [{"code": code, "count": count, "tmu_each": text(each), "tmu": text(tmu)}
                  for count, code, each, tmu in items],
        "tmu_sum": text(total),
        "minutes_per_tmu": time_base.text(per_tmu),
        "basic_min": time_base.text(basic),
    }


def _number(figure: str) -> int | float | None:
    """A figure as the JSON number the file stores, or None when no float holds it exactly."""
    value = Decimal(figure)
    if value == value.to_integral_value():
        return int(value)
    stored = float(value)
    return stored if Decimal(repr(stored)) == value else None


def recompute(content: dict[str, Any], library_for: Callable[[str], Library]) -> None:
    """Works every coded step of the content out again from its codes and the newest library, in place: its tmu, its
    basic minutes at the file's pace level, checked, and the library it was worked out with (its name and version). A
    refused step is named; nothing is changed then.

    Content whose settings or operations the format reader would refuse is left for the reader to refuse."""
    settings = content.get("settings")
    operations = content.get("operations")
    if not isinstance(settings, dict) or not isinstance(operations, list):
        return
    pace_level = settings.get("pace_level")
    if pace_level not in time_base.PACE_LEVELS:
        return
    errors: list[str] = []
    changes: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        label = show(op.get("op_id"))
        method = op.get("method")
        if method not in SYSTEMS:
            if "codes" in op:
                errors.append(f"{label}: codes are read only on a step timed by {', '.join(SYSTEMS)}")
            if "library" in op:
                errors.append(f"{label}: a library is named only on a step timed by {', '.join(SYSTEMS)}")
            continue
        if "codes" not in op:
            errors.append(f"{label}: no codes: a step timed by {method} needs its codes")
            continue
        try:
            answer = evaluate(method, op["codes"], pace_level, library_for(method))
        except CodeError as exc:
            errors.extend(f"{label}: {message}" for message in exc.errors)
            continue
        tmu, basic = _number(answer["tmu_sum"]), _number(answer["basic_min"])
        if tmu is None or basic is None:
            errors.append(f"{label}: the TMU sum or the basic minutes have more digits than the file holds")
            continue
        changes.append((op, {"tmu": tmu, "basic_time_min": basic, "checked": True, "library": answer["library"]}))
    if errors:
        raise SequenceFileError(errors)
    for op, change in changes:
        op.update(change)
