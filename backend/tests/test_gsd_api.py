"""The GSD sewing formula and its speed term, through the real wiring: HTTP to the API, the API to SQLite (SPEC S3,
Expectations).

Known answers K1 to K8 are worked from the formula in app/gsd.py, by hand, and labelled so: they are not figures
printed in a source. The formula's parts and their sources (public, retrieved 2026-12-10): Ren L., "Study on Standard
Time of Garment Sewing Based on GSD", ESSAEME 2016, Atlantis Press, pp. 87-92,
https://www.atlantis-press.com/article/25860186.pdf (burst form, guide and stop values, the high-speed factor above 445
cm/min); Thao P.T. et al., Computer Systems Science and Engineering 44(2), 2023,
https://cdn.techscience.cn/ueditor/files/csse/TSP_CSSE-44-2/TSP_CSSE_26502/TSP_CSSE_26502.pdf (guide and stop values,
the banded speed factor, Table 4); Sarkar P., Online Clothing Study,
https://www.onlineclothingstudy.com/2011/12/secret-behind-calculation-of-machine.html (0.0006 and 17 TMU for start and
stop). The banded speed term as the default: the owner's decision of Dec 26 (SPEC › Expectations).

Each check states its tolerance: "exact" compares the backend's decimal text (a figure whose decimal never ends is
already rounded by the figure rule, app/gsd.py); "2 places" or "5 places" rounds the
backend's figure half up to that many places; "±1e-9" is for an input that is itself a rounded float (K2's density).
"""

import http.client
import json
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.sequence_file import read_sequence


def send(server: tuple[str, int], method: str, path: str, body: object = None,
         raw: bytes | None = None) -> tuple[int, str]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        payload = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        headers = {"content-type": "application/json"} if payload is not None else {}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def sewing(rpm: float, density: float, unit: str) -> dict:
    return {"rpm": rpm, "stitches_per_length": density, "length_unit": unit}


def evaluate(server, codes: str, inputs: dict | None, speed_term: str = "banded_rpm",
             pace_level: str = "MTM100", system: str = "GSD") -> tuple[int, dict]:
    status, text = send(server, "POST", "/api/codes/evaluate", {
        "system": system, "codes": codes, "pace_level": pace_level, "speed_term": speed_term, "sewing": inputs})
    return status, json.loads(text)


def places(text: str, n: int) -> Decimal:
    return Decimal(text).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)


def burst(server, codes: str, inputs: dict, speed_term: str = "banded_rpm") -> dict:
    status, answer = evaluate(server, codes, inputs, speed_term)
    assert status == 200, answer
    return answer


def test_k1_a_seam_per_inch_banded_and_high_speed(server: tuple[str, int]) -> None:
    # K1, worked from the formula: 15 st/in, 2000 RPM, S4MA. MST = (15) ÷ ((2000) × (0.0006)) = 12.5; sewing term
    # before the speed term = (12.5) × (4) × (1.2) = 60. Banded (below 3000 RPM): (60) × (1.01) + 17 + 0 = 77.6 TMU.
    banded = burst(server, "S4MA", sewing(2000, 15, "in"))
    shown = banded["bursts"][0]
    assert shown["mst"] == "12.5"  # exact
    assert shown["speed"] == {"mode": "banded_rpm", "band_from": "0", "band_below": "3000", "factor": "1.01"}
    assert shown["sewing_term"] == "60.6"  # exact
    assert banded["tmu_sum"] == "77.6"  # exact
    assert banded["basic_min"] == "0.04656"  # exact: (77.6) × (0.0006)
    assert banded["inexact"] is False
    # The same burst at BSI 100: (77.6) × (0.0005) = 0.0388 min, exact.
    status, bsi = evaluate(server, "S4MA", sewing(2000, 15, "in"), pace_level="BSI100")
    assert status == 200 and bsi["basic_min"] == "0.0388"
    # High-speed factor: rate of feed = (2000) ÷ ((15) ÷ (2.54)) = 338.67 cm/min, not above 445, so S = 1: 77 TMU.
    fast = burst(server, "S4MA", sewing(2000, 15, "in"), "high_speed_factor")
    speed = fast["bursts"][0]["speed"]
    assert places(speed["rate_of_feed"], 1) == Decimal("338.7")  # 1 place
    assert speed["above_limit"] is False and speed["factor"] == "1"  # exact
    assert fast["bursts"][0]["sewing_term"] == "60"  # exact: the core, S = 1
    assert fast["tmu_sum"] == "77"  # exact
    # 617 is what the burst gives when 2000 RPM is read as 200: it must not appear.
    for answer in (banded, fast):
        assert "617" not in json.dumps(answer)


