"""The Anatomy reveal's AI draft, through the real wiring, with a fake `claude` placed first on PATH: the real CLI is
never run here, and nothing leaves the machine (SPEC D8, Where data goes, D1).

The draft runs only when the install's owner switched it on, the notice was confirmed (and recorded) before the first
send, the install is not the demo, and the `claude` executable is found; and before each run the CLI's own login check
(`claude auth status --json`, answered here by the fake) must report a subscription login, or nothing runs. The child
gets an allowlisted environment with no API key or other provider's variable, runs in a temporary folder holding only
copies of the pictures, and its reply is read strictly. The draft comes back for the user to review; it is never kept
as the map's parts by itself.
"""

import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from app import anatomy
from app.main import create_app
from tests.conftest import running
from tests.test_anatomy import BOX, PNG, part, picture, product, put_parts, start
from tests.test_front_door import call

FAKE = """#!{python}
import json, os, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
mode = json.loads((here / "mode.json").read_text())
if sys.argv[1:3] == ["auth", "status"]:
    (here / "auth.json").write_text(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ)}}))
    time.sleep(mode.get("auth_sleep", 0))
    sys.stdout.write(mode.get("auth", {good_auth!r}))
    sys.exit(mode.get("auth_exit", 0))
seen = {{"env": dict(os.environ), "argv": sys.argv[1:], "files": sorted(os.listdir(".")),
        "stdin": sys.stdin.read(), "cwd": os.getcwd()}}
(here / "seen.json").write_text(json.dumps(seen))
time.sleep(mode.get("sleep", 0))
sys.stdout.write(mode["stdout"])
sys.exit(mode.get("exit", 0))
"""
FORBIDDEN = {"ANTHROPIC_API_KEY": "sk-test", "ANTHROPIC_AUTH_TOKEN": "token", "ANTHROPIC_BASE_URL": "http://x",
             "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1", "AWS_ACCESS_KEY_ID": "key",
             "AWS_REGION": "here"}
GOOD = {"parts": [{"name": "Sleeve", "picture": 1, "box": BOX, "steps": ["starter:r11", "starter:r15"]}]}
# `claude auth status --json` on a Pro or Max login, in the shape the installed CLI writes it (read from its package).
SUBSCRIPTION = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
                "email": "someone@example.com", "orgId": "org", "orgName": "Org", "subscriptionType": "max"}


def envelope(result: Any, **over: Any) -> str:
    text = result if isinstance(result, str) else json.dumps(result)
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text, **over})


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake claude, first on PATH, and the forbidden variables set in this process's environment."""
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "claude"
    script.write_text(FAKE.format(python=sys.executable, good_auth=json.dumps(SUBSCRIPTION)))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    (folder / "mode.json").write_text(json.dumps({"stdout": envelope(GOOD)}))
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    for name, value in FORBIDDEN.items():
        monkeypatch.setenv(name, value)
    return folder


def mode(folder: Path, **values: Any) -> None:
    (folder / "mode.json").write_text(json.dumps(values))


def seen(folder: Path) -> dict[str, Any]:
    return json.loads((folder / "seen.json").read_text())


@pytest.fixture
def app_at(site: Path, tmp_path: Path):
    """The app with the AI draft switched on and its notice confirmed, and a map of version 1 with one picture."""
    with running(create_app(site, db_path=tmp_path / "ai.db", demo=False, ai_timeout=2)) as address:
        assert call(address, "PUT", "/api/settings/ai-draft", {"on": True})[0] == 200
        assert call(address, "POST", "/api/settings/ai-notice", {"confirmed": True})[0] == 200
        product(address, "ai")
        found = start(address, "ai")
        assert picture(address, found["id"])[0] == 200
        yield address, found["id"]


def draft(address: tuple[str, int], anatomy_id: int) -> tuple[int, Any]:
    return call(address, "POST", f"/api/anatomies/{anatomy_id}/ai-draft")


# The four conditions.

