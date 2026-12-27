"""Saved sequences and loaded time-system libraries in SQLite.

One row per saved version, each holding the sequence file it was saved as. A saved version is never edited (SPEC
AC1). No code here updates or deletes a row, and three triggers refuse an UPDATE, a DELETE and a second row with the
same product and number (which is how INSERT OR REPLACE would overwrite one). A change saves the next number, with
`based_on_version` naming the version it came from.

Libraries are kept the same way: one row per library loaded, never edited, removed or replaced. A library with the
name and version of a stored one is the same library when its content is the same, and refused otherwise. The newest
library loaded for a system is the one its codes are looked up in.

The built-in lists and the starter step library (app/builtin_lists.py) are kept the same way: one row per version of
each, never edited. Version 1 of each is the app's own, stored the first time the database opens; an edit saves the
next number, based on the newest.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app import builtin_lists, codes, libraries
from app.sequence_file import read_sequence, write_sequence

SCHEMA = """
CREATE TABLE IF NOT EXISTS version (
    product_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    based_on_version INTEGER,
    saved_at TEXT NOT NULL,
    file TEXT NOT NULL,
    PRIMARY KEY (product_key, version)
);
CREATE TRIGGER IF NOT EXISTS version_is_never_edited BEFORE UPDATE ON version
BEGIN SELECT RAISE(ABORT, 'a saved version is never edited'); END;
CREATE TRIGGER IF NOT EXISTS version_is_never_removed BEFORE DELETE ON version
BEGIN SELECT RAISE(ABORT, 'a saved version is never removed'); END;
CREATE TRIGGER IF NOT EXISTS version_is_never_replaced BEFORE INSERT ON version
WHEN EXISTS (SELECT 1 FROM version WHERE product_key = NEW.product_key AND version = NEW.version)
BEGIN SELECT RAISE(ABORT, 'a saved version is never replaced'); END;
CREATE TABLE IF NOT EXISTS library (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    system TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    loaded_at TEXT NOT NULL,
    content TEXT NOT NULL,
    UNIQUE (name, version)
);
CREATE TRIGGER IF NOT EXISTS library_is_never_edited BEFORE UPDATE ON library
BEGIN SELECT RAISE(ABORT, 'a loaded library is never edited'); END;
CREATE TRIGGER IF NOT EXISTS library_is_never_removed BEFORE DELETE ON library
BEGIN SELECT RAISE(ABORT, 'a loaded library is never removed'); END;
CREATE TRIGGER IF NOT EXISTS library_is_never_replaced BEFORE INSERT ON library
WHEN EXISTS (SELECT 1 FROM library WHERE name = NEW.name AND version = NEW.version)
BEGIN SELECT RAISE(ABORT, 'a loaded library is never replaced'); END;
CREATE TABLE IF NOT EXISTS list_version (
    name TEXT NOT NULL,
    version INTEGER NOT NULL,
    based_on_version INTEGER,
    saved_at TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (name, version)
);
CREATE TRIGGER IF NOT EXISTS list_version_is_never_edited BEFORE UPDATE ON list_version
BEGIN SELECT RAISE(ABORT, 'a saved list version is never edited'); END;
CREATE TRIGGER IF NOT EXISTS list_version_is_never_removed BEFORE DELETE ON list_version
BEGIN SELECT RAISE(ABORT, 'a saved list version is never removed'); END;
CREATE TRIGGER IF NOT EXISTS list_version_is_never_replaced BEFORE INSERT ON list_version
WHEN EXISTS (SELECT 1 FROM list_version WHERE name = NEW.name AND version = NEW.version)
BEGIN SELECT RAISE(ABORT, 'a saved list version is never replaced'); END;
"""

# The app's version has one source, frontend/package.json.
APP_VERSION = json.loads((Path(__file__).resolve().parents[2] / "frontend" / "package.json").read_text())["version"]

# What every file this app writes says about itself (format v1, SPEC AC2).
FILE_HEADER = {
    "format": "sequence",
    "format_version": 1,
    "conventions_version": "1.3",
    "app": "sequence-builder",
    "app_version": APP_VERSION,
}


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Storage:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            try:
                for name in builtin_lists.NAMES:
                    if db.execute("SELECT 1 FROM list_version WHERE name = ?", (name,)).fetchone() is None:
                        db.execute(
                            "INSERT INTO list_version (name, version, based_on_version, saved_at, content) "
                            "VALUES (?, 1, NULL, ?, ?)",
                            (name, _now(), json.dumps(builtin_lists.SEED[name], ensure_ascii=False)),
                        )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            yield db
        finally:
            db.close()

    def save_version(self, content: dict[str, Any], based_on_version: int | None) -> dict[str, Any]:
        """Save content as the product's next version and return the file as saved.

        `content` holds the file's `sequence` (without `version` and `based_on_version`), `settings`, `phases` and
        `operations`. With `based_on_version` None the product must be new; otherwise that version must exist.
        """
        sequence = dict(content.get("sequence") or {})
        key = sequence.get("key")
        with self._connect() as db:
            # BEGIN IMMEDIATE takes the write lock now, so two saves can never take the same number.
            db.execute("BEGIN IMMEDIATE")
            try:
                latest = db.execute(
                    "SELECT MAX(version) FROM version WHERE product_key = ?", (key,)
                ).fetchone()[0]
                if based_on_version is None and latest is not None:
                    raise Conflict(f"product {key!r} already exists: save a change on one of its versions")
                if based_on_version is not None:
                    found = db.execute(
                        "SELECT 1 FROM version WHERE product_key = ? AND version = ?", (key, based_on_version)
                    ).fetchone()
                    if found is None:
                        raise NotFound(f"product {key!r} has no version {based_on_version}")
                # Every coded step is worked out again from its codes and the newest library, never taken from the page.
                codes.recompute(content, lambda system: self._newest_library(db, system))
                sequence["version"] = (latest or 0) + 1
                sequence["based_on_version"] = based_on_version
                saved_at = _now()
                document = {
                    **FILE_HEADER,
                    "created_at": saved_at,
                    "sequence": sequence,
                    "settings": content.get("settings"),
                    "phases": content.get("phases"),
                    "operations": content.get("operations"),
                }
                # write_sequence checks the whole file with the format v1 reader's rules before anything is stored.
                text = write_sequence(document)
                db.execute(
                    "INSERT INTO version (product_key, version, based_on_version, saved_at, file) VALUES (?, ?, ?, ?, ?)",
                    (key, sequence["version"], based_on_version, saved_at, text),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return read_sequence(text)

    def products(self) -> list[dict[str, Any]]:
        """Each product with its newest version's name, category, number and status."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT file FROM version v WHERE version = "
                "(SELECT MAX(version) FROM version WHERE product_key = v.product_key) ORDER BY product_key"
            ).fetchall()
        result = []
        for (text,) in rows:
            sequence = read_sequence(text)["sequence"]
            result.append({
                "key": sequence["key"],
                "product_name": sequence["product_name"],
                "category": sequence.get("category"),
                "latest_version": sequence["version"],
                "status": sequence["status"],
            })
        return result

    def versions(self, key: str) -> list[dict[str, Any]]:
        """The product's versions, newest first."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT file FROM version WHERE product_key = ? ORDER BY version DESC", (key,)
            ).fetchall()
        if not rows:
            raise NotFound(f"no product {key!r}")
        result = []
        for (text,) in rows:
            data = read_sequence(text)
            sequence = data["sequence"]
            result.append({
                "version": sequence["version"],
                "based_on_version": sequence["based_on_version"],
                "status": sequence["status"],
                "note": sequence.get("note"),
                "saved_at": data["created_at"],
            })
        return result

    def version_file(self, key: str, version: int) -> str:
        """The saved file's text, exactly as it was written."""
        with self._connect() as db:
            row = db.execute(
                "SELECT file FROM version WHERE product_key = ? AND version = ?", (key, version)
            ).fetchone()
        if row is None:
            raise NotFound(f"product {key!r} has no version {version}")
        return row[0]

    def _newest_library(self, db: sqlite3.Connection, system: str) -> codes.Library:
        row = db.execute(
            "SELECT content FROM library WHERE system = ? ORDER BY id DESC LIMIT 1", (system,)
        ).fetchone()
        if row is None:
            return None
        library = json.loads(row[0])
        return {"name": library["name"], "version": library["version"], "codes": libraries.lookup(library),
                "models": libraries.models(library), "index_scale": libraries.index_scale(library)}

    def newest_library(self, system: str) -> codes.Library:
        """The newest library loaded for a system, as codes.evaluate takes it, or None."""
        with self._connect() as db:
            return self._newest_library(db, system)

    def save_library(self, library: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Store a checked library and return its row, and whether it is new. The same name and version with the
        same content is the stored library; with other content it is refused (Conflict)."""
        content = libraries.canonical(library)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT system, content FROM library WHERE name = ? AND version = ?",
                    (library["name"], library["version"]),
                ).fetchone()
                if row is not None and row[1] != content:
                    raise Conflict(f"the library {libraries.show(library['name'])} version "
                                   f"{libraries.show(library['version'])} is already loaded for "
                                   f"{libraries.show(row[0])} with other content: give the changed library a new version")
                created = row is None
                if created:
                    db.execute(
                        "INSERT INTO library (system, name, version, loaded_at, content) VALUES (?, ?, ?, ?, ?)",
                        (library["system"], library["name"], library["version"], _now(), content),
                    )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        found = [entry for entry in self.libraries()
                 if (entry["name"], entry["version"]) == (library["name"], library["version"])]
        return found[0], created

    def libraries(self) -> list[dict[str, Any]]:
        """Every loaded library, newest first, with its code count (its models, for BasicMOST) and whether its system's
        codes are looked up in it."""
        with self._connect() as db:
            rows = db.execute("SELECT id, system, loaded_at, content FROM library ORDER BY id DESC").fetchall()
        result, in_use = [], set()
        for _id, system, loaded_at, content in rows:
            library = json.loads(content)
            result.append({
                "system": system,
                "name": library["name"],
                "version": library["version"],
                "source": library["source"],
                "licence_holder": library["licence_holder"],
                "code_count": libraries.entry_count(library),
                "loaded_at": loaded_at,
                "in_use": system not in in_use,
            })
            in_use.add(system)
        return result

    def _list_row(self, name: str, version: int, based_on: int | None, saved_at: str, content: str) -> dict[str, Any]:
        row = {"name": name, "version": version, "based_on_version": based_on, "saved_at": saved_at,
               "content": json.loads(content)}
        if name == builtin_lists.STARTER:
            row["studies"] = builtin_lists.studies(row["content"])
        return row

    def lists(self) -> list[dict[str, Any]]:
        """The newest version of each built-in list and of the starter library, in the order builtin_lists names them."""
        with self._connect() as db:
            rows = {row[0]: row for row in db.execute(
                "SELECT name, version, based_on_version, saved_at, content FROM list_version l WHERE version = "
                "(SELECT MAX(version) FROM list_version WHERE name = l.name)").fetchall()}
        return [self._list_row(*rows[name]) for name in builtin_lists.NAMES]

    def list_versions(self, name: str) -> list[dict[str, Any]]:
        """A list's versions, newest first, without their content."""
        self._known(name)
        with self._connect() as db:
            rows = db.execute("SELECT version, based_on_version, saved_at FROM list_version WHERE name = ? "
                              "ORDER BY version DESC", (name,)).fetchall()
        return [{"version": v, "based_on_version": b, "saved_at": at} for v, b, at in rows]

    def list_version(self, name: str, version: int) -> dict[str, Any]:
        self._known(name)
        with self._connect() as db:
            row = db.execute("SELECT name, version, based_on_version, saved_at, content FROM list_version "
                             "WHERE name = ? AND version = ?", (name, version)).fetchone()
        if row is None:
            raise NotFound(f"the list {name!r} has no version {version}")
        return self._list_row(*row)

    def save_list(self, name: str, content: Any, based_on_version: int) -> dict[str, Any]:
        """Check a list's next version and save it. It must be based on the newest version, so an edit made on an older
        one never hides a change saved since (Conflict)."""
        self._known(name)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                latest = db.execute("SELECT MAX(version) FROM list_version WHERE name = ?", (name,)).fetchone()[0]
                if based_on_version != latest:
                    raise Conflict(f"the list {name!r} is at version {latest}: open it again and make the change there")
                if name == builtin_lists.STARTER:
                    checked = builtin_lists.check_starter(content)
                else:
                    other = [n for n in builtin_lists.PHASE_LISTS if n != name]
                    keys: set[str] = set()
                    if name in builtin_lists.PHASE_LISTS:
                        newest = db.execute("SELECT content FROM list_version WHERE name = ? ORDER BY version DESC "
                                            "LIMIT 1", (other[0],)).fetchone()
                        keys = {entry["key"] for entry in json.loads(newest[0])["entries"]}
                    checked = builtin_lists.check_entries(name, content, keys)
                saved_at = _now()
                db.execute(
                    "INSERT INTO list_version (name, version, based_on_version, saved_at, content) VALUES (?, ?, ?, ?, ?)",
                    (name, latest + 1, latest, saved_at, json.dumps(checked, ensure_ascii=False)),
                )
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.list_version(name, latest + 1)

    @staticmethod
    def _known(name: str) -> None:
        if name not in builtin_lists.NAMES:
            raise NotFound(f"no list {name!r}")
