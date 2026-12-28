"""The public demo's "nothing kept" (SPEC D1; app/demo.py, app/gate.py), through the real wiring: a real server in demo
mode, HTTP with the headers a browser, a hosted demo's proxy or a page on another site would send, and each visitor's
own copy of the database.

Each visitor is a client that keeps the demo's cookie, as a browser does. A new visitor gets a fresh copy with both
samples released; nothing one visitor does reaches another; a copy idle too long, or the one used longest ago past the
cap, is discarded, and its visitor starts again in a fresh copy, told so by the answer's header. A copy only read goes
sooner and first; with every copy holding changes the demo is full; a copy past its limit takes no more changes; and
calls sent at once with the same discarded cookie share one fresh copy.
"""

import http.client
import json
import threading
import time
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import samples
from app.demo import COOKIE, DEMO_COPY, DEMO_FULL, IDLE_SECONDS, MAX_COPY_BYTES, MAX_VISITORS, READ_ONLY_IDLE_SECONDS
from app.main import create_app
from tests.conftest import running
from tests.test_anatomy import BOX, PNG
from tests.test_exports import csv_rows, table, xlsx_rows
from tests.test_front_door import content

PUBLIC = "demo.example.org"
STAYS_SOLO = {"detail": "the public demo stays in solo mode"}
NEVER_AI = {"detail": "the public demo never calls AI"}
UPLOAD_OFF = ("video upload is off on this install (the public demo keeps no video): run the app on your own machine "
              "for a Self-doc study")


class Visitor:
    """One browser at the demo: it sends back the demo's cookie once the demo set it."""

    def __init__(self, server: tuple[str, int]) -> None:
        self.server = server
        self.token: str | None = None
        self.cookies: list[str] = []
        self.copies: list[str] = []

    def send(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None,
             raw: bytes | None = None) -> tuple[int, http.client.HTTPMessage, bytes]:
        host, port = self.server
        sent = dict(headers or {})
        payload = raw
        if body is not None:
            payload = json.dumps(body).encode()
            sent["content-type"] = "application/json"
        if self.token is not None:
            sent["cookie"] = f"{COOKIE}={self.token}"
        connection = http.client.HTTPConnection(host, port, timeout=10)
        try:
            connection.request(method, path, body=payload, headers=sent)
            response = connection.getresponse()
            answer = response.read()
        finally:
            connection.close()
        for header in response.headers.get_all("set-cookie") or []:
            name, _, rest = header.partition("=")
            if name == COOKIE:
                self.token = rest.split(";")[0]
                self.cookies.append(header)
        self.copies.append(response.headers.get(DEMO_COPY, ""))
        return response.status, response.headers, answer

    def call(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None) -> tuple[int, Any]:
        status, _, answer = self.send(method, path, body, headers)
        return status, (json.loads(answer) if answer else None)

    def keys(self) -> list[str]:
        status, rows = self.call("GET", "/api/products")
        assert status == 200
        return [row["key"] for row in rows]

    def save(self, key: str) -> None:
        status, saved = self.call("POST", f"/api/products/{key}/versions",
                                  {"based_on_version": None, "content": content(key, "draft", [("S10", 0.4, "per_piece")])})
        assert status == 201, saved


@pytest.fixture
def demo(site: Path, tmp_path: Path) -> Iterator[tuple[str, int]]:
    with running(create_app(site, db_path=tmp_path / "shared.db", demo=True, demo_root=tmp_path)) as server:
        yield server


def copies(root: Path) -> list[Path]:
    """The visitor copies on disk, under the one temporary folder the demo made in root."""
    [folder] = root.glob("sequence-builder-demo-*")
    return sorted(path for path in folder.iterdir() if path.is_dir())


def test_a_new_visitor_gets_a_private_copy_with_both_samples_released(demo: tuple[str, int], tmp_path: Path) -> None:
    visitor = Visitor(demo)
    status, released = visitor.call("GET", "/api/released")
    assert status == 200
    assert [(row["key"], row["version"]) for row in released] == [(key, 1) for key in samples.KEYS]
    assert visitor.copies == ["new"]
    assert visitor.cookies == [f"{COOKIE}={visitor.token}; Path=/; HttpOnly; SameSite=Strict"]
    # Its own copy, kept from then on: no new cookie, no new copy.
    status, file = visitor.call("GET", "/api/products/sample-basic-t-shirt/versions/1")
    assert status == 200
    assert file["sequence"]["status"] == "released"
    assert visitor.copies == ["new", ""]
    assert len(visitor.cookies) == 1
    # Nothing shared: the database the install would otherwise open is never made.
    assert not (tmp_path / "shared.db").exists()
    assert len(copies(tmp_path)) == 1


