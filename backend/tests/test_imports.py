"""Calculator imports and the material list (SPEC S7), through the real wiring: HTTP to the API, the API to SQLite.

The hand-off files in tests/fixtures/handoff/ are the calculators' own examples, copied byte for byte from their
public repositories (tests/fixtures/handoff/SOURCES.txt). Each lands as the build plan says: embroidery as an
embroidery step and its material lines, thread consumption in the material list, the panel harness as the steps of a
harness sequence. An import saves the next version; a step's imported minutes are read-only, also to the API; a file
with a rate or cost, from an unknown calculator or with a newer hand-off version is refused by name.
"""

import http.client
import itertools
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from app import gsd

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "handoff"
EMBROIDERY = (FIXTURES / "embroidery-calculator.json").read_text(encoding="utf-8")
THREAD = (FIXTURES / "thread-consumption-calculator.json").read_text(encoding="utf-8")
HARNESS = (FIXTURES / "panel-harness-calculator.json").read_text(encoding="utf-8")
# The same example run written as hand-off format 2, with the calculator's capacity answer (its docs/CONVENTIONS.md,
# section 6).
HARNESS_2 = (FIXTURES / "panel-harness-calculator-format-2.json").read_text(encoding="utf-8")


def send(server: tuple[str, int], method: str, path: str, body: object = None,
         raw: bytes | None = None) -> tuple[int, object]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        payload = raw if raw is not None else (None if body is None else json.dumps(body))
        headers = {} if payload is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read() or b"null")
    finally:
        connection.close()


def content(key: str, operations: list[dict], note: str = "") -> dict:
    return {
        "sequence": {"key": key, "product_name": "Imported tee", "status": "draft", "note": note},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": operations,
    }


FIRST = [{"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Join shoulders", "kind": "machine_held",
          "predecessors": [], "method": "typed", "basic_time_min": 0.25, "time_basis": "per_piece",
          "source": "entered"}]


def new_product(server: tuple[str, int], key: str) -> dict:
    status, saved = send(server, "POST", f"/api/products/{key}/versions",
                         {"based_on_version": None, "content": content(key, FIRST, "First draft")})
    assert status == 201
    return saved


def editor_content(saved: dict, note: str = "") -> dict:
    """What the step editor sends: the version opened, without its version numbers or material list."""
    sequence = {k: v for k, v in saved["sequence"].items() if k not in ("version", "based_on_version")}
    return {"sequence": {**sequence, "note": note}, "settings": saved["settings"], "phases": saved["phases"],
            "operations": saved["operations"]}


def do_import(server: tuple[str, int], saved: dict, file: str, work: list, materials: list,
              note: str = "") -> tuple[int, object]:
    key = saved["sequence"]["key"]
    return send(server, "POST", f"/api/products/{key}/imports", {
        "based_on_version": saved["sequence"]["version"], "content": editor_content(saved, note), "file": file,
        "work": work, "materials": materials})


def preview(server: tuple[str, int], file: str | bytes) -> tuple[int, object]:
    return send(server, "POST", "/api/handoff", raw=file.encode() if isinstance(file, str) else file)


def changed(file: str, change) -> str:
    data = json.loads(file)
    change(data)
    return json.dumps(data)


# ------------------------------------------------------------------------------------------------ reading the files

def test_each_file_is_read_as_its_calculator_writes_it(server: tuple[str, int]) -> None:
    status, read = preview(server, EMBROIDERY)
    assert status == 200
    assert read["calculator"] == {"name": "embroidery-calculator", "version": "0.1.0"}
    # Minutes per piece are the work line's minutes per unit (driver pieces).
    assert [(w["step"], w["minutes_per_piece"]) for w in read["work_lines"]] == [
        ("Embroider", 2.2777777777777777), ("Tend heads", 3.4166666666666665)]
    # The material lines are the whole order's (1,500 pieces): each per piece is its quantity ÷ 1,500.
    assert [(m["item"], m["unit"], m["quantity_per_piece"]) for m in read["material_lines"]] == [
        ("Needle thread: Thread item 1 (Color 1)", "lb", 6.42867956531103 / 1500),
        ("Needle thread cones: Thread item 1 (Color 1)", "cones", 22 / 1500),
        ("Bobbin thread (Type L)", "lb", 3.214339782655515 / 1500),
        ("Backing, pre-cut sheet", "each", 1575 / 1500)]

    status, read = preview(server, THREAD)
    assert status == 200
    assert read["work_lines"] == []
    # Purpose bom: per piece already; the weight in pounds lands, in lb.
    assert [(m["item"], m["unit"], m["quantity_per_piece"], m["divided_by"]) for m in read["material_lines"]] == [
        ("Example needle thread", "lb", 0.0005488792339271295, None),
        ("Example looper thread", "lb", 0.0016500072152441242, None)]

    status, read = preview(server, HARNESS)
    assert status == 200
    # Minutes per unit: each work line's own minutes, which add up to the run's minutes per unit.
    assert len(read["work_lines"]) == 29
    assert read["work_lines"][0]["minutes_per_piece"] == 1.035
    assert sum(w["minutes_per_piece"] for w in read["work_lines"]) == pytest.approx(224.994440, abs=1e-6)
    assert [(m["item"], m["quantity_per_piece"]) for m in read["material_lines"][:2]] == [
        ("Wire, 10 AWG", 3.3000000000000003), ("Wire, 14 AWG", 9.350000000000001)]


