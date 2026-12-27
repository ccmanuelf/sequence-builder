"""The app is built with FastAPI's telemetry switched off, even when the environment asks to switch it on."""

from pathlib import Path

import pytest

from app.main import create_app

OFF = ("tracing", "metrics", "logs", "operation_spans", "auto_configure")


def test_every_telemetry_setting_is_off_even_when_the_environment_asks_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without the explicit settings in create_app, this variable turns auto_configure on, and FastAPI's defaults turn
    # the other four on, so the test fails if that line is removed.
    monkeypatch.setenv("FASTAPI_OTEL_AUTO_CONFIGURE", "true")
    dist = tmp_path / "dist"
    dist.mkdir()
    app = create_app(dist, db_path=tmp_path / "test.db")
    # FastAPI keeps the settings it runs with here (fastapi/applications.py); there is no public way to read them.
    settings = app._telemetry
    assert {name: settings[name] for name in OFF} == {name: False for name in OFF}
    assert not app._native_telemetry.enabled()
