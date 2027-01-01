"""The front door's backend, through the real wiring: HTTP to the API, the API to SQLite (SPEC S1, AC8, D4).

The sample sequences load in one request on an empty install, each as its product's version 1, released, built from
the starter library's study steps; their allowed minutes at the default allowances sum to the totals the two studies
publish: 6.840 SMV, to 3 places (Rahman, Baten, Hoque and Mahmud 2023, IJIM 17(3),
https://journal.ump.edu.my/ijim/article/download/8955/2955), and 16.08 SMV summed, to 2 places (Aziz and Parvin 2019,
JES 10(2), https://www2.kuet.ac.bd/JES/images/files/v102/02_JES_225_21-10-2019.pdf), both retrieved 2026-12-26 (SPEC ›
Known-answer checks). The released route offers each product's newest released version, and the minutes route names
the slowest steps per piece.
"""

import http.client
import json
from decimal import ROUND_HALF_UP, Decimal

from app import builtin_lists, samples, sequence_file


def call(server: tuple[str, int], method: str, path: str, body: object = None) -> tuple[int, object]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        payload = None if body is None else json.dumps(body)
        headers = {} if body is None else {"content-type": "application/json"}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        text = response.read().decode()
        return response.status, (json.loads(text) if text else None)
    finally:
        connection.close()


def places(text: str, n: int) -> Decimal:
    return Decimal(text).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)


def content(key: str, status: str, allowed: list[tuple[str, float, str]]) -> dict:
    """A version whose steps are manual, typed, 0% allowances, so each step's allowed minutes are its basic minutes."""
    return {
        "sequence": {"key": key, "product_name": f"Product {key}", "status": status},
        "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                     "allowance_form": "add-on", "personal_fatigue_percent": 0, "machine_delay_percent": 0,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": [{"op_id": op_id, "step": (i + 1) * 10, "phase": "assembly", "operation": f"Step {op_id}",
                        "kind": "manual", "predecessors": [], "method": "typed", "basic_time_min": minutes,
                        "time_basis": basis, "source": "entered"}
                       for i, (op_id, minutes, basis) in enumerate(allowed)],
    }


def released_version(server: tuple[str, int], key: str, steps: list[tuple[str, float, str]]) -> None:
    """A new product saved as version 1, a draft, then released through the release route, the one way a save is
    released (app/access.py)."""
    assert call(server, "POST", f"/api/products/{key}/versions",
                {"based_on_version": None, "content": content(key, "draft", steps)})[0] == 201
    assert call(server, "POST", f"/api/products/{key}/versions/1/release")[0] == 200


def test_the_front_door_offers_nothing_on_an_empty_install(server: tuple[str, int]) -> None:
    status, released = call(server, "GET", "/api/released")
    assert status == 200
    assert released == []


