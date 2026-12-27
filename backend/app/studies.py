"""The line-mode Self-doc study (SPEC S4, AC5): readings from playback marks, the spread check, the rating and basic
time.

A study times one step of a product version from a video the line leader recorded with the phone's own camera. On
playback the user marks each cycle start; the last mark ends the last cycle, so a study of N cycles takes N + 1 marks,
and its readings are the gaps between them, in seconds. The fixed count is 10 cycles by default (SPEC D7).

The spread check. When the readings spread widely, the app warns without blocking and offers more cycles or approval
tagged "wide spread" (SPEC D7). The test is the number of observations a time study needs for 95% confidence and ±5%
accuracy:

    N' = ((40 × √((N × Σx²) − (Σx × Σx))) ÷ (Σx))²

where N is the number of readings taken and x each reading; the data are enough when N' is not above N, and when N' > N
more observations are needed. 40 is k ÷ s, with k = 2 for 95% confidence and s = 0.05 for 5% accuracy. Sources (public,
retrieved 2026-12-27): Novitasari D. et al., "Time Study Analysis on Rice Milling Process at Rice Milling Unit (RMU)
'Teaching Industry' Unsoed", Jurnal Keteknikan Pertanian 13(2), 2025, pp. 211-226, Equation 5 and §3.2,
https://doi.org/10.19028/jtep.013.2.211-226 (https://journal.ipb.ac.id/index.php/jtep/article/download/60623/30811);
Marcella S. and Widjajati E.P., Journal of Applied Science, Engineering, Technology, and Education 6(1), 2024,
https://ascijournal.eu/index.php/asci/article/download/2698/1811/ (the same test, written with k = 2 and s = 0.05).
Squaring the quotient removes the root: N' = 1600 × ((N × Σx²) − (Σx × Σx)) ÷ (Σx × Σx), worked out here exactly.
The cycles the app offers are the smallest whole number not below N' (the agent's call, 2026-12-27: a count of cycles
is whole, and fewer than N' would still fall short; reversible in `cycles_to_offer`).

The rating (SPEC D6): one per study, slow, normal or fast, read as 90, 100 or 110, normal by default; a single cycle
may carry its own. Basic time is the mean of the readings, each at its rating ÷ 100:

    rated sum = Σ((reading) × ((rating) ÷ (100)))      basic minutes = (((rated sum) ÷ (N)) ÷ (60))

Every figure is worked out exact and shown and stored by the figure rule (app/gsd.py, FIGURE_RULE).
"""

from __future__ import annotations

import json
import math
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

from app import gsd

# The rating words and the figures they are read as (SPEC D6), normal by default.
RATINGS = {"slow": 90, "normal": 100, "fast": 110}
DEFAULT_RATING = "normal"
# The fixed count of cycles, 10 by default (SPEC D7). The count is raised for more cycles, never set below the default
# (the agent's call, 2026-12-27, reversible here); at most the format's limit on readings (format v1, readings).
DEFAULT_CYCLES = 10
MIN_CYCLES = DEFAULT_CYCLES
MAX_CYCLES = 10000
# k ÷ s for 95% confidence (k = 2) and ±5% accuracy (s = 0.05): the sources in the module's notes.
SPREAD_FACTOR = 40
CONFIDENCE_PERCENT = 95
ACCURACY_PERCENT = 5
# A mark is a time in the video, in seconds; a study's video is never longer than this (one day).
MAX_MARK_SECONDS = 86400


class StudyError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _exact(value: Any) -> Fraction:
    """A number the page sent, as the exact decimal it wrote."""
    return Fraction(Decimal(repr(value)) if isinstance(value, float) else Decimal(value))


def check_cycles(cycles: Any) -> int:
    if isinstance(cycles, bool) or not isinstance(cycles, int):
        raise StudyError(["cycles: must be a whole number"])
    if not MIN_CYCLES <= cycles <= MAX_CYCLES:
        raise StudyError([f"cycles: {cycles} is outside {MIN_CYCLES} to {MAX_CYCLES}"])
    return cycles


def check_marks(marks: Any, cycles: int) -> list[Fraction]:
    """The marks as exact seconds: each a number from 0 up, after the one before it, and at most cycles + 1 of them."""
    if not isinstance(marks, list):
        raise StudyError(["marks: must be a list of times in seconds"])
    if len(marks) > cycles + 1:
        raise StudyError([f"marks: {cycles} cycles take {cycles + 1} marks, the last one ending cycle {cycles}; "
                          f"{len(marks)} were sent"])
    found: list[Fraction] = []
    for i, mark in enumerate(marks, start=1):
        if isinstance(mark, bool) or not isinstance(mark, (int, float)) or not math.isfinite(mark):
            raise StudyError([f"mark {i}: must be a time in seconds"])
        try:
            value = _exact(mark)
        except InvalidOperation as exc:
            raise StudyError([f"mark {i}: must be a time in seconds"]) from exc
        if not 0 <= value <= MAX_MARK_SECONDS:
            raise StudyError([f"mark {i}: {mark} s is outside 0 to {MAX_MARK_SECONDS} s"])
        if found and value <= found[-1]:
            raise StudyError([f"mark {i}: {mark} s is not after mark {i - 1}"])
        found.append(value)
    return found


