"""A step's time-system codes, worked out into TMU and basic minutes (SPEC S3, AC3).

A step whose method is MTM-1, MTM-SD, MTM-MEK or MTM-2 carries its codes as one line of text, separated by spaces.
A code may carry a count, written 2×CODE or 2xCODE: a whole number from 1 up, at most six digits. Each code is looked
up in the newest library loaded for the step's system, by its whole text: never by its first letter, never as the
start of a longer code. A code not there is refused, naming it, and no figure is given.

    TMU of a code  = (count) × (the library's TMU for the code)
    TMU sum        = the TMU of every code, added
    basic minutes  = (TMU sum) × (minutes per TMU at the file's pace level)    (app/time_base.py)

A GSD step's codes may also hold sewing codes (S8MA), each worked out by the GSD sewing formula from the step's sewing
inputs and the file's speed term (app/gsd.py); its other codes are looked up in the newest GSD library. A sewing code
on a step that is not GSD is refused, naming it, unless that system's library holds the code.

A BasicMOST step's codes are one row of parameter letters and index values (app/basic_most.py); a MODAPTS step's codes
are MODAPTS codes (app/modapts.py). Each is worked out by its own module against the newest library for its system.

Every figure is exact and worked out again from its parts each time; nothing comes from the page. Codes whose TMU sum
or basic minutes pass the file's limits (100,000,000 TMU, 10,000 minutes) are refused, naming the limit.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app import time_base
from app.allowances import exact_arithmetic, text
from app import basic_most, gsd, modapts
from app.libraries import SYSTEMS, reads_as_count, reads_as_sewing, show
from app.sequence_file import SequenceFileError

MAX_CODES_TEXT = 2000
# A count and its code are read by the grammar in app/libraries.py (reads_as_count), which a library's codes are
# checked against too; a count that reads is then a whole number from 1 to 999999.
COUNT = re.compile(r"[1-9][0-9]{0,5}")

# The newest library loaded for a system, or None: {"name", "version", "codes": {code: TMU}}.
Library = dict[str, Any] | None


# The file's limits on a step's figures (format/sequence-v1.schema.json, operation.tmu and operation.basic_time_min):
# codes that give more are refused, naming the limit, before anything is shown or saved.
FILE_MAX_TMU = 100_000_000
FILE_MAX_BASIC_MIN = 10_000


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


def within_limits(tmu: Decimal, basic: Decimal) -> None:
    """Refuses a TMU sum or basic minutes past the file's limits, naming each limit."""
    errors = []
    if tmu > FILE_MAX_TMU:
        errors.append(f"the TMU sum {text(tmu)} is past the file's limit of {FILE_MAX_TMU} TMU")
    if basic > FILE_MAX_BASIC_MIN:
        errors.append(f"the basic minutes {text(basic)} are past the file's limit of {FILE_MAX_BASIC_MIN} minutes")
    if errors:
        raise CodeError(errors)


def evaluate(system: Any, codes: Any, pace_level: Any, library: Library, speed_term: Any = None,
             sewing: Any = None) -> dict[str, Any]:
    """Each code's TMU, the TMU sum and the basic minutes at the pace level, as exact decimal text. On a GSD step a
    sewing code is worked out by the GSD sewing formula (app/gsd.py), from the step's sewing inputs and the speed term;
    its other codes are looked up in the newest GSD library, as on any coded step."""
    if system not in SYSTEMS:
        raise CodeError([f"{show(system)} is not one of {', '.join(SYSTEMS)}"])
    if pace_level not in time_base.PACE_LEVELS:
        raise CodeError([f"pace level {show(pace_level)} is not one of {', '.join(time_base.PACE_LEVELS)}"])
    if system in ("BasicMOST", "MODAPTS"):
        return _evaluate_most(system, codes, pace_level, library)[2]
    pairs = parse(codes)
    if system == "GSD":
        return _evaluate_gsd(pairs, pace_level, library, speed_term, sewing)[2]
    table = library["codes"] if library is not None else {}
    sewn = list(dict.fromkeys(code for _, code in pairs if reads_as_sewing(code) and code not in table))
    if sewn:
        raise CodeError([f"{show(code)}: a sewing code is read only on a GSD step" for code in sewn])
    if library is None:
        raise CodeError([f"no {system} library is loaded: load one first"])
    missing = list(dict.fromkeys(code for _, code in pairs if code not in table))
    if missing:
        raise CodeError([f"{show(code)}: not in the {system} library {show(library['name'])} "
                         f"{show(library['version'])}" for _, code in pairs if code not in table], missing)
    with exact_arithmetic():
        items = [(count, code, table[code], count * table[code]) for count, code in pairs]
        total = sum((tmu for *_, tmu in items), Decimal(0))
    per_tmu = time_base.minutes_per_tmu(pace_level)
    basic = time_base.minutes(Fraction(total), pace_level)
    within_limits(total, time_base.to_decimal(basic))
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


def _evaluate_most(system: str, codes: Any, pace_level: str, library: Library) -> tuple[Fraction, Fraction, dict[str, Any]]:
    """A BasicMOST or MODAPTS step's codes, by its own module: the exact TMU and basic minutes, and the answer."""
    if not isinstance(codes, str):
        raise CodeError(["codes must be text"])
    if len(codes) > MAX_CODES_TEXT:
        raise CodeError([f"codes are longer than {MAX_CODES_TEXT} characters"])
    try:
        if system == "BasicMOST":
            basic, answer = basic_most.evaluate(codes, pace_level, library)
            tmu = Fraction(int(answer["tmu_sum"]))
        else:
            tmu, basic, answer = modapts.evaluate(codes, pace_level, library)
    except basic_most.MostError as exc:
        raise CodeError(exc.errors) from None
    except modapts.ModaptsError as exc:
        raise CodeError(exc.errors, exc.missing) from None
    # A figure past the file's limits is refused, by the figure rule's value where it is rounded (app/gsd.py).
    within_limits(gsd.rounded(tmu, "tmu"), gsd.rounded(basic, "minutes"))
    return tmu, basic, answer


