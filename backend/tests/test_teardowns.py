"""The table-mode teardown, through the real wiring: HTTP to the API, the API to SQLite and the videos folder (SPEC S5,
AC6, AC10, D1, D3).

A teardown takes a video uploaded through the browser, through the study's own upload code; each seam is marked on
playback and keeps one still; for each seam the user types its measured length (a value and a unit, in or cm, no
default unit), the sewing inputs the GSD formula takes and the library handling it adds. Each seam's draft basic time
is the GSD sewing formula on the measured length plus that handling; the save adds each seam as a GSD draft step tagged
derived, followed by a step for each starter step it adds as handling, to the next version (or a new product's version
1), deletes the video and keeps the seams and stills.

Known answers (AC6), worked by hand from the GSD formula (app/gsd.py, its sources there) at MTM100, 0.0006 minutes per
TMU (SPEC known answers), banded by RPM:
- a 20 in seam, guide M, stop A, 12 stitches per inch at 4000 RPM: MST = 12 ÷ (4000 × 0.0006) = 5 TMU per inch; the
  speed term is 1.03 (3000 to below 5000 RPM); sewing term = 5 × 20 × 1.2 × 1.03 = 123.6; TMU = 123.6 + 17 + 0 =
  140.6; minutes = 140.6 × 0.0006 = 0.08436.
- the same seam in cm (50.8 cm at 12 ÷ 2.54 stitches per cm is the same seam; here 50.8 cm at 5 per cm, a made-up
  density): MST = 5 ÷ 2.4 = 25/12; sewing term = 25/12 × 50.8 × 1.2 × 1.03 = 130.81; TMU = 147.81; minutes 0.088686.
- plus the GSD library handling code GX, 10.5 TMU (a made-up test library): TMU 151.1, minutes 0.09066.
- plus the starter step r04 (Trim threads, SMV 0.241, manual) at 15% personal and fatigue: its basic minutes are
  0.241 ÷ 1.15 = 0.20956521...; the seam's basic minutes are 0.09066 + 0.20956521... = 0.30022521..., 0.30023 by the
  figure rule (5 places, half up, from the exact sum).
- saved, the seam is its GSD step, 0.08436 basic minutes × 1.20 (15% + 5% machine delay) = 0.101232 allowed, and r04
  its own step, 0.20957 basic minutes (0.20956521... by the figure rule) × 1.15 = 0.2410055 allowed, which is what
  "Add from starter library" gives (the SMV, to within the 5 places basic minutes are stored to): 0.3422375 in all.
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import builtin_lists
from app.main import create_app
from tests.conftest import running
from tests.test_front_door import call
from tests.test_studies import STILL, VIDEO, errors, send, tag, videos

GX = {"system": "GSD", "name": "GSD test library", "version": "1", "source": "Made up for these tests",
      "licence_holder": "None", "codes": [{"code": "GX", "tmu": 10.5, "description": "Test handling GX"}]}
SETTINGS = {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
            "personal_fatigue_percent": 15, "machine_delay_percent": 5, "figure_name": "SAM"}


def seam(**over: Any) -> dict[str, Any]:
    """The 20 in seam of the known answer, with no handling."""
    return {"operation": "Close the side seam", "phase": "assembly", "length": {"value": 20, "unit": "in"},
            "rpm": 4000, "stitches_per_length": 12, "guide": "M", "stop": "A", "handling": [], **over}


@pytest.fixture(scope="module")
def server(site: Path):
    with running(create_app(site, db_path=site.parent / "test.db", demo=False)) as address:
        status, _, _ = send(address, "POST", "/api/libraries", json.dumps(GX).encode())
        assert status == 201
        yield address


def product(server: tuple[str, int], key: str) -> None:
    status, saved = call(server, "POST", f"/api/products/{key}/versions", {"based_on_version": None, "content": {
        "sequence": {"key": key, "product_name": f"Product {key}", "status": "draft"}, "settings": SETTINGS,
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": [{"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Join shoulders",
                        "kind": "machine_held", "predecessors": [], "method": "typed", "basic_time_min": 0.4,
                        "time_basis": "per_piece", "source": "entered"}]}})
    assert status == 201, saved


def started(server: tuple[str, int], key: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    status, found = call(server, "POST", f"/api/products/{key}/teardowns", body or {"version": 1})
    assert status == 201, found
    return found


def uploaded(server: tuple[str, int], teardown_id: int) -> None:
    status, _, raw = send(server, "PUT", f"/api/teardowns/{teardown_id}/video", VIDEO, {"content-type": "video/webm"})
    assert status == 200, raw


def marked(server: tuple[str, int], teardown_id: int, marks: list[float]) -> dict[str, Any]:
    found: Any = None
    for n, mark in enumerate(marks, start=1):
        status, found = call(server, "POST", f"/api/teardowns/{teardown_id}/seams", {"mark": mark})
        assert status == 200, found
        status, _, raw = send(server, "PUT", f"/api/teardowns/{teardown_id}/stills/{n}", STILL,
                              {"content-type": "image/jpeg"})
        assert status == 200, raw
    return found


def fill(server: tuple[str, int], teardown_id: int, n: int, body: dict[str, Any]) -> tuple[int, Any]:
    return call(server, "PUT", f"/api/teardowns/{teardown_id}/seams/{n}", body)


def ready(server: tuple[str, int], key: str, seams: list[dict[str, Any]]) -> dict[str, Any]:
    """A product with an open teardown of version 1: its video uploaded, each seam marked with its still and filled."""
    product(server, key)
    found = started(server, key)
    uploaded(server, found["id"])
    marked(server, found["id"], [1 + n for n in range(len(seams))])
    for n, body in enumerate(seams, start=1):
        status, found = fill(server, found["id"], n, body)
        assert status == 200, found
    return found


# AC6: a seam's draft time is the GSD sewing formula on the measured length plus the library handling.

def test_a_seam_is_the_gsd_formula_on_its_measured_length(server: tuple[str, int]) -> None:
    found = ready(server, "td-gsd", [seam()])
    figures = found["seams"][0]["figures"]
    assert figures["codes"] == "S20MA"
    [burst] = figures["gsd"]["bursts"]
    assert [burst["mst"], burst["speed"]["factor"], burst["sewing_term"], burst["tmu"]] == ["5", "1.03", "123.6",
                                                                                            "140.6"]
    assert [figures["basic_min"], figures["stored"]] == ["0.08436", 0.08436]
    assert found["complete"] is True


def test_a_seam_measured_in_cm_takes_its_density_per_cm(server: tuple[str, int]) -> None:
    found = ready(server, "td-cm", [seam(length={"value": 50.8, "unit": "cm"}, stitches_per_length=5)])
    figures = found["seams"][0]["figures"]
    assert figures["codes"] == "S50.8MA"
    assert figures["gsd"]["tmu_sum"] == "147.81"
    assert figures["basic_min"] == "0.088686"


def test_the_seam_adds_its_gsd_library_handling(server: tuple[str, int]) -> None:
    found = ready(server, "td-gx", [seam(handling=[{"from": "gsd_library", "key": "GX"}])])
    figures = found["seams"][0]["figures"]
    assert figures["codes"] == "S20MA GX"
    assert [figures["gsd"]["tmu_sum"], figures["basic_min"]] == ["151.1", "0.09066"]
    assert found["gsd_library"]["codes"] == [{"code": "GX", "tmu": "10.5", "description": "Test handling GX"}]


def test_the_seam_adds_its_starter_handling_worked_back_from_its_smv(server: tuple[str, int]) -> None:
    found = ready(server, "td-starter", [seam(handling=[{"from": "gsd_library", "key": "GX"},
                                                        {"from": "starter", "key": "r04"}])])
    figures = found["seams"][0]["figures"]
    assert figures["gsd_basic_min"] == "0.09066"
    assert figures["starter"] == [{"key": "r04", "en": "Trim threads", "es": "Cortar hilos", "kind": "manual",
                                   "study": "rahman-2023", "machine_type": "manual_table", "smv": "0.241",
                                   "allowance_factor": "1.15", "basic_min": "0.20957", "stored": 0.20957}]
    # The seam's total on the page; its GSD step stores its own minutes only.
    assert [figures["basic_min"], figures["stored"]] == ["0.30023", 0.09066]


def test_handling_offers_only_starter_steps_that_are_not_machine_sewn(server: tuple[str, int]) -> None:
    product(server, "td-kinds")
    found = started(server, "td-kinds")
    offered = [step["key"] for step in found["starter_steps"]]
    shipped = builtin_lists.SEED[builtin_lists.STARTER]["steps"]
    assert offered == [step["key"] for step in shipped if step["kind"] != "machine_held"]
    assert len(offered) == 12 and "r04" in offered and "r02" not in offered
    # A machine-sewn step picked anyway (r02, "Join the shoulders") is refused by name: it would count sewing twice.
    found = ready(server, "td-kinds-refused", [seam(handling=[{"from": "starter", "key": "r02"}])])
    figures = found["seams"][0]["figures"]
    assert figures["errors"] == ["Join the shoulders: a machine-sewn starter step is a sewn operation, not handling: "
                                 "add it in the step editor instead"]
    assert found["complete"] is False


# The save: the next version, its seams as draft steps tagged derived; the video gone, the stills kept.

def test_the_save_adds_a_gsd_step_tagged_derived_worked_out_again_by_the_same_function(server: tuple[str, int],
                                                                                        site: Path) -> None:
    found = ready(server, "td-save", [seam(handling=[{"from": "gsd_library", "key": "GX"}])])
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {})
    assert status == 201, answer
    saved = answer["version"]
    assert [saved["sequence"]["version"], saved["sequence"]["based_on_version"]] == [2, 1]
    assert saved["sequence"]["note"] == f"1 seam derived by teardown {found['id']}"
    step = saved["operations"][1]
    assert {key: step[key] for key in ("op_id", "step", "phase", "operation", "kind", "method", "codes", "sewing",
                                       "tmu", "basic_time_min", "source", "predecessors")} == {
        "op_id": f"T{found['id']}-1", "step": 20, "phase": "assembly", "operation": "Close the side seam",
        "kind": "machine_held", "method": "GSD", "codes": "S20MA GX",
        "sewing": {"rpm": 4000, "stitches_per_length": 12, "length_unit": "in"}, "tmu": 151.1,
        "basic_time_min": 0.09066, "source": "derived", "predecessors": []}
    assert saved["operations"][0]["op_id"] == "S10"
    # Version 1 is unchanged; the teardown is saved; the video is gone and the still kept.
    status, first = call(server, "GET", "/api/products/td-save/versions/1")
    assert [op["op_id"] for op in first["operations"]] == ["S10"]
    kept = answer["teardown"]
    assert [kept["status"], kept["saved_version"], kept["video"]] == ["saved", 2, False]
    assert not any(name.startswith(f"teardown-{found['id']}") for name in videos(site))
    status, _, _ = send(server, "GET", f"/api/teardowns/{found['id']}/video")
    assert status == 404
    status, headers, raw = send(server, "GET", f"/api/teardowns/{found['id']}/stills/1")
    assert [status, headers["content-type"], raw] == [200, "image/jpeg", STILL]
    # The seam keeps the figures it was saved with, even after a newer GSD library changes its handling code.
    newer = {**GX, "version": "2", "codes": [{"code": "GX", "tmu": 99, "description": "Changed GX"}]}
    assert send(server, "POST", "/api/libraries", json.dumps(newer).encode())[0] == 201
    try:
        status, again = call(server, "GET", f"/api/teardowns/{found['id']}")
        assert [status, again["seams"][0]["figures"]["basic_min"]] == [200, "0.09066"]
    finally:
        assert send(server, "POST", "/api/libraries", json.dumps({**GX, "version": "3"}).encode())[0] == 201


def test_a_seam_with_starter_handling_is_its_gsd_step_then_each_handling_step(server: tuple[str, int]) -> None:
    found = ready(server, "td-save-starter", [seam(handling=[{"from": "starter", "key": "r04"},
                                                             {"from": "starter", "key": "r04"}]),
                                              seam(operation="Hem the bottom")])
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {"lang": "es"})
    assert status == 201, answer
    t = found["id"]
    ops = answer["version"]["operations"][1:]
    assert [(op["op_id"], op["step"], op["method"], op["source"], op["kind"]) for op in ops] == [
        (f"T{t}-1", 20, "GSD", "derived", "machine_held"), (f"T{t}-1-h1", 30, "estimate", "estimated", "manual"),
        (f"T{t}-1-h2", 40, "estimate", "estimated", "manual"), (f"T{t}-2", 50, "GSD", "derived", "machine_held")]
    sewing, handling = ops[0], ops[1]
    # The seam's step keeps its codes and sewing inputs, so its minutes recompute from them.
    assert [sewing["codes"], sewing["sewing"], sewing["basic_time_min"]] == [
        "S20MA", {"rpm": 4000, "stitches_per_length": 12, "length_unit": "in"}, 0.08436]
    status, again = call(server, "POST", "/api/codes/evaluate", {
        "system": "GSD", "codes": sewing["codes"], "pace_level": "MTM100", "speed_term": "banded_rpm",
        "sewing": sewing["sewing"]})
    assert [status, again["basic_min"]] == [200, "0.08436"]
    # The handling step is the starter step as "Add from starter library" adds it, named in the save's language.
    assert {key: handling[key] for key in ("phase", "operation", "machine_tool", "basic_time_min", "time_basis",
                                           "predecessors", "notes")} == {
        "phase": "assembly", "operation": "Cortar hilos", "machine_tool": "Manual table", "basic_time_min": 0.20957,
        "time_basis": "per_piece", "predecessors": [],
        "notes": f'Derived by teardown {t}, seam 1 ("Close the side seam"), its handling: starter step "Trim threads", '
                 "Rahman et al. 2023, IJIM 17(3), estimate"}
    status, route = call(server, "POST", "/api/starter-steps/basic", {"smv": 0.241, "kind": "manual",
                                                                      "settings": SETTINGS})
    assert route["basic_time_min"] == handling["basic_time_min"]
    # Through the minutes route: the GSD step at its machine factor, the handling at its own, whose allowed minutes are
    # the starter route's (the SMV to within the stored 5 places), and the seam the sum of the two.
    status, minutes = call(server, "GET", "/api/products/td-save-starter/versions/2/minutes")
    allowed = {step["op_id"]: step["allowed_min"] for step in minutes["steps"]}
    assert [allowed[f"T{t}-1"], allowed[f"T{t}-1-h1"], route["allowed_min"]] == ["0.101232", "0.2410055", "0.2410055"]
    assert Decimal(allowed[f"T{t}-1"]) + Decimal(allowed[f"T{t}-1-h1"]) == Decimal("0.3422375")
    assert abs(Decimal(allowed[f"T{t}-1-h1"]) - Decimal("0.241")) < Decimal("0.00001")


def test_a_teardown_that_starts_a_product_saves_its_version_1(server: tuple[str, int]) -> None:
    found = started(server, "td-new", {"product_name": "Teardown tee", "settings": SETTINGS})
    assert [found["version"], found["product_name"]] == [None, "Teardown tee"]
    # A new product's seams take a phase from the phase lists.
    assert "closure" in [phase["key"] for phase in found["phases"]]
    uploaded(server, found["id"])
    marked(server, found["id"], [1, 2])
    assert fill(server, found["id"], 1, seam(phase="closure"))[0] == 200
    assert fill(server, found["id"], 2, seam(phase="hemming", operation="Hem the bottom"))[0] == 200
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {"lang": "es"})
    assert status == 201, answer
    saved = answer["version"]
    assert [saved["sequence"]["key"], saved["sequence"]["product_name"], saved["sequence"]["version"],
            saved["sequence"]["based_on_version"]] == ["td-new", "Teardown tee", 1, None]
    assert saved["phases"] == [{"key": "closure", "name": "Cierre"}, {"key": "hemming", "name": "Dobladillo"}]
    assert [op["basic_time_min"] for op in saved["operations"]] == [0.08436, 0.08436]
    assert [op["step"] for op in saved["operations"]] == [10, 20]
    # The products screen finds it again among the teardowns that start a product.
    status, listed = call(server, "GET", "/api/teardowns")
    assert [status, [(row["id"], row["status"]) for row in listed if row["product_key"] == "td-new"]] == [
        200, [(found["id"], "saved")]]


def test_a_product_that_exists_starts_its_teardown_from_a_version(server: tuple[str, int]) -> None:
    product(server, "td-exists")
    status, answer = call(server, "POST", "/api/products/td-exists/teardowns",
                          {"product_name": "Again", "settings": SETTINGS})
    assert status == 409
    assert answer["detail"] == "product 'td-exists' already exists: start the teardown from one of its versions"


def test_a_new_products_settings_are_checked_when_it_starts(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/products/td-bad/teardowns",
                          {"product_name": "Bad", "settings": {**SETTINGS, "pace_level": "fast"}})
    assert status == 422
    assert any("pace_level" in message for message in answer["errors"]), answer


# Refusals, each naming the seam and the field.

@pytest.mark.parametrize(("change", "message"), [
    ({"length": {"value": 20}}, "seam 1: the measured length needs its unit, in or cm: it has no default"),
    ({"length": {"value": 20, "unit": ""}}, "seam 1: the measured length needs its unit, in or cm: it has no default"),
    ({"length": {"value": 20, "unit": "mm"}}, 'seam 1: the length unit mm is not in or cm'),
    ({"length": {"unit": "in"}}, "seam 1: type the measured length"),
    ({"length": {"value": 0, "unit": "in"}}, "seam 1: the length must be above 0"),
    ({"rpm": None}, "seam 1: RPM None must be a number"),
    ({"guide": ""}, "seam 1: pick the guide, N, L, M or H"),
    ({"stop": "D"}, "seam 1: pick the stop, A, B or C"),
    ({"operation": " "}, "seam 1: name the step"),
    ({"phase": "closure"}, "seam 1: pick its phase (assembly)"),
    ({"handling": [{"from": "elsewhere", "key": "GX"}]},
     "seam 1: handling 1 is a GSD library code or a starter step, picked from its list"),
])
def test_a_seam_is_refused_naming_what_is_missing(server: tuple[str, int], change: dict[str, Any],
                                                  message: str) -> None:
    key = f"td-refuse-{tag(json.dumps(change))}"
    product(server, key)
    found = started(server, key)
    uploaded(server, found["id"])
    marked(server, found["id"], [1])
    status, answer = fill(server, found["id"], 1, seam(**change))
    assert status == 422
    assert message in answer["errors"], answer["errors"]


def test_sewing_settings_left_out_are_each_named(server: tuple[str, int]) -> None:
    product(server, "td-settings")
    found = started(server, "td-settings")
    uploaded(server, found["id"])
    marked(server, found["id"], [1])
    body = seam()
    del body["rpm"], body["stitches_per_length"]
    status, answer = fill(server, found["id"], 1, body)
    assert status == 422
    assert answer["errors"] == ["seam 1: a sewing code needs the step's RPM",
                                "seam 1: a sewing code needs the step's stitch density"]


def test_a_handling_code_not_in_the_library_refuses_the_save_by_name(server: tuple[str, int]) -> None:
    found = ready(server, "td-missing", [seam(handling=[{"from": "gsd_library", "key": "GZ"}])])
    # The newest test library's version: another test here loads a newer one.
    version = found["gsd_library"]["version"]
    assert found["seams"][0]["figures"]["errors"] == [f"GZ: not in the GSD library GSD test library {version}"]
    assert found["complete"] is False
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {})
    assert status == 422
    assert answer["errors"] == [f"seam 1: GZ: not in the GSD library GSD test library {version}"]


def test_a_seam_needs_the_video_and_marks_after_the_last(server: tuple[str, int]) -> None:
    product(server, "td-marks")
    found = started(server, "td-marks")
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/seams", {"mark": 1})
    assert status == 409
    assert answer["detail"] == f"teardown {found['id']} has no video to mark yet: upload it first"
    uploaded(server, found["id"])
    marked(server, found["id"], [2])
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/seams", {"mark": 2})
    assert status == 422
    assert answer["errors"] == ["mark: 2 s is not after seam 1's mark"]


def test_the_save_waits_for_every_seams_details_and_still(server: tuple[str, int]) -> None:
    product(server, "td-wait")
    found = started(server, "td-wait")
    uploaded(server, found["id"])
    marked(server, found["id"], [1])
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/seams", {"mark": 2})
    assert status == 200
    assert fill(server, found["id"], 1, seam())[0] == 200
    assert fill(server, found["id"], 2, seam())[0] == 200
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {})
    assert status == 409
    assert answer["detail"] == "seams 2 have no still yet: undo back to them and mark them again"
    # Taking the last seam back takes its details too.
    status, answer = call(server, "DELETE", f"/api/teardowns/{found['id']}/seams/last")
    assert [status, len(answer["seams"])] == [200, 1]
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/seams", {"mark": 2})
    status, answer = call(server, "POST", f"/api/teardowns/{found['id']}/save", {})
    assert status == 409
    assert answer["detail"] == "seams 2 have no details yet: fill them in first"


def test_a_saved_teardown_is_never_changed(server: tuple[str, int]) -> None:
    found = ready(server, "td-kept", [seam()])
    assert call(server, "POST", f"/api/teardowns/{found['id']}/save", {})[0] == 201
    closed = f"teardown {found['id']} is saved: its seams and stills are kept as they are"
    for method, path, body in [("POST", "seams", {"mark": 9}), ("PUT", "seams/1", seam()),
                               ("DELETE", "seams/last", None), ("POST", "save", {})]:
        status, answer = call(server, method, f"/api/teardowns/{found['id']}/{path}", body)
        assert [status, answer["detail"]] == [409, closed], (method, path)
    status, _, raw = send(server, "PUT", f"/api/teardowns/{found['id']}/stills/1", STILL, {"content-type": "image/jpeg"})
    assert [status, errors(raw)] == [409, [closed]]
    status, answer = call(server, "DELETE", f"/api/teardowns/{found['id']}")
    assert [status, answer["detail"]] == [409, closed]


def test_an_open_teardown_is_discarded_with_its_video_and_stills(server: tuple[str, int], site: Path) -> None:
    found = ready(server, "td-discard", [seam()])
    assert any(name.startswith(f"teardown-{found['id']}.") for name in videos(site))
    status, answer = call(server, "DELETE", f"/api/teardowns/{found['id']}")
    assert [status, answer] == [200, {"discarded": found["id"]}]
    assert not any(name.startswith(f"teardown-{found['id']}") for name in videos(site))
    status, _ = call(server, "GET", f"/api/teardowns/{found['id']}")
    assert status == 404
    status, _, _ = send(server, "GET", f"/api/teardowns/{found['id']}/stills/1")
    assert status == 404


def test_the_upload_is_the_studys_refusing_another_type_by_name(server: tuple[str, int]) -> None:
    product(server, "td-type")
    found = started(server, "td-type")
    status, _, raw = send(server, "PUT", f"/api/teardowns/{found['id']}/video", b"not a video",
                          {"content-type": "text/plain"})
    assert [status, errors(raw)] == [415, ['a video of type text/plain is not taken: upload an MP4, MOV or WebM '
                                           'video']]


def test_demo_mode_starts_no_teardown(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "demo.db", demo=True)) as demo:
        status, answer = call(demo, "POST", "/api/products/td-demo/teardowns",
                              {"product_name": "Demo", "settings": SETTINGS})
        assert status == 403
        assert answer["detail"].startswith("video upload is off on this install")
