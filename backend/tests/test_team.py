"""Team mode and roles, through the real wiring: HTTP to the API, the API to SQLite (SPEC AC7, D2).

The role matrix calls every route as no one, as each of the four roles in team mode, and as the one user of solo mode,
and asserts the one status each gets. A request that a role may make is one its route itself answers without changing
anything the next call reads (an unknown id, a refused body), so the matrix is the same in any order; a role that may
not make it is refused by the permission table first (app/access.py): 401 before anyone signs in, 403 after.
"""

import http.client
import json
import logging
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.staticfiles import StaticFiles

from app import access
from app import accounts as accounts_module
from app.accounts import (ADDRESS_FREE_TRIES, COOKIE, FORGET_SECONDS, FREE_TRIES, Accounts, check_password,
                          hash_password)
from app.main import check_routes, create_app, routes, unchecked
from app.storage import Storage
from tests.conftest import running
from tests.test_front_door import content

PASSWORDS = {"admin": "admin-pass-phrase-1", "poweruser": "poweruser-pass-phrase-1",
             "creator": "creator-pass-phrase-1", "reader": "reader-pass-phrase-1"}


class Answer:
    def __init__(self, status: int, text: str, headers: http.client.HTTPMessage):
        self.status = status
        self.text = text
        self.headers = headers

    @property
    def json(self) -> Any:
        return json.loads(self.text) if self.text else None

    @property
    def token(self) -> str | None:
        """The session token the answer's cookie sets, if any."""
        for header in self.headers.get_all("set-cookie") or []:
            name, _, rest = header.partition("=")
            if name == COOKIE:
                return rest.split(";")[0].strip('"') or None
        return None


def send(server: tuple[str, int], method: str, path: str, body: Any = None, token: str | None = None,
         headers: dict[str, str] | None = None) -> Answer:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        sent = dict(headers or {})
        payload: bytes | None = None
        if isinstance(body, bytes):
            payload = body
            sent.setdefault("content-type", "application/json")
        elif body is not None:
            payload = json.dumps(body).encode()
            sent["content-type"] = "application/json"
        if token is not None:
            sent["cookie"] = f"{COOKIE}={token}"
        connection.request(method, path, body=payload, headers=sent)
        response = connection.getresponse()
        return Answer(response.status, response.read().decode(errors="replace"), response.headers)
    finally:
        connection.close()


def sign_in(server: tuple[str, int], name: str, password: str) -> str:
    answer = send(server, "POST", "/api/session", {"name": name, "password": password})
    assert answer.status == 200, answer.text
    assert answer.token is not None
    return answer.token


def prepare(server: tuple[str, int]) -> None:
    """What the matrix leans on, set as the solo Admin: the samples loaded (a second load answers 200) and the AI
    draft switched on (an AI draft then answers 409 for its notice, not a refusal)."""
    assert send(server, "POST", "/api/samples").status == 201
    assert send(server, "PUT", "/api/settings/ai-draft", {"on": True}).status == 200


@pytest.fixture(scope="module")
def team(site: Path) -> Iterator[tuple[tuple[str, int], dict[str, str]]]:
    """A team-mode install with one account of each role, each signed in: the server and each role's token."""
    with running(create_app(site, db_path=site.parent / "team.db", demo=False)) as server:
        prepare(server)
        on = send(server, "PUT", "/api/team", {"on": True, "name": "admin", "password": PASSWORDS["admin"]})
        assert on.status == 200, on.text
        tokens = {"admin": on.token}
        for role in ("poweruser", "creator", "reader"):
            made = send(server, "POST", "/api/accounts", {"name": role, "role": role, "password": PASSWORDS[role]},
                        token=tokens["admin"])
            assert made.status == 201, made.text
            tokens[role] = sign_in(server, role, PASSWORDS[role])
        yield server, tokens  # type: ignore[misc]


@pytest.fixture(scope="module")
def solo(site: Path) -> Iterator[tuple[str, int]]:
    with running(create_app(site, db_path=site.parent / "solo.db", demo=False)) as server:
        prepare(server)
        yield server


