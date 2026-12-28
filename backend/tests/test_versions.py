"""SPEC AC1 and AC2 through the real wiring: HTTP to the API, the API to SQLite, and back.

AC1: a saved version is never edited; a change saves the next number with `based_on_version`.
AC2: every file written passes the format v1 reader.
"""

import http.client
import json
import sqlite3
from pathlib import Path

import pytest

from app.sequence_file import read_sequence


def call(server: tuple[str, int], method: str, path: str, body: object = None) -> tuple[int, object]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        payload = None if body is None else json.dumps(body)
        headers = {} if body is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        text = response.read().decode()
        return response.status, (json.loads(text) if text else None)
    finally:
        connection.close()


def content(key: str = "tee-basic", note: str = "First draft", basic: float = 0.25) -> dict:
    return {
        "sequence": {"key": key, "product_name": "Basic tee", "category": "Apparel", "language": "en",
                     "status": "draft", "note": note},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": [{"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Join shoulders",
                        "kind": "machine_held", "predecessors": [], "method": "typed", "basic_time_min": basic,
                        "time_basis": "per_piece", "source": "entered"}],
    }


def database(site: Path) -> Path:
    return site.parent / "test.db"


def test_a_new_product_saves_as_version_1_and_reads_back(server: tuple[str, int]) -> None:
    status, saved = call(server, "POST", "/api/products/tee-basic/versions",
                         {"based_on_version": None, "content": content()})
    assert status == 201
    assert saved["sequence"]["version"] == 1
    assert saved["sequence"]["based_on_version"] is None

    status, products = call(server, "GET", "/api/products")
    assert status == 200
    assert products == [{"key": "tee-basic", "product_name": "Basic tee", "category": "Apparel",
                         "latest_version": 1, "status": "draft"}]


def test_a_change_saves_the_next_number_and_leaves_the_old_version_as_it_was(server: tuple[str, int]) -> None:
    status, before = call(server, "GET", "/api/products/tee-basic/versions/1")
    assert status == 200

    status, saved = call(server, "POST", "/api/products/tee-basic/versions",
                         {"based_on_version": 1, "content": content(note="Shoulders retimed", basic=0.30)})
    assert status == 201
    assert (saved["sequence"]["version"], saved["sequence"]["based_on_version"]) == (2, 1)
    assert saved["operations"][0]["op_id"] == "S10"

    status, after = call(server, "GET", "/api/products/tee-basic/versions/1")
    assert (status, after) == (200, before)
    assert after["operations"][0]["basic_time_min"] == 0.25

    status, versions = call(server, "GET", "/api/products/tee-basic/versions")
    assert status == 200
    assert [(v["version"], v["based_on_version"], v["note"]) for v in versions] == [
        (2, 1, "Shoulders retimed"), (1, None, "First draft")]


def test_a_change_on_an_older_version_still_takes_the_next_number(server: tuple[str, int]) -> None:
    status, saved = call(server, "POST", "/api/products/tee-basic/versions",
                         {"based_on_version": 1, "content": content(note="Back to version 1's times")})
    assert status == 201
    assert (saved["sequence"]["version"], saved["sequence"]["based_on_version"]) == (3, 1)


def test_no_route_edits_or_removes_a_saved_version(server: tuple[str, int]) -> None:
    for method in ("PUT", "PATCH", "DELETE"):
        status, _ = call(server, method, "/api/products/tee-basic/versions/1", content())
        assert status == 405, method


def test_the_database_itself_refuses_to_edit_or_remove_a_version(server: tuple[str, int], site: Path) -> None:
    db = sqlite3.connect(database(site))
    try:
        with pytest.raises(sqlite3.IntegrityError, match="never edited"):
            db.execute("UPDATE version SET file = '{}' WHERE product_key = 'tee-basic' AND version = 1")
        with pytest.raises(sqlite3.IntegrityError, match="never removed"):
            db.execute("DELETE FROM version WHERE product_key = 'tee-basic'")
        with pytest.raises(sqlite3.IntegrityError, match="never replaced"):
            db.execute("INSERT OR REPLACE INTO version (product_key, version, based_on_version, saved_at, file) "
                       "VALUES ('tee-basic', 1, NULL, 'x', '{}')")
        assert "First draft" in db.execute(
            "SELECT file FROM version WHERE product_key = 'tee-basic' AND version = 1").fetchone()[0]
    finally:
        db.close()