def test_the_session_says_it_is_the_demo_in_solo_mode(demo: tuple[str, int]) -> None:
    status, session = Visitor(demo).call("GET", "/api/session")
    assert status == 200
    assert [session["mode"], session["role"], session["demo"]] == ["solo", "admin", True]


def test_the_health_check_makes_no_copy(demo: tuple[str, int], tmp_path: Path) -> None:
    visitor = Visitor(demo)
    assert visitor.call("GET", "/api/health") == (200, {"status": "ok"})
    assert visitor.token is None
    assert copies(tmp_path) == []


def test_two_visitors_see_only_their_own_versions(demo: tuple[str, int]) -> None:
    one, two = Visitor(demo), Visitor(demo)
    one.save("one-own")
    two.save("two-own")
    status, saved = two.call("POST", "/api/products/sample-basic-t-shirt/versions",
                             {"based_on_version": 1, "content": content("sample-basic-t-shirt", "draft",
                                                                         [("S10", 0.5, "per_piece")])})
    assert status == 201, saved
    assert one.keys() == ["one-own", *samples.KEYS]
    assert two.keys() == [*samples.KEYS, "two-own"]
    status, versions = one.call("GET", "/api/products/sample-basic-t-shirt/versions")
    assert status == 200
    assert [row["version"] for row in versions] == [1]
    status, versions = two.call("GET", "/api/products/sample-basic-t-shirt/versions")
    assert status == 200
    assert [row["version"] for row in versions] == [2, 1]
    assert one.token != two.token


def test_an_idle_copy_is_discarded_and_its_visitor_starts_again_fresh(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_idle_seconds=0.3)) as server:
        visitor = Visitor(server)
        visitor.save("mine")
        first = visitor.token
        assert copies(tmp_path) != []
        time.sleep(0.6)
        assert visitor.keys() == list(samples.KEYS)
        assert visitor.copies[-1] == "restarted"
        assert visitor.token != first
        # The old copy is gone from disk; only the fresh one is there.
        assert len(copies(tmp_path)) == 1
        status, released = visitor.call("GET", "/api/released")
        assert status == 200
        assert [row["key"] for row in released] == list(samples.KEYS)
        assert visitor.copies[-1] == ""


def test_at_the_cap_a_copy_only_read_goes_first(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_cap=2)) as server:
        one, two, three = Visitor(server), Visitor(server), Visitor(server)
        one.save("one-own")
        assert two.call("GET", "/api/released")[0] == 200
        assert three.call("GET", "/api/released")[0] == 200
        assert len(copies(tmp_path)) == 2
        # The first visitor's copy holds a change, so it stays, though used longest ago; the second's was only read.
        assert one.keys() == ["one-own", *samples.KEYS]
        assert one.copies[-1] == ""
        # Its visitor lost nothing, so the fresh copy is not called a discarded one.
        assert two.keys() == list(samples.KEYS)
        assert two.copies[-1] == "new"
        assert len(copies(tmp_path)) == 2


def test_with_every_copy_holding_changes_a_new_visitor_is_told_the_demo_is_full(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_cap=2)) as server:
        one, two, three = Visitor(server), Visitor(server), Visitor(server)
        one.save("one-own")
        two.save("two-own")
        status, headers, answer = three.send("GET", "/api/released")
        assert (status, json.loads(answer)) == (503, {"detail": DEMO_FULL})
        assert headers[DEMO_COPY] == "full"
        assert three.token is None
        # No changed copy was discarded for it, and none was made.
        assert len(copies(tmp_path)) == 2
        assert one.keys() == ["one-own", *samples.KEYS]
        assert two.keys() == [*samples.KEYS, "two-own"]


