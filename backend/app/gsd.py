"""The GSD sewing formula and its speed term, per sewing burst (SPEC S3, S5, Expectations).

A step whose method is GSD carries sewing codes in its codes line, written S<length><guide><stop>: S8MA, S1.25MC,
S13.5LC. The length is a number above 0, written with a point, in the step's length unit; the guide is N, L, M or H;
the stop is A, B or C. The step carries its sewing inputs, `sewing` in the file: the machine's RPM, the stitch density
and its length unit, stitches per inch with inches or stitches per cm with cm. The unit has no default: the user picks
it. A sewing code's length comes from the code, never from a description.

Per burst, exact (fractions, nothing rounded):

    MST                = (stitch density) ÷ ((RPM) × (0.0006))                       TMU per unit of length
    sewing term        = (MST) × (length) × (guide factor) × (speed term)
    TMU                = (sewing term) + (17) + (stop)                               start and stop once per burst

    guide factor: N 1.0, L 1.1, M 1.2, H 1.4, on the sewing term only.  stop: A 0, B 9, C 20 TMU, once per burst.

The speed term comes from the file's settings.speed_term:

    banded_rpm (the default)  1.01 below 3000 RPM, 1.03 from 3000 to below 5000, 1.08 from 5000 to below 7000,
                              1.10 from 7000 (each band's lower edge belongs to it)
    high_speed_factor         rate of feed = (RPM) ÷ (stitches per cm), in cm per minute
                              MST per cm   = (stitches per cm) ÷ ((RPM) × (0.0006))
                              speed term   = (((4.5) − (MST per cm))²) ÷ (100) + (1)  when the rate of feed is above 445,
                                             else 1
    stitches per cm = (stitches per inch) ÷ (2.54) for a density per inch.

MST per cm, inside the high-speed factor: the factor's 4.5 is read as TMU per cm, so the MST it is taken from is per cm
whatever the step's unit. This is the app's reading, decided with the owner on 2026-12-27; Ren's paper prints the
factor with no unit for its MST and works no example with it.

The figure rule (FIGURE_RULE below), the app's rule decided with the owner on 2026-12-27: every figure is worked out
exact. One whose decimal ends is shown with every digit, trailing zeros dropped. One whose decimal never ends is shown
and stored rounded half up, minutes to 5 places and TMU to 2, always from the exact value: a figure is never worked out
from another one's rounded value.

Sources (public, retrieved 2026-12-10): Ren L., "Study on Standard Time of Garment Sewing Based on GSD", ESSAEME 2016,
Atlantis Press, pp. 87-92, https://www.atlantis-press.com/article/25860186.pdf (the burst's form, T = (MST × HSF × GT
× CM) + 17 + P; the guide additions 0, 10, 20 and 40%; the stops 0, 9 and 20 TMU; HSF = ((4.5 − MST)²) ÷ 100 + 1 above
445 cm/min, else 1). Thao P.T. et al., "Designing Software to Analyze Sewing Process of Industrial Knitted Products",
Computer Systems Science and Engineering 44(2), 2023,
https://cdn.techscience.cn/ueditor/files/csse/TSP_CSSE-44-2/TSP_CSSE_26502/TSP_CSSE_26502.pdf (guide factors 1.0, 1.1,
1.2, 1.4; stops 0, 9, 20 TMU; the speed factor by RPM band, Table 4, 1.01, 1.03, 1.08, 1.1, whose code takes the first
band as below 3000; time = (l × m) × (Hn × Hc) ÷ (n × 0.0006) + α + 17). Sarkar P., "Secret Behind Calculation of
Machine Time in SAM", Online Clothing Study, https://www.onlineclothingstudy.com/2011/12/secret-behind-calculation-of-machine.html
(machine time divided by 0.0006 for TMU; 17 TMU for start and stop). The banded speed term as the default and the
high-speed factor as the switch: the owner's decision of Dec 26 (SPEC › Expectations).
"""

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app import time_base
from app.allowances import exact, text
from app.libraries import show

GUIDES = {"N": Fraction(1), "L": Fraction(11, 10), "M": Fraction(6, 5), "H": Fraction(7, 5)}
STOPS = {"A": Fraction(0), "B": Fraction(9), "C": Fraction(20)}
START_STOP_TMU = Fraction(17)
# Minutes per TMU inside the burst: 100,000 TMU per hour (the time base's MTM100 figure, 0.0006).
BURST_MINUTES_PER_TMU = time_base.MINUTES_PER_TMU
CM_PER_INCH = Fraction(254, 100)
FEED_LIMIT = Fraction(445)
HSF_BASE = Fraction(9, 2)
HSF_DIVISOR = Fraction(100)
# Each band: its lower edge (inclusive), the next band's lower edge (None for the last) and its factor.
BANDS = ((Fraction(0), Fraction(3000), Fraction(101, 100)), (Fraction(3000), Fraction(5000), Fraction(103, 100)),
         (Fraction(5000), Fraction(7000), Fraction(108, 100)), (Fraction(7000), None, Fraction(110, 100)))