def test_k2_the_same_seam_in_cm_gives_the_same_sewing_term(server: tuple[str, int]) -> None:
    # K2, worked from the formula: the K1 seam in cm, 15 ÷ 2.54 st/cm and 10.16 cm, gives the same sewing term, 60 at
    # S = 1. Tolerance ±1e-9 TMU: the density sent is 15 ÷ 2.54 as a float, not the exact fraction.
    fast = burst(server, "S10.16MA", sewing(2000, 15 / 2.54, "cm"), "high_speed_factor")
    assert abs(Decimal(fast["bursts"][0]["sewing_term"]) - 60) < Decimal("1e-9")
    banded = burst(server, "S10.16MA", sewing(2000, 15 / 2.54, "cm"))
    assert abs(Decimal(banded["tmu_sum"]) - Decimal("77.6")) < Decimal("1e-9")


def test_k3_and_k4_inside_the_3000_to_5000_band(server: tuple[str, int]) -> None:
    # K3, worked from the formula: 12 st/in, 4250 RPM, S13.5LC. MST = (12) ÷ ((4250) × (0.0006)) = 4.70588...; banded
    # 1.03: (4.70588) × (13.5) × (1.1) × (1.03) + 17 + 20 = 108.98 TMU (2 places).
    banded = burst(server, "S13.5LC", sewing(4250, 12, "in"))
    assert banded["bursts"][0]["speed"]["factor"] == "1.03"
    assert places(banded["tmu_sum"], 2) == Decimal("108.98")
    assert banded["inexact"] is True
    # High-speed factor: rate of feed (4250) ÷ ((12) ÷ (2.54)) = 899.58 > 445; MST per cm = 1.85271;
    # S = (((4.5) − (1.85271))²) ÷ (100) + (1) = 1.07008 (5 places); 111.78 TMU (2 places).
    fast = burst(server, "S13.5LC", sewing(4250, 12, "in"), "high_speed_factor")
    assert fast["bursts"][0]["speed"]["above_limit"] is True
    assert places(fast["bursts"][0]["speed"]["factor"], 5) == Decimal("1.07008")
    assert places(fast["tmu_sum"], 2) == Decimal("111.78")
    # K4, the same setup, S2LC: (4.7059) × (2) × (1.1) × (S) + 37: banded S = 1.03 gives 47.66 (2 places); the
    # high-speed factor 1.07008 gives 48.08 (2 places).
    assert places(burst(server, "S2LC", sewing(4250, 12, "in"))["tmu_sum"], 2) == Decimal("47.66")
    assert places(burst(server, "S2LC", sewing(4250, 12, "in"), "high_speed_factor")["tmu_sum"], 2) == Decimal("48.08")


def test_k5_a_band_edge_belongs_to_the_band_above(server: tuple[str, int]) -> None:
    # K5, worked from the formula: 10 st/in at exactly 5000 RPM is in the 5000 to below 7000 band, 1.08.
    # S8MA: (32) × (1.08) + 17 = 51.56 (exact); S1.25MC: (5) × (1.08) + 37 = 42.4 (exact).
    first = burst(server, "S8MA", sewing(5000, 10, "in"))
    assert first["bursts"][0]["speed"] == {"mode": "banded_rpm", "band_from": "5000", "band_below": "7000",
                                           "factor": "1.08"}
    assert first["tmu_sum"] == "51.56"
    assert burst(server, "S1.25MC", sewing(5000, 10, "in"))["tmu_sum"] == "42.4"
    # The other edges: 2999.9 and 3000, 6999 and 7000.
    for rpm, factor in ((2999.9, "1.01"), (3000, "1.03"), (6999, "1.08"), (7000, "1.1")):
        assert burst(server, "S8MA", sewing(rpm, 10, "in"))["bursts"][0]["speed"]["factor"] == factor, rpm