def test_the_switch_is_off_by_default_and_refuses_the_draft(fake: Path, site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "off.db", demo=False)) as address:
        assert call(address, "GET", "/api/settings")[1] == {"ai_draft": False, "ai_notice_confirmed_at": None}
        product(address, "ai-off")
        found = start(address, "ai-off")
        assert picture(address, found["id"])[0] == 200
        status, answer = draft(address, found["id"])
        assert [status, answer["detail"]] == [403, "the AI draft is off on this install: its owner switches it on in "
                                                   "settings"]
        # The notice cannot be confirmed while the switch is off.
        status, answer = call(address, "POST", "/api/settings/ai-notice", {"confirmed": True})
        assert [status, answer["detail"]] == [409, "the AI draft is off on this install: its owner switches it on "
                                                   "first"]
    assert not (fake / "seen.json").exists()


def test_the_draft_waits_for_the_notice_to_be_confirmed_and_records_it(fake: Path, site: Path,
                                                                         tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "notice.db", demo=False)) as address:
        assert call(address, "PUT", "/api/settings/ai-draft", {"on": True})[1] == {
            "ai_draft": True, "ai_notice_confirmed_at": None}
        product(address, "ai-notice")
        found = start(address, "ai-notice")
        assert picture(address, found["id"])[0] == 200
        status, answer = draft(address, found["id"])
        assert [status, answer["detail"]] == [409, "confirm the notice of what the AI draft sends, and where, before "
                                                   "its first send"]
        assert not (fake / "seen.json").exists()
        assert call(address, "POST", "/api/settings/ai-notice", {"confirmed": False})[0] == 422
        status, settings = call(address, "POST", "/api/settings/ai-notice", {"confirmed": True})
        assert status == 200
        assert settings["ai_notice_confirmed_at"].endswith("Z")
        assert call(address, "GET", "/api/features")[1]["ai_draft"]["notice_confirmed_at"] == \
            settings["ai_notice_confirmed_at"]
        assert draft(address, found["id"])[0] == 200
        # Switched off, the confirmation goes with it: switched on again, the notice is asked for again.
        call(address, "PUT", "/api/settings/ai-draft", {"on": False})
        call(address, "PUT", "/api/settings/ai-draft", {"on": True})
        assert call(address, "GET", "/api/settings")[1]["ai_notice_confirmed_at"] is None
        assert draft(address, found["id"])[0] == 409


def test_the_demo_never_calls_ai(fake: Path, site: Path, tmp_path: Path) -> None:
    with running(create_app(site, db_path=tmp_path / "demo.db", demo=True)) as address:
        status, answer = call(address, "PUT", "/api/settings/ai-draft", {"on": True})
        assert [status, answer["detail"]] == [403, "the public demo never calls AI"]
        assert call(address, "POST", "/api/settings/ai-notice", {"confirmed": True})[0] == 403
        status, answer = draft(address, 1)
        assert [status, answer["detail"]] == [403, "the public demo never calls AI: mark the parts by hand"]
        assert call(address, "GET", "/api/features")[1]["ai_draft"]["demo"] is True
    assert not (fake / "seen.json").exists()


