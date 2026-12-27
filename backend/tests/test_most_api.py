"""BasicMOST and MODAPTS steps, through the real wiring: HTTP to the API, the API to SQLite (SPEC S3, AC3).

Known answers KT-08 to KT-16, each worked from the formula (app/basic_most.py, app/modapts.py), with the formula's
sources there:

- BasicMOST: index values summed, then × 10 for TMU (Mazareinezhad, Sekkay and Imbeau (2025), Discover Applied Sciences
  7:356, §1.1, https://link.springer.com/article/10.1007/s42452-025-06813-9, retrieved 2026-12-10; da Silva and Leite
  (2019), IJAERS 6(4), https://ijaers.com/uploads/issue_files/40-IJAERS-APR-2019-43-MOST.pdf, retrieved 2026-12-10).
  KT-08 is the SPEC's known answer. KT-09's row appears in da Silva and Leite's Table 4 (activity 29); the paper does
  not print 120 TMU for it, and the seconds it prints for that activity, 3.96, are not what the formula gives.
- MODAPTS: 1 MOD = 0.129 s = 0.00215 min (Caganić K. (2021), Sveučilište u Zagrebu, Table 3,
  https://repozitorij.ttf.unizg.hr/islandora/object/ttf:1034/datastream/PDF/view, retrieved 2026-12-10).

The test libraries and charts are fixtures for the arithmetic, not shipped tables: the app ships none. Their models'
letters and their index scale are only what the rows below need (SCALE is the index values those rows use, not a
BasicMOST scale); F, in the tool-use rows, is the test model's letter. KT-10's and KT-11's refusals come from SCALE.
"""

import json
from decimal import Decimal
from fractions import Fraction

import pytest

from test_time_systems_api import content, save, send

GENERAL = ["A", "B", "G", "A", "B", "P", "A"]
CONTROLLED = ["A", "B", "G", "M", "X", "I", "A"]
TOOL = ["A", "B", "G", "A", "B", "P", "F", "A", "B", "P", "A"]
TOOL_REPEATED = ["A", "B", "G", "A", "B", "P", "A", "F", "A", "B", "P", "A"]
# A fixture for the arithmetic: the index values the rows below use, 0 first. Not a shipped table.
SCALE = [0, 1, 3, 6, 10, 16, 81]
CHART = ["M2", "G1", "L1", "W50", "P0", "M3", "G3", "L3", "W43", "M7", "P2", "A4", "P5", "M1", "G0"]


def most_library(name: str, version: str = "1", models: dict | None = None, scale: object = SCALE) -> bytes:
    models = models if models is not None else {
        "Test general move": GENERAL, "Test controlled move": CONTROLLED, "Test tool use": TOOL,
        "Test tool use, repeated part": TOOL_REPEATED}
    return json.dumps({"system": "BasicMOST", "name": name, "version": version, "source": "Made up for the tests",
                       "licence_holder": "Nobody: test values", "index_scale": scale,
                       "models": [{"name": key, "letters": letters} for key, letters in models.items()]}).encode()


def chart(name: str, version: str = "1", codes: list[str] | None = None) -> bytes:
    return json.dumps({"system": "MODAPTS", "name": name, "version": version, "source": "Made up for the tests",
                       "licence_holder": "Nobody: test values",
                       "codes": [{"code": code, "description": f"Test code {code}"} for code in (codes or CHART)]}).encode()


@pytest.fixture(scope="module")
def loaded(server: tuple[str, int]) -> tuple[str, int]:
    assert send(server, "POST", "/api/libraries", raw=most_library("Test MOST models"))[0] == 201
    assert send(server, "POST", "/api/libraries", raw=chart("Test MODAPTS chart"))[0] == 201
    return server


def evaluate(server, system: str, codes: str, level: str = "MTM100") -> tuple[int, dict]:
    status, body = send(server, "POST", "/api/codes/evaluate", {"system": system, "codes": codes, "pace_level": level})
    return status, json.loads(body)


def seconds(minutes: str) -> Decimal:
    return Decimal(minutes) * 60