def test_the_samples_load_in_one_request_released_and_sum_to_the_published_totals(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/samples")
    assert status == 201
    assert answer == {"loaded": ["sample-basic-t-shirt", "sample-placket-t-shirt"], "present": []}
    status, released = call(server, "GET", "/api/released")
    assert status == 200
    assert [(row["key"], row["version"], row["category"]) for row in released] == [
        ("sample-basic-t-shirt", 1, "Sample"), ("sample-placket-t-shirt", 1, "Sample")]
    for key, study, count, n, total in (("sample-basic-t-shirt", "rahman-2023", 19, 3, "6.840"),
                                        ("sample-placket-t-shirt", "aziz-parvin-2019", 31, 2, "16.08")):
        status, file = call(server, "GET", f"/api/products/{key}/versions/1")
        assert status == 200
        assert file["sequence"]["status"] == "released"
        cited = next(s for s in builtin_lists.STUDIES if s["key"] == study)
        assert cited["url"] in file["sequence"]["note"]
        ops = file["operations"]
        assert len(ops) == count
        assert {op["method"] for op in ops} == {"estimate"}
        assert {op["notes"] for op in ops} == {f"Starter step: {cited['short']}, estimate"}
        steps = [s for s in builtin_lists.SEED[builtin_lists.STARTER]["steps"] if s["study"] == study]
        assert [op["operation"] for op in ops] == [s["en"] for s in steps]
        status, minutes = call(server, "GET", f"/api/products/{key}/versions/1/minutes")
        assert status == 200
        assert places(minutes["per_piece_total"]["allowed_min"], n) == Decimal(total)


def test_loading_the_samples_again_changes_nothing(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/samples")
    assert status == 200
    assert answer == {"loaded": [], "present": list(samples.KEYS)}
    status, versions = call(server, "GET", "/api/products/sample-basic-t-shirt/versions")
    assert status == 200
    assert [row["version"] for row in versions] == [1]


# The owner's build-order tables (2027-01-01, "By build order, correct."): step <- its predecessor steps. A step not
# listed has none. Written by step number, apart from samples.LINKS (keyed by starter step), so either alone fails here.
BUILD_ORDER = {
    "sample-basic-t-shirt": {20: [10], 30: [20], 40: [30], 60: [50], 70: [40, 60], 80: [70], 90: [80], 100: [90],
                             110: [100], 120: [110], 130: [120], 140: [130], 150: [140], 160: [150], 170: [140],
                             180: [170], 190: [160, 180]},
    "sample-placket-t-shirt": {20: [10], 30: [20], 40: [30], 70: [50, 60], 80: [70], 90: [80], 100: [90], 110: [40],
                               130: [120], 140: [100], 150: [140], 160: [150], 170: [160], 180: [110, 130, 170],
                               190: [180], 200: [190], 210: [200], 230: [210, 220], 240: [230], 250: [240],
                               260: [250], 270: [250], 280: [260, 270], 290: [280], 300: [290], 310: [300]},
}


def test_the_samples_link_their_steps_by_build_order_marked_an_estimate(server: tuple[str, int]) -> None:
    # Load the samples first, so this test stands alone (a second load changes nothing).
    status, answer = call(server, "POST", "/api/samples")
    assert (status, sorted(answer["loaded"] + answer["present"])) in (
        (201, ["sample-basic-t-shirt", "sample-placket-t-shirt"]), (200, ["sample-basic-t-shirt", "sample-placket-t-shirt"]))
    # 19 links over 17 linked steps (2 start alone) in the basic sample; 31 over 26 (5 alone) in the placket sample.
    for key, links, linked, alone in (("sample-basic-t-shirt", 19, 17, 2), ("sample-placket-t-shirt", 31, 26, 5)):
        host, port = server
        connection = http.client.HTTPConnection(host, port, timeout=10)
        try:
            connection.request("GET", f"/api/products/{key}/versions/1/file")
            response = connection.getresponse()
            text = response.read().decode("utf-8")
            assert response.status == 200
        finally:
            connection.close()
        file = sequence_file.read_sequence(text)  # the format's own reader: ids exist, no loops
        ops = file["operations"]
        step_of = {op["op_id"]: op["step"] for op in ops}
        position = {op["op_id"]: i for i, op in enumerate(ops)}
        shown = {op["step"]: [step_of[p] for p in op["predecessors"]] for op in ops if op["predecessors"]}
        assert shown == BUILD_ORDER[key]
        assert all(position[p] < position[op["op_id"]] for op in ops for p in op["predecessors"])
        assert (sum(len(op["predecessors"]) for op in ops), len(shown), len(ops) - len(shown)) == (links, linked, alone)
        assert ("Step links are an estimate of standard build order; the study gives the operation order and SMV only."
                in file["sequence"]["note"])


def test_the_front_door_offers_the_newest_released_version_and_no_draft_only_product(server: tuple[str, int]) -> None:
    steps = [("S10", 0.5, "per_piece")]
    assert call(server, "POST", "/api/products/only-drafts/versions",
                {"based_on_version": None, "content": content("only-drafts", "draft", steps)})[0] == 201
    released_version(server, "mixed-status", steps)
    assert call(server, "POST", "/api/products/mixed-status/versions",
                {"based_on_version": 1, "content": content("mixed-status", "draft", steps)})[0] == 201
    status, released = call(server, "GET", "/api/released")
    assert status == 200
    assert {row["key"]: row["version"] for row in released} == {
        "mixed-status": 1, "sample-basic-t-shirt": 1, "sample-placket-t-shirt": 1}


def test_the_three_slowest_steps_per_piece_are_named(server: tuple[str, int]) -> None:
    steps = [("A", 0.2, "per_piece"), ("B", 0.5, "per_piece"), ("C", 0.4, "per_piece"), ("D", 0.1, "per_piece"),
             ("E", 0.3, "per_piece"), ("F", 9, "per_bundle")]
    released_version(server, "slowest", steps)
    status, minutes = call(server, "GET", "/api/products/slowest/versions/1/minutes")
    assert status == 200
    # The step per bundle, the largest figure, is left out: its minutes are per bundle.
    assert minutes["slowest"] == ["B", "C", "E"]


def test_a_tie_at_the_cut_marks_every_step_in_it(server: tuple[str, int]) -> None:
    steps = [("A", 0.3, "per_piece"), ("B", 0.5, "per_piece"), ("C", 0.3, "per_piece"), ("D", 0.4, "per_piece"),
             ("E", 0.1, "per_piece")]
    released_version(server, "tied", steps)
    status, minutes = call(server, "GET", "/api/products/tied/versions/1/minutes")
    assert status == 200
    assert minutes["slowest"] == ["A", "B", "C", "D"]


def test_the_basic_samples_slowest_steps_are_its_three_largest_smvs(server: tuple[str, int]) -> None:
    status, answer = call(server, "POST", "/api/samples")
    assert (status, sorted(answer["loaded"] + answer["present"])) in (
        (201, ["sample-basic-t-shirt", "sample-placket-t-shirt"]), (200, ["sample-basic-t-shirt", "sample-placket-t-shirt"]))
    status, minutes = call(server, "GET", "/api/products/sample-basic-t-shirt/versions/1/minutes")
    assert status == 200
    # Sew the side seams 0.764, attach the neck rib 0.523, join sleeves to the body 0.470 (the study's SMVs).
    assert minutes["slowest"] == ["S70", "S110", "S120"]
