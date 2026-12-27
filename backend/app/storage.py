"""Saved sequences in SQLite: one row per saved version, each holding the sequence file it was saved as.

A saved version is never edited (SPEC AC1). No code here updates or deletes a row, and three triggers refuse an
UPDATE, a DELETE and a second row with the same product and number (which is how INSERT OR REPLACE would overwrite
one). A change saves the next number, with `based_on_version` naming the version it came from.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