def test_kt08_a_general_move_row(loaded) -> None:
    status, answer = evaluate(loaded, "BasicMOST", "A1 B0 G1 A16 B6 P1 A16")
    assert status == 200
    assert (answer["index_sum"], answer["tmu_per_index"], answer["tmu_sum"]) == ("41", "10", "410")
    assert answer["basic_min"] == "0.246"
    assert answer["model"] == {"name": "Test general move", "letters": GENERAL}
    assert answer["library"] == {"name": "Test MOST models", "version": "1"}


def test_kt08_at_bsi_100(loaded) -> None:
    # 410 TMU at 2,000 TMU per minute: 0.205 min (the time base, app/time_base.py).
    assert evaluate(loaded, "BasicMOST", "A1 B0 G1 A16 B6 P1 A16", "BSI100")[1]["basic_min"] == "0.205"


def test_kt09_a_controlled_move_row_is_4_32_seconds(loaded) -> None:
    status, answer = evaluate(loaded, "BasicMOST", "A1 B0 G1 M3 X0 I6 A1")
    assert status == 200
    assert (answer["index_sum"], answer["tmu_sum"], answer["basic_min"]) == ("12", "120", "0.072")
    assert seconds(answer["basic_min"]) == Decimal("4.32")


@pytest.mark.parametrize(("row", "total", "tmu", "minutes"), [
    ("A81 B6 G3 M16 X16 I16 A3", "141", "1410", "0.846"),
    ("A16 B3 G1 M16 X16 I16 A10", "78", "780", "0.468"),
])
def test_kt10_long_controlled_moves(loaded, row: str, total: str, tmu: str, minutes: str) -> None:
    answer = evaluate(loaded, "BasicMOST", row)[1]
    assert (answer["index_sum"], answer["tmu_sum"], answer["basic_min"]) == (total, tmu, minutes)


@pytest.mark.parametrize(("row", "index"), [("A101 B6 G3 M16 X16 I16 A3", "101"), ("A11 B0 G1 A16 B6 P1 A16", "11")])
def test_kt10_and_kt11_an_index_off_the_scale_is_refused_by_name(loaded, row: str, index: str) -> None:
    status, answer = evaluate(loaded, "BasicMOST", row)
    assert status == 422
    assert answer["errors"] == [f"A{index}: the index {index} is not on the index scale of the BasicMOST library "
                                "Test MOST models 1 (0, 1, 3, 6, 10, 16, 81)"]



@pytest.mark.parametrize(("row", "tmu"), [
    ("A1 B0 G1 A0 B0 P3 F3 A1 B0 P1 A0", "100"),
    ("(A1 B0 G1 A0 B0 P3 F3 A1 B0 P1 A0){4}", "400"),
    # 2 + (7 × 4) + 2 = 32: the bracket multiplies exactly what it encloses.
    ("A1 B0 G1 A0 B0 (P3 A1 F3){4} A1 B0 P1 A0", "320"),
])
def test_kt12_frequencies(loaded, row: str, tmu: str) -> None:
    status, answer = evaluate(loaded, "BasicMOST", row)
    assert status == 200
    assert answer["tmu_sum"] == tmu


def test_kt12_the_bracket_is_shown_with_its_sum_and_total(loaded) -> None:
    parts = evaluate(loaded, "BasicMOST", "A1 B0 G1 A0 B0 (P3 A1 F3){4} A1 B0 P1 A0")[1]["parts"]
    assert parts[5] == {"frequency": 4, "sum": 7, "total": 28,
                        "parts": [{"letter": "P", "index": 3}, {"letter": "A", "index": 1}, {"letter": "F", "index": 3}]}


