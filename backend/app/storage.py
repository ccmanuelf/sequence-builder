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

A Self-doc study (app/studies.py) is one row, changed while it is open and never after its approval, which saves the
next version and deletes the study's video; its stills are kept with it. An open study may be discarded, which removes
it with its marks, stills and video; nothing removes an approved study or its stills. A teardown (app/teardowns.py) is
kept the same way, through the same code: open while its seams are marked and filled in, saved once, which saves the
next version (or version 1 of a new product) and deletes its video, and never changed after.
"""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app import builtin_lists, codes, handoff, libraries, samples, studies, teardowns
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
CREATE TABLE IF NOT EXISTS study (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    op_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    video TEXT,
    cycles INTEGER NOT NULL,
    marks TEXT NOT NULL,
    rating TEXT NOT NULL,
    cycle_ratings TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'approved')),
    approved_version INTEGER,
    approved_at TEXT,
    wide_spread INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (product_key, version) REFERENCES version (product_key, version)
);
CREATE TRIGGER IF NOT EXISTS study_is_kept_once_approved BEFORE UPDATE ON study
WHEN OLD.status = 'approved'
BEGIN SELECT RAISE(ABORT, 'an approved study is never edited'); END;
CREATE TRIGGER IF NOT EXISTS approved_study_is_never_removed BEFORE DELETE ON study
WHEN OLD.status = 'approved'
BEGIN SELECT RAISE(ABORT, 'an approved study is never removed'); END;
CREATE TABLE IF NOT EXISTS study_still (
    study_id INTEGER NOT NULL REFERENCES study (id),
    cycle INTEGER NOT NULL,
    jpeg BLOB NOT NULL,
    PRIMARY KEY (study_id, cycle)
);
CREATE TRIGGER IF NOT EXISTS still_is_kept_once_approved_on_insert BEFORE INSERT ON study_still
WHEN (SELECT status FROM study WHERE id = NEW.study_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'a still is taken only while its study is open'); END;
CREATE TRIGGER IF NOT EXISTS still_is_kept_once_approved_on_update BEFORE UPDATE ON study_still
WHEN (SELECT status FROM study WHERE id = OLD.study_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'the stills of an approved study are never changed'); END;
CREATE TRIGGER IF NOT EXISTS still_is_kept_once_approved_on_delete BEFORE DELETE ON study_still
WHEN (SELECT status FROM study WHERE id = OLD.study_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'the stills of an approved study are never removed'); END;
CREATE TABLE IF NOT EXISTS teardown (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_key TEXT NOT NULL,
    version INTEGER,
    product_name TEXT,
    settings TEXT,
    created_at TEXT NOT NULL,
    video TEXT,
    seams TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'saved')),
    saved_version INTEGER,
    saved_at TEXT,
    CHECK ((version IS NULL) = (product_name IS NOT NULL)),
    FOREIGN KEY (product_key, version) REFERENCES version (product_key, version)
);
CREATE TRIGGER IF NOT EXISTS teardown_is_kept_once_saved BEFORE UPDATE ON teardown
WHEN OLD.status = 'saved'
BEGIN SELECT RAISE(ABORT, 'a saved teardown is never edited'); END;
CREATE TRIGGER IF NOT EXISTS saved_teardown_is_never_removed BEFORE DELETE ON teardown
WHEN OLD.status = 'saved'
BEGIN SELECT RAISE(ABORT, 'a saved teardown is never removed'); END;
CREATE TABLE IF NOT EXISTS teardown_still (
    teardown_id INTEGER NOT NULL REFERENCES teardown (id),
    seam INTEGER NOT NULL,
    jpeg BLOB NOT NULL,
    PRIMARY KEY (teardown_id, seam)
);
CREATE TRIGGER IF NOT EXISTS teardown_still_is_kept_once_saved_on_insert BEFORE INSERT ON teardown_still
WHEN (SELECT status FROM teardown WHERE id = NEW.teardown_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'a still is taken only while its teardown is open'); END;
CREATE TRIGGER IF NOT EXISTS teardown_still_is_kept_once_saved_on_update BEFORE UPDATE ON teardown_still
WHEN (SELECT status FROM teardown WHERE id = OLD.teardown_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'the stills of a saved teardown are never changed'); END;
CREATE TRIGGER IF NOT EXISTS teardown_still_is_kept_once_saved_on_delete BEFORE DELETE ON teardown_still
WHEN (SELECT status FROM teardown WHERE id = OLD.teardown_id) IS NOT 'open'
BEGIN SELECT RAISE(ABORT, 'the stills of a saved teardown are never removed'); END;
"""