SPEED_TERMS = ("banded_rpm", "high_speed_factor")
LENGTH_UNITS = ("in", "cm")
# The format's limits (format/sequence-v1.schema.json, operation.sewing) and a sewing code's length limit, which is the
# thread seam length's.
MAX_RPM = 20_000
MAX_DENSITY = 100
MAX_LENGTH = 100_000
LENGTH = re.compile(r"[0-9]{1,6}(?:\.[0-9]{1,6})?")
FORM = "a sewing code is S, its length, a guide letter (N, L, M or H) and a stop letter (A, B or C), as in S8MA"


# The figure rule, decided with the owner on 2026-12-27: the places a figure whose decimal never ends is rounded to,
# half up, from its exact value, by what it measures. Minutes and TMU are the rule's own; the speed term's other
# figures (the factor, stitches per cm, the rate of feed) are neither, and take the finer places, 5.
MINUTE_PLACES = 5
TMU_PLACES = 2
OTHER_PLACES = 5
FIGURE_RULE = {"minutes": MINUTE_PLACES, "tmu": TMU_PLACES, "other": OTHER_PLACES}
# A burst's figures in TMU (MST and MST per cm are TMU per unit of length); every other one there is "other".
TMU_FIGURES = frozenset({"mst", "mst_per_cm", "sewing_term", "start_stop_tmu", "stop_tmu", "tmu"})


def is_exact(value: Fraction) -> bool:
    """Whether the value has a decimal that ends."""
    try:
        time_base.to_decimal(value)
    except ValueError:
        return False
    return True


def rounded(value: Fraction, kind: str) -> Decimal:
    """The figure rule: the exact value when its decimal ends, else the exact value rounded half up to the places of
    its kind (minutes, tmu or other)."""
    if is_exact(value):
        return time_base.to_decimal(value)
    places = FIGURE_RULE[kind]
    scaled = abs(value) * 10**places
    whole = int(scaled + Fraction(1, 2))  # half up, on the size; the sign is put back after
    return Decimal(f"{-whole if value < 0 else whole}E-{places}")


def figure(value: Fraction, kind: str) -> str:
    """The value as decimal text by the figure rule: every digit when its decimal ends (no trailing zeros), else
    rounded half up to its kind's places, written out with no exponent."""
    return text(rounded(value, kind))


def stored(value: Fraction, kind: str) -> int | float:
    """The value as the file stores it: a whole number as one; a decimal that ends as the nearest double, as before;
    one that never ends as its figure-rule value."""
    if value.denominator == 1:
        return value.numerator
    return float(rounded(value, kind)) if not is_exact(value) else float(value)


def parse_code(code: str) -> tuple[tuple[Fraction, str, str] | None, list[str]]:
    """A sewing code's length, guide and stop, or the reasons it is refused, each naming the code."""
    found = re.fullmatch(r"S([-+0-9.,]*)(.*)", code, re.DOTALL)
    assert found is not None, code
    length_text, letters = found.groups()
    if len(letters) != 2:
        return None, [f"{show(code)}: {FORM}"]
    guide, stop = letters
    errors = []
    length = None
    if length_text == "":
        errors.append(f"{show(code)}: no length: {FORM}")
    elif not LENGTH.fullmatch(length_text):
        errors.append(f"{show(code)}: the length {show(length_text)} must be a number above 0 written with a point, "
                      f"as in 1.25")
    else:
        length = Fraction(length_text)
        if length == 0:
            errors.append(f"{show(code)}: the length must be above 0")
        elif length > MAX_LENGTH:
            errors.append(f"{show(code)}: the length must be at most {MAX_LENGTH}")
    if guide not in GUIDES:
        errors.append(f"{show(code)}: the guide {show(guide)} is not N, L, M or H")
    if stop not in STOPS:
        errors.append(f"{show(code)}: the stop {show(stop)} is not A, B or C")
    if errors:
        return None, errors
    assert length is not None
    return (length, guide, stop), []


def _number(value: Any) -> Fraction | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Fraction(exact(value))


