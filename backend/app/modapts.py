"""MODAPTS: a step's codes worked out into MODs, TMU and basic minutes (SPEC S3, AC3).

A MODAPTS step's codes are written one after another, with or without spaces: "M2G1L1W50M2P0", "M3G3L3W43 M7P2". Each
code is capital letters and then a whole number with no leading zero, and its MODs are that whole number: W50 is 50
MODs and M2 is 2, never its digits added (W50 is not 5). Each code must be in the chart, the newest MODAPTS library
loaded (app/libraries.py), a closed list; a code not there is refused, naming it, and a code not in that form ("m3",
"M02", "G" with no number), and anything else that does not read as a code, are refused, naming it and the form.

    MODs          = the MODs of every code, added
    seconds       = (MODs) × (0.129)                                 1 MOD = 0.129 s
    TMU per MOD   = (0.129) over (0.036)                             0.036 s per TMU, from the time base: 100,000 TMU = 1 h
    TMU           = (MODs) × (TMU per MOD)
    basic minutes = (TMU) × (minutes per TMU at the file's pace level)    (app/time_base.py)

At MTM100 that is (MODs) × (0.00215) minutes. How the app applies the file's pace level to MODs, through their TMU, at
0.129 s per MOD over 0.036 s per TMU, so that a MODAPTS step and an MTM step at the same TMU give the same minutes at
each pace level, is the app's rule, decided with the owner on 2026-12-27, not a published one; the MOD figure itself
comes from the sources below. It is reversible here: evaluate works out the basic minutes from the TMU, and is the one
place to change it. A MOD rate with an allowance inside it is never used: the allowances are added on afterwards, once
(app/allowances.py).

TMU per MOD, 43/12, has a decimal that never ends, so a figure worked from it is shown and stored by the figure rule
(app/gsd.py, FIGURE_RULE): exact when its decimal ends, else rounded half up from its exact value, minutes to 5 places
and TMU to 2. MODs and seconds always end. The answer's `inexact` is true only when a figure the math view shows, the
TMU sum or the basic minutes, is rounded: 12 MODs are exactly 43 TMU, so their answer is exact although 43/12 is not.

Sources (retrieved 2026-12-10): 1 MOD = 0.129 s and 0.00215 min, Caganić K. (2021), Sveučilište u Zagrebu, Table 3,
https://repozitorij.ttf.unizg.hr/islandora/object/ttf:1034/datastream/PDF/view; "Each mod is 0.129 seconds", QI Macros,
MODAPTS Template, https://www.qimacros.com/quality-tools/MODAPTS-template-excel/.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

from app import gsd, time_base
from app.libraries import show

SECONDS_PER_MOD = Fraction(129, 1000)
# Seconds per TMU at MTM100, from the time base: (minutes per TMU) × (60) = 0.036.
SECONDS_PER_TMU = time_base.MINUTES_PER_TMU * 60
TMU_PER_MOD = SECONDS_PER_MOD / SECONDS_PER_TMU
CODE = re.compile(r"([A-Za-z]+)([0-9]*)")
FORM = "a MODAPTS code is capital letters and then a whole number with no leading zero, as in M2 or W50"
# The form a code must have: what CODE reads is refused, naming FORM, unless it is this.
CODE_FORM = re.compile(r"[A-Z]+(?:0|[1-9][0-9]*)")


class ModaptsError(ValueError):
    def __init__(self, errors: list[str], missing: list[str] | None = None):
        self.errors = errors
        self.missing = missing or []
        super().__init__("; ".join(errors))


def parse(codes: str) -> list[tuple[str, int]]:
    """Each code and its MODs, in the order typed. Refuses a code with no number, a code not in the form (lowercase
    letters, a leading zero), and anything that is not a code, naming each."""
    found: list[tuple[str, int]] = []
    errors: list[str] = []
    i = 0
    while i < len(codes):
        if codes[i].isspace():
            i += 1
            continue
        code = CODE.match(codes, i)
        if code is None:
            stray = re.compile(r"[^A-Za-z\s]+").match(codes, i)
            assert stray is not None
            errors.append(f"{show(stray.group(0))}: {FORM}")
            i = stray.end()
            continue
        letters, number = code.groups()
        if number == "":
            errors.append(f"{show(code.group(0))}: no number: {FORM}")
        elif not CODE_FORM.fullmatch(code.group(0)):
            errors.append(f"{show(code.group(0))}: {FORM}")
        else:
            found.append((code.group(0), int(number)))
        i = code.end()
    if errors:
        raise ModaptsError(errors)
    if not found:
        raise ModaptsError(["no codes: a step timed by MODAPTS needs its codes"])
    return found


def evaluate(codes: str, pace_level: str, library: dict[str, Any] | None) -> tuple[Fraction, Fraction, dict[str, Any]]:
    """The codes' MODs, seconds, TMU and basic minutes at the pace level: the exact TMU and minutes, and the answer as
    the API gives it, by the figure rule."""
    pairs = parse(codes)
    if library is None:
        raise ModaptsError(["no MODAPTS library is loaded: load one first"])
    chart = library["codes"]
    missing = list(dict.fromkeys(code for code, _ in pairs if code not in chart))
    if missing:
        raise ModaptsError([f"{show(code)}: not in the MODAPTS chart {show(library['name'])} {show(library['version'])}"
                            for code in missing], missing)
    mods = sum(value for _, value in pairs)
    tmu = mods * TMU_PER_MOD
    per_tmu = time_base.minutes_per_tmu(pace_level)
    basic = tmu * per_tmu
    return tmu, basic, {
        "system": "MODAPTS",
        "pace_level": pace_level,
        "library": {"name": library["name"], "version": library["version"]},
        "codes": [],
        "mods": [{"code": code, "mods": str(value)} for code, value in pairs],
        "mods_sum": str(mods),
        "seconds_per_mod": time_base.text(SECONDS_PER_MOD),
        "seconds": time_base.text(mods * SECONDS_PER_MOD),
        "seconds_per_tmu": time_base.text(SECONDS_PER_TMU),
        "tmu_per_mod": gsd.figure(TMU_PER_MOD, "tmu"),
        "tmu_sum": gsd.figure(tmu, "tmu"),
        "minutes_per_tmu": time_base.text(per_tmu),
        "basic_min": gsd.figure(basic, "minutes"),
        # Only a figure shown and rounded: TMU per MOD is in the answer, but the math view writes it out as 0.129 s per
        # MOD over 0.036 s per TMU, never the rounded 3.58.
        "inexact": not gsd.is_exact(tmu) or not gsd.is_exact(basic),
    }
