"""The line-mode Self-doc study, through the real wiring: HTTP to the API, the API to SQLite and the videos folder (SPEC
S4, AC5, D1, D3, D6, D7).

A study of one step takes a video uploaded through the browser (MP4, MOV or WebM, up to the size limit, refused by name
otherwise, and refused altogether in demo mode); marks on playback give the readings, the gaps between marks; the
spread check is the number of observations for 95% confidence and ±5% accuracy, N' = ((40 × √((N × Σx²) − (Σx)²)) ÷
(Σx))², which warns when N' > N (Novitasari et al. 2025, Jurnal Keteknikan Pertanian 13(2), Equation 5 and §3.2,
https://doi.org/10.19028/jtep.013.2.211-226, retrieved 2026-12-27); basic minutes are the mean of the readings, each
at its rating ÷ 100, over 60. Approval saves the next version with the step timed and measured, deletes the video and
keeps the marks, ratings and stills; a saved version is never edited.

Known answers, worked by hand from those rules:
- marks 0, 30, 61, 90, 120, 152, 180, 210, 241, 270, 300 s give readings 30, 31, 29, 30, 32, 28, 30, 31, 29, 30 s;
  Σx = 300, Σx² = 9012, N' = 1600 × ((10 × 9012) − 90000) ÷ 90000 = 32/15 = 2.13333 (5 places): no warning.
- rated fast (110) on every cycle: rated sum 330 s, basic minutes 330 ÷ 10 ÷ 60 = 0.55, exact.
- rated normal with cycle 3 (29 s) slow (90): rated sum 297.1 s, basic minutes 297.1 ÷ 600 = 0.49516666... = 0.49517.
- readings 20, 40, 30, 30, 25, 35, 30, 30, 20, 40 s: Σx = 300, Σx² = 9450, N' = 1600 × 4500 ÷ 90000 = 80 > 10: the
  app warns and offers 80 cycles.
"""

import hashlib
import http.client
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.main import create_app, size_text
from tests.conftest import running
from tests.test_front_door import call, content
from tests.test_imports import EMBROIDERY, EMBROIDERY_MATERIALS, EMBROIDERY_WORK, do_import, new_product

VIDEO = (Path(__file__).resolve().parents[2] / "frontend" / "tests" / "e2e" / "fixtures" / "cycles.webm").read_bytes()
STILL = b"\xff\xd8\xff\xe0" + b"a small still" + b"\xff\xd9"
EVEN = [0, 30, 61, 90, 120, 152, 180, 210, 241, 270, 300]
WIDE = [0, 20, 60, 90, 120, 145, 180, 210, 240, 260, 300]


def send(server: tuple[str, int], method: str, path: str, body: bytes | None = None,
         headers: dict[str, str] | None = None, chunked: bool = False) -> tuple[int, dict[str, str], bytes]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        if chunked:
            connection.request(method, path, body=iter([body[i:i + 1000] for i in range(0, len(body), 1000)]),
                               headers=headers or {}, encode_chunked=True)
        else:
            connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def tag(text: str) -> str:
    """A short product key part, the same on every run, for a parametrized case."""
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def errors(raw: bytes) -> list[str]:
    body = json.loads(raw)
    return body["errors"] if "errors" in body else [body["detail"]]


def product(server: tuple[str, int], key: str) -> None:
    status, _ = call(server, "POST", f"/api/products/{key}/versions", {
        "based_on_version": None,
        "content": content(key, "draft", [("S10", 0.4, "per_piece"), ("S20", 0.2, "per_piece")])})
    assert status == 201


def new_study(server: tuple[str, int], key: str, op_id: str = "S10", version: int = 1) -> dict[str, Any]:
    status, study = call(server, "POST", f"/api/products/{key}/studies", {"version": version, "op_id": op_id})
    assert status == 201, study
    return study


def upload(server: tuple[str, int], study_id: int, body: bytes = VIDEO, kind: str = "video/webm",
           chunked: bool = False) -> tuple[int, bytes]:
    status, _, raw = send(server, "PUT", f"/api/studies/{study_id}/video", body, {"content-type": kind}, chunked)
    return status, raw


def mark(server: tuple[str, int], study_id: int, marks: list[float], rating: str = "normal",
         cycle_ratings: dict[str, str] | None = None, cycles: int = 10) -> tuple[int, Any]:
    return call(server, "PUT", f"/api/studies/{study_id}",
                {"cycles": cycles, "marks": marks, "rating": rating, "cycle_ratings": cycle_ratings or {}})


