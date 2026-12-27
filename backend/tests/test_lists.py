"""The built-in lists and the starter step library through the real wiring: HTTP to the API, the API to SQLite, back.

SPEC › Expectations: built-in lists for machine types, stitch classes and phases per domain, all editable, and the
tool's own editable starter library, marked as estimates. SPEC D5 gives the phase lists; D4 the two sample studies,
whose published totals (6.840 SMV for 19 operations; 16.08 summed, 16.06 printed, for 31) are known answers.
"""

import copy
import hashlib
import http.client
import json
import re
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from app import builtin_lists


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


def newest(server: tuple[str, int], name: str) -> dict:
    status, rows = call(server, "GET", "/api/lists")
    assert status == 200
    return next(row for row in rows if row["name"] == name)


def save(server: tuple[str, int], name: str, content: object, based_on: int) -> tuple[int, object]:
    return call(server, "POST", f"/api/lists/{name}/versions", {"based_on_version": based_on, "content": content})


def errors(answer: object) -> list[str]:
    assert isinstance(answer, dict)
    return answer["errors"]


# SPEC D5, word for word, and the key each has in a sequence file: "cut-strip" is cut_strip, and the harness list's
# assembly is harness_assembly, so it never meets the sewing list's in one sequence.
D5 = {
    "phases_sewing": ["cutting", "prep", "fusing", "assembly", "attachment", "closure", "finishing", "hemming",
                      "labeling", "QC", "pressing", "packing"],
    "phases_harness": ["kitting", "cut-strip", "crimp", "route", "splice", "assembly", "test", "label", "pack"],
}
KEYS = {"cut-strip": "cut_strip", "QC": "qc"}


def test_version_1_of_each_list_is_the_apps_own(server: tuple[str, int]) -> None:
    status, rows = call(server, "GET", "/api/lists")
    assert status == 200
    assert [row["name"] for row in rows] == list(builtin_lists.NAMES)
    assert {row["version"] for row in rows} == {1}
    for name, phases in D5.items():
        expected = [KEYS.get(phase, phase) for phase in phases]
        if name == "phases_harness":
            expected[expected.index("assembly")] = "harness_assembly"
        assert [entry["key"] for entry in newest(server, name)["content"]["entries"]] == expected


def test_a_list_edit_saves_the_next_version_and_the_older_one_reads_back_unchanged(server: tuple[str, int]) -> None:
    first = newest(server, "machine_types")
    content = copy.deepcopy(first["content"])
    content["entries"] = [entry for entry in content["entries"] if entry["key"] != "bartack"]
    content["entries"][0]["en"] = "Lockstitch, one needle"
    content["entries"].append({"key": "blindstitch", "en": "Blindstitch", "es": "Puntada invisible"})
    status, saved = save(server, "machine_types", content, first["version"])
    assert status == 201
    assert saved["version"] == first["version"] + 1
    assert saved["based_on_version"] == first["version"]
    assert saved["content"] == content

    status, versions = call(server, "GET", "/api/lists/machine_types/versions")
    assert status == 200
    assert [row["version"] for row in versions] == [saved["version"], first["version"]]
    status, older = call(server, "GET", f"/api/lists/machine_types/versions/{first['version']}")
    assert status == 200
    assert older["content"] == first["content"]
    assert newest(server, "machine_types")["version"] == saved["version"]


def test_an_edit_on_an_older_version_is_refused(server: tuple[str, int]) -> None:
    latest = newest(server, "stitch_classes")
    status, _ = save(server, "stitch_classes", latest["content"], latest["version"])
    assert status == 201
    status, answer = save(server, "stitch_classes", latest["content"], latest["version"])
    assert status == 409
    assert "open it again" in answer["detail"]


def test_an_unknown_list_or_version_is_not_found(server: tuple[str, int]) -> None:
    assert call(server, "GET", "/api/lists/colours/versions")[0] == 404
    assert call(server, "GET", "/api/lists/machine_types/versions/99")[0] == 404
    assert save(server, "colours", {"entries": []}, 1)[0] == 404


def refusal(server: tuple[str, int], name: str, change) -> list[str]:
    latest = newest(server, name)
    content = copy.deepcopy(latest["content"])
    change(content)
    status, answer = save(server, name, content, latest["version"])
    assert status == 422
    assert newest(server, name)["version"] == latest["version"]
    return errors(answer)


