"""The backend: the sequence API, and the built frontend served as static files."""

import os
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.allowances import minutes
from app.sequence_file import SequenceFileError, read_sequence
from app.storage import Conflict, NotFound, Storage

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# The database file. SEQUENCE_BUILDER_DB moves it, as the browser tests do to start from an empty one.
DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "sequence-builder.db"


def create_app(frontend_dist: Path = FRONTEND_DIST, db_path: Path | None = None) -> FastAPI:
    # No /docs, /redoc or /openapi.json: nothing in the page calls them (no orphans).
    # Telemetry off, every part of it, whatever the environment says (FASTAPI_OTEL_AUTO_CONFIGURE included): nothing the
    # app sees may leave the machine (SPEC › Where data goes).
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
                             "auto_configure": False})
    storage = Storage(db_path or Path(os.environ.get("SEQUENCE_BUILDER_DB") or DEFAULT_DB))

    @app.exception_handler(SequenceFileError)
    def refused(_request: Any, exc: SequenceFileError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"errors": exc.errors})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/session")
    def session() -> dict[str, str]:
        # Solo mode: the app runs on its user's own machine, with no sign-in, and that one user is Admin.
        return {"mode": "solo", "role": "admin"}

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
            return storage.save_version(content, based_on)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Conflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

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

    @app.get("/api/products/{key}/versions/{version}/minutes")
    def version_minutes(key: str, version: int) -> dict[str, Any]:
        try:
            text = storage.version_file(key, version)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        # Allowed minutes are worked out here, from the stored basic minutes and settings, never stored (SPEC AC4).
        return minutes(read_sequence(text))

    # Mounted last, so it can't shadow a route. A missing folder stops the server at startup: build the frontend first.
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    return app

