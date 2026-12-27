"""The User Guide's Anatomy reveal example is a test (CLAUDE.md › User Guide).

The example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run through the code
a parts map's figures go through (app/anatomy.py, figures, which takes each starter step's basic minutes from
app/builtin_lists.py, starter_basic_minutes). Its inputs are the numbers it opens with (the two starter steps' SMVs, and
the personal and fatigue and machine delay percentages) and the two starter steps it quotes, found by name in the
starter library the app ships, whose SMVs must be the ones the example gives; those SMVs are the first sample study's
(SPEC D4, its source in SPEC.md's known answers). Every number after them, in order, must be the backend's. So changing
the guide or the code alone fails here.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app import anatomy, builtin_lists

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
STARTER = {step["key"]: step for step in builtin_lists.SEED[builtin_lists.STARTER]["steps"]}


def example(language: str) -> str:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["anatomy"][
        "example"]


def numbers(text: str) -> list[Decimal]:
    return [Decimal(found.replace(",", ".")) for found in NUMBER.findall(text)]


def matches(text: str, language: str) -> bool:
    found = numbers(text)
    first, second, personal, machine = found[:4]
    named = sorted((text.index(f'"{step[language]}"'), step) for step in STARTER.values()
                   if f'"{step[language]}"' in text)
    if len(named) != 2:
        return False
    steps = [step for _, step in named]
    if [Decimal(str(step["smv"])) for step in steps] != [first, second]:
        return False
    settings = {"pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
                "personal_fatigue_percent": float(personal), "machine_delay_percent": float(machine)}
    options = anatomy.options(STARTER, {})
    part = {"picks": [f"starter:{step['key']}" for step in steps]}
    answer = anatomy.figures(part, settings, STARTER, {}, {option["id"]: option for option in options})
    if answer["errors"]:
        return False
    expected = [first, second, personal, machine]
    for step, figure in zip(steps, answer["picks"], strict=True):
        # The SMV ÷ its allowance factor written out: (1) + (personal ÷ 100), plus (machine ÷ 100) on a machine step.
        terms = [Decimal(1), personal / 100] + ([machine / 100] if step["kind"] == "machine_held" else [])
        if sum(terms) != Decimal(figure["allowance_factor"]):
            return False
        expected += [Decimal(figure["smv"]), *terms, Decimal(figure["basic_min"])]
    expected += [Decimal(figure["basic_min"]) for figure in answer["picks"]] + [Decimal(answer["basic_min"])]
    return found == expected


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_anatomy_example_is_what_the_backend_works_out(language: str) -> None:
    assert matches(example(language), language), example(language)


def altered(text: str) -> str:
    last = NUMBER.findall(text)[-1]
    at = text.rindex(last)
    return text[:at] + last + "1" + text[at + len(last):]


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(language: str) -> None:
    text = example(language)
    assert not matches(altered(text), language)
    # Another machine delay changes the machine step's factor, so the rest of the example no longer holds.
    assert not matches(re.sub(r"\b5 ?%", "6%", text, count=1), language)
    # Another SMV is no longer the starter library's.
    assert not matches(text.replace("0.389" if language == "en" else "0,389", "0.39" if language == "en" else "0,39", 1),
                       language)
