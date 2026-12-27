"""The User Guide's imports example is a test (CLAUDE.md › User Guide).

The example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run through the
backend over HTTP: the embroidery calculator's own example hand-off file (tests/fixtures/handoff/) is read by
POST /api/handoff, and the material line whose quantity the example names must be divided by the order's pieces the
example names, giving the quantity per piece the example shows, unit included. Changing the guide or the reader alone
fails here.
"""

import http.client
import json
import re
from pathlib import Path

import pytest

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
FILE = Path(__file__).resolve().parent / "fixtures" / "handoff" / "embroidery-calculator.json"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def example(language: str) -> str:
    sections = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]
    return sections["imports"]["example"]


def read(server: tuple[str, int]) -> dict:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        connection.request("POST", "/api/handoff", body=FILE.read_bytes(), headers={"content-type": "application/json"})
        response = connection.getresponse()
        assert response.status == 200
        return json.loads(response.read())
    finally:
        connection.close()


def matches(text: str, found: dict) -> bool:
    numbers = [n.replace(",", ".") for n in NUMBER.findall(text)]
    if len(numbers) != 5:
        return False
    quantity, pieces, again_quantity, again_pieces, per_piece = numbers
    lines = [line for line in found["material_lines"] if repr(line["quantity"]) == quantity]
    return (len(lines) == 1 and (again_quantity, again_pieces) == (quantity, pieces)
            and lines[0]["divided_by"] == float(pieces) == found["order"]["quantity"]
            and repr(lines[0]["quantity_per_piece"]) == per_piece
            and text.count(f" {lines[0]['unit']} ") == 1 and text.endswith(f" {lines[0]['unit']}."))


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_example_is_what_the_reader_gives(server: tuple[str, int], language: str) -> None:
    assert matches(example(language), read(server)), example(language)


@pytest.mark.parametrize("language", ["en", "es"])
def test_an_altered_example_fails(server: tuple[str, int], language: str) -> None:
    text = example(language)
    found = read(server)
    mark = "." if language == "en" else ","
    for old, new in ((f"0{mark}00214289318843701", f"0{mark}00214289318843702"), ("1500 ", "1200 "),
                     (f"3{mark}214339782655515 lb", f"3{mark}214339782655516 lb"), (" lb.", " g.")):
        altered = text.replace(old, new, 1)
        assert altered != text
        assert not matches(altered, found), altered
    # A changed reader fails too: one that did not divide by the order's pieces.
    undivided = json.loads(json.dumps(found))
    for line in undivided["material_lines"]:
        line["quantity_per_piece"] = line["quantity"]
    assert not matches(text, undivided)