# Each route once: a request its route answers without changing what the next call reads, and the status it gives a
# session that may make it. POST /api/session and DELETE /api/session are public and answered for everyone; their
# own tests are below.
MATRIX: list[tuple[str, str, Any, int]] = [
    ("GET", "/api/health", None, 200),
    ("GET", "/api/session", None, 200),
    ("GET", "/api/products", None, 200),
    ("GET", "/api/released", None, 200),
    ("GET", "/api/products/nope/versions", None, 404),
    ("GET", "/api/products/nope/versions/1", None, 404),
    ("GET", "/api/products/nope/versions/1/file", None, 404),
    ("GET", "/api/products/nope/versions/1/export/csv", None, 404),
    ("GET", "/api/products/nope/versions/1/minutes", None, 404),
    ("GET", "/api/libraries", None, 200),
    ("GET", "/api/lists", None, 200),
    ("GET", "/api/lists/phases_sewing/versions", None, 200),
    ("GET", "/api/lists/phases_sewing/versions/1", None, 200),
    ("GET", "/api/features", None, 200),
    ("GET", "/api/settings", None, 200),
    ("GET", "/api/products/nope/studies", None, 200),
    ("GET", "/api/studies/999", None, 404),
    ("GET", "/api/studies/999/video", None, 404),
    ("GET", "/api/studies/999/stills/1", None, 404),
    ("GET", "/api/products/nope/teardowns", None, 200),
    ("GET", "/api/teardowns", None, 200),
    ("GET", "/api/teardowns/999", None, 404),
    ("GET", "/api/teardowns/999/video", None, 404),
    ("GET", "/api/teardowns/999/stills/1", None, 404),
    ("GET", "/api/products/nope/anatomies", None, 200),
    ("GET", "/api/anatomies", None, 200),
    ("GET", "/api/anatomies/999", None, 404),
    ("GET", "/api/anatomies/999/pictures/1", None, 404),
    ("POST", "/api/products/nope/versions", {"content": {}}, 422),
    ("POST", "/api/handoff", b"{}", 422),
    ("POST", "/api/products/nope/imports", {"content": {}}, 422),
    ("POST", "/api/codes/evaluate", {}, 422),
    ("POST", "/api/starter-steps/basic", {}, 422),
    ("POST", "/api/products/nope/studies", {"version": "x"}, 422),
    ("PUT", "/api/studies/999/video", b"", 404),
    ("PUT", "/api/studies/999", {}, 404),
    ("PUT", "/api/studies/999/stills/1", b"", 404),
    ("DELETE", "/api/studies/999", None, 404),
    ("POST", "/api/studies/999/approve", {}, 404),
    ("POST", "/api/products/nope/teardowns", {"version": "x"}, 422),
    ("PUT", "/api/teardowns/999/video", b"", 404),
    ("POST", "/api/teardowns/999/seams", {}, 404),
    ("DELETE", "/api/teardowns/999/seams/last", None, 404),
    ("PUT", "/api/teardowns/999/seams/1", {}, 404),
    ("PUT", "/api/teardowns/999/stills/1", b"", 404),
    ("DELETE", "/api/teardowns/999", None, 404),
    ("POST", "/api/teardowns/999/save", {}, 404),
    ("POST", "/api/products/nope/anatomies", {"version": "x"}, 422),
    ("POST", "/api/anatomies/999/pictures", b"", 404),
    ("DELETE", "/api/anatomies/999/pictures/1", None, 404),
    ("PUT", "/api/anatomies/999/parts", [], 404),
    ("POST", "/api/anatomies/999/ai-draft", None, 409),
    ("DELETE", "/api/anatomies/999", None, 404),
    ("POST", "/api/anatomies/999/save", {}, 404),
    ("POST", "/api/products/nope/versions/1/release", None, 404),
    ("POST", "/api/samples", None, 200),
    ("POST", "/api/libraries", b"{}", 422),
    ("POST", "/api/lists/phases_sewing/versions", {"based_on_version": "x"}, 422),
    ("PUT", "/api/settings/ai-draft", {"on": "x"}, 422),
    ("POST", "/api/settings/ai-notice", {}, 422),
    ("GET", "/api/accounts", None, 200),
    ("POST", "/api/accounts", {}, 422),
    ("PUT", "/api/accounts/999", {"role": "reader"}, 404),
    ("PUT", "/api/accounts/999/password", {"password": "long-enough-pass-1"}, 404),
    ("PUT", "/api/team", {"on": "x"}, 422),
    ("PUT", "/api/settings/engineer-role", {"on": "x"}, 422),
]
SESSIONS = [None, "reader", "creator", "poweruser", "admin"]


def test_the_matrix_calls_every_route_but_signing_in_and_out() -> None:
    called = [template_of(method, path) for method, path, _, _ in MATRIX]
    assert len(called) == len(set(called))
    assert set(called) | {("POST", "/api/session"), ("DELETE", "/api/session")} == set(access.PERMISSIONS)