def test_a_second_new_product_with_a_taken_key_is_refused(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/products/tee-basic/versions",
                          {"based_on_version": None, "content": content()})
    assert status == 409
    assert "already exists" in answer["detail"]


def test_a_change_on_a_version_that_does_not_exist_is_refused(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/products/tee-basic/versions",
                          {"based_on_version": 9, "content": content()})
    assert status == 404
    assert "no version 9" in answer["detail"]


def test_an_invalid_sequence_is_refused_with_the_readers_messages_and_nothing_is_saved(
        server: tuple[str, int]) -> None:
    bad = content(key="tee-bad")
    bad["operations"].append(dict(bad["operations"][0]))
    status, answer = call(server, "POST", "/api/products/tee-bad/versions", {"based_on_version": None, "content": bad})
    assert status == 422
    assert any("S10" in error for error in answer["errors"])
    status, _ = call(server, "GET", "/api/products/tee-bad/versions")
    assert status == 404


def test_the_key_in_the_address_must_match_the_file(server: tuple[str, int]) -> None:
    status, _ = call(server, "POST", "/api/products/other/versions", {"based_on_version": None, "content": content()})
    assert status == 422


@pytest.mark.parametrize("based_on", ["1", 1.0, True])
def test_based_on_version_must_be_a_whole_number(server: tuple[str, int], based_on: object) -> None:
    status, _ = call(server, "POST", "/api/products/tee-basic/versions",
                     {"based_on_version": based_on, "content": content()})
    assert status == 422


def test_every_stored_file_passes_the_format_v1_reader(server: tuple[str, int], site: Path) -> None:
    db = sqlite3.connect(database(site))
    try:
        files = [row[0] for row in db.execute("SELECT file FROM version ORDER BY product_key, version")]
    finally:
        db.close()
    assert len(files) == 3
    for text in files:
        data = read_sequence(text)
        assert data["app"] == "sequence-builder"
        assert data["format_version"] == 1


def test_a_version_reads_back_as_the_file_it_was_saved_as(server: tuple[str, int], site: Path) -> None:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        connection.request("GET", "/api/products/tee-basic/versions/2")
        served = connection.getresponse().read().decode()
    finally:
        connection.close()
    db = sqlite3.connect(database(site))
    try:
        stored = db.execute("SELECT file FROM version WHERE product_key = 'tee-basic' AND version = 2").fetchone()[0]
    finally:
        db.close()
    assert served == stored


def test_solo_mode_makes_the_one_user_admin(server: tuple[str, int]) -> None:
    status, answer = call(server, "GET", "/api/session")
    assert status == 200
    assert answer == {"mode": "solo", "signed_in": True, "role": "admin", "name": None, "engineer_role": False, "demo": False,
                      "may": {"edit": True, "release": True, "load_samples": True, "approve_study": True,
                              "save_teardown": True, "save_anatomy": True, "change_settings": True,
                              "manage_accounts": True}}


def test_saves_at_the_same_moment_each_take_their_own_number(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from app.storage import Storage

    path = tmp_path / "race.db"
    Storage(path).save_version(content(key="tee-race"), None)

    def save(n: int) -> int:
        # Its own Storage, as two requests would have: each save opens its own connection.
        return Storage(path).save_version(content(key="tee-race", note=f"change {n}"), 1)["sequence"]["version"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = sorted(pool.map(save, range(8)))
    assert numbers == list(range(2, 10))


def test_the_file_records_the_apps_version_from_package_json(server: tuple[str, int]) -> None:
    package = json.loads((Path(__file__).resolve().parents[2] / "frontend" / "package.json").read_text())
    _, saved = call(server, "GET", "/api/products/tee-basic/versions/1")
    assert saved["app_version"] == package["version"]
