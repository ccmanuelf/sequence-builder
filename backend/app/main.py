"""The backend: the sequence API, and the built frontend served as static files."""

import json
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, cast

from decimal import Decimal

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.routing import Mount

from app import access, anatomy, builtin_lists, codes, demo as demo_copies, exports, handoff, studies, teardowns
from app.accounts import COOKIE, Accounts, Refused
from app.allowances import exact, minutes
from app.gate import Gate
from app.libraries import SYSTEMS, LibraryError, read_library
from app.sequence_file import MAX_FILE_BYTES, SequenceFileError, read_sequence
from app.storage import Conflict, NotFound, Storage

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# The database file. SEQUENCE_BUILDER_DB moves it, as the browser tests do to start from an empty one.
DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "sequence-builder.db"
# How many slowest steps the front door marks. SPEC S1 names the slowest steps and no count: three is the agent's
# call, 2026-12-27, reversible here.
SLOWEST_COUNT = 3
# Who may call each route is app/access.py's one table, checked before every route by the guard below. Who is calling:
# in solo mode, the default, the one user on this machine, who is Admin, with no sign-in; in team mode the account
# signed in by its session's cookie, or no one (app/accounts.py).
# How much of a JSON body the account routes read: a name, a role and a password fit many times over.
MAX_ACCOUNT_BODY = 16 * 1024


# Self-doc videos (SPEC S4, D3): recorded with the phone's own camera and uploaded through the browser, kept on this
# install only while their study is open, never in the public demo. The types a phone's camera records, refused by
# name otherwise, and a limit on one video's size: 1 GB, the agent's call (2026-12-27), for the owner to confirm;
# reversible here.
VIDEO_TYPES = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}
MAX_VIDEO_BYTES = 1024 ** 3
# One still per mark, taken in the browser from the video there, as a small JPEG: each cycle's still is its start mark's.
MAX_STILL_BYTES = 512 * 1024
# Demo mode (SPEC D1): set SEQUENCE_BUILDER_DEMO=1 for the public demo. Nothing is kept: no shared database is opened,
# and each visitor works in a private, temporary copy (app/demo.py). It turns video upload, the AI draft, team mode and
# accounts off, and answers a public name from any client (app/gate.py).
DEMO_ENV = "SEQUENCE_BUILDER_DEMO"
# What the demo refuses besides video upload and the AI draft: signing in and out and every account route, since it
# stays in solo mode and keeps no accounts.
DEMO_SOLO_ONLY = {("POST", "/api/session"), ("DELETE", "/api/session"), ("PUT", "/api/team"), ("GET", "/api/accounts"), ("POST", "/api/accounts"),
                  ("PUT", "/api/accounts/{account_id}"), ("PUT", "/api/accounts/{account_id}/password")}
DEMO_STAYS_SOLO = "the public demo stays in solo mode"


def _sniffed(head: bytes, kind: str) -> bool:
    """Whether a video's first bytes are what its type says: an ISO media file (MP4 and MOV) names its "ftyp" box
    first; a WebM file starts with the EBML header's id."""
    if kind == "video/webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    return head[4:8] == b"ftyp"


def size_text(size: int) -> str:
    """A size limit as a message says it: whole gigabytes or megabytes (1024-based) where it is one, else bytes. The
    page writes it the same way (frontend/src/lib/study.ts, sizeText)."""
    for unit, name in ((1024 ** 3, "GB"), (1024 ** 2, "MB")):
        if size >= unit and size % unit == 0:
            return f"{size // unit} {name}"
    return f"{size} bytes"


def as_draft(content: dict[str, Any]) -> dict[str, Any]:
    """The content a save or an import sends, with its status draft: the release route alone releases (app/access.py)."""
    return {**content, "sequence": {**content["sequence"], "status": "draft"}}