def template_of(method: str, path: str) -> tuple[str, str]:
    """The table's entry a concrete path falls under."""
    for entry_method, template in access.PERMISSIONS:
        parts, wanted = template.split("/"), path.split("/")
        if entry_method == method and len(parts) == len(wanted) and all(
                p.startswith("{") or p == w for p, w in zip(parts, wanted, strict=True)):
            return entry_method, template
    raise AssertionError(f"{method} {path} falls under no entry")


def expected(role: str | None, method: str, path: str, allowed: int) -> int:
    least = access.least_role(*template_of(method, path))
    if least == access.PUBLIC:
        return allowed
    if role is None:
        return 401
    return allowed if access.RANK[role] >= access.RANK[least] else 403


@pytest.mark.parametrize("role", SESSIONS, ids=lambda role: role or "signed-out")
@pytest.mark.parametrize("method, path, body, allowed", MATRIX, ids=[f"{m} {p}" for m, p, _, _ in MATRIX])
def test_role_matrix_in_team_mode(team: tuple[tuple[str, int], dict[str, str]], role: str | None, method: str,
                                  path: str, body: Any, allowed: int) -> None:
    server, tokens = team
    answer = send(server, method, path, body, token=None if role is None else tokens[role])
    assert answer.status == expected(role, method, path, allowed), answer.text


@pytest.mark.parametrize("method, path, body, allowed", MATRIX, ids=[f"{m} {p}" for m, p, _, _ in MATRIX])
def test_role_matrix_in_solo_mode(solo: tuple[str, int], method: str, path: str, body: Any, allowed: int) -> None:
    assert send(solo, method, path, body).status == allowed


def test_a_refusal_names_the_roles_that_may(team: tuple[tuple[str, int], dict[str, str]]) -> None:
    server, tokens = team
    answer = send(server, "POST", "/api/products/nope/versions/1/release", token=tokens["creator"])
    assert answer.status == 403
    assert answer.json["detail"] == "only a PowerUser or an Admin may do this; this session is a Creator"
    assert send(server, "GET", "/api/products").json["detail"] == "sign in first: this install is in team mode"


def test_signing_in_and_out_answer_everyone(team: tuple[tuple[str, int], dict[str, str]]) -> None:
    server, _ = team
    for role in SESSIONS:
        name = f"nobody-{role}"
        assert send(server, "POST", "/api/session", {"name": name, "password": "wrong-pass-phrase-1"}).status == 401
    fresh = sign_in(server, "reader", PASSWORDS["reader"])
    assert send(server, "DELETE", "/api/session", token=fresh).status == 200
    assert send(server, "DELETE", "/api/session").status == 200


def test_each_session_says_what_its_role_may_do(team: tuple[tuple[str, int], dict[str, str]]) -> None:
    server, tokens = team
    seen = {role: send(server, "GET", "/api/session", token=tokens[role]).json for role in tokens}
    assert {role: (answer["mode"], answer["role"], answer["name"]) for role, answer in seen.items()} == {
        role: ("team", role, role) for role in tokens}
    assert {role: [action for action, may in answer["may"].items() if may] for role, answer in seen.items()} == {
        "reader": [],
        "creator": ["edit", "approve_study", "save_teardown", "save_anatomy"],
        "poweruser": ["edit", "release", "load_samples", "approve_study", "save_teardown", "save_anatomy",
                      "change_settings"],
        "admin": list(access.ACTIONS),
    }
    assert send(server, "GET", "/api/session").json == {"mode": "team", "signed_in": False, "role": None,
                                                        "name": None, "engineer_role": False, "demo": False,
                                                        "may": {action: False for action in access.ACTIONS}}


def test_every_route_has_one_entry_in_the_permission_table(site: Path, tmp_path: Path) -> None:
    app = create_app(site, db_path=tmp_path / "table.db")
    assert access.missing(routes(app)) == []


