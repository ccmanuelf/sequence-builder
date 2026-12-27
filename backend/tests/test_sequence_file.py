"""Contract tests for the sequence file, format version 1.

The same example files sit in both repositories. Every valid example must load,
every invalid one must be refused with the message named here, and writing a
loaded file must give back the same text.
"""

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from app.sequence_file import (
    FORMAT_DIR,
    SCHEMA_PATH,
    SequenceFileError,
    read_sequence,
    read_sequence_file,
    write_sequence,
)

REPO = FORMAT_DIR.parent
VALID = sorted((FORMAT_DIR / "examples" / "valid").glob("*.json"))
INVALID = sorted((FORMAT_DIR / "examples" / "invalid").glob("*.json"))

# Each invalid example, and words its refusal must contain.
EXPECTED = {
    "bad-created-at.json": "created_at: 'not a date' is not a date and time",
    "blank-basic-time.json": "S20: basic_time_min: '' is not of type 'number'",
    "blank-product-name.json": "sequence.product_name: '   ' does not match",
    "client-field.json": "sequence: Additional properties are not allowed ('client' was unexpected)",
    "created-at-without-zone.json": "created_at: needs a time zone",
    "duplicate-op-id.json": "S20: op_id appears more than once",
    "duplicate-phase.json": "phases: key assembly appears more than once",
    "format-version-2.json": "format_version: 1 was expected",
    "huge-number.json": "the number 1e400 is too large",
    "loop-not-through-first.json": "predecessors form a loop",
    "material-unknown-step.json": "materials 1 (Needle thread: Thread item 1 (Color 1)): step S30 is not in this file",
    "nan-number.json": "the number NaN is not allowed",
    "null-basic-time.json": "S20: basic_time_min: None is not of type 'number'",
    "op-id-trailing-newline.json": "does not match",
    "basic-time-too-large.json": "S20: basic_time_min: 1e+308 is greater than the maximum of 10000",
    "own-predecessor.json": "S10: an operation cannot be its own predecessor",
    "predecessor-loop.json": "predecessors form a loop",
    "repeated-key.json": "the key basic_time_min appears twice in one object",
    "stored-sam-min.json": "S20: Additional properties are not allowed ('sam_min' was unexpected)",
    "unknown-phase.json": "S10: phase sewing is not in phases",
    "unknown-predecessor.json": "S20: predecessor S99 is not in this file",
    "whole-number-with-decimal.json": "sequence: version must be a whole number written without a decimal point",
}


