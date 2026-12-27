"""A starter step's SMV counted once, through the real wiring (app/builtin_lists.py, starter_basic).

Both sample studies print SMVs, which already hold their allowances, and neither prints its allowance percentage. So
a starter step added to a version keeps the study's SMV as its allowed minutes: its basic minutes are worked back as
SMV ÷ the step's allowance factor (app/allowances.py), stored by the figure rule (app/gsd.py, 5 places half up when
the decimal does not end). The app's rule, decided with the owner on 2026-12-27. The known answers: a manual 0.30 SMV
step at 15% gives allowed 0.3 to 5 places; added with the default allowances (15% and 5%), the first study's 19 steps
give allowed minutes summing to 6.840 to 3 places, and the second's 31 to 16.08 to 2 places, read back from a saved
version's minutes.
"""

import http.client
import json
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

import pytest

from app import builtin_lists
from app.allowances import basic_from_allowed

DEFAULTS = {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
            "personal_fatigue_percent": 15, "machine_delay_percent": 5, "figure_name": "SAM"}


def call(server: tuple[str, int], method: str, path: str, body: object = None) -> tuple[int, object]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        payload = None if body is None else json.dumps(body)
        headers = {} if body is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        text = response.read().decode()
        return response.status, (json.loads(text) if text else None)
    finally:
        connection.close()


def basic(server: tuple[str, int], smv: object, kind: object, settings: object = DEFAULTS) -> tuple[int, dict]:
    status, answer = call(server, "POST", "/api/starter-steps/basic", {"smv": smv, "kind": kind, "settings": settings})
    assert isinstance(answer, dict)
    return status, answer


def places(text: str, n: int) -> Decimal:
    return Decimal(text).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)


def test_basic_minutes_are_worked_back_exactly() -> None:
    machine, manual = {"kind": "machine_held"}, {"kind": "manual"}
    assert basic_from_allowed(0.6, machine, DEFAULTS) == Fraction(1, 2)
    assert basic_from_allowed(0.3, manual, DEFAULTS) == Fraction(6, 23)


def test_a_manual_030_smv_step_at_15_percent_gives_allowed_03(server: tuple[str, int]) -> None:
    status, answer = basic(server, 0.30, "manual")
    assert status == 200
    # 0.30 ÷ 1.15 = 0.2608695..., stored to 5 places half up; 0.26087 × 1.15 = 0.3000005.
    assert (answer["allowance_factor"], answer["basic_min"], answer["basic_time_min"]) == ("1.15", "0.26087", 0.26087)
    assert answer["allowed_min"] == "0.3000005"
    assert places(answer["allowed_min"], 5) == Decimal("0.3")


def test_a_machine_step_whose_quotient_ends_is_stored_exactly(server: tuple[str, int]) -> None:
    status, answer = basic(server, 0.6, "machine_held")
    assert status == 200
    assert (answer["allowance_factor"], answer["basic_min"], answer["allowed_min"]) == ("1.2", "0.5", "0.6")


@pytest.mark.parametrize(("study", "count", "n", "total"), [("rahman-2023", 19, 3, "6.840"),
                                                             ("aziz-parvin-2019", 31, 2, "16.08")])
def test_each_studys_steps_added_with_the_defaults_keep_its_smv_as_allowed_minutes(
        server: tuple[str, int], study: str, count: int, n: int, total: str) -> None:
    status, first = call(server, "GET", "/api/lists/starter_steps/versions/1")
    assert status == 200
    steps = [step for step in first["content"]["steps"] if step["study"] == study]
    assert len(steps) == count
    operations = []
    for i, step in enumerate(steps):
        status, answer = basic(server, step["smv"], step["kind"])
        assert status == 200
        operations.append({"op_id": f"S{(i + 1) * 10}", "step": (i + 1) * 10, "phase": step["phase"],
                           "operation": step["en"], "kind": step["kind"], "predecessors": [], "method": "estimate",
                           "basic_time_min": answer["basic_time_min"], "time_basis": "per_piece",
                           "source": "estimated"})
    key = f"starter-{study}"
    content = {"sequence": {"key": key, "product_name": study, "status": "draft"}, "settings": DEFAULTS,
               "phases": [{"key": phase, "name": phase} for phase in dict.fromkeys(op["phase"] for op in operations)],
               "operations": operations}
    assert call(server, "POST", f"/api/products/{key}/versions", {"based_on_version": None, "content": content})[0] == 201
    status, minutes = call(server, "GET", f"/api/products/{key}/versions/1/minutes")
    assert status == 200
    assert places(minutes["per_piece_total"]["allowed_min"], n) == Decimal(total)
    # Each step's allowed minutes are its SMV, off by at most the rounding of its basic minutes (half of 0.00001)
    # times its allowance factor.
    for step, shown in zip(steps, minutes["steps"], strict=True):
        gap = abs(Decimal(shown["allowed_min"]) - Decimal(str(step["smv"])))
        assert gap <= Decimal("0.000005") * Decimal(shown["allowance_factor"])


def test_a_request_is_refused_by_field(server: tuple[str, int]) -> None:
    status, answer = basic(server, "", "sewing", {"personal_fatigue_percent": 101, "machine_delay_percent": "x"})
    assert status == 422
    assert answer["errors"] == [
        "the starter step: the SMV is blank",
        "the starter step: its kind must be one of manual, machine_held, bundle_handling",
        "the version's personal fatigue percent \"101\" must be a number from 0 to 100",
        "the version's machine delay percent \"x\" must be a number from 0 to 100",
    ]
    status, answer = basic(server, 0.3, "manual", {**DEFAULTS, "allowance_form": "built-in"})
    assert status == 422
    assert answer["errors"] == ["no rule applies to the allowance form 'built-in'"]


def test_the_rule_turned_back_uses_the_figure_as_basic_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(builtin_lists, "STARTER_FIGURE_IS_SMV", False)
    answer = builtin_lists.starter_basic({"smv": 0.3, "kind": "manual", "settings": DEFAULTS})
    assert (answer["basic_min"], answer["allowed_min"], answer["smv_is_allowed"]) == ("0.3", "0.345", False)
