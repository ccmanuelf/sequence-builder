"""The User Guide's allowance examples are tests (CLAUDE.md › User Guide).

Each worked example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run
through the backend code the page shows (app/allowances.py). The example's first numbers are its inputs; every number
after them, the formula's constants and results included, must be the backend's figure for those inputs, in order,
as an exact decimal. So changing the guide or the code alone fails here. The kind of step is read from the example's
words, using the page's own word for each kind.
"""

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.allowances import minutes

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def messages(language: str) -> dict:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))


def numbers(text: str) -> list[Decimal]:
    return [Decimal(found.replace(",", ".")) for found in NUMBER.findall(text)]


def kind_of(text: str, words: dict[str, str]) -> str:
    said = [kind for kind in ("manual", "machine_held") if re.search(rf"\b{re.escape(words[kind].lower())}\b", text.lower())]
    assert len(said) == 1, f"the example names {said or 'no'} kind of step"
    return said[0]


def run(basic: Decimal, kind: str, personal_fatigue: Decimal, machine_delay: Decimal) -> dict:
    data = {
        "settings": {"allowance_form": "add-on", "personal_fatigue_percent": float(personal_fatigue),
                     "machine_delay_percent": float(machine_delay)},
        "operations": [{"op_id": "S10", "kind": kind, "basic_time_min": float(basic), "time_basis": "per_piece"}],
    }
    return minutes(data)


def expected(answer: dict) -> list[Decimal]:
    """The numbers the example must show, in its order: inputs, then each named step as the math view writes it."""
    step = answer["steps"][0]
    pf, pf_decimal = Decimal(answer["personal_fatigue_percent"]), Decimal(answer["personal_fatigue_decimal"])
    md, md_decimal = Decimal(answer["machine_delay_percent"]), Decimal(answer["machine_delay_decimal"])
    basic, factor, allowed = (Decimal(step[k]) for k in ("basic_min", "allowance_factor", "allowed_min"))
    if step["machine_delay_applies"]:
        return [basic, pf, md, pf, Decimal(100), pf_decimal, md, Decimal(100), md_decimal,
                Decimal(1), pf_decimal, md_decimal, factor, basic, factor, allowed]
    return [basic, pf, pf, Decimal(100), pf_decimal, Decimal(1), pf_decimal, factor, basic, factor, allowed]


EXAMPLES = [(language, key) for language in ("en", "es") for key in ("exampleMachine", "exampleManual")]


def matches(text: str, words: dict[str, str]) -> bool:
    """Whether every number of the example is the backend's, compared as numbers (0.6 and 0.600 are one number)."""
    kind = kind_of(text, words)
    found = numbers(text)
    if kind == "machine_held":
        basic, personal_fatigue, machine_delay = found[:3]
        answers = [run(basic, kind, personal_fatigue, machine_delay)]
    else:
        basic, personal_fatigue = found[:2]
        # A manual step's figures do not depend on the machine delay, so any two give the same numbers.
        answers = [run(basic, kind, personal_fatigue, delay) for delay in (Decimal(0), Decimal(5))]
    return all(found == expected(answer) for answer in answers)


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_each_allowance_example_is_what_the_backend_works_out(language: str, key: str) -> None:
    words = messages(language)["products"]["kindWord"]
    text = messages(language)["guide"]["sections"]["allowances"][key]
    assert matches(text, words), text


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_an_altered_example_fails(language: str, key: str) -> None:
    words = messages(language)["products"]["kindWord"]
    text = messages(language)["guide"]["sections"]["allowances"][key]
    last = NUMBER.findall(text)[-1]
    mark = "," if "," in last else "."
    altered = text[:text.rindex(last)] + last + "1" + text[text.rindex(last) + len(last):]
    assert not matches(altered, words), altered
    # Only padding with zeros leaves the number as it was.
    padded = text[:text.rindex(last)] + last + ("0" if mark in last else f"{mark}0") + text[text.rindex(last) + len(last):]
    assert matches(padded, words), padded


def test_the_examples_are_the_spec_known_answers() -> None:
    # SPEC.md › Known-answer checks: 0.50 basic on a machine step at 15% + 5% gives 0.600; 0.20 manual at 15%, 0.230.
    # Compared as numbers: the SPEC's "0.600 exact" is 0.6, which the guide writes as the page shows it.
    for language in ("en", "es"):
        section = messages(language)["guide"]["sections"]["allowances"]
        assert numbers(section["exampleMachine"])[:3] + numbers(section["exampleMachine"])[-1:] == [
            Decimal("0.5"), Decimal(15), Decimal(5), Decimal("0.600")]
        assert numbers(section["exampleManual"])[:2] + numbers(section["exampleManual"])[-1:] == [
            Decimal("0.2"), Decimal(15), Decimal("0.230")]