def test_schema_is_a_valid_draft_2020_12_schema():
    Draft202012Validator.check_schema(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def test_there_is_at_least_one_valid_example():
    assert VALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_example_loads(path):
    data = read_sequence_file(path)
    assert data["format"] == "sequence"


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_writing_a_loaded_file_gives_back_the_same_text(path):
    text = path.read_text(encoding="utf-8")
    assert write_sequence(read_sequence(text)) == text


def test_every_invalid_example_has_an_expected_message():
    assert sorted(p.name for p in INVALID) == sorted(EXPECTED)


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_example_is_refused_with_its_message(path):
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(path)
    assert any(EXPECTED[path.name] in e for e in refused.value.errors), refused.value.errors


def test_the_loop_message_names_the_steps_in_the_loop():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(FORMAT_DIR / "examples" / "invalid" / "predecessor-loop.json")
    message = " ".join(refused.value.errors)
    for op_id in ("S10", "S20", "S30"):
        assert op_id in message


def test_a_loop_away_from_the_first_operation_is_named_without_it():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(FORMAT_DIR / "examples" / "invalid" / "loop-not-through-first.json")
    message = " ".join(refused.value.errors)
    assert "S25" in message and "S30" in message
    assert "S10" not in message


def test_a_shared_predecessor_is_not_a_loop():
    data = read_sequence_file(FORMAT_DIR / "examples" / "valid" / "product-2-v1-shared-predecessor.json")
    assert [op["op_id"] for op in data["operations"] if "S10" in op["predecessors"]] == ["S20", "S25"]


def _chain(count: int, closed: bool) -> dict:
    data = read_sequence_file(VALID[0])
    template = data["operations"][0]
    ops = []
    for i in range(count):
        op = dict(template, op_id=f"C{i}", step=i, predecessors=[f"C{i - 1}"] if i else [])
        ops.append(op)
    if closed:
        ops[0]["predecessors"] = [f"C{count - 1}"]
    data["operations"] = list(reversed(ops))
    return data


def test_a_long_chain_in_reverse_order_is_read():
    write_sequence(_chain(3000, closed=False))


def test_a_long_loop_is_refused_not_crashed():
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(_chain(3000, closed=True))
    assert "predecessors form a loop" in refused.value.errors[0]


def test_writing_refuses_a_number_that_is_not_finite():
    data = read_sequence_file(VALID[0])
    data["operations"][1]["basic_time_min"] = float("nan")
    with pytest.raises(SequenceFileError):
        write_sequence(data)
    data["operations"][1]["basic_time_min"] = float("inf")
    with pytest.raises(SequenceFileError):
        write_sequence(data)


def test_writing_refuses_data_the_reader_would_refuse():
    data = read_sequence_file(VALID[0])
    data["operations"][1]["allowed_minutes"] = 0.6
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert any("allowed_minutes" in e for e in refused.value.errors)


def test_text_that_is_not_json_is_refused_with_its_line():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence('{\n  "format": "sequence",\n}')
    assert "line 2" in refused.value.errors[0]


def test_format_files_match_their_checksums():
    listed = {}
    for line in (FORMAT_DIR / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name] = digest
    on_disk = {"backend/app/sequence_file.py", "backend/app/allowances.py", "format/sequence-v1.schema.json"}
    on_disk |= {str(p.relative_to(REPO)) for p in (FORMAT_DIR / "examples").rglob("*.json")}
    assert sorted(listed) == sorted(on_disk), "run scripts/format-checksums.sh"
    for name, digest in listed.items():
        assert hashlib.sha256((REPO / name).read_bytes()).hexdigest() == digest, (
            f"{name} changed: run scripts/format-checksums.sh"
        )


# Limits from the security audit (Dec 26): each case must end in a refusal
# with a message, never in a crash or an unbounded read.

from app.sequence_file import MAX_FILE_BYTES  # noqa: E402


def test_a_file_that_is_not_utf8_is_refused(tmp_path):
    path = tmp_path / "latin1.json"
    path.write_bytes(VALID[0].read_text(encoding="utf-8").replace("Product 1", "Producto ñ").encode("latin-1"))
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(path)
    assert "not UTF-8" in refused.value.errors[0]


def test_deep_nesting_is_refused_not_crashed():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence("[" * 100_000 + "]" * 100_000)
    assert "nested too deeply" in refused.value.errors[0]


@pytest.mark.parametrize("digits", [16, 5000])
def test_a_whole_number_with_too_many_digits_is_refused(digits):
    with pytest.raises(SequenceFileError) as refused:
        read_sequence('{"format_version": ' + "9" * digits + "}")
    assert f"has {digits} digits" in refused.value.errors[0]


def test_text_over_the_size_limit_is_refused_before_parsing(monkeypatch):
    import app.sequence_file as module

    def never(*_args, **_kwargs):
        raise AssertionError("parsed a file over the size limit")

    monkeypatch.setattr(module.json, "loads", never)
    with pytest.raises(SequenceFileError) as refused:
        read_sequence(" " * (MAX_FILE_BYTES + 1))
    assert "larger than 5 MB" in refused.value.errors[0]


def test_a_file_over_the_size_limit_is_refused_before_reading(tmp_path, monkeypatch):
    path = tmp_path / "big.json"
    path.write_bytes(b" " * (MAX_FILE_BYTES + 1))

    def never(*_args, **_kwargs):
        raise AssertionError("opened a file over the size limit")

    monkeypatch.setattr(Path, "open", never)
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(path)
    assert "larger than 5 MB" in refused.value.errors[0]


def test_an_integer_above_its_maximum_is_refused():
    data = read_sequence_file(VALID[0])
    data["sequence"]["version"] = 1_000_001
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert any("1000001 is greater than the maximum of 1000000" in e for e in refused.value.errors)


def test_more_than_ten_thousand_operations_is_refused():
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(_chain(10_001, closed=False))
    assert refused.value.errors == ["operations: has more than 10000 items"]


def test_the_read_stays_bounded_when_the_size_on_disk_is_wrong(tmp_path, monkeypatch):
    # A pipe or a growing file can report a small size; the read itself must stop.
    path = tmp_path / "grows.json"
    path.write_bytes(b" " * (MAX_FILE_BYTES + 10))
    real_stat = Path.stat
    monkeypatch.setattr(Path, "stat", lambda self, **kw: type("S", (), {"st_size": 0})() if self == path else real_stat(self, **kw))
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(path)
    assert "larger than 5 MB" in refused.value.errors[0]


def test_many_mixed_predecessors_are_refused_quickly():
    import time

    data = read_sequence_file(VALID[0])
    data["operations"][1]["predecessors"] = ["a"] + list(range(8000))
    start = time.perf_counter()
    with pytest.raises(SequenceFileError):
        write_sequence(data)
    assert time.perf_counter() - start < 2.0


def test_a_predecessor_listed_twice_is_refused():
    data = read_sequence_file(VALID[0])
    data["operations"][1]["predecessors"] = ["S10", "S10"]
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert "S20: a predecessor is listed more than once" in refused.value.errors


def test_text_with_a_lone_surrogate_is_refused():
    text = VALID[0].read_text(encoding="utf-8").replace("Product 1", "Product \\ud800")
    with pytest.raises(SequenceFileError) as refused:
        read_sequence(text)
    assert "not valid Unicode" in refused.value.errors[0]
    with pytest.raises(SequenceFileError):
        read_sequence('"\ud800"')


def test_input_that_is_not_text_is_refused():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence(VALID[0].read_bytes())
    assert "expected text" in refused.value.errors[0]


@pytest.mark.parametrize("make", ["missing", "directory"])
def test_a_path_that_cannot_be_read_is_refused(tmp_path, make):
    path = tmp_path / "x.json"
    if make == "directory":
        path.mkdir()
    with pytest.raises(SequenceFileError) as refused:
        read_sequence_file(path)
    assert "cannot be read" in refused.value.errors[0]


def test_the_list_of_problems_is_capped():
    data = read_sequence_file(VALID[0])
    data["operations"] = [dict(op, step="x", kind="y", method="z") for op in data["operations"] * 30]
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert len(refused.value.errors) == 51
    assert refused.value.errors[-1].startswith("and ")


def test_a_huge_decimal_number_is_named_briefly():
    with pytest.raises(SequenceFileError) as refused:
        read_sequence('{"a": 1' + "0" * 5000 + '.5}')
    assert len(refused.value.errors[0]) < 80


# Limits from the second security audit (Dec 26, ALB-SAM): long ids, raw values in
# messages, ids ending in a line break, and numbers with no maximum.

import app.sequence_file as reader_module  # noqa: E402


def test_an_op_id_longer_than_64_characters_is_refused():
    data = read_sequence_file(VALID[0])
    data["operations"][0]["op_id"] = "S" * 65
    data["operations"][1]["predecessors"] = ["S" * 65]
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert any("is longer than 64 characters" in e for e in refused.value.errors)


def test_rule_errors_stop_just_past_the_cap():
    data = _chain(3000, closed=False)
    for op in data["operations"]:
        op["predecessors"] = ["X" * 64]
    errors = reader_module._rule_errors(data)
    assert len(errors) == reader_module.MAX_ERRORS + 1


def test_the_message_list_stays_small_for_many_long_ids():
    data = _chain(3000, closed=False)
    for i, op in enumerate(data["operations"]):
        op["op_id"] = f"{i:02000d}"
        op["predecessors"] = ["Y" * 2000]
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert sum(len(e) for e in refused.value.errors) < 20_000


def test_values_in_messages_are_escaped_and_short():
    data = read_sequence_file(VALID[0])
    data["operations"][0]["phase"] = "sewing\n\x1b[31m" + "z" * 400
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    message = refused.value.errors[0]
    assert "\n" not in message and "\x1b" not in message
    assert len(message) < 120


def test_the_cap_holds_for_operations_without_predecessors():
    data = _chain(3000, closed=False)
    for op in data["operations"]:
        op["predecessors"] = []
        op["phase"] = "nowhere"
    assert len(reader_module._rule_errors(data)) == reader_module.MAX_ERRORS + 1


def test_the_cap_holds_for_many_bad_characters():
    data = read_sequence_file(VALID[0])
    data["flags"] = ["\ud800"] * 5000
    assert len(reader_module._rule_errors(data)) == reader_module.MAX_ERRORS + 1


def test_a_time_of_1e308_is_refused():
    data = read_sequence_file(VALID[0])
    data["operations"][1]["basic_time_min"] = 1e308
    with pytest.raises(SequenceFileError):
        write_sequence(data)


@pytest.mark.parametrize("change", [
    lambda op: op.pop("calculator"),
    lambda op: op.update(method="typed"),
])
def test_a_step_names_its_calculator_exactly_when_its_method_is_calculator(change):
    data = json.loads((FORMAT_DIR / "examples" / "valid" / "product-5-v2-calculator-import.json").read_text())
    change(data["operations"][1])
    with pytest.raises(SequenceFileError) as refused:
        write_sequence(data)
    assert refused.value.errors == ["S20: a step names its calculator when, and only when, its method is calculator"]
