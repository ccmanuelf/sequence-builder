"""The public demo's "nothing kept" (SPEC D1): each visitor works in a private, temporary copy of the app's database.

In demo mode (SEQUENCE_BUILDER_DEMO=1) no shared database is opened. The first API call of a visitor with no demo cookie
gets a random token in an HttpOnly, SameSite=Strict cookie, Secure over https, and a fresh SQLite file of its own, in a
folder of its own under one temporary folder outside every folder the app serves: the schema, the built-in lists and
both sample sequences, loaded and released (app/samples.py), so the front door works at once. Every later call with that
cookie works in that copy only, so nothing one visitor does is seen by another. A copy with a call still running is
never discarded; otherwise a copy goes when unused for longer than IDLE_SECONDS, or READ_ONLY_IDLE_SECONDS while it has
only been read (no change accepted yet). A new copy needs room under MAX_VISITORS: copies only read go first, the one
used longest ago first, and a copy holding changes is never discarded to make room, so when every copy holds changes a
new visitor is told the demo is full (503) and to try again in a few minutes. A copy holds at most MAX_COPY_BYTES, its
database file and anything else in its folder: a change past it is refused (507). A call whose cookie names a copy no
longer here (discarded, or the server restarted) gets a fresh copy and a new cookie, and its answer says so (the
DEMO_COPY header), so the page can tell the visitor; calls sent at once with the same cookie of a copy this server
discarded land on one fresh copy. The temporary folder goes when the server stops; a server killed outright leaves it to
the system's temporary folder cleanup.

The demo's pictures (the manual Anatomy reveal, SPEC S6, D8) live in that copy and go with it. Nothing here sends
anything off the machine.
"""

from __future__ import annotations

import hashlib
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.accounts import Accounts
from app.storage import Storage

# Engineering choices (the agent's, 2026-12-28, reversible here, the same as ALB-SAM's demo): a visitor's copy is
# discarded after 30 minutes unused, or after 2 minutes unused while it has only been read; at most 200 copies are live
# at once; and a copy holds at most 50 MB. A fresh copy with both samples is about 150 kilobytes on disk.
IDLE_SECONDS = 30 * 60
READ_ONLY_IDLE_SECONDS = 2 * 60
MAX_VISITORS = 200
MAX_COPY_BYTES = 50 * 1024 * 1024
# How long calls sent at once with the cookie of a copy this server discarded share the one fresh copy the first of
# them made, and how many such cookies are remembered (by hash only), the oldest forgotten first.
REPLACEMENT_SECONDS = 10
DISCARDED_KEPT = 10 * MAX_VISITORS
COOKIE = "sequence_builder_demo"
# The answer's header that names what happened to the visitor's copy: "new" for a fresh copy where nothing was lost (a
# first visit, or a copy only read), "restarted" when the cookie named a copy that held changes or that this server does
# not know, "full" when the demo has no room for a new copy (503), "copy-full" when a change would take the copy past
# its limit (507).
DEMO_COPY = "x-demo-copy"
# The one API call that touches no data, so it neither makes nor keeps a copy.
NO_COPY = {"/api/health"}
# Calls that change nothing: a copy that only had these is still a copy only read.
READS = {"GET", "HEAD", "OPTIONS"}
DEMO_FULL = "The public demo is full right now; try again in a few minutes."


def size_text(size: int) -> str:
    """A size limit as a message says it, by app/main.py's size_text rule: whole megabytes (1024-based) where it is
    one, else bytes."""
    if size >= 1024 ** 2 and size % 1024 ** 2 == 0:
        return f"{size // 1024 ** 2} MB"
    return f"{size} bytes"


def copy_full(limit: int) -> str:
    return (f"your copy of the public demo is full: a copy holds at most {size_text(limit)}. Run the app on your own "
            "machine for more")


class DemoFull(Exception):
    """No room for a new copy: every live copy holds changes or has a call running."""


class CopyFull(Exception):
    """A change that would take the visitor's copy past its limit."""

    def __init__(self, limit: int) -> None:
        super().__init__(copy_full(limit))
        self.limit = limit


def _full(error: BaseException | None) -> bool:
    """Whether SQLite refused a write for want of room (SQLITE_FULL), here or in what the error replaced: a ROLLBACK after
    SQLite already rolled the transaction back raises its own error over it."""
    while error is not None:
        if isinstance(error, sqlite3.OperationalError) and getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            return True
        error = error.__cause__ or error.__context__
    return False