def test_a_route_without_an_entry_stops_the_app_at_its_start(site: Path, tmp_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(access.PERMISSIONS, ("GET", "/api/products"))
    with pytest.raises(RuntimeError, match=r"GET /api/products: no entry in the permission table"):
        create_app(site, db_path=tmp_path / "gap.db")


def test_a_route_the_table_cant_check_stops_the_app(site: Path, tmp_path: Path) -> None:
    # The guard runs only before an API route: a websocket route, another mount or a plain route would run unchecked.
    assert unchecked(create_app(site, db_path=tmp_path / "checked.db")) == []

    async def talk(websocket: Any) -> None:
        await websocket.close()

    def plain(_request: Any) -> None:
        return None

    for add, named in ((lambda app: app.add_api_websocket_route("/api/talk", talk), "APIWebSocketRoute /api/talk"),
                       (lambda app: app.mount("/files", StaticFiles(directory=site), name="files"), "Mount /files"),
                       (lambda app: app.add_route("/api/plain", plain), "Route /api/plain")):
        app = create_app(site, db_path=tmp_path / "unchecked.db")
        add(app)
        with pytest.raises(RuntimeError, match=f"{named}: not an API route, so the permission table can't check it"):
            check_routes(app)
    # Only the static mount named "frontend" at the root passes.
    app = create_app(site, db_path=tmp_path / "renamed.db")
    next(route for route in app.routes if getattr(route, "name", None) == "frontend").name = "other"
    with pytest.raises(RuntimeError, match="Mount /: not an API route"):
        check_routes(app)


def test_a_creator_saves_only_drafts(team: tuple[tuple[str, int], dict[str, str]]) -> None:
    server, tokens = team
    saved = send(server, "POST", "/api/products/team-draft/versions",
                 {"based_on_version": None, "content": content("team-draft", "released", [("S10", 0.2, "per_piece")])},
                 token=tokens["creator"])
    assert saved.status == 201
    assert saved.json["sequence"]["status"] == "draft"
    stored = send(server, "GET", "/api/products/team-draft/versions/1", token=tokens["reader"])
    assert stored.json["sequence"]["status"] == "draft"
    assert send(server, "POST", "/api/products/team-draft/versions/1/release", token=tokens["creator"]).status == 403
    assert send(server, "POST", "/api/products/team-draft/versions/1/release", token=tokens["poweruser"]).status == 200


def test_the_engineer_position_is_off_by_default_and_the_admins_to_switch(
        team: tuple[tuple[str, int], dict[str, str]]) -> None:
    server, tokens = team
    assert send(server, "GET", "/api/session", token=tokens["reader"]).json["engineer_role"] is False
    assert send(server, "PUT", "/api/settings/engineer-role", {"on": True}, token=tokens["poweruser"]).status == 403
    on = send(server, "PUT", "/api/settings/engineer-role", {"on": True}, token=tokens["admin"])
    assert (on.status, on.json) == (200, {"engineer_role": True})
    seen = send(server, "GET", "/api/session", token=tokens["creator"]).json
    assert seen["engineer_role"] is True
    # It changes no permission: the creator may do what it did before.
    assert seen["may"]["approve_study"] is True and seen["may"]["release"] is False
    assert send(server, "PUT", "/api/settings/engineer-role", {"on": False}, token=tokens["admin"]).status == 200


# Turning team mode on and off, signing in, the slowdown, expiry, signing out and the Admin's accounts, each on an
# install of its own.

@pytest.fixture
def fresh(site: Path, tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[tuple[str, int]]:
    options = getattr(request, "param", {})
    with running(create_app(site, db_path=tmp_path / "fresh.db", demo=False, **options)) as server:
        yield server


def turn_on(server: tuple[str, int], name: str = "boss", password: str = "boss-pass-phrase-1") -> str:
    answer = send(server, "PUT", "/api/team", {"on": True, "name": name, "password": password})
    assert answer.status == 200, answer.text
    assert answer.token is not None
    return answer.token


def test_turning_team_mode_on_signs_the_admin_in_with_a_strict_http_only_cookie(fresh: tuple[str, int]) -> None:
    answer = send(fresh, "PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-pass-phrase-1"})
    assert answer.status == 200
    assert answer.json["mode"] == "team" and answer.json["role"] == "admin" and answer.json["name"] == "boss"
    cookie = answer.headers.get_all("set-cookie")[0]
    attributes = {part.strip().split("=")[0].lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "samesite", "max-age", "path"} <= attributes
    assert "samesite=strict" in cookie.lower()
    assert "secure" not in attributes
    assert send(fresh, "GET", "/api/products").status == 401
    assert send(fresh, "GET", "/api/products", token=answer.token).status == 200
    assert send(fresh, "PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-pass-phrase-1"},
                token=answer.token).status == 409


