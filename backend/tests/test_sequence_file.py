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
    "nan-number.json": "the number NaN is not allowed",
    "null-basic-time.json": "S20: basic_time_min: None is not of type 'number'",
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
    on_disk = {"backend/app/sequence_file.py", "format/sequence-v1.schema.json"}
    on_disk |= {str(p.relative_to(REPO)) for p in (FORMAT_DIR / "examples").rglob("*.json")}
    assert sorted(listed) == sorted(on_disk), "run scripts/format-checksums.sh"
    for name, digest in listed.items():
        assert hashlib.sha256((REPO / name).read_bytes()).hexdigest() == digest, (
            f"{name} changed: run scripts/format-checksums.sh"
        )