@pytest.mark.parametrize(("row", "message"), [
    ("Z3 A1 B0", "Z: is not a parameter letter of any model in the BasicMOST library Test MOST models 1"),
    ("A1 B0 G1", "the row's letters A B G fit no model in the BasicMOST library Test MOST models 1"),
    ("A1 B0 G1 A0 B0 (P3 A1 F3) {4} A1 B0 P1 A0",
     "the bracket closed at character 25 has no frequency right after it: write it as ( ... ){4}"),
    ("(A1 B0 G1 A16 B6 P1 A16){0}", "{0}: the frequency must be a whole number from 1 to 999999"),
    ("(A1 B0 G1 A16 B6 P1 A16", "a bracket is opened and never closed"),
    ("A1 B0 G1 A16 B6 P1 A16){2}", "a bracket closes that was never opened"),
    ("A1 B0 G1 A16 B6 P1 A", "A: no index value: a BasicMOST code is one parameter letter and its index value, as in A16"),
    ("A1 B0 G1 A16 B6 P1 a16", "a16: a BasicMOST code is one parameter letter and its index value, as in A16"),
    ("A1 B0 G1 A016 B6 P1 A16",
     "A016: the index 016 has a leading zero: a BasicMOST code is one parameter letter and its index value, as in A16"),
])
def test_a_basicmost_row_is_refused_by_name(loaded, row: str, message: str) -> None:
    status, answer = evaluate(loaded, "BasicMOST", row)
    assert status == 422
    assert message in answer["errors"]


def test_kt13_a_code_is_worth_its_whole_number(loaded) -> None:
    status, answer = evaluate(loaded, "MODAPTS", "M2G1L1W50M2P0")
    assert status == 200
    assert [item["mods"] for item in answer["mods"]] == ["2", "1", "1", "50", "2", "0"]
    assert (answer["mods_sum"], answer["seconds_per_mod"], answer["seconds"]) == ("56", "0.129", "7.224")
    # W50 is 50 MODs, never its digits added (5): that would give 11.
    assert answer["mods_sum"] != "11"


def test_kt14_codes_with_and_without_spaces(loaded) -> None:
    answer = evaluate(loaded, "MODAPTS", "M3G3L3W43 M7P2")[1]
    assert (answer["mods_sum"], answer["seconds"]) == ("61", "7.869")


@pytest.mark.parametrize(("codes", "mods", "secs"), [("M3G1M2P2A4", "12", "1.548"), ("M3G1M2P2", "8", "1.032"),
                                                     ("M3G1M2P5A4", "15", "1.935")])
def test_kt15_mods_and_seconds(loaded, codes: str, mods: str, secs: str) -> None:
    answer = evaluate(loaded, "MODAPTS", codes)[1]
    assert (answer["mods_sum"], answer["seconds"]) == (mods, secs)


def test_kt15_twelve_mods_are_43_tmu(loaded) -> None:
    answer = evaluate(loaded, "MODAPTS", "M3G1M2P2A4")[1]
    assert answer["tmu_sum"] == "43"
    assert answer["basic_min"] == "0.0258"


def test_kt16_eighteen_mods_and_the_tmu_per_mod(loaded) -> None:
    answer = evaluate(loaded, "MODAPTS", "M7P2M7P2")[1]
    assert (answer["mods_sum"], answer["seconds"]) == ("18", "2.322")
    # 0.129 ÷ 0.036 = 43/12 TMU per MOD, 3.583 to three places; shown by the figure rule, TMU to 2 places.
    from app.modapts import TMU_PER_MOD
    assert TMU_PER_MOD == Fraction(43, 12)
    assert round(Decimal(43) / Decimal(12), 3) == Decimal("3.583")
    assert answer["tmu_per_mod"] == "3.58"
    assert (answer["seconds_per_tmu"], answer["tmu_sum"]) == ("0.036", "64.5")
    assert "2.15" not in json.dumps(answer)
    # A MOD rate with an allowance inside it (0.129 × 1.1) is never used.
    assert "0.1419" not in json.dumps(answer)


def test_a_modapts_step_and_an_mtm_step_at_the_same_tmu_give_the_same_minutes(loaded) -> None:
    # 12 MODs are 43 TMU: a library code of 43 TMU gives the same minutes at each pace level.
    assert send(loaded, "POST", "/api/libraries", raw=json.dumps({
        "system": "MTM-1", "name": "Test 43 TMU", "version": "1", "source": "Made up for the tests",
        "licence_holder": "Nobody: test values", "codes": [{"code": "T43", "tmu": 43, "description": "43 TMU"}]}
    ).encode())[0] == 201
    for level, minutes in (("MTM100", "0.0258"), ("BSI100", "0.0215")):
        assert evaluate(loaded, "MODAPTS", "M3G1M2P2A4", level)[1]["basic_min"] == minutes
        assert evaluate(loaded, "MTM-1", "T43", level)[1]["basic_min"] == minutes


