"""Hand-off files from the calculators, read and placed in a sequence (SPEC S7).

Each calculator writes one JSON hand-off file per saved run (its exporter: embroidery-calculator and
panel-harness-calculator in backend/app/exports.py, `handoff`; thread-consumption-calculator in backend/app/exports.py,
`to_handoff`). The file names no product, so the person importing it picks where each line lands. The file carries
minutes and quantities only: one with a rate or cost key anywhere is refused, as is one from a calculator this app
does not read or with a newer hand-off format version, each by name. Formats 1 and 2 are read; format 2 adds one
optional block, `capacity`, the calculator's own capacity answer (its docs/CONVENTIONS.md, section 6). The block is
accepted and not used: this app takes step minutes and material lines, and capacity belongs to ALB-SAM.

One reader per calculator, reading the file as that calculator writes it:

- embroidery-calculator: work lines whose driver is pieces, each with its minutes per piece (`minutes_per_unit`);
  material lines for the whole order, so a line's quantity per piece is its quantity ÷ the order's pieces.
- thread-consumption-calculator: no work lines; one material line per thread item, its weight in `pounds` (lb) or
  `grams` (g), per piece for purpose bom and for the whole order for purpose crp (then ÷ the order's pieces).
- panel-harness-calculator: work lines with their minutes per unit (`minutes`, which its exporter works out for one
  unit), and material lines per unit.

A work line lands as a step with method calculator, the calculator's name and version and the line's own source tag;
its minutes are read-only from then on (app/storage.py). Embroidery's minutes are machine run time and tending time
before any allowance (its calc.py adds none), so they land as the step's basic minutes. The panel harness calculator's
minutes already hold its own allowance, so they land as the step's allowed minutes (HARNESS_FIGURE_IS_ALLOWED, below).
A line may also be left out ("skip"); the version's note names each line left out. An import saves the next version.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import datetime
from typing import Any

from app import allowances, gsd
from app.sequence_file import MAX_FILE_BYTES, SCHEMA_PATH

# The newest hand-off format this app reads, and every format it reads. Format 2 is format 1 with the optional block
# CAPACITY; nothing else in the file changed.
FORMAT_VERSION = 2
FORMAT_VERSIONS = (1, 2)
CAPACITY = "capacity"
CONVENTIONS_MAJOR = "1"
EMBROIDERY = "embroidery-calculator"
THREAD = "thread-consumption-calculator"
HARNESS = "panel-harness-calculator"
CALCULATORS = (EMBROIDERY, THREAD, HARNESS)
KINDS = ("manual", "machine_held", "bundle_handling")
MAX_LINES = 10000

# The app's rule, decided for the owner on 2026-12-27, the same rule as the starter steps' STARTER_FIGURE_IS_SMV
# (app/builtin_lists.py): the panel harness calculator's minutes per unit already hold its own allowance (its
# engine/calc.py: standard minutes × (1 + allowance), 15% by default), so they are the step's ALLOWED minutes and come
# out unchanged; the step's basic minutes are worked back from them under the sequence's own allowance settings
# (app/allowances.py, basic_from_allowed), stored by the figure rule (app/gsd.py, stored). To turn it back, set this
# to False: the minutes are then stored as basic minutes unchanged and the sequence's allowances are added on top of
# the calculator's. Embroidery's minutes hold no allowance (its calc.py adds none), so they are basic minutes.
HARNESS_FIGURE_IS_ALLOWED = True

# What a step imported from a calculator keeps from the import, read-only to the page (app/storage.py): its minutes,
# where they came from and their basis.
IMPORTED_FIELDS = ("method", "calculator", "basic_time_min", "machine_run_min", "time_basis", "source")

# The source tags a step may carry (format v1, operation.source): a line's own tag must be one of them.
SOURCES = tuple(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]["operation"]["properties"]["source"]["enum"])

# A key that names a rate or a cost, as a word of its own: "rate", "hourly_rate", "costPerPiece", "price".
MONEY_WORDS = {"rate", "rates", "cost", "costs", "price", "prices"}

ENVELOPE = ("format_version", "conventions_version", "calculator", "app_version", "purpose", "created_at",
            "settings_version", "order", "work_lines", "material_lines", "flags")
WORK_FIELDS = ("area", "step", "resource", "driver", "count", "minutes_per_unit", "minutes", "source")
MATERIAL_FIELDS = ("item", "unit", "quantity", "waste_percent", "source")


class HandoffError(ValueError):
    """The file is not a hand-off file this app reads, or an import's placements are refused; `errors` names each
    problem."""

    def __init__(self, errors: list[str]):
        self.errors = errors[:50]
        super().__init__("; ".join(self.errors))


def show(value: Any, limit: int = 40) -> str:
    """A file value as it may appear in a message: escaped and cut to `limit` characters."""
    text = value if isinstance(value, str) else repr(value)
    cut = len(text) > limit
    text = json.dumps(text[:limit], ensure_ascii=True)[1:-1]
    return text + "..." if cut else text


def _refuse_constant(name: str) -> Any:
    raise HandoffError([f"file: the number {name} is not allowed"])


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise HandoffError([f"file: the number {show(text, 20)} is too large"])
    return value


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise HandoffError([f"file: the key {show(key)} appears twice in one object"])
        obj[key] = value
    return obj


def _money_keys(value: Any, where: str, found: list[str]) -> None:
    if isinstance(value, dict):
        for key, inner in value.items():
            words = {w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", key)}
            here = f"{where}.{key}" if where else key
            if words & MONEY_WORDS:
                found.append(f"{show(here, 80)}: a hand-off file carries minutes and quantities only, never a rate or "
                             "a cost")
            _money_keys(inner, here, found)
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            _money_keys(inner, f"{where}.{n}", found)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def figure_is_allowed(name: Any) -> bool:
    """Whether a calculator's minutes are a step's allowed minutes (its own allowance included), not its basic ones."""
    return name == HARNESS and HARNESS_FIGURE_IS_ALLOWED


def _plain(value: Any) -> bool:
    """A placement's line or step as the page sends it: a whole number, text or null, never a list or an object."""
    return value is None or isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


