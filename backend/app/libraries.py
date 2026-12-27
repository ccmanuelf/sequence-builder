"""Time-system libraries: one JSON file per system, loaded by the user (SPEC S3).

The app ships no time-system table (SPEC › Expectations: no owner table is copied); the user loads one. A library
file is one object:

    {"system": "MTM-SD", "name": "...", "version": "...", "source": "...", "licence_holder": "...",
     "codes": [{"code": "...", "tmu": 10.6, "description": "..."}, ...]}

It is checked before it is stored: a known system (MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST or MODAPTS); name,
version, source and licence holder written out; one to 10,000 codes, each with a code that is not blank, holds no space
and does not read as a count and a code (2×CODE, by the grammar the codes parser uses), appears
once (compared by its whole text), in a GSD library does not read as a sewing code (S8MA, by the grammar app/gsd.py
reads), a TMU figure that is a number from 0 up to below 100,000,000, and a description.
The JSON is read strictly, as the sequence reader reads it: NaN, Infinity and a repeated key are refused.

A BasicMOST library lists its index scale and its sequence models instead of codes (app/basic_most.py). The scale is
1 to 100 whole numbers from 0 to 999,999, ascending, each once, 0 first; a row's index must be on it. The models are one
to 10,000, each a name, written once, and its parameter letters in order, one capital letter each (A to Z), 1 to 100
of them, no two models with the same letters, so a row fits one model at most:

    {"system": "BasicMOST", ..., "index_scale": [0, 1, 3, 6],
     "models": [{"name": "General Move", "letters": ["A", "B", "G", "A", "B", "P", "A"]}]}

A MODAPTS library is its chart, a closed list of codes (app/modapts.py): each code capital letters and then a whole
number (W50, M2, P0), written as the parser reads it, and a description; it carries no TMU, since a code's MODs are
the number in it:

    {"system": "MODAPTS", ..., "codes": [{"code": "M2", "description": "..."}]}
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from decimal import Decimal
from typing import Any

from app.allowances import exact, text
from app.sequence_file import MAX_FILE_BYTES

SYSTEMS = ("MTM-1", "MTM-SD", "MTM-MEK", "MTM-2", "GSD", "BasicMOST", "MODAPTS")
# The systems whose library lists models, and whose codes carry no TMU, instead of codes with a TMU each.
MODEL_SYSTEMS = ("BasicMOST",)
CHART_SYSTEMS = ("MODAPTS",)
MAX_LETTERS = 100
MAX_SCALE = 100
MAX_INDEX = 999_999
MAX_CODES = 10_000
MAX_TMU = 100_000_000
MAX_TEXT = 500
MAX_CODE = 64
MAX_INTEGER_DIGITS = 15
FIELDS = ("system", "name", "version", "source", "licence_holder", "codes")
MODEL_FIELDS = ("system", "name", "version", "source", "licence_holder", "index_scale", "models")
CODE_FIELDS = ("code", "tmu", "description")
CHART_FIELDS = ("code", "description")
# A MODAPTS chart code as the parser (app/modapts.py) reads one: capital letters, then a whole number written with no
# leading zero, at most six digits.
CHART_CODE = re.compile(r"[A-Z]+(?:0|[1-9][0-9]{0,5})")
LETTER = re.compile(r"[A-Z]")
# The grammar the codes parser (codes.parse) reads a counted code with: the count is anything made of digits, signs,
# points and commas before an x or a ×, so a malformed count is refused as one instead of being looked up as a code.
# "×CODE" has a blank count; a token starting with a plain x and no count is a code. A library code that reads as a
# count by this same grammar could never be looked up, so a library holding one is refused.
COUNTED = re.compile(r"([-+]?[0-9.,]*)([x×])(.*)", re.DOTALL)


# What reads as a GSD sewing code (app/gsd.py): S then a length made of digits, signs, points or commas, so a malformed
# length is refused as one; or S with a blank length before a guide and a stop letter (SMA), refused for its blank
# length. Any other token starting with S is a library code. A GSD library code that reads as a sewing code could never
# be looked up, so a GSD library holding one is refused.
SEWING = re.compile(r"S[-+0-9.,].*|S[NLMH][ABC]", re.DOTALL)


def reads_as_sewing(code: str) -> bool:
    """Whether the codes parser reads the code as a GSD sewing code."""
    return SEWING.fullmatch(code) is not None


def reads_as_count(token: str) -> re.Match[str] | None:
    """The count, the x or ×, and the code, when the codes parser reads the token as a counted code; else None."""
    counted = COUNTED.fullmatch(token)
    if counted is None or (counted.group(1) == "" and counted.group(2) == "x"):
        return None
    return counted


class LibraryError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors[:50] + ([f"and {len(errors) - 50} more problems"] if len(errors) > 50 else [])
        super().__init__("; ".join(self.errors))


def show(value: Any, limit: int = 40) -> str:
    """A value as it may appear in a message: cut to `limit` characters, with every control, format or unpaired
    character escaped (no line break or terminal code reaches a log), and letters such as × or ñ kept as they are."""
    shown = value if isinstance(value, str) else repr(value)
    cut = len(shown) > limit
    shown = "".join(f"\\u{ord(ch):04x}" if unicodedata.category(ch).startswith("C") or ch == "\\" else ch
                    for ch in shown[:limit])
    return shown + "..." if cut else shown


def _refuse_constant(name: str) -> Any:
    raise LibraryError([f"the number {name} is not allowed"])


def _parse_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise LibraryError([f"the number {show(raw, 20)} is too large"])
    return value


def _parse_int(raw: str) -> int:
    if len(raw.lstrip("-")) > MAX_INTEGER_DIGITS:
        raise LibraryError([f"a whole number has more than {MAX_INTEGER_DIGITS} digits"])
    return int(raw)


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise LibraryError([f"the key {show(key)} appears twice in one object"])
        found[key] = value
    return found


def _is_text(value: Any, limit: int = MAX_TEXT) -> bool:
    return (isinstance(value, str) and value.strip() != "" and len(value) <= limit
            and not any("\ud800" <= ch <= "\udfff" for ch in value))


def _check_code(index: int, entry: Any, seen: set[str], errors: list[str], system: Any = None) -> None:
    where = f"codes {index + 1}"
    chart = system in CHART_SYSTEMS
    fields = CHART_FIELDS if chart else CODE_FIELDS
    if not isinstance(entry, dict):
        errors.append(f"{where}: must be an object with {'code and description' if chart else 'code, tmu and description'}")
        return
    extra = sorted(set(entry) - set(fields))
    if extra:
        errors.append(f"{where}: {', '.join(show(key) for key in extra)} is not a field of a code")
    code = entry.get("code")
    if not _is_text(code, MAX_CODE):
        errors.append(f"{where}: code must be text, not blank, at most {MAX_CODE} characters")
    else:
        where = f"code {show(code)}"
        if any(ch.isspace() for ch in code):
            errors.append(f"{where}: a code holds no space")
        elif chart and not CHART_CODE.fullmatch(code):
            errors.append(f"{where}: a MODAPTS code is capital letters and then a whole number, as in M2 or W50")
        elif reads_as_count(code):
            errors.append(f"{where}: reads as a count and a code (2×CODE)")
        elif system == "GSD" and reads_as_sewing(code):
            errors.append(f"{where}: reads as a sewing code (S8MA)")
        if code in seen:
            errors.append(f"{where}: appears more than once")
        seen.add(code)
    tmu = entry.get("tmu")
    if chart:
        pass  # A chart code's MODs are the number in it; the chart holds no figure.
    elif isinstance(tmu, bool) or not isinstance(tmu, (int, float)):
        errors.append(f"{where}: tmu must be a number")
    elif not 0 <= tmu < MAX_TMU:
        errors.append(f"{where}: tmu {show(tmu)} must be from 0 up to below {MAX_TMU}")
    if not _is_text(entry.get("description")):
        errors.append(f"{where}: description must be text, not blank, at most {MAX_TEXT} characters")


def _check_model(index: int, entry: Any, names: set[str], letter_rows: dict[tuple[str, ...], str],
                 errors: list[str]) -> None:
    where = f"models {index + 1}"
    if not isinstance(entry, dict):
        errors.append(f"{where}: must be an object with name and letters")
        return
    extra = sorted(set(entry) - {"name", "letters"})
    if extra:
        errors.append(f"{where}: {', '.join(show(key) for key in extra)} is not a field of a model")
    name = entry.get("name")
    if not _is_text(name):
        errors.append(f"{where}: name must be text, not blank, at most {MAX_TEXT} characters")
    else:
        where = f"model {show(name)}"
        if name in names:
            errors.append(f"{where}: appears more than once")
        names.add(name)
    letters = entry.get("letters")
    if (not isinstance(letters, list) or not 1 <= len(letters) <= MAX_LETTERS
            or not all(isinstance(letter, str) and LETTER.fullmatch(letter) for letter in letters)):
        errors.append(f"{where}: letters must be a list of 1 to {MAX_LETTERS} parameter letters, each one capital "
                      "letter from A to Z")
        return
    row = tuple(letters)
    if row in letter_rows:
        errors.append(f"{where}: has the same letters as model {show(letter_rows[row])}")
    else:
        letter_rows[row] = name if isinstance(name, str) else show(name)


def _check_scale(scale: Any, errors: list[str]) -> None:
    """A BasicMOST index scale: 1 to 100 whole numbers from 0 to 999,999, ascending (so each once), 0 first."""
    if (not isinstance(scale, list) or not 1 <= len(scale) <= MAX_SCALE
            or not all(isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_INDEX
                       for value in scale)):
        errors.append(f"index_scale: must be a list of 1 to {MAX_SCALE} whole numbers from 0 to {MAX_INDEX}")
        return
    if scale[0] != 0:
        errors.append("index_scale: must start at 0")
    repeated = sorted({value for value in scale if scale.count(value) > 1})
    if repeated:
        errors.append(f"index_scale: {', '.join(str(value) for value in repeated)} appears more than once")
    elif any(later <= earlier for earlier, later in zip(scale, scale[1:])):
        errors.append("index_scale: must be in ascending order")


def read_library(raw: bytes) -> dict[str, Any]:
    """Check a library file's bytes and return the library: its fields, with each code's TMU as exact decimal text."""
    if len(raw) > MAX_FILE_BYTES:
        raise LibraryError([f"file: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"])
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LibraryError([f"file: not UTF-8 text (byte {exc.start})"]) from exc
    try:
        data = json.loads(decoded, parse_constant=_refuse_constant, parse_float=_parse_float,
                          parse_int=_parse_int, object_pairs_hook=_refuse_repeated_keys)
    except json.JSONDecodeError as exc:
        raise LibraryError([f"file: not valid JSON ({exc.msg}, line {exc.lineno})"]) from exc
    except RecursionError as exc:
        raise LibraryError(["file: nested too deeply to read"]) from exc
    if not isinstance(data, dict):
        raise LibraryError(["file: must be one object with system, name, version, source, licence_holder and codes"])
    errors: list[str] = []
    models = data.get("system") in MODEL_SYSTEMS
    fields = MODEL_FIELDS if models else FIELDS
    extra = sorted(set(data) - set(fields))
    if extra:
        errors.append(f"file: {', '.join(show(key) for key in extra)} is not a field of a library")
    if data.get("system") not in SYSTEMS:
        errors.append(f"system: {show(data.get('system'))} is not one of {', '.join(SYSTEMS)}")
    for field in ("name", "version", "source", "licence_holder"):
        if not _is_text(data.get(field)):
            errors.append(f"{field}: must be text, not blank, at most {MAX_TEXT} characters")
    if models:
        _check_scale(data.get("index_scale"), errors)
        entries = data.get("models")
        if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_CODES:
            errors.append(f"models: must be a list of 1 to {MAX_CODES} sequence models")
        else:
            names: set[str] = set()
            letter_rows: dict[tuple[str, ...], str] = {}
            for index, entry in enumerate(entries):
                _check_model(index, entry, names, letter_rows, errors)
                if len(errors) > 50:
                    break
        if errors:
            raise LibraryError(errors)
        return {**{field: data[field] for field in fields if field not in ("index_scale", "models")},
                "index_scale": list(data["index_scale"]),
                "models": [{"name": entry["name"], "letters": list(entry["letters"])} for entry in entries]}
    codes = data.get("codes")
    if not isinstance(codes, list) or not 1 <= len(codes) <= MAX_CODES:
        errors.append(f"codes: must be a list of 1 to {MAX_CODES} codes")
    else:
        seen: set[str] = set()
        for index, entry in enumerate(codes):
            _check_code(index, entry, seen, errors, data.get("system"))
            if len(errors) > 50:
                break
    if errors:
        raise LibraryError(errors)
    if data["system"] in CHART_SYSTEMS:
        return {**{field: data[field] for field in FIELDS if field != "codes"},
                "codes": [{"code": entry["code"], "description": entry["description"]} for entry in codes]}
    return {
        **{field: data[field] for field in FIELDS if field != "codes"},
        "codes": [{"code": entry["code"], "tmu": text(exact(entry["tmu"])), "description": entry["description"]}
                  for entry in codes],
    }


def canonical(library: dict[str, Any]) -> str:
    """The library as stored: one fixed text, so the same content always reads as the same."""
    return json.dumps(library, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def lookup(library: dict[str, Any]) -> dict[str, Decimal]:
    """Each code's figure, by the code's whole text: its TMU, or, in a MODAPTS chart, its MODs, the number in the code.
    A BasicMOST library holds no codes."""
    if library["system"] in MODEL_SYSTEMS:
        return {}
    if library["system"] in CHART_SYSTEMS:
        return {entry["code"]: Decimal(re.search(r"[0-9]+$", entry["code"]).group(0)) for entry in library["codes"]}
    return {entry["code"]: Decimal(entry["tmu"]) for entry in library["codes"]}


def models(library: dict[str, Any]) -> list[tuple[str, tuple[str, ...]]]:
    """A BasicMOST library's sequence models, in the order listed: each name and its letters. None in another."""
    return [(entry["name"], tuple(entry["letters"])) for entry in library.get("models", [])]


def index_scale(library: dict[str, Any]) -> list[int]:
    """A BasicMOST library's index scale, ascending. None in another."""
    return list(library.get("index_scale", []))


def entry_count(library: dict[str, Any]) -> int:
    """How many codes, or for a BasicMOST library how many models, the library holds."""
    return len(library["models"] if library["system"] in MODEL_SYSTEMS else library["codes"])
