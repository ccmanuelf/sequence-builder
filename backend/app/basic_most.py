"""BasicMOST: a step's row of parameter letters and index values, worked out into TMU and basic minutes (SPEC S3, AC3).

A BasicMOST step's codes are one row: parameter letters, each followed by its index value, separated by spaces, as in
"A1 B0 G1 A16 B6 P1 A16". An index is a whole number written with no leading zero ("A016" is refused). A bracketed part
with a frequency, written "( ... ){n}", multiplies exactly what it encloses; the whole row in brackets, "( ... ){n}", is
the row's frequency. A bracket may hold another. n is a whole number from 1 to 999999. A bracket with no frequency is
refused: "(P3 A1 F3) {4}" could be read two ways, so the app reads neither.

The index scale and the sequence models are data in the newest BasicMOST library loaded (app/libraries.py), never fixed
here: the scale is ascending whole numbers, 0 first, each once; each model is a name and its letters in order. Each
index must be on the scale of the library the row is checked against; one off it is refused, naming it and the scale.
A row fits a model when its letters, in the order written and each bracket's letters once, are that model's letters.
A letter in no model of the library, and a row that fits no model, are refused, naming them.

    index sum      = the index values added, each bracket's sum times its frequency
    TMU            = (index sum) × (10)
    basic minutes  = (TMU) × (minutes per TMU at the file's pace level)    (app/time_base.py)

Every figure is a whole number of TMU, so every one is exact.

Sources (retrieved 2026-12-10): the index values summed, then × 10 for TMU, and 1 TMU = 0.036 s: Mazareinezhad, Sekkay
and Imbeau (2025), Discover Applied Sciences 7:356, §1.1, https://link.springer.com/article/10.1007/s42452-025-06813-9;
the same rule, the three movement categories (General Move, Controlled Move, Tool Use), a row with a bracketed part and
a frequency of 4 worked out to 320 TMU, and 1 TMU = 0.036 s: da Silva and Leite (2019), IJAERS 6(4),
https://ijaers.com/uploads/issue_files/40-IJAERS-APR-2019-43-MOST.pdf.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

from app import time_base
from app.libraries import show

TMU_PER_INDEX = 10
MAX_FREQUENCY = 999_999
FREQUENCY = re.compile(r"[1-9][0-9]{0,5}")
FORM = "a BasicMOST code is one parameter letter and its index value, as in A16"


class MostError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


# A part of a row: a parameter {"letter", "index", "text"}, or a bracket {"frequency", "parts"}. "text" is the code as
# typed, so a refusal names it.
Part = dict[str, Any]


def _scan(codes: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    """The row's tokens: ("open", "("), ("close", n as typed, or None when it has none), ("code", text); and what could
    not be read."""
    tokens: list[tuple[str, str | None]] = []
    errors: list[str] = []
    i = 0
    while i < len(codes):
        ch = codes[i]
        if ch.isspace():
            i += 1
        elif ch == "(":
            tokens.append(("open", "("))
            i += 1
        elif ch == ")":
            found = re.compile(r"\)\{([^{}()]*)\}").match(codes, i)
            if found is None:
                errors.append(f"the bracket closed at character {i + 1} has no frequency right after it: write it as "
                              "( ... ){4}")
                tokens.append(("close", None))
                i += 1
            else:
                tokens.append(("close", found.group(1)))
                i = found.end()
        elif ch in "{}":
            end = codes.find("}", i)
            stray = codes[i:] if end < 0 else codes[i:end + 1]
            errors.append(f"{show(stray)}: a frequency {{n}} comes only right after a closing bracket, as in ( ... ){{4}}")
            i = len(codes) if end < 0 else end + 1
        else:
            found = re.compile(r"[^\s(){}]+").match(codes, i)
            assert found is not None
            tokens.append(("code", found.group(0)))
            i = found.end()
    return tokens, errors


def parse(codes: str) -> list[Part]:
    """The row as parts, in the order typed. Refuses a malformed code, an index with a leading zero, and a malformed
    bracket or frequency, naming each. The index scale is the library's, checked in evaluate."""
    tokens, errors = _scan(codes)
    stack: list[list[Part]] = [[]]
    for kind, text in tokens:
        if kind == "open":
            stack.append([])
        elif kind == "close":
            if len(stack) == 1:
                errors.append("a bracket closes that was never opened")
                continue
            inner = stack.pop()
            if not inner:
                errors.append("a bracket holds nothing: put the codes it repeats inside it")
            frequency = None
            if text is not None and not FREQUENCY.fullmatch(text):
                errors.append(f"{{{show(text)}}}: the frequency must be a whole number from 1 to {MAX_FREQUENCY}")
            elif text is not None:
                frequency = int(text)
            stack[-1].append({"frequency": frequency, "parts": inner})
        else:
            assert text is not None
            found = re.fullmatch(r"([A-Za-z]*)([0-9]*)", text)
            if found is None or found.group(1) == "":
                errors.append(f"{show(text)}: {FORM}")
            elif found.group(2) == "":
                errors.append(f"{show(text)}: no index value: {FORM}")
            elif not re.fullmatch(r"[A-Z]", found.group(1)):
                errors.append(f"{show(text)}: {FORM}")
            elif len(found.group(2)) > 1 and found.group(2).startswith("0"):
                errors.append(f"{show(text)}: the index {show(found.group(2))} has a leading zero: {FORM}")
            elif len(found.group(2)) > 6:
                errors.append(f"{show(text)}: the index {show(found.group(2))} has more than 6 digits")
            else:
                stack[-1].append({"letter": found.group(1), "index": int(found.group(2)), "text": text})
    if len(stack) > 1:
        errors.append("a bracket is opened and never closed")
    if not errors and not stack[0]:
        errors.append("no codes: a step timed by BasicMOST needs its row")
    if errors:
        raise MostError(errors)
    return stack[0]