def import_note(calculator: dict[str, Any], line: dict[str, Any]) -> str:
    """The note an import writes on a step: where its minutes came from."""
    return f"Imported from {calculator['name']} {calculator['version']}: {line['area']} · {line['resource']}"


def with_import_note(notes: Any, calculator_name: str, note: str) -> str:
    """The step's own notes, then this import's note. An earlier import note of the same calculator is written last
    (it starts "Imported from <calculator> "), so it is cut from there to the end and the new one takes its place."""
    own = notes if isinstance(notes, str) else ""
    mark = own.rfind(f"Imported from {calculator_name} ")
    if mark != -1:
        own = own[:mark]
    own = own.rstrip().removesuffix("·").rstrip()
    return f"{own} · {note}" if own else note


def _basic_minutes(line: dict[str, Any], name: str, kind: Any, settings: dict[str, Any]) -> int | float:
    """A work line's minutes as the step's basic minutes: the line's own, or, where they are allowed minutes
    (figure_is_allowed), worked back from them by the step's allowance factor in the sequence's settings."""
    figure = line["minutes_per_piece"]
    if not figure_is_allowed(name):
        return figure
    basic = allowances.basic_from_allowed(figure, {"kind": kind}, settings)
    return gsd.stored(basic, "minutes")


def _settings_errors(settings: Any) -> list[str]:
    """What stops the basic minutes being worked back from allowed minutes under these settings, by name."""
    if not isinstance(settings, dict):
        return ["settings: must be an object, to work back the basic minutes of the imported steps"]
    found = []
    if settings.get("allowance_form") != "add-on":
        found.append(f"settings: no rule works back basic minutes under the allowance form "
                     f"{show(settings.get('allowance_form'))}")
    for field in ("personal_fatigue_percent", "machine_delay_percent"):
        value = settings.get(field)
        if not _is_number(value) or not math.isfinite(value) or not 0 <= value <= 100:
            found.append(f"settings: {field.replace('_', ' ')} {show(value, 20)} must be a number from 0 to 100")
    return found