def test_the_cookie_is_secure_when_the_app_is_served_over_https(fresh: tuple[str, int]) -> None:
    # Uvicorn takes the scheme from X-Forwarded-Proto when the request comes from 127.0.0.1, its default trusted proxy.
    answer = send(fresh, "PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-pass-phrase-1"},
                  headers={"x-forwarded-proto": "https"})
    assert answer.status == 200
    assert "secure" in {part.strip().lower() for part in answer.headers.get_all("set-cookie")[0].split(";")}


def test_team_mode_does_not_start_with_a_password_too_short(fresh: tuple[str, int]) -> None:
    answer = send(fresh, "PUT", "/api/team", {"on": True, "name": "boss", "password": "short"})
    assert (answer.status, answer.json) == (422, {"detail": "password: at least 15 characters"})
    assert send(fresh, "GET", "/api/session").json["mode"] == "solo"


def test_the_demo_stays_in_solo_mode(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "demo.db", demo=True)) as server:
        answer = send(server, "PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-pass-phrase-1"})
        assert (answer.status, answer.json) == (403, {"detail": "the public demo stays in solo mode"})
        assert send(server, "GET", "/api/session").json["mode"] == "solo"


def test_a_wrong_password_and_an_unknown_name_get_the_same_answer(fresh: tuple[str, int]) -> None:
    turn_on(fresh)
    wrong = send(fresh, "POST", "/api/session", {"name": "boss", "password": "not-the-one"})
    unknown = send(fresh, "POST", "/api/session", {"name": "nobody", "password": "not-the-one"})
    assert (wrong.status, wrong.json) == (401, {"detail": "the account name or the password is wrong"})
    assert (unknown.status, unknown.json) == (401, {"detail": "the account name or the password is wrong"})
    assert wrong.token is None and unknown.token is None
    assert send(fresh, "POST", "/api/session", {"name": "BOSS", "password": "boss-pass-phrase-1"}).status == 200


def test_solo_mode_has_no_sign_in(fresh: tuple[str, int]) -> None:
    answer = send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"})
    assert (answer.status, answer.json) == (409, {"detail": "this install is in solo mode: it has no sign-in"})


@pytest.mark.parametrize("fresh", [{"first_wait_seconds": 0.5}], indirect=True)
def test_wrong_passwords_slow_further_tries_down(fresh: tuple[str, int]) -> None:
    turn_on(fresh)
    for _ in range(FREE_TRIES):
        assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "not-the-one"}).status == 401
    held = send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"})
    assert held.status == 429
    assert held.headers["retry-after"] == "1"
    assert held.token is None
    # Another name is not held.
    assert send(fresh, "POST", "/api/session", {"name": "other", "password": "not-the-one"}).status == 401
    time.sleep(0.6)
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "not-the-one"}).status == 401
    # The wait doubles with each further wrong one: 1 s now.
    time.sleep(0.6)
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}).status == 429
    time.sleep(0.5)
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}).status == 200
    # The right password starts the count over.
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "not-the-one"}).status == 401
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}).status == 200


def from_address(address: str) -> dict[str, str]:
    """A request as if from another client: uvicorn takes the client from X-Forwarded-For when the request comes from
    127.0.0.1, its default trusted proxy, as a reverse proxy in front of a team install sends it."""
    return {"x-forwarded-for": address}


@pytest.mark.parametrize("fresh", [{"first_wait_seconds": 60}], indirect=True)
def test_an_outsiders_wrong_tries_do_not_keep_the_admin_out(fresh: tuple[str, int]) -> None:
    turn_on(fresh)
    outsider = from_address("203.0.113.7")
    for _ in range(FREE_TRIES + 2):
        send(fresh, "POST", "/api/session", {"name": "boss", "password": "not-the-one"}, headers=outsider)
    # The guesser's address is held for that name, even with the right password ...
    held = send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}, headers=outsider)
    assert (held.status, held.token) == (429, None)
    assert held.json == {"detail": "too many wrong passwords from this address: try again in 60 s"}
    # ... and the Admin's own address, with no recent wrong tries, is not.
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}).status == 200
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"},
                headers=from_address("198.51.100.4")).status == 200


