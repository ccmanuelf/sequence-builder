"""SPEC AC4 through the real wiring: a version saved over HTTP, its allowed minutes read back over HTTP.

Allowed minutes = basic × (1 + personal and fatigue + machine delay where it applies), add-on, worked out in one
place (app/allowances.py) from the stored basic minutes and settings, and never stored. The known answers are the
SPEC's, from the owner's allowance decision of Dec 25; their tolerance is "exact", so each figure is compared as an
exact decimal.
"""

import http.client
import json
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from app.allowances import NoRule, allowance_factor, allowed_minutes, minutes, text


def call(server: tuple[str, int], method: str, path: str, body: object = None) -> tuple[int, str]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        payload = None if body is None else json.dumps(body)
        headers = {} if body is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def op(op_id: str, step: int, kind: str, basic: float, **extra: object) -> dict:
    return {"op_id": op_id, "step": step, "phase": "assembly", "operation": f"Step {op_id}", "kind": kind,
            "predecessors": [], "method": "typed", "basic_time_min": basic, "time_basis": "per_piece",
            "source": "entered", **extra}


def content(key: str, operations: list[dict], personal_fatigue: float = 15, machine_delay: float = 5,
            note: str = "Allowances") -> dict:
    return {
        "sequence": {"key": key, "product_name": "Allowance tee", "status": "draft", "note": note},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": personal_fatigue,
                     "machine_delay_percent": machine_delay, "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": operations,
    }


# The SPEC's two allowance rows: 0.50 basic on a machine step at 15% + 5% gives 0.600; 0.20 basic manual at 15%
# gives 0.230. Exact: the SPEC's 0.600 is the number 0.6, which the page writes with no trailing zeros.
KNOWN = [op("S10", 10, "machine_held", 0.50), op("S20", 20, "manual", 0.20)]


def save(server: tuple[str, int], key: str, operations: list[dict], based_on: int | None = None, **settings: float) -> None:
    status, body = call(server, "POST", f"/api/products/{key}/versions",
                        {"based_on_version": based_on, "content": content(key, operations, **settings)})
    assert status == 201, body


def read_minutes(server: tuple[str, int], key: str, version: int) -> dict:
    status, body = call(server, "GET", f"/api/products/{key}/versions/{version}/minutes")
    assert status == 200, body
    return json.loads(body)


def test_the_spec_known_answers_come_back_exact_through_the_api(server: tuple[str, int]) -> None:
    save(server, "allowance-known", KNOWN)
    answer = read_minutes(server, "allowance-known", 1)
    machine, manual = answer["steps"]
    assert (machine["op_id"], Decimal(machine["allowed_min"])) == ("S10", Decimal("0.600"))
    assert (manual["op_id"], Decimal(manual["allowed_min"])) == ("S20", Decimal("0.230"))
    # Basic and allowed stay two named values; machine delay applies to the machine step only.
    assert (Decimal(machine["basic_min"]), Decimal(machine["allowance_factor"]), machine["machine_delay_applies"]) == (
        Decimal("0.5"), Decimal("1.20"), True)
    assert (Decimal(manual["basic_min"]), Decimal(manual["allowance_factor"]), manual["machine_delay_applies"]) == (
        Decimal("0.2"), Decimal("1.15"), False)
    assert (Decimal(answer["personal_fatigue_percent"]), Decimal(answer["machine_delay_percent"])) == (15, 5)
    assert (Decimal(answer["personal_fatigue_decimal"]), Decimal(answer["machine_delay_decimal"])) == (
        Decimal("0.15"), Decimal("0.05"))
    assert answer["allowance_form"] == "add-on"
    total = answer["per_piece_total"]
    assert (total["op_ids"], Decimal(total["basic_min"]), Decimal(total["allowed_min"])) == (
        ["S10", "S20"], Decimal("0.7"), Decimal("0.830"))


def test_allowed_minutes_are_never_stored(server: tuple[str, int], site: Path) -> None:
    db = sqlite3.connect(site.parent / "test.db")
    try:
        stored = db.execute("SELECT file FROM version WHERE product_key = 'allowance-known'").fetchone()[0]
    finally:
        db.close()
    assert "allowed" not in stored
    assert "0.6" not in stored and "0.23" not in stored


def test_a_settings_change_saves_the_next_version_and_leaves_the_old_one_as_it_was(server: tuple[str, int]) -> None:
    save(server, "allowance-known", KNOWN, based_on=1, personal_fatigue=0, machine_delay=0)
    before = read_minutes(server, "allowance-known", 1)
    after = read_minutes(server, "allowance-known", 2)
    assert [Decimal(step["allowed_min"]) for step in before["steps"]] == [Decimal("0.600"), Decimal("0.230")]
    # With no allowance the allowed minutes are the basic minutes.
    assert [tuple(Decimal(step[k]) for k in ("basic_min", "allowance_factor", "allowed_min"))
            for step in after["steps"]] == [
        (Decimal("0.5"), 1, Decimal("0.5")), (Decimal("0.2"), 1, Decimal("0.2"))]