def test_k6_high_speed_minutes_at_mtm100(server: tuple[str, int]) -> None:
    # K6, worked from the formula: 5 st/cm, 4500 RPM, S5LA, high-speed factor: 27.90 TMU (2 places) =
    # 0.01674 min (5 places) at MTM100; 0.167 (ten times the minutes) must not appear.
    first = burst(server, "S5LA", sewing(4500, 5, "cm"), "high_speed_factor")
    assert places(first["tmu_sum"], 2) == Decimal("27.90")
    assert places(first["basic_min"], 5) == Decimal("0.01674")
    assert not first["basic_min"].startswith("0.167")
    # 5 st/cm, 6500 RPM, S28LA: 60.58 TMU = 0.03635 min.
    second = burst(server, "S28LA", sewing(6500, 5, "cm"), "high_speed_factor")
    assert places(second["tmu_sum"], 2) == Decimal("60.58")
    assert places(second["basic_min"], 5) == Decimal("0.03635")


@pytest.mark.parametrize(("density", "rpm", "code", "tmu", "wrong"), [
    (3.5, 4000, "S28MA", "70.53", "91"),
    (6.0, 7500, "S17LB", "53.43", "58"),
    (4.0, 6250, "S51MB", "98.98", "96"),
])
def test_k7_high_speed_bursts(server: tuple[str, int], density: float, rpm: int, code: str, tmu: str,
                              wrong: str) -> None:
    # K7, worked from the formula, high-speed factor, 2 places; the wrong figure must not be the answer.
    answer = burst(server, code, sewing(rpm, density, "cm"), "high_speed_factor")
    assert places(answer["tmu_sum"], 2) == Decimal(tmu)
    assert places(answer["tmu_sum"], 0) != Decimal(wrong)


def test_k8_a_feed_of_444_is_not_above_445(server: tuple[str, int]) -> None:
    # K8, worked from the formula: 4.5 st/cm at 2000 RPM feeds 444.4 cm/min, not above 445, so S = 1, not 1.005625.
    speed = burst(server, "S1NA", sewing(2000, 4.5, "cm"), "high_speed_factor")["bursts"][0]["speed"]
    assert places(speed["rate_of_feed"], 1) == Decimal("444.4")
    assert speed["factor"] == "1"


# The figure rule (app/gsd.py, FIGURE_RULE), the app's rule decided with the owner on 2026-12-27: a figure whose
# decimal never ends is shown and stored rounded half up, minutes to 5 places and TMU to 2, from its exact value; one
# that ends shows every digit, trailing zeros dropped. These are the rule's own checks, exact text, not known answers.

def test_a_figure_that_never_ends_is_rounded_half_up_from_its_exact_value(server: tuple[str, int]) -> None:
    # K3's burst: MST = (12) ÷ ((4250) × (0.0006)) = 4.70588..., shown 4.71 (half up, not cut to 4.70).
    banded = burst(server, "S13.5LC", sewing(4250, 12, "in"))
    shown = banded["bursts"][0]
    assert shown["mst"] == "4.71"
    assert shown["sewing_term"] == "71.98"
    assert banded["tmu_sum"] == "108.98" and shown["tmu"] == "108.98" and shown["tmu_total"] == "108.98"
    assert banded["basic_min"] == "0.06539" and shown["minutes"] == "0.06539"
    assert banded["inexact"] is True
    # The speed term's other figures take 5 places; MST per cm is TMU per cm, 2 places.
    speed = burst(server, "S13.5LC", sewing(4250, 12, "in"), "high_speed_factor")["bursts"][0]["speed"]
    assert (speed["stitches_per_cm"], speed["rate_of_feed"], speed["mst_per_cm"], speed["factor"]) == (
        "4.72441", "899.58333", "1.85", "1.07008")


def test_a_figure_worked_from_one_that_was_rounded_uses_the_exact_value(server: tuple[str, int]) -> None:
    # 7 st/in, 2000 RPM, S7LB: the TMU, 71.3733..., never ends and is shown 71.37; its minutes, ((TMU) × (0.0006)) =
    # 0.0428195 exactly, end and show every digit. Worked from the rounded 71.37 they would read 0.042822.
    answer = burst(server, "S7LB", sewing(2000, 7, "in"))
    assert answer["tmu_sum"] == "71.37"
    assert answer["basic_min"] == "0.0428195"
    assert answer["basic_min"] != "0.042822"


