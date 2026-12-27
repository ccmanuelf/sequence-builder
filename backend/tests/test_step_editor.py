"""The step editor's saves and the file download, through the real wiring: HTTP to the API, the API to SQLite.

The page sends the whole edited sequence as the next version. The reader refuses the S8 errors (a predecessor loop,
an unknown predecessor, a repeated op_id, a blank or null number) with a message that names the step, and nothing is
saved. A download is the stored file, exactly as it was written.
"""

import copy
import http.client
import json
import sqlite3
from pathlib import Path

import pytest

from app.sequence_file import read_sequence


def send(server: tuple[str, int], method: str, path: str, body: object = None) -> tuple[int, dict[str, str], str]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        payload = None if body is None else json.dumps(body)
        headers = {} if body is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read().decode()
    finally:
        connection.close()


def op(op_id: str, step: int, operation: str, predecessors: list[str], basic: object, kind: str = "machine_held",
       phase: str = "assembly") -> dict:
    return {"op_id": op_id, "step": step, "phase": phase, "operation": operation, "kind": kind,
            "predecessors": predecessors, "method": "typed", "basic_time_min": basic, "time_basis": "per_piece",
            "source": "entered"}


def content(key: str, operations: list[dict], note: str = "Steps added") -> dict:
    return {
        "sequence": {"key": key, "product_name": "Edited tee", "status": "draft", "note": note},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}, {"key": "hemming", "name": "Hemming"}],
        "operations": operations,
    }


def stored_versions(site: Path, key: str) -> list[int]:
    db = sqlite3.connect(site.parent / "test.db")
    try:
        return [row[0] for row in db.execute(
            "SELECT version FROM version WHERE product_key = ? ORDER BY version", (key,))]
    finally:
        db.close()


FIRST = [op("S10", 10, "Join shoulders", [], 0.25)]
# The editor's save: a step added with a predecessor, then the steps reordered. `step` is renumbered by position;
# every op_id stays as it was.
EDITED = [
    op("S20", 10, "Set sleeves", [], 0.4),
    op("S10", 20, "Join shoulders", ["S20"], 0.25),
    op("S30", 30, "Hem bottom", ["S10", "S20"], 0.3, kind="manual", phase="hemming"),
]


def test_an_edited_sequence_saves_as_the_next_version_and_downloads_as_saved(server: tuple[str, int],
                                                                           site: Path) -> None:
    status, _, _ = send(server, "POST", "/api/products/edited-tee/versions",
                        {"based_on_version": None, "content": content("edited-tee", FIRST, "First draft")})
    assert status == 201
    status, _, body = send(server, "POST", "/api/products/edited-tee/versions",
                           {"based_on_version": 1, "content": content("edited-tee", EDITED)})
    assert status == 201
    saved = json.loads(body)
    assert (saved["sequence"]["version"], saved["sequence"]["based_on_version"]) == (2, 1)

    status, headers, text = send(server, "GET", "/api/products/edited-tee/versions/2/file")
    assert status == 200
    assert headers["content-type"] == "application/json"
    assert headers["content-disposition"] == 'attachment; filename="edited-tee-v2.json"'
    # The download is the stored text, byte for byte, and it reads back as the content saved.
    db = sqlite3.connect(site.parent / "test.db")
    try:
        stored = db.execute(
            "SELECT file FROM version WHERE product_key = 'edited-tee' AND version = 2").fetchone()[0]
    finally:
        db.close()
    assert text == stored
    data = read_sequence(text)
    assert data == saved
    assert data["operations"] == EDITED
    assert data["phases"] == content("edited-tee", EDITED)["phases"]
    assert data["sequence"]["note"] == "Steps added"


def test_the_first_version_still_downloads_as_it_was(server: tuple[str, int]) -> None:
    status, headers, text = send(server, "GET", "/api/products/edited-tee/versions/1/file")
    assert status == 200
    assert headers["content-disposition"] == 'attachment; filename="edited-tee-v1.json"'
    assert read_sequence(text)["operations"] == FIRST


@pytest.mark.parametrize("path", ["/api/products/edited-tee/versions/9/file", "/api/products/nothing/versions/1/file"])
def test_a_download_of_a_version_that_does_not_exist_is_refused(server: tuple[str, int], path: str) -> None:
    status, _, body = send(server, "GET", path)
    assert status == 404
    assert "no " in json.loads(body)["detail"]


def with_step(change: str) -> list[dict]:
    operations = copy.deepcopy(EDITED)
    if change == "loop":
        operations[0]["predecessors"] = ["S30"]
    elif change == "unknown predecessor":
        operations[2]["predecessors"] = ["S10", "S99"]
    elif change == "repeated op_id":
        operations[2]["op_id"] = "S10"
    elif change == "blank number":
        operations[2]["basic_time_min"] = ""
    elif change == "null number":
        operations[2]["basic_time_min"] = None
    return operations


# Each S8 error, and the reader's whole message for it, which names the step.
REFUSED = {
    "loop": "S20: predecessors form a loop (S20 -> S10 -> S30 -> S20)",
    "unknown predecessor": "S30: predecessor S99 is not in this file",
    "repeated op_id": "S10: op_id appears more than once",
    "blank number": "S30: basic_time_min: '' is not of type 'number'",
    "null number": "S30: basic_time_min: None is not of type 'number'",
}


@pytest.mark.parametrize("change", REFUSED)
def test_an_s8_error_is_refused_with_the_step_named_and_nothing_is_saved(server: tuple[str, int], site: Path,
                                                                          change: str) -> None:
    before = stored_versions(site, "edited-tee")
    status, _, body = send(server, "POST", "/api/products/edited-tee/versions",
                           {"based_on_version": 2, "content": content("edited-tee", with_step(change))})
    assert status == 422
    assert REFUSED[change] in json.loads(body)["errors"]
    assert stored_versions(site, "edited-tee") == before == [1, 2]
