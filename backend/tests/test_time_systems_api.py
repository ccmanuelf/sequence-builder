"""Steps timed by a time system, through the real wiring: HTTP to the API, the API to SQLite (SPEC S3, AC3).

A library file is loaded as the raw file, checked, and stored append-only; the codes route works a step's codes out
against the newest library for its system; a save works every coded step out again from its codes and stores the
figures, never the page's. The codes and TMU figures of the test libraries are made up, to test the arithmetic; the
app ships no time-system table.
"""

import copy
import http.client
import json
import sqlite3
from pathlib import Path

import pytest

from app.sequence_file import read_sequence


def send(server: tuple[str, int], method: str, path: str, body: object = None,
         raw: bytes | None = None) -> tuple[int, str]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        payload = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        headers = {"content-type": "application/json"} if payload is not None else {}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def library(name: str, version: str = "1", system: str = "MTM-SD", entries: dict | None = None) -> bytes:
    entries = entries if entries is not None else {"APA": 10.6, "APB": 16.2, "G2": 5.6}
    return json.dumps({
        "system": system, "name": name, "version": version, "source": "Made up for the tests",
        "licence_holder": "Nobody: test values",
        "codes": [{"code": code, "tmu": tmu, "description": f"Test code {code}"} for code, tmu in entries.items()],
    }, indent=2).encode()


def coded(op_id: str, step: int, codes: str, method: str = "MTM-SD", predecessors: list[str] | None = None) -> dict:
    # basic_time_min and tmu are the page's; the save must replace them with the backend's.
    return {"op_id": op_id, "step": step, "phase": "assembly", "operation": f"Coded step {op_id}", "kind": "manual",
            "predecessors": predecessors or [], "method": method, "codes": codes, "tmu": 1, "basic_time_min": 9,
            "time_basis": "per_piece", "source": "table"}