def test_a_missing_executable_is_named(site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    with running(create_app(site, db_path=tmp_path / "missing.db", demo=False)) as address:
        call(address, "PUT", "/api/settings/ai-draft", {"on": True})
        call(address, "POST", "/api/settings/ai-notice", {"confirmed": True})
        assert call(address, "GET", "/api/features")[1]["ai_draft"]["cli_found"] is False
        status, answer = draft(address, 1)
        assert [status, answer["detail"]] == [503, "the claude executable is not found on this machine: install "
                                                   "Claude Code and sign in, or mark the parts by hand"]


# What the child gets.

def test_the_child_runs_on_an_allowlisted_environment_with_only_the_pictures(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    status, answer = draft(address, anatomy_id)
    assert status == 200, answer
    run = seen(fake)
    assert not set(FORBIDDEN) & set(run["env"])
    assert not [name for name in run["env"] if name.startswith(("ANTHROPIC_", "AWS_"))]
    assert set(run["env"]) <= set(anatomy.CHILD_ENV)
    assert run["env"]["PATH"] == os.environ["PATH"]
    # No settings.json loads, and Read is allowed only inside the temporary folder, by its resolved path.
    folder = os.path.realpath(run["cwd"])
    assert run["argv"] == ["--print", "--output-format", "json", "--setting-sources", "", "--tools", "Read",
                           "--allowedTools", f"Read(//{folder.lstrip('/')}/**)", "--permission-mode", "dontAsk",
                           "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands",
                           "--max-turns", "30"]
    assert run["files"] == ["picture-1.png"]
    assert not Path(run["cwd"]).exists()
    # The prompt names the picture and gives every step it may pick by id, and the reply's shape.
    assert "- picture-1.png: picture 1" in run["stdin"]
    assert "- starter:r11: Join sleeves to the body" in run["stdin"]
    assert '{"parts": [{"name": "Sleeve", "picture": 1' in run["stdin"]
    # The login check ran first, with the same allowlisted environment.
    login = json.loads((fake / "auth.json").read_text())
    assert login["argv"] == ["auth", "status", "--json"]
    assert set(login["env"]) <= set(anatomy.CHILD_ENV)


# The login check: the draft runs only on a subscription login (anatomy.subscription_refusal).

@pytest.mark.parametrize(("status", "why"), [
    ({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"},
     "it is not logged in (loggedIn is not true)"),
    ({"loggedIn": True, "authMethod": "api_key", "apiProvider": "firstParty", "apiKeySource": "ANTHROPIC_API_KEY"},
     "its authMethod is api_key, not claude.ai or oauth_token"),
    ({"loggedIn": True, "authMethod": "api_key_helper", "apiProvider": "firstParty"},
     "its authMethod is api_key_helper, not claude.ai or oauth_token"),
    ({"loggedIn": True, "authMethod": "third_party", "apiProvider": "bedrock"},
     "its authMethod is third_party, not claude.ai or oauth_token"),
    ({**SUBSCRIPTION, "apiProvider": "vertex"}, "its apiProvider is vertex, not firstParty"),
    ({**SUBSCRIPTION, "apiKeySource": "/login managed key"}, "it names an apiKeySource (/login managed key)"),
    ({**SUBSCRIPTION, "subscriptionType": None}, "its claude.ai login names no subscriptionType"),
    ("not json", "its login status is not a JSON object"),
])
def test_a_login_that_is_not_a_subscription_is_refused_and_nothing_runs(fake: Path, app_at: Any, status: Any,
                                                                         why: str) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout=envelope(GOOD), auth=status if isinstance(status, str) else json.dumps(status),
         auth_exit=0 if isinstance(status, dict) and status.get("loggedIn") else 1)
    answer = draft(address, anatomy_id)
    assert answer == (403, {"errors": ["the AI draft runs only on a Claude subscription login, and the Claude Code "
                                       f"CLI's login is not one: {why}; nothing was sent"]})
    assert (fake / "auth.json").exists()
    assert not (fake / "seen.json").exists()


def test_an_oauth_token_login_runs_the_draft(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout=envelope(GOOD), auth=json.dumps({"loggedIn": True, "authMethod": "oauth_token",
                                                       "apiProvider": "firstParty"}))
    assert draft(address, anatomy_id)[0] == 200
    assert (fake / "seen.json").exists()


def test_a_login_check_past_its_timeout_is_stopped_and_nothing_runs(fake: Path, app_at: Any,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    address, anatomy_id = app_at
    monkeypatch.setattr(anatomy, "AUTH_TIMEOUT_SECONDS", 1)
    mode(fake, stdout=envelope(GOOD), auth_sleep=30)
    began = time.monotonic()
    answer = draft(address, anatomy_id)
    assert time.monotonic() - began < 8
    assert answer == (504, {"errors": ["the Claude Code CLI's login check took longer than 1 s; nothing was drafted"]})
    assert not (fake / "seen.json").exists()


# The Read permission, by the folder's resolved path.

def test_the_read_rule_names_the_folder_by_its_resolved_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    command = anatomy.cli_command("claude", str(link))
    rule = command[command.index("--allowedTools") + 1]
    assert rule == f"Read(//{str(real.resolve()).lstrip('/')}/**)"
    assert command[command.index("--setting-sources") + 1] == ""


def test_the_read_rule_on_windows_names_the_drive_the_clis_way() -> None:
    assert anatomy.read_rule("C:\\Users\\Ana Ruiz\\AppData\\Local\\Temp\\anatomy-x", on_windows=True) == \
        "Read(//c/Users/Ana Ruiz/AppData/Local/Temp/anatomy-x/**)"
    assert anatomy.read_rule("/private/var/folders/ab/T/anatomy-x", on_windows=False) == \
        "Read(//private/var/folders/ab/T/anatomy-x/**)"
    with pytest.raises(anatomy.AnatomyError):
        anatomy.read_rule("/tmp/odd)folder", on_windows=False)


# Stopping the CLI with every process it started, by platform.

class Child:
    def __init__(self) -> None:
        self.pid = 4321
        self.killed = 0

    def kill(self) -> None:
        self.killed += 1


def test_on_windows_the_tree_is_ended_by_taskkill() -> None:
    ran: list[list[str]] = []
    child = Child()
    anatomy.stop_tree(child, on_windows=True, run=lambda command, **_: ran.append(command),
                      killpg=lambda *_: pytest.fail("no process group on Windows"))
    assert ran == [["taskkill", "/T", "/F", "/PID", "4321"]]
    assert child.killed == 1


def test_elsewhere_the_process_group_is_killed() -> None:
    killed: list[tuple[int, int]] = []
    child = Child()
    anatomy.stop_tree(child, on_windows=False, run=lambda *_, **__: pytest.fail("no taskkill"),
                      killpg=lambda pid, sig: killed.append((pid, sig)))
    assert killed == [(4321, signal.SIGKILL)]
    assert child.killed == 0


def test_a_group_already_gone_falls_back_to_the_child() -> None:
    def gone(*_: Any) -> None:
        raise ProcessLookupError

    child = Child()
    anatomy.stop_tree(child, on_windows=False, killpg=gone)
    assert child.killed == 1


def test_the_child_starts_in_its_own_group_or_session_by_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[dict[str, Any]] = []
    monkeypatch.setattr(anatomy, "child_env", lambda: {"PATH": "/bin"})

    def popen(command: list[str], **options: Any) -> str:
        started.append(options)
        return "child"

    assert anatomy.start_child(["claude"], "/tmp", on_windows=True, popen=popen) == "child"
    assert anatomy.start_child(["claude"], "/tmp", on_windows=False, popen=popen) == "child"
    assert started[0]["creationflags"] == getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
    assert "start_new_session" not in started[0]
    assert started[1]["start_new_session"] is True and "creationflags" not in started[1]
    assert started[1]["env"] == {"PATH": "/bin"}


def test_the_childs_environment_drops_forbidden_names_even_if_allowlisted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anatomy, "CHILD_ENV", (*anatomy.CHILD_ENV, "ANTHROPIC_API_KEY", "AWS_PROFILE"))
    assert anatomy.child_env({"HOME": "/h", "ANTHROPIC_API_KEY": "sk", "AWS_PROFILE": "p"}) == {"HOME": "/h"}


# A good reply: a draft to review, never kept as the map's parts by itself.

def test_a_good_reply_is_a_draft_to_review_and_saves_nothing_by_itself(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    status, answer = draft(address, anatomy_id)
    assert status == 200, answer
    assert answer["draft"] == [{"name": "Sleeve", "phase": None, "picture": 1, "box": BOX,
                                "picks": ["starter:r11", "starter:r15"], "ai": True}]
    assert answer["anatomy"]["parts"] == []
    assert answer["anatomy"]["ai_draft"] == answer["draft"]
    assert [row["version"] for row in call(address, "GET", "/api/products/ai/versions")[1]] == [1]
    # The user reviews it, picks the phase, keeps it, and saves: each step says the part came from an AI draft.
    reviewed = {**answer["draft"][0], "phase": "assembly", "name": "Left sleeve"}
    assert put_parts(address, anatomy_id, [reviewed])[0] == 200
    status, saved = call(address, "POST", f"/api/anatomies/{anatomy_id}/save", {"lang": "en"})
    assert status == 201, saved
    version = saved["version"]
    assert version["sequence"]["note"].endswith("; parts from an AI draft the user reviewed")
    added = [op for op in version["operations"] if op["op_id"].startswith("A")]
    assert [op["source"] for op in added] == ["estimated", "estimated"]
    assert all(op["notes"].endswith("; the part came from an AI draft the user reviewed") for op in added)


def test_a_fenced_reply_is_read(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout=envelope("```json\n" + json.dumps(GOOD) + "\n```"))
    assert draft(address, anatomy_id)[0] == 200


# Strict reading: refused by name, never mended.

@pytest.mark.parametrize(("stdout", "message"), [
    (envelope({"parts": [{**GOOD["parts"][0], "steps": ["starter:r11", "starter:zz9"]}]}),
     "the AI draft's part 1: step starter:zz9 is not in the library list it was given"),
    (envelope({"parts": [{**GOOD["parts"][0], "box": {"x": 0.9, "y": 0.2, "w": 0.3, "h": 0.25}}]}),
     "the AI draft's part 1: its box must stay inside the picture (x + w and y + h at most 1)"),
    (envelope({"parts": [{**GOOD["parts"][0], "box": [0.1, 0.2, 0.3, 0.25]}]}),
     "the AI draft's part 1: its box is x, y, w and h, fractions of the picture from 0 to 1"),
    (envelope({"parts": [{**GOOD["parts"][0], "confidence": 0.9}]}),
     "the AI draft's part 1: confidence is not a part field"),
    (envelope({**GOOD, "summary": "a shirt"}), "the AI draft: summary is not a field of the reply"),
    (envelope({"parts": [{**GOOD["parts"][0], "picture": 2}]}),
     "the AI draft's part 1: picture 2 is not one of the map's pictures (1)"),
    (envelope({"parts": []}), "the AI draft names no part"),
    (envelope("Here is the map: " + json.dumps(GOOD)), "the AI draft is not one JSON object"),
    (envelope('{"parts": [], "parts": []}'), "the AI draft names parts twice in one object"),
    (envelope({"parts": [GOOD["parts"][0], {**GOOD["parts"][0], "name": " sleeve"}]}),
     'the AI draft\'s part 2: its name "sleeve" is the name of the AI draft\'s part 1 too; name each part once'),
    (envelope("Rate limited", is_error=True, subtype="error_during_execution"),
     "the Claude Code CLI answered with an error: Rate limited"),
    ("not json at all", "the Claude Code CLI's output is not JSON"),
])
def test_a_reply_is_read_strictly(fake: Path, app_at: Any, stdout: str, message: str) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout=stdout)
    status, answer = draft(address, anatomy_id)
    assert status == 502
    assert answer["errors"] == [message]
    assert call(address, "GET", f"/api/anatomies/{anatomy_id}")[1]["ai_draft"] is None


def test_a_cli_that_fails_is_named(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout="", exit=3)
    status, answer = draft(address, anatomy_id)
    assert [status, answer["errors"]] == [502, ["the Claude Code CLI stopped with exit code 3; nothing was drafted"]]


def test_a_cli_past_its_timeout_is_stopped(fake: Path, app_at: Any) -> None:
    address, anatomy_id = app_at
    mode(fake, stdout=envelope(GOOD), sleep=30)
    began = time.monotonic()
    status, answer = draft(address, anatomy_id)
    assert time.monotonic() - began < 8
    assert [status, answer["errors"]] == [504, ["the AI draft took longer than 2 s and was stopped; nothing was "
                                                "drafted"]]


def test_the_draft_needs_a_picture_and_an_open_map(fake: Path, app_at: Any) -> None:
    address, _ = app_at
    found = start(address, "ai-empty", {"product_name": "Empty", "settings": json.loads(json.dumps(
        {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
         "personal_fatigue_percent": 15, "machine_delay_percent": 5, "figure_name": "SAM"}))})
    status, answer = draft(address, found["id"])
    assert [status, answer["detail"]] == [409, "upload a picture first: the AI draft reads the pictures"]
    assert picture(address, found["id"])[0] == 200
    assert put_parts(address, found["id"], [part(phase="hemming", picks=["starter:r17"])])[0] == 200
    assert call(address, "POST", f"/api/anatomies/{found['id']}/save", {})[0] == 201
    status, answer = draft(address, found["id"])
    assert [status, answer["detail"]] == [409, f"parts map {found['id']} is saved: its parts are kept as they are"]
