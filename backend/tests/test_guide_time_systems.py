"""The User Guide's time-system examples are tests (CLAUDE.md › User Guide).

Each worked example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run
through the backend code the page shows (app/codes.py and app/time_base.py). The first example's opening sentence
gives the library (each code and its TMU), the codes and the pace level; the second example names its own pace level
and uses the same step. Every number after the opening sentence must be the backend's figure, in order: each code's
count and TMU, the TMU sum, the time base's constants for the level, minutes per TMU, then the TMU sum, minutes per TMU
and the basic minutes. So changing the guide or the code alone fails here.
"""

import json
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from app import time_base
from app.codes import evaluate

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
PAIR = re.compile(r"\b([A-Z]{2})\s+(\d+(?:[.,]\d+)?)\s+TMU\b")
# The constants each level's formula shows, and what they give: (60) ÷ (100000), and (1) ÷ ((20) × (100)).
CONSTANTS = {"MTM100": [60, 100_000], "BSI100": [1, 20, 100]}


def section(language: str) -> dict:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["timeSystems"]


def decimal(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=\.)\s+", text)


def level_of(sentence: str) -> str:
    said = [level for level, words in (("MTM100", "MTM100"), ("BSI100", "BSI 100")) if words in sentence]
    assert len(said) == 1, f"the example names {said or 'no'} pace level"
    return said[0]


def step_of(text: str) -> tuple[dict, str]:
    """The library and the codes, from the first example's opening sentence."""
    opening = sentences(text)[0]
    pairs = PAIR.findall(opening)
    codes = re.findall(r'"([^"]+)"', opening)
    assert pairs and len(codes) == 1, opening
    return {"name": "Guide example", "version": "1", "codes": {code: decimal(tmu) for code, tmu in pairs}}, codes[0]


def expected(answer: dict) -> list[Decimal]:
    shown = []
    for item in answer["codes"]:
        shown += [Decimal(item["count"]), Decimal(item["tmu_each"])] if item["count"] > 1 else [Decimal(item["tmu_each"])]
    per_tmu, total = Decimal(answer["minutes_per_tmu"]), Decimal(answer["tmu_sum"])
    return [*shown, total, *map(Decimal, CONSTANTS[answer["pace_level"]]), per_tmu, total, per_tmu,
            Decimal(answer["basic_min"])]


def matches(text: str, library: dict, codes: str) -> bool:
    level = level_of(sentences(text)[0])
    found = [decimal(n) for n in NUMBER.findall(" ".join(sentences(text)[1:]))]
    return found == expected(evaluate("MTM-SD", codes, level, library))


EXAMPLES = [(language, key) for language in ("en", "es") for key in ("exampleMtm", "exampleBsi")]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_each_time_system_example_is_what_the_backend_works_out(language: str, key: str) -> None:
    library, codes = step_of(section(language)["exampleMtm"])
    assert matches(section(language)[key], library, codes), section(language)[key]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_an_altered_example_fails(language: str, key: str) -> None:
    library, codes = step_of(section(language)["exampleMtm"])
    text = section(language)[key]
    last = NUMBER.findall(text)[-1]
    altered = text[:text.rindex(last)] + last + "1" + text[text.rindex(last) + len(last):]
    assert not matches(altered, library, codes), altered
    # A changed code value in the opening sentence fails too: the guide and the backend part ways.
    if key == "exampleMtm":
        changed_library, _ = step_of(text.replace("299", "298", 1))
        assert not matches(text, changed_library, codes)


def test_the_constants_are_the_time_bases() -> None:
    # MTM100: (60) ÷ (100,000) min per TMU; BSI 100: (1) ÷ ((20) × (100)) (Scott-Grant, SPEC Known-answer checks).
    assert Fraction(CONSTANTS["MTM100"][0], CONSTANTS["MTM100"][1]) == time_base.minutes_per_tmu("MTM100")
    one, twenty, level = CONSTANTS["BSI100"]
    assert Fraction(one, twenty * level) == time_base.minutes_per_tmu("BSI100")


def test_the_examples_are_the_spec_known_answers() -> None:
    # SPEC.md › Known-answer checks: 311 TMU at MTM100 and BSI 100 give 0.18660 and 0.15550 min, exact to 5 places
    # (Scott-Grant). The example's code values are made up so that they add up to 311.
    for language in ("en", "es"):
        for key, basic in (("exampleMtm", "0.1866"), ("exampleBsi", "0.1555")):
            numbers = [decimal(n) for n in NUMBER.findall(section(language)[key])]
            assert Decimal(311) in numbers and numbers[-1] == Decimal(basic), (language, key)