def content(key: str, operations: list[dict], pace_level: str = "MTM100", note: str = "Coded") -> dict:
    return {
        "sequence": {"key": key, "product_name": "Coded tee", "status": "draft", "note": note},
        "settings": {"settings_version": 1, "pace_level": pace_level, "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": operations,
    }


def save(server, key: str, body: dict, based_on: int | None) -> tuple[int, dict]:
    status, text = send(server, "POST", f"/api/products/{key}/versions", {"based_on_version": based_on, "content": body})
    return status, json.loads(text)


def test_a_library_loads_as_its_file_and_is_listed(server: tuple[str, int]) -> None:
    status, body = send(server, "POST", "/api/libraries", raw=library("Listed library"))
    assert status == 201
    row = json.loads(body)
    assert {k: row[k] for k in ("system", "name", "version", "code_count", "source", "in_use")} == {
        "system": "MTM-SD", "name": "Listed library", "version": "1", "code_count": 3,
        "source": "Made up for the tests", "in_use": True}
    status, body = send(server, "GET", "/api/libraries")
    assert status == 200
    assert [entry["name"] for entry in json.loads(body)].count("Listed library") == 1


def test_the_same_library_again_is_the_same_library(server: tuple[str, int], site: Path) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Twice"))[0] == 201
    # The same content, written with other spacing, is the same library: accepted, nothing stored twice.
    again = json.dumps(json.loads(library("Twice"))).encode()
    status, _ = send(server, "POST", "/api/libraries", raw=again)
    assert status == 200
    db = sqlite3.connect(site.parent / "test.db")
    try:
        assert db.execute("SELECT COUNT(*) FROM library WHERE name = 'Twice'").fetchone()[0] == 1
    finally:
        db.close()


def test_the_same_name_and_version_with_other_content_is_refused(server: tuple[str, int]) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Changed"))[0] == 201
    status, body = send(server, "POST", "/api/libraries", raw=library("Changed", entries={"APA": 10.7}))
    assert status == 409
    assert json.loads(body)["detail"] == ("the library Changed version 1 is already loaded for MTM-SD with other "
                                          "content: give the changed library a new version")
    # The system named is the stored library's, also when the refused file names another.
    status, body = send(server, "POST", "/api/libraries", raw=library("Changed", system="MTM-2"))
    assert status == 409
    assert json.loads(body)["detail"].startswith("the library Changed version 1 is already loaded for MTM-SD ")


@pytest.mark.parametrize(("raw", "words"), [
    (library("Dup", entries={"APA": 1, "APB": 2}).replace(b'"APB"', b'"APA"'), "code APA: appears more than once"),
    (library("Neg", entries={"APA": -1}), "code APA: tmu -1 must be from 0 up to below 100000000"),
    (library("Sys", system="MTM-3"), "system: MTM-3 is not one of MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST, MODAPTS"),
    (b'{"system": "MTM-SD", "tmu": NaN}', "the number NaN is not allowed"),
])
def test_a_library_that_breaks_a_rule_is_refused_and_not_stored(server: tuple[str, int], raw: bytes,
                                                                words: str) -> None:
    status, body = send(server, "POST", "/api/libraries", raw=raw)
    assert status == 422
    assert any(words in message for message in json.loads(body)["errors"])
    listed = json.loads(send(server, "GET", "/api/libraries")[1])
    assert not [entry for entry in listed if entry["name"] in ("Dup", "Neg", "Sys")]


def test_a_library_over_the_size_limit_is_refused(server: tuple[str, int]) -> None:
    status, body = send(server, "POST", "/api/libraries", raw=b" " * (5 * 1024 * 1024 + 1))
    assert status == 413
    assert json.loads(body)["errors"] == ["file: larger than 5 MB"]


def test_a_stored_library_is_never_edited_removed_or_replaced(server: tuple[str, int], site: Path) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Kept"))[0] == 201
    db = sqlite3.connect(site.parent / "test.db")
    try:
        for statement in ("UPDATE library SET content = '{}' WHERE name = 'Kept'",
                          "DELETE FROM library WHERE name = 'Kept'",
                          "INSERT OR REPLACE INTO library (system, name, version, loaded_at, content) "
                          "VALUES ('MTM-SD', 'Kept', '1', 'now', '{}')"):
            with pytest.raises(sqlite3.DatabaseError, match="never"):
                db.execute(statement)
    finally:
        db.close()


def test_the_codes_route_works_codes_out_against_the_newest_library(server: tuple[str, int]) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Evaluate", system="MTM-2"))[0] == 201
    status, body = send(server, "POST", "/api/codes/evaluate",
                        {"system": "MTM-2", "codes": "2×APB APA", "pace_level": "MTM100"})
    assert status == 200
    answer = json.loads(body)
    # 2 × 16.2 + 10.6 = 43 TMU; × 0.0006 = 0.0258 min.
    assert [(c["code"], c["count"], c["tmu_each"], c["tmu"]) for c in answer["codes"]] == [
        ("APB", 2, "16.2", "32.4"), ("APA", 1, "10.6", "10.6")]
    assert (answer["tmu_sum"], answer["minutes_per_tmu"], answer["basic_min"]) == ("43", "0.0006", "0.0258")
    assert answer["library"] == {"name": "Evaluate", "version": "1"}

    # A newer library for the system is the one used from then on.
    assert send(server, "POST", "/api/libraries", raw=library("Evaluate", "2", system="MTM-2",
                                                               entries={"APA": 10, "APB": 16})) [0] == 201
    answer = json.loads(send(server, "POST", "/api/codes/evaluate",
                             {"system": "MTM-2", "codes": "2×APB APA", "pace_level": "BSI100"})[1])
    assert (answer["tmu_sum"], answer["basic_min"], answer["library"]["version"]) == ("42", "0.021", "2")


@pytest.mark.parametrize(("codes", "words"), [
    ("AP", "AP: not in the MTM-1 library Prefix 1"),
    ("A", "A: not in the MTM-1 library Prefix 1"),
    ("", "no codes: a step timed by a time system needs its codes"),
    ("0×APA", "0×APA: the count 0 must be a whole number from 1 to 999999"),
    ("-1×APA", "-1×APA: the count -1 must be a whole number from 1 to 999999"),
    ("1.5×APA", "1.5×APA: the count 1.5 must be a whole number from 1 to 999999"),
])
def test_the_codes_route_refuses_and_names_the_code(server: tuple[str, int], codes: str, words: str) -> None:
    send(server, "POST", "/api/libraries", raw=library("Prefix", system="MTM-1"))
    status, body = send(server, "POST", "/api/codes/evaluate", {"system": "MTM-1", "codes": codes,
                                                                 "pace_level": "MTM100"})
    assert status == 422
    assert json.loads(body)["errors"] == [words]


def test_the_codes_route_with_no_library_loaded_gives_no_figure(server: tuple[str, int]) -> None:
    status, body = send(server, "POST", "/api/codes/evaluate", {"system": "MTM-MEK", "codes": "APA",
                                                                 "pace_level": "MTM100"})
    assert status == 422
    assert json.loads(body)["errors"] == ["no MTM-MEK library is loaded: load one first"]


def test_a_coded_step_is_saved_with_the_backends_figures_and_the_pace_level_change_recomputes_it(
        server: tuple[str, int]) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Save", system="MTM-SD",
                                                               entries={"KA": 5.6, "KB": 299.8}))[0] == 201
    # KT-05: 311 TMU (2 × 5.6 + 299.8) = 0.1866 min at MTM100 and 0.1555 at BSI 100 (Scott-Grant, SPEC).
    status, saved = save(server, "coded-tee", content("coded-tee", [coded("S10", 10, "2×KA KB")]), None)
    assert status == 201
    step = saved["operations"][0]
    assert (step["tmu"], step["basic_time_min"], step["checked"], step["codes"]) == (311, 0.1866, True, "2×KA KB")
    assert step["library"] == {"name": "Save", "version": "1"}

    status, saved = save(server, "coded-tee", content("coded-tee", [coded("S10", 10, "2×KA KB")], "BSI100"), 1)
    assert status == 201
    assert (saved["operations"][0]["tmu"], saved["operations"][0]["basic_time_min"]) == (311, 0.1555)

    # The stored file reads back as saved, and the minutes route serves its codes and whether they agree.
    text = send(server, "GET", "/api/products/coded-tee/versions/2/file")[1]
    assert read_sequence(text)["operations"][0]["basic_time_min"] == 0.1555
    minutes = json.loads(send(server, "GET", "/api/products/coded-tee/versions/2/minutes")[1])
    assert minutes["steps"][0]["basic_min"] == "0.1555"
    entry = minutes["coded"]["S10"]
    assert entry["agrees"] is True
    assert entry["saved_library"] == entry["newest_library"] == {"name": "Save", "version": "1"}
    assert (entry["evaluation"]["tmu_sum"], entry["evaluation"]["minutes_per_tmu"],
            entry["evaluation"]["basic_min"]) == ("311", "0.0005", "0.1555")


