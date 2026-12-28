"""Which requests reach the app at all (app/gate.py), through the real wiring: a real server on 127.0.0.1, HTTP with the
headers a browser, a page on another site, a remote client, the Vite dev proxy or a reverse proxy would send.

A remote client is sent with X-Forwarded-For: uvicorn takes the client from it when the request comes from 127.0.0.1,
its default trusted proxy, as a reverse proxy in front of a team install sends it.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.gate import local_host, loopback, same_origin
from app.main import create_app
from tests.conftest import running
from tests.test_team import send, turn_on

SOLO_ONLY_HERE = {"detail": "this install is in solo mode: it answers only on its own machine; an Admin turns team "
                            "mode on to share it"}
SOLO_LOCALHOST = {"detail": "this install is in solo mode: open it at localhost, 127.0.0.1 or [::1] on its own port"}
CROSS_SITE = {"detail": "a change sent from another site is refused"}
OTHER_ORIGIN = {"detail": "a change sent from another origin is refused"}


@pytest.fixture
def solo(site: Path, tmp_path: Path) -> Iterator[tuple[str, int]]:
    with running(create_app(site, db_path=tmp_path / "gate.db", demo=False)) as server:
        yield server


def test_a_page_on_another_site_cant_change_anything(solo: tuple[str, int]) -> None:
    # The probe: a body-less POST that loads the samples as Admin.
    _, port = solo
    for headers, refused in (({"sec-fetch-site": "cross-site"}, CROSS_SITE),
                             ({"origin": "http://evil.example"}, OTHER_ORIGIN),
                             ({"origin": "null"}, OTHER_ORIGIN),
                             ({"origin": f"http://localhost:{port + 1}"}, OTHER_ORIGIN),
                             ({"origin": f"http://127.0.0.1:{port}", "sec-fetch-site": "cross-site"}, CROSS_SITE)):
        for method, path in (("POST", "/api/samples"), ("PUT", "/api/team"), ("DELETE", "/api/studies/1"),
                             ("PATCH", "/api/samples")):
            answer = send(solo, method, path, headers=headers)
            assert (answer.status, answer.json) == (403, refused), (headers, method, path)
    assert send(solo, "GET", "/api/products").json == []
    # A read from another site is not a change: the browser does not let that page read its answer.
    assert send(solo, "GET", "/api/products", headers={"sec-fetch-site": "cross-site"}).status == 200


def test_the_apps_own_page_changes_as_before(solo: tuple[str, int]) -> None:
    _, port = solo
    for host in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}", f"LOCALHOST:{port}"):
        origin = f"http://{host.lower()}"
        answer = send(solo, "PUT", "/api/settings/engineer-role", {"on": False},
                      headers={"host": host, "origin": origin, "sec-fetch-site": "same-origin"})
        assert answer.status == 200, (host, answer.text)
    # A tool with no Origin, as the tests send, is not a browser page on another site.
    assert send(solo, "POST", "/api/samples").status == 201


def test_the_vite_dev_proxy_reaches_the_backend(solo: tuple[str, int]) -> None:
    # What frontend/dev-proxy.js sends for the dev page at localhost:FRONTEND_PORT: the backend's own host, and the
    # backend's own origin in place of the dev page's (frontend/tests/unit/dev-proxy.test.ts checks that half).
    _, port = solo
    answer = send(solo, "PUT", "/api/settings/engineer-role", {"on": False},
                  headers={"host": f"127.0.0.1:{port}", "origin": f"http://127.0.0.1:{port}",
                           "sec-fetch-site": "same-origin"})
    assert answer.status == 200
    # Without the rewrite, the dev page's origin would be refused, as any other origin is.
    answer = send(solo, "PUT", "/api/settings/engineer-role", {"on": False},
                  headers={"host": f"127.0.0.1:{port}", "origin": f"http://localhost:{port + 1}"})
    assert (answer.status, answer.json) == (403, OTHER_ORIGIN)


def test_solo_mode_answers_only_localhost_on_its_own_port(solo: tuple[str, int]) -> None:
    # DNS rebinding: a remote page whose name points at 127.0.0.1 sends its own name as the Host, so it reads nothing.
    _, port = solo
    for host in ("evil.example", f"evil.example:{port}", f"127.0.0.1:{port + 1}", "127.0.0.1", f"192.168.1.5:{port}",
                 f"localhost.evil.example:{port}", "not a host:x"):
        for method, path in (("GET", "/api/products"), ("GET", "/"), ("POST", "/api/samples"),
                             ("PUT", "/api/team")):
            answer = send(solo, method, path, headers={"host": host})
            assert (answer.status, answer.json) == (403, SOLO_LOCALHOST), (host, method, path)


def test_solo_mode_answers_only_its_own_machine(solo: tuple[str, int]) -> None:
    for path in ("/api/products", "/api/session", "/"):
        answer = send(solo, "GET", path, headers={"x-forwarded-for": "203.0.113.5"})
        assert (answer.status, answer.json) == (403, SOLO_ONLY_HERE), path
    assert send(solo, "GET", "/api/products", headers={"x-forwarded-for": "127.0.0.2"}).status == 200


def test_team_mode_answers_other_machines_by_any_name_but_no_other_origins_changes(solo: tuple[str, int]) -> None:
    turn_on(solo)
    remote = {"x-forwarded-for": "203.0.113.5", "host": "team.example", "x-forwarded-proto": "https"}
    assert send(solo, "GET", "/api/session", headers=remote).json["mode"] == "team"
    signed = send(solo, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"},
                  headers={**remote, "origin": "https://team.example", "sec-fetch-site": "same-origin"})
    assert signed.status == 200, signed.text
    for headers, refused in (({"origin": "https://evil.example"}, OTHER_ORIGIN),
                             ({"origin": "https://team.example:8443"}, OTHER_ORIGIN),
                             ({"sec-fetch-site": "cross-site"}, CROSS_SITE)):
        answer = send(solo, "POST", "/api/samples", token=signed.token, headers={**remote, **headers})
        assert (answer.status, answer.json) == (403, refused), headers
    assert send(solo, "POST", "/api/samples", token=signed.token,
                headers={**remote, "origin": "https://team.example"}).status == 201
    # Off again, the install answers only its own machine.
    off = send(solo, "PUT", "/api/team", {"on": False}, token=signed.token,
               headers={**remote, "origin": "https://team.example"})
    assert off.status == 200
    assert (send(solo, "GET", "/api/session", headers=remote).json) == SOLO_ONLY_HERE


def test_what_counts_as_this_machine_and_the_apps_own_origin() -> None:
    assert [loopback(address) for address in ("127.0.0.1", "127.8.9.10", "::1", "::ffff:127.0.0.1")] == [True] * 4
    assert [loopback(address) for address in ("10.0.0.1", "::2", "0.0.0.0", "", None, "testclient")] == [False] * 6
    assert local_host("localhost", "http", 80) and local_host("[::1]:8720", "http", 8720)
    assert not local_host("localhost", "http", 8720) and not local_host("[::1", "http", 80)
    assert not local_host("user@localhost:8720", "http", 8720)
    assert same_origin("http://127.0.0.1:8720", "127.0.0.1:8720")
    assert same_origin("https://team.example", "team.example")
    assert same_origin("https://team.example", "team.example:443")
    assert not same_origin("https://team.example", "team.example:8443")
    assert not same_origin("null", "team.example") and not same_origin("file://", "team.example")
    assert not same_origin("http://team.example", None)
