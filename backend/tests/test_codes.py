"""A step's codes, read and worked out (app/codes.py), and a library file, checked (app/libraries.py).

KT-17, KT-18 and KT-19 are sum and multiple checks on test libraries: their codes and TMU figures are made up here to
test the arithmetic, and are not a time-system table the app ships (it ships none).
"""

import json
from decimal import Decimal

import pytest

from app.codes import CodeError, evaluate, parse, recompute
from app.libraries import LibraryError, lookup, read_library
from app.sequence_file import SequenceFileError


def library(system: str = "MTM-SD", entries: dict[str, float | int] | None = None, **fields: object) -> dict:
    entries = entries if entries is not None else {"APA": 10.6, "APB": 16.2, "G2": 5.6}
    return {"system": system, "name": "Test library", "version": "1", "source": "Made up for the tests",
            "licence_holder": "Nobody: test values", **fields,
            "codes": [{"code": code, "tmu": tmu, "description": f"Test code {code}"} for code, tmu in entries.items()]}


def loaded(data: dict) -> dict:
    """The library as codes.evaluate takes it, after the same check a loaded file passes."""
    checked = read_library(json.dumps(data).encode())
    return {"name": checked["name"], "version": checked["version"], "codes": lookup(checked)}


TEST = loaded(library())


def tmu(codes: str, lib: dict = TEST, system: str = "MTM-SD") -> Decimal:
    return Decimal(evaluate(system, codes, "MTM100", lib)["tmu_sum"])


def test_kt17_apb_minus_apa_is_g2() -> None:
    # KT-17, on a test library holding APA 10.6, APB 16.2 and G2 5.6 TMU: 16.2 − 10.6 = 5.6, exact.
    assert tmu("APB") - tmu("APA") == tmu("G2") == Decimal("5.6")


def test_kt18_four_codes_add_up_to_their_sum() -> None:
    # KT-18, on a test library of four codes of 12.80, 5.60, 10.60 and 3.50 TMU: their sum is 32.50, exact.
    four = loaded(library(entries={"C1": 12.80, "C2": 5.60, "C3": 10.60, "C4": 3.50}))
    answer = evaluate("MTM-1", "C1 C2 C3 C4", "MTM100", four)
    assert Decimal(answer["tmu_sum"]) == Decimal("32.50")
    assert [item["tmu"] for item in answer["codes"]] == ["12.8", "5.6", "10.6", "3.5"]


@pytest.mark.parametrize(("base", "doubled", "fivefold"), [(85, "170", "425"), (84.8, "169.6", "424.0")])
def test_kt19_a_base_element_counted_two_and_five_times(base: float, doubled: str, fivefold: str) -> None:
    # KT-19: a base element of 85 TMU at 2× and 5× gives 170 and 425; of 84.8, 169.6 and 424.0. Exact.
    lib = loaded(library(system="MTM-2", entries={"BE": base}))
    for counted, expected in (("2×BE", doubled), ("5xBE", fivefold)):
        answer = evaluate("MTM-2", counted, "MTM100", lib)
        assert Decimal(answer["tmu_sum"]) == Decimal(expected)
        assert answer["codes"][0]["count"] == int(counted[0])


def test_basic_minutes_at_both_pace_levels() -> None:
    # KT-05's 311 TMU as codes (2 × 5.6 + 299.8, made up): 0.1866 min at MTM100 and 0.1555 at BSI 100 (Scott-Grant,
    # SPEC Known-answer checks).
    lib = loaded(library(entries={"KA": 5.6, "KB": 299.8}))
    mtm = evaluate("MTM-SD", "2×KA KB", "MTM100", lib)
    bsi = evaluate("MTM-SD", "2×KA KB", "BSI100", lib)
    assert (mtm["tmu_sum"], mtm["minutes_per_tmu"], mtm["basic_min"]) == ("311", "0.0006", "0.1866")
    assert (bsi["tmu_sum"], bsi["minutes_per_tmu"], bsi["basic_min"]) == ("311", "0.0005", "0.1555")


def test_codes_are_separated_by_spaces_and_keep_their_order() -> None:
    assert parse("  APB 3×G2\tAPA\n2xAPB ") == [(1, "APB"), (3, "G2"), (1, "APA"), (2, "APB")]


@pytest.mark.parametrize(("codes", "words"), [
    ("APX", "APX: not in the MTM-SD library Test library 1"),
    ("AP", "AP: not in the MTM-SD library Test library 1"),
    ("A", "A: not in the MTM-SD library Test library 1"),
    ("apa", "apa: not in the MTM-SD library Test library 1"),
    ("APAB", "APAB: not in the MTM-SD library Test library 1"),
])
def test_a_code_not_in_the_library_is_refused_by_its_whole_text(codes: str, words: str) -> None:
    # Never by its first letter, never as the start of a longer code, never by a longer code's start.
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", codes, "MTM100", TEST)
    assert refused.value.errors == [words]


