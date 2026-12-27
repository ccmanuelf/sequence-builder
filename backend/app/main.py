"""The backend: the sequence API, and the built frontend served as static files."""

import os
import uuid
from pathlib import Path
from typing import Any, Literal

from decimal import Decimal

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import builtin_lists, codes, exports, handoff, studies
from app.allowances import exact, minutes
from app.libraries import SYSTEMS, LibraryError, read_library
from app.sequence_file import MAX_FILE_BYTES, SequenceFileError, read_sequence
from app.storage import Conflict, NotFound, Storage

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# The database file. SEQUENCE_BUILDER_DB moves it, as the browser tests do to start from an empty one.
DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "sequence-builder.db"
# How many slowest steps the front door marks. SPEC S1 names the slowest steps and no count: three is the agent's
# call, 2026-12-27, reversible here.
SLOWEST_COUNT = 3
# Who may release a version (SPEC D2): a PowerUser or an Admin; a Creator saves drafts.
RELEASERS = frozenset({"poweruser", "admin"})


def current_session() -> dict[str, str]:
    """Who is using the app. Solo mode, the only mode so far: the app runs on its user's own machine, with no
    sign-in, and that one user is Admin."""
    return {"mode": "solo", "role": "admin"}


def may_release(session: dict[str, str]) -> bool:
    """Whether this session may release a version: the one check the release route makes, and where the role check
    of team mode (SB11) goes. In solo mode its one user is Admin, so it may. A version is released only through the
    release route: a save or an import stores a new version as a draft whatever status it sends (as_draft). The one
    exception is the samples route, whose two samples are saved released so the front door has something to show
    (SPEC D1, D4; app/samples.py)."""
    return session["role"] in RELEASERS


def may_approve_study(session: dict[str, str]) -> bool:
    """Whether this session may approve a Self-doc study, which saves a new version with the step measured. SPEC S4
    names the supervisor as the default owner, and an engineer where that role is on. In solo mode, the only mode so
    far, the one user is Admin and does every step, so it may; team mode (SB11) puts the supervisor's check here."""
    return session["role"] == "admin"


# Self-doc videos (SPEC S4, D3): recorded with the phone's own camera and uploaded through the browser, kept on this
# install only while their study is open, never in the public demo. The types a phone's camera records, refused by
# name otherwise, and a limit on one video's size: 1 GB, the agent's call (2026-12-27), for the owner to confirm;
# reversible here.
VIDEO_TYPES = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}
MAX_VIDEO_BYTES = 1024 ** 3
# One still per mark, taken in the browser from the video there, as a small JPEG: each cycle's still is its start mark's.
MAX_STILL_BYTES = 512 * 1024
# Demo mode (SPEC D1): set SEQUENCE_BUILDER_DEMO=1 for the public demo. So far it turns video upload off.
DEMO_ENV = "SEQUENCE_BUILDER_DEMO"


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
    """The content a save or an import sends, with its status draft: the release route alone releases (may_release)."""
    return {**content, "sequence": {**content["sequence"], "status": "draft"}}


def create_app(frontend_dist: Path = FRONTEND_DIST, db_path: Path | None = None, demo: bool | None = None,
               max_video_bytes: int = MAX_VIDEO_BYTES) -> FastAPI:
    # No /docs, /redoc or /openapi.json: nothing in the page calls them (no orphans).
    # Telemetry off, every part of it, whatever the environment says (FASTAPI_OTEL_AUTO_CONFIGURE included): nothing the
    # app sees may leave the machine (SPEC › Where data goes).
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
                             "auto_configure": False})
    storage = Storage(db_path or Path(os.environ.get("SEQUENCE_BUILDER_DB") or DEFAULT_DB))
    # A video upload cut short by a crash or a stop leaves its partial file; none can be in progress yet, so it goes.
    storage.sweep_partial_videos()
    if demo is None:
        demo = os.environ.get(DEMO_ENV) == "1"
    video_upload = not demo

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

    @app.exception_handler(studies.StudyError)
    def study_refused(_request: Any, exc: studies.StudyError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/session")
    def session() -> dict[str, str]:
        return current_session()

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
        if not may_release(current_session()):
            raise HTTPException(status_code=403, detail="only a PowerUser or an Admin releases a version")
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
        # What this install allows: video upload is off in demo mode (SPEC D1).
        return {"video_upload": video_upload, "max_video_bytes": max_video_bytes, "video_types": list(VIDEO_TYPES)}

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

    @app.put("/api/studies/{study_id}/video")
    async def upload_video(study_id: int, request: Request) -> dict[str, Any]:
        # The video's bytes as the browser sends them, written to a file beside the database as they arrive, so a
        # large one is never held in memory; refused past the limit, with nothing kept.
        if not video_upload:
            raise upload_off()
        found_study(study_id)
        try:
            storage.check_video_slot(study_id)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        kind = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if kind not in VIDEO_TYPES:
            raise HTTPException(status_code=415, detail=f"a video of type {handoff.show(kind or 'none')} is not taken: "
                                                        "upload an MP4, MOV or WebM video")
        limit = f"larger than {size_text(max_video_bytes)}"
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_video_bytes:
            raise HTTPException(status_code=413, detail=f"the video is {limit}")
        storage.videos.mkdir(parents=True, exist_ok=True)
        part = storage.videos / f"study-{study_id}-{uuid.uuid4().hex}.part"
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
            if not _sniffed(head, kind):
                raise HTTPException(status_code=415, detail=f"the file is not the {kind} video it says it is")
            return study_answer(storage.attach_video(study_id, part, VIDEO_TYPES[kind]))
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        finally:
            part.unlink(missing_ok=True)

    @app.get("/api/studies/{study_id}/video")
    def study_video(study_id: int) -> FileResponse:
        # Played back on the study page, ranges included, while the study is open; gone once it is approved.
        found_study(study_id)
        path = storage.video_path(study_id)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail=f"study {study_id} has no video")
        kind = next(kind for kind, suffix in VIDEO_TYPES.items() if path.suffix == suffix)
        return FileResponse(path, media_type=kind)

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
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "image/jpeg":
            raise HTTPException(status_code=415, detail="a still is a JPEG image")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_STILL_BYTES:
                raise HTTPException(status_code=413, detail=f"a still is larger than {MAX_STILL_BYTES // 1024} KB")
        if raw[:3] != b"\xff\xd8\xff":
            raise HTTPException(status_code=415, detail="the still is not a JPEG image")
        try:
            return study_answer(storage.put_still(study_id, cycle, bytes(raw)))
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/studies/{study_id}/stills/{cycle}")
    def still(study_id: int, cycle: int) -> Response:
        try:
            return Response(content=storage.still(study_id, cycle), media_type="image/jpeg")
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/studies/{study_id}")
    def discard_study(study_id: int) -> dict[str, Any]:
        # An open study removed with its marks, ratings, stills and video (the page asks first); an approved one is
        # kept as it is.
        found_study(study_id)
        try:
            storage.discard_study(study_id)
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"discarded": study_id}

    @app.post("/api/studies/{study_id}/approve", status_code=201)
    def approve_study(study_id: int, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        # Saves the next version with the step measured and deletes the video (SPEC S4, AC5).
        if not may_approve_study(current_session()):
            raise HTTPException(status_code=403, detail="only the study's owner approves it")
        found_study(study_id)
        try:
            saved, approved = storage.approve_study(study_id, body.get("wide_spread", False))
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"version": saved, "study": study_answer(approved)}

    # Mounted last, so it can't shadow a route. A missing folder stops the server at startup: build the frontend first.
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    return app