class _Checks:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def text(self, obj: dict[str, Any], field: str, where: str) -> str:
        value = obj.get(field)
        if value is None:
            self.errors.append(f"{where}: {field} is blank")
        elif not isinstance(value, str) or not value.strip() or len(value) > 500:
            self.errors.append(f"{where}: {field} must be text of 1 to 500 characters")
        else:
            return value
        return ""

    def number(self, obj: dict[str, Any], field: str, where: str, positive: bool = False) -> float:
        value = obj.get(field)
        if value is None or value == "":
            self.errors.append(f"{where}: {field} is blank")
        elif not _is_number(value):
            self.errors.append(f"{where}: {field} must be a number, not {show(value)}")
        elif value < 0 or (positive and value == 0):
            self.errors.append(f"{where}: {field} must be {'more than' if positive else 'at least'} 0")
        else:
            return float(value)
        return 0.0

    def fields(self, obj: Any, expected: tuple[str, ...], where: str, optional: tuple[str, ...] = ()) -> bool:
        if not isinstance(obj, dict):
            self.errors.append(f"{where}: must be an object")
            return False
        missing = [f for f in expected if f not in obj]
        extra = [f for f in obj if f not in expected and f not in optional]
        if missing:
            self.errors.append(f"{where}: {', '.join(missing)} missing")
        if extra:
            self.errors.append(f"{where}: {', '.join(show(f) for f in extra)} is not a field this app reads")
        return not missing and not extra

    def source(self, obj: dict[str, Any], where: str) -> str:
        value = obj.get("source")
        if value not in SOURCES:
            self.errors.append(f"{where}: source {show(value)} is not one of {', '.join(SOURCES)}")
            return ""
        return value