class CappedStorage(Storage):
    """A visitor's Storage, whose database file may not grow past max_bytes: SQLite's own page limit, on every
    connection, refuses the write that would."""

    def __init__(self, path: Path, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        super().__init__(path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with super()._connect() as db:
            page = db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count = {max(self.max_bytes // page, 1)}")
            try:
                yield db
            except Exception as error:
                if _full(error):
                    raise CopyFull(self.max_bytes) from error
                raise


def folder_bytes(folder: Path) -> int:
    """What a copy holds on disk: its database file and anything else in its folder."""
    total = 0
    for path in folder.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            pass
    return total


@dataclass
class Visitor:
    folder: Path
    storage: CappedStorage
    accounts: Accounts
    last_used: float
    busy: int = 0
    # Whether a change was accepted in this copy; until then it is a copy only read, discarded sooner and first.
    changed: bool = False


@dataclass
class Replacement:
    """The fresh copy that calls carrying the same discarded cookie share, while the first of them makes it."""

    ready: threading.Event = field(default_factory=threading.Event)
    expires: float = float("inf")
    key: str | None = None
    visitor: Visitor | None = None
    token: str | None = None
    made: str | None = None
    full: bool = False


@dataclass
class Visitors:
    """The live copies, by the SHA-256 of their cookie's token, under one temporary folder."""

    root: Path
    idle_seconds: float = IDLE_SECONDS
    read_only_idle_seconds: float = READ_ONLY_IDLE_SECONDS
    cap: int = MAX_VISITORS
    max_bytes: int = MAX_COPY_BYTES
    replacement_seconds: float = REPLACEMENT_SECONDS
    clock: Callable[[], float] = time.monotonic
    live: dict[str, Visitor] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    # Copies being made, counted against the cap so calls at once cannot pass it.
    pending: int = 0
    # The cookies of copies this server discarded, by hash, each with whether its copy held changes.
    discarded: OrderedDict[str, bool] = field(default_factory=OrderedDict)
    replaced: dict[str, Replacement] = field(default_factory=dict)

    @classmethod
    def under(cls, parent: Path | None = None, **options: Any) -> Visitors:
        """A new temporary folder for the copies, in the system's temporary folder or the one given."""
        return cls(Path(tempfile.mkdtemp(prefix="sequence-builder-demo-", dir=parent)), **options)

    def _make(self) -> Visitor:
        folder = self.root / uuid.uuid4().hex
        storage = CappedStorage(folder / "visitor.db", self.max_bytes)
        storage.load_samples()
        return Visitor(folder, storage, Accounts(storage.path), self.clock())

    def _discard(self, key: str) -> Visitor:
        visitor = self.live.pop(key)
        self.discarded[key] = visitor.changed
        self.discarded.move_to_end(key)
        while len(self.discarded) > DISCARDED_KEPT:
            self.discarded.popitem(last=False)
        return visitor

    def _expired(self, now: float) -> list[Visitor]:
        """Take out the copies unused too long and the replacements past their time; never a copy in use."""
        for key in [key for key, entry in self.replaced.items() if entry.expires < now]:
            del self.replaced[key]
        return [self._discard(key) for key, visitor in list(self.live.items())
                if not visitor.busy and now - visitor.last_used > (
                    self.idle_seconds if visitor.changed else self.read_only_idle_seconds)]

    def _room(self, gone: list[Visitor]) -> None:
        """Make room for one new copy under the cap: copies only read go first, the one used longest ago first; a copy
        holding changes is never discarded for it, so with no room left the demo is full."""
        over = len(self.live) + self.pending + 1 - self.cap
        if over > 0:
            read_only = sorted((visitor.last_used, key) for key, visitor in self.live.items()
                               if not visitor.busy and not visitor.changed)
            gone.extend(self._discard(key) for _, key in read_only[:over])
            if len(self.live) + self.pending + 1 > self.cap:
                raise DemoFull
        self.pending += 1

    @staticmethod
    def _remove(visitors: list[Visitor]) -> None:
        for visitor in visitors:
            shutil.rmtree(visitor.folder, ignore_errors=True)

    def _fresh(self) -> tuple[Visitor, str, str]:
        """A fresh copy, made after _room counted it, entered under its new token's hash."""
        try:
            visitor = self._make()
        except BaseException:
            with self.lock:
                self.pending -= 1
            raise
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.pending -= 1
            visitor.busy = 1
            self.live[_hash(token)] = visitor
        return visitor, token, _hash(token)

    def enter(self, token: str | None) -> tuple[Visitor, str | None, str | None]:
        """The copy a call works in, marked in use: its own when its cookie names a live one; else a fresh one, with
        its new token and "new" or "restarted". Raises DemoFull when there is no room for a fresh one."""
        key = _hash(token) if token else None
        gone: list[Visitor] = []
        entry: Replacement | None = None
        making = False
        try:
            with self.lock:
                now = self.clock()
                gone.extend(self._expired(now))
                found = self.live.get(key) if key else None
                if found is not None:
                    found.last_used = now
                    found.busy += 1
                    return found, None, None
                if key is not None and key in self.replaced:
                    entry = self.replaced[key]
                elif key is not None and key in self.discarded:
                    # Only a cookie this server itself discarded is shared this way, never one it does not know, so no
                    # one can choose the cookie another browser's fresh copy is reached by.
                    self._room(gone)
                    entry = self.replaced[key] = Replacement()
                    making = True
                else:
                    self._room(gone)
        finally:
            self._remove(gone)
        if entry is None:
            visitor, fresh, _ = self._fresh()
            return visitor, fresh, "restarted" if token else "new"
        if making:
            assert key is not None
            try:
                visitor, fresh, fresh_key = self._fresh()
            except BaseException:
                with self.lock:
                    self.replaced.pop(key, None)
                entry.ready.set()
                raise
            with self.lock:
                entry.key, entry.visitor, entry.token = fresh_key, visitor, fresh
                entry.made = "restarted" if self.discarded.get(key, True) else "new"
                entry.expires = self.clock() + self.replacement_seconds
                self.discarded.pop(key, None)
            entry.ready.set()
            return visitor, fresh, entry.made
        # Another call with this cookie is making, or made, the fresh copy: wait for it and work there too.
        entry.ready.wait()
        with self.lock:
            if entry.visitor is not None and self.live.get(entry.key or "") is entry.visitor:
                entry.visitor.busy += 1
                entry.visitor.last_used = self.clock()
                return entry.visitor, entry.token, entry.made
            if self.replaced.get(key or "") is entry:
                del self.replaced[key or ""]
        # The first call failed, or its copy went since: this call is a stale cookie like any other.
        return self.enter(token)

    def leave(self, visitor: Visitor, changed: bool = False) -> None:
        with self.lock:
            visitor.busy -= 1
            visitor.last_used = self.clock()
            visitor.changed = visitor.changed or changed

    def close(self) -> None:
        with self.lock:
            self.live.clear()
        shutil.rmtree(self.root, ignore_errors=True)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# The copy of the call in progress, read by the routes through Current.
CURRENT: ContextVar[Visitor] = ContextVar("demo_visitor")


class Current:
    """Stands for the current call's Storage or Accounts, so the routes use a visitor's copy as they would the one
    shared database."""

    def __init__(self, part: str) -> None:
        self._part = part

    def __getattr__(self, name: str) -> Any:
        return getattr(getattr(CURRENT.get(), self._part), name)


def secure(scope: Scope) -> bool:
    """Whether the visitor reached the demo over https: by the server's own scheme, or, behind a proxy, by the first
    X-Forwarded-Proto it sent. Read for the cookie's Secure flag only."""
    forwarded = Headers(scope=scope).get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return scope.get("scheme") == "https" or forwarded == "https"


def cookie(token: str, over_https: bool) -> str:
    """The visitor's cookie: no Max-Age, so it lasts while the browser runs; its copy is discarded on the server."""
    return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if over_https else "")


def visitor_token(scope: Scope) -> str | None:
    for part in Headers(scope=scope).get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and value:
            return value
    return None


def copy_full_answer(limit: int) -> JSONResponse:
    return JSONResponse(status_code=507, content={"detail": copy_full(limit)}, headers={DEMO_COPY: "copy-full"})


class DemoCopies:
    """The ASGI middleware that gives each API call of the demo its visitor's copy."""

    def __init__(self, app: ASGIApp, visitors: Visitors) -> None:
        self.app = app
        self.visitors = visitors

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> Any:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path in NO_COPY:
            await self.app(scope, receive, send)
            return
        try:
            visitor, token, made = await run_in_threadpool(self.visitors.enter, visitor_token(scope))
        except DemoFull:
            await JSONResponse(status_code=503, content={"detail": DEMO_FULL},
                               headers={DEMO_COPY: "full", "retry-after": "120"})(scope, receive, send)
            return
        over_https = secure(scope)
        change = scope.get("method", "GET") not in READS
        accepted = False

        async def answer(message: Message) -> None:
            nonlocal accepted
            if message["type"] == "http.response.start":
                accepted = change and message["status"] < 400
                headers = MutableHeaders(scope=message)
                if token is not None:
                    headers.append("set-cookie", cookie(token, over_https))
                    headers[DEMO_COPY] = made or ""
            await send(message)

        reset = CURRENT.set(visitor)
        try:
            if change and await run_in_threadpool(folder_bytes, visitor.folder) >= self.visitors.max_bytes:
                await copy_full_answer(self.visitors.max_bytes)(scope, receive, answer)
            else:
                await self.app(scope, receive, answer)
        finally:
            CURRENT.reset(reset)
            self.visitors.leave(visitor, accepted)
