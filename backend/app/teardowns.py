"""The table-mode teardown (SPEC S5, AC6): each seam of a sample, marked on playback, becomes a draft step tagged
derived whose basic time is the GSD sewing formula on the seam's measured length with the GSD library handling it adds,
followed by a draft step for each starter-library handling step it adds, as "Add from starter library" makes one.

A teardown records a sample on the table. The supervisor or planner records it with the phone's own camera, measuring
each seam before unpicking it, uploads the video and marks each seam on playback; each mark keeps one still (the same
upload, playback and still code as the Self-doc study, app/main.py and app/storage.py). For each seam the user types:

- the step's name and its phase;
- the measured length, a value and a unit, in or cm, with no default unit (format v1, operation.sewing.length_unit);
- the sewing inputs the GSD formula takes, the fields the GSD step editor takes: the machine's RPM and the stitch
  density per that unit, and the guide letter (N, L, M or H) and stop letter (A, B or C) a sewing code carries;
- the handling the seam adds: codes from the newest loaded GSD library, and steps from the newest starter library
  whose kind is not machine-sewn (HANDLING_KINDS: manual and bundle handling). A machine-sewn starter step is a whole
  sewn operation, so as handling it would count sewing twice; it is added in the step editor instead.

Basic time, worked out exact (nothing rounded until the figure rule gives the result):

    sewing code          = S(length)(guide)(stop)                    as the GSD step editor's codes field takes it
    GSD minutes          = the GSD codes evaluation of the sewing code and the GSD-library handling codes
                           (app/codes.py, _evaluate_gsd: the one function a GSD step's codes go through)
    starter handling     = (SMV) ÷ (the starter step's allowance factor)     each starter step picked
                           (app/builtin_lists.py, starter_basic_minutes: the rule "Add from starter library" uses,
                           governed by STARTER_FIGURE_IS_SMV)
    seam's basic minutes = (GSD minutes) + (Σ(starter handling))             shown on the page, the seam's total

shown and stored by the figure rule (app/gsd.py, FIGURE_RULE). A starter step's SMV is worked back with its own kind's
allowance factor, the one its SMV holds, so its allowed minutes in the version are its SMV.

The draft steps (draft_steps). The seam is one GSD step: its codes are the sewing code and the GSD-library handling
codes, it carries its sewing inputs, its minutes are worked out again at the save like every coded step's, by the same
function, and it is sewn on a machine (kind machine_held). Each starter step picked follows it as its own step, as "Add
from starter library" adds one: method estimate, source estimated, the starter step's own kind and machine type, its
basic minutes worked back from its SMV, its notes naming the study, the starter step and the seam. Keeping the two
apart keeps the seam's codes recomputable and gives each step its own allowance factor (the owner's call through the
agent, 2026-12-27, reversible here). The seam's step is tagged derived (format v1, source); every step is per piece,
in the seam's phase, with no predecessors: the user orders the draft steps (the agent's call, 2026-12-27: the video
gives the order seams were unpicked, not the order they are sewn).

The correction of a parts map (SPEC S6, "the later teardown corrects the same map"). Where the version a teardown
starts from carries a parts map (the Anatomy reveal's, app/anatomy.py: saved on that version or on one it is based on),
a seam may name the part it corrects (`part`), among the parts whose estimated steps are still in the version. The save
(app/storage.py, save_teardown) replaces those estimated steps with the seam's draft steps, notes the correction on
each and on the version, and records it beside the map, which is never changed. A seam of a teardown whose version has
no parts map names no part, and the save is as before.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

from app import allowances, builtin_lists, codes, gsd
from app.libraries import show

# A teardown's seams are at most this many (the agent's call, 2026-12-27, reversible here); a mark is a time in the
# video, in seconds, as a study's mark is (app/studies.py, MAX_MARK_SECONDS).
MAX_SEAMS = 1000
MAX_MARK_SECONDS = 86400
# The handling one seam adds, at most.
MAX_HANDLING = 100
MAX_TEXT = 500
PHASE_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
# "part" names the part of the version's parts map the seam corrects (SPEC S6), only where the version has one.
SEAM_FIELDS = ("operation", "phase", "length", "rpm", "stitches_per_length", "guide", "stop", "handling", "part")
HANDLING_FROM = ("gsd_library", "starter")
# The starter steps a seam may add as handling: every kind but machine-sewn (app/builtin_lists.py, KINDS).
HANDLING_KINDS = tuple(kind for kind in builtin_lists.KINDS if kind != "machine_held")


class TeardownError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def check_mark(mark: Any, marks: list[float]) -> float | int:
    """A seam's mark: a time in seconds, from 0, after the mark before it."""
    if isinstance(mark, bool) or not isinstance(mark, (int, float)) or not math.isfinite(mark):
        raise TeardownError(["mark: must be a time in seconds"])
    if not 0 <= mark <= MAX_MARK_SECONDS:
        raise TeardownError([f"mark: {mark} s is outside 0 to {MAX_MARK_SECONDS} s"])
    if marks and mark <= marks[-1]:
        raise TeardownError([f"mark: {mark} s is not after seam {len(marks)}'s mark"])
    if len(marks) >= MAX_SEAMS:
        raise TeardownError([f"a teardown has at most {MAX_SEAMS} seams"])
    return mark