def test_a_blank_repeated_or_long_entry_is_refused_by_name(server: tuple[str, int]) -> None:
    def blank(content: dict) -> None:
        content["entries"].append({"key": "press", "en": "Press", "es": "  "})
    assert refusal(server, "phases_sewing", blank) == ['"Press": the Spanish name is blank']

    def repeated(content: dict) -> None:
        content["entries"].append({"key": "prep_2", "en": "prep ", "es": "Preparar"})
    assert refusal(server, "phases_sewing", repeated) == ['"prep ": the English name appears twice in this list']

    def long(content: dict) -> None:
        content["entries"].append({"key": "long", "en": "L" * 201, "es": "Larga"})
    assert refusal(server, "phases_sewing", long) == [
        f'"{"L" * 40}...": the English name is longer than 200 characters']

    def same_key(content: dict) -> None:
        content["entries"].append({"key": "kitting", "en": "Kits", "es": "Kits"})
    assert refusal(server, "phases_sewing", same_key) == [
        '"Kits": its key "kitting" is in the other domain\'s phase list']


def test_a_starter_smv_blank_zero_or_below_is_refused_by_name(server: tuple[str, int]) -> None:
    for value, message in (("", "the SMV is blank"), (None, "the SMV is blank"),
                           (0, "the SMV must be more than 0"), (-0.1, "the SMV must be more than 0"),
                           ("abc", 'the SMV "abc" is not a number')):
        def change(content: dict, value=value) -> None:
            content["steps"][0]["smv"] = value
        assert refusal(server, "starter_steps", change) == [f'"Match front and back panels": {message}']


def test_a_step_that_claims_a_study_must_be_one_of_its_steps_with_the_printed_smv(server: tuple[str, int]) -> None:
    def changed_figure(content: dict) -> None:
        content["steps"][0]["published_smv"] = 0.1
    assert refusal(server, "starter_steps", changed_figure) == [
        '"Match front and back panels": is not a step of the study "rahman-2023" with the SMV it prints']

    def new_with_study(content: dict) -> None:
        content["steps"].append({"key": "x1", "study": "rahman-2023", "en": "Fold", "es": "Doblar", "phase": "prep",
                                 "machine_type": None, "machine_type_from": None, "kind": "manual",
                                 "smv": 0.2, "published_smv": 0.2})
    assert refusal(server, "starter_steps", new_with_study) == [
        '"Fold": is not a step of the study "rahman-2023" with the SMV it prints']


def test_a_starter_step_is_added_renamed_retimed_and_removed_as_the_next_version(server: tuple[str, int]) -> None:
    latest = newest(server, "starter_steps")
    content = copy.deepcopy(latest["content"])
    content["steps"][1]["en"] = "Join shoulders"
    content["steps"][1]["smv"] = 0.3
    removed = content["steps"].pop(2)
    content["steps"].append({"key": "own-1", "study": None, "en": "Fold the tee", "es": "Doblar la playera",
                             "phase": "packing", "machine_type": "manual_table", "machine_type_from": "estimate",
                             "kind": "manual", "smv": 0.25})
    status, saved = save(server, "starter_steps", content, latest["version"])
    assert status == 201
    assert saved["content"] == content
    # A retimed study step keeps the figure its study prints, so the page can say it was changed here.
    assert saved["content"]["steps"][1]["published_smv"] == 0.336
    rahman = next(study for study in saved["studies"] if study["key"] == "rahman-2023")
    assert (rahman["steps"], rahman["published_sum"]) == (18, str(Decimal("6.840") - Decimal(str(removed["smv"]))))
    status, first = call(server, "GET", "/api/lists/starter_steps/versions/1")
    assert status == 200
    assert first["content"] == builtin_lists.SEED["starter_steps"]


def test_each_studys_steps_sum_to_its_published_total(server: tuple[str, int]) -> None:
    status, first = call(server, "GET", "/api/lists/starter_steps/versions/1")
    assert status == 200
    steps = first["content"]["steps"]
    totals = {}
    for step in steps:
        assert step["smv"] == step["published_smv"]
        totals.setdefault(step["study"], []).append(Decimal(str(step["smv"])))
    # Rahman et al. (2023), 19 operations, 6.840 SMV printed; Aziz and Parvin (2019), 31 operations summing to 16.08,
    # printed as 16.06 (SPEC › Known-answer checks).
    assert {study: (len(values), sum(values)) for study, values in totals.items()} == {
        "rahman-2023": (19, Decimal("6.840")), "aziz-parvin-2019": (31, Decimal("16.08"))}
    shown = {study["key"]: (study["operations"], study["published_sum"], study["printed_total"])
             for study in first["studies"]}
    assert shown == {"rahman-2023": (19, "6.840", "6.840"), "aziz-parvin-2019": (31, "16.08", "16.06")}