def parse(raw: bytes | str) -> dict[str, Any]:
    """The file's JSON object. NaN, Infinity, a repeated key and bytes that are not UTF-8 are refused."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "surrogatepass")
    if len(raw) > MAX_FILE_BYTES:
        raise HandoffError([f"file: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"])
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HandoffError([f"file: not UTF-8 text (byte {exc.start})"]) from exc
    try:
        data = json.loads(text, parse_constant=_refuse_constant, parse_float=_parse_float,
                          object_pairs_hook=_refuse_repeated_keys)
    except json.JSONDecodeError as exc:
        raise HandoffError([f"file: not valid JSON ({exc.msg}, line {exc.lineno})"]) from exc
    except RecursionError as exc:
        raise HandoffError(["file: nested too deeply to read"]) from exc
    if not isinstance(data, dict):
        raise HandoffError(["file: not a hand-off file (expected one JSON object)"])
    return data


def read_handoff(raw: bytes | str) -> dict[str, Any]:
    """Read a hand-off file as its calculator writes it. Returns the calculator (name and version), the run (purpose,
    when, the order) and the lines as they land: each work line's minutes per piece and each material line's quantity
    per piece, with the figures that gave it. Anything the reader cannot read is refused, by name."""
    data = parse(raw)
    found: list[str] = []
    _money_keys(data, "", found)
    if found:
        raise HandoffError(found)
    name = data.get("calculator")
    if name not in CALCULATORS:
        raise HandoffError([f"calculator {show(name)}: not a calculator this app reads ({', '.join(CALCULATORS)})"])
    version = data.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise HandoffError([f"format_version {show(version)}: must be a whole number"])
    if version > FORMAT_VERSION:
        raise HandoffError([f"format_version {version}: newer than the hand-off format this app reads "
                            f"({FORMAT_VERSION}); update the Sequence builder"])
    if version not in FORMAT_VERSIONS:
        raise HandoffError([f"format_version {version}: this app reads hand-off formats "
                            f"{' and '.join(str(v) for v in FORMAT_VERSIONS)} only"])
    conventions = data.get("conventions_version")
    if not isinstance(conventions, str) or not re.fullmatch(r"\d+\.\d+", conventions):
        raise HandoffError([f"conventions_version {show(conventions)}: must read as a version such as 1.3"])
    if conventions.split(".")[0] != CONVENTIONS_MAJOR:
        raise HandoffError([f"conventions_version {show(conventions)}: newer than the conventions note this app "
                            f"reads ({CONVENTIONS_MAJOR}.x)"])

    c = _Checks()
    # Format 2 may carry the capacity block (an object), read and not used; in format 1 it is not a field.
    c.fields(data, ENVELOPE, "file", optional=(CAPACITY,) if version >= 2 else ())
    if CAPACITY in data and version >= 2 and not isinstance(data[CAPACITY], dict):
        c.errors.append(f"{CAPACITY}: must be an object")
    app_version = c.text(data, "app_version", "file")
    purpose = data.get("purpose")
    if purpose not in ("bom", "crp"):
        c.errors.append(f"purpose {show(purpose)}: must be bom or crp")
    if name == HARNESS and purpose != "crp":
        c.errors.append(f"purpose {show(purpose)}: {HARNESS} writes crp")
    created = data.get("created_at")
    try:
        if not isinstance(created, str) or datetime.fromisoformat(created).tzinfo is None:
            raise ValueError
    except ValueError:
        c.errors.append(f"created_at {show(created)}: must be a date and time with its time zone")
    settings_version = data.get("settings_version")
    if not isinstance(settings_version, int) or isinstance(settings_version, bool) or settings_version < 1:
        c.errors.append(f"settings_version {show(settings_version)}: must be a whole number from 1")
    order = data.get("order")
    pieces = 0.0
    if c.fields(order, ("name", "quantity", "unit"), "order"):
        c.text(order, "name", "order")
        pieces = c.number(order, "quantity", "order", positive=True)
        unit = c.text(order, "unit", "order")
        if name in (EMBROIDERY, THREAD) and unit and unit != "pieces":
            c.errors.append(f"order: unit {show(unit)}: {name} writes pieces")
    flags = data.get("flags")
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        c.errors.append("flags: must be a list of text")
    work_lines, material_lines = data.get("work_lines"), data.get("material_lines")
    for field, lines in (("work_lines", work_lines), ("material_lines", material_lines)):
        if not isinstance(lines, list):
            c.errors.append(f"{field}: must be a list")
        elif len(lines) > MAX_LINES:
            c.errors.append(f"{field}: more than {MAX_LINES} lines")
    if c.errors:
        raise HandoffError(c.errors)

    work = [_work_line(c, name, line, n) for n, line in enumerate(work_lines, start=1)]
    materials = [_material_line(c, name, purpose, pieces, line, n) for n, line in enumerate(material_lines, start=1)]
    if not work and not materials:
        c.errors.append("file: holds no work lines and no material lines")
    if c.errors:
        raise HandoffError(c.errors)
    return {
        "calculator": {"name": name, "version": app_version},
        "purpose": purpose,
        "created_at": created,
        "order": {"name": order["name"], "quantity": order["quantity"], "unit": order["unit"]},
        "work_lines": work,
        "material_lines": materials,
        "flags": flags,
    }


def _work_line(c: _Checks, name: str, line: Any, n: int) -> dict[str, Any]:
    where = f"work line {n}"
    if name == THREAD:
        c.errors.append(f"{where}: {THREAD} writes no work lines")
        return {}
    if not c.fields(line, WORK_FIELDS, where):
        return {}
    step = c.text(line, "step", where)
    where = f"{where} ({show(step)})" if step else where
    area = c.text(line, "area", where)
    resource = c.text(line, "resource", where)
    driver = c.text(line, "driver", where)
    count = c.number(line, "count", where)
    per_unit = c.number(line, "minutes_per_unit", where)
    total = c.number(line, "minutes", where)
    source = c.source(line, where)
    if name == EMBROIDERY and driver and driver != "pieces":
        c.errors.append(f"{where}: driver {show(driver)}: {EMBROIDERY} writes pieces")
    # Embroidery's minutes per piece are its minutes per unit (driver pieces); the harness exporter's minutes are the
    # line's minutes for one unit (count × minutes per unit).
    taken = "minutes_per_unit" if name == EMBROIDERY else "minutes"
    return {"line": n, "area": area, "step": step, "resource": resource, "driver": driver, "count": count,
            "minutes_per_unit": per_unit, "minutes": total, "source": source, "taken": taken,
            "minutes_per_piece": per_unit if name == EMBROIDERY else total,
            "allowance_included": figure_is_allowed(name)}


def _material_line(c: _Checks, name: str, purpose: str, pieces: float, line: Any, n: int) -> dict[str, Any]:
    where = f"material line {n}"
    weight = None
    if name == THREAD and isinstance(line, dict):
        weight = "pounds" if "pounds" in line else "grams"
    if not c.fields(line, MATERIAL_FIELDS + ((weight,) if weight else ()), where):
        return {}
    item = c.text(line, "item", where)
    where = f"{where} ({show(item)})" if item else where
    unit = c.text(line, "unit", where)
    quantity = c.number(line, "quantity", where)
    waste = line.get("waste_percent")
    if waste is not None and (not _is_number(waste) or waste < 0):
        c.errors.append(f"{where}: waste_percent must be a number from 0, or null")
    source = c.source(line, where)
    if name == THREAD:
        if unit and unit not in ("yd", "m"):
            c.errors.append(f"{where}: unit {show(unit)}: {THREAD} writes yd or m")
        quantity = c.number(line, weight, where)
        unit = "lb" if weight == "pounds" else "g"
    # The order's figure divided by its pieces, where the file gives the whole order's; else the file's own figure.
    per_order = name == EMBROIDERY or (name == THREAD and purpose == "crp")
    return {"line": n, "item": item, "unit": unit, "quantity": quantity, "source": source,
            "divided_by": pieces if per_order else None,
            "quantity_per_piece": quantity / pieces if per_order and pieces else quantity}


def _listed(items: list[str], limit: int = 1200) -> str:
    """The items, comma-separated, cut to about `limit` characters with how many more there are, so the version's
    note stays inside the format's 2,000 characters."""
    shown: list[str] = []
    for n, item in enumerate(items):
        if shown and len(", ".join(shown + [item])) > limit:
            return ", ".join(shown) + f" and {len(items) - n} more"
        shown.append(item)
    return ", ".join(shown)


