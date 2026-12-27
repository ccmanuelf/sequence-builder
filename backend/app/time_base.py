"""The time base of the predetermined time systems: minutes per TMU at a file's pace level (SPEC S3, AC3).

Every figure is an exact fraction; nothing here is rounded. Shown as decimal text, a figure must end (0.0006, not
0.000666...); one that does not end raises instead of being cut.

    minutes per TMU at MTM100  = (60) ÷ (100,000)            100,000 TMU per hour
    minutes per TMU at BSI 100 = (1) ÷ ((20) × (100))        2,000 TMU per minute
    basic minutes              = (TMU) × (minutes per TMU)

A sequence file's settings.pace_level is MTM100 (the default) or BSI100, the level coded steps use.

Sources: MTM100 = 100,000 TMU per hour and BS100 = 2,000 TMU per minute, Scott-Grant, "The difference between BS100
and MTM100", https://scott-grant.co.uk/wp-content/uploads/2020/04/BS100-and-MTM100.pdf (retrieved 2026-12-10);
100,000 TMU = 1 h, MTM Association, MTM-SD data card,
https://mtm.org/fileadmin/user_upload/MTM-SD_BW_datacard_2019_EN.pdf (retrieved 2026-12-10).
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

TMU_PER_HOUR = 100_000
MINUTES_PER_TMU = Fraction(60, TMU_PER_HOUR)
BSI100_TMU_PER_MINUTE = 20 * 100

# The pace levels a sequence file can name (format v1, settings.pace_level), with their minutes per TMU.
PER_TMU = {"MTM100": MINUTES_PER_TMU, "BSI100": Fraction(1, BSI100_TMU_PER_MINUTE)}
PACE_LEVELS = tuple(PER_TMU)


class NoLevel(ValueError):
    """The pace level is not one a sequence file can name."""


def minutes_per_tmu(pace_level: str) -> Fraction:
    """Minutes per TMU at a file's pace level: MTM100 or BSI100."""
    try:
        return PER_TMU[pace_level]
    except (KeyError, TypeError):
        raise NoLevel(f"no pace level {pace_level!r}: a file names MTM100 or BSI100") from None


def minutes(tmu: Fraction | Decimal | int, pace_level: str) -> Fraction:
    """Basic minutes for a TMU figure at a file's pace level: (TMU) × (minutes per TMU)."""
    return Fraction(tmu) * minutes_per_tmu(pace_level)


def to_decimal(value: Fraction) -> Decimal:
    """The fraction as an exact decimal; one whose decimal never ends raises."""
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise ValueError(f"{value} has no exact decimal")
    places = max(twos, fives)
    # Built from text, which Decimal takes exactly, whatever its context's precision.
    return Decimal(f"{value.numerator * 10**places // value.denominator}E-{places}")


def text(value: Fraction) -> str:
    """The exact value as plain decimal text: every digit, no trailing zeros, never an exponent."""
    shown = format(to_decimal(value), "f")
    if "." in shown:
        shown = shown.rstrip("0").rstrip(".")
    return "0" if shown == "-0" else shown
