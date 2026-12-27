"""Time-system libraries: one JSON file per system, loaded by the user (SPEC S3).

The app ships no time-system table (SPEC › Expectations: no owner table is copied); the user loads one. A library
file is one object:

    {"system": "MTM-SD", "name": "...", "version": "...", "source": "...", "licence_holder": "...",
     "codes": [{"code": "...", "tmu": 10.6, "description": "..."}, ...]}

It is checked before it is stored: a known system (MTM-1, MTM-SD, MTM-MEK, MTM-2 or GSD); name, version, source and
licence holder written out; one to 10,000 codes, each with a code that is not blank, holds no space and does not read as a count and a code (2×CODE, by the grammar the codes parser
uses), appears
once (compared by its whole text), in a GSD library does not read as a sewing code (S8MA, by the grammar app/gsd.py
reads), a TMU figure that is a number from 0 up to below 100,000,000, and a description.
The JSON is read strictly, as the sequence reader reads it: NaN, Infinity and a repeated key are refused.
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

SYSTEMS = ("MTM-1", "MTM-SD", "MTM-MEK", "MTM-2", "GSD")
MAX_CODES = 10_000
MAX_TMU = 100_000_000
MAX_TEXT = 500
MAX_CODE = 64
MAX_INTEGER_DIGITS = 15
FIELDS = ("system", "name", "version", "source", "licence_holder", "codes")
CODE_FIELDS = ("code", "tmu", "description")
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
    if not isinstance(entry, dict):
        errors.append(f"{where}: must be an object with code, tmu and description")
        return
    extra = sorted(set(entry) - set(CODE_FIELDS))
    if extra:
        errors.append(f"{where}: {', '.join(show(key) for key in extra)} is not a field of a code")
    code = entry.get("code")
    if not _is_text(code, MAX_CODE):
        errors.append(f"{where}: code must be text, not blank, at most {MAX_CODE} characters")
    else:
        where = f"code {show(code)}"
        if any(ch.isspace() for ch in code):
            errors.append(f"{where}: a code holds no space")
        elif reads_as_count(code):
            errors.append(f"{where}: reads as a count and a code (2×CODE)")
        elif system == "GSD" and reads_as_sewing(code):
            errors.append(f"{where}: reads as a sewing code (S8MA)")
        if code in seen:
            errors.append(f"{where}: appears more than once")
        seen.add(code)
    tmu = entry.get("tmu")
    if isinstance(tmu, bool) or not isinstance(tmu, (int, float)):
        errors.append(f"{where}: tmu must be a number")
    elif not 0 <= tmu < MAX_TMU:
        errors.append(f"{where}: tmu {show(tmu)} must be from 0 up to below {MAX_TMU}")
    if not _is_text(entry.get("description")):
        errors.append(f"{where}: description must be text, not blank, at most {MAX_TEXT} characters")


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
    extra = sorted(set(data) - set(FIELDS))
    if extra:
        errors.append(f"file: {', '.join(show(key) for key in extra)} is not a field of a library")
    if data.get("system") not in SYSTEMS:
        errors.append(f"system: {show(data.get('system'))} is not one of {', '.join(SYSTEMS)}")
    for field in ("name", "version", "source", "licence_holder"):
        if not _is_text(data.get(field)):
            errors.append(f"{field}: must be text, not blank, at most {MAX_TEXT} characters")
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
    return {
        **{field: data[field] for field in FIELDS if field != "codes"},
        "codes": [{"code": entry["code"], "tmu": text(exact(entry["tmu"])), "description": entry["description"]}
                  for entry in codes],
    }


def canonical(library: dict[str, Any]) -> str:
    """The library as stored: one fixed text, so the same content always reads as the same."""
    return json.dumps(library, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def lookup(library: dict[str, Any]) -> dict[str, Decimal]:
    """Each code's TMU, by the code's whole text."""
    return {entry["code"]: Decimal(entry["tmu"]) for entry in library["codes"]}