# The client and factory names the two studies give, as SHA-256 digests of each lower-case word, so the names are
# not published here: the second study names the factory it was done in and its town; the first names none.
DENIED = {
    "f803c5550fc464a3362373275c121cdc382d062dbddaa89ff883e9287eb9c723",
    "063f10b2faf2fdf64d8127d09be27bc0330268358d74f9907b7e53883447b589",
}


def words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.casefold())


def flagged(names: list[str], denied: set[str]) -> list[str]:
    return [name for name in names if any(hashlib.sha256(word.encode()).hexdigest() in denied for word in words(name))]


def test_no_step_or_entry_name_carries_a_client_or_factory_word_from_the_studies(server: tuple[str, int]) -> None:
    status, rows = call(server, "GET", "/api/lists/starter_steps/versions/1")
    assert status == 200
    names = [step[language] for step in rows["content"]["steps"] for language in ("en", "es")]
    for name in builtin_lists.ENTRY_LISTS:
        names += [entry[language] for entry in builtin_lists.SEED[name]["entries"] for language in ("en", "es")]
    assert len(names) == 2 * (50 + sum(len(builtin_lists.SEED[n]["entries"]) for n in builtin_lists.ENTRY_LISTS))
    assert flagged(names, DENIED) == []


# The page's words, the README and the lists' own source carry none of those words either.
REPO = Path(__file__).resolve().parents[2]
SCANNED = [REPO / "frontend" / "src" / "locales" / "en.json", REPO / "frontend" / "src" / "locales" / "es.json",
           REPO / "README.md", REPO / "backend" / "app" / "builtin_lists.py"]


@pytest.mark.parametrize("path", SCANNED, ids=lambda path: path.name)
def test_no_locale_readme_or_list_source_line_carries_a_client_or_factory_word(path: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) > 0
    assert flagged(lines, DENIED) == []


def test_the_name_check_flags_a_denied_word() -> None:
    # The self-check, with a made-up word: a name holding it is flagged, in any case and beside punctuation.
    denied = {hashlib.sha256(b"acme").hexdigest()}
    assert flagged(["Sew the ACME label", "Hem (acme)", "Hem the sleeves"], denied) == ["Sew the ACME label", "Hem (acme)"]


def test_a_list_version_is_never_edited_removed_or_replaced(server: tuple[str, int], site: Path) -> None:
    db = sqlite3.connect(site.parent / "test.db")
    try:
        for statement, message in (
            ("UPDATE list_version SET content = '{}' WHERE name = 'phases_sewing'", "a saved list version is never edited"),
            ("DELETE FROM list_version WHERE name = 'phases_sewing'", "a saved list version is never removed"),
            ("INSERT INTO list_version (name, version, based_on_version, saved_at, content) "
             "VALUES ('phases_sewing', 1, NULL, 'now', '{}')", "a saved list version is never replaced"),
        ):
            with pytest.raises(sqlite3.IntegrityError, match=message):
                db.execute(statement)
    finally:
        db.close()


SEQUENCE = {
    "sequence": {"key": "tee-qc", "product_name": "Tee", "status": "draft"},
    "settings": {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
                 "personal_fatigue_percent": 15, "machine_delay_percent": 5, "figure_name": "SAM"},
    "phases": [{"key": "qc", "name": "QC"}],
    "operations": [{"op_id": "S10", "step": 10, "phase": "qc", "operation": "Check the tee", "kind": "manual",
                    "machine_tool": "Manual table", "predecessors": [], "method": "typed", "basic_time_min": 0.2,
                    "time_basis": "per_piece", "source": "entered"}],
}


def test_a_removed_entry_stays_on_the_saved_versions_that_use_it(server: tuple[str, int]) -> None:
    assert call(server, "POST", "/api/products/tee-qc/versions", {"based_on_version": None, "content": SEQUENCE})[0] == 201
    latest = newest(server, "phases_sewing")
    content = {"entries": [entry for entry in latest["content"]["entries"] if entry["key"] != "qc"]}
    assert save(server, "phases_sewing", content, latest["version"])[0] == 201
    status, saved = call(server, "GET", "/api/products/tee-qc/versions/1")
    assert status == 200
    assert saved["phases"] == [{"key": "qc", "name": "QC"}]
    assert saved["operations"][0]["machine_tool"] == "Manual table"
