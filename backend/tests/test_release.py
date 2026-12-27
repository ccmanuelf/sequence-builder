"""Releasing a version, through the real wiring: HTTP to the API, the API to SQLite (SPEC S1, D2, AC1).

A release turns a draft's status to released and changes nothing else in it: the stored file is the same text with
that one word changed, and its figures are the same. The front door then offers it when it is the product's newest
released version; earlier releases stay released. A second release of the same version changes nothing and is
answered as the first. A save or an import that sends released is stored as a draft: the release route alone
releases. The trigger refuses every other change to a saved version, whoever makes it.
"""

import http.client
import sqlite3
from pathlib import Path

import pytest

from app import main
from app.storage import Storage
from tests.test_front_door import call, content
from tests.test_imports import EMBROIDERY, EMBROIDERY_MATERIALS, EMBROIDERY_WORK, do_import, new_product

STEPS = [("S10", 0.125, "per_piece"), ("S20", 0.3, "per_piece"), ("S30", 0.5, "per_bundle")]


def raw(server: tuple[str, int], key: str, version: int) -> str:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        connection.request("GET", f"/api/products/{key}/versions/{version}/file")
        return connection.getresponse().read().decode()
    finally:
        connection.close()


def draft(server: tuple[str, int], key: str) -> None:
    status, _ = call(server, "POST", f"/api/products/{key}/versions",
                     {"based_on_version": None, "content": content(key, "draft", STEPS)})
    assert status == 201


def test_a_release_changes_only_the_status_and_the_front_door_then_offers_it(server: tuple[str, int]) -> None:
    draft(server, "rel-one")
    before = raw(server, "rel-one", 1)
    _, minutes_before = call(server, "GET", "/api/products/rel-one/versions/1/minutes")
    _, released = call(server, "GET", "/api/released")
    assert "rel-one" not in {row["key"] for row in released}

    status, answer = call(server, "POST", "/api/products/rel-one/versions/1/release")
    assert status == 200
    assert answer["sequence"]["status"] == "released"

    after = raw(server, "rel-one", 1)
    assert before.count('"status": "draft"') == 1
    assert after == before.replace('"status": "draft"', '"status": "released"')
    _, minutes_after = call(server, "GET", "/api/products/rel-one/versions/1/minutes")
    assert minutes_after == minutes_before
    _, versions = call(server, "GET", "/api/products/rel-one/versions")
    assert [(row["version"], row["status"]) for row in versions] == [(1, "released")]
    _, released = call(server, "GET", "/api/released")
    assert {row["key"]: row["version"] for row in released}["rel-one"] == 1


def test_a_second_release_of_the_same_version_changes_nothing_and_is_answered_the_same(server: tuple[str, int]) -> None:
    draft(server, "rel-twice")
    first_status, first = call(server, "POST", "/api/products/rel-twice/versions/1/release")
    stored = raw(server, "rel-twice", 1)
    second_status, second = call(server, "POST", "/api/products/rel-twice/versions/1/release")
    assert (first_status, second_status) == (200, 200)
    assert second == first
    assert raw(server, "rel-twice", 1) == stored


def test_a_newer_release_takes_the_front_door_and_the_earlier_one_stays_released(server: tuple[str, int]) -> None:
    draft(server, "rel-newer")
    assert call(server, "POST", "/api/products/rel-newer/versions/1/release")[0] == 200
    changed = content("rel-newer", "draft", [("S10", 0.2, "per_piece")])
    assert call(server, "POST", "/api/products/rel-newer/versions",
                {"based_on_version": 1, "content": changed})[0] == 201
    _, released = call(server, "GET", "/api/released")
    assert {row["key"]: row["version"] for row in released}["rel-newer"] == 1

    assert call(server, "POST", "/api/products/rel-newer/versions/2/release")[0] == 200
    _, released = call(server, "GET", "/api/released")
    assert {row["key"]: row["version"] for row in released}["rel-newer"] == 2
    _, versions = call(server, "GET", "/api/products/rel-newer/versions")
    assert [(row["version"], row["status"]) for row in versions] == [(2, "released"), (1, "released")]


def test_a_save_that_sends_released_is_stored_as_a_draft(server: tuple[str, int]) -> None:
    # Released only through the release route (app/main.py, may_release): a new product and a change both come back
    # drafts, and the front door does not offer them.
    status, saved = call(server, "POST", "/api/products/rel-sent/versions",
                         {"based_on_version": None, "content": content("rel-sent", "released", STEPS)})
    assert status == 201
    assert saved["sequence"]["status"] == "draft"
    assert call(server, "GET", "/api/products/rel-sent/versions/1")[1]["sequence"]["status"] == "draft"
    assert call(server, "POST", "/api/products/rel-sent/versions/1/release")[0] == 200
    status, second = call(server, "POST", "/api/products/rel-sent/versions",
                          {"based_on_version": 1, "content": content("rel-sent", "released", STEPS)})
    assert status == 201
    assert (second["sequence"]["version"], second["sequence"]["status"]) == (2, "draft")
    _, released = call(server, "GET", "/api/released")
    assert {row["key"]: row["version"] for row in released}["rel-sent"] == 1


