"""The User Guide's lists example is a test (CLAUDE.md › User Guide).

The example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and checked against
the starter library's version 1 as the backend serves it over HTTP: each study is named by its first author, in the
order the backend lists them, then its step count and the sum of its steps' times, and for the second study the total
it prints. The first study's printed total equals its sum ("as it prints"). These are the SPEC's known answers: 6.840
SMV for 19 operations (Rahman, Baten, Hoque and Mahmud, 2023) and 16.08 summed, 16.06 printed, for 31 (Aziz and
Parvin, 2019). Changing the guide or the starter library alone fails here.
"""

import http.client
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
YEAR = re.compile(r"\(\d{4}\)")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def example(language: str) -> str:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["lists"]["example"]


def studies(server: tuple[str, int]) -> list[dict]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        connection.request("GET", "/api/lists/starter_steps/versions/1")
        response = connection.getresponse()
        assert response.status == 200
        return json.loads(response.read())["studies"]
    finally:
        connection.close()


def matches(text: str, found: list[dict]) -> bool:
    first, second = found
    authors = [study["citation"].split()[0].rstrip(",") for study in found]
    places = [text.find(author) for author in authors]
    numbers = [Decimal(n.replace(",", ".")) for n in NUMBER.findall(YEAR.sub("", text))]
    return (-1 not in places and places == sorted(places)
            and first["printed_total"] == first["published_sum"]
            and numbers == [Decimal(first["steps"]), Decimal(first["published_sum"]), Decimal(second["steps"]),
                            Decimal(second["published_sum"]), Decimal(second["printed_total"])])


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_example_is_what_the_backend_serves(server: tuple[str, int], language: str) -> None:
    assert matches(example(language), studies(server)), example(language)


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(server: tuple[str, int], language: str) -> None:
    text = example(language)
    found = studies(server)
    for old, new in (("19", "18"), ("16.08" if language == "en" else "16,08", "16.07"), ("Aziz", "Azız")):
        altered = text.replace(old, new, 1)
        assert altered != text
        assert not matches(altered, found), altered
    # A changed starter library fails too.
    changed = [dict(found[0], published_sum="6.841"), found[1]]
    assert not matches(text, changed)