def test_a_thread_file_for_the_whole_order_is_divided_by_its_pieces(server: tuple[str, int]) -> None:
    file = changed(THREAD, lambda d: d.update(purpose="crp"))
    status, read = preview(server, file)
    assert status == 200
    assert read["material_lines"][0]["quantity_per_piece"] == 0.0005488792339271295 / 1200


@pytest.mark.parametrize("change, message", [
    (lambda d: d["work_lines"][0].update(rate=1.5), "work_lines.0.rate: a hand-off file carries minutes and quantities "
                                                    "only, never a rate or a cost"),
    (lambda d: d.update(cost_per_piece=2), "cost_per_piece: a hand-off file carries minutes and quantities only"),
    (lambda d: d["order"].update(unitPrice=3), "order.unitPrice: a hand-off file carries minutes and quantities only"),
    (lambda d: d.update(calculator="cutting-room"), "calculator cutting-room: not a calculator this app reads"),
    (lambda d: d.update(format_version=3), "format_version 3: newer than the hand-off format this app reads (2)"),
    (lambda d: d.update(format_version=0), "format_version 0: this app reads hand-off formats 1 and 2 only"),
    (lambda d: d.update(capacity={}), "file: capacity is not a field this app reads"),
    (lambda d: d.update(conventions_version="2.0"), "conventions_version 2.0: newer than the conventions note"),
    (lambda d: d["work_lines"][0].update(minutes_per_unit=None), "work line 1 (Embroider): minutes_per_unit is blank"),
    (lambda d: d["work_lines"][1].update(source="guessed"), "work line 2 (Tend heads): source guessed is not one of"),
    (lambda d: d["work_lines"][0].update(driver="hoops"), "work line 1 (Embroider): driver hoops: embroidery-calculator "
                                                          "writes pieces"),
    (lambda d: d["material_lines"][2].update(quantity="3.2"), "material line 3 (Bobbin thread (Type L)): quantity must "
                                                              "be a number"),
    (lambda d: d["order"].update(unit="dozens"), "order: unit dozens: embroidery-calculator writes pieces"),
    (lambda d: d.update(extra=1), "file: extra is not a field this app reads"),
])
def test_a_file_this_app_cannot_read_is_refused_by_name(server: tuple[str, int], change, message: str) -> None:
    status, body = preview(server, changed(EMBROIDERY, change))
    assert status == 422
    assert any(message in error for error in body["errors"]), body


def test_a_thread_file_with_work_lines_or_a_blank_weight_is_refused(server: tuple[str, int]) -> None:
    status, body = preview(server, changed(THREAD, lambda d: d["work_lines"].append(
        json.loads(EMBROIDERY)["work_lines"][0])))
    assert status == 422
    assert "work line 1: thread-consumption-calculator writes no work lines" in body["errors"]
    status, body = preview(server, changed(THREAD, lambda d: d["material_lines"][1].update(pounds=None)))
    assert status == 422
    assert "material line 2 (Example looper thread): pounds is blank" in body["errors"]


def test_a_file_that_is_not_json_is_refused(server: tuple[str, int]) -> None:
    status, body = preview(server, b"not json")
    assert status == 422
    assert body["errors"][0].startswith("file: not valid JSON")


# ------------------------------------------------------------------------------------------------ hand-off format 2