def test_a_copy_only_read_is_discarded_after_its_short_idle_time(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_read_only_idle_seconds=0.3)) as server:
        reader, writer = Visitor(server), Visitor(server)
        assert reader.call("GET", "/api/released")[0] == 200
        first = reader.token
        writer.save("mine")
        # A refused change is no change: the reader's copy is still one only read.
        assert reader.call("POST", "/api/samples", headers={"sec-fetch-site": "cross-site"})[0] == 403
        time.sleep(0.6)
        assert writer.keys() == ["mine", *samples.KEYS]
        assert writer.copies[-1] == ""
        assert reader.keys() == list(samples.KEYS)
        assert reader.copies[-1] == "new"
        assert reader.token != first
        assert len(copies(tmp_path)) == 2


def test_a_copy_at_its_limit_takes_no_more_changes(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_max_bytes=1024 * 1024)) as server:
        visitor = Visitor(server)
        assert visitor.call("GET", "/api/released")[0] == 200
        # The limit counts all the copy holds, not its database file alone: a file beside it fills the rest.
        [folder] = copies(tmp_path)
        (folder / "stored").write_bytes(b"\0" * (1024 * 1024))
        status, headers, answer = visitor.send("POST", "/api/samples")
        assert (status, json.loads(answer)) == (507, {"detail": "your copy of the public demo is full: a copy holds at "
                                                                "most 1 MB. Run the app on your own machine for more"})
        assert headers[DEMO_COPY] == "copy-full"
        # Reading still works.
        assert visitor.keys() == list(samples.KEYS)


def test_a_change_that_would_pass_the_limit_is_refused_and_the_copy_keeps_working(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_max_bytes=1024 * 1024)) as server:
        visitor = Visitor(server)
        visitor.save("an-demo")
        status, found = visitor.call("POST", "/api/products/an-demo/anatomies", {"version": 1})
        assert status == 201, found
        big = PNG + b"\0" * (1200 * 1024)
        status, headers, answer = visitor.send("POST", f"/api/anatomies/{found['id']}/pictures",
                                               headers={"content-type": "image/png"}, raw=big)
        assert (status, json.loads(answer)) == (507, {"detail": "your copy of the public demo is full: a copy holds at "
                                                                "most 1 MB. Run the app on your own machine for more"})
        assert headers[DEMO_COPY] == "copy-full"
        [folder] = copies(tmp_path)
        assert sum(path.stat().st_size for path in folder.rglob("*") if path.is_file()) <= 1024 * 1024
        # The refused picture is not there, and a small change still goes in.
        assert visitor.send("GET", f"/api/anatomies/{found['id']}/pictures/1")[0] == 404
        status, _, _ = visitor.send("POST", f"/api/anatomies/{found['id']}/pictures",
                                    headers={"content-type": "image/png"}, raw=PNG)
        assert status == 200


def at_once(server: tuple[str, int], token: str, count: int = 4) -> list[Visitor]:
    """count browsers sending one call each at the same moment with the same cookie, as a page's Promise.all does."""
    visitors = [Visitor(server) for _ in range(count)]
    for visitor in visitors:
        visitor.token = token
    start = threading.Barrier(count)
    failures: list[BaseException] = []

    def call(visitor: Visitor) -> None:
        try:
            start.wait()
            assert visitor.send("GET", "/api/released")[0] == 200
        except BaseException as error:
            failures.append(error)

    threads = [threading.Thread(target=call, args=(visitor,)) for visitor in visitors]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert failures == []
    return visitors


def test_calls_at_once_with_a_discarded_cookie_land_on_one_fresh_copy(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, demo=True, demo_root=tmp_path, demo_idle_seconds=0.3)) as server:
        visitor = Visitor(server)
        visitor.save("mine")
        stale = visitor.token
        assert stale is not None
        time.sleep(0.6)
        browsers = at_once(server, stale)
        assert {browser.token for browser in browsers} != {stale}
        assert len({browser.token for browser in browsers}) == 1
        assert [browser.copies for browser in browsers] == [["restarted"]] * 4
        assert len(copies(tmp_path)) == 1


def test_calls_at_once_with_a_cookie_the_server_never_made_are_never_shared(demo: tuple[str, int],
                                                                            tmp_path: Path) -> None:
    # No one can choose the cookie by which another browser's fresh copy is reached.
    browsers = at_once(demo, "a-cookie-this-server-never-made")
    assert len({browser.token for browser in browsers}) == 4
    assert len(copies(tmp_path)) == 4