def test_a_step_whose_time_basis_is_per_bundle_stays_out_of_the_per_piece_total(server: tuple[str, int]) -> None:
    operations = [*KNOWN, op("S30", 30, "bundle_handling", 0.50, time_basis="per_bundle")]
    save(server, "allowance-bundle", operations)
    answer = read_minutes(server, "allowance-bundle", 1)
    bundle = answer["steps"][2]
    assert (bundle["time_basis"], bundle["machine_delay_applies"], Decimal(bundle["allowance_factor"])) == (
        "per_bundle", False, Decimal("1.15"))
    total = answer["per_piece_total"]
    assert (total["op_ids"], Decimal(total["basic_min"]), Decimal(total["allowed_min"])) == (
        ["S10", "S20"], Decimal("0.7"), Decimal("0.830"))


def test_machine_run_time_is_shown_beside_basic_minutes_and_does_not_change_allowed_minutes(server: tuple[str, int]) -> None:
    save(server, "allowance-run", [op("S10", 10, "machine_held", 0.50, machine_run_min=0.25), KNOWN[1]])
    machine, manual = read_minutes(server, "allowance-run", 1)["steps"]
    assert tuple(Decimal(machine[k]) for k in ("basic_min", "machine_run_min", "allowed_min")) == (
        Decimal("0.5"), Decimal("0.25"), Decimal("0.600"))
    assert manual["machine_run_min"] is None


def test_the_minutes_of_a_version_that_does_not_exist_are_refused(server: tuple[str, int]) -> None:
    status, body = call(server, "GET", "/api/products/allowance-known/versions/9/minutes")
    assert status == 404
    assert "no version 9" in json.loads(body)["detail"]


def file_with(operations: list[dict], personal_fatigue: float, machine_delay: float) -> dict:
    return content("x", operations, personal_fatigue, machine_delay)


@pytest.mark.parametrize(("basic", "personal_fatigue", "machine_delay", "allowed"), [
    (1e-7, 12.5, 5, "0.0000001175"),   # never written with an exponent
    (10000, 100, 100, "30000"),        # the largest the format allows
])
def test_figures_are_plain_exact_decimals(basic: float, personal_fatigue: float, machine_delay: float,
                                         allowed: str) -> None:
    answer = minutes(file_with([op("S10", 10, "machine_held", basic)], personal_fatigue, machine_delay))
    assert Decimal(answer["steps"][0]["allowed_min"]) == Decimal(allowed)
    assert "E" not in answer["steps"][0]["allowed_min"]


@pytest.mark.parametrize(("value", "shown"), [
    ("0.25", "0.25"), ("0.3000", "0.3"), ("0.600", "0.6"), ("1.20", "1.2"), ("30000", "30000"), ("0.000", "0"),
    ("1.175E-7", "0.0000001175"), ("3E+4", "30000"), ("12.50", "12.5"),
])
def test_figures_show_the_exact_value_with_no_trailing_zeros_and_no_exponent(value: str, shown: str) -> None:
    assert text(Decimal(value)) == shown
    assert Decimal(text(Decimal(value))) == Decimal(value)


def test_the_page_text_of_the_known_answers_has_no_padding() -> None:
    machine, manual = minutes(file_with(KNOWN, 15, 5))["steps"]
    assert (machine["allowance_factor"], machine["allowed_min"]) == ("1.2", "0.6")
    assert (manual["allowance_factor"], manual["allowed_min"]) == ("1.15", "0.23")
    # 0.25 basic × 1.20 is 0.3, not the "0.3000" Decimal arithmetic leaves.
    step = minutes(file_with([op("S10", 10, "machine_held", 0.25)], 15, 5))["steps"][0]
    assert step["allowed_min"] == "0.3"


def test_the_per_step_rule_is_the_one_minutes_uses() -> None:
    settings = file_with(KNOWN, 15, 5)["settings"]
    assert allowed_minutes(KNOWN[0], settings) == Decimal("0.6")
    assert allowed_minutes(KNOWN[1], settings) == Decimal("0.23")
    assert allowance_factor(KNOWN[0], settings) == Decimal("1.2")
    assert allowance_factor(KNOWN[1], settings) == Decimal("1.15")
    answer = minutes(file_with(KNOWN, 15, 5))
    assert [Decimal(step["allowed_min"]) for step in answer["steps"]] == [allowed_minutes(o, settings) for o in KNOWN]


def test_an_allowance_form_the_rule_does_not_cover_gives_no_figure() -> None:
    # Format v1 only allows "add-on"; any other form answers "no rule applies", never a number.
    settings = {**file_with(KNOWN, 15, 5)["settings"], "allowance_form": "multiplicative"}
    with pytest.raises(NoRule, match="no rule applies"):
        allowed_minutes(KNOWN[1], settings)