def stills(server: tuple[str, int], study_id: int, count: int = 10) -> None:
    for cycle in range(1, count + 1):
        status, _, _ = send(server, "PUT", f"/api/studies/{study_id}/stills/{cycle}", STILL,
                            {"content-type": "image/jpeg"})
        assert status == 200


def ready(server: tuple[str, int], key: str, marks: list[float] = EVEN, rating: str = "normal",
          cycle_ratings: dict[str, str] | None = None) -> dict[str, Any]:
    """A product with an open study of S10: its video uploaded, every cycle marked and every still taken."""
    product(server, key)
    study = new_study(server, key)
    assert upload(server, study["id"])[0] == 200
    status, study = mark(server, study["id"], marks, rating, cycle_ratings)
    assert status == 200, study
    stills(server, study["id"])
    return study


def videos(site: Path) -> list[str]:
    folder = site.parent / "videos"
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


# Uploads: the types a phone records, the size limit, and nothing kept from a refused one.

def test_a_video_upload_is_kept_and_plays_back_byte_for_byte_with_ranges(server: tuple[str, int]) -> None:
    product(server, "study-upload")
    study = new_study(server, "study-upload")
    assert study["video"] is False
    assert (study["cycles"], study["rating"], study["marks_needed"]) == (10, "normal", 11)
    status, raw = upload(server, study["id"])
    assert status == 200
    assert json.loads(raw)["video"] is True

    status, headers, played = send(server, "GET", f"/api/studies/{study['id']}/video")
    assert status == 200
    assert headers["content-type"] == "video/webm"
    assert played == VIDEO
    status, _, part = send(server, "GET", f"/api/studies/{study['id']}/video", headers={"range": "bytes=0-99"})
    assert status == 206
    assert part == VIDEO[:100]


def test_a_second_video_for_the_same_study_is_refused(server: tuple[str, int]) -> None:
    product(server, "study-twice")
    study = new_study(server, "study-twice")
    assert upload(server, study["id"])[0] == 200
    status, raw = upload(server, study["id"])
    assert status == 409
    assert errors(raw) == [f"study {study['id']} already has its video"]


@pytest.mark.parametrize(("kind", "said"), [("image/png", "image/png"), ("video/x-msvideo", "video/x-msvideo"),
                                            ("", "none")])
def test_a_type_that_is_not_a_phone_video_is_refused_by_name(server: tuple[str, int], site: Path, kind: str,
                                                              said: str) -> None:
    product(server, f"study-type-{said.replace('/', '-')}")
    study = new_study(server, f"study-type-{said.replace('/', '-')}")
    before = videos(site)
    status, raw = upload(server, study["id"], kind=kind)
    assert status == 415
    assert errors(raw) == [f"a video of type {said} is not taken: upload an MP4, MOV or WebM video"]
    assert videos(site) == before


def test_a_file_that_is_not_the_video_its_type_says_is_refused_and_not_kept(server: tuple[str, int],
                                                                             site: Path) -> None:
    product(server, "study-sniff")
    study = new_study(server, "study-sniff")
    before = videos(site)
    status, raw = upload(server, study["id"], b"\x89PNG\r\n\x1a\n" + b"0" * 100, "video/mp4")
    assert status == 415
    assert errors(raw) == ["the file is not the video/mp4 video it says it is"]
    assert videos(site) == before
    assert call(server, "GET", f"/api/studies/{study['id']}")[1]["video"] is False


def test_an_empty_video_is_refused(server: tuple[str, int]) -> None:
    product(server, "study-empty")
    study = new_study(server, "study-empty")
    status, raw = upload(server, study["id"], b"")
    assert status == 422
    assert errors(raw) == ["the video is empty"]


@pytest.fixture(scope="module")
def small(site: Path, tmp_path_factory: pytest.TempPathFactory) -> Any:
    """An install whose video limit is 4,096 bytes, smaller than the test video, and its folder."""
    folder = tmp_path_factory.mktemp("small")
    with running(create_app(site, db_path=folder / "small.db", demo=False, max_video_bytes=4096)) as address:
        yield address, folder