@pytest.mark.parametrize("codes", ["", "   ", "\n\t"])
def test_blank_codes_are_refused(codes: str) -> None:
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", codes, "MTM100", TEST)
    assert refused.value.errors == ["no codes: a step timed by a time system needs its codes"]


@pytest.mark.parametrize(("codes", "words"), [
    ("0×APA", "0×APA: the count 0 must be a whole number from 1 to 999999"),
    ("-1×APA", "-1×APA: the count -1 must be a whole number from 1 to 999999"),
    ("1.5×APA", "1.5×APA: the count 1.5 must be a whole number from 1 to 999999"),
    ("1,5xAPA", "1,5xAPA: the count 1,5 must be a whole number from 1 to 999999"),
    ("01×APA", "01×APA: the count 01 must be a whole number from 1 to 999999"),
    ("1000000×APA", "1000000×APA: the count 1000000 must be a whole number from 1 to 999999"),
    ("×APA", "×APA: no count before ×"),
    ("2×", "2×: no code after the count"),
])
def test_a_blank_or_malformed_count_is_refused(codes: str, words: str) -> None:
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", codes, "MTM100", TEST)
    assert refused.value.errors == [words]


def test_every_refused_code_is_named_and_no_figure_is_given() -> None:
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", "APA XX APB YY", "MTM100", TEST)
    assert [message.split(":")[0] for message in refused.value.errors] == ["XX", "YY"]


def test_no_library_loaded_for_the_system_gives_no_figure() -> None:
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-1", "APA", "MTM100", None)
    assert refused.value.errors == ["no MTM-1 library is loaded: load one first"]


@pytest.mark.parametrize(("system", "level"), [("MOST", "MTM100"), ("MTM-3", "MTM100"), ("MTM-SD", "BSI75")])
def test_a_system_or_level_outside_this_piece_gives_no_figure(system: str, level: str) -> None:
    with pytest.raises(CodeError):
        evaluate(system, "APA", level, TEST)


def test_a_refusal_for_codes_not_in_the_library_lists_them_once() -> None:
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", "NOPE APA 2×NOPE GONE", "MTM100", TEST)
    assert refused.value.missing == ["NOPE", "GONE"]
    with pytest.raises(CodeError) as refused:
        evaluate("MTM-SD", "1.5×APA", "MTM100", TEST)
    assert refused.value.missing == []


def content(*operations: dict, pace_level: str = "MTM100") -> dict:
    return {"settings": {"pace_level": pace_level}, "operations": list(operations)}


def test_recompute_replaces_what_the_page_sent() -> None:
    step = {"op_id": "S10", "method": "MTM-SD", "codes": "2×G2 APA", "tmu": 1, "basic_time_min": 99,
            "library": {"name": "Sent by the page", "version": "9"}}
    recompute(content(step), lambda _system: TEST)
    # 2 × 5.6 + 10.6 = 21.8 TMU; × 0.0006 = 0.01308 min; the library named is the one the codes were worked out with.
    assert (step["tmu"], step["basic_time_min"], step["checked"]) == (21.8, 0.01308, True)
    assert step["library"] == {"name": "Test library", "version": "1"}


def test_recompute_names_the_step_whose_code_is_refused_and_changes_nothing() -> None:
    good = {"op_id": "S10", "method": "MTM-SD", "codes": "APA", "basic_time_min": 1}
    bad = {"op_id": "S20", "method": "MTM-SD", "codes": "APA NOPE", "basic_time_min": 1}
    with pytest.raises(SequenceFileError) as refused:
        recompute(content(good, bad), lambda _system: TEST)
    assert refused.value.errors == ["S20: NOPE: not in the MTM-SD library Test library 1"]
    assert good == {"op_id": "S10", "method": "MTM-SD", "codes": "APA", "basic_time_min": 1}


def test_recompute_refuses_a_coded_step_without_codes_and_codes_on_another_method() -> None:
    with pytest.raises(SequenceFileError) as refused:
        recompute(content({"op_id": "S10", "method": "MTM-2", "basic_time_min": 1},
                          {"op_id": "S20", "method": "typed", "codes": "APA", "basic_time_min": 1},
                          {"op_id": "S30", "method": "typed", "basic_time_min": 1,
                           "library": {"name": "Test library", "version": "1"}}), lambda _s: TEST)
    assert refused.value.errors == ["S10: no codes: a step timed by MTM-2 needs its codes",
                                    "S20: codes are read only on a step timed by MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST, MODAPTS",
                                    "S30: a library is named only on a step timed by MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST, MODAPTS"]