def test_nothing_is_kept_once_the_server_stops(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "shared.db", demo=True, demo_root=tmp_path)) as server:
        Visitor(server).save("mine")
        [folder] = tmp_path.glob("sequence-builder-demo-*")
    assert not folder.exists()
    assert list(tmp_path.iterdir()) == []


def test_a_public_name_and_a_remote_client_are_answered_in_demo_mode(demo: tuple[str, int]) -> None:
    # What a hosted demo's proxy sends: the public name as the Host, the visitor's address as X-Forwarded-For.
    visitor = Visitor(demo)
    headers = {"host": PUBLIC, "x-forwarded-for": "203.0.113.7"}
    status, released = visitor.call("GET", "/api/released", headers=headers)
    assert status == 200
    assert len(released) == 2
    status, _, page = visitor.send("GET", "/", headers=headers)
    assert status == 200
    assert b"the page" in page
    status, answer = visitor.call("POST", "/api/samples",
                                  headers={**headers, "origin": f"https://{PUBLIC}", "sec-fetch-site": "same-origin"})
    assert (status, answer) == (200, {"loaded": [], "present": list(samples.KEYS)})


def test_a_public_name_is_refused_outside_demo_mode(site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "solo.db", demo=False)) as server:
        status, answer = Visitor(server).call("GET", "/api/released", headers={"host": PUBLIC})
        assert (status, answer) == (403, {"detail": "this install is in solo mode: open it at localhost, 127.0.0.1 or "
                                                    "[::1] on its own port"})


def test_the_cookie_is_secure_behind_an_https_proxy(demo: tuple[str, int]) -> None:
    visitor = Visitor(demo)
    assert visitor.call("GET", "/api/released", headers={"host": PUBLIC, "x-forwarded-proto": "https"})[0] == 200
    assert visitor.cookies == [f"{COOKIE}={visitor.token}; Path=/; HttpOnly; SameSite=Strict; Secure"]


def test_changes_from_another_site_are_still_refused_in_demo_mode(demo: tuple[str, int], tmp_path: Path) -> None:
    visitor = Visitor(demo)
    visitor.save("mine")
    for headers, detail in (({"sec-fetch-site": "cross-site"}, "a change sent from another site is refused"),
                            ({"origin": "https://evil.example"}, "a change sent from another origin is refused"),
                            ({"origin": "null"}, "a change sent from another origin is refused")):
        for method, path in (("POST", "/api/samples"), ("POST", "/api/products/mine/versions/1/release")):
            status, answer = visitor.call(method, path, headers={"host": PUBLIC, **headers})
            assert (status, answer) == (403, {"detail": detail}), (headers, method, path)
    # A refused change reaches no copy: the visitor's draft is still a draft, and no copy was made for it.
    assert len(copies(tmp_path)) == 1
    status, file = visitor.call("GET", "/api/products/mine/versions/1")
    assert status == 200
    assert file["sequence"]["status"] == "draft"


@pytest.mark.parametrize(("method", "path", "body", "refused"), [
    ("POST", "/api/products/sample-basic-t-shirt/studies", {"version": 1, "op_id": "S10"}, {"detail": UPLOAD_OFF}),
    ("PUT", "/api/studies/1/video", None, {"detail": UPLOAD_OFF}),
    ("POST", "/api/products/sample-basic-t-shirt/teardowns", {"version": 1}, {"detail": UPLOAD_OFF}),
    ("PUT", "/api/teardowns/1/video", None, {"detail": UPLOAD_OFF}),
    ("PUT", "/api/settings/ai-draft", {"on": True}, NEVER_AI),
    ("POST", "/api/settings/ai-notice", {"confirmed": True}, NEVER_AI),
    ("POST", "/api/anatomies/1/ai-draft", None, {"detail": "the public demo never calls AI: mark the parts by hand"}),
    ("PUT", "/api/team", {"on": True, "name": "boss", "password": "boss-pass-phrase-1"}, STAYS_SOLO),
    ("POST", "/api/session", {"name": "boss", "password": "boss-pass-phrase-1"}, STAYS_SOLO),
    ("DELETE", "/api/session", None, STAYS_SOLO),
    ("GET", "/api/accounts", None, STAYS_SOLO),
    ("POST", "/api/accounts", {"name": "x", "role": "reader", "password": "a-long-pass-phrase"}, STAYS_SOLO),
    ("PUT", "/api/accounts/1", {"role": "reader"}, STAYS_SOLO),
    ("PUT", "/api/accounts/1/password", {"password": "a-long-pass-phrase"}, STAYS_SOLO),
])
def test_video_ai_team_mode_and_accounts_are_refused_in_demo_mode(demo: tuple[str, int], method: str, path: str,
                                                                  body: Any, refused: dict[str, str]) -> None:
    visitor = Visitor(demo)
    assert visitor.call("GET", "/api/released")[0] == 200
    assert visitor.call(method, path, body) == (403, refused)