def test_a_figure_that_ends_shows_every_digit_with_no_trailing_zeros(server: tuple[str, int]) -> None:
    # K1 (exact): no figure is padded to the rule's places.
    banded = burst(server, "S4MA", sewing(2000, 15, "in"))
    assert (banded["bursts"][0]["mst"], banded["tmu_sum"], banded["basic_min"]) == ("12.5", "77.6", "0.04656")
    fast = burst(server, "S4MA", sewing(2000, 15, "in"), "high_speed_factor")
    assert (fast["bursts"][0]["sewing_term"], fast["tmu_sum"], fast["basic_min"]) == ("60", "77", "0.0462")
    assert banded["inexact"] is False
    # Its rate of feed, (2000) ÷ ((15) ÷ (2.54)) = 338.666..., never ends: 5 places, and the answer says one was rounded.
    assert fast["bursts"][0]["speed"]["rate_of_feed"] == "338.66667" and fast["inexact"] is True


def test_a_save_stores_the_rounded_figures(server: tuple[str, int]) -> None:
    status, saved = save(server, "rounded-tee", content("rounded-tee", [
        gsd_step("S10", "S13.5LC", sewing(4250, 12, "in")), gsd_step("S20", "S7LB", sewing(2000, 7, "in"))]), None)
    assert status == 201, saved
    first, second = saved["operations"]
    assert (first["tmu"], first["basic_time_min"]) == (108.98, 0.06539)
    assert (second["tmu"], second["basic_time_min"]) == (71.37, 0.0428195)
    status, text = send(server, "GET", "/api/products/rounded-tee/versions/1/minutes")
    coded = json.loads(text)["coded"]
    assert coded["S10"]["agrees"] is True and coded["S20"]["agrees"] is True


@pytest.mark.parametrize(("rpm", "messages"), [
    (0.001, ["the TMU sum 484800034 is past the file's limit of 100000000 TMU",
             "the basic minutes 290880.0204 are past the file's limit of 10000 minutes"]),
    (0.01, ["the basic minutes 29088.0204 are past the file's limit of 10000 minutes"]),
])
def test_codes_past_the_files_limits_are_refused_naming_the_limit(server: tuple[str, int], rpm: float,
                                                                  messages: list[str]) -> None:
    # The file holds a step's TMU up to 100,000,000 and its basic minutes up to 10,000 (operation.tmu,
    # operation.basic_time_min); "S8MA S8MA" at 15 st/in is (2) × (242,400,017) TMU at 0.001 RPM.
    status, answer = evaluate(server, "S8MA S8MA", sewing(rpm, 15, "in"))
    assert status == 422
    assert answer["errors"] == messages


def test_a_count_and_a_library_code_add_to_the_bursts(server: tuple[str, int]) -> None:
    gsd_library = json.dumps({"system": "GSD", "name": "GSD test library", "version": "1", "source": "Made up",
                              "licence_holder": "Nobody: test values",
                              "codes": [{"code": "GX", "tmu": 10.5, "description": "Test code GX"}]}).encode()
    assert send(server, "POST", "/api/libraries", raw=gsd_library)[0] == 201
    answer = burst(server, "2×S4MA GX", sewing(2000, 15, "in"))
    # ((2) × (77.6)) + (10.5) = 165.7 TMU, exact; × 0.0006 = 0.09942 min.
    assert answer["tmu_sum"] == "165.7"
    assert answer["basic_min"] == "0.09942"
    assert answer["library"] == {"name": "GSD test library", "version": "1"}
    assert answer["bursts"][0]["tmu_total"] == "155.2"
    # A GSD library may not hold a code that reads as a sewing code.
    bad = gsd_library.replace(b'"GX"', b'"S8MA"').replace(b'"1"', b'"2"', 1)
    status, text = send(server, "POST", "/api/libraries", raw=bad)
    assert status == 422
    assert json.loads(text)["errors"] == ["code S8MA: reads as a sewing code (S8MA)"]


@pytest.mark.parametrize(("codes", "inputs", "message"), [
    ("S8XA", sewing(2000, 15, "in"), "S8XA: the guide X is not N, L, M or H"),
    ("S8MD", sewing(2000, 15, "in"), "S8MD: the stop D is not A, B or C"),
    ("S0MA", sewing(2000, 15, "in"), "S0MA: the length must be above 0"),
    ("SMA", sewing(2000, 15, "in"), "SMA: no length: a sewing code is S, its length, a guide letter (N, L, M or H) "
                                    "and a stop letter (A, B or C), as in S8MA"),
    ("S1,5MA", sewing(2000, 15, "in"), "S1,5MA: the length 1,5 must be a number above 0 written with a point, as in 1.25"),
    ("S8MA", sewing(0, 15, "in"), "RPM 0 must be above 0"),
    ("S8MA", sewing(-5, 15, "in"), "RPM -5 must be above 0"),
    ("S8MA", sewing(2000, 0, "in"), "the stitch density 0 must be above 0"),
    ("S8MA", {"rpm": 2000, "stitches_per_length": 15}, "a sewing code needs the step's length unit: stitches per inch "
                                                       "with inches (in), or stitches per cm with cm"),
    ("S8MA", {"stitches_per_length": 15, "length_unit": "in"}, "a sewing code needs the step's RPM"),
    ("S8MA", {"rpm": 2000, "length_unit": "in"}, "a sewing code needs the step's stitch density"),
])
def test_a_sewing_code_is_refused_by_name(server: tuple[str, int], codes: str, inputs: dict, message: str) -> None:
    status, answer = evaluate(server, codes, inputs)
    assert status == 422
    assert answer["errors"] == [message]