def _evaluate_gsd(pairs: list[tuple[int, str]], pace_level: str, library: Library, speed_term: Any,
                  sewing: Any) -> tuple[Fraction, Fraction, dict[str, Any]]:
    """A GSD step's codes: each sewing code a burst (app/gsd.py), each other code looked up in the GSD library. Its
    figures are worked out exact and given by the figure rule (app/gsd.py, FIGURE_RULE); `inexact` says when one was
    rounded."""
    errors: list[str] = []
    bursts: list[tuple[int, str, tuple[Fraction, str, str]]] = []
    looked_up = [(count, code) for count, code in pairs if not reads_as_sewing(code)]
    for count, code in pairs:
        if reads_as_sewing(code):
            parsed, refused = gsd.parse_code(code)
            errors.extend(refused)
            if parsed is not None:
                bursts.append((count, code, parsed))
    inputs = None
    if bursts or sewing is not None or any(reads_as_sewing(code) for _, code in pairs):
        if speed_term not in gsd.SPEED_TERMS:
            errors.append(f"speed term {show(speed_term)} is not one of {', '.join(gsd.SPEED_TERMS)}")
        inputs, refused = gsd.read_inputs(sewing)
        errors.extend(refused)
    missing: list[str] = []
    if looked_up:
        if library is None:
            errors.append("no GSD library is loaded: load one first")
        else:
            table = library["codes"]
            missing = list(dict.fromkeys(code for _, code in looked_up if code not in table))
            errors.extend(f"{show(code)}: not in the GSD library {show(library['name'])} {show(library['version'])}"
                          for _, code in looked_up if code not in table)
    if errors:
        raise CodeError(errors, missing)
    per_tmu = time_base.minutes_per_tmu(pace_level)
    table = library["codes"] if library is not None and looked_up else {}
    items = [(count, code, Fraction(table[code])) for count, code in looked_up]
    worked = [(count, code, gsd.burst(parsed, inputs, speed_term)) for count, code, parsed in bursts] if inputs else []
    total = sum((count * each for count, _, each in items), Fraction(0)) + sum(
        (count * figures["tmu"] for count, _, figures in worked), Fraction(0))
    basic = total * per_tmu
    shown_bursts = [{"code": code, "count": count, **gsd.shown(figures),
                     "tmu_total": gsd.figure(count * figures["tmu"], "tmu"),
                     "minutes": gsd.figure(figures["tmu"] * per_tmu, "minutes")} for count, code, figures in worked]
    inexact = (any(gsd.has_inexact(figures) or not gsd.is_exact(figures["tmu"] * per_tmu) for *_, figures in worked)
               or not gsd.is_exact(total) or not gsd.is_exact(basic))
    within_limits(gsd.rounded(total, "tmu"), gsd.rounded(basic, "minutes"))
    return total, basic, {
        "system": "GSD",
        "pace_level": pace_level,
        "speed_term": speed_term if worked else None,
        "library": {"name": library["name"], "version": library["version"]} if items else None,
        "codes": [{"code": code, "count": count, "tmu_each": gsd.figure(each, "tmu"),
                   "tmu": gsd.figure(count * each, "tmu")}
                  for count, code, each in items],
        "bursts": shown_bursts,
        "tmu_sum": gsd.figure(total, "tmu"),
        "minutes_per_tmu": time_base.text(per_tmu),
        "basic_min": gsd.figure(basic, "minutes"),
        "inexact": inexact,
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
        if "sewing" in op and method != "GSD":
            errors.append(f"{label}: sewing inputs are read only on a GSD step")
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
            if method == "GSD":
                total, exact_basic, answer = _evaluate_gsd(parse(op["codes"]), pace_level, library_for(method),
                                                           settings.get("speed_term"), op.get("sewing"))
            elif method in ("BasicMOST", "MODAPTS"):
                total, exact_basic, answer = _evaluate_most(method, op["codes"], pace_level, library_for(method))
            else:
                answer = evaluate(method, op["codes"], pace_level, library_for(method))
        except CodeError as exc:
            errors.extend(f"{label}: {message}" for message in exc.errors)
            continue
        if method == "GSD":
            # A GSD figure is stored by the figure rule, each from its exact value (app/gsd.py, stored).
            change = {"tmu": gsd.stored(total, "tmu"), "basic_time_min": gsd.stored(exact_basic, "minutes"),
                      "checked": True}
            if answer["library"] is not None:
                change["library"] = answer["library"]
            changes.append((op, change))
            continue
        tmu, basic = _number(answer["tmu_sum"]), _number(answer["basic_min"])
        if tmu is None or basic is None:
            errors.append(f"{label}: the TMU sum or the basic minutes have more digits than the file holds")
            continue
        changes.append((op, {"tmu": tmu, "basic_time_min": basic, "checked": True, "library": answer["library"]}))
    if errors:
        raise SequenceFileError(errors)
    for op, change in changes:
        # A GSD step whose codes needed no library names none.
        op.pop("library", None)
        op.update(change)