def test_a_format_2_file_reads_as_its_format_1_equivalent(server: tuple[str, int]) -> None:
    # The harness calculator's example run, written as format 1 (commit 18dd704) and as format 2 (commit 4b40366): the
    # work and material lines are the same, so they read the same; the capacity block is not used.
    assert json.loads(HARNESS)["work_lines"] == json.loads(HARNESS_2)["work_lines"]
    assert "capacity" in json.loads(HARNESS_2)
    status, one = preview(server, HARNESS)
    assert status == 200
    status, two = preview(server, HARNESS_2)
    assert status == 200
    assert two["calculator"] == {"name": "panel-harness-calculator", "version": "1.1.0"}
    assert (two["work_lines"], two["material_lines"], two["order"]) == (
        one["work_lines"], one["material_lines"], one["order"])
    assert "capacity" not in two


def test_a_format_2_file_lands_with_the_same_steps_and_minutes(server: tuple[str, int]) -> None:
    landed = []
    for key, file in (("harness-format-1", HARNESS), ("harness-format-2", HARNESS_2)):
        first = new_product(server, key)
        read = json.loads(file)
        work = [{"line": n, "new": {"kind": "manual"}} for n in range(1, len(read["work_lines"]) + 1)]
        materials = [{"line": n, "step": None} for n in range(1, len(read["material_lines"]) + 1)]
        status, saved = do_import(server, first, file, work, materials)
        assert status == 201
        status, answer = send(server, "GET", f"/api/products/{key}/versions/2/minutes")
        assert status == 200
        landed.append((
            [(op["op_id"], op["operation"], op["phase"], op["source"], op["basic_time_min"])
             for op in saved["operations"]],
            [(m["item"], m["unit"], m["quantity_per_piece"]) for m in saved["materials"]],
            [(step["op_id"], step["basic_min"], step["allowed_min"]) for step in answer["steps"]]))
    assert landed[0] == landed[1]
    assert len(landed[1][0]) == 30 and landed[1][2][1] == ("S20", "0.9", "1.035")


def test_a_format_2_file_without_its_capacity_block_is_read(server: tuple[str, int]) -> None:
    status, read = preview(server, changed(HARNESS_2, lambda d: d.pop("capacity")))
    assert status == 200
    assert len(read["work_lines"]) == 29


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(capacity=[1, 2]), "capacity: must be an object"),
    (lambda d: d.update(capacity="29.8 panels a week"), "capacity: must be an object"),
    (lambda d: d["capacity"].update(hourly_rate=18), "capacity.hourly_rate: a hand-off file carries minutes and "
                                                     "quantities only, never a rate or a cost"),
    (lambda d: d["capacity"]["areas"][0].update(costPerUnit=2), "capacity.areas.0.costPerUnit: a hand-off file carries"),
    (lambda d: d.update(format_version=3), "format_version 3: newer than the hand-off format this app reads (2)"),
])
def test_a_format_2_file_this_app_cannot_read_is_refused_by_name(server: tuple[str, int], change,
                                                                  message: str) -> None:
    status, body = preview(server, changed(HARNESS_2, change))
    assert status == 422
    assert any(message in error for error in body["errors"]), body


# ------------------------------------------------------------------------------------------------ landing

EMBROIDERY_WORK = [{"line": 1, "new": {"kind": "machine_held"}}, {"line": 2, "new": {"kind": "manual"}}]
EMBROIDERY_MATERIALS = [{"line": 1, "new_step_of": 1}, {"line": 2, "new_step_of": 1}, {"line": 3, "new_step_of": 1},
                        {"line": 4, "step": None}]


