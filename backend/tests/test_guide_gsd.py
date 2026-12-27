"""The User Guide's GSD examples are tests (CLAUDE.md › User Guide).

Each worked example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run
through the backend code the page shows (app/codes.py and app/gsd.py). An example's opening sentence gives the code (in
quotes), the stitch density (per inch or per cm), the RPM, the speed term and the pace level; an example that names no
code is "the first step" again, with its own speed term. Every number after the opening sentence must be the backend's
figure, in order: the MST formula's inputs and result; the speed term with its band edge, or the rate of feed (to the
places the guide writes it, after "about"), 445 and the speed term; the sewing term's parts and result; the TMU's parts
and result; then the TMU, minutes per TMU and the basic minutes. So changing the guide or the code alone fails here.

The examples' figures are worked from the formula (labelled so in tests/test_gsd_api.py, K1 and K5's band edge), with
the formula's sources in app/gsd.py.
"""

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from app.codes import evaluate

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
WORDS = {
    "en": {"in": "stitches per inch", "cm": "stitches per cm", "banded": "banded by RPM", "fast": "high-speed factor",
           "about": "about"},
    "es": {"in": "puntadas por pulgada", "cm": "puntadas por cm", "banded": "por bandas de RPM",
           "fast": "factor de alta velocidad", "about": "unos"},
}
KEYS = ("exampleBanded", "exampleEdge", "exampleFast")


def section(language: str) -> dict:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["gsd"]


def decimal(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=\.)\s+", text)


def step_of(language: str, opening: str, first: dict | None) -> dict:
    """The step an example's opening sentence describes, or the first example's step with this one's speed term."""
    words = WORDS[language]
    speed = [mode for mode, said in (("banded_rpm", words["banded"]), ("high_speed_factor", words["fast"]))
             if said in opening]
    assert len(speed) == 1, opening
    codes = re.findall(r'"([^"]+)"', opening)
    if not codes:
        assert first is not None, opening
        return {**first, "speed_term": speed[0]}
    units = [unit for unit in ("in", "cm") if re.search(rf"\d\s+{words[unit]}", opening)]
    density = re.search(rf"(\d+(?:[.,]\d+)?)\s+{words[units[0]]}", opening) if len(units) == 1 else None
    rpm = re.search(r"(\d+(?:[.,]\d+)?)\s+RPM", opening)
    levels = [level for level, said in (("MTM100", "MTM100"), ("BSI100", "BSI 100")) if said in opening]
    assert len(codes) == 1 and density and rpm and len(levels) == 1, opening
    return {"codes": codes[0], "pace_level": levels[0], "speed_term": speed[0],
            "sewing": {"rpm": float(decimal(rpm.group(1))), "stitches_per_length": float(decimal(density.group(1))),
                       "length_unit": units[0]}}


def expected(answer: dict, about: list[int]) -> list[Decimal]:
    """The figures the example must show, in order. `about` gives, for a rate of feed, the places the guide wrote."""
    burst = answer["bursts"][0]
    speed = burst["speed"]
    shown: list[Decimal] = []
    if speed["mode"] == "banded_rpm":
        edge = speed["band_below"] if speed["band_from"] == "0" else speed["band_from"]
        shown += [Decimal(burst["stitches_per_length"]), Decimal(burst["rpm"]), Decimal("0.0006"), Decimal(burst["mst"]),
                  Decimal(speed["factor"]), Decimal(edge)]
    else:
        feed = Decimal(speed["rate_of_feed"]).quantize(Decimal(1).scaleb(-about[0]), rounding=ROUND_HALF_UP)
        shown += [feed, Decimal(speed["feed_limit"]), Decimal(speed["factor"])]
    shown += [Decimal(burst["mst"]), Decimal(burst["length"]), Decimal(burst["guide_factor"]), Decimal(speed["factor"]),
              Decimal(burst["sewing_term"])]
    shown += [Decimal(burst["sewing_term"]), Decimal(burst["start_stop_tmu"]), Decimal(burst["stop_tmu"]),
              Decimal(burst["tmu"])]
    shown += [Decimal(answer["tmu_sum"]), Decimal(answer["minutes_per_tmu"]), Decimal(answer["basic_min"])]
    return shown


def matches(language: str, text: str, step: dict) -> bool:
    rest = " ".join(sentences(text)[1:])
    found = [decimal(n) for n in NUMBER.findall(rest)]
    about = [len(n.replace(",", ".").partition(".")[2])
             for n in re.findall(rf"{WORDS[language]['about']}\s+(\d+(?:[.,]\d+)?)", rest)]
    answer = evaluate("GSD", step["codes"], step["pace_level"], None, step["speed_term"], step["sewing"])
    return found == expected(answer, about)


def steps(language: str) -> dict[str, dict]:
    first = None
    found = {}
    for key in KEYS:
        found[key] = step_of(language, sentences(section(language)[key])[0], first)
        first = first or found[key]
    return found


EXAMPLES = [(language, key) for language in ("en", "es") for key in KEYS]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_each_gsd_example_is_what_the_backend_works_out(language: str, key: str) -> None:
    assert matches(language, section(language)[key], steps(language)[key]), section(language)[key]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_an_altered_gsd_example_fails(language: str, key: str) -> None:
    text = section(language)[key]
    last = NUMBER.findall(text)[-1]
    altered = text[:text.rindex(last)] + last + "1" + text[text.rindex(last) + len(last):]
    assert not matches(language, altered, steps(language)[key]), altered
    # A changed input in the opening sentence fails too: the guide and the backend part ways.
    if key != "exampleFast":
        changed = dict(steps(language)[key])
        changed["sewing"] = {**changed["sewing"], "rpm": changed["sewing"]["rpm"] + 1}
        assert not matches(language, text, changed)


def test_the_examples_are_k1_and_k5s_band_edge() -> None:
    # K1 (tests/test_gsd_api.py, worked from the formula): S4MA, 15 st/in, 2000 RPM: 77.6 TMU banded, 77 with the
    # high-speed factor. K5's band edge, the edge example: S1.25MC, 10 st/in, 5000 RPM, in the band from 5000:
    # ((5.0) × (1.08)) + (37) = 42.4 TMU.
    for language in ("en", "es"):
        for key, tmu in (("exampleBanded", "77.6"), ("exampleFast", "77"), ("exampleEdge", "42.4")):
            numbers = [decimal(n) for n in NUMBER.findall(section(language)[key])]
            assert Decimal(tmu) in numbers, (language, key)
