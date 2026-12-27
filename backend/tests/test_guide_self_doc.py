"""The User Guide's Self-doc examples are tests (CLAUDE.md › User Guide).

Each worked example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run
through the backend code the study route uses (app/studies.py, figures). Every number in the example, in order, must be
the backend's: in the first, the 11 marks are the inputs, then the readings they give, the spread check's figures as
the study screen writes them (frontend/src/locales, study.requiredLine) and the basic minutes at the rating the example
names, read from the page's own rating words; in the second, the readings are the inputs (marked from 0), then the
spread check's figures and the cycles the app offers. So changing the guide or the code alone fails here.

The figures are worked by hand in backend/tests/test_studies.py; the spread rule's source is cited in app/studies.py.
"""

import json
import re
from decimal import Decimal
from fractions import Fraction
from itertools import accumulate
from pathlib import Path

import pytest

from app import studies

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def messages(language: str) -> dict:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))


def numbers(text: str) -> list[Decimal]:
    return [Decimal(found.replace(",", ".")) for found in NUMBER.findall(text)]


def rating_named(text: str, words: dict[str, str]) -> str:
    said = [rating for rating, word in words.items() if re.search(rf"\b{re.escape(word.lower())}\b", text.lower())]
    assert len(said) == 1, f"the example names {said or 'no'} rating"
    return said[0]


def spread_numbers(answer: dict) -> list[Decimal]:
    """The spread line's numbers in its order: 40, N, Σx², Σx, Σx, Σx, N'; then N, which N' is compared with."""
    spread = answer["spread"]
    return [Decimal(spread["factor"]), Decimal(spread["n"]), Decimal(spread["sum_of_squares"]),
            *[Decimal(spread["sum"])] * 3, Decimal(spread["required"]), Decimal(spread["n"])]


def even_matches(text: str, words: dict[str, str]) -> bool:
    found = numbers(text)
    marks = [Fraction(value) for value in found[:11]]
    rating = rating_named(text, words)
    answer = studies.figures(10, marks, rating, {})
    basic = answer["basic"]
    expected = [*found[:11], Decimal(len(answer["readings"])),
                *[Decimal(row["seconds"]) for row in answer["readings"]], *spread_numbers(answer),
                Decimal(studies.RATINGS[rating]), Decimal(basic["rated_sum"]), Decimal(basic["rated_sum"]),
                Decimal(basic["n"]), Decimal(60), Decimal(basic["basic_min"])]
    return answer["spread"]["wide"] is False and found == expected


def wide_matches(text: str) -> bool:
    found = numbers(text)
    marks = [Fraction(0), *accumulate(Fraction(value) for value in found[:10])]
    answer = studies.figures(10, marks, studies.DEFAULT_RATING, {})
    expected = [*[Decimal(row["seconds"]) for row in answer["readings"]], *spread_numbers(answer),
                Decimal(answer["spread"]["offer_cycles"])]
    return answer["spread"]["wide"] is True and found == expected


def section(language: str) -> dict:
    return messages(language)["guide"]["sections"]["selfDoc"]


def words(language: str) -> dict[str, str]:
    return messages(language)["study"]["ratingWord"]


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_marks_example_is_what_the_backend_works_out(language: str) -> None:
    assert even_matches(section(language)["exampleEven"], words(language)), section(language)["exampleEven"]


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_wide_spread_example_is_what_the_backend_works_out(language: str) -> None:
    assert wide_matches(section(language)["exampleWide"]), section(language)["exampleWide"]


def altered(text: str) -> str:
    last = NUMBER.findall(text)[-1]
    at = text.rindex(last)
    return text[:at] + last + "1" + text[at + len(last):]


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(language: str) -> None:
    assert not even_matches(altered(section(language)["exampleEven"]), words(language))
    assert not wide_matches(altered(section(language)["exampleWide"]))
    # A changed mark changes the readings, so the rest of the example no longer holds.
    even = section(language)["exampleEven"]
    assert not even_matches(even.replace("61", "62", 1), words(language))
    # Another rating word gives other basic minutes.
    fast, slow = words(language)["fast"].lower(), words(language)["slow"].lower()
    assert not even_matches(re.sub(rf"\b{fast}\b", slow, even, flags=re.IGNORECASE), words(language))


def test_the_page_writes_the_spread_line_the_examples_follow() -> None:
    # The study screen's line (study.requiredLine) puts the figures in the order spread_numbers reads them.
    for language in ("en", "es"):
        line = messages(language)["study"]["requiredLine"]
        assert re.findall(r"\{(\w+)\}", line) == ["factor", "n", "squares", "sum", "sum", "sum", "required"]