def test_a_sewing_code_on_a_step_that_is_not_gsd_is_refused(server: tuple[str, int]) -> None:
    status, answer = evaluate(server, "S8MA", None, system="MTM-1")
    assert status == 422
    assert answer["errors"] == ["S8MA: a sewing code is read only on a GSD step"]


# Saving: the file stores the backend's figures, and the speed term setting moves them.

def gsd_step(op_id: str, codes: str, inputs: dict | None, method: str = "GSD") -> dict:
    step = {"op_id": op_id, "step": 10, "phase": "assembly", "operation": "Sew side seam", "kind": "machine_held",
            "predecessors": [], "method": method, "codes": codes, "tmu": 1, "basic_time_min": 9,
            "time_basis": "per_piece", "source": "table"}
    if inputs is not None:
        step["sewing"] = inputs
    return step


def content(key: str, operations: list[dict], speed_term: str = "banded_rpm") -> dict:
    return {
        "sequence": {"key": key, "product_name": "Sewn tee", "status": "draft", "note": "Sewn"},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": speed_term,
                     "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": operations,
    }


def save(server, key: str, body: dict, based_on: int | None) -> tuple[int, dict]:
    status, text = send(server, "POST", f"/api/products/{key}/versions", {"based_on_version": based_on, "content": body})
    return status, json.loads(text)


def test_a_save_stores_the_burst_and_the_next_version_moves_with_the_speed_term(server: tuple[str, int]) -> None:
    status, saved = save(server, "sewn-tee", content("sewn-tee", [gsd_step("S10", "S13.5LC", sewing(4250, 12, "in"))]),
                         None)
    assert status == 201, saved
    op = saved["operations"][0]
    assert places(str(op["tmu"]), 2) == Decimal("108.98")
    assert op["checked"] is True and "library" not in op
    assert op["sewing"] == sewing(4250, 12, "in")
    status, saved = save(server, "sewn-tee", content("sewn-tee", [gsd_step("S10", "S13.5LC", sewing(4250, 12, "in"))],
                                                     "high_speed_factor"), 1)
    assert status == 201, saved
    assert places(str(saved["operations"][0]["tmu"]), 2) == Decimal("111.78")
    status, text = send(server, "GET", "/api/products/sewn-tee/versions/2")
    assert read_sequence(text)["settings"]["speed_term"] == "high_speed_factor"
    status, text = send(server, "GET", "/api/products/sewn-tee/versions/2/minutes")
    assert status == 200
    entry = json.loads(text)["coded"]["S10"]
    assert entry["agrees"] is True
    assert entry["evaluation"]["bursts"][0]["speed"]["above_limit"] is True
    # Version 1 is unchanged.
    assert places(str(json.loads(send(server, "GET", "/api/products/sewn-tee/versions/1")[1])["operations"][0]["tmu"]),
                  2) == Decimal("108.98")


@pytest.mark.parametrize(("step", "message"), [
    (gsd_step("S10", "S8MA", None), "S10: a sewing code needs the step's RPM"),
    (gsd_step("S10", "S8MA", {"rpm": 2000, "stitches_per_length": 15}), "S10: a sewing code needs the step's length "
                                                                        "unit: stitches per inch with inches (in), "
                                                                        "or stitches per cm with cm"),
    (gsd_step("S10", "S8MA", sewing(2000, 15, "in"), method="MTM-SD"), "S10: sewing inputs are read only on a GSD step"),
])
def test_a_save_is_refused_naming_the_step(server: tuple[str, int], step: dict, message: str) -> None:
    status, answer = save(server, "refused-sewn", content("refused-sewn", [step]), None)
    assert status == 422
    assert message in answer["errors"]