def _length_text(value: Any) -> str | None:
    """The length as the decimal a sewing code writes, or None when it is not a number a code can hold."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    try:
        written = format(allowances.exact(value).normalize(), "f")
    except InvalidOperation:
        return None
    return written if gsd.LENGTH.fullmatch(written) else None


def check_seam(n: int, body: Any, phase_keys: list[str],
               parts: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """One seam's details as the page sends them, checked; each refusal names the seam and the field. `parts` are the
    parts of the version's parts map a seam may name (app/storage.py, correctable_parts), None when it has none."""
    label = f"seam {n}"
    if not isinstance(body, dict):
        raise TeardownError([f"{label}: send its name, phase, length, RPM, stitch density, guide, stop and handling"])
    errors = [f"{label}: {show(key)} is not a seam field" for key in sorted(set(body) - set(SEAM_FIELDS))]
    operation = body.get("operation")
    if not isinstance(operation, str) or not operation.strip():
        errors.append(f"{label}: name the step")
    elif len(operation) > MAX_TEXT:
        errors.append(f"{label}: the step's name is longer than {MAX_TEXT} characters")
    phase = body.get("phase")
    if phase not in phase_keys:
        errors.append(f"{label}: pick its phase ({', '.join(phase_keys)})")
    length = body.get("length")
    unit = None
    if not isinstance(length, dict) or set(length) - {"value", "unit"}:
        errors.append(f"{label}: the measured length is a value and a unit, in or cm")
    else:
        unit = length.get("unit")
        if "unit" not in length or unit is None or unit == "":
            errors.append(f"{label}: the measured length needs its unit, in or cm: it has no default")
            unit = None
        elif unit not in gsd.LENGTH_UNITS:
            errors.append(f"{label}: the length unit {show(unit)} is not in or cm")
            unit = None
        written = _length_text(length.get("value"))
        if "value" not in length:
            errors.append(f"{label}: type the measured length")
        elif written is None:
            errors.append(f"{label}: the length {show(length.get('value'))} must be a number above 0, at most 6 "
                          "digits before the point and 6 after")
        elif Fraction(written) <= 0:
            errors.append(f"{label}: the length must be above 0")
        elif Fraction(written) > gsd.MAX_LENGTH:
            errors.append(f"{label}: the length must be at most {gsd.MAX_LENGTH}")
    sewing = {key: body[key] for key in ("rpm", "stitches_per_length") if key in body}
    # The unit is the length's; the density is per that unit, so it is checked once the length has one.
    _inputs, refused = gsd.read_inputs({**sewing, "length_unit": unit or "in"})
    errors.extend(f"{label}: {message}" for message in refused)
    if body.get("guide") not in gsd.GUIDES:
        errors.append(f"{label}: pick the guide, N, L, M or H")
    if body.get("stop") not in gsd.STOPS:
        errors.append(f"{label}: pick the stop, A, B or C")
    handling = body.get("handling", [])
    if not isinstance(handling, list) or len(handling) > MAX_HANDLING:
        errors.append(f"{label}: the handling is a list of at most {MAX_HANDLING} picks")
        handling = []
    picks = []
    for i, pick in enumerate(handling, start=1):
        ok = (isinstance(pick, dict) and set(pick) == {"from", "key"} and pick["from"] in HANDLING_FROM
              and isinstance(pick["key"], str) and 0 < len(pick["key"]) <= 64)
        if not ok:
            errors.append(f"{label}: handling {i} is a GSD library code or a starter step, picked from its list")
        else:
            picks.append({"from": pick["from"], "key": pick["key"]})
    part = body.get("part")
    if part is not None:
        if parts is None:
            errors.append(f"{label}: this teardown's version has no parts map, so a seam names no part")
        elif isinstance(part, bool) or not isinstance(part, int) or part not in parts:
            errors.append(f"{label}: part {show(part)} is not a part of the parts map with estimated steps left to "
                          f"correct ({', '.join(map(str, parts)) or 'none'})")
    if errors:
        raise TeardownError(errors)
    named = {} if part is None else {"part": part}
    return {**named, "operation": operation.strip(), "phase": phase,
            "length": {"value": length["value"], "unit": unit}, "rpm": body["rpm"],
            "stitches_per_length": body["stitches_per_length"], "guide": body["guide"], "stop": body["stop"],
            "handling": picks}


def filled(seam: dict[str, Any]) -> bool:
    return "operation" in seam


def sewing_code(seam: dict[str, Any]) -> str:
    written = _length_text(seam["length"]["value"])
    assert written is not None
    return f"S{written}{seam['guide']}{seam['stop']}"