def test_the_manual_anatomy_reveal_works_in_demo_mode(demo: tuple[str, int]) -> None:
    # SPEC S6, D8: the public demo stays manual, and the manual Anatomy reveal works there; D1 turns off only AI and
    # video upload. Its pictures live in the visitor's copy.
    visitor = Visitor(demo)
    visitor.save("an-demo")
    status, features = visitor.call("GET", "/api/features")
    assert status == 200
    assert [features["picture_upload"], features["video_upload"], features["ai_draft"]["demo"]] == [True, False, True]
    status, found = visitor.call("POST", "/api/products/an-demo/anatomies", {"version": 1})
    assert status == 201, found
    status, _, _ = visitor.send("POST", f"/api/anatomies/{found['id']}/pictures", headers={"content-type": "image/png"},
                                raw=PNG)
    assert status == 200
    status, _ = visitor.call("PUT", f"/api/anatomies/{found['id']}/parts", {"parts": [
        {"name": "Hem", "phase": "assembly", "picture": 1, "box": BOX, "picks": ["starter:r04"]}]})
    assert status == 200
    status, saved = visitor.call("POST", f"/api/anatomies/{found['id']}/save", {"lang": "en"})
    assert status == 201, saved
    assert [saved["version"]["sequence"]["version"], [op["source"] for op in saved["version"]["operations"]]] == [
        2, ["entered", "estimated"]]
    status, _, picture = visitor.send("GET", f"/api/anatomies/{found['id']}/pictures/1")
    assert (status, picture) == (200, PNG)
    # Another visitor's copy holds no map and no picture.
    assert Visitor(demo).send("GET", f"/api/anatomies/{found['id']}/pictures/1")[0] == 404


def test_exports_work_in_demo_mode(demo: tuple[str, int]) -> None:
    visitor = Visitor(demo)
    base = "/api/products/sample-basic-t-shirt/versions/1"
    status, _, body = visitor.send("GET", f"{base}/export/csv?lang=en")
    assert status == 200
    _, steps, totals = table(csv_rows(body), "en")
    assert len(steps) == 19
    assert Decimal(totals[0][9]).quantize(Decimal("0.001")) == Decimal("6.840")
    status, _, body = visitor.send("GET", f"{base}/export/xlsx?lang=es")
    assert status == 200
    assert len(table(xlsx_rows(body), "es")[1]) == 19
    status, headers, body = visitor.send("GET", f"{base}/export/pdf?lang=en")
    assert status == 200
    assert [headers["content-type"], body[:5]] == ["application/pdf", b"%PDF-"]
    status, headers, body = visitor.send("GET", f"{base}/file")
    assert status == 200
    assert json.loads(body)["sequence"]["key"] == "sample-basic-t-shirt"


LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_page_and_the_guide_name_the_demos_idle_times_cap_and_limit(language: str) -> None:
    # The page's notice and the guide are static text, so this holds them to the two engineering choices in app/demo.py.
    words = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    minutes = f"{IDLE_SECONDS // 60} {'minutes' if language == 'en' else 'minutos'}"
    read_only = f"{READ_ONLY_IDLE_SECONDS // 60} {'minutes' if language == 'en' else 'minutos'}"
    cap = f"{MAX_VISITORS} {'copies' if language == 'en' else 'copias'}"
    limit = f"{MAX_COPY_BYTES // 1024 ** 2} MB"
    guide = " ".join(text for key, text in words["guide"]["sections"]["demo"].items() if key != "title")
    assert minutes in words["demo"]["restarted"]
    assert minutes in guide
    assert read_only in guide
    assert cap in guide
    assert limit in guide
    assert limit in words["demo"]["copyFull"]