@pytest.mark.parametrize("fresh", [{"first_wait_seconds": 60}], indirect=True)
def test_a_guessers_address_is_slowed_across_names(fresh: tuple[str, int]) -> None:
    turn_on(fresh)
    guesser = from_address("203.0.113.9")
    for n in range(ADDRESS_FREE_TRIES):
        answer = send(fresh, "POST", "/api/session", {"name": f"name-{n}", "password": "not-the-one"}, headers=guesser)
        assert answer.status == 401, n
    for name, password in (("name-new", "not-the-one"), ("boss", "boss-pass-phrase-1")):
        held = send(fresh, "POST", "/api/session", {"name": name, "password": password}, headers=guesser)
        assert (held.status, held.headers["retry-after"]) == (429, "60")
    assert send(fresh, "POST", "/api/session", {"name": "name-new", "password": "not-the-one"},
                headers=from_address("203.0.113.10")).status == 401
    assert send(fresh, "POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}).status == 200


def clocked_accounts(tmp_path: Path, clock: Any) -> Accounts:
    """Accounts on a database of their own, with team mode on and the clock the test gives."""
    storage = Storage(tmp_path / "clock.db")
    kept = Accounts(storage.path, clock=clock)
    kept.turn_on("boss", "boss-pass-phrase-1")
    return kept


def test_wrong_tries_are_forgotten_after_an_hour(tmp_path: Path) -> None:
    now = [1_000_000.0]
    kept = clocked_accounts(tmp_path, lambda: now[0])
    for _ in range(FREE_TRIES):
        with pytest.raises(accounts_module.Refused, match="wrong"):
            kept.sign_in("boss", "not-the-one", "203.0.113.7")
    with pytest.raises(accounts_module.Refused, match="too many"):
        kept.sign_in("boss", "boss-pass-phrase-1", "203.0.113.7")
    now[0] += FORGET_SECONDS
    assert kept.sign_in("boss", "boss-pass-phrase-1", "203.0.113.7")


def test_the_stand_in_hash_is_made_with_the_accounts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # An unknown name is checked against a hash made at the start, so its first try takes no longer than the next.
    made: list[str] = []
    real = accounts_module.hash_password

    def counted(password: str) -> str:
        made.append(password)
        return real(password)

    monkeypatch.setattr(accounts_module, "hash_password", counted)
    kept = clocked_accounts(tmp_path, time.time)
    assert len(made) == 2 and kept.stand_in.startswith("scrypt$")
    for _ in range(2):
        with pytest.raises(accounts_module.Refused, match="wrong"):
            kept.sign_in("nobody", "not-the-one", "203.0.113.7")
    assert len(made) == 2


@pytest.mark.parametrize("fresh", [{"session_seconds": 1}], indirect=True)
def test_a_session_expires(fresh: tuple[str, int]) -> None:
    token = turn_on(fresh)
    assert send(fresh, "GET", "/api/products", token=token).status == 200
    time.sleep(1.2)
    assert send(fresh, "GET", "/api/products", token=token).status == 401
    assert send(fresh, "GET", "/api/session", token=token).json["signed_in"] is False


def test_signing_out_ends_the_session_and_clears_the_cookie(fresh: tuple[str, int]) -> None:
    token = turn_on(fresh)
    answer = send(fresh, "DELETE", "/api/session", token=token)
    assert answer.status == 200
    assert answer.json["signed_in"] is False
    cookie = answer.headers.get_all("set-cookie")[0]
    assert cookie.startswith(f'{COOKIE}=""') and "max-age=0" in cookie.lower()
    assert send(fresh, "GET", "/api/products", token=token).status == 401


def make(server: tuple[str, int], admin: str, name: str, role: str) -> int:
    answer = send(server, "POST", "/api/accounts", {"name": name, "role": role, "password": f"{name}-pass-phrase-1"},
                  token=admin)
    assert answer.status == 201, answer.text
    assert set(answer.json) == {"id", "name", "role", "disabled", "created_at", "changed_at"}
    return int(answer.json["id"])


def test_a_disabled_account_is_signed_out_kept_and_refused(fresh: tuple[str, int], tmp_path: Path) -> None:
    admin = turn_on(fresh)
    worker = make(fresh, admin, "worker", "creator")
    token = sign_in(fresh, "worker", "worker-pass-phrase-1")
    off = send(fresh, "PUT", f"/api/accounts/{worker}", {"disabled": True}, token=admin)
    assert (off.status, off.json["disabled"]) == (200, True)
    assert send(fresh, "GET", "/api/products", token=token).status == 401
    # Its right password gets the wrong one's answer, so a try tells a guesser nothing.
    refused = send(fresh, "POST", "/api/session", {"name": "worker", "password": "worker-pass-phrase-1"})
    wrong = send(fresh, "POST", "/api/session", {"name": "worker", "password": "not-the-one"})
    assert (refused.status, refused.token) == (401, None)
    assert refused.json == {"detail": "the account name or the password is wrong"}
    assert (wrong.status, wrong.json) == (refused.status, refused.json)
    listed = send(fresh, "GET", "/api/accounts", token=admin).json
    assert [(row["name"], row["role"], row["disabled"]) for row in listed] == [("boss", "admin", False),
                                                                               ("worker", "creator", True)]
    with sqlite3.connect(tmp_path / "fresh.db") as db, pytest.raises(sqlite3.IntegrityError, match="never removed"):
        db.execute("DELETE FROM account WHERE id = ?", (worker,))
    assert send(fresh, "PUT", f"/api/accounts/{worker}", {"disabled": False}, token=admin).status == 200
    assert send(fresh, "POST", "/api/session", {"name": "worker", "password": "worker-pass-phrase-1"}).status == 200


def test_a_password_reset_ends_the_accounts_sessions(fresh: tuple[str, int]) -> None:
    admin = turn_on(fresh)
    worker = make(fresh, admin, "worker", "reader")
    token = sign_in(fresh, "worker", "worker-pass-phrase-1")
    reset = send(fresh, "PUT", f"/api/accounts/{worker}/password", {"password": "new-pass-phrase-22"}, token=admin)
    assert reset.status == 200
    assert send(fresh, "GET", "/api/products", token=token).status == 401
    assert send(fresh, "POST", "/api/session", {"name": "worker", "password": "worker-pass-phrase-1"}).status == 401
    assert send(fresh, "POST", "/api/session", {"name": "worker", "password": "new-pass-phrase-22"}).status == 200
    short = send(fresh, "PUT", f"/api/accounts/{worker}/password", {"password": "short"}, token=admin)
    assert (short.status, short.json) == (422, {"detail": "password: at least 15 characters"})


def test_a_role_change_takes_effect_on_the_next_call(fresh: tuple[str, int]) -> None:
    admin = turn_on(fresh)
    worker = make(fresh, admin, "worker", "reader")
    token = sign_in(fresh, "worker", "worker-pass-phrase-1")
    assert send(fresh, "POST", "/api/products/nope/versions", {"content": {}}, token=token).status == 403
    assert send(fresh, "PUT", f"/api/accounts/{worker}", {"role": "creator"}, token=admin).status == 200
    assert send(fresh, "POST", "/api/products/nope/versions", {"content": {}}, token=token).status == 422


def test_the_last_admin_keeps_the_role(fresh: tuple[str, int]) -> None:
    admin = turn_on(fresh)
    boss = send(fresh, "GET", "/api/accounts", token=admin).json[0]["id"]
    for change in ({"role": "poweruser"}, {"disabled": True}):
        answer = send(fresh, "PUT", f"/api/accounts/{boss}", change, token=admin)
        assert (answer.status, answer.json) == (409, {"detail": "boss is the last enabled Admin: make another Admin "
                                                                "first"})
    second = make(fresh, admin, "second", "admin")
    assert send(fresh, "PUT", f"/api/accounts/{boss}", {"role": "poweruser"}, token=admin).status == 200
    assert send(fresh, "PUT", f"/api/accounts/{second}", {"disabled": True},
                token=sign_in(fresh, "second", "second-pass-phrase-1")).status == 409


def test_a_name_is_taken_once_whatever_its_case(fresh: tuple[str, int]) -> None:
    admin = turn_on(fresh)
    make(fresh, admin, "worker", "reader")
    answer = send(fresh, "POST", "/api/accounts", {"name": "WORKER", "role": "reader", "password": "x-pass-phrase-123"},
                  token=admin)
    assert (answer.status, answer.json) == (409, {"detail": "an account named WORKER is already kept"})
    bad = send(fresh, "POST", "/api/accounts", {"name": "w", "role": "manager", "password": "x-pass-phrase-123"},
               token=admin)
    assert (bad.status, bad.json) == (422, {"detail": "role: one of Reader, Creator, PowerUser, Admin"})


def test_turning_team_mode_off_and_on_again_never_locks_the_admin_out(fresh: tuple[str, int], tmp_path: Path) -> None:
    admin = turn_on(fresh)
    make(fresh, admin, "worker", "reader")
    worker = sign_in(fresh, "worker", "worker-pass-phrase-1")
    assert send(fresh, "PUT", "/api/team", {"on": False}, token=worker).status == 403
    off = send(fresh, "PUT", "/api/team", {"on": False}, token=admin)
    assert (off.status, off.json["mode"], off.json["role"]) == (200, "solo", "admin")
    assert send(fresh, "GET", "/api/products").status == 200
    with sqlite3.connect(tmp_path / "fresh.db") as db:
        assert db.execute("SELECT COUNT(*) FROM sign_in").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM account").fetchone() == (2,)
    # On again: a kept Admin's name needs its own password, and a kept account that is not an Admin is refused.
    wrong = send(fresh, "PUT", "/api/team", {"on": True, "name": "boss", "password": "not-the-one"})
    assert (wrong.status, wrong.json) == (401, {"detail": "boss is kept as an Admin account: type its password"})
    reader = send(fresh, "PUT", "/api/team", {"on": True, "name": "worker", "password": "worker-pass-phrase-1"})
    assert reader.status == 409
    assert send(fresh, "GET", "/api/session").json["mode"] == "solo"
    token = turn_on(fresh, "boss", "boss-pass-phrase-1")
    assert send(fresh, "GET", "/api/accounts", token=token).status == 200
    assert send(fresh, "PUT", "/api/team", {"on": False}).status == 401


def test_password_bodies_are_never_echoed(fresh: tuple[str, int]) -> None:
    admin = turn_on(fresh)
    for body in (b'["secret-in-a-list-1"]', b'{"name": "w", "role": "reader", "password": ["secret-in-a-list-1"]}',
                 b'not json secret-in-a-list-1'):
        answer = send(fresh, "POST", "/api/accounts", body, token=admin)
        assert answer.status == 422
        assert "secret-in-a-list-1" not in answer.text


def test_an_account_route_takes_only_json(fresh: tuple[str, int]) -> None:
    # A form on another site sends text/plain without asking first; it can't sign anyone in here.
    turn_on(fresh)
    answer = send(fresh, "POST", "/api/session", b'{"name": "boss", "password": "boss-pass-phrase-1"}',
                  headers={"content-type": "text/plain"})
    assert (answer.status, answer.json, answer.token) == (415, {"detail": "send the body as application/json"}, None)


def test_no_password_or_token_reaches_a_log_an_answer_or_the_database(site: Path, tmp_path: Path) -> None:
    captured: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(self.format(record))

    keep = Keep(level=logging.DEBUG)
    loggers = [logging.getLogger(name) for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi")]
    levels = [logger.level for logger in loggers]
    with running(create_app(site, db_path=tmp_path / "logs.db", demo=False)) as server:
        for logger in loggers:
            logger.addHandler(keep)
            logger.setLevel(logging.DEBUG)
        try:
            answers = []
            on = send(server, "PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-secret-phrase-1"})
            answers.append(on)
            answers.append(send(server, "POST", "/api/accounts",
                                {"name": "worker", "role": "reader", "password": "worker-secret-phrase-1"},
                                token=on.token))
            answers.append(send(server, "POST", "/api/session", {"name": "worker", "password": "worker-wrong-1"}))
            signed = send(server, "POST", "/api/session", {"name": "worker", "password": "worker-secret-phrase-1"})
            answers.append(signed)
            answers.append(send(server, "PUT", "/api/accounts/2/password", {"password": "worker-secret-phrase-2"},
                                token=on.token))
            answers.append(send(server, "GET", "/api/session", token=on.token))
            answers.append(send(server, "GET", "/api/accounts", token=on.token))
            answers.append(send(server, "DELETE", "/api/session", token=signed.token))
        finally:
            for logger, level in zip(loggers, levels, strict=True):
                logger.removeHandler(keep)
                logger.setLevel(level)
    secrets = ["boss-secret-phrase-1", "worker-secret-phrase-1", "worker-wrong-1", "worker-secret-phrase-2", on.token,
               signed.token]
    assert all(secret for secret in secrets)
    logged = "\n".join(captured)
    for secret in secrets:
        assert secret not in logged
        for answer in answers:
            assert secret not in answer.text
    database = (tmp_path / "logs.db").read_bytes()
    for secret in secrets:
        assert secret.encode() not in database  # type: ignore[union-attr]


def test_a_password_is_kept_as_a_salted_scrypt_hash_that_names_its_parameters() -> None:
    first, second = hash_password("same-pass-phrase-1"), hash_password("same-pass-phrase-1")
    assert first != second
    kind, n, r, p, salt, key = first.split("$")
    assert (kind, n, r, p, len(bytes.fromhex(salt)), len(bytes.fromhex(key))) == ("scrypt", "16384", "8", "1", 16, 32)
    assert check_password("same-pass-phrase-1", first) is True
    assert check_password("same-pass-2", first) is False
    assert check_password("same-pass-phrase-1", "not a hash") is False