def codes_line(seam: dict[str, Any]) -> str:
    """The GSD codes the seam's step carries: its sewing code, then each GSD-library handling code picked."""
    return " ".join([sewing_code(seam), *(pick["key"] for pick in seam["handling"] if pick["from"] == "gsd_library")])


def sewing_inputs(seam: dict[str, Any]) -> dict[str, Any]:
    return {"rpm": seam["rpm"], "stitches_per_length": seam["stitches_per_length"],
            "length_unit": seam["length"]["unit"]}


def handling_steps(starter: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The starter steps a seam may add as handling (HANDLING_KINDS), in the library's order."""
    return [step for step in starter.values() if step["kind"] in HANDLING_KINDS]


def starter_handling(step: dict[str, Any], settings: dict[str, Any]) -> tuple[Fraction, Decimal]:
    """A starter step's basic minutes, exact, and the allowance factor its SMV is worked back with: its own kind's, by
    the starter library's one rule (app/builtin_lists.py, starter_basic_minutes)."""
    return builtin_lists.starter_basic_minutes(step["smv"], step["kind"], settings)


def figures(seam: dict[str, Any], settings: dict[str, Any], gsd_library: codes.Library,
            starter: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The seam's figures: the GSD evaluation of its codes, each starter step picked and the seam's basic minutes."""
    errors: list[str] = []
    gsd_answer = None
    gsd_basic = Fraction(0)
    try:
        _tmu, gsd_basic, gsd_answer = codes._evaluate_gsd(codes.parse(codes_line(seam)), settings["pace_level"],
                                                          gsd_library, settings["speed_term"], sewing_inputs(seam))
    except codes.CodeError as exc:
        errors.extend(exc.errors)
    starters = []
    total = gsd_basic
    for pick in seam["handling"]:
        if pick["from"] != "starter":
            continue
        step = starter.get(pick["key"])
        if step is None:
            errors.append(f"{show(pick['key'])}: not in the newest starter library")
            continue
        if step["kind"] not in HANDLING_KINDS:
            errors.append(f"{show(step['en'])}: a machine-sewn starter step is a sewn operation, not handling: add it "
                          "in the step editor instead")
            continue
        try:
            basic, factor = starter_handling(step, settings)
        except allowances.NoRule as exc:
            errors.append(str(exc))
            continue
        total += basic
        starters.append({"key": step["key"], "en": step["en"], "es": step["es"], "kind": step["kind"],
                         "study": step.get("study"), "machine_type": step.get("machine_type"),
                         "smv": allowances.text(allowances.exact(step["smv"])), "allowance_factor":
                         allowances.text(factor), "basic_min": gsd.figure(basic, "minutes"),
                         "stored": gsd.stored(basic, "minutes")})
    if errors:
        return {"codes": codes_line(seam), "errors": errors, "gsd": None, "starter": starters, "basic_min": None,
                "stored": None}
    assert gsd_answer is not None
    return {"codes": codes_line(seam), "errors": [], "gsd": gsd_answer, "starter": starters,
            "gsd_basic_min": gsd.figure(gsd_basic, "minutes"), "stored": gsd.stored(gsd_basic, "minutes"),
            "basic_min": gsd.figure(total, "minutes")}


def _study_name(key: Any) -> str:
    study = next((study for study in builtin_lists.STUDIES if study["key"] == key), None)
    return study["short"] if study else "added on this install"


def draft_steps(seam: dict[str, Any], answer: dict[str, Any], teardown_id: int, n: int, lang: str,
                machine_types: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The seam as the save adds it (see the module's notes): its GSD step, then one step for each starter step picked,
    each with its op id; the save numbers them and makes an op id already in the version unique."""
    where = f"Derived by teardown {teardown_id}, seam {n}"
    # The basic minutes and TMU are worked out again from these codes at the save (app/codes.py, recompute).
    steps = [{"op_id": f"T{teardown_id}-{n}", "phase": seam["phase"], "operation": seam["operation"],
              "kind": "machine_held", "predecessors": [], "method": "GSD", "codes": answer["codes"],
              "sewing": sewing_inputs(seam), "basic_time_min": answer["stored"], "time_basis": "per_piece",
              "source": "derived", "notes": f"{where}: GSD {answer['codes']}"}]
    machines = {entry["key"]: entry["en"] for entry in machine_types}
    for i, item in enumerate(answer["starter"], start=1):
        # As "Add from starter library" adds a step (frontend/src/lib/lists.ts, starterRow), named in the save's
        # language, its machine type by its English name.
        step = {"op_id": f"T{teardown_id}-{n}-h{i}", "phase": seam["phase"], "operation": item[lang],
                "kind": item["kind"], "predecessors": [], "method": "estimate", "basic_time_min": item["stored"],
                "time_basis": "per_piece", "source": "estimated",
                "notes": (f"{where} (\"{seam['operation']}\"), its handling: starter step \"{item['en']}\", "
                          f"{_study_name(item.get('study'))}, estimate")}
        machine = item.get("machine_type")
        if machine:
            step["machine_tool"] = machines.get(machine, machine)
        steps.append(step)
    return steps