def test_a_save_is_refused_naming_the_step_when_a_code_is_not_in_the_newest_library(
        server: tuple[str, int]) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Gone", system="MTM-MEK",
                                                               entries={"KA": 5.6, "KC": 1}))[0] == 201
    assert save(server, "gone-tee", content("gone-tee", [coded("S10", 10, "KC", "MTM-MEK")]), None)[0] == 201
    # A newer library without KC: version 1 stays, the next save is refused, naming S10 and KC, and nothing is saved.
    assert send(server, "POST", "/api/libraries", raw=library("Gone", "2", system="MTM-MEK",
                                                               entries={"KA": 5.6}))[0] == 201
    status, body = save(server, "gone-tee", content("gone-tee", [coded("S10", 10, "KC", "MTM-MEK")]), 1)
    assert status == 422
    assert body["errors"] == ["S10: KC: not in the MTM-MEK library Gone 2"]
    assert [row["version"] for row in json.loads(send(server, "GET", "/api/products/gone-tee/versions")[1])] == [1]
    # Version 1's math view says its codes no longer agree, and why.
    entry = json.loads(send(server, "GET", "/api/products/gone-tee/versions/1/minutes")[1])["coded"]["S10"]
    assert (entry["agrees"], entry["errors"]) == (False, ["KC: not in the MTM-MEK library Gone 2"])
    assert (entry["missing"], entry["saved_library"], entry["newest_library"]) == (
        ["KC"], {"name": "Gone", "version": "1"}, {"name": "Gone", "version": "2"})