def test_twelve_mods_are_exact_so_the_rounding_note_is_hidden(loaded) -> None:
    # 12 × 43/12 = 43 TMU and 0.0258 min: every figure shown ends, though 43/12 TMU per MOD does not.
    answer = evaluate(loaded, "MODAPTS", "M3G1M2P2A4")[1]
    assert (answer["tmu_sum"], answer["basic_min"], answer["inexact"]) == ("43", "0.0258", False)


def test_one_mod_is_rounded_so_the_rounding_note_is_shown(loaded) -> None:
    # 1 × 43/12 = 3.58333... TMU, 3.58; × 0.0006 = 0.00215 min, which ends. The TMU is rounded, so the note shows.
    answer = evaluate(loaded, "MODAPTS", "M1")[1]
    assert (answer["tmu_sum"], answer["basic_min"], answer["inexact"]) == ("3.58", "0.00215", True)


def test_a_figure_that_never_ends_is_shown_by_the_figure_rule(loaded) -> None:
    # 56 MODs: 56 × 43/12 = 200.666... TMU, 200.67; at BSI 100, 200.666... ÷ 2000 = 0.100333... min, 0.10033.
    answer = evaluate(loaded, "MODAPTS", "M2G1L1W50M2P0", "BSI100")[1]
    assert (answer["tmu_sum"], answer["basic_min"], answer["inexact"]) == ("200.67", "0.10033", True)
    assert evaluate(loaded, "MODAPTS", "M2G1L1W50M2P0")[1]["basic_min"] == "0.1204"


@pytest.mark.parametrize(("codes", "message"), [
    ("M2G1M9", "M9: not in the MODAPTS chart Test MODAPTS chart 1"),
    ("M2G", "G: no number: a MODAPTS code is capital letters and then a whole number with no leading zero, as in M2 or "
            "W50"),
    ("M2 2×G1", "2×: a MODAPTS code is capital letters and then a whole number with no leading zero, as in M2 or W50"),
    ("m3G1", "m3: a MODAPTS code is capital letters and then a whole number with no leading zero, as in M2 or W50"),
    ("M02G1", "M02: a MODAPTS code is capital letters and then a whole number with no leading zero, as in M2 or W50"),
    ("", "no codes: a step timed by MODAPTS needs its codes"),
])
def test_a_modapts_code_is_refused_by_name(loaded, codes: str, message: str) -> None:
    status, answer = evaluate(loaded, "MODAPTS", codes)
    assert status == 422
    assert message in answer["errors"]


def test_a_basicmost_and_a_modapts_step_save_with_the_backends_figures(loaded) -> None:
    most = {"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Place label", "kind": "manual",
            "predecessors": [], "method": "BasicMOST", "codes": "A1 B0 G1 A16 B6 P1 A16", "tmu": 1,
            "basic_time_min": 9, "time_basis": "per_piece", "source": "table"}
    mods = {**most, "op_id": "S20", "step": 20, "method": "MODAPTS", "codes": "M2G1L1W50M2P0"}
    status, saved = save(loaded, "most-tee", content("most-tee", [most, mods], "BSI100"), None)
    assert status == 201
    assert {key: saved["operations"][0][key] for key in ("tmu", "basic_time_min", "checked", "library")} == {
        "tmu": 410, "basic_time_min": 0.205, "checked": True, "library": {"name": "Test MOST models", "version": "1"}}
    assert {key: saved["operations"][1][key] for key in ("tmu", "basic_time_min", "checked", "library")} == {
        "tmu": 200.67, "basic_time_min": 0.10033, "checked": True,
        "library": {"name": "Test MODAPTS chart", "version": "1"}}
    status, body = send(loaded, "GET", "/api/products/most-tee/versions/1/minutes")
    assert status == 200
    coded = json.loads(body)["coded"]
    assert (coded["S10"]["agrees"], coded["S20"]["agrees"]) == (True, True)
    assert coded["S20"]["evaluation"]["mods_sum"] == "56"