# The two kinds of video capture, a Self-doc study (app/studies.py) and a teardown (app/teardowns.py), kept the same
# way: a row open while its video is marked, its stills numbered by mark, closed once (approved or saved) and never
# changed after. Their video, stills and discard share one code path below.
CAPTURES = {
    "study": {"table": "study", "stills": "study_still", "owner": "study_id", "number": "cycle",
              "closed": "approved: its marks, ratings and stills are kept as they are"},
    "teardown": {"table": "teardown", "stills": "teardown_still", "owner": "teardown_id", "number": "seam",
                 "closed": "saved: its seams and stills are kept as they are"},
}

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
        # A study's video, kept beside the database while its study is open, outside any folder the app serves; the
        # folder is made with the first video uploaded.
        self.videos = path.parent / "videos"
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
        with self._connect() as db:
            # BEGIN IMMEDIATE takes the write lock now, so two saves can never take the same number.
            db.execute("BEGIN IMMEDIATE")
            try:
                text = self._insert_version(db, content, based_on_version, handoff_file, work, materials)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return read_sequence(text)

    def _insert_version(self, db: sqlite3.Connection, content: dict[str, Any], based_on_version: int | None,
                        handoff_file: dict[str, Any] | None, work: Any, materials: Any) -> str:
        """save_version's work, inside a write transaction the caller holds: the next version, checked and stored.
        Returns the stored text."""
        key = (content.get("sequence") or {}).get("key")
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
        return text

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

    # Self-doc studies (SPEC S4, AC5; app/studies.py). A study belongs to one step of a saved version. While it is
    # open its video sits in the videos folder and its marks, ratings and stills change as the user marks; each mark
    # keeps the frame there as a still, numbered as the mark is, so the still of the mark that ends the last cycle is
    # already there as the next cycle's when the count is raised. Its approval saves the next version with that step
    # timed and measured, deletes the video, and keeps the marks, ratings and one still per cycle, never changed
    # again (the study_* and still_* triggers). An open study may be discarded instead, which removes it all.

    def _study_row(self, db: sqlite3.Connection, study_id: int) -> dict[str, Any]:
        row = db.execute(
            "SELECT id, product_key, version, op_id, created_at, video, cycles, marks, rating, cycle_ratings, status, "
            "approved_version, approved_at, wide_spread FROM study WHERE id = ?", (study_id,)).fetchone()
        if row is None:
            raise NotFound(f"no study {study_id}")
        (id_, key, version, op_id, created_at, video, cycles, marks, rating, cycle_ratings, status, approved_version,
         approved_at, wide_spread) = row
        stills = self._stills(db, "study", study_id)
        return {"id": id_, "product_key": key, "version": version, "op_id": op_id, "created_at": created_at,
                "video": video, "cycles": cycles, "marks": json.loads(marks), "rating": rating,
                "cycle_ratings": json.loads(cycle_ratings), "status": status, "approved_version": approved_version,
                "approved_at": approved_at, "wide_spread": bool(wide_spread), "stills": stills}

    def study(self, study_id: int) -> dict[str, Any]:
        with self._connect() as db:
            return self._study_row(db, study_id)

    def studies(self, key: str) -> list[dict[str, Any]]:
        """The product's studies, newest first."""
        with self._connect() as db:
            ids = [row[0] for row in db.execute(
                "SELECT id FROM study WHERE product_key = ? ORDER BY id DESC", (key,)).fetchall()]
            return [self._study_row(db, study_id) for study_id in ids]

    def create_study(self, key: str, version: int, op_id: str) -> dict[str, Any]:
        """An open study of one step of a saved version, at the default count and rating, with no video yet. A step
        imported from a calculator keeps its calculator's minutes, so it takes no study."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT file FROM version WHERE product_key = ? AND version = ?",
                                 (key, version)).fetchone()
                if row is None:
                    raise NotFound(f"product {key!r} has no version {version}")
                op = next((op for op in read_sequence(row[0])["operations"] if op["op_id"] == op_id), None)
                if op is None:
                    raise NotFound(f"version {version} has no step {handoff.show(op_id)}")
                if op["method"] == "calculator":
                    calculator = f"{op['calculator']['name']} {op['calculator']['version']}"
                    raise studies.StudyError([f"{handoff.show(op_id)}: its minutes come from {calculator} and are "
                                              "read-only; import a new run of the calculator to change them"])
                cursor = db.execute(
                    "INSERT INTO study (product_key, version, op_id, created_at, video, cycles, marks, rating, "
                    "cycle_ratings, status) VALUES (?, ?, ?, ?, NULL, ?, '[]', ?, '{}', 'open')",
                    (key, version, op_id, _now(), studies.DEFAULT_CYCLES, studies.DEFAULT_RATING))
                study_id = cursor.lastrowid
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.study(study_id)

    def _row(self, db: sqlite3.Connection, kind: str, item_id: int) -> dict[str, Any]:
        return self._study_row(db, item_id) if kind == "study" else self._teardown_row(db, item_id)

    def _open(self, db: sqlite3.Connection, item_id: int, kind: str = "study") -> dict[str, Any]:
        found = self._row(db, kind, item_id)
        if found["status"] != "open":
            raise Conflict(f"{kind} {item_id} is {CAPTURES[kind]['closed']}")
        return found

    def video_path(self, item_id: int, kind: str = "study") -> Path | None:
        """Where an open study's or teardown's video is kept, or None when it has none."""
        with self._connect() as db:
            found = self._row(db, kind, item_id)
        return None if found["video"] is None else self.videos / found["video"]

    def check_video_slot(self, item_id: int, kind: str = "study") -> None:
        """Refuse an upload to a study or teardown that is closed or already has its video, before any byte is kept."""
        with self._connect() as db:
            found = self._open(db, item_id, kind)
        if found["video"] is not None:
            raise Conflict(f"{kind} {item_id} already has its video")

    def attach_video(self, item_id: int, part: Path, suffix: str, kind: str = "study") -> dict[str, Any]:
        """Keep an uploaded video, written to `part` in the videos folder, as the study's or teardown's video."""
        name = f"{kind}-{item_id}{suffix}"
        table = CAPTURES[kind]["table"]
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = self._open(db, item_id, kind)
                if found["video"] is not None:
                    raise Conflict(f"{kind} {item_id} already has its video")
                os.replace(part, self.videos / name)
                db.execute(f"UPDATE {table} SET video = ? WHERE id = ?", (name, item_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        with self._connect() as db:
            return self._row(db, kind, item_id)

    def _keep_still(self, db: sqlite3.Connection, kind: str, item_id: int, number: int, jpeg: bytes) -> None:
        """Keep a mark's still, numbered as the mark is; a new one replaces it while the row is open (the triggers)."""
        capture = CAPTURES[kind]
        changed = db.execute(f"UPDATE {capture['stills']} SET jpeg = ? WHERE {capture['owner']} = ? AND "
                             f"{capture['number']} = ?", (jpeg, item_id, number)).rowcount
        if not changed:
            db.execute(f"INSERT INTO {capture['stills']} ({capture['owner']}, {capture['number']}, jpeg) "
                       "VALUES (?, ?, ?)", (item_id, number, jpeg))

    def _stills(self, db: sqlite3.Connection, kind: str, item_id: int) -> list[int]:
        capture = CAPTURES[kind]
        return [number for (number,) in db.execute(
            f"SELECT {capture['number']} FROM {capture['stills']} WHERE {capture['owner']} = ? "
            f"ORDER BY {capture['number']}", (item_id,)).fetchall()]

    def still(self, item_id: int, number: int, kind: str = "study") -> bytes:
        capture = CAPTURES[kind]
        with self._connect() as db:
            row = db.execute(f"SELECT jpeg FROM {capture['stills']} WHERE {capture['owner']} = ? AND "
                             f"{capture['number']} = ?", (item_id, number)).fetchone()
        if row is None:
            raise NotFound(f"{kind} {item_id} has no still for {capture['number']} {number}")
        return row[0]

    def discard(self, item_id: int, kind: str = "study") -> None:
        """Remove an open study or teardown with its marks, stills and video. A closed one is kept as it is. The video
        is deleted before the transaction ends, so a video that cannot be deleted leaves the row as it was."""
        capture = CAPTURES[kind]
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = self._open(db, item_id, kind)
                db.execute(f"DELETE FROM {capture['stills']} WHERE {capture['owner']} = ?", (item_id,))
                db.execute(f"DELETE FROM {capture['table']} WHERE id = ?", (item_id,))
                if found["video"] is not None:
                    (self.videos / found["video"]).unlink(missing_ok=True)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def mark(self, study_id: int, cycles: Any, marks: Any, rating: Any, cycle_ratings: Any) -> dict[str, Any]:
        """Save the study's count, marks and ratings as the user sets them, checked (app/studies.py). Marks need its
        video."""
        cycles = studies.check_cycles(cycles)
        studies.check_marks(marks, cycles)
        studies.check_ratings(rating, cycle_ratings, cycles)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                study = self._open(db, study_id)
                if marks and study["video"] is None:
                    raise Conflict(f"study {study_id} has no video to mark yet: upload it first")
                db.execute("UPDATE study SET cycles = ?, marks = ?, rating = ?, cycle_ratings = ? WHERE id = ?",
                           (cycles, json.dumps(marks), rating, json.dumps(cycle_ratings, sort_keys=True), study_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.study(study_id)

    def put_still(self, study_id: int, cycle: int, jpeg: bytes) -> dict[str, Any]:
        """Keep the still taken from the video at mark `cycle`, the start of that cycle; a new one replaces it while
        open. The mark after the last cycle, number cycles + 1, keeps one too: it is the next cycle's start if the
        count is raised, and approval drops it otherwise."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                study = self._open(db, study_id)
                last = study["cycles"] + 1
                if not 1 <= cycle <= last:
                    raise NotFound(f"study {study_id} has no mark {cycle} (1 to {last})")
                if cycle > len(study["marks"]):
                    raise Conflict(f"mark {cycle} is not made yet")
                self._keep_still(db, "study", study_id, cycle, jpeg)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.study(study_id)

    def sweep_partial_videos(self) -> list[str]:
        """Remove the partial files an upload cut short left in the videos folder (a crash or a stop mid-upload): an
        upload writes to a `.part` file and moves it to the study's video only once it is whole. Run at startup,
        before any upload can be in progress. Returns the names removed."""
        if not self.videos.is_dir():
            return []
        removed = []
        for part in sorted(self.videos.glob("*.part")):
            if part.is_file():
                part.unlink(missing_ok=True)
                removed.append(part.name)
        return removed

    def approve_study(self, study_id: int, wide_spread: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Save the next version of the study's product, based on the version the study was opened on, with the
        step's basic minutes from the study, method timed and source measured, and the study approved; then delete
        the video. Every cycle must be marked and have its still. When the readings spread widely the approval is
        tagged "wide spread" (wide_spread true), and only then. The video is deleted before the transaction ends, so
        a video that cannot be deleted leaves nothing saved. Returns the saved file and the approved study."""
        if not isinstance(wide_spread, bool):
            raise studies.StudyError(["wide_spread: must be true or false"])
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                study = self._open(db, study_id)
                if study["video"] is None:
                    raise Conflict(f"study {study_id} has no video: upload it and mark its cycles first")
                cycles = study["cycles"]
                marks = studies.check_marks(study["marks"], cycles)
                rating, apart = studies.check_ratings(study["rating"], study["cycle_ratings"], cycles)
                answer = studies.figures(cycles, marks, rating, apart)
                if not answer["complete"]:
                    raise Conflict(f"{cycles} cycles take {cycles + 1} marks; study {study_id} has {len(marks)}")
                missing = [cycle for cycle in range(1, cycles + 1) if cycle not in study["stills"]]
                if missing:
                    raise Conflict(f"cycles {', '.join(map(str, missing))} have no still yet: undo back to "
                                   "them and mark them again")
                wide = answer["spread"]["wide"]
                if wide and not wide_spread:
                    raise Conflict(f"the readings spread widely: they ask for {answer['spread']['required']} cycles, "
                                   f"more than the {cycles} taken; take more cycles or approve tagged wide spread")
                if wide_spread and not wide:
                    raise Conflict("the readings do not spread widely, so the approval is not tagged wide spread")
                base = read_sequence(db.execute("SELECT file FROM version WHERE product_key = ? AND version = ?",
                                                (study["product_key"], study["version"])).fetchone()[0])
                operations = [studies.timed_step(op, cycles, rating, apart, answer["basic"]["stored"], wide_spread)
                              if op["op_id"] == study["op_id"] else op for op in base["operations"]]
                note = (f"{study['op_id']} timed by Self-doc study {study_id}: {cycles} cycles, measured"
                        + ("; wide spread" if wide_spread else ""))
                sequence = {**base["sequence"], "status": "draft", "note": note}
                content = {"sequence": sequence, "settings": base["settings"], "phases": base["phases"],
                           "operations": operations}
                text = self._insert_version(db, content, study["version"], None, None, None)
                saved = read_sequence(text)
                db.execute("DELETE FROM study_still WHERE study_id = ? AND cycle > ?", (study_id, cycles))
                db.execute("UPDATE study SET status = 'approved', video = NULL, approved_version = ?, approved_at = ?, "
                           "wide_spread = ? WHERE id = ?",
                           (saved["sequence"]["version"], saved["created_at"], int(wide_spread), study_id))
                # The video goes now, before the commit: if it cannot be deleted, the approval saves nothing.
                (self.videos / study["video"]).unlink(missing_ok=True)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return saved, self.study(study_id)

    # Table-mode teardowns (SPEC S5, AC6; app/teardowns.py). A teardown belongs to one saved version, or starts a new
    # product, named on it, with the settings it was started with. While it is open its video sits in the videos
    # folder, and each seam marked on playback keeps its still, numbered as the seam is; its details are filled in
    # seam by seam. Its save adds every seam as a draft step tagged derived and saves the next version (or version 1
    # of the new product), deletes the video, and keeps the seams and stills, never changed again (the teardown_*
    # triggers). An open teardown may be discarded instead, which removes it all (discard, shared with the study).

    def _teardown_row(self, db: sqlite3.Connection, teardown_id: int) -> dict[str, Any]:
        row = db.execute(
            "SELECT id, product_key, version, product_name, settings, created_at, video, seams, status, saved_version, "
            "saved_at FROM teardown WHERE id = ?", (teardown_id,)).fetchone()
        if row is None:
            raise NotFound(f"no teardown {teardown_id}")
        (id_, key, version, name, settings, created_at, video, seams, status, saved_version, saved_at) = row
        return {"id": id_, "product_key": key, "version": version, "product_name": name,
                "settings": None if settings is None else json.loads(settings), "created_at": created_at,
                "video": video, "seams": json.loads(seams), "status": status, "saved_version": saved_version,
                "saved_at": saved_at, "stills": self._stills(db, "teardown", teardown_id)}

    def teardown(self, teardown_id: int) -> dict[str, Any]:
        with self._connect() as db:
            return self._teardown_row(db, teardown_id)

    def teardowns(self, key: str) -> list[dict[str, Any]]:
        """The product's teardowns, newest first: those of its versions and one that starts it."""
        with self._connect() as db:
            ids = [row[0] for row in db.execute(
                "SELECT id FROM teardown WHERE product_key = ? ORDER BY id DESC", (key,)).fetchall()]
            return [self._teardown_row(db, teardown_id) for teardown_id in ids]

    def new_product_teardowns(self) -> list[dict[str, Any]]:
        """The teardowns that start a new product, newest first, open or saved."""
        with self._connect() as db:
            ids = [row[0] for row in db.execute(
                "SELECT id FROM teardown WHERE version IS NULL ORDER BY id DESC").fetchall()]
            return [self._teardown_row(db, teardown_id) for teardown_id in ids]

    def _newest_list(self, db: sqlite3.Connection, name: str) -> dict[str, Any]:
        return json.loads(db.execute("SELECT content FROM list_version WHERE name = ? ORDER BY version DESC LIMIT 1",
                                     (name,)).fetchone()[0])

    def teardown_context(self, found: dict[str, Any]) -> dict[str, Any]:
        """What a teardown's seams are worked out with: the settings, the phases a seam may take, the newest GSD
        library and its codes, and the newest starter library's steps. A teardown of a version takes the version's
        settings and phases; one that starts a product takes its own settings and the phases of both phase lists."""
        with self._connect() as db:
            if found["version"] is not None:
                base = read_sequence(db.execute("SELECT file FROM version WHERE product_key = ? AND version = ?",
                                                (found["product_key"], found["version"])).fetchone()[0])
                settings, phases = base["settings"], [{"key": ph["key"], "en": ph["name"], "es": ph["name"]}
                                                      for ph in base["phases"]]
            else:
                base = None
                settings = found["settings"]
                phases = [entry for name in builtin_lists.PHASE_LISTS
                          for entry in self._newest_list(db, name)["entries"]]
            library = self._newest_library(db, "GSD")
            row = db.execute("SELECT content FROM library WHERE system = 'GSD' ORDER BY id DESC LIMIT 1").fetchone()
            gsd_codes = [] if row is None else [{"code": entry["code"], "tmu": entry["tmu"],
                                                 "description": entry["description"]}
                                                for entry in json.loads(row[0])["codes"]]
            starter = {step["key"]: step for step in self._newest_list(db, builtin_lists.STARTER)["steps"]}
            machine_types = self._newest_list(db, "machine_types")["entries"]
        return {"base": base, "settings": settings, "phases": phases, "library": library, "gsd_codes": gsd_codes,
                "starter": starter, "machine_types": machine_types}

    def create_teardown(self, key: str, version: Any, product_name: Any, settings: Any) -> dict[str, Any]:
        """An open teardown with no video yet: of a saved version (`version`), or starting a new product
        (`product_name` and its `settings`, checked by the format reader as version 1 would be)."""
        if version is not None:
            if isinstance(version, bool) or not isinstance(version, int):
                raise teardowns.TeardownError(["version: must be a whole number, or null for a new product"])
            if product_name is not None or settings is not None:
                raise teardowns.TeardownError(["a teardown of a version takes the version's name and settings"])
        else:
            if not isinstance(product_name, str) or not product_name.strip():
                raise teardowns.TeardownError(["product_name: name the new product"])
            # The new product's version 1 as the format reader would read it, with one stand-in step, so its key,
            # name and settings are refused now, naming the field, rather than at the save.
            probe = {**FILE_HEADER, "created_at": _now(),
                     "sequence": {"key": key, "product_name": product_name.strip(), "status": "draft", "version": 1,
                                  "based_on_version": None},
                     "settings": settings, "phases": [{"key": "probe", "name": "probe"}],
                     "operations": [{"op_id": "S10", "step": 10, "phase": "probe", "operation": "probe",
                                     "kind": "manual", "predecessors": [], "method": "typed", "basic_time_min": 0,
                                     "time_basis": "per_piece", "source": "entered"}]}
            write_sequence(probe)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if version is not None:
                    if db.execute("SELECT 1 FROM version WHERE product_key = ? AND version = ?",
                                  (key, version)).fetchone() is None:
                        raise NotFound(f"product {key!r} has no version {version}")
                elif db.execute("SELECT 1 FROM version WHERE product_key = ?", (key,)).fetchone() is not None:
                    raise Conflict(f"product {key!r} already exists: start the teardown from one of its versions")
                cursor = db.execute(
                    "INSERT INTO teardown (product_key, version, product_name, settings, created_at, video, seams, "
                    "status) VALUES (?, ?, ?, ?, ?, NULL, '[]', 'open')",
                    (key, version, None if version is not None else product_name.strip(),
                     None if version is not None else json.dumps(settings), _now()))
                teardown_id = cursor.lastrowid
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.teardown(teardown_id)

    def _set_seams(self, teardown_id: int, change: Any) -> dict[str, Any]:
        """Change an open teardown's seams in one transaction: `change(db, found)` returns the new list."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = self._open(db, teardown_id, "teardown")
                seams = change(db, found)
                db.execute("UPDATE teardown SET seams = ? WHERE id = ?", (json.dumps(seams), teardown_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.teardown(teardown_id)

    def add_seam(self, teardown_id: int, mark: Any) -> dict[str, Any]:
        """A seam marked at `mark` seconds in the video, after the last one; its details are filled in after."""
        def change(_db: sqlite3.Connection, found: dict[str, Any]) -> list[dict[str, Any]]:
            if found["video"] is None:
                raise Conflict(f"teardown {teardown_id} has no video to mark yet: upload it first")
            seams = found["seams"]
            return [*seams, {"mark": teardowns.check_mark(mark, [seam["mark"] for seam in seams])}]
        return self._set_seams(teardown_id, change)

    def undo_seam(self, teardown_id: int) -> dict[str, Any]:
        """The last seam taken back, with its details and its still."""
        def change(db: sqlite3.Connection, found: dict[str, Any]) -> list[dict[str, Any]]:
            if not found["seams"]:
                raise Conflict(f"teardown {teardown_id} has no seam to take back")
            db.execute("DELETE FROM teardown_still WHERE teardown_id = ? AND seam = ?", (teardown_id,
                                                                                         len(found["seams"])))
            return found["seams"][:-1]
        return self._set_seams(teardown_id, change)

    def fill_seam(self, teardown_id: int, n: int, body: Any) -> dict[str, Any]:
        """A seam's details, checked (app/teardowns.py, check_seam) and kept with its mark."""
        found = self.teardown(teardown_id)
        if not 1 <= n <= len(found["seams"]):
            raise NotFound(f"teardown {teardown_id} has no seam {n}")
        phase_keys = [phase["key"] for phase in self.teardown_context(found)["phases"]]
        seam = teardowns.check_seam(n, body, phase_keys)

        def change(_db: sqlite3.Connection, current: dict[str, Any]) -> list[dict[str, Any]]:
            seams = current["seams"]
            if not 1 <= n <= len(seams):
                raise NotFound(f"teardown {teardown_id} has no seam {n}")
            return [*seams[:n - 1], {"mark": seams[n - 1]["mark"], **seam}, *seams[n:]]
        return self._set_seams(teardown_id, change)

    def put_teardown_still(self, teardown_id: int, n: int, jpeg: bytes) -> dict[str, Any]:
        """Keep the still taken from the video at seam `n`'s mark; a new one replaces it while open."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = self._open(db, teardown_id, "teardown")
                if not 1 <= n <= len(found["seams"]):
                    raise NotFound(f"teardown {teardown_id} has no seam {n} (1 to {len(found['seams'])})")
                self._keep_still(db, "teardown", teardown_id, n, jpeg)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self.teardown(teardown_id)

    def save_teardown(self, teardown_id: int, lang: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Save the teardown's seams as draft steps, each seam a GSD step tagged derived followed by a step for each
        starter step it adds as handling (app/teardowns.py, draft_steps): the next version of the version it was started
        on, based on it, with a note; or version 1 of the new product it starts. Every seam must be filled in, worked
        out and have its still. The video is deleted before the transaction ends, so a video that cannot be deleted
        leaves nothing saved. `lang` (en or es) names a new product's phases and each handling step. Returns the saved
        file and the saved teardown.

        The seam-to-step handover (app/teardowns.py, draft_steps) is the one place a teardown's steps are made; a later
        correction of the same steps (SPEC S6, the Anatomy reveal) starts from the version saved here."""
        if lang not in ("en", "es"):
            raise teardowns.TeardownError(["lang: en or es"])
        found = self.teardown(teardown_id)
        context = self.teardown_context(found)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = self._open(db, teardown_id, "teardown")
                if found["video"] is None:
                    raise Conflict(f"teardown {teardown_id} has no video: upload it and mark its seams first")
                seams = found["seams"]
                if not seams:
                    raise Conflict(f"teardown {teardown_id} has no seam marked yet")
                empty = [str(n) for n, seam in enumerate(seams, start=1) if not teardowns.filled(seam)]
                if empty:
                    raise Conflict(f"seams {', '.join(empty)} have no details yet: fill them in first")
                missing = [str(n) for n in range(1, len(seams) + 1) if n not in found["stills"]]
                if missing:
                    raise Conflict(f"seams {', '.join(missing)} have no still yet: undo back to them and mark them "
                                   "again")
                answers = [teardowns.figures(seam, context["settings"], context["library"], context["starter"])
                           for seam in seams]
                refused = [f"seam {n}: {message}" for n, answer in enumerate(answers, start=1)
                           for message in answer["errors"]]
                if refused:
                    raise teardowns.TeardownError(refused)
                base = context["base"]
                ops = base["operations"] if base else []
                used = {op["op_id"] for op in ops}
                step_no = max((op["step"] for op in ops), default=0)
                added = []
                for n, (seam, answer) in enumerate(zip(seams, answers, strict=True), start=1):
                    # Each step the seam gives is numbered 10 after the one before it.
                    for step in teardowns.draft_steps(seam, answer, teardown_id, n, lang, context["machine_types"]):
                        op_id = step["op_id"]
                        while op_id in used:
                            op_id += "x"
                        used.add(op_id)
                        step_no += 10
                        added.append({**step, "op_id": op_id, "step": step_no})
                note = f"{len(seams)} seam{'s' if len(seams) != 1 else ''} derived by teardown {teardown_id}"
                if base:
                    sequence = {**base["sequence"], "status": "draft", "note": note}
                    content = {"sequence": sequence, "settings": base["settings"], "phases": base["phases"],
                               "operations": [*ops, *added]}
                else:
                    names = {phase["key"]: phase[lang] for phase in context["phases"]}
                    phases = list(dict.fromkeys(seam["phase"] for seam in seams))
                    sequence = {"key": found["product_key"], "product_name": found["product_name"],
                                "status": "draft", "note": note}
                    content = {"sequence": sequence, "settings": context["settings"],
                               "phases": [{"key": key, "name": names[key]} for key in phases], "operations": added}
                text = self._insert_version(db, content, found["version"], None, None, None)
                saved = read_sequence(text)
                # Each seam keeps the figures it was saved with, so a later library never changes what it shows.
                frozen = [{**seam, "figures": answer} for seam, answer in zip(seams, answers, strict=True)]
                db.execute("UPDATE teardown SET status = 'saved', video = NULL, seams = ?, saved_version = ?, "
                           "saved_at = ? WHERE id = ?",
                           (json.dumps(frozen), saved["sequence"]["version"], saved["created_at"], teardown_id))
                # The video goes now, before the commit: if it cannot be deleted, the save saves nothing.
                (self.videos / found["video"]).unlink(missing_ok=True)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return saved, self.teardown(teardown_id)

    @staticmethod
    def _known(name: str) -> None:
        if name not in builtin_lists.NAMES:
            raise NotFound(f"no list {name!r}")
