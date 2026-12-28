"""Every test here calls the app over HTTP, the way a browser does, except the two that inspect how it is built."""

import http.client
import json
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from app.main import FRONTEND_DIST, create_app


def request(server: tuple[str, int], path: str, method: str = "GET") -> tuple[int, str, str]:
    """Sends the path exactly as written, so a test can ask for what a browser would tidy up first."""
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        connection.putrequest(method, path, skip_accept_encoding=True)
        connection.endheaders()
        response = connection.getresponse()
        return response.status, response.getheader("content-type", ""), response.read().decode()
    finally:
        connection.close()


def test_health_answers_through_the_app(server: tuple[str, int]) -> None:
    status, content_type, body = request(server, "/api/health")
    assert status == 200
    assert content_type == "application/json"
    assert json.loads(body) == {"status": "ok"}


def test_health_only_answers_get(server: tuple[str, int]) -> None:
    status, _, _ = request(server, "/api/health", method="POST")
    assert status == 405


def test_the_built_frontend_is_served(server: tuple[str, int]) -> None:
    status, content_type, body = request(server, "/")
    assert status == 200
    assert content_type.startswith("text/html")
    assert "the page" in body

    status, _, body = request(server, "/assets/app.js")
    assert status == 200
    assert "the script" in body


def test_the_app_has_exactly_these_routes(site: Path, tmp_path: Path) -> None:
    app = create_app(site, db_path=tmp_path / "routes.db")
    routes = sorted((route.path, sorted(route.methods)) for route in app.routes if isinstance(route, APIRoute))
    assert routes == [
        ("/api/accounts", ["GET"]),
        ("/api/accounts", ["POST"]),
        ("/api/accounts/{account_id}", ["PUT"]),
        ("/api/accounts/{account_id}/password", ["PUT"]),
        ("/api/anatomies", ["GET"]),
        ("/api/anatomies/{anatomy_id}", ["DELETE"]),
        ("/api/anatomies/{anatomy_id}", ["GET"]),
        ("/api/anatomies/{anatomy_id}/ai-draft", ["POST"]),
        ("/api/anatomies/{anatomy_id}/parts", ["PUT"]),
        ("/api/anatomies/{anatomy_id}/pictures", ["POST"]),
        ("/api/anatomies/{anatomy_id}/pictures/{n}", ["DELETE"]),
        ("/api/anatomies/{anatomy_id}/pictures/{n}", ["GET"]),
        ("/api/anatomies/{anatomy_id}/save", ["POST"]),
        ("/api/codes/evaluate", ["POST"]),
        ("/api/features", ["GET"]),
        ("/api/handoff", ["POST"]),
        ("/api/health", ["GET"]),
        ("/api/libraries", ["GET"]),
        ("/api/libraries", ["POST"]),
        ("/api/lists", ["GET"]),
        ("/api/lists/{name}/versions", ["GET"]),
        ("/api/lists/{name}/versions", ["POST"]),
        ("/api/lists/{name}/versions/{version}", ["GET"]),
        ("/api/products", ["GET"]),
        ("/api/products/{key}/anatomies", ["GET"]),
        ("/api/products/{key}/anatomies", ["POST"]),
        ("/api/products/{key}/imports", ["POST"]),
        ("/api/products/{key}/studies", ["GET"]),
        ("/api/products/{key}/studies", ["POST"]),
        ("/api/products/{key}/teardowns", ["GET"]),
        ("/api/products/{key}/teardowns", ["POST"]),
        ("/api/products/{key}/versions", ["GET"]),
        ("/api/products/{key}/versions", ["POST"]),
        ("/api/products/{key}/versions/{version}", ["GET"]),
        ("/api/products/{key}/versions/{version}/export/{kind}", ["GET"]),
        ("/api/products/{key}/versions/{version}/file", ["GET"]),
        ("/api/products/{key}/versions/{version}/minutes", ["GET"]),
        ("/api/products/{key}/versions/{version}/release", ["POST"]),
        ("/api/released", ["GET"]),
        ("/api/samples", ["POST"]),
        ("/api/session", ["DELETE"]),
        ("/api/session", ["GET"]),
        ("/api/session", ["POST"]),
        ("/api/settings", ["GET"]),
        ("/api/settings/ai-draft", ["PUT"]),
        ("/api/settings/ai-notice", ["POST"]),
        ("/api/settings/engineer-role", ["PUT"]),
        ("/api/starter-steps/basic", ["POST"]),
        ("/api/studies/{study_id}", ["DELETE"]),
        ("/api/studies/{study_id}", ["GET"]),
        ("/api/studies/{study_id}", ["PUT"]),
        ("/api/studies/{study_id}/approve", ["POST"]),
        ("/api/studies/{study_id}/stills/{cycle}", ["GET"]),
        ("/api/studies/{study_id}/stills/{cycle}", ["PUT"]),
        ("/api/studies/{study_id}/video", ["GET"]),
        ("/api/studies/{study_id}/video", ["PUT"]),
        ("/api/team", ["PUT"]),
        ("/api/teardowns", ["GET"]),
        ("/api/teardowns/{teardown_id}", ["DELETE"]),
        ("/api/teardowns/{teardown_id}", ["GET"]),
        ("/api/teardowns/{teardown_id}/save", ["POST"]),
        ("/api/teardowns/{teardown_id}/seams", ["POST"]),
        ("/api/teardowns/{teardown_id}/seams/last", ["DELETE"]),
        ("/api/teardowns/{teardown_id}/seams/{n}", ["PUT"]),
        ("/api/teardowns/{teardown_id}/stills/{n}", ["GET"]),
        ("/api/teardowns/{teardown_id}/stills/{n}", ["PUT"]),
        ("/api/teardowns/{teardown_id}/video", ["GET"]),
        ("/api/teardowns/{teardown_id}/video", ["PUT"]),
    ]


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_fastapi_documentation_routes_are_off(server: tuple[str, int], path: str) -> None:
    status, _, _ = request(server, path)
    assert status == 404


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/../../secret.txt"])
def test_a_file_outside_the_frontend_is_not_served(server: tuple[str, int], path: str) -> None:
    status, _, body = request(server, path)
    assert status == 404
    assert "outside the frontend" not in body


def test_a_missing_frontend_stops_the_server_at_startup(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="does not exist"):
        create_app(tmp_path / "not-built", db_path=tmp_path / "unused.db")


def test_the_default_frontend_is_the_folder_vite_builds_into() -> None:
    backend = Path(__file__).resolve().parents[1]
    assert FRONTEND_DIST == backend.parent / "frontend" / "dist"