def letters(parts: list[Part]) -> tuple[str, ...]:
    """The row's letters in the order written, each bracket's once."""
    found: list[str] = []
    for part in parts:
        found.extend(letters(part["parts"]) if "parts" in part else [part["letter"]])
    return tuple(found)


def off_scale(parts: list[Part], scale: tuple[int, ...], library: str) -> list[str]:
    """A refusal for each code whose index is not on the library's index scale, naming the code and the scale."""
    on_scale = set(scale)
    scale_text = ", ".join(str(value) for value in scale)
    errors: list[str] = []
    for part in parts:
        if "parts" in part:
            errors += off_scale(part["parts"], scale, library)
        elif part["index"] not in on_scale:
            errors.append(f"{show(part['text'])}: the index {part['index']} is not on the index scale of the BasicMOST "
                          f"library {library} ({scale_text})")
    return errors


def index_sum(parts: list[Part]) -> int:
    """The index values added, each bracket's sum times its frequency."""
    return sum(part["frequency"] * index_sum(part["parts"]) if "parts" in part else part["index"] for part in parts)


def fit(parts: list[Part], models: list[tuple[str, tuple[str, ...]]], library: str) -> str:
    """The name of the model the row's letters fit; refuses a letter in no model, and a row that fits none."""
    row = letters(parts)
    known = {letter for _, model in models for letter in model}
    unknown = list(dict.fromkeys(letter for letter in row if letter not in known))
    if unknown:
        raise MostError([f"{letter}: is not a parameter letter of any model in the BasicMOST library {library}"
                         for letter in unknown])
    for name, model in models:
        if model == row:
            return name
    raise MostError([f"the row's letters {' '.join(row)} fit no model in the BasicMOST library {library}"])


def shown(parts: list[Part]) -> list[dict[str, Any]]:
    """The parts as the API gives them, each bracket with its sum and its total."""
    return [{"frequency": part["frequency"], "parts": shown(part["parts"]), "sum": index_sum(part["parts"]),
             "total": index_sum([part])} if "parts" in part else {"letter": part["letter"], "index": part["index"]}
            for part in parts]


def evaluate(codes: str, pace_level: str, library: dict[str, Any] | None) -> tuple[Fraction, dict[str, Any]]:
    """The row's index sum, TMU and basic minutes at the pace level, exact; and the answer as the API gives it."""
    parts = parse(codes)
    if library is None:
        raise MostError(["no BasicMOST library is loaded: load one first"])
    named = f"{show(library['name'])} {show(library['version'])}"
    errors = list(dict.fromkeys(off_scale(parts, tuple(library["index_scale"]), named)))
    if errors:
        raise MostError(errors)
    model = fit(parts, library["models"], named)
    total = index_sum(parts)
    tmu = total * TMU_PER_INDEX
    per_tmu = time_base.minutes_per_tmu(pace_level)
    basic = time_base.minutes(tmu, pace_level)
    return basic, {
        "system": "BasicMOST",
        "pace_level": pace_level,
        "library": {"name": library["name"], "version": library["version"]},
        "model": {"name": model, "letters": list(letters(parts))},
        "parts": shown(parts),
        "codes": [],
        "index_sum": str(total),
        "tmu_per_index": str(TMU_PER_INDEX),
        "tmu_sum": str(tmu),
        "minutes_per_tmu": time_base.text(per_tmu),
        "basic_min": time_base.text(basic),
    }