def read_inputs(sewing: Any) -> tuple[tuple[Fraction, Fraction, str] | None, list[str]]:
    """The step's RPM, stitch density and length unit, or the reasons they are refused."""
    if sewing is None:
        sewing = {}
    if not isinstance(sewing, dict):
        return None, ["the sewing inputs must be RPM, stitch density and length unit"]
    errors = [f"sewing: {show(key)} is not a sewing input" for key in sorted(set(sewing) - {
        "rpm", "stitches_per_length", "length_unit"})]
    rpm = _number(sewing.get("rpm"))
    if "rpm" not in sewing:
        errors.append("a sewing code needs the step's RPM")
    elif rpm is None:
        errors.append(f"RPM {show(sewing['rpm'])} must be a number")
    elif rpm <= 0:
        errors.append(f"RPM {show(sewing['rpm'])} must be above 0")
    elif rpm > MAX_RPM:
        errors.append(f"RPM {show(sewing['rpm'])} must be at most {MAX_RPM}")
    density = _number(sewing.get("stitches_per_length"))
    if "stitches_per_length" not in sewing:
        errors.append("a sewing code needs the step's stitch density")
    elif density is None:
        errors.append(f"the stitch density {show(sewing['stitches_per_length'])} must be a number")
    elif density <= 0:
        errors.append(f"the stitch density {show(sewing['stitches_per_length'])} must be above 0")
    elif density > MAX_DENSITY:
        errors.append(f"the stitch density {show(sewing['stitches_per_length'])} must be at most {MAX_DENSITY}")
    unit = sewing.get("length_unit")
    if "length_unit" not in sewing:
        errors.append("a sewing code needs the step's length unit: stitches per inch with inches (in), or stitches "
                      "per cm with cm")
    elif unit not in LENGTH_UNITS:
        errors.append(f"the length unit {show(unit)} is not in or cm")
    if errors:
        return None, errors
    assert rpm is not None and density is not None
    return (rpm, density, unit), []


def speed_term(mode: str, rpm: Fraction, stitches_per_cm: Fraction) -> dict[str, Any]:
    """The speed term and how it was found: the RPM band, or the rate of feed against 445 cm per minute."""
    if mode == "banded_rpm":
        for low, below, factor in BANDS:
            if rpm >= low and (below is None or rpm < below):
                return {"mode": mode, "band_from": low, "band_below": below, "factor": factor}
        raise AssertionError(rpm)
    feed = rpm / stitches_per_cm
    mst_per_cm = stitches_per_cm / (rpm * BURST_MINUTES_PER_TMU)
    above = feed > FEED_LIMIT
    factor = (HSF_BASE - mst_per_cm) ** 2 / HSF_DIVISOR + 1 if above else Fraction(1)
    return {"mode": mode, "stitches_per_cm": stitches_per_cm, "rate_of_feed": feed, "feed_limit": FEED_LIMIT,
            "above_limit": above, "mst_per_cm": mst_per_cm, "factor": factor}


def burst(code: tuple[Fraction, str, str], inputs: tuple[Fraction, Fraction, str], mode: str) -> dict[str, Any]:
    """One sewing burst's figures, exact."""
    length, guide, stop = code
    rpm, density, unit = inputs
    mst = density / (rpm * BURST_MINUTES_PER_TMU)
    per_cm = density if unit == "cm" else density / CM_PER_INCH
    speed = speed_term(mode, rpm, per_cm)
    sewing = mst * length * GUIDES[guide] * speed["factor"]
    return {"length": length, "unit": unit, "guide": guide, "guide_factor": GUIDES[guide], "stop": stop,
            "stop_tmu": STOPS[stop], "rpm": rpm, "stitches_per_length": density, "mst": mst, "speed": speed,
            "sewing_term": sewing, "start_stop_tmu": START_STOP_TMU, "tmu": sewing + START_STOP_TMU + STOPS[stop]}


def shown(value: Any, kind: str = "other") -> Any:
    """A burst's figures as the API gives them: every fraction as decimal text by the figure rule, a TMU figure at
    TMU places and every other at the other places (TMU_FIGURES), the rest as it is."""
    if isinstance(value, Fraction):
        return figure(value, kind)
    if isinstance(value, dict):
        return {key: shown(item, "tmu" if key in TMU_FIGURES else "other") for key, item in value.items()}
    return value


def has_inexact(value: Any) -> bool:
    """Whether any fraction in the figures has no decimal that ends, so it is shown rounded by the figure rule."""
    if isinstance(value, Fraction):
        return not is_exact(value)
    if isinstance(value, dict):
        return any(has_inexact(item) for item in value.values())
    return False