@pytest.mark.parametrize("chunked", [False, True])
def test_a_video_over_the_limit_is_refused_and_nothing_is_kept(small: Any, chunked: bool) -> None:
    server, folder = small
    key = f"study-large-{chunked}".lower()
    product(server, key)
    study = new_study(server, key)
    status, raw = upload(server, study["id"], chunked=chunked)
    assert status == 413
    assert errors(raw) == ["the video is larger than 4096 bytes"]
    assert sorted((folder / "videos").glob("*")) == []
    assert call(server, "GET", f"/api/studies/{study['id']}")[1]["video"] is False


def test_a_video_is_kept_outside_the_served_folder(server: tuple[str, int], site: Path) -> None:
    product(server, "study-served")
    study = new_study(server, "study-served")
    assert upload(server, study["id"])[0] == 200
    name = f"study-{study['id']}.webm"
    assert (site.parent / "videos" / name).read_bytes() == VIDEO
    assert not any(path.name == name for path in site.rglob("*"))
    for path in (f"/videos/{name}", f"/../videos/{name}", f"/%2e%2e/videos/{name}"):
        status, _, body = send(server, "GET", path)
        assert status == 404
        assert body != VIDEO


# Demo mode (SPEC D1): video upload off.

@pytest.fixture(scope="module")
def demo(site: Path, tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("demo")
    with running(create_app(site, db_path=folder / "demo.db", demo=True)) as address:
        yield address


def test_demo_mode_turns_video_upload_off(demo: tuple[str, int]) -> None:
    status, features = call(demo, "GET", "/api/features")
    assert status == 200
    assert features["video_upload"] is False
    product(demo, "demo-study")
    status, body = call(demo, "POST", "/api/products/demo-study/studies", {"version": 1, "op_id": "S10"})
    assert status == 403
    assert body["detail"].startswith("video upload is off on this install")
    status, raw = upload(demo, 1)
    assert status == 403


def test_the_demo_flag_is_read_from_the_environment(site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEQUENCE_BUILDER_DEMO", "1")
    with running(create_app(site, db_path=tmp_path / "env.db")) as address:
        assert call(address, "GET", "/api/features")[1]["video_upload"] is False
    monkeypatch.delenv("SEQUENCE_BUILDER_DEMO")
    with running(create_app(site, db_path=tmp_path / "env.db")) as address:
        assert call(address, "GET", "/api/features")[1]["video_upload"] is True


def test_an_install_names_what_it_takes(server: tuple[str, int]) -> None:
    status, features = call(server, "GET", "/api/features")
    assert status == 200
    # The Anatomy reveal's keys are checked in tests/test_anatomy.py.
    assert {key: features[key] for key in ("video_upload", "max_video_bytes", "video_types")} == {
        "video_upload": True, "max_video_bytes": 1024 ** 3, "video_types": ["video/mp4", "video/quicktime", "video/webm"]}


# Which steps take a study.

def test_a_step_imported_from_a_calculator_takes_no_study(server: tuple[str, int]) -> None:
    status, imported = do_import(server, new_product(server, "study-calc"), EMBROIDERY, EMBROIDERY_WORK,
                                 EMBROIDERY_MATERIALS)
    assert status == 201
    calculator_step = next(op for op in imported["operations"] if op["method"] == "calculator")
    status, body = call(server, "POST", "/api/products/study-calc/studies",
                        {"version": imported["sequence"]["version"], "op_id": calculator_step["op_id"]})
    assert status == 422
    assert body["errors"][0].startswith(f"{calculator_step['op_id']}: its minutes come from ")


def test_a_step_or_version_that_does_not_exist_takes_no_study(server: tuple[str, int]) -> None:
    product(server, "study-missing")
    assert call(server, "POST", "/api/products/study-missing/studies", {"version": 1, "op_id": "S99"})[0] == 404
    assert call(server, "POST", "/api/products/study-missing/studies", {"version": 7, "op_id": "S10"})[0] == 404


# Readings from marks.

def test_marks_give_the_readings_as_their_gaps(server: tuple[str, int]) -> None:
    study = ready(server, "study-readings")
    assert [row["seconds"] for row in study["readings"]] == ["30", "31", "29", "30", "32", "28", "30", "31", "29",
                                                             "30"]
    assert [row["minutes"] for row in study["readings"]][:3] == ["0.5", "0.51667", "0.48333"]
    assert study["complete"] is True


def test_part_of_the_marks_gives_part_of_the_readings_and_no_figures_yet(server: tuple[str, int]) -> None:
    product(server, "study-partial")
    study = new_study(server, "study-partial")
    assert upload(server, study["id"])[0] == 200
    status, answer = mark(server, study["id"], [1.5, 2.25, 3])
    assert status == 200
    assert [row["seconds"] for row in answer["readings"]] == ["0.75", "0.75"]
    assert (answer["complete"], answer["spread"], answer["basic"]) == (False, None, None)


def test_marks_need_the_video_first(server: tuple[str, int]) -> None:
    product(server, "study-novideo")
    study = new_study(server, "study-novideo")
    status, body = mark(server, study["id"], [0, 1])
    assert status == 409
    assert body["detail"] == f"study {study['id']} has no video to mark yet: upload it first"


@pytest.mark.parametrize(("marks", "message"), [
    (list(range(12)), "marks: 10 cycles take 11 marks, the last one ending cycle 10; 12 were sent"),
    ([0, 5, 5], "mark 3: 5 s is not after mark 2"),
    ([0, 5, 4], "mark 3: 4 s is not after mark 2"),
    ([-1, 5], "mark 1: -1 s is outside 0 to 86400 s"),
    ([0, "5"], "mark 2: must be a time in seconds"),
])
def test_marks_out_of_order_or_too_many_are_refused_by_name(server: tuple[str, int], marks: list[Any],
                                                            message: str) -> None:
    key = f"study-badmarks-{tag(message)}"
    product(server, key)
    study = new_study(server, key)
    assert upload(server, study["id"])[0] == 200
    status, body = mark(server, study["id"], marks)
    assert status == 422
    assert body["errors"] == [message]


def test_the_count_of_cycles_is_raised_never_set_below_ten(server: tuple[str, int]) -> None:
    product(server, "study-count")
    study = new_study(server, "study-count")
    status, body = mark(server, study["id"], [], cycles=9)
    assert status == 422
    assert body["errors"] == ["cycles: 9 is outside 10 to 10000"]
    status, body = mark(server, study["id"], [], cycles=80)
    assert status == 200
    assert (body["cycles"], body["marks_needed"]) == (80, 81)


# The spread check, from the cited rule.

def test_readings_that_do_not_spread_widely_carry_no_warning(server: tuple[str, int]) -> None:
    study = ready(server, "study-even")
    assert study["spread"] == {"factor": 40, "confidence_percent": 95, "accuracy_percent": 5, "n": 10, "sum": "300",
                               "sum_of_squares": "9012", "required": "2.13333", "wide": False, "offer_cycles": None}


def test_readings_that_spread_widely_warn_and_offer_more_cycles(server: tuple[str, int]) -> None:
    study = ready(server, "study-wide", WIDE)
    assert [row["seconds"] for row in study["readings"]] == ["20", "40", "30", "30", "25", "35", "30", "30", "20",
                                                             "40"]
    assert study["spread"] == {"factor": 40, "confidence_percent": 95, "accuracy_percent": 5, "n": 10, "sum": "300",
                               "sum_of_squares": "9450", "required": "80", "wide": True, "offer_cycles": 80}


# The rating (SPEC D6) and basic time.

def test_a_study_rated_fast_reads_its_readings_at_110(server: tuple[str, int]) -> None:
    study = ready(server, "study-fast", rating="fast")
    assert study["basic"] == {"rated_sum": "330", "n": 10, "basic_min": "0.55", "stored": 0.55}
    assert {row["rating"] for row in study["readings"]} == {110}


def test_a_study_is_normal_by_default(server: tuple[str, int]) -> None:
    study = ready(server, "study-normal")
    assert study["rating"] == "normal"
    assert study["basic"]["basic_min"] == "0.5"


def test_a_single_cycle_rated_apart_counts_at_its_own_rating(server: tuple[str, int]) -> None:
    study = ready(server, "study-apart", cycle_ratings={"3": "slow"})
    assert study["readings"][2]["rating"] == 90
    assert study["readings"][2]["rated_apart"] is True
    assert study["basic"] == {"rated_sum": "297.1", "n": 10, "basic_min": "0.49517", "stored": 0.49517}


@pytest.mark.parametrize(("rating", "apart", "message"), [
    ("brisk", {}, "rating: must be one of slow, normal, fast"),
    ("normal", {"11": "slow"}, "cycle_ratings: 11 is not a cycle of this study (1 to 10)"),
    ("normal", {"2": "120"}, "cycle 2: its rating must be one of slow, normal, fast"),
])
def test_a_rating_outside_slow_normal_and_fast_is_refused(server: tuple[str, int], rating: str,
                                                          apart: dict[str, str], message: str) -> None:
    key = f"study-badrating-{tag(message)}"
    product(server, key)
    study = new_study(server, key)
    status, body = mark(server, study["id"], [], rating, apart)
    assert status == 422
    assert body["errors"] == [message]


# Stills.

def test_a_still_needs_its_mark_and_a_jpeg(server: tuple[str, int]) -> None:
    product(server, "study-still")
    study = new_study(server, "study-still")
    assert upload(server, study["id"])[0] == 200
    assert mark(server, study["id"], [0, 30])[0] == 200
    path = f"/api/studies/{study['id']}/stills"
    assert send(server, "PUT", f"{path}/3", STILL, {"content-type": "image/jpeg"})[0] == 409
    # Mark 11 ends cycle 10 and keeps a still too (it starts cycle 11 if the count is raised); there is no mark 12.
    assert send(server, "PUT", f"{path}/11", STILL, {"content-type": "image/jpeg"})[0] == 409
    assert send(server, "PUT", f"{path}/12", STILL, {"content-type": "image/jpeg"})[0] == 404
    assert send(server, "PUT", f"{path}/1", b"\x89PNG", {"content-type": "image/jpeg"})[0] == 415
    assert send(server, "PUT", f"{path}/1", STILL, {"content-type": "image/png"})[0] == 415
    assert send(server, "PUT", f"{path}/1", STILL[:3] + b"0" * (512 * 1024), {"content-type": "image/jpeg"})[0] == 413
    status, _, raw = send(server, "PUT", f"{path}/1", STILL, {"content-type": "image/jpeg"})
    assert status == 200
    assert json.loads(raw)["stills"] == [1]
    status, headers, body = send(server, "GET", f"{path}/1")
    assert status == 200
    assert (headers["content-type"], body) == ("image/jpeg", STILL)


# Approval (SPEC S4, AC5).

def test_approval_saves_the_next_version_measured_deletes_the_video_and_keeps_the_rest(server: tuple[str, int],
                                                                                       site: Path) -> None:
    study = ready(server, "study-approve", rating="fast")
    version_one = send(server, "GET", "/api/products/study-approve/versions/1/file")[2]
    assert f"study-{study['id']}.webm" in videos(site)

    status, answer = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 201
    saved = answer["version"]
    assert (saved["sequence"]["version"], saved["sequence"]["based_on_version"]) == (2, 1)
    assert saved["sequence"]["status"] == "draft"
    assert saved["sequence"]["note"] == f"S10 timed by Self-doc study {study['id']}: 10 cycles, measured"
    step = next(op for op in saved["operations"] if op["op_id"] == "S10")
    assert (step["method"], step["readings"], step["basic_time_min"], step["source"]) == ("timed", 10, 0.55,
                                                                                          "measured")
    assert step["notes"] == "Timed by a Self-doc study: 10 cycles, rated fast (110)"
    other = next(op for op in saved["operations"] if op["op_id"] == "S20")
    assert (other["method"], other["basic_time_min"], other["source"]) == ("typed", 0.2, "entered")

    # The video is gone; the marks, ratings and stills stay.
    assert f"study-{study['id']}.webm" not in videos(site)
    assert send(server, "GET", f"/api/studies/{study['id']}/video")[0] == 404
    status, kept = call(server, "GET", f"/api/studies/{study['id']}")
    assert status == 200
    assert (kept["status"], kept["video"], kept["approved_version"]) == ("approved", False, 2)
    assert (kept["marks"], kept["rating"], kept["stills"]) == (EVEN, "fast", list(range(1, 11)))
    assert send(server, "GET", f"/api/studies/{study['id']}/stills/10")[2] == STILL
    # Version 1 is as it was, and the minutes route reads the new figure.
    assert send(server, "GET", "/api/products/study-approve/versions/1/file")[2] == version_one
    _, minutes = call(server, "GET", "/api/products/study-approve/versions/2/minutes")
    assert next(row for row in minutes["steps"] if row["op_id"] == "S10")["basic_min"] == "0.55"


def test_an_approved_study_is_never_changed(server: tuple[str, int], site: Path) -> None:
    study = ready(server, "study-frozen")
    assert call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})[0] == 201
    assert mark(server, study["id"], EVEN, "fast")[0] == 409
    assert send(server, "PUT", f"/api/studies/{study['id']}/stills/1", STILL, {"content-type": "image/jpeg"})[0] == 409
    assert upload(server, study["id"])[0] == 409
    assert call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})[0] == 409
    status, body = call(server, "DELETE", f"/api/studies/{study['id']}")
    assert status == 409
    assert body["detail"] == f"study {study['id']} is approved: its marks, ratings and stills are kept as they are"
    assert call(server, "GET", f"/api/studies/{study['id']}")[1]["status"] == "approved"
    with sqlite3.connect(site.parent / "test.db") as db:
        for statement in ("UPDATE study SET rating = 'fast' WHERE id = ?", "DELETE FROM study WHERE id = ?",
                          "DELETE FROM study_still WHERE study_id = ?",
                          "UPDATE study_still SET jpeg = x'ffd8ff' WHERE study_id = ?"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(statement, (study["id"],))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO study_still (study_id, cycle, jpeg) VALUES (?, 11, x'ffd8ff')", (study["id"],))


def test_widely_spread_readings_are_approved_only_tagged_wide_spread(server: tuple[str, int]) -> None:
    study = ready(server, "study-tagged", WIDE)
    status, body = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 409
    assert body["detail"] == ("the readings spread widely: they ask for 80 cycles, more than the 10 taken; take more "
                              "cycles or approve tagged wide spread")
    status, answer = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": True})
    assert status == 201
    step = next(op for op in answer["version"]["operations"] if op["op_id"] == "S10")
    assert step["notes"] == "Timed by a Self-doc study: 10 cycles, rated normal (100); wide spread"
    assert answer["version"]["sequence"]["note"].endswith("; wide spread")
    assert answer["study"]["wide_spread"] is True


def test_readings_that_do_not_spread_widely_are_not_tagged(server: tuple[str, int]) -> None:
    study = ready(server, "study-untagged")
    status, body = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": True})
    assert status == 409
    assert body["detail"] == "the readings do not spread widely, so the approval is not tagged wide spread"


def test_approval_needs_every_cycle_marked_and_its_still(server: tuple[str, int]) -> None:
    product(server, "study-unfinished")
    study = new_study(server, "study-unfinished")
    assert upload(server, study["id"])[0] == 200
    assert mark(server, study["id"], EVEN[:5])[0] == 200
    status, body = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 409
    assert body["detail"] == f"10 cycles take 11 marks; study {study['id']} has 5"
    assert mark(server, study["id"], EVEN)[0] == 200
    stills(server, study["id"], 9)
    status, body = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 409
    assert body["detail"] == "cycles 10 have no still yet: undo back to them and mark them again"
    assert call(server, "GET", "/api/products/study-unfinished/versions")[1][0]["version"] == 1


def test_more_cycles_are_marked_and_approved_at_the_count_raised(server: tuple[str, int]) -> None:
    product(server, "study-more")
    study = new_study(server, "study-more")
    assert upload(server, study["id"])[0] == 200
    marks = [i * 3 for i in range(13)]
    status, answer = mark(server, study["id"], marks, cycles=12)
    assert status == 200
    assert (answer["complete"], answer["spread"]["n"], answer["spread"]["wide"]) == (True, 12, False)
    stills(server, study["id"], 12)
    status, answer = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 201
    step = next(op for op in answer["version"]["operations"] if op["op_id"] == "S10")
    assert (step["readings"], step["basic_time_min"]) == (12, 0.05)


def test_the_count_raised_after_marking_finds_the_closing_marks_still_and_approves(server: tuple[str, int],
                                                                                   site: Path) -> None:
    # The page takes a still at every mark (StudyPanel.vue), the one ending cycle 10 included. Raising the count
    # after all 11 marks makes that mark cycle 11's start, and its still is already there.
    product(server, "study-raised")
    study = new_study(server, "study-raised")
    assert upload(server, study["id"])[0] == 200
    assert mark(server, study["id"], WIDE)[0] == 200
    stills(server, study["id"], 11)
    status, answer = mark(server, study["id"], WIDE, cycles=80)
    assert status == 200
    assert (answer["cycles"], answer["marks_needed"], answer["complete"]) == (80, 81, False)
    assert answer["stills"] == list(range(1, 12))
    # 70 more cycles of 30 s, each mark with its still.
    marks = WIDE + [300 + 30 * i for i in range(1, 71)]
    status, answer = mark(server, study["id"], marks, cycles=80)
    assert status == 200
    assert (answer["complete"], answer["spread"]["wide"]) == (True, False)
    for number in range(12, 82):
        assert send(server, "PUT", f"/api/studies/{study['id']}/stills/{number}", STILL,
                    {"content-type": "image/jpeg"})[0] == 200
    status, answer = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 201, answer
    step = next(op for op in answer["version"]["operations"] if op["op_id"] == "S10")
    assert (step["readings"], step["source"]) == (80, "measured")
    # One still per cycle is kept; the one at the mark ending the last cycle goes with the approval.
    assert answer["study"]["stills"] == list(range(1, 81))


def test_a_count_raised_without_the_closing_marks_still_is_refused_by_name(server: tuple[str, int]) -> None:
    # What the page did before every mark kept a still: cycle 11 started at a mark that had none.
    product(server, "study-raised-bare")
    study = new_study(server, "study-raised-bare")
    assert upload(server, study["id"])[0] == 200
    assert mark(server, study["id"], WIDE)[0] == 200
    stills(server, study["id"], 10)
    marks = WIDE + [300 + 30 * i for i in range(1, 71)]
    assert mark(server, study["id"], marks, cycles=80)[0] == 200
    for number in range(12, 81):
        assert send(server, "PUT", f"/api/studies/{study['id']}/stills/{number}", STILL,
                    {"content-type": "image/jpeg"})[0] == 200
    status, body = call(server, "POST", f"/api/studies/{study['id']}/approve", {"wide_spread": False})
    assert status == 409
    assert body["detail"] == "cycles 11 have no still yet: undo back to them and mark them again"


# Discarding an open study, and what an upload cut short leaves.

def test_an_open_study_is_discarded_with_its_video_marks_and_stills(server: tuple[str, int], site: Path) -> None:
    study = ready(server, "study-discard")
    kept = new_study(server, "study-discard", "S20")
    assert f"study-{study['id']}.webm" in videos(site)
    status, body = call(server, "DELETE", f"/api/studies/{study['id']}")
    assert (status, body) == (200, {"discarded": study["id"]})
    assert f"study-{study['id']}.webm" not in videos(site)
    assert call(server, "GET", f"/api/studies/{study['id']}")[0] == 404
    assert send(server, "GET", f"/api/studies/{study['id']}/stills/1")[0] == 404
    assert [row["id"] for row in call(server, "GET", "/api/products/study-discard/studies")[1]] == [kept["id"]]
    with sqlite3.connect(site.parent / "test.db") as db:
        assert db.execute("SELECT COUNT(*) FROM study_still WHERE study_id = ?", (study["id"],)).fetchone() == (0,)
    # The version studied is as it was, and a study gone is gone.
    assert [row["version"] for row in call(server, "GET", "/api/products/study-discard/versions")[1]] == [1]
    assert call(server, "DELETE", f"/api/studies/{study['id']}")[0] == 404


def test_a_study_with_no_video_yet_is_discarded(server: tuple[str, int]) -> None:
    product(server, "study-discard-bare")
    study = new_study(server, "study-discard-bare")
    assert call(server, "DELETE", f"/api/studies/{study['id']}")[0] == 200
    assert call(server, "GET", "/api/products/study-discard-bare/studies")[1] == []


def test_partial_uploads_are_removed_at_startup_and_videos_kept(site: Path, tmp_path: Path) -> None:
    folder = tmp_path / "videos"
    folder.mkdir()
    (folder / "study-1-0a1b.part").write_bytes(b"cut short")
    (folder / "study-2.webm").write_bytes(VIDEO)
    with running(create_app(site, db_path=tmp_path / "sweep.db", demo=False)) as address:
        assert call(address, "GET", "/api/health")[0] == 200
        assert sorted(path.name for path in folder.iterdir()) == ["study-2.webm"]


def test_a_size_limit_is_said_in_gigabytes_where_it_is_one() -> None:
    assert [size_text(1024 ** 3), size_text(2 * 1024 ** 2), size_text(4096)] == ["1 GB", "2 MB", "4096 bytes"]


def test_the_studies_of_a_product_are_listed_newest_first(server: tuple[str, int]) -> None:
    product(server, "study-list")
    first = new_study(server, "study-list", "S10")
    second = new_study(server, "study-list", "S20")
    status, rows = call(server, "GET", "/api/products/study-list/studies")
    assert status == 200
    assert [(row["id"], row["op_id"], row["operation"]) for row in rows] == [
        (second["id"], "S20", "Step S20"), (first["id"], "S10", "Step S10")]
