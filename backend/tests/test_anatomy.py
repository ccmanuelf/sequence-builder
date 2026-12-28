"""The Anatomy reveal's manual path and the teardown's correction of its map, through the real wiring: HTTP to the API,
the API to SQLite (SPEC S6, D1, D8, AC1, AC10).

A parts map takes pictures (PNG or JPEG, checked by their first bytes, kept in the database). Each part is a box on one
picture, with its name, its phase and the library steps it takes: starter steps and codes of the newest loaded library
of each coded system. The save adds one draft step per pick, tagged estimated, to the next version (or a new product's
version 1) and freezes the map with each part's op ids. A later teardown of that version may name a part per seam; its
save replaces the part's estimated steps with its derived steps, and the map records the correction.

Known answers, worked by hand at MTM100, 15% personal and fatigue and 5% machine delay:
- the starter step r04 (Trim threads, SMV 0.241, manual): basic minutes 0.241 ÷ 1.15 = 0.20956521..., 0.20957 by the
  figure rule; r12 (Sew the side seams, SMV 0.764, machine-sewn): 0.764 ÷ 1.2 = 0.63666..., 0.63667.
- the made-up MTM-SD code XY1, 10.5 TMU: 10.5 × 0.0006 = 0.0063 minutes.
- a part with r04 and XY1: 0.20956521... + 0.0063 = 0.21586521..., 0.21587.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.main import create_app
from tests.conftest import running
from tests.test_front_door import call
from tests.test_studies import errors, send, tag
from tests.test_teardowns import GX, SETTINGS, fill, marked, seam, started, uploaded

XY = {"system": "MTM-SD", "name": "MTM-SD test library", "version": "1", "source": "Made up for these tests",
      "licence_holder": "None", "codes": [{"code": "XY1", "tmu": 10.5, "description": "Test reach XY1"}]}
PNG = b"\x89PNG\r\n\x1a\n" + b"a small picture"
JPEG = b"\xff\xd8\xff\xe0" + b"a small picture" + b"\xff\xd9"
BOX = {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.25}


@pytest.fixture(scope="module")
def server(site: Path):
    with running(create_app(site, db_path=site.parent / "anatomy.db", demo=False, max_picture_bytes=1024)) as address:
        for library in (GX, XY):
            status, _, _ = send(address, "POST", "/api/libraries", json.dumps(library).encode())
            assert status == 201
        yield address


def product(server: tuple[str, int], key: str, operations: list[dict[str, Any]] | None = None) -> None:
    status, saved = call(server, "POST", f"/api/products/{key}/versions", {"based_on_version": None, "content": {
        "sequence": {"key": key, "product_name": f"Product {key}", "status": "draft"}, "settings": SETTINGS,
        "phases": [{"key": "assembly", "name": "Assembly"}, {"key": "finishing", "name": "Finishing"}],
        "operations": operations or [{"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Join shoulders",
                                      "kind": "machine_held", "predecessors": [], "method": "typed",
                                      "basic_time_min": 0.4, "time_basis": "per_piece", "source": "entered"}]}})
    assert status == 201, saved


def start(server: tuple[str, int], key: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    status, found = call(server, "POST", f"/api/products/{key}/anatomies", body or {"version": 1})
    assert status == 201, found
    return found


def picture(server: tuple[str, int], anatomy_id: int, raw: bytes = PNG, kind: str = "image/png") -> tuple[int, Any]:
    status, _, body = send(server, "POST", f"/api/anatomies/{anatomy_id}/pictures", raw, {"content-type": kind})
    return status, json.loads(body)


def part(**over: Any) -> dict[str, Any]:
    return {"name": "Hem", "phase": "finishing", "picture": 1, "box": BOX, "picks": ["starter:r04"], **over}


def put_parts(server: tuple[str, int], anatomy_id: int, parts: list[dict[str, Any]]) -> tuple[int, Any]:
    return call(server, "PUT", f"/api/anatomies/{anatomy_id}/parts", {"parts": parts})


def mapped(server: tuple[str, int], key: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    """A product with an open parts map of version 1: one picture uploaded and the parts set."""
    product(server, key)
    found = start(server, key)
    assert picture(server, found["id"])[0] == 200
    status, found = put_parts(server, found["id"], parts)
    assert status == 200, found
    return found


def saved(server: tuple[str, int], anatomy_id: int, lang: str = "en") -> dict[str, Any]:
    status, answer = call(server, "POST", f"/api/anatomies/{anatomy_id}/save", {"lang": lang})
    assert status == 201, answer
    return answer


# What an install takes.

def test_an_install_names_the_pictures_it_takes_and_the_ai_drafts_state(site: Path, tmp_path: Path,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with running(create_app(site, db_path=tmp_path / "features.db", demo=False)) as address:
        features = call(address, "GET", "/api/features")[1]
    assert {key: features[key] for key in ("picture_upload", "max_picture_bytes", "picture_types", "ai_draft")} == {
        "picture_upload": True, "max_picture_bytes": 2 * 1024 * 1024, "picture_types": ["image/png", "image/jpeg"],
        "ai_draft": {"demo": False, "on": False, "cli_found": False, "notice_confirmed_at": None}}


# Pictures.

def test_a_picture_is_kept_numbered_and_served_back_as_it_was_sent(server: tuple[str, int]) -> None:
    product(server, "an-pic")
    found = start(server, "an-pic")
    assert [found["status"], found["version"], found["pictures"], found["parts"]] == ["open", 1, [], []]
    assert picture(server, found["id"])[0] == 200
    status, found = picture(server, found["id"], JPEG, "image/jpeg")
    assert status == 200
    assert found["pictures"] == [{"n": 1, "media": "image/png"}, {"n": 2, "media": "image/jpeg"}]
    status, headers, raw = send(server, "GET", f"/api/anatomies/{found['id']}/pictures/2")
    assert [status, headers["content-type"], raw] == [200, "image/jpeg", JPEG]


@pytest.mark.parametrize(("raw", "kind", "status", "message"), [
    (b"%PDF-1.7 a page", "application/pdf", 415,
     "a PDF is not taken: save each page you need as a PNG or JPEG picture and upload that"),
    (b"GIF89a a picture", "image/gif", 415, "a picture of type image/gif is not taken: upload a PNG or JPEG picture"),
    (JPEG, "image/png", 415, "the file is not the image/png picture it says it is"),
    (b"%PDF-1.7 a page", "image/png", 415,
     "the file is a PDF, not the picture it says it is: save each page as a PNG or JPEG picture"),
    (b"", "image/png", 422, "the picture is empty"),
    (PNG + b"x" * 2000, "image/png", 413, "the picture is larger than 1024 bytes"),
])
def test_a_picture_is_refused_by_name(server: tuple[str, int], raw: bytes, kind: str, status: int,
                                      message: str) -> None:
    key = f"an-bad-{len(raw)}-{kind.replace('/', '-')}-{raw[:2].hex()}"
    product(server, key)
    found = start(server, key)
    answer = send(server, "POST", f"/api/anatomies/{found['id']}/pictures", raw, {"content-type": kind})
    assert answer[0] == status
    assert errors(answer[2]) == [message]
    assert call(server, "GET", f"/api/anatomies/{found['id']}")[1]["pictures"] == []


def test_a_picture_a_part_is_marked_on_stays_until_the_part_goes(server: tuple[str, int]) -> None:
    found = mapped(server, "an-remove", [part()])
    assert picture(server, found["id"], JPEG, "image/jpeg")[0] == 200
    status, answer = call(server, "DELETE", f"/api/anatomies/{found['id']}/pictures/1")
    assert [status, answer["detail"]] == [409, "picture 1 holds parts 1: remove them or move them first"]
    status, answer = call(server, "DELETE", f"/api/anatomies/{found['id']}/pictures/2")
    assert [status, answer["pictures"]] == [200, [{"n": 1, "media": "image/png"}]]


# Parts and their figures.

def test_a_part_shows_each_picks_basic_minutes_and_its_total(server: tuple[str, int]) -> None:
    found = mapped(server, "an-fig", [part(picks=["starter:r04", "MTM-SD:XY1"])])
    [shown] = found["parts"]
    assert [shown["n"], shown["name"], shown["phase"], shown["picture"], shown["box"], shown["ai"]] == [
        1, "Hem", "finishing", 1, BOX, False]
    figures = shown["figures"]
    assert figures["errors"] == []
    starter, coded = figures["picks"]
    assert [starter["id"], starter["smv"], starter["allowance_factor"], starter["basic_min"]] == [
        "starter:r04", "0.241", "1.15", "0.20957"]
    assert [coded["id"], coded["tmu"], coded["basic_min"], coded["library"]] == [
        "MTM-SD:XY1", "10.5", "0.0063", {"name": "MTM-SD test library", "version": "1"}]
    assert figures["basic_min"] == "0.21587"
    assert [found["complete"], found["missing"]] == [True, []]
    offered = [option["id"] for option in found["options"]]
    assert "starter:r12" in offered and "MTM-SD:XY1" in offered and "GSD:GX" in offered


@pytest.mark.parametrize(("change", "message"), [
    ({"picks": ["starter:nope"]}, 'part 1: starter:nope is not a step of the starter library or of a newest loaded '
                                  'library'),
    ({"picks": ["MTM-1:XY1"]}, "part 1: MTM-1:XY1 is not a step of the starter library or of a newest loaded library"),
    ({"box": {"x": 0.8, "y": 0.2, "w": 0.3, "h": 0.25}},
     "part 1: its box must stay inside the picture (x + w and y + h at most 1)"),
    ({"box": {"x": 0.1, "y": 0.2, "w": 0, "h": 0.25}}, "part 1: its box's w and h must be above 0"),
    ({"box": {"x": 0.1, "y": 0.2, "w": 0.3}}, "part 1: its box needs h"),
    ({"box": {**BOX, "z": 1}}, "part 1: z is not a box field"),
    ({"picture": 7}, "part 1: its picture must be one of the map's pictures (1)"),
    ({"phase": "nowhere"}, "part 1: pick its phase (assembly, finishing)"),
    ({"name": " "}, "part 1: name the part"),
    ({"colour": "red"}, "part 1: colour is not a part field"),
    ({"ai": True}, "part 1: no AI draft was made for this map, so no part came from one"),
])
def test_a_part_is_refused_naming_the_part_and_the_field(server: tuple[str, int], change: dict[str, Any],
                                                         message: str) -> None:
    found = mapped(server, f"an-refuse-{tag(json.dumps(change, sort_keys=True))}", [])
    status, answer = put_parts(server, found["id"], [part(**change)])
    assert status == 422
    assert answer["errors"] == [message]


def test_two_parts_with_one_name_are_refused_naming_both(server: tuple[str, int]) -> None:
    found = mapped(server, "an-twice", [])
    status, answer = put_parts(server, found["id"], [part(), part(name="Side seam"), part(name="  hEM ")])
    assert status == 422
    assert answer["errors"] == ['part 3: its name "hEM" is the name of part 1 too; name each part once']
    assert call(server, "GET", f"/api/anatomies/{found['id']}")[1]["parts"] == []


def test_a_part_kept_without_its_phase_or_picks_is_named_until_it_has_them(server: tuple[str, int]) -> None:
    found = mapped(server, "an-missing", [part(phase=None, picks=[])])
    assert found["missing"] == ["part 1: pick its phase", "part 1: pick at least one library step"]
    status, answer = call(server, "POST", f"/api/anatomies/{found['id']}/save", {"lang": "en"})
    assert status == 422
    assert answer["errors"] == ["part 1: pick its phase", "part 1: pick at least one library step"]
    status, answer = call(server, "POST", f"/api/anatomies/{mapped(server, 'an-none', [])['id']}/save", {})
    assert status == 409
    assert answer["detail"].endswith("has no part marked yet")


# The save: the next version, each pick a draft step tagged estimated; the map frozen with its links.

def test_the_save_makes_the_next_version_with_each_pick_tagged_estimated(server: tuple[str, int]) -> None:
    found = mapped(server, "an-save", [part(picks=["starter:r04", "MTM-SD:XY1"]),
                                       part(name="Side seam", phase="assembly", box={"x": 0, "y": 0, "w": 1, "h": 1},
                                            picks=["starter:r12"])])
    answer = saved(server, found["id"])
    version = answer["version"]
    assert [version["sequence"]["version"], version["sequence"]["based_on_version"]] == [2, 1]
    assert version["sequence"]["note"] == f"Anatomy reveal {found['id']}: 2 parts, 3 steps estimated"
    ops = {op["op_id"]: op for op in version["operations"]}
    a = found["id"]
    assert list(ops) == ["S10", f"A{a}-1-1", f"A{a}-1-2", f"A{a}-2-1"]
    trim, reach, side = ops[f"A{a}-1-1"], ops[f"A{a}-1-2"], ops[f"A{a}-2-1"]
    assert {key: trim[key] for key in ("step", "phase", "operation", "kind", "method", "basic_time_min", "source",
                                       "predecessors", "time_basis", "machine_tool", "notes")} == {
        "step": 20, "phase": "finishing", "operation": "Trim threads", "kind": "manual", "method": "estimate",
        "basic_time_min": 0.20957, "source": "estimated", "predecessors": [], "time_basis": "per_piece",
        "machine_tool": "Manual table",
        "notes": f'Estimated by anatomy reveal {a}, part 1 ("Hem"): starter step "Trim threads", '
                 "Rahman et al. 2023, IJIM 17(3), estimate"}
    assert {key: reach[key] for key in ("step", "kind", "method", "codes", "tmu", "basic_time_min", "source",
                                        "library", "notes")} == {
        "step": 30, "kind": "manual", "method": "MTM-SD", "codes": "XY1", "tmu": 10.5, "basic_time_min": 0.0063,
        "source": "estimated", "library": {"name": "MTM-SD test library", "version": "1"},
        "notes": f'Estimated by anatomy reveal {a}, part 1 ("Hem"): MTM-SD library "MTM-SD test library" 1, code XY1, '
                 "estimate"}
    assert [side["step"], side["kind"], side["basic_time_min"], side["phase"]] == [40, "machine_held", 0.63667,
                                                                                   "assembly"]
    # Allowed minutes, through the minutes route: each starter step's is its SMV to the 5 places basic minutes keep.
    minutes = {row["op_id"]: row["allowed_min"] for row in
               call(server, "GET", "/api/products/an-save/versions/2/minutes")[1]["steps"]}
    assert [minutes[f"A{a}-1-1"], minutes[f"A{a}-2-1"]] == ["0.2410055", "0.764004"]
    # Version 1 is unchanged; the map is saved and frozen with each part's op ids; its pictures stay.
    assert [op["op_id"] for op in call(server, "GET", "/api/products/an-save/versions/1")[1]["operations"]] == ["S10"]
    kept = answer["anatomy"]
    assert [kept["status"], kept["saved_version"]] == ["saved", 2]
    assert [row["op_ids"] for row in kept["parts"]] == [[f"A{a}-1-1", f"A{a}-1-2"], [f"A{a}-2-1"]]
    assert kept["parts"][0]["figures"]["basic_min"] == "0.21587"
    status, headers, raw = send(server, "GET", f"/api/anatomies/{a}/pictures/1")
    assert [status, raw] == [200, PNG]


def test_a_saved_map_is_never_changed(server: tuple[str, int]) -> None:
    found = mapped(server, "an-frozen", [part()])
    saved(server, found["id"])
    for method, path, body in (("PUT", "parts", {"parts": []}), ("DELETE", "pictures/1", None),
                               ("POST", "save", {})):
        status, answer = call(server, method, f"/api/anatomies/{found['id']}/{path}", body)
        assert status == 409, path
        assert answer["detail"] == f"parts map {found['id']} is saved: its pictures, parts and links are kept as they are"
    status, _, _ = send(server, "POST", f"/api/anatomies/{found['id']}/pictures", PNG, {"content-type": "image/png"})
    assert status == 409
    status, answer = call(server, "DELETE", f"/api/anatomies/{found['id']}")
    assert status == 409


def test_a_new_products_map_saves_its_version_1(server: tuple[str, int]) -> None:
    found = start(server, "an-new", {"product_name": "New shirt", "settings": SETTINGS})
    assert [found["version"], found["product_name"]] == [None, "New shirt"]
    assert picture(server, found["id"])[0] == 200
    assert put_parts(server, found["id"], [part(phase="hemming", picks=["starter:r17"])])[0] == 200
    version = saved(server, found["id"], "es")["version"]
    assert [version["sequence"]["version"], version["sequence"]["based_on_version"]] == [1, None]
    assert version["phases"] == [{"key": "hemming", "name": "Dobladillo"}]
    assert [op["operation"] for op in version["operations"]] == ["Dobladillar el bajo"]
    assert [row["id"] for row in call(server, "GET", "/api/anatomies")[1]] [:1] == [found["id"]]
    status, answer = call(server, "POST", "/api/products/an-new/anatomies", {"product_name": "Again",
                                                                             "settings": SETTINGS})
    assert [status, answer["detail"]] == [409, "product 'an-new' already exists: start the parts map from one of its "
                                               "versions"]


def test_an_open_map_is_discarded_with_its_pictures(server: tuple[str, int]) -> None:
    found = mapped(server, "an-discard", [part()])
    status, answer = call(server, "DELETE", f"/api/anatomies/{found['id']}")
    assert [status, answer] == [200, {"discarded": found["id"]}]
    assert call(server, "GET", f"/api/anatomies/{found['id']}")[0] == 404
    assert send(server, "GET", f"/api/anatomies/{found['id']}/pictures/1")[0] == 404


def test_demo_mode_maps_and_saves_by_hand_and_refuses_the_ai_draft(site: Path, tmp_path: Path) -> None:
    # SPEC S6, D8: the public demo stays manual, and the manual Anatomy reveal works there; D1 turns off only AI and
    # video upload.
    with running(create_app(site, db_path=tmp_path / "demo.db", demo=True)) as address:
        product(address, "an-demo")
        features = call(address, "GET", "/api/features")[1]
        assert [features["picture_upload"], features["video_upload"], features["ai_draft"]["demo"]] == [
            True, False, True]
        found = start(address, "an-demo")
        assert picture(address, found["id"])[0] == 200
        assert put_parts(address, found["id"], [part()])[0] == 200
        status, answer = call(address, "POST", f"/api/anatomies/{found['id']}/ai-draft")
        assert [status, answer["detail"]] == [403, "the public demo never calls AI: mark the parts by hand"]
        version = saved(address, found["id"])["version"]
        assert [version["sequence"]["version"], [op["source"] for op in version["operations"]]] == [
            2, ["entered", "estimated"]]
        assert call(address, "GET", f"/api/anatomies/{found['id']}")[1]["status"] == "saved"


# The teardown corrects the same map (SPEC S6).

def teardown_of(server: tuple[str, int], key: str, version: int, seams: list[dict[str, Any]]) -> tuple[dict, list]:
    found = started(server, key, {"version": version})
    uploaded(server, found["id"])
    marked(server, found["id"], [1 + n for n in range(len(seams))])
    answers = [fill(server, found["id"], n, body) for n, body in enumerate(seams, start=1)]
    return found, answers


def test_a_teardown_replaces_the_parts_estimated_steps_and_the_map_records_it(server: tuple[str, int]) -> None:
    found = mapped(server, "an-fix", [part(), part(name="Side seam", phase="assembly", picks=["starter:r12"])])
    a = found["id"]
    saved(server, a)
    teardown, [(status, filled)] = teardown_of(server, "an-fix", 2, [seam(part=2)])
    assert status == 200, filled
    assert filled["parts_map"] == {"anatomy_id": a, "parts": [{"n": 1, "name": "Hem"}, {"n": 2, "name": "Side seam"}]}
    assert filled["seams"][0]["part"] == 2
    status, answer = call(server, "POST", f"/api/teardowns/{teardown['id']}/save", {})
    assert status == 201, answer
    version = answer["version"]
    assert version["sequence"]["version"] == 3
    assert version["sequence"]["note"] == (f'1 seam derived by teardown {teardown["id"]}; corrects parts 2 ("Side '
                                           f'seam") of parts map {a}')
    ids = [op["op_id"] for op in version["operations"]]
    derived = f"T{teardown['id']}-1"
    assert ids == ["S10", f"A{a}-1-1", derived]
    step = version["operations"][2]
    assert [step["source"], step["method"]] == ["derived", "GSD"]
    assert step["notes"].endswith(f'; corrects part 2 ("Side seam") of parts map {a}')
    corrections = call(server, "GET", f"/api/anatomies/{a}")[1]["corrections"]
    assert [{key: row[key] for key in ("part", "teardown_id", "version", "replaced", "added")} for row in corrections] == [
        {"part": 2, "teardown_id": teardown["id"], "version": 3, "replaced": [f"A{a}-2-1"], "added": [derived]}]
    # The map itself is unchanged, and version 3, based on 2, carries it with part 2 corrected: only part 1 is left.
    assert call(server, "GET", f"/api/anatomies/{a}")[1]["parts"][1]["op_ids"] == [f"A{a}-2-1"]
    later = started(server, "an-fix", {"version": 3})
    assert later["parts_map"] == {"anatomy_id": a, "parts": [{"n": 1, "name": "Hem"}]}
    uploaded(server, later["id"])
    marked(server, later["id"], [1])
    status, answer = fill(server, later["id"], 1, seam(part=2))
    assert status == 422
    assert answer["errors"] == ["seam 1: part 2 is not a part of the parts map with estimated steps left to correct (1)"]


def test_a_step_after_a_corrected_part_comes_after_the_steps_that_replace_it(server: tuple[str, int]) -> None:
    found = mapped(server, "an-order", [part(name="Side seam", phase="assembly", picks=["starter:r12"])])
    a = found["id"]
    version = saved(server, a)["version"]
    ops = version["operations"]
    ops[0]["predecessors"] = [f"A{a}-1-1"]
    status, third = call(server, "POST", "/api/products/an-order/versions", {"based_on_version": 2, "content": {
        "sequence": {key: value for key, value in version["sequence"].items() if key not in ("version",
                                                                                             "based_on_version")},
        "settings": version["settings"], "phases": version["phases"], "operations": ops}})
    assert status == 201, third
    teardown, [(status, _)] = teardown_of(server, "an-order", 3, [seam(part=1, handling=[{"from": "starter",
                                                                                          "key": "r04"}])])
    status, answer = call(server, "POST", f"/api/teardowns/{teardown['id']}/save", {})
    assert status == 201, answer
    ops = {op["op_id"]: op for op in answer["version"]["operations"]}
    t = teardown["id"]
    assert ops["S10"]["predecessors"] == [f"T{t}-1", f"T{t}-1-h1"]
    assert f"A{a}-1-1" not in ops


def test_a_seam_names_no_part_where_the_version_has_no_parts_map(server: tuple[str, int]) -> None:
    product(server, "an-nomap")
    teardown, [(status, answer)] = teardown_of(server, "an-nomap", 1, [seam(part=1)])
    assert teardown["parts_map"] is None
    assert status == 422
    assert answer["errors"] == ["seam 1: this teardown's version has no parts map, so a seam names no part"]
    # Without a part, the teardown saves as before.
    assert fill(server, teardown["id"], 1, seam())[0] == 200
    status, answer = call(server, "POST", f"/api/teardowns/{teardown['id']}/save", {})
    assert [status, answer["version"]["sequence"]["note"]] == [201, f"1 seam derived by teardown {teardown['id']}"]