def test_embroidery_lands_as_an_embroidery_step_and_its_material_lines(server: tuple[str, int]) -> None:
    first = new_product(server, "embroidered-tee")
    status, saved = do_import(server, first, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    assert status == 201
    assert (saved["sequence"]["version"], saved["sequence"]["based_on_version"]) == (2, 1)
    assert saved["sequence"]["note"] == "Imported from embroidery-calculator 0.1.0"
    s20, s30 = saved["operations"][1:]
    assert (s20["op_id"], s20["operation"], s20["kind"], s20["method"], s20["calculator"], s20["source"],
            s20["basic_time_min"], s20["phase"]) == (
        "S20", "Embroider", "machine_held", "calculator", {"name": "embroidery-calculator", "version": "0.1.0"},
        "derived", 2.2777777777777777, "embroidery")
    assert (s30["op_id"], s30["basic_time_min"], s30["kind"]) == ("S30", 3.4166666666666665, "manual")
    assert {"key": "embroidery", "name": "Embroidery"} in saved["phases"]
    assert [(m["item"], m.get("op_id"), m["quantity_per_piece"]) for m in saved["materials"]] == [
        ("Needle thread: Thread item 1 (Color 1)", "S20", 6.42867956531103 / 1500),
        ("Needle thread cones: Thread item 1 (Color 1)", "S20", 22 / 1500),
        ("Bobbin thread (Type L)", "S20", 3.214339782655515 / 1500),
        ("Backing, pre-cut sheet", None, 1575 / 1500)]
    assert all(m["calculator"] == {"name": "embroidery-calculator", "version": "0.1.0"} for m in saved["materials"])

    # Version 1 is unchanged, and the stored file is what the API answered.
    status, stored = send(server, "GET", "/api/products/embroidered-tee/versions/1")
    assert status == 200
    assert stored == first
    status, stored = send(server, "GET", "/api/products/embroidered-tee/versions/2")
    assert stored == saved
    # The minutes route works out allowed minutes from the imported basic minutes, machine delay on the machine step.
    status, answer = send(server, "GET", "/api/products/embroidered-tee/versions/2/minutes")
    assert status == 200
    assert answer["steps"][1]["allowance_factor"] == "1.2"
    # Embroidery's minutes hold no allowance (its calc.py adds none): they are the step's basic minutes.
    assert answer["steps"][1]["basic_min"] == "2.2777777777777777"
    assert answer["imported"]["S20"]["allowance_included"] is False


def test_a_new_run_of_the_calculator_saves_the_next_version_with_its_figures(server: tuple[str, int]) -> None:
    first = new_product(server, "rerun-tee")
    _, second = do_import(server, first, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)

    def rerun(d: dict) -> None:
        d["app_version"] = "0.1.1"
        d["work_lines"][0]["minutes_per_unit"] = 2.5
        d["material_lines"] = d["material_lines"][:1]
    status, third = do_import(server, second, changed(EMBROIDERY, rerun),
                              [{"line": 1, "replace": "S20"}, {"line": 2, "replace": "S30"}],
                              [{"line": 1, "step": "S20"}], note="Logo enlarged")
    assert status == 201
    assert (third["sequence"]["version"], third["sequence"]["based_on_version"]) == (3, 2)
    assert third["sequence"]["note"] == "Imported from embroidery-calculator 0.1.1: Logo enlarged"
    s20 = third["operations"][1]
    assert (s20["op_id"], s20["basic_time_min"], s20["calculator"]["version"]) == ("S20", 2.5, "0.1.1")
    assert [op["op_id"] for op in third["operations"]] == ["S10", "S20", "S30"]
    # The new run's material lines replace the earlier run's on the steps it lands on: one answer per item, never two.
    # The earlier no-step line stays, since this run brings none on no step.
    assert [(m["item"], m.get("op_id"), m["calculator"]["version"]) for m in third["materials"]] == [
        ("Backing, pre-cut sheet", None, "0.1.0"), ("Needle thread: Thread item 1 (Color 1)", "S20", "0.1.1")]
    status, older = send(server, "GET", "/api/products/rerun-tee/versions/2")
    assert len(older["materials"]) == 4


def test_thread_consumption_lands_in_the_material_list(server: tuple[str, int]) -> None:
    first = new_product(server, "threaded-tee")
    status, saved = do_import(server, first, THREAD, [], [{"line": 1, "step": "S10"}, {"line": 2, "step": None}])
    assert status == 201
    assert [op["op_id"] for op in saved["operations"]] == ["S10"]
    assert saved["materials"] == [
        {"item": "Example needle thread", "unit": "lb", "quantity_per_piece": 0.0005488792339271295,
         "source": "entered", "calculator": {"name": "thread-consumption-calculator", "version": "0.2.0"},
         "op_id": "S10"},
        {"item": "Example looper thread", "unit": "lb", "quantity_per_piece": 0.0016500072152441242,
         "source": "entered", "calculator": {"name": "thread-consumption-calculator", "version": "0.2.0"}}]
    # Another calculator's import keeps these lines.
    status, later = do_import(server, saved, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    assert status == 201
    assert [m["calculator"]["name"] for m in later["materials"]] == ["thread-consumption-calculator"] * 2 + [
        "embroidery-calculator"] * 4


def test_the_panel_harness_lands_as_the_steps_of_a_harness_sequence(server: tuple[str, int]) -> None:
    first = new_product(server, "panel-harness")
    read = json.loads(HARNESS)
    work = [{"line": n, "new": {"kind": "manual"}} for n in range(1, len(read["work_lines"]) + 1)]
    materials = [{"line": n, "step": None} for n in range(1, len(read["material_lines"]) + 1)]
    status, saved = do_import(server, first, HARNESS, work, materials)
    assert status == 201
    imported = saved["operations"][1:]
    assert [op["op_id"] for op in imported] == [f"S{n}" for n in range(20, 310, 10)]
    assert [(op["operation"], op["source"]) for op in imported] == [
        (line["step"], line["source"]) for line in read["work_lines"]]
    assert [p["name"] for p in saved["phases"]] == ["Assembly", "Engineering", "Formboard area", "Panel area"]
    assert len(saved["materials"]) == 14

    # The harness calculator's minutes already hold its allowance (its calc.py: standard × (1 + allowance), 15% by
    # default; 1.035 = 0.9 × 1.15), so they are the step's allowed minutes: basic minutes are worked back from them
    # under the sequence's 15% personal and fatigue, and the minutes route gives back the file's minutes.
    assert imported[0]["basic_time_min"] == 0.9
    status, answer = send(server, "GET", "/api/products/panel-harness/versions/2/minutes")
    assert status == 200
    steps = {step["op_id"]: step for step in answer["steps"]}
    assert (steps["S20"]["basic_min"], steps["S20"]["allowed_min"]) == ("0.9", "1.035")
    for op, line in zip(imported, read["work_lines"]):
        allowed = Decimal(steps[op["op_id"]]["allowed_min"])
        if gsd.is_exact(Fraction(Decimal(repr(line["minutes"]))) / Fraction(Decimal("1.15"))):
            # Where the file's minutes ÷ the factor end as a decimal, the allowed minutes are the file's exactly.
            assert allowed == Decimal(repr(line["minutes"])), op["op_id"]
        else:
            # Else (a double such as 2.7024999999999997) the basic minutes are stored by the figure rule, 5 places.
            assert abs(allowed - Decimal(repr(line["minutes"]))) <= Decimal("0.000005") * Decimal("1.15"), op["op_id"]
    assert answer["imported"]["S20"] == {
        "calculator": {"name": "panel-harness-calculator", "version": read["app_version"]}, "allowance_included": True}


# ------------------------------------------------------------------------------------------------ read-only minutes

NUMBERS = itertools.count(1)


def imported(server: tuple[str, int], key: str) -> dict:
    first = new_product(server, f"{key}-{next(NUMBERS)}")
    status, saved = do_import(server, first, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    assert status == 201
    return saved


def save(server: tuple[str, int], saved: dict, edit) -> tuple[int, object]:
    sent = editor_content(saved, "Edited")
    edit(sent)
    return send(server, "POST", f"/api/products/{saved['sequence']['key']}/versions",
                {"based_on_version": saved["sequence"]["version"], "content": sent})


@pytest.mark.parametrize("edit", [
    lambda c: c["operations"][1].update(basic_time_min=2.0),
    lambda c: c["operations"][1].update(method="typed", source="entered"),
    lambda c: c["operations"][1].update(time_basis="per_bundle"),
    lambda c: c["operations"][1].update(machine_run_min=1.0),
    lambda c: c["operations"][1]["calculator"].update(version="9.9.9"),
])
def test_an_edit_of_imported_minutes_is_refused(server: tuple[str, int], edit) -> None:
    saved = imported(server, "read-only-tee")
    status, body = save(server, saved, edit)
    assert status == 422
    assert body["errors"] == ["S20: its minutes come from embroidery-calculator 0.1.0 and are read-only; import a new "
                              "run of the calculator to change them"]
    status, versions = send(server, "GET", f"/api/products/{saved['sequence']['key']}/versions")
    assert len(versions) == 2


def test_the_rest_of_an_imported_step_is_the_users_to_change(server: tuple[str, int]) -> None:
    saved = imported(server, "renamed-tee")
    status, body = save(server, saved, lambda c: c["operations"][1].update(operation="Embroider front logo",
                                                                            predecessors=["S10"]))
    assert status == 201
    assert body["operations"][1]["operation"] == "Embroider front logo"
    assert body["operations"][1]["basic_time_min"] == 2.2777777777777777
    # The material list is carried forward to the next version.
    assert body["materials"] == saved["materials"]


def test_a_calculator_step_is_made_only_by_an_import(server: tuple[str, int]) -> None:
    saved = new_product(server, "typed-calculator-tee")
    status, body = save(server, saved, lambda c: c["operations"].append(
        {**FIRST[0], "op_id": "S20", "step": 20, "method": "calculator",
         "calculator": {"name": "embroidery-calculator", "version": "0.1.0"}}))
    assert status == 422
    assert body["errors"] == ["S20: a step with method calculator is made only by importing a calculator's hand-off "
                              "file"]


def test_material_lines_are_never_sent_by_the_page(server: tuple[str, int]) -> None:
    saved = imported(server, "sent-materials-tee")
    status, body = save(server, saved, lambda c: c.update(materials=saved["materials"]))
    assert status == 422
    assert body["errors"] == ["materials: material lines come only from a calculator import"]


def test_removing_a_step_removes_its_material_lines(server: tuple[str, int]) -> None:
    saved = imported(server, "removed-step-tee")
    status, body = save(server, saved, lambda c: c.update(operations=[op for op in c["operations"]
                                                                      if op["op_id"] != "S20"]))
    assert status == 201
    assert [m["item"] for m in body["materials"]] == ["Backing, pre-cut sheet"]


# ------------------------------------------------------------------------------------------------ placements refused

@pytest.mark.parametrize("work, materials, message", [
    ([{"line": 1, "new": {"kind": "machine_held"}}], EMBROIDERY_MATERIALS, "work line 2 (Tend heads): pick where it lands"),
    ([{"line": 1, "new": {}}, {"line": 2, "new": {"kind": "manual"}}], EMBROIDERY_MATERIALS,
     "work line 1 (Embroider): pick its kind of step (manual, machine_held, bundle_handling)"),
    ([{"line": 1, "replace": "S10"}, {"line": 2, "new": {"kind": "manual"}}], EMBROIDERY_MATERIALS,
     "work line 1 (Embroider): step S10 was not imported from embroidery-calculator, so its minutes are not replaced"),
    (EMBROIDERY_WORK, EMBROIDERY_MATERIALS[:3] + [{"line": 4, "step": "S90"}],
     "material line 4 (Backing, pre-cut sheet): step S90 is not in the sequence"),
    (EMBROIDERY_WORK, EMBROIDERY_MATERIALS + [{"line": 4, "step": None}], "material line 4 (Backing, pre-cut sheet): "
                                                                          "placed twice"),
])
def test_a_placement_the_file_does_not_fit_is_refused_by_name(server: tuple[str, int], work, materials,
                                                               message: str) -> None:
    first = new_product(server, f"placement-{next(NUMBERS)}")
    status, body = do_import(server, first, EMBROIDERY, work, materials)
    assert status == 422
    assert message in body["errors"], body
    status, versions = send(server, "GET", f"/api/products/{first['sequence']['key']}/versions")
    assert len(versions) == 1


def test_an_import_with_a_refused_file_saves_nothing(server: tuple[str, int]) -> None:
    first = new_product(server, "refused-import-tee")
    status, body = do_import(server, first, changed(EMBROIDERY, lambda d: d.update(format_version=3)),
                             EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    assert status == 422
    assert body["errors"] == ["format_version 3: newer than the hand-off format this app reads (2); update the "
                              "Sequence builder"]


# ------------------------------------------------------------------------------------------------ review fixes

def test_a_harness_line_on_a_machine_step_works_back_its_machine_delay_too(server: tuple[str, int]) -> None:
    first = new_product(server, "harness-machine")
    read = json.loads(HARNESS)
    work = [{"line": 1, "new": {"kind": "machine_held"}}] + [{"line": n, "skip": True}
                                                           for n in range(2, len(read["work_lines"]) + 1)]
    materials = [{"line": n, "skip": True} for n in range(1, len(read["material_lines"]) + 1)]
    status, saved = do_import(server, first, HARNESS, work, materials)
    assert status == 201
    # 1.035 ÷ (1 + 0.15 + 0.05) = 0.8625, which gives back 1.035.
    assert saved["operations"][1]["basic_time_min"] == 0.8625
    status, answer = send(server, "GET", "/api/products/harness-machine/versions/2/minutes")
    assert answer["steps"][1]["allowed_min"] == "1.035"


@pytest.mark.parametrize("work, materials, message", [
    ([{"line": [1], "new": {"kind": "manual"}}, {"line": 2, "new": {"kind": "manual"}}], EMBROIDERY_MATERIALS,
     "work placement 1: its line [1] must be a line's number"),
    ([{"line": {"n": 1}, "new": {"kind": "manual"}}, {"line": 2, "new": {"kind": "manual"}}], EMBROIDERY_MATERIALS,
     "work placement 1: its line {'n': 1} must be a line's number"),
    (EMBROIDERY_WORK, EMBROIDERY_MATERIALS[:3] + [{"line": 4, "step": ["S10"]}],
     "material line 4 (Backing, pre-cut sheet): step ['S10'] must be a step's id, a line's number or null"),
    (EMBROIDERY_WORK, [{"line": 1, "new_step_of": {"line": 1}}] + EMBROIDERY_MATERIALS[1:],
     "material line 1 (Needle thread: Thread item 1 (Color 1)): new_step_of {'line': 1} must be a step's id, a "
     "line's number or null"),
    ([{"line": 1, "replace": ["S20"]}, {"line": 2, "new": {"kind": "manual"}}], EMBROIDERY_MATERIALS,
     "work line 1 (Embroider): replace ['S20'] must be a step's id, a line's number or null"),
])
def test_a_placement_that_is_a_list_or_an_object_is_refused_by_name(server: tuple[str, int], work, materials,
                                                                    message: str) -> None:
    first = new_product(server, f"shaped-{next(NUMBERS)}")
    status, body = do_import(server, first, EMBROIDERY, work, materials)
    assert status == 422
    assert message in body["errors"], body


def test_a_replace_takes_every_read_only_field_from_the_file(server: tuple[str, int]) -> None:
    # What the page sends for a replaced step's read-only fields is ignored: the file's figures land.
    second = imported(server, "replace-read-only")
    sent = editor_content(second)
    sent["operations"][1].update(basic_time_min=9.9, time_basis="per_bundle", machine_run_min=1.0, source="entered")
    status, third = send(server, "POST", f"/api/products/{second['sequence']['key']}/imports", {
        "based_on_version": 2, "content": sent, "file": EMBROIDERY,
        "work": [{"line": 1, "replace": "S20"}, {"line": 2, "replace": "S30"}],
        "materials": [{"line": n, "step": "S20"} for n in range(1, 5)]})
    assert status == 201
    s20 = third["operations"][1]
    assert (s20["basic_time_min"], s20["time_basis"], s20["source"], s20["method"]) == (
        2.2777777777777777, "per_piece", "derived", "calculator")
    assert "machine_run_min" not in s20


def test_a_replace_of_a_step_the_page_calls_imported_is_refused(server: tuple[str, int]) -> None:
    # Whether a step was imported is read from the version it is based on, never from the page.
    second = imported(server, "replace-typed")
    sent = editor_content(second)
    sent["operations"][0].update(method="calculator", calculator={"name": "embroidery-calculator", "version": "0.1.0"})
    status, body = send(server, "POST", f"/api/products/{second['sequence']['key']}/imports", {
        "based_on_version": 2, "content": sent, "file": EMBROIDERY,
        "work": [{"line": 1, "replace": "S10"}, {"line": 2, "replace": "S30"}],
        "materials": [{"line": n, "step": None} for n in range(1, 5)]})
    assert status == 422
    assert ("work line 1 (Embroider): step S10 was not imported from embroidery-calculator, so its minutes are not "
            "replaced") in body["errors"]


def test_a_replace_keeps_the_users_own_notes_and_adds_the_import_note_after_them(server: tuple[str, int]) -> None:
    second = imported(server, "replace-notes")
    assert second["operations"][1]["notes"] == "Imported from embroidery-calculator 0.1.0: Embroidery · Machine 2"
    sent = editor_content(second)
    sent["operations"][1]["notes"] = "Check hoop tension · " + second["operations"][1]["notes"]
    sent["operations"][2]["notes"] = "Two operators"
    rerun = changed(EMBROIDERY, lambda d: d.update(app_version="0.1.1"))
    status, third = send(server, "POST", f"/api/products/{second['sequence']['key']}/imports", {
        "based_on_version": 2, "content": sent, "file": rerun,
        "work": [{"line": 1, "replace": "S20"}, {"line": 2, "replace": "S30"}],
        "materials": [{"line": n, "step": "S20"} for n in range(1, 5)]})
    assert status == 201
    # The earlier import note is replaced by the new one; the user's own words stay, first.
    assert third["operations"][1]["notes"] == ("Check hoop tension · Imported from embroidery-calculator 0.1.1: "
                                               "Embroidery · Machine 2")
    assert third["operations"][2]["notes"] == ("Two operators · Imported from embroidery-calculator 0.1.1: "
                                               "Embroidery · Operator")


def test_a_second_embroidery_file_as_new_steps_keeps_the_first_files_lines(server: tuple[str, int]) -> None:
    first = new_product(server, "two-logos")
    _, second = do_import(server, first, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    back = changed(EMBROIDERY, lambda d: d["material_lines"][0].update(item="Needle thread: Thread item 2 (Color 2)"))
    status, third = do_import(server, second, back, EMBROIDERY_WORK,
                              [{"line": n, "new_step_of": 1} for n in range(1, 5)], note="Back logo")
    assert status == 201
    assert [op["op_id"] for op in third["operations"]] == ["S10", "S20", "S30", "S40", "S50"]
    # The first file's lines (three on S20, backing on no step) stay; the second file's land on its own new step S40.
    assert [(m["item"], m.get("op_id")) for m in third["materials"]] == [
        ("Needle thread: Thread item 1 (Color 1)", "S20"), ("Needle thread cones: Thread item 1 (Color 1)", "S20"),
        ("Bobbin thread (Type L)", "S20"), ("Backing, pre-cut sheet", None),
        ("Needle thread: Thread item 2 (Color 2)", "S40"), ("Needle thread cones: Thread item 1 (Color 1)", "S40"),
        ("Bobbin thread (Type L)", "S40"), ("Backing, pre-cut sheet", "S40")]
    # A run that brings lines on no step replaces that calculator's earlier no-step lines (the app's rule).
    status, fourth = do_import(server, third, back, [{"line": 1, "replace": "S40"}, {"line": 2, "replace": "S50"}],
                               [{"line": n, "step": "S40"} for n in range(1, 4)] + [{"line": 4, "step": None}])
    assert status == 201
    assert [(m["item"], m.get("op_id")) for m in fourth["materials"]][:3] == [
        ("Needle thread: Thread item 1 (Color 1)", "S20"), ("Needle thread cones: Thread item 1 (Color 1)", "S20"),
        ("Bobbin thread (Type L)", "S20")]
    assert [(m["item"], m.get("op_id")) for m in fourth["materials"]][3:] == [
        ("Needle thread: Thread item 2 (Color 2)", "S40"), ("Needle thread cones: Thread item 1 (Color 1)", "S40"),
        ("Bobbin thread (Type L)", "S40"), ("Backing, pre-cut sheet", None)]


def test_a_line_may_be_left_out_and_the_version_note_names_it(server: tuple[str, int]) -> None:
    first = new_product(server, "left-out")
    status, saved = do_import(server, first, EMBROIDERY, [{"line": 1, "new": {"kind": "machine_held"}},
                                                          {"line": 2, "skip": True}],
                              EMBROIDERY_MATERIALS[:3] + [{"line": 4, "skip": True}], note="Machine only")
    assert status == 201
    assert [op["op_id"] for op in saved["operations"]] == ["S10", "S20"]
    assert [m["item"] for m in saved["materials"]] == [
        "Needle thread: Thread item 1 (Color 1)", "Needle thread cones: Thread item 1 (Color 1)",
        "Bobbin thread (Type L)"]
    assert saved["sequence"]["note"] == ("Imported from embroidery-calculator 0.1.0 (not imported: work line 2 (Tend "
                                         "heads), material line 4 (Backing, pre-cut sheet)): Machine only")
    # A material line cannot belong to a work line left out.
    status, body = do_import(server, first, EMBROIDERY, [{"line": 1, "skip": True}, {"line": 2, "skip": True}],
                             EMBROIDERY_MATERIALS)
    assert status == 422
    assert "material line 1 (Needle thread: Thread item 1 (Color 1)): work line 1 lands as no new step" in body["errors"]


def test_a_metric_thread_file_lands_in_grams(server: tuple[str, int]) -> None:
    # The thread calculator's repository has one example, in US units (pounds, yd). Its exporter (backend/app/
    # exports.py, to_handoff) writes grams and unit m in metric units, so this copy of that example is edited to read
    # as a metric file would: the same lines in m and g.
    def metric(d: dict) -> None:
        for line in d["material_lines"]:
            line["unit"] = "m"
            line["quantity"] = line["quantity"] * 0.9144
            line["grams"] = line.pop("pounds") * 453.59237
    file = changed(THREAD, metric)
    status, read = preview(server, file)
    assert status == 200
    grams = [line["grams"] for line in json.loads(file)["material_lines"]]
    assert [(m["unit"], m["quantity_per_piece"], m["divided_by"]) for m in read["material_lines"]] == [
        ("g", grams[0], None), ("g", grams[1], None)]
    first = new_product(server, "metric-thread")
    status, saved = do_import(server, first, file, [], [{"line": 1, "step": "S10"}, {"line": 2, "step": None}])
    assert status == 201
    assert [(m["unit"], m["quantity_per_piece"]) for m in saved["materials"]] == [("g", grams[0]), ("g", grams[1])]
    # A unit the calculator does not write is refused by name.
    status, body = preview(server, changed(file, lambda d: d["material_lines"][0].update(unit="ft")))
    assert status == 422
    assert "material line 1 (Example needle thread): unit ft: thread-consumption-calculator writes yd or m" in \
        body["errors"]