def test_a_figure_no_float_holds_exactly_is_refused_not_rounded() -> None:
    lib = loaded(library(entries={"K1": 0.1234567890123456, "K2": 1234567.25}))
    step = {"op_id": "S10", "method": "MTM-SD", "codes": "K1 K2", "basic_time_min": 1}
    with pytest.raises(SequenceFileError) as refused:
        recompute(content(step), lambda _system: lib)
    assert refused.value.errors == ["S10: the TMU sum or the basic minutes have more digits than the file holds"]


# A library file is checked before it is stored.
@pytest.mark.parametrize(("change", "words"), [
    (lambda d: d["codes"].append(dict(d["codes"][0])), "code APA: appears more than once"),
    (lambda d: d["codes"][0].update(tmu=-1), "code APA: tmu -1 must be from 0 up to below 100000000"),
    (lambda d: d["codes"][0].update(tmu=100_000_000), "code APA: tmu 100000000 must be from 0 up to below 100000000"),
    (lambda d: d["codes"][0].update(tmu="10.6"), "code APA: tmu must be a number"),
    (lambda d: d["codes"][0].update(tmu=True), "code APA: tmu must be a number"),
    (lambda d: d.update(system="MTM-3"), "system: MTM-3 is not one of MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST, MODAPTS"),
    (lambda d: d["codes"][0].update(code="  "), "codes 1: code must be text, not blank, at most 64 characters"),
    (lambda d: d["codes"][0].update(code="A B"), "code A B: a code holds no space"),
    (lambda d: d["codes"][0].update(code="2xG"), "code 2xG: reads as a count and a code"),
    (lambda d: d["codes"][0].update(code="-xA"), "code -xA: reads as a count and a code"),
    (lambda d: d["codes"][0].update(code="+xA"), "code +xA: reads as a count and a code"),
    (lambda d: d["codes"][0].update(code=".xA"), "code .xA: reads as a count and a code"),
    (lambda d: d["codes"][0].update(code="×A"), "code ×A: reads as a count and a code"),
    (lambda d: d["codes"][0].update(code="0×A"), "code 0×A: reads as a count and a code"),
    (lambda d: d["codes"][0].update(description=""), "code APA: description must be text"),
    (lambda d: d.update(name=""), "name: must be text, not blank"),
    (lambda d: d.update(codes=[]), "codes: must be a list of 1 to 10000 codes"),
    (lambda d: d.update(owner="x"), "file: owner is not a field of a library"),
])
def test_a_library_that_breaks_a_rule_is_refused(change, words: str) -> None:
    data = library()
    change(data)
    with pytest.raises(LibraryError) as refused:
        read_library(json.dumps(data).encode())
    assert any(words in message for message in refused.value.errors), refused.value.errors


@pytest.mark.parametrize(("raw", "words"), [
    (b'{"tmu": NaN}', "the number NaN is not allowed"),
    (b'{"tmu": 1e400}', "is too large"),
    (b'{"name": "a", "name": "b"}', "the key name appears twice in one object"),
    (b"\xff", "not UTF-8 text"),
    (b"[", "not valid JSON"),
])
def test_a_library_file_that_is_not_strict_json_is_refused(raw: bytes, words: str) -> None:
    with pytest.raises(LibraryError) as refused:
        read_library(raw)
    assert words in refused.value.errors[0]


def test_codes_are_compared_by_their_whole_text_when_a_library_is_checked() -> None:
    # "AP" and "APA" are two codes: no prefix or first letter makes them the same.
    checked = read_library(json.dumps(library(entries={"AP": 1, "APA": 2, "A": 3})).encode())
    assert [entry["code"] for entry in checked["codes"]] == ["AP", "APA", "A"]


@pytest.mark.parametrize("code", ["-xA", "+xA", ".xA", ",xA", "2xG", "×A", "0×A", "1.5×A", "xA", "Ax2", "A×2", "X2"])
def test_a_library_takes_a_code_only_when_the_parser_reads_it_as_that_code(code: str) -> None:
    # One grammar for both: a code the library check takes is read by the codes parser as itself, counted once;
    # one it refuses is never read as a plain code.
    data = library(entries={code: 1})
    try:
        read_library(json.dumps(data).encode())
    except LibraryError:
        taken = False
    else:
        taken = True
    try:
        read = parse(code)
    except CodeError:
        read = None
    assert taken == (read == [(1, code)]), (code, taken, read)
