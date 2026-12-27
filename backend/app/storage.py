"""Saved sequences and loaded time-system libraries in SQLite.

One row per saved version, each holding the sequence file it was saved as. A saved version is never edited (SPEC
AC1): a change saves the next number, with `based_on_version` naming the version it came from. The one change a row
takes is its release (SPEC D2): a draft's file becomes the same file with its status released, once, and never back.
`release` is the only code that updates a row, and nothing deletes one. Three triggers refuse any other UPDATE, a
DELETE and a second row with the same product and number (which is how INSERT OR REPLACE would overwrite one).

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

from app import builtin_lists, codes, handoff, libraries, samples
from app.sequence_file import SequenceFileError, read_sequence, write_sequence

SCHEMA = """
CREATE TABLE IF NOT EXISTS version (
    product_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    based_on_version INTEGER,
    saved_at TEXT NOT NULL,
    file TEXT NOT NULL,
    PRIMARY KEY (product_key, version)
);
DROP TRIGGER IF EXISTS version_is_never_edited;
CREATE TRIGGER IF NOT EXISTS version_changes_only_by_release BEFORE UPDATE ON version
WHEN NOT (
    NEW.product_key IS OLD.product_key AND NEW.version IS OLD.version
    AND NEW.based_on_version IS OLD.based_on_version AND NEW.saved_at IS OLD.saved_at
    AND json_valid(NEW.file)
    AND json_extract(OLD.file, '$.sequence.status') = 'draft'
    AND json_extract(NEW.file, '$.sequence.status') = 'released'
    AND json(json_set(NEW.file, '$.sequence.status', 'draft')) = json(OLD.file)
)
BEGIN SELECT RAISE(ABORT, 'a saved version is never edited; releasing a draft is the one change it takes'); END;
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


# What a step imported from a calculator keeps from the import (app/handoff.py).
IMPORTED_FIELDS = handoff.IMPORTED_FIELDS


