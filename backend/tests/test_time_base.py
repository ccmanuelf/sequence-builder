"""Known answers for the time base (SPEC AC3, Known-answer checks), run on every build.

Sources for the conversion facts:
- MTM100 = 100,000 TMU per hour and BS100 = 2,000 TMU per minute: Scott-Grant, "The difference between BS100 and
  MTM100", https://scott-grant.co.uk/wp-content/uploads/2020/04/BS100-and-MTM100.pdf (retrieved 2026-12-10).
- 100,000 TMU = 1 h, so 1 TMU = 0.0006 min: MTM Association, MTM-SD data card,
  https://mtm.org/fileadmin/user_upload/MTM-SD_BW_datacard_2019_EN.pdf (retrieved 2026-12-10).
The app holds only minutes per TMU at each file level; seconds, hours, other BSI levels and restating are worked
out here from it. Every figure is compared exactly, as a fraction, unless its tolerance says how many places it is shown to.
"""

from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

import pytest

from app.time_base import NoLevel, minutes, minutes_per_tmu, text

# The app holds one factor per file level, minutes per TMU (app/time_base.py). Every other figure a known answer
# needs is worked out here from those factors, so each known answer runs against the app's own constants.
PER_TMU_MTM100 = minutes_per_tmu("MTM100")
PER_TMU_BSI100 = minutes_per_tmu("BSI100")


def seconds_from_tmu(tmu: Fraction | Decimal | int) -> Fraction:
    """(TMU) × (minutes per TMU at MTM100) × (60)."""
    return Fraction(tmu) * PER_TMU_MTM100 * 60


def tmu_from_seconds(seconds: Fraction | Decimal | int) -> Fraction:
    """(seconds) ÷ ((minutes per TMU at MTM100) × (60))."""
    return Fraction(seconds) / (PER_TMU_MTM100 * 60)


def bsi_minutes_per_tmu(level: int) -> Fraction:
    """Minutes per TMU at BSI level L: (minutes per TMU at BSI 100) × (100) ÷ (L)."""
    return PER_TMU_BSI100 * 100 / level


def restate(time: Fraction | Decimal | int, level_from: int, level_to: int) -> Fraction:
    """A time at level A restated at level B: (time) × (A) ÷ (B)."""
    return Fraction(time) * level_from / level_to


def places(value: Fraction, n: int) -> Decimal:
    """A figure shown to n places, rounded half up, for a known answer whose tolerance is n places."""
    return (Decimal(value.numerator) / Decimal(value.denominator)).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)


def test_kt01_tmu_to_seconds() -> None:
    # KT-01: 130 TMU = 4.68 s and 135.8 TMU = 4.8888 s, worked from the MTM-SD data card's 1 TMU = 0.0006 min
    # (0.0006 × 60 = 0.036 s per TMU). Exact.
    assert seconds_from_tmu(130) == Fraction("4.68")
    assert seconds_from_tmu(Decimal("135.8")) == Fraction("4.8888")


def test_kt02_one_tmu_in_minutes_and_hours() -> None:
    # KT-02: 1 TMU = 0.0006 min, from 100,000 TMU = 1 h (MTM-SD data card); 0.0006 ÷ 60 = 0.00001 h. Exact.
    assert PER_TMU_MTM100 == Fraction("0.0006")
    assert PER_TMU_MTM100 / 60 == Fraction("0.00001")
    assert minutes(1, "MTM100") == Fraction("0.0006")


def test_kt03_seconds_to_tmu_and_back_to_minutes() -> None:
    # KT-03: 24.6 s = 683.333… TMU, which is 0.41 min, worked from the MTM-SD data card's 1 TMU = 0.0006 min. Exact,
    # as fractions.
    tmu = tmu_from_seconds(Decimal("24.6"))
    assert tmu == Fraction(2050, 3)
    assert places(tmu, 3) == Decimal("683.333")
    assert minutes(tmu, "MTM100") == Fraction("0.41")


def test_kt04_tmu_to_minutes_at_mtm100() -> None:
    # KT-04: 792.54 TMU = 0.475524 min at MTM100, worked from the MTM-SD data card's 1 TMU = 0.0006 min. Exact.
    assert minutes(Decimal("792.54"), "MTM100") == Fraction("0.475524")
    assert text(minutes(Decimal("792.54"), "MTM100")) == "0.475524"


def test_kt05_one_time_at_three_levels() -> None:
    # KT-05 (SPEC Known-answer checks): 311 TMU = 0.18660 min at MTM100, 0.15550 at BSI 100, 0.20733 at BSI 75,
    # exact to 5 places (Scott-Grant). MTM100 and BSI 100 are exact; BSI 75 never ends, so it is shown to 5 places.
    assert minutes(311, "MTM100") == Fraction("0.1866")
    assert minutes(311, "BSI100") == Fraction("0.1555")
    at_75 = 311 * bsi_minutes_per_tmu(75)
    assert at_75 == Fraction(311, 1500)
    assert places(at_75, 5) == Decimal("0.20733")


def test_kt06_scale_relations() -> None:
    # KT-06 (Scott-Grant: BS100 = 2,000 TMU per minute, so TMU per minute = 20 × BSI): 20 × 75 = 1,500 TMU/min,
    # exact; 120,000/3,600 = 33.333 TMU/s, to 3 places (MTM120, 120,000 TMU per hour, from MTM100's 100,000).
    assert 1 / bsi_minutes_per_tmu(75) == 1500
    assert 1 / PER_TMU_BSI100 == 2000
    mtm120_tmu_per_second = Fraction(120, 100) / (PER_TMU_MTM100 * 60)
    assert mtm120_tmu_per_second == Fraction(120_000, 3_600)
    assert places(mtm120_tmu_per_second, 3) == Decimal("33.333")
    # MTM120 is BSI 100: the same TMU per minute, 33.333… × 60 = 2,000.
    assert mtm120_tmu_per_second * 60 == 1 / PER_TMU_BSI100


def test_kt07_a_time_restated_at_another_level() -> None:
    # KT-07: 0.1555 min at BSI 100 restated at BSI 75 = 0.20733 min, to 5 places (Scott-Grant); the same figure as
    # 311 TMU worked out at BSI 75 directly.
    restated = restate(Decimal("0.1555"), 100, 75)
    assert places(restated, 5) == Decimal("0.20733")
    assert restated == 311 * bsi_minutes_per_tmu(75)


def test_the_two_file_levels() -> None:
    # MTM100 is 60 ÷ 100,000 minutes per TMU; BSI 100 is 1 ÷ (20 × 100) = 1/2000 (Scott-Grant).
    assert PER_TMU_MTM100 == Fraction(60, 100_000)
    assert PER_TMU_BSI100 == Fraction(1, 2000)
    assert bsi_minutes_per_tmu(75) == Fraction(1, 1500)


def test_a_level_a_file_cannot_name_gives_no_figure() -> None:
    # Only MTM100 and BSI100 are file levels; BSI 75 is worked out only in these tests, for the known answers.
    for level in ("BSI75", "MTM120", "", None):
        with pytest.raises(NoLevel):
            minutes_per_tmu(level)  # type: ignore[arg-type]


def test_text_is_exact_and_refuses_a_decimal_that_never_ends() -> None:
    assert text(Fraction("0.1866")) == "0.1866"
    assert text(Fraction(2000)) == "2000"
    assert text(Fraction(1, 10**30)) == "0." + "0" * 29 + "1"
    with pytest.raises(ValueError):
        text(Fraction(311, 1500))