def test_the_math_view_names_the_library_a_step_was_saved_with_and_the_newest(server: tuple[str, int]) -> None:
    assert send(server, "POST", "/api/libraries", raw=library("Kept figures", system="MTM-1",
                                                               entries={"KA": 5.6, "KB": 299.8}))[0] == 201
    assert save(server, "kept-tee", content("kept-tee", [coded("S10", 10, "2×KA KB", "MTM-1")]), None)[0] == 201
    # A newer library with the same figures: the step still agrees, saved with version 1, the newest version 2.
    assert send(server, "POST", "/api/libraries", raw=library("Kept figures", "2", system="MTM-1",
                                                               entries={"KA": 5.6, "KB": 299.8, "KC": 1}))[0] == 201
    entry = json.loads(send(server, "GET", "/api/products/kept-tee/versions/1/minutes")[1])["coded"]["S10"]
    assert (entry["agrees"], entry["missing"]) == (True, [])
    assert (entry["saved_library"], entry["newest_library"]) == (
        {"name": "Kept figures", "version": "1"}, {"name": "Kept figures", "version": "2"})
    # One whose figures differ: no longer agrees, nothing missing.
    assert send(server, "POST", "/api/libraries", raw=library("Kept figures", "3", system="MTM-1",
                                                               entries={"KA": 5.7, "KB": 299.8}))[0] == 201
    entry = json.loads(send(server, "GET", "/api/products/kept-tee/versions/1/minutes")[1])["coded"]["S10"]
    assert (entry["agrees"], entry["missing"], entry["evaluation"]["tmu_sum"]) == (False, [], "311.2")
    assert entry["newest_library"] == {"name": "Kept figures", "version": "3"}


@pytest.mark.parametrize(("step", "words"), [
    ({"codes": ""}, "S10: no codes: a step timed by a time system needs its codes"),
    ({"codes": "1.5×KA"}, "S10: 1.5×KA: the count 1.5 must be a whole number from 1 to 999999"),
    ({"codes": "K"}, "S10: K: not in the MTM-SD library"),
    ({"method": "typed"}, "S10: codes are read only on a step timed by MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST, MODAPTS"),
])
def test_a_coded_step_the_rules_refuse_is_not_saved(server: tuple[str, int], step: dict, words: str) -> None:
    send(server, "POST", "/api/libraries", raw=library("Refuse", system="MTM-SD", entries={"KA": 5.6}))
    operation = {**coded("S10", 10, "KA"), **step}
    status, body = save(server, "refused-tee", content("refused-tee", [operation]), None)
    assert status == 422
    assert any(message.startswith(words) for message in body["errors"]), body["errors"]
    assert send(server, "GET", "/api/products/refused-tee/versions")[0] == 404


def test_a_step_timed_by_typed_minutes_is_saved_as_typed(server: tuple[str, int]) -> None:
    typed = copy.deepcopy(coded("S10", 10, "KA"))
    del typed["codes"], typed["tmu"]
    typed.update(method="typed", source="entered", basic_time_min=0.25)
    status, saved = save(server, "typed-tee", content("typed-tee", [typed]), None)
    assert status == 201
    assert saved["operations"][0]["basic_time_min"] == 0.25
    assert "tmu" not in saved["operations"][0]