def _phase_key(area: str, phases: list[dict[str, Any]]) -> str:
    """The sequence's phase for a work line's area: the phase of that name, else a new key made from the name."""
    for phase in phases:
        if isinstance(phase, dict) and str(phase.get("name", "")).strip().lower() == area.strip().lower():
            return phase["key"]
    plain = unicodedata.normalize("NFKD", area).encode("ascii", "ignore").decode().lower()
    key = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:64].strip("-")
    return key or "imported"


def _next_id(used: set[str]) -> str:
    highest = max([0] + [int(m.group(1)) for m in (re.fullmatch(r"S(\d+)", i) for i in used) if m])
    return f"S{highest // 10 * 10 + 10}"


def place(read: dict[str, Any], content: dict[str, Any], base_ops: list[dict[str, Any]],
          work: Any, materials: Any) -> tuple[dict[str, Any], list[dict[str, Any]], set[str], set[str | None]]:
    """The content with the file's lines placed: each work line as a new step (with the kind picked), as the new
    minutes of a step already imported from the same calculator, or left out; each material line on a step of the
    sequence, on a step this import makes, on none, or left out. Returns the content, the material lines to store, the
    op_ids whose minutes this import sets, and what this run replaces of the calculator's earlier material lines
    (app/storage.py): the steps it touches (whose minutes it replaces or that it puts a material line on), and None
    when it brings material lines on no step.

    On a replaced step every read-only field (IMPORTED_FIELDS) is the file's: what the page sent for
    them is ignored. The step's own notes are kept, with the import's note after them."""
    calculator = read["calculator"]
    who = f"{calculator['name']} {calculator['version']}"
    errors: list[str] = []
    ops = [dict(op) for op in content.get("operations") or [] if isinstance(op, dict)]
    phases = [dict(p) for p in content.get("phases") or [] if isinstance(p, dict)]
    settings = content.get("settings")
    by_id = {op.get("op_id"): op for op in ops if isinstance(op.get("op_id"), str)}
    base_by_id = {op.get("op_id"): op for op in base_ops if isinstance(op, dict)}
    used = {str(op.get("op_id")) for op in ops} | {str(op.get("op_id")) for op in base_ops}
    work_lines = {line["line"]: line for line in read["work_lines"]}
    material_lines = {line["line"]: line for line in read["material_lines"]}

    def label(kind: str, n: Any) -> str:
        line = (work_lines if kind == "work" else material_lines).get(n) if _plain(n) else None
        name = line and (line["step"] if kind == "work" else line["item"])
        return f"{kind} line {show(n)}" + (f" ({show(name)})" if name else "")

    def placements(given: Any, lines: dict[int, Any], kind: str) -> dict[int, dict[str, Any]]:
        if not isinstance(given, list):
            errors.append(f"{kind} lines: the placements must be a list")
            return {}
        placed: dict[int, dict[str, Any]] = {}
        for position, entry in enumerate(given, start=1):
            n = entry.get("line") if isinstance(entry, dict) else None
            if not isinstance(entry, dict):
                errors.append(f"{kind} placement {position}: must be an object")
            elif not _plain(n):
                errors.append(f"{kind} placement {position}: its line {show(n)} must be a line's number")
            elif n not in lines or isinstance(n, bool):
                errors.append(f"{kind} line {show(n)}: not a line of this file")
            elif n in placed:
                errors.append(f"{label(kind, n)}: placed twice")
            else:
                for field in ("step", "new_step_of", "replace"):
                    if field in entry and not _plain(entry[field]):
                        errors.append(f"{label(kind, n)}: {field} {show(entry[field])} must be a step's id, a "
                                      "line's number or null")
                placed[n] = entry
        for n in lines:
            if n not in placed:
                errors.append(f"{label(kind, n)}: pick where it lands")
        return placed

    placed_work = placements(work, work_lines, "work")
    placed_materials = placements(materials, material_lines, "material")
    if errors:
        raise HandoffError(errors)
    if figure_is_allowed(calculator["name"]) and any(not entry.get("skip") for entry in placed_work.values()):
        errors += _settings_errors(settings)
        if errors:
            raise HandoffError(errors)

    fresh: set[str] = set()
    new_steps: dict[int, str] = {}
    touched: set[str | None] = set()
    left_out: list[str] = []
    step = max([0] + [op["step"] for op in ops if isinstance(op.get("step"), int) and not isinstance(op["step"], bool)])
    for n in sorted(placed_work):
        line, entry = work_lines[n], placed_work[n]
        if entry.get("skip") is True:
            left_out.append(label("work", n))
        elif "replace" in entry:
            target = entry["replace"]
            op = by_id.get(target) if isinstance(target, str) else None
            # Whether the step was imported from this calculator is read from the version it is based on, never from
            # what the page sent.
            before = base_by_id.get(target) if isinstance(target, str) else None
            if op is None:
                errors.append(f"{label('work', n)}: step {show(target)} is not in the sequence")
            elif before is None or before.get("method") != "calculator" \
                    or (before.get("calculator") or {}).get("name") != calculator["name"]:
                errors.append(f"{label('work', n)}: step {show(target)} was not imported from {calculator['name']}, so "
                              "its minutes are not replaced")
            elif target in fresh:
                errors.append(f"{label('work', n)}: step {show(target)} is replaced by two lines")
            else:
                # Every read-only field from the file, never from the page.
                for field in IMPORTED_FIELDS:
                    op.pop(field, None)
                op.update(method="calculator", calculator=dict(calculator), source=line["source"],
                          basic_time_min=_basic_minutes(line, calculator["name"], op.get("kind"), settings),
                          time_basis="per_piece",
                          notes=with_import_note(op.get("notes"), calculator["name"], import_note(calculator, line)))
                fresh.add(target)
                touched.add(target)
        elif isinstance(entry.get("new"), dict):
            kind = entry["new"].get("kind")
            if not isinstance(kind, str) or kind not in KINDS:
                errors.append(f"{label('work', n)}: pick its kind of step ({', '.join(KINDS)})")
                continue
            phase = _phase_key(line["area"], phases)
            if not any(p.get("key") == phase for p in phases):
                phases.append({"key": phase, "name": line["area"]})
            op_id = _next_id(used)
            used.add(op_id)
            step = step // 10 * 10 + 10
            ops.append({"op_id": op_id, "step": step, "phase": phase, "operation": line["step"], "kind": kind,
                        "predecessors": [], "method": "calculator",
                        "basic_time_min": _basic_minutes(line, calculator["name"], kind, settings),
                        "time_basis": "per_piece", "calculator": dict(calculator), "source": line["source"],
                        "notes": import_note(calculator, line)})
            new_steps[n] = op_id
            fresh.add(op_id)
        else:
            errors.append(f"{label('work', n)}: lands as a new step, replaces a step's minutes, or is not imported")

    landed: list[dict[str, Any]] = []
    ids = {op.get("op_id") for op in ops if isinstance(op.get("op_id"), str)}
    for n in sorted(placed_materials):
        line, entry = material_lines[n], placed_materials[n]
        record = {"item": line["item"], "unit": line["unit"], "quantity_per_piece": line["quantity_per_piece"],
                  "source": line["source"], "calculator": dict(calculator)}
        if entry.get("skip") is True:
            left_out.append(label("material", n))
            continue
        if "new_step_of" in entry:
            of = entry["new_step_of"]
            target = new_steps.get(of) if isinstance(of, int) and not isinstance(of, bool) else None
            if target is None:
                errors.append(f"{label('material', n)}: work line {show(of)} lands as no new step")
                continue
            record["op_id"] = target
        elif "step" in entry:
            target = entry["step"]
            if target is not None:
                if target not in ids:
                    errors.append(f"{label('material', n)}: step {show(target)} is not in the sequence")
                    continue
                record["op_id"] = target
        else:
            errors.append(f"{label('material', n)}: belongs to a step, or to none, or is not imported")
            continue
        touched.add(record.get("op_id"))
        landed.append(record)
    if errors:
        raise HandoffError(errors)
    sequence = dict(content.get("sequence") or {})
    typed = sequence.get("note")
    note = f"Imported from {who}"
    if left_out:
        note += f" (not imported: {_listed(left_out)})"
    sequence["note"] = f"{note}: {typed.strip()}" if isinstance(typed, str) and typed.strip() else note
    return {**content, "sequence": sequence, "phases": phases, "operations": ops}, landed, fresh, touched
