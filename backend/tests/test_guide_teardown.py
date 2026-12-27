"""The User Guide's teardown example is a test (CLAUDE.md › User Guide).

The example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run through the code
the teardown route uses (app/teardowns.py, figures, which takes the GSD codes evaluation of app/codes.py and the
starter step's allowance factor of app/allowances.py). Its inputs are the numbers it opens with (the length in inches,
the stitches per inch, the RPM, the starter step's SMV, the pace level's 100 and the personal and fatigue percentage),
the guide and stop letters it names and the starter step it quotes, found by name in the starter library the app ships
(app/builtin_lists.py), whose SMV must be the one the example gives. Every number after them, in order, must be the
backend's. So changing the guide or the code alone fails here.

The seam's figures are made up, to illustrate, as the example says (SPEC.md's known-answer table holds no GSD row);
the handling's SMV is the shipped starter step's. They are
worked by hand in backend/tests/test_teardowns.py.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app import builtin_lists, gsd, teardowns

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
LETTERS = {"en": (r"guide ([NLMH])", r"stop ([ABC])"), "es": (r"guía ([NLMH])", r"paro ([ABC])")}
STARTER = {step["key"]: step for step in builtin_lists.SEED[builtin_lists.STARTER]["steps"]}


def example(language: str) -> str:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["teardown"][
        "example"]


def numbers(text: str) -> list[Decimal]:
    return [Decimal(found.replace(",", ".")) for found in NUMBER.findall(text)]


def matches(text: str, language: str) -> bool:
    found = numbers(text)
    length, density, rpm, smv, pace, personal = found[:6]
    guide = re.search(LETTERS[language][0], text)
    stop = re.search(LETTERS[language][1], text)
    named = [step for step in STARTER.values() if f'"{step[language]}"' in text]
    if guide is None or stop is None or len(named) != 1 or pace != 100 or Decimal(str(named[0]["smv"])) != smv:
        return False
    settings = {"pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
                "personal_fatigue_percent": float(personal),
                "machine_delay_percent": 5}
    seam = {"length": {"value": float(length), "unit": "in"}, "rpm": float(rpm), "stitches_per_length": float(density),
            "guide": guide.group(1), "stop": stop.group(1), "handling": [{"from": "starter", "key": named[0]["key"]}]}
    answer = teardowns.figures(seam, settings, None, STARTER)
    if answer["errors"]:
        return False
    [burst] = answer["gsd"]["bursts"]
    [starter] = answer["starter"]
    expected = [length, density, rpm, smv, Decimal(100), personal,
                # Code S20MA, then MST, the sewing term, TMU, GSD minutes, the handling and the basic minutes.
                length, density, rpm, Decimal(gsd.time_base.text(gsd.BURST_MINUTES_PER_TMU)), Decimal(burst["mst"]),
                Decimal(burst["mst"]), length, Decimal(burst["guide_factor"]), Decimal(burst["speed"]["factor"]),
                Decimal(burst["sewing_term"]), Decimal(burst["sewing_term"]), Decimal(burst["start_stop_tmu"]),
                Decimal(burst["stop_tmu"]), Decimal(burst["tmu"]), Decimal(answer["gsd"]["tmu_sum"]),
                Decimal(answer["gsd"]["minutes_per_tmu"]), Decimal(answer["gsd_basic_min"]), smv,
                Decimal(starter["allowance_factor"]), Decimal(starter["basic_min"]), Decimal(answer["gsd_basic_min"]),
                Decimal(starter["basic_min"]), Decimal(answer["basic_min"])]
    return found == expected


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_teardown_example_is_what_the_backend_works_out(language: str) -> None:
    assert matches(example(language), language), example(language)


def altered(text: str) -> str:
    last = NUMBER.findall(text)[-1]
    at = text.rindex(last)
    return text[:at] + last + "1" + text[at + len(last):]


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(language: str) -> None:
    text = example(language)
    assert not matches(altered(text), language)
    # Another stop letter adds other TMU, so the rest of the example no longer holds.
    assert not matches(re.sub(LETTERS[language][1], lambda m: m.group(0)[:-1] + "C", text), language)
    # Another length changes every figure after it.
    assert not matches(text.replace("20 in", "21 in", 1), language)