def _keep_imported_minutes(content: dict[str, Any], base_ops: list[dict[str, Any]], fresh: set[str]) -> None:
    """Refuse a change to a step's imported minutes, and a step made a calculator step, other than by an import: the
    import sets the steps named in `fresh`. Anything else about the step (its operation, phase, kind, predecessors,
    order) is the user's to change."""
    before = {op["op_id"]: op for op in base_ops if op.get("method") == "calculator"}
    errors = []
    for op in content.get("operations") or []:
        if not isinstance(op, dict) or op.get("op_id") in fresh:
            continue
        op_id = op.get("op_id")
        label = handoff.show(op_id)
        old = before.get(op_id) if isinstance(op_id, str) else None
        if old is not None:
            if any(op.get(field) != old.get(field) for field in IMPORTED_FIELDS):
                who = f"{old['calculator']['name']} {old['calculator']['version']}"
                errors.append(f"{label}: its minutes come from {who} and are read-only; import a new run of the "
                              "calculator to change them")
        elif op.get("method") == "calculator" or "calculator" in op:
            errors.append(f"{label}: a step with method calculator is made only by importing a calculator's hand-off "
                          "file")
    if errors:
        raise SequenceFileError(errors)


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

    def save_version(self, content: dict[str, Any], based_on_version: int | None,
                     handoff_file: dict[str, Any] | None = None, work: Any = None,
                     materials: Any = None) -> dict[str, Any]:
        """Save content as the product's next version and return the file as saved.

        `content` holds the file's `sequence` (without `version` and `based_on_version`), `settings`, `phases` and
        `operations`. With `based_on_version` None the product must be new; otherwise that version must exist.

        A step imported from a calculator keeps its minutes: they change only by an import (`handoff_file`, as
        app/handoff.py read it, with where each of its work and material lines lands). The material list is never sent:
        each version carries the one it is based on forward, without the lines of steps it removed, and an import
        replaces its calculator's earlier lines only where it lands (SPEC S7).
        """
        if "materials" in content:
            raise SequenceFileError(["materials: material lines come only from a calculator import"])
        key = (content.get("sequence") or {}).get("key")
        with self._connect() as db:
            # BEGIN IMMEDIATE takes the write lock now, so two saves can never take the same number.
            db.execute("BEGIN IMMEDIATE")
            try:
                latest = db.execute(
                    "SELECT MAX(version) FROM version WHERE product_key = ?", (key,)
                ).fetchone()[0]
                if based_on_version is None and latest is not None:
                    raise Conflict(f"product {key!r} already exists: save a change on one of its versions")
                base: dict[str, Any] = {}
                if based_on_version is not None:
                    found = db.execute(
                        "SELECT file FROM version WHERE product_key = ? AND version = ?", (key, based_on_version)
                    ).fetchone()
                    if found is None:
                        raise NotFound(f"product {key!r} has no version {based_on_version}")
                    base = read_sequence(found[0])
                elif handoff_file is not None:
                    raise NotFound(f"product {key!r} has no version to import into")
                base_ops = base.get("operations", [])
                fresh: set[str] = set()
                landed: list[dict[str, Any]] = []
                touched: set[str | None] = set()
                if handoff_file is not None:
                    content, landed, fresh, touched = handoff.place(handoff_file, content, base_ops, work, materials)
                _keep_imported_minutes(content, base_ops, fresh)
                sequence = dict(content.get("sequence") or {})
                kept_ids = {op.get("op_id") for op in content.get("operations") or [] if isinstance(op, dict)}
                calculator = (handoff_file or {}).get("calculator", {}).get("name")
                # A run replaces only its calculator's earlier lines where it lands: on the steps it touches (whose
                # minutes it replaces, or that it puts a material line on), and on no step only when it brings lines on
                # no step itself (app/handoff.py, place). Every other line is carried forward.
                material_list = [m for m in base.get("materials", [])
                                 if ("op_id" not in m or m["op_id"] in kept_ids)
                                 and not ((m.get("calculator") or {}).get("name") == calculator
                                          and m.get("op_id") in touched)]
                material_list += landed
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
                if material_list:
                    document["materials"] = material_list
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

    def released(self) -> list[dict[str, Any]]:
        """Each product that has a released version, with its newest released version: what the front door offers
        (SPEC S1). A product whose versions are all drafts is left out."""
        with self._connect() as db:
            rows = db.execute("SELECT product_key, file FROM version ORDER BY product_key, version DESC").fetchall()
        result, seen = [], set()
        for key, text in rows:
            if key in seen:
                continue
            sequence = read_sequence(text)["sequence"]
            if sequence["status"] != "released":
                continue
            seen.add(key)
            result.append({"key": key, "product_name": sequence["product_name"], "category": sequence.get("category"),
                           "version": sequence["version"]})
        return result

    def release(self, key: str, version: int) -> tuple[dict[str, Any], bool]:
        """Release a saved version (SPEC D2): its file becomes the same file with its status released, nothing else
        changed, and the front door then offers it when it is the product's newest released version. Returns the file
        and whether this call released it; a version already released is left as it is (releasing is one-way, and a
        second release changes nothing). Earlier releases of the product stay released, as its history."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT file FROM version WHERE product_key = ? AND version = ?", (key, version)
                ).fetchone()
                if row is None:
                    raise NotFound(f"product {key!r} has no version {version}")
                data = read_sequence(row[0])
                changed = data["sequence"]["status"] != "released"
                if changed:
                    data["sequence"]["status"] = "released"
                    text = write_sequence(data)
                    # The trigger refuses this UPDATE unless it changes the status from draft to released and nothing
                    # else in the row or its file.
                    db.execute("UPDATE version SET file = ? WHERE product_key = ? AND version = ?", (text, key, version))
                    data = read_sequence(text)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return data, changed

    def load_samples(self) -> tuple[list[str], list[str]]:
        """Save each sample sequence (app/samples.py) not yet here as its product's version 1, released. Returns the
        keys loaded and the keys already present, which are left as they are."""
        present = {row["key"] for row in self.products()}
        loaded = []
        for sample in samples.SAMPLES:
            if sample["key"] in present:
                continue
            try:
                self.save_version(samples.content(sample), None)
            except Conflict:
                # Saved by another request meanwhile: present, not loaded here.
                present.add(sample["key"])
                continue
            loaded.append(sample["key"])
        return loaded, [key for key in samples.KEYS if key in present]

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