def test_an_import_that_sends_released_is_stored_as_a_draft(server: tuple[str, int]) -> None:
    first = new_product(server, "rel-import")
    sent = {**first, "sequence": {**first["sequence"], "status": "released"}}
    status, saved = do_import(server, sent, EMBROIDERY, EMBROIDERY_WORK, EMBROIDERY_MATERIALS)
    assert status == 201
    assert (saved["sequence"]["version"], saved["sequence"]["status"]) == (2, "draft")
    assert call(server, "GET", "/api/products/rel-import/versions/2")[1]["sequence"]["status"] == "draft"
    _, released = call(server, "GET", "/api/released")
    assert "rel-import" not in {row["key"] for row in released}


@pytest.mark.parametrize("path", ["/api/products/rel-missing/versions/1/release",
                                  "/api/products/rel-one/versions/9/release"])
def test_releasing_an_unknown_version_is_404(server: tuple[str, int], path: str) -> None:
    status, answer = call(server, "POST", path)
    assert status == 404
    assert "has no version" in answer["detail"]


def test_a_session_that_may_not_release_is_refused_and_nothing_changes(server: tuple[str, int],
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    draft(server, "rel-creator")
    before = raw(server, "rel-creator", 1)
    monkeypatch.setattr(main, "current_session", lambda: {"mode": "team", "role": "creator"})
    status, answer = call(server, "POST", "/api/products/rel-creator/versions/1/release")
    assert status == 403
    assert answer["detail"] == "only a PowerUser or an Admin releases a version"
    assert raw(server, "rel-creator", 1) == before


@pytest.mark.parametrize("role, may", [("reader", False), ("creator", False), ("poweruser", True), ("admin", True)])
def test_only_a_poweruser_or_an_admin_may_release(role: str, may: bool) -> None:
    assert main.may_release({"mode": "team", "role": role}) is may


def test_the_trigger_refuses_every_change_but_a_release(server: tuple[str, int], site: Path) -> None:
    draft(server, "rel-guard")
    path = site.parent / "test.db"
    db = sqlite3.connect(path, isolation_level=None)
    try:
        old = db.execute("SELECT file FROM version WHERE product_key = 'rel-guard'").fetchone()[0]
        released = old.replace('"status": "draft"', '"status": "released"')
        refused = [
            # A release that also changes a figure.
            ("UPDATE version SET file = ? WHERE product_key = 'rel-guard'",
             (released.replace('"basic_time_min": 0.125', '"basic_time_min": 0.126'),)),
            # A figure changed, still a draft.
            ("UPDATE version SET file = ? WHERE product_key = 'rel-guard'",
             (old.replace('"basic_time_min": 0.125', '"basic_time_min": 0.126'),)),
            # A release that moves the row's own columns.
            ("UPDATE version SET file = ?, saved_at = 'x' WHERE product_key = 'rel-guard'", (released,)),
            ("UPDATE version SET file = ?, based_on_version = 7 WHERE product_key = 'rel-guard'", (released,)),
            ("UPDATE version SET file = ?, version = 9 WHERE product_key = 'rel-guard'", (released,)),
            ("UPDATE version SET file = 'not json' WHERE product_key = 'rel-guard'", ()),
        ]
        for sql, args in refused:
            with pytest.raises(sqlite3.IntegrityError, match="never edited"):
                db.execute(sql, args)
        assert db.execute("SELECT file FROM version WHERE product_key = 'rel-guard'").fetchone()[0] == old

        # The release itself is allowed, and once released a version never goes back to draft or changes again.
        db.execute("UPDATE version SET file = ? WHERE product_key = 'rel-guard'", (released,))
        for text in (old, released):
            with pytest.raises(sqlite3.IntegrityError, match="never edited"):
                db.execute("UPDATE version SET file = ? WHERE product_key = 'rel-guard'", (text,))
        with pytest.raises(sqlite3.IntegrityError, match="never removed"):
            db.execute("DELETE FROM version WHERE product_key = 'rel-guard'")
    finally:
        db.close()


def test_a_database_made_before_releases_takes_the_new_trigger(tmp_path: Path) -> None:
    path = tmp_path / "older.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE version (product_key TEXT NOT NULL, version INTEGER NOT NULL, based_on_version INTEGER,
                              saved_at TEXT NOT NULL, file TEXT NOT NULL, PRIMARY KEY (product_key, version));
        CREATE TRIGGER version_is_never_edited BEFORE UPDATE ON version
        BEGIN SELECT RAISE(ABORT, 'a saved version is never edited'); END;
    """)
    db.close()
    storage = Storage(path)
    db = sqlite3.connect(path)
    try:
        triggers = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' "
                                                   "AND tbl_name = 'version'")}
    finally:
        db.close()
    assert triggers == {"version_changes_only_by_release", "version_is_never_removed", "version_is_never_replaced"}
    storage.save_version(content("older", "draft", STEPS), None)
    data, changed = storage.release("older", 1)
    assert (data["sequence"]["status"], changed) == ("released", True)