def test_a_save_is_refused_naming_the_step(loaded) -> None:
    step = {"op_id": "S10", "step": 10, "phase": "assembly", "operation": "Place label", "kind": "manual",
            "predecessors": [], "method": "BasicMOST", "codes": "A1 B0 G1 A16 B6 A16", "tmu": 1,
            "basic_time_min": 9, "time_basis": "per_piece", "source": "table"}
    status, body = save(loaded, "most-refused", content("most-refused", [step]), None)
    assert status == 422
    assert body["errors"] == ["S10: the row's letters A B G A B A fit no model in the BasicMOST library "
                              "Test MOST models 1"]
    assert send(loaded, "GET", "/api/products/most-refused/versions")[0] == 404


def test_a_basicmost_library_lists_models_and_is_listed_with_their_count(loaded) -> None:
    listed = json.loads(send(loaded, "GET", "/api/libraries")[1])
    row = next(entry for entry in listed if entry["name"] == "Test MOST models")
    assert (row["system"], row["code_count"]) == ("BasicMOST", 4)
    row = next(entry for entry in listed if entry["name"] == "Test MODAPTS chart")
    assert (row["system"], row["code_count"]) == ("MODAPTS", len(CHART))


@pytest.mark.parametrize(("raw", "message"), [
    (most_library("Same letters", models={"One": GENERAL, "Two": GENERAL}), "model Two: has the same letters as model One"),
    (most_library("Bad letter", models={"One": ["A", "b"]}),
     "model One: letters must be a list of 1 to 100 parameter letters, each one capital letter from A to Z"),
    (most_library("No scale", scale=None),
     "index_scale: must be a list of 1 to 100 whole numbers from 0 to 999999"),
    (most_library("Fraction scale", scale=[0, 1.5]),
     "index_scale: must be a list of 1 to 100 whole numbers from 0 to 999999"),
    (most_library("Scale from 1", scale=[1, 3]), "index_scale: must start at 0"),
    (most_library("Repeated scale", scale=[0, 1, 1, 3]), "index_scale: 1 appears more than once"),
    (most_library("Falling scale", scale=[0, 6, 3]), "index_scale: must be in ascending order"),
    (chart("Bad chart", codes=["M2", "W"]), "code W: a MODAPTS code is capital letters and then a whole number, as in M2 "
                                            "or W50"),
    (chart("Leading zero", codes=["M02"]), "code M02: a MODAPTS code is capital letters and then a whole number, as in "
                                           "M2 or W50"),
    (json.dumps({"system": "MODAPTS", "name": "With TMU", "version": "1", "source": "s", "licence_holder": "l",
                 "codes": [{"code": "M2", "tmu": 5, "description": "d"}]}).encode(), "codes 1: tmu is not a field of a code"),
    (json.dumps({"system": "BasicMOST", "name": "With codes", "version": "1", "source": "s", "licence_holder": "l",
                 "codes": []}).encode(), "file: codes is not a field of a library"),
])
def test_a_library_for_basicmost_or_modapts_that_breaks_a_rule_is_refused(server, raw: bytes, message: str) -> None:
    status, body = send(server, "POST", "/api/libraries", raw=raw)
    assert status == 422
    assert message in json.loads(body)["errors"]


def test_the_scale_a_row_is_checked_against_is_the_newest_librarys(loaded) -> None:
    # Last in this file, since it loads newer BasicMOST libraries. The same row is on one library's scale and off the
    # next one's: the scale is the library's, not the app's.
    row = "A1 B0 G1 A16 B6 P1 A16"
    assert send(loaded, "POST", "/api/libraries", raw=most_library("Scale A", scale=[0, 1, 6, 16]))[0] == 201
    assert evaluate(loaded, "BasicMOST", row)[1]["tmu_sum"] == "410"
    assert send(loaded, "POST", "/api/libraries", raw=most_library("Scale B", scale=[0, 1, 6]))[0] == 201
    status, answer = evaluate(loaded, "BasicMOST", row)
    assert status == 422
    assert answer["errors"] == ["A16: the index 16 is not on the index scale of the BasicMOST library Scale B 1 (0, 1, 6)"]