def check_ratings(rating: Any, cycle_ratings: Any, cycles: int) -> tuple[str, dict[int, str]]:
    """The study's rating and the cycles rated apart, by cycle number from 1."""
    if rating not in RATINGS:
        raise StudyError([f"rating: must be one of {', '.join(RATINGS)}"])
    if not isinstance(cycle_ratings, dict):
        raise StudyError(["cycle_ratings: must map a cycle number to a rating"])
    found: dict[int, str] = {}
    for key, value in cycle_ratings.items():
        if not (isinstance(key, str) and key.isdigit() and not key.startswith("0")) or not 1 <= int(key) <= cycles:
            raise StudyError([f"cycle_ratings: {_show(key)} is not a cycle of this study (1 to {cycles})"])
        if value not in RATINGS:
            raise StudyError([f"cycle {key}: its rating must be one of {', '.join(RATINGS)}"])
        found[int(key)] = value
    return rating, found


def _show(value: Any) -> str:
    """A value the page sent, as a message may show it: escaped and cut to 20 characters."""
    text = value if isinstance(value, str) else repr(value)
    return json.dumps(text[:20], ensure_ascii=True)[1:-1] + ("..." if len(text) > 20 else "")


def readings(marks: list[Fraction]) -> list[Fraction]:
    """The gaps between the marks, in seconds: reading i is mark i + 1 less mark i."""
    return [after - before for before, after in zip(marks, marks[1:], strict=False)]


def required(values: list[Fraction]) -> Fraction:
    """N' for these readings: 1600 × ((N × Σx²) − (Σx × Σx)) ÷ (Σx × Σx), the square of the sources' quotient."""
    total = sum(values, Fraction(0))
    squares = sum((x * x for x in values), Fraction(0))
    return Fraction(SPREAD_FACTOR * SPREAD_FACTOR) * (len(values) * squares - total * total) / (total * total)


def cycles_to_offer(needed: Fraction) -> int:
    """The whole cycles that reach N': the smallest whole number not below it, within the count's limits."""
    return min(MAX_CYCLES, max(MIN_CYCLES, math.ceil(needed)))


def rating_of(cycle: int, rating: str, cycle_ratings: dict[int, str]) -> int:
    return RATINGS[cycle_ratings.get(cycle, rating)]


def figures(cycles: int, marks: list[Fraction], rating: str, cycle_ratings: dict[int, str]) -> dict[str, Any]:
    """What the study shows: each reading, and once every cycle is marked the spread check and the basic time."""
    found = readings(marks)
    answer: dict[str, Any] = {
        "marks_needed": cycles + 1,
        "readings": [{"cycle": i, "seconds": gsd.figure(x, "other"), "minutes": gsd.figure(x / 60, "minutes"),
                      "rating": rating_of(i, rating, cycle_ratings), "rated_apart": i in cycle_ratings}
                     for i, x in enumerate(found, start=1)],
        "complete": len(found) == cycles,
        "spread": None,
        "basic": None,
    }
    if not answer["complete"]:
        return answer
    total = sum(found, Fraction(0))
    squares = sum((x * x for x in found), Fraction(0))
    needed = required(found)
    wide = needed > len(found)
    answer["spread"] = {
        "factor": SPREAD_FACTOR, "confidence_percent": CONFIDENCE_PERCENT, "accuracy_percent": ACCURACY_PERCENT,
        "n": len(found), "sum": gsd.figure(total, "other"), "sum_of_squares": gsd.figure(squares, "other"),
        "required": gsd.figure(needed, "other"), "wide": wide,
        "offer_cycles": cycles_to_offer(needed) if wide else None,
    }
    rated = sum((x * Fraction(rating_of(i, rating, cycle_ratings), 100) for i, x in enumerate(found, start=1)),
                Fraction(0))
    basic = rated / len(found) / 60
    answer["basic"] = {"rated_sum": gsd.figure(rated, "other"), "n": len(found), "basic_min": gsd.figure(basic, "minutes"),
                       "stored": gsd.stored(basic, "minutes")}
    return answer


def timed_step(op: dict[str, Any], cycles: int, rating: str, cycle_ratings: dict[int, str], basic_stored: float | int,
               wide_spread: bool) -> dict[str, Any]:
    """The step as the approval saves it: timed, its readings counted, its basic minutes from the study, tagged
    measured (format v1, source). What another method left on the step goes."""
    kept = {key: value for key, value in op.items()
            if key not in ("codes", "tmu", "library", "sewing", "checked", "elements", "calculator", "notes")}
    apart = len(cycle_ratings)
    notes = f"Timed by a Self-doc study: {cycles} cycles, rated {rating} ({RATINGS[rating]})"
    if apart:
        notes += f", {apart} cycle{'s' if apart != 1 else ''} rated apart"
    if wide_spread:
        notes += "; wide spread"
    return {**kept, "method": "timed", "readings": cycles, "basic_time_min": basic_stored, "source": "measured",
            "notes": notes}
