"""The User Guide's BasicMOST and MODAPTS examples are tests (CLAUDE.md › User Guide).

Each worked example is read from the guide's own text, in both languages (frontend/src/locales/*.json), and run
through the backend code the page shows (app/codes.py, app/basic_most.py and app/modapts.py). The opening sentence
gives the library (a BasicMOST model's name and letters, or the MODAPTS chart's codes), the codes (in quotes) and the
pace level. Every number after it must be the backend's figure, in order. So changing the guide or the code alone fails
here.

BasicMOST: each index value, the index sum, the index sum again and 10, the TMU, the time base's constants, minutes per
TMU, then the TMU, minutes per TMU and the basic minutes. MODAPTS: each code's MODs, the MOD sum; the MOD sum and 0.129,
the seconds; the MOD sum, 0.129, 0.036 and the TMU; the time base's constants and minutes per TMU; then the TMU,
minutes per TMU and the basic minutes.

The examples are KT-08 (the SPEC's known answer, worked from the formula: Mazareinezhad, Sekkay and Imbeau (2025),
Discover Applied Sciences 7:356, §1.1) and KT-15 (worked from 0.129 s per MOD, Caganić K. (2021), Table 3), as
tests/test_most_api.py labels them.
"""

import json
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from app.codes import evaluate

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
MODEL = {"en": re.compile(r"the model ([^,]+), ((?:[A-Z] )*[A-Z]),"),
         "es": re.compile(r"el modelo ([^,]+), ((?:[A-Z] )*[A-Z]),")}
CHART = {"en": re.compile(r"holds ((?:[A-Z]+\d+(?:, | and ))*[A-Z]+\d+),"),
         "es": re.compile(r"tiene ((?:[A-Z]+\d+(?:, | y ))*[A-Z]+\d+),")}
CONSTANTS = {"MTM100": [60, 100_000], "BSI100": [1, 20, 100]}


def section(language: str) -> dict:
    return json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))["guide"]["sections"]["mostModapts"]


def decimal(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=\.)\s+(?=[A-ZÁÉÍÓÚ])", text)


def opening(language: str, key: str) -> tuple[str, dict, str, str]:
    """The system, the library, the codes and the pace level the example's opening sentence gives."""
    first = sentences(section(language)[key])[0]
    codes = re.findall(r'"([^"]+)"', first)
    levels = [level for level, said in (("MTM100", "MTM100"), ("BSI100", "BSI 100")) if said in first]
    assert len(codes) == 1 and len(levels) == 1, first
    model = MODEL[language].search(first)
    if model:
        # The index scale is a fixture for the arithmetic, not a shipped table: 0 and the index values the row uses.
        scale = sorted({0, *(int(value) for value in re.findall(r"[A-Z](\d+)", codes[0]))})
        library = {"name": "Guide example", "version": "1", "codes": {}, "index_scale": scale,
                   "models": [(model.group(1), tuple(model.group(2).split()))]}
        return "BasicMOST", library, codes[0], levels[0]
    chart = CHART[language].search(first)
    assert chart, first
    names = re.findall(r"[A-Z]+\d+", chart.group(1))
    library = {"name": "Guide example", "version": "1", "codes": {code: Decimal(re.sub(r"[A-Z]", "", code))
                                                                  for code in names}}
    return "MODAPTS", library, codes[0], levels[0]


def leaves(parts: list[dict]) -> list[Decimal]:
    found: list[Decimal] = []
    for part in parts:
        found += [Decimal(part["frequency"]), *leaves(part["parts"])] if "parts" in part else [Decimal(part["index"])]
    return found


def expected(answer: dict) -> list[Decimal]:
    level = [*map(Decimal, CONSTANTS[answer["pace_level"]]), Decimal(answer["minutes_per_tmu"])]
    tmu, per_tmu, basic = Decimal(answer["tmu_sum"]), Decimal(answer["minutes_per_tmu"]), Decimal(answer["basic_min"])
    if answer["system"] == "BasicMOST":
        total = Decimal(answer["index_sum"])
        return [*leaves(answer["parts"]), total, total, Decimal(answer["tmu_per_index"]), tmu, *level, tmu, per_tmu,
                basic]
    mods, per_mod = Decimal(answer["mods_sum"]), Decimal(answer["seconds_per_mod"])
    return [*(Decimal(item["mods"]) for item in answer["mods"]), mods, mods, per_mod, Decimal(answer["seconds"]),
            mods, per_mod, Decimal(answer["seconds_per_tmu"]), tmu, *level, tmu, per_tmu, basic]


def matches(text: str, system: str, library: dict, codes: str, level: str) -> bool:
    found = [decimal(n) for n in NUMBER.findall(" ".join(sentences(text)[1:]))]
    return found == expected(evaluate(system, codes, level, library))


EXAMPLES = [(language, key) for language in ("en", "es") for key in ("exampleMost", "exampleModapts")]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_each_example_is_what_the_backend_works_out(language: str, key: str) -> None:
    assert matches(section(language)[key], *opening(language, key)), section(language)[key]


@pytest.mark.parametrize(("language", "key"), EXAMPLES)
def test_an_altered_example_fails(language: str, key: str) -> None:
    text = section(language)[key]
    last = NUMBER.findall(text)[-1]
    altered = text[:text.rindex(last)] + last + "1" + text[text.rindex(last) + len(last):]
    assert not matches(altered, *opening(language, key)), altered
    # A changed code in the opening sentence fails too: the guide and the backend part ways.
    system, library, codes, level = opening(language, key)
    changed = codes.replace("A16", "A10", 1) if system == "BasicMOST" else codes.replace("M2", "M3", 1)
    if system == "MODAPTS":
        library["codes"]["M3"] = Decimal(3)
    else:
        library["index_scale"] = sorted({*library["index_scale"], 10})
    assert changed != codes
    assert not matches(text, system, library, changed, level)


def test_the_examples_are_kt08_and_kt15() -> None:
    # KT-08: A1 B0 G1 A16 B6 P1 A16 = 41 × 10 = 410 TMU, 0.246 min at MTM100. KT-15: M3G1M2P2A4 = 12 MOD = 1.548 s =
    # 43 TMU, which is 0.0258 min at MTM100; 0.129 s per MOD over 0.036 s per TMU is 43/12 TMU per MOD.
    assert Fraction(129, 1000) / Fraction(36, 1000) == Fraction(43, 12)
    for language in ("en", "es"):
        for key, figures in (("exampleMost", ("41", "410", "0.246")), ("exampleModapts", ("12", "1.548", "43", "0.0258"))):
            numbers = [decimal(n) for n in NUMBER.findall(section(language)[key])]
            assert all(Decimal(figure) in numbers for figure in figures), (language, key)
            assert numbers[-1] == Decimal(figures[-1]), (language, key)