def create_app(frontend_dist: Path = FRONTEND_DIST, db_path: Path | None = None, demo: bool | None = None,
               max_video_bytes: int = MAX_VIDEO_BYTES, max_picture_bytes: int = anatomy.MAX_PICTURE_BYTES,
               ai_timeout: float = anatomy.AI_TIMEOUT_SECONDS, session_seconds: float | None = None,
               first_wait_seconds: float | None = None, demo_idle_seconds: float = demo_copies.IDLE_SECONDS,
               demo_cap: int = demo_copies.MAX_VISITORS, demo_root: Path | None = None,
               demo_read_only_idle_seconds: float = demo_copies.READ_ONLY_IDLE_SECONDS,
               demo_max_bytes: int = demo_copies.MAX_COPY_BYTES) -> FastAPI:
    if demo is None:
        demo = os.environ.get(DEMO_ENV) == "1"
    visitors: demo_copies.Visitors | None = None
    if demo:
        # Nothing kept (SPEC D1): no shared database; each API call works in its visitor's own copy (app/demo.py).
        visitors = demo_copies.Visitors.under(demo_root, idle_seconds=demo_idle_seconds, cap=demo_cap,
                                              read_only_idle_seconds=demo_read_only_idle_seconds,
                                              max_bytes=demo_max_bytes)
        storage = cast(Storage, demo_copies.Current("storage"))
        accounts = cast(Accounts, demo_copies.Current("accounts"))
    else:
        storage = Storage(db_path or Path(os.environ.get("SEQUENCE_BUILDER_DB") or DEFAULT_DB))
        # A video upload cut short by a crash or a stop leaves its partial file; none can be in progress yet, so it goes.
        storage.sweep_partial_videos()
        accounts = Accounts(storage.path, **{name: value for name, value in (("session_seconds", session_seconds),
                                                                             ("first_wait_seconds", first_wait_seconds))
                                             if value is not None})

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # The demo's copies go when the server stops.
        try:
            yield
        finally:
            if visitors is not None:
                visitors.close()

    def current_session(request: Request) -> dict[str, Any] | None:
        """Who is using the app: in solo mode its one user, Admin; in team mode the account the session cookie names
        while its session lasts, or None before anyone signs in. The demo is always solo."""
        if demo or not accounts.team_mode():
            return {"mode": "solo", "role": "admin", "name": None}
        return accounts.current(request.cookies.get(COOKIE))

    def guard(request: Request) -> None:
        """Every route's check, before it runs: the permission table's entry for its method and path (app/access.py)."""
        session = current_session(request)
        request.state.session = session
        if demo and (request.method, request.scope["route"].path) in DEMO_SOLO_ONLY:
            raise HTTPException(status_code=403, detail=DEMO_STAYS_SOLO)
        why = access.refusal(session, request.method, request.scope["route"].path)
        if why is not None:
            raise HTTPException(status_code=why[0], detail=why[1])

    # No /docs, /redoc or /openapi.json: nothing in the page calls them (no orphans).
    # Telemetry off, every part of it, whatever the environment says (FASTAPI_OTEL_AUTO_CONFIGURE included): nothing the
    # app sees may leave the machine (SPEC › Where data goes).
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(guard)], lifespan=lifespan,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
                             "auto_configure": False})
    # Before any route or file: in solo mode only this machine, by localhost on the app's own port; in both modes no
    # change sent from another site or origin (app/gate.py).
    # Added first, so it runs inside the gate: a request the gate refuses makes no visitor copy.
    if visitors is not None:
        app.add_middleware(demo_copies.DemoCopies, visitors=visitors)
    app.add_middleware(Gate, team_mode=(lambda: False) if demo else accounts.team_mode, demo=demo)
    video_upload = not demo

    @app.exception_handler(demo_copies.CopyFull)
    async def copy_full(_request: Request, exc: demo_copies.CopyFull) -> JSONResponse:
        # A change that would take a demo visitor's copy past its limit (app/demo.py).
        return demo_copies.copy_full_answer(exc.limit)

    @app.exception_handler(SequenceFileError)
    def refused(_request: Any, exc: SequenceFileError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(LibraryError)
    def library_refused(_request: Any, exc: LibraryError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(builtin_lists.ListError)
    def list_refused(_request: Any, exc: builtin_lists.ListError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(codes.CodeError)
    def codes_refused(_request: Any, exc: codes.CodeError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(handoff.HandoffError)
    def handoff_refused(_request: Any, exc: handoff.HandoffError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(teardowns.TeardownError)
    def teardown_refused(_request: Any, exc: teardowns.TeardownError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.exception_handler(anatomy.AnatomyError)
    def anatomy_refused(_request: Any, exc: anatomy.AnatomyError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"errors": exc.errors})

    @app.exception_handler(studies.StudyError)
    def study_refused(_request: Any, exc: studies.StudyError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(Refused)
    def account_refused(_request: Any, exc: Refused) -> JSONResponse:
        headers = {"retry-after": str(int(exc.wait) + 1)} if exc.wait is not None else None
        return JSONResponse(status_code=exc.status, content={"detail": exc.message}, headers=headers)

    # Team mode (SPEC AC7; app/accounts.py): who is using the app, signing in and out, the Admin's accounts.

    def session_answer(session: dict[str, Any] | None) -> dict[str, Any]:
        """Who is using the app, as the page shows it, with what each of its controls may do (app/access.py, may)."""
        return {"mode": "team" if session is None else session["mode"], "signed_in": session is not None,
                "role": None if session is None else session["role"],
                "name": None if session is None else session["name"],
                "engineer_role": accounts.engineer_role(), "demo": demo, "may": access.may(session)}

    async def json_object(request: Request) -> dict[str, Any]:
        """An account route's body, read here rather than by the framework, whose refusal would echo what was sent,
        a password included."""
        # JSON only: a page on another site can't send that without the browser asking first, so it can't sign
        # anyone in or out of an account here.
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            raise Refused(415, "send the body as application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_ACCOUNT_BODY:
                raise Refused(413, "the body is too large")
        try:
            body = json.loads(raw)
        except ValueError:
            raise Refused(422, "send a JSON object") from None
        if not isinstance(body, dict):
            raise Refused(422, "send a JSON object")
        return body

    def signed_in(request: Request, token: str, answer: dict[str, Any]) -> JSONResponse:
        """An answer that starts a session: its token only in an HttpOnly, SameSite=Strict cookie, Secure over https,
        never in the answer's body."""
        response = JSONResponse(content=answer)
        response.set_cookie(COOKIE, token, max_age=int(accounts.session_seconds), path="/", httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")
        return response

    def signed_out(answer: dict[str, Any]) -> JSONResponse:
        response = JSONResponse(content=answer)
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
        return response

    @app.get("/api/session")
    def session(request: Request) -> dict[str, Any]:
        return session_answer(request.state.session)

    @app.post("/api/session")
    async def sign_in(request: Request) -> JSONResponse:
        body = await json_object(request)
        # Hashing takes a moment: off the event loop, so other requests go on meanwhile.
        # Wrong passwords are counted per name and client address (app/accounts.py).
        address = request.client.host if request.client else "unknown"
        token = await run_in_threadpool(accounts.sign_in, body.get("name"), body.get("password"), address)
        return signed_in(request, token, session_answer(accounts.current(token)))

    @app.delete("/api/session")
    def sign_out(request: Request) -> JSONResponse:
        accounts.sign_out(request.cookies.get(COOKIE))
        return signed_out(session_answer(current_session(request) if not accounts.team_mode() else None))

    @app.put("/api/team")
    async def team(request: Request) -> JSONResponse:
        # Team mode on, with the Admin's own account named first, or off again (the Admin's). The demo stays solo.
        body = await json_object(request)
        on = body.get("on")
        if not isinstance(on, bool):
            raise Refused(422, 'send {"on": true, "name": …, "password": …} or {"on": false}')
        if not on:
            if not accounts.team_mode():
                raise Refused(409, "team mode is already off")
            accounts.turn_off()
            return signed_out(session_answer({"mode": "solo", "role": "admin", "name": None}))
        if demo:
            raise Refused(403, DEMO_STAYS_SOLO)
        token = await run_in_threadpool(accounts.turn_on, body.get("name"), body.get("password"))
        return signed_in(request, token, session_answer(accounts.current(token)))

    @app.get("/api/accounts")
    def account_list() -> list[dict[str, Any]]:
        return accounts.accounts()

    @app.post("/api/accounts", status_code=201)
    async def new_account(request: Request) -> JSONResponse:
        body = await json_object(request)
        return JSONResponse(status_code=201,
                            content=await run_in_threadpool(accounts.create, body.get("name"), body.get("role"),
                                                            body.get("password")))

    @app.put("/api/accounts/{account_id}")
    async def change_account(account_id: int, request: Request) -> dict[str, Any]:
        # An account's role, or its being disabled or enabled again; never removed, so its history stays.
        body = await json_object(request)
        if set(body) - {"role", "disabled"}:
            raise Refused(422, 'send "role", "disabled" or both')
        return accounts.update(account_id, body.get("role"), body.get("disabled"))

    @app.put("/api/accounts/{account_id}/password")
    async def reset_password(account_id: int, request: Request) -> dict[str, Any]:
        body = await json_object(request)
        return await run_in_threadpool(accounts.reset_password, account_id, body.get("password"))

    @app.put("/api/settings/engineer-role")
    def switch_engineer_role(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # The engineer position, off by default (SPEC Expectations): switched on, the app names the engineer beside each
        # step's default owner where the SPEC does (S4). It changes no permission (app/access.py).
        on = body.get("on")
        if not isinstance(on, bool) or set(body) != {"on"}:
            raise HTTPException(status_code=422, detail='send {"on": true} or {"on": false}')
        return {"engineer_role": accounts.set_engineer_role(on)}

    @app.get("/api/products")
    def products() -> list[dict[str, Any]]:
        return storage.products()

    @app.post("/api/products/{key}/versions", status_code=201)
    def save_version(key: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        content = body.get("content")
        based_on = body.get("based_on_version")
        if not isinstance(content, dict) or not isinstance(content.get("sequence"), dict):
            raise HTTPException(status_code=422, detail="content.sequence is missing")
        if based_on is not None and (isinstance(based_on, bool) or not isinstance(based_on, int)):
            raise HTTPException(status_code=422, detail="based_on_version must be a whole number or null")
        if content["sequence"].get("key") != key:
            raise HTTPException(status_code=422, detail="content.sequence.key must match the address")
        try:
            return storage.save_version(as_draft(content), based_on)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/handoff")
    async def read_handoff(request: Request) -> JSONResponse:
        # A calculator's hand-off file, as sent: what it holds and how each line lands, before anything is saved.
        raw = await _bounded_body(request)
        if raw is None:
            return _too_large()
        return JSONResponse(content=handoff.read_handoff(raw))

    @app.post("/api/products/{key}/imports", status_code=201)
    def save_import(key: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # The step editor's content with a hand-off file's lines placed, saved as the next version. The file is read
        # again here, so the minutes and quantities stored are the file's, never the page's.
        content = body.get("content")
        based_on = body.get("based_on_version")
        file = body.get("file")
        if not isinstance(content, dict) or not isinstance(content.get("sequence"), dict):
            raise HTTPException(status_code=422, detail="content.sequence is missing")
        if isinstance(based_on, bool) or not isinstance(based_on, int):
            raise HTTPException(status_code=422, detail="based_on_version must be a whole number")
        if content["sequence"].get("key") != key:
            raise HTTPException(status_code=422, detail="content.sequence.key must match the address")
        if not isinstance(file, str):
            raise HTTPException(status_code=422, detail="file: the hand-off file's text is missing")
        read = handoff.read_handoff(file)
        try:
            return storage.save_version(as_draft(content), based_on, read, body.get("work"), body.get("materials"))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/products/{key}/versions/{version}/release")
    def release(key: str, version: int) -> JSONResponse:
        # The version view's "Release" (SPEC D2). Its file keeps every step and figure; only its status becomes
        # released. A version already released is answered as it is, unchanged.
        try:
            data, _changed = storage.release(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return JSONResponse(content=data)

    @app.get("/api/released")
    def released() -> list[dict[str, Any]]:
        # The front door's products: each with its newest released version (SPEC S1).
        return storage.released()

    @app.post("/api/samples")
    def load_samples() -> JSONResponse:
        # The two sample sequences (app/samples.py), each saved as version 1, released, unless already here.
        loaded, present = storage.load_samples()
        return JSONResponse(status_code=201 if loaded else 200, content={"loaded": loaded, "present": present})

    @app.get("/api/products/{key}/versions")
    def versions(key: str) -> list[dict[str, Any]]:
        try:
            return storage.versions(key)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/products/{key}/versions/{version}")
    def version(key: str, version: int) -> Response:
        try:
            text = storage.version_file(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # The saved file, byte for byte: the page shows what a reader of the file would get.
        return Response(content=text, media_type="application/json")

    @app.get("/api/products/{key}/versions/{version}/file")
    def version_file(key: str, version: int) -> Response:
        try:
            text = storage.version_file(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # The same stored text, as a download. The key matched a stored file, so it holds only a-z, 0-9 and "-".
        return Response(content=text, media_type="application/json",
                        headers={"content-disposition": f'attachment; filename="{key}-v{version}.json"'})

    @app.get("/api/products/{key}/versions/{version}/export/{kind}")
    def version_export(key: str, version: int, kind: Literal["csv", "xlsx", "pdf"],
                       lang: Literal["en", "es"] = Query("en")) -> Response:
        try:
            text = storage.version_file(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # The same figures the minutes route gives (app/allowances.py, minutes), laid out as a file (app/exports.py).
        data = read_sequence(text)
        body = exports.export(kind, data, minutes(data), lang)
        return Response(content=body, media_type=exports.MEDIA[kind],
                        headers={"content-disposition": f'attachment; filename="{key}-v{version}.{kind}"'})

    @app.get("/api/products/{key}/versions/{version}/minutes")
    def version_minutes(key: str, version: int) -> dict[str, Any]:
        try:
            text = storage.version_file(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # Allowed minutes are worked out here, from the stored basic minutes and settings, never stored (SPEC AC4).
        data = read_sequence(text)
        answer = minutes(data)
        answer["slowest"] = slowest(answer)
        answer["coded"] = coded_steps(data)
        # Each step imported from a calculator, for the math view: its calculator, and whether the calculator's figure
        # is the step's allowed minutes, its own allowance included (app/handoff.py, figure_is_allowed).
        answer["imported"] = {op["op_id"]: {"calculator": op["calculator"],
                                            "allowance_included": handoff.figure_is_allowed(op["calculator"]["name"])}
                              for op in data["operations"] if op["method"] == "calculator"}
        return answer

    def slowest(answer: dict[str, Any]) -> list[str]:
        """The slowest steps per piece, for the front door (SPEC S1): those whose allowed minutes are at least the
        SLOWEST_COUNT-th highest, so a tie at the cut marks every step in it. Steps per bundle are left out: their
        minutes are per bundle, not per piece. Listed in the file's order."""
        per_piece = [(step["op_id"], Decimal(step["allowed_min"])) for step in answer["steps"]
                     if step["time_basis"] == "per_piece"]
        if not per_piece:
            return []
        ranked = sorted((allowed for _, allowed in per_piece), reverse=True)
        cut = ranked[min(SLOWEST_COUNT, len(ranked)) - 1]
        return [op_id for op_id, allowed in per_piece if allowed >= cut]

    def coded_steps(data: dict[str, Any]) -> dict[str, Any]:
        """Each coded step's codes worked out again against the newest library, for the math view, and whether they
        still give the stored TMU and basic minutes. When they do not, the math view says so and shows no formula.
        Each names the library the step was saved with and the newest loaded for its system; `missing` lists its
        codes the newest library does not hold, which refuse the next save."""
        pace_level = data["settings"]["pace_level"]
        found = {}
        for op in data["operations"]:
            if op["method"] not in SYSTEMS:
                continue
            newest = storage.newest_library(op["method"])
            entry: dict[str, Any] = {
                "system": op["method"], "codes": op.get("codes"), "evaluation": None, "errors": [], "missing": [],
                "saved_library": op.get("library"),
                "newest_library": None if newest is None else {"name": newest["name"], "version": newest["version"]},
            }
            try:
                entry["evaluation"] = codes.evaluate(op["method"], op.get("codes"), pace_level, newest,
                                                     data["settings"]["speed_term"], op.get("sewing"))
            except codes.CodeError as exc:
                entry["errors"] = exc.errors
                entry["missing"] = exc.missing
            evaluation = entry["evaluation"]
            if op["method"] in ("GSD", "BasicMOST", "MODAPTS"):
                # A GSD, BasicMOST or MODAPTS figure is stored by the figure rule (app/gsd.py, stored), and the
                # answer's text reads back as that same double.
                entry["agrees"] = (evaluation is not None and "tmu" in op
                                   and float(evaluation["tmu_sum"]) == op["tmu"]
                                   and float(evaluation["basic_min"]) == op["basic_time_min"])
            else:
                entry["agrees"] = (evaluation is not None and "tmu" in op
                                   and Decimal(evaluation["tmu_sum"]) == exact(op["tmu"])
                                   and Decimal(evaluation["basic_min"]) == exact(op["basic_time_min"]))
            found[op["op_id"]] = entry
        return found

    def _too_large() -> JSONResponse:
        return JSONResponse(status_code=413, content={"errors": [
            f"file: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"]})

    async def _bounded_body(request: Request) -> bytes | None:
        """The file's bytes as sent, read up to one byte past the limit, so a large body is refused without being
        kept; None when it is too large."""
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > MAX_FILE_BYTES:
            return None
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_FILE_BYTES:
                return None
        return bytes(raw)

    @app.post("/api/libraries")
    async def load_library(request: Request) -> JSONResponse:
        raw = await _bounded_body(request)
        if raw is None:
            return _too_large()
        library = read_library(raw)
        try:
            row, created = storage.save_library(library)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return JSONResponse(status_code=201 if created else 200, content=row)

    @app.get("/api/libraries")
    def loaded_libraries() -> list[dict[str, Any]]:
        return storage.libraries()

    @app.post("/api/codes/evaluate")
    def evaluate_codes(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # The page's codes field: each code's TMU, the sum and the basic minutes, from the newest library. Nothing the
        # page sends but the system, the codes, the pace level and, for a GSD step, the speed term and the step's
        # sewing inputs is read.
        system = body.get("system")
        library = storage.newest_library(system) if system in SYSTEMS else None
        return codes.evaluate(system, body.get("codes"), body.get("pace_level"), library, body.get("speed_term"),
                              body.get("sewing"))

    @app.get("/api/lists")
    def lists() -> list[dict[str, Any]]:
        # The newest version of each built-in list and of the starter library: what the page offers.
        return storage.lists()

    @app.get("/api/lists/{name}/versions")
    def list_versions(name: str) -> list[dict[str, Any]]:
        try:
            return storage.list_versions(name)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/lists/{name}/versions/{version}")
    def list_version(name: str, version: int) -> dict[str, Any]:
        try:
            return storage.list_version(name, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/lists/{name}/versions", status_code=201)
    def save_list(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        based_on = body.get("based_on_version")
        if isinstance(based_on, bool) or not isinstance(based_on, int):
            raise HTTPException(status_code=422, detail="based_on_version must be a whole number")
        try:
            return storage.save_list(name, body.get("content"), based_on)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/starter-steps/basic")
    def starter_basic(body: Any = Body(...)) -> dict[str, Any]:
        # A starter step added to the step editor: its basic minutes, worked back from its SMV with the allowances of
        # the version being edited, so its allowed minutes are the SMV (app/builtin_lists.py, starter_basic).
        return builtin_lists.starter_basic(body)

    # The line-mode Self-doc study (SPEC S4, AC5; app/studies.py, the figures; app/storage.py, how it is kept).

    @app.get("/api/features")
    def features() -> dict[str, Any]:
        # What this install allows: video upload and the AI draft are off in demo mode (SPEC D1); picture upload, for
        # the manual Anatomy reveal, is on everywhere (SPEC S6, D8).
        settings = storage.settings()
        return {"video_upload": video_upload, "max_video_bytes": max_video_bytes, "video_types": list(VIDEO_TYPES),
                "picture_upload": True, "max_picture_bytes": max_picture_bytes,
                "picture_types": list(anatomy.PICTURE_TYPES),
                "ai_draft": {"demo": demo, "on": settings["ai_draft"], "cli_found": anatomy.cli_path() is not None,
                             "notice_confirmed_at": settings["ai_notice_confirmed_at"]}}

    def upload_off() -> HTTPException:
        return HTTPException(status_code=403, detail="video upload is off on this install (the public demo keeps no "
                                                     "video): run the app on your own machine for a Self-doc study")

    def study_answer(study: dict[str, Any]) -> dict[str, Any]:
        """A study as the page shows it: what is kept, and the figures worked out from it (app/studies.py)."""
        marks = studies.check_marks(study["marks"], study["cycles"])
        rating, apart = studies.check_ratings(study["rating"], study["cycle_ratings"], study["cycles"])
        op = next(op for op in read_sequence(storage.version_file(study["product_key"], study["version"]))["operations"]
                  if op["op_id"] == study["op_id"])
        return {**study, "video": study["video"] is not None, "operation": op["operation"],
                **studies.figures(study["cycles"], marks, rating, apart)}

    def found_study(study_id: int) -> dict[str, Any]:
        try:
            return storage.study(study_id)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/products/{key}/studies")
    def product_studies(key: str) -> list[dict[str, Any]]:
        return [study_answer(study) for study in storage.studies(key)]

    @app.post("/api/products/{key}/studies", status_code=201)
    def new_study(key: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if not video_upload:
            raise upload_off()
        version, op_id = body.get("version"), body.get("op_id")
        if isinstance(version, bool) or not isinstance(version, int):
            raise HTTPException(status_code=422, detail="version must be a whole number")
        if not isinstance(op_id, str):
            raise HTTPException(status_code=422, detail="op_id: name the step to study")
        try:
            return study_answer(storage.create_study(key, version, op_id))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/studies/{study_id}")
    def study(study_id: int) -> dict[str, Any]:
        return study_answer(found_study(study_id))

    async def receive_video(kind: str, item_id: int, request: Request) -> dict[str, Any]:
        """A study's or teardown's video, its bytes as the browser sends them, written to a file beside the database as
        they arrive, so a large one is never held in memory; refused past the limit, with nothing kept. Returns the
        stored row."""
        if not video_upload:
            raise upload_off()
        try:
            storage.check_video_slot(item_id, kind)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        kind_of = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if kind_of not in VIDEO_TYPES:
            raise HTTPException(status_code=415, detail=f"a video of type {handoff.show(kind_of or 'none')} is not "
                                                        "taken: upload an MP4, MOV or WebM video")
        limit = f"larger than {size_text(max_video_bytes)}"
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_video_bytes:
            raise HTTPException(status_code=413, detail=f"the video is {limit}")
        storage.videos.mkdir(parents=True, exist_ok=True)
        part = storage.videos / f"{kind}-{item_id}-{uuid.uuid4().hex}.part"
        try:
            size, head = 0, b""
            with part.open("xb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > max_video_bytes:
                        raise HTTPException(status_code=413, detail=f"the video is {limit}")
                    if len(head) < 8:
                        head = (head + chunk)[:8]
                    out.write(chunk)
            if size == 0:
                raise HTTPException(status_code=422, detail="the video is empty")
            if not _sniffed(head, kind_of):
                raise HTTPException(status_code=415, detail=f"the file is not the {kind_of} video it says it is")
            return storage.attach_video(item_id, part, VIDEO_TYPES[kind_of], kind)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            part.unlink(missing_ok=True)

    def send_video(kind: str, item_id: int) -> FileResponse:
        # Played back on the page, ranges included, while the study or teardown is open; gone once it is closed.
        path = storage.video_path(item_id, kind)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail=f"{kind} {item_id} has no video")
        media = next(media for media, suffix in VIDEO_TYPES.items() if path.suffix == suffix)
        return FileResponse(path, media_type=media)

    async def receive_still(request: Request) -> bytes:
        """A mark's still as the browser sends it: a JPEG of at most MAX_STILL_BYTES."""
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "image/jpeg":
            raise HTTPException(status_code=415, detail="a still is a JPEG image")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_STILL_BYTES:
                raise HTTPException(status_code=413, detail=f"a still is larger than {MAX_STILL_BYTES // 1024} KB")
        if raw[:3] != b"\xff\xd8\xff":
            raise HTTPException(status_code=415, detail="the still is not a JPEG image")
        return bytes(raw)

    def send_still(kind: str, item_id: int, number: int) -> Response:
        try:
            return Response(content=storage.still(item_id, number, kind), media_type="image/jpeg")
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def discarded(kind: str, item_id: int) -> dict[str, Any]:
        # An open study or teardown removed with its marks, stills and video (the page asks first); a closed one is
        # kept as it is.
        try:
            storage.discard(item_id, kind)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"discarded": item_id}

    @app.put("/api/studies/{study_id}/video")
    async def upload_video(study_id: int, request: Request) -> dict[str, Any]:
        if not video_upload:
            raise upload_off()
        found_study(study_id)
        return study_answer(await receive_video("study", study_id, request))

    @app.get("/api/studies/{study_id}/video")
    def study_video(study_id: int) -> FileResponse:
        found_study(study_id)
        return send_video("study", study_id)

    @app.put("/api/studies/{study_id}")
    def mark_study(study_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # The count of cycles, the marks in seconds, the study's rating and the cycles rated apart, as the page holds
        # them; the readings and figures come back worked out here.
        found_study(study_id)
        try:
            return study_answer(storage.mark(study_id, body.get("cycles"), body.get("marks"), body.get("rating"),
                                             body.get("cycle_ratings", {})))
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.put("/api/studies/{study_id}/stills/{cycle}")
    async def put_still(study_id: int, cycle: int, request: Request) -> dict[str, Any]:
        found_study(study_id)
        raw = await receive_still(request)
        try:
            return study_answer(storage.put_still(study_id, cycle, raw))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/studies/{study_id}/stills/{cycle}")
    def still(study_id: int, cycle: int) -> Response:
        return send_still("study", study_id, cycle)

    @app.delete("/api/studies/{study_id}")
    def discard_study(study_id: int) -> dict[str, Any]:
        found_study(study_id)
        return discarded("study", study_id)

    @app.post("/api/studies/{study_id}/approve", status_code=201)
    def approve_study(study_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Saves the next version with the step measured and deletes the video (SPEC S4, AC5).
        found_study(study_id)
        try:
            saved, approved = storage.approve_study(study_id, body.get("wide_spread", False))
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"version": saved, "study": study_answer(approved)}

    # The table-mode teardown (SPEC S5, AC6; app/teardowns.py, the figures; app/storage.py, how it is kept). Its video,
    # stills and discard go through the study's own code above.

    def teardown_answer(found: dict[str, Any]) -> dict[str, Any]:
        """A teardown as the page shows it: what is kept, each seam with its figures once filled in, and what a seam
        may take (its phases, the newest GSD library's codes and the newest starter library's steps that are handling,
        app/teardowns.py, HANDLING_KINDS)."""
        context = storage.teardown_context(found)
        settings = context["settings"]
        seams = []
        for n, seam in enumerate(found["seams"], start=1):
            row = {"n": n, **seam, "figures": None}
            if found["status"] == "saved":
                # The figures the save worked out, kept with the seam (app/storage.py, save_teardown).
                row["figures"] = seam["figures"]
            elif teardowns.filled(seam):
                row["figures"] = teardowns.figures(seam, settings, context["library"], context["starter"])
            seams.append(row)
        library = context["library"]
        return {**found, "video": found["video"] is not None, "seams": seams,
                "complete": bool(seams) and all(row["figures"] is not None and not row["figures"]["errors"]
                                                for row in seams),
                "settings": {key: settings[key] for key in ("pace_level", "speed_term", "personal_fatigue_percent",
                                                            "machine_delay_percent")},
                "phases": context["phases"],
                "gsd_library": None if library is None else {"name": library["name"], "version": library["version"],
                                                             "codes": context["gsd_codes"]},
                "starter_steps": [{key: step[key] for key in ("key", "en", "es", "kind", "smv")}
                                  for step in teardowns.handling_steps(context["starter"])],
                # The version's parts map, when it has one: the parts a seam may name, those with estimated steps left.
                "parts_map": None if context["parts_map"] is None or found["status"] == "saved" else {
                    "anatomy_id": context["parts_map"]["anatomy_id"],
                    "parts": [{"n": part["n"], "name": part["name"]} for part in context["parts_map"]["parts"]
                              if part["correctable"]]}}

    def found_teardown(teardown_id: int) -> dict[str, Any]:
        try:
            return storage.teardown(teardown_id)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def changed_teardown(change: Any) -> dict[str, Any]:
        try:
            return teardown_answer(change())
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/products/{key}/teardowns")
    def product_teardowns(key: str) -> list[dict[str, Any]]:
        return [teardown_answer(found) for found in storage.teardowns(key)]

    @app.get("/api/teardowns")
    def new_product_teardowns() -> list[dict[str, Any]]:
        # The teardowns that start a new product, for the products screen, where they are started and found again.
        return [teardown_answer(found) for found in storage.new_product_teardowns()]

    @app.post("/api/products/{key}/teardowns", status_code=201)
    def new_teardown(key: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Of a saved version ({"version"}), or starting a new product ({"product_name", "settings"}).
        if not video_upload:
            raise upload_off()
        return changed_teardown(lambda: storage.create_teardown(key, body.get("version"), body.get("product_name"),
                                                                body.get("settings")))

    @app.get("/api/teardowns/{teardown_id}")
    def teardown(teardown_id: int) -> dict[str, Any]:
        return teardown_answer(found_teardown(teardown_id))

    @app.put("/api/teardowns/{teardown_id}/video")
    async def upload_teardown_video(teardown_id: int, request: Request) -> dict[str, Any]:
        if not video_upload:
            raise upload_off()
        found_teardown(teardown_id)
        return teardown_answer(await receive_video("teardown", teardown_id, request))

    @app.get("/api/teardowns/{teardown_id}/video")
    def teardown_video(teardown_id: int) -> FileResponse:
        found_teardown(teardown_id)
        return send_video("teardown", teardown_id)

    @app.post("/api/teardowns/{teardown_id}/seams")
    def mark_seam(teardown_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # A seam marked on playback, at the video's time in seconds; its still follows (the stills route).
        found_teardown(teardown_id)
        return changed_teardown(lambda: storage.add_seam(teardown_id, body.get("mark")))

    @app.delete("/api/teardowns/{teardown_id}/seams/last")
    def undo_seam(teardown_id: int) -> dict[str, Any]:
        found_teardown(teardown_id)
        return changed_teardown(lambda: storage.undo_seam(teardown_id))

    @app.put("/api/teardowns/{teardown_id}/seams/{n}")
    def fill_seam(teardown_id: int, n: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # A seam's details: its step name and phase, its measured length and unit, its sewing inputs and handling.
        found_teardown(teardown_id)
        return changed_teardown(lambda: storage.fill_seam(teardown_id, n, body))

    @app.put("/api/teardowns/{teardown_id}/stills/{n}")
    async def put_teardown_still(teardown_id: int, n: int, request: Request) -> dict[str, Any]:
        found_teardown(teardown_id)
        raw = await receive_still(request)
        return changed_teardown(lambda: storage.put_teardown_still(teardown_id, n, raw))

    @app.get("/api/teardowns/{teardown_id}/stills/{n}")
    def teardown_still(teardown_id: int, n: int) -> Response:
        return send_still("teardown", teardown_id, n)

    @app.delete("/api/teardowns/{teardown_id}")
    def discard_teardown(teardown_id: int) -> dict[str, Any]:
        found_teardown(teardown_id)
        return discarded("teardown", teardown_id)

    @app.post("/api/teardowns/{teardown_id}/save", status_code=201)
    def save_teardown(teardown_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Saves the seams as draft steps tagged derived, as the next version or a new product's version 1, and deletes
        # the video (SPEC S5, AC6).
        found_teardown(teardown_id)
        try:
            saved, kept = storage.save_teardown(teardown_id, body.get("lang", "en"))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"version": saved, "teardown": teardown_answer(kept)}

    # Install settings (SPEC D8, Where data goes): the AI draft's switch, the owner's, and the notice's confirmation.

    @app.get("/api/settings")
    def install_settings() -> dict[str, Any]:
        return storage.settings()

    @app.put("/api/settings/ai-draft")
    def switch_ai_draft(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        on = body.get("on")
        if not isinstance(on, bool) or set(body) != {"on"}:
            raise HTTPException(status_code=422, detail='send {"on": true} or {"on": false}')
        if on and demo:
            raise HTTPException(status_code=403, detail="the public demo never calls AI")
        return storage.set_ai_draft(on)

    @app.post("/api/settings/ai-notice")
    def confirm_ai_notice(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # The page showed the notice of what the AI draft sends and where, and the user confirmed it: recorded, with
        # the time, before the first send.
        if body != {"confirmed": True}:
            raise HTTPException(status_code=422, detail='send {"confirmed": true} once the notice was read')
        if demo:
            raise HTTPException(status_code=403, detail="the public demo never calls AI")
        try:
            return storage.confirm_ai_notice()
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # The Anatomy reveal (SPEC S6, D8; app/anatomy.py, the figures and the AI draft; app/storage.py, how it is kept).

    def anatomy_answer(found: dict[str, Any]) -> dict[str, Any]:
        """A parts map as the page shows it: what is kept, each part with its figures (frozen once saved), what a part
        may pick, and what the save still needs."""
        context = storage.anatomy_context(found)
        settings = context["settings"]
        parts = []
        for n, part in enumerate(found["parts"], start=1):
            figures = part["figures"] if found["status"] == "saved" else anatomy.figures(
                part, settings, context["starter"], context["lookup"], context["by_id"])
            parts.append({"n": n, **{key: value for key, value in part.items() if key != "figures"},
                          "figures": figures})
        return {**{key: value for key, value in found.items() if key != "parts"}, "parts": parts,
                "missing": [] if found["status"] == "saved" else anatomy.missing(found["parts"]),
                "complete": bool(parts) and not anatomy.missing(found["parts"])
                and all(not part["figures"]["errors"] for part in parts),
                "settings": {key: settings[key] for key in ("pace_level", "speed_term", "personal_fatigue_percent",
                                                            "machine_delay_percent")},
                "phases": context["phases"], "options": context["options"]}

    def found_anatomy(anatomy_id: int) -> dict[str, Any]:
        try:
            return storage.anatomy(anatomy_id)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def changed_anatomy(change: Any) -> dict[str, Any]:
        try:
            return anatomy_answer(change())
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/products/{key}/anatomies")
    def product_anatomies(key: str) -> list[dict[str, Any]]:
        return [anatomy_answer(found) for found in storage.anatomies(key)]

    @app.get("/api/anatomies")
    def new_product_anatomies() -> list[dict[str, Any]]:
        # The parts maps that start a new product, for the products screen.
        return [anatomy_answer(found) for found in storage.new_product_anatomies()]

    @app.post("/api/products/{key}/anatomies", status_code=201)
    def new_anatomy(key: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Of a saved version ({"version"}), or starting a new product ({"product_name", "settings"}). The demo maps
        # parts by hand too (SPEC S6, D8): D1 turns off only AI and video upload there.
        return changed_anatomy(lambda: storage.create_anatomy(key, body.get("version"), body.get("product_name"),
                                                              body.get("settings")))

    @app.get("/api/anatomies/{anatomy_id}")
    def anatomy_map(anatomy_id: int) -> dict[str, Any]:
        return anatomy_answer(found_anatomy(anatomy_id))

    @app.post("/api/anatomies/{anatomy_id}/pictures")
    async def add_picture(anatomy_id: int, request: Request) -> dict[str, Any]:
        """A picture as the browser sends it: a PNG or JPEG, its type checked by its first bytes, at most
        max_picture_bytes, kept in the database, never in a served folder. On in the demo too (SPEC S6, D8)."""
        found_anatomy(anatomy_id)
        kind_of = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if kind_of == "application/pdf":
            raise HTTPException(status_code=415, detail="a PDF is not taken: save each page you need as a PNG or "
                                                        "JPEG picture and upload that")
        if kind_of not in anatomy.PICTURE_TYPES:
            raise HTTPException(status_code=415, detail=f"a picture of type {handoff.show(kind_of or 'none')} is not "
                                                        "taken: upload a PNG or JPEG picture")
        limit = f"the picture is larger than {size_text(max_picture_bytes)}"
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_picture_bytes:
            raise HTTPException(status_code=413, detail=limit)
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > max_picture_bytes:
                raise HTTPException(status_code=413, detail=limit)
        if not raw:
            raise HTTPException(status_code=422, detail="the picture is empty")
        if raw.startswith(anatomy.PDF_START):
            raise HTTPException(status_code=415, detail="the file is a PDF, not the picture it says it is: save each "
                                                        "page as a PNG or JPEG picture")
        if not anatomy.sniff_picture(bytes(raw[:8]), kind_of):
            raise HTTPException(status_code=415, detail=f"the file is not the {kind_of} picture it says it is")
        return changed_anatomy(lambda: storage.add_picture(anatomy_id, kind_of, bytes(raw)))

    @app.get("/api/anatomies/{anatomy_id}/pictures/{n}")
    def anatomy_picture(anatomy_id: int, n: int) -> Response:
        try:
            media, raw = storage.picture(anatomy_id, n)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(content=raw, media_type=media, headers={"x-content-type-options": "nosniff"})

    @app.delete("/api/anatomies/{anatomy_id}/pictures/{n}")
    def remove_picture(anatomy_id: int, n: int) -> dict[str, Any]:
        found_anatomy(anatomy_id)
        return changed_anatomy(lambda: storage.remove_picture(anatomy_id, n))

    @app.put("/api/anatomies/{anatomy_id}/parts")
    def set_parts(anatomy_id: int, body: Any = Body(...)) -> dict[str, Any]:
        # The parts as the page holds them: each its name, phase, picture, box and picks.
        found_anatomy(anatomy_id)
        return changed_anatomy(lambda: storage.set_parts(anatomy_id, body))

    @app.post("/api/anatomies/{anatomy_id}/ai-draft")
    def ai_draft(anatomy_id: int) -> dict[str, Any]:
        """The AI draft (SPEC D8): only with the owner's switch on, the notice confirmed, outside the demo, and the
        claude executable found. Its parts come back for the user to review and edit; none is kept as a part."""
        if demo:
            raise HTTPException(status_code=403, detail="the public demo never calls AI: mark the parts by hand")
        settings = storage.settings()
        if not settings["ai_draft"]:
            raise HTTPException(status_code=403, detail="the AI draft is off on this install: its owner switches it "
                                                        "on in settings")
        if settings["ai_notice_confirmed_at"] is None:
            raise HTTPException(status_code=409, detail="confirm the notice of what the AI draft sends, and where, "
                                                        "before its first send")
        executable = anatomy.cli_path()
        if executable is None:
            raise HTTPException(status_code=503, detail="the claude executable is not found on this machine: install "
                                                        "Claude Code and sign in, or mark the parts by hand")
        found = found_anatomy(anatomy_id)
        if found["status"] != "open":
            raise HTTPException(status_code=409, detail=f"parts map {anatomy_id} is saved: its parts are kept as "
                                                        "they are")
        pictures = storage.pictures(anatomy_id)
        if not pictures:
            raise HTTPException(status_code=409, detail="upload a picture first: the AI draft reads the pictures")
        context = storage.anatomy_context(found)
        text = anatomy.prompt(context["options"], anatomy.picture_names(pictures))
        stdout = anatomy.run_cli(executable, pictures, text, ai_timeout)
        drafted = anatomy.parse_reply(stdout, set(context["by_id"]), [n for n, _, _ in pictures])
        kept = changed_anatomy(lambda: storage.record_ai_draft(anatomy_id, drafted))
        return {"draft": drafted, "anatomy": kept}

    @app.delete("/api/anatomies/{anatomy_id}")
    def discard_anatomy(anatomy_id: int) -> dict[str, Any]:
        found_anatomy(anatomy_id)
        try:
            storage.discard_anatomy(anatomy_id)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"discarded": anatomy_id}

    @app.post("/api/anatomies/{anatomy_id}/save", status_code=201)
    def save_anatomy(anatomy_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Saves each part's picks as draft steps tagged estimated, as the next version or a new product's version 1,
        # and freezes the map (SPEC S6).
        found_anatomy(anatomy_id)
        try:
            saved, kept = storage.save_anatomy(anatomy_id, body.get("lang", "en"))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"version": saved, "anatomy": anatomy_answer(kept)}

    # Mounted last, so it can't shadow a route. A missing folder stops the server at startup: build the frontend first.
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    # A route the permission table does not name, or can't check, stops the app here, rather than running unchecked
    # (app/access.py).
    check_routes(app)
    return app


def routes(app: FastAPI) -> list[tuple[str, str]]:
    """Every API route the app serves, by method and path template."""
    return [(method, route.path) for route in app.routes if isinstance(route, APIRoute) for method in route.methods]


def unchecked(app: FastAPI) -> list[str]:
    """Every route the permission table can't check, since its guard runs only before an API route: anything but an
    API route and the one static mount named "frontend" at the root (a websocket route, another mount, a plain
    route)."""
    found = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            continue
        if (isinstance(route, Mount) and route.name == "frontend" and route.path == ""
                and isinstance(route.app, StaticFiles)):
            continue
        found.append(f"{type(route).__name__} {getattr(route, 'path', '?') or '/'}: not an API route, so the "
                     "permission table can't check it (app/access.py)")
    return found


def check_routes(app: FastAPI) -> None:
    """Stops the app while a route has no entry in the permission table, an entry names no route, or a route is one
    the table can't check."""
    gaps = access.missing(routes(app)) + unchecked(app)
    if gaps:
        raise RuntimeError("; ".join(gaps))

