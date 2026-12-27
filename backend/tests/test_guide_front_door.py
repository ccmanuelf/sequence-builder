"""The User Guide's front door and exports examples are tests (CLAUDE.md › User Guide).

Each example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and checked against
the basic t-shirt sample as the backend serves it over HTTP, once the samples are loaded. The front door example: the
sample's allowed minutes per piece, that figure to the places it names, and its slowest steps by the step numbers the
front door shows (its Step column, frontend/src/screens/FrontDoor.vue). The exports example: its
first step's basic minutes, allowance factor and allowed minutes, and its total per piece, read from the CSV export.
The total, 6.840 SMV to 3 places, is the SPEC's known answer for the first study (Rahman, Baten, Hoque and Mahmud,
2023, https://journal.ump.edu.my/ijim/article/download/8955/2955, retrieved 2026-12-26). Changing the guide or the
code alone fails here.
"""

import csv
import http.client
import io
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
YEAR = re.compile(r"\(\d{4}\)")
IDS = re.compile(r"S\d+")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
KEY = "sample-basic-t-shirt"


def example(language: str, section: str) -> str:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"][section]["example"]


def numbers(text: str) -> list[Decimal]:
    return [Decimal(n.replace(",", ".")) for n in NUMBER.findall(IDS.sub("", YEAR.sub("", text)))]


def get(server: tuple[str, int], method: str, path: str, expected: int = 200) -> bytes:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        body = response.read()
        assert response.status == expected, path
        return body
    finally:
        connection.close()


@pytest.fixture(scope="module")
def sample(server: tuple[str, int]) -> tuple[dict, list[list[str]]]:
    """The basic sample's minutes, with each slowest step's number as `slowest_steps`, and its English CSV export's
    rows."""
    get(server, "POST", "/api/samples", 201)
    minutes = json.loads(get(server, "GET", f"/api/products/{KEY}/versions/1/minutes"))
    file = json.loads(get(server, "GET", f"/api/products/{KEY}/versions/1"))
    step_of = {op["op_id"]: op["step"] for op in file["operations"]}
    minutes["slowest_steps"] = [step_of[op_id] for op_id in minutes["slowest"]]
    rows = list(csv.reader(io.StringIO(get(server, "GET", f"/api/products/{KEY}/versions/1/export/csv?lang=en")
                                       .decode("utf-8-sig"))))
    return minutes, rows


def front_door_matches(text: str, minutes: dict) -> bool:
    found = numbers(text)
    if len(found) < 3:
        return False
    total, rounded, places, *steps = found
    allowed = Decimal(minutes["per_piece_total"]["allowed_min"])
    return (total == allowed and places == int(places)
            and rounded == allowed.quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_UP)
            and not IDS.findall(text) and steps == [Decimal(n) for n in minutes["slowest_steps"]])


def exports_matches(text: str, rows: list[list[str]]) -> bool:
    first = next(row for row in rows if len(row) > 1 and row[1] == "S10")
    total = next(row for row in rows if row and row[0] == "Total per piece")
    return (IDS.findall(text) == ["S10"]
            and numbers(text) == [Decimal(first[7]), Decimal(first[8]), Decimal(first[9]), Decimal(total[7]),
                                  Decimal(total[9])])


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_front_door_example_is_what_the_backend_serves(sample: tuple, language: str) -> None:
    text = example(language, "frontDoor")
    assert front_door_matches(text, sample[0]), text


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_exports_example_is_what_the_csv_export_writes(sample: tuple, language: str) -> None:
    text = example(language, "exports")
    assert exports_matches(text, sample[1]), text


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(sample: tuple, language: str) -> None:
    minutes, rows = sample
    mark = "." if language == "en" else ","
    front = example(language, "frontDoor")
    for old, new in ((f"6{mark}8400025", f"6{mark}8400026"), (f"6{mark}840 ", f"6{mark}841 "), (" 110", " 100"),
                     (" 110", " S110")):
        altered = front.replace(old, new, 1)
        assert altered != front
        assert not front_door_matches(altered, minutes), altered
    exports = example(language, "exports")
    for old, new in ((f"0{mark}23304", f"0{mark}23305"), (f"1{mark}15", f"1{mark}2"), (f"5{mark}75877", f"5{mark}75878")):
        altered = exports.replace(old, new, 1)
        assert altered != exports
        assert not exports_matches(altered, rows), altered
    # A changed backend answer fails too.
    assert not front_door_matches(front, dict(minutes, slowest_steps=[70, 120]))
