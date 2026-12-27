"""Exports of a saved version, through the real wiring: HTTP to the API, the API to SQLite, and the file back
(app/exports.py).

Each export, CSV, XLSX and PDF, in English and Spanish, lists every step with its system or method and the version's
pace and allowance settings, and every figure in it equals the minutes route's for the same version: on both samples
and on a version whose steps are timed by different systems. The PDF's text is read back from the file itself.
"""

import csv
import http.client
import io
import json
import re
import zlib
from decimal import Decimal
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont
from openpyxl import load_workbook

from app import exports
from app.exports import WORDS

KINDS = ("csv", "xlsx", "pdf")
LANGS = ("en", "es")
SAMPLES = ("sample-basic-t-shirt", "sample-placket-t-shirt")


def send(server: tuple[str, int], method: str, path: str, body: object = None,
         raw: bytes | None = None) -> tuple[int, bytes, dict[str, str]]:
    host, port = server
    connection = http.client.HTTPConnection(host, port, timeout=20)
    try:
        payload = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        headers = {"content-type": "application/json"} if payload is not None else {}
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, response.read(), {k.lower(): v for k, v in response.getheaders()}
    finally:
        connection.close()


def get_json(server: tuple[str, int], path: str) -> dict:
    status, body, _ = send(server, "GET", path)
    assert status == 200
    return json.loads(body)


def library() -> bytes:
    # Made-up codes and TMU, to test the arithmetic; the app ships no time-system table.
    return json.dumps({"system": "MTM-SD", "name": "Export test codes", "version": "1",
                       "source": "Made up for the tests", "licence_holder": "Nobody: test values",
                       "codes": [{"code": "APA", "tmu": 10.6, "description": "Test code"},
                                 {"code": "G2", "tmu": 5.6, "description": "Test code"}]}).encode()


def mixed(key: str, first_operation: str = "Load the panel") -> dict:
    """Four steps, four ways of timing: minutes typed, an estimate, MTM-SD codes, and a timed step per bundle."""
    def op(op_id: str, step: int, operation: str, kind: str, method: str, basic: float, **more: object) -> dict:
        return {"op_id": op_id, "step": step, "phase": "assembly", "operation": operation, "kind": kind,
                "predecessors": [], "method": method, "basic_time_min": basic, "time_basis": "per_piece",
                "source": "entered", **more}
    return {
        "sequence": {"key": key, "product_name": "Mixed systems", "status": "draft"},
        "settings": {"settings_version": 1, "pace_level": "BSI100", "speed_term": "high_speed_factor",
                     "allowance_form": "add-on", "personal_fatigue_percent": 12.5, "machine_delay_percent": 4,
                     "figure_name": "SAM"},
        "phases": [{"key": "assembly", "name": "Assembly"}],
        "operations": [
            op("S10", 10, first_operation, "manual", "typed", 0.25),
            op("S20", 20, "Join the sides", "machine_held", "estimate", 0.6, source="estimated"),
            op("S30", 30, "Coded reach", "manual", "MTM-SD", 9, codes="APA G2", tmu=1, source="table"),
            op("S40", 40, "Tie the bundle", "bundle_handling", "timed", 1.5, time_basis="per_bundle",
               source="measured"),
        ],
    }


@pytest.fixture(scope="module")
def versions(server: tuple[str, int]) -> list[str]:
    """Both samples and the mixed-system version, saved; their keys."""
    assert send(server, "POST", "/api/samples")[0] == 201
    assert send(server, "POST", "/api/libraries", raw=library())[0] == 201
    status, _, _ = send(server, "POST", "/api/products/mixed-systems/versions",
                        {"based_on_version": None, "content": mixed("mixed-systems")})
    assert status == 201
    # Released through the release route, the one way a saved version is released (app/main.py, may_release).
    assert send(server, "POST", "/api/products/mixed-systems/versions/1/release")[0] == 200
    return [*SAMPLES, "mixed-systems"]


def export(server: tuple[str, int], key: str, kind: str, lang: str) -> bytes:
    status, body, headers = send(server, "GET", f"/api/products/{key}/versions/1/export/{kind}?lang={lang}")
    assert status == 200
    assert headers["content-disposition"] == f'attachment; filename="{key}-v1.{kind}"'
    return body


def pdf_text(raw: bytes) -> list[str]:
    """Each piece of text a PDF from fpdf2 draws, decoded through its fonts' ToUnicode maps."""
    objects = {int(n): body for n, body in re.findall(rb"(\d+) 0 obj(.*?)endobj", raw, re.S)}

    def stream(body: bytes) -> bytes:
        data = re.search(rb"stream\r?\n(.*)\r?\nendstream", body, re.S)
        assert data is not None
        return zlib.decompress(data.group(1)) if b"/FlateDecode" in body.split(b"stream")[0] else data.group(1)

    maps: dict[bytes, dict[int, str]] = {}
    fonts = [ref for body in objects.values() for block in re.findall(rb"/Font <<(.*?)>>", body, re.S)
             for ref in re.findall(rb"/(F\d+) (\d+) 0 R", block)]
    for name, ref in fonts:
        if name not in maps:
            to_unicode = re.search(rb"/ToUnicode (\d+) 0 R", objects[int(ref)])
            assert to_unicode is not None
            cmap = stream(objects[int(to_unicode.group(1))])
            maps[name] = {int(src, 16): bytes.fromhex(dst.decode()).decode("utf-16-be")
                          for block in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S)
                          for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block)}
    found = []
    for body in objects.values():
        if b"/Resources" in body or b"stream" not in body or b"/Length1" in body:
            continue
        try:
            content = stream(body)
        except zlib.error:
            continue
        font = None
        for token in re.finditer(rb"/(F\d+) [\d.]+ Tf|\(((?:\\.|[^\\)])*)\) Tj", content, re.S):
            if token.group(1):
                font = token.group(1)
                continue
            data = re.sub(rb"\\([\\()])", rb"\1", token.group(2))
            data = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8)]), data)
            data = data.replace(b"\\n", b"\n").replace(b"\\r", b"\r").replace(b"\\t", b"\t")
            assert font in maps, font
            found.append("".join(maps[font][int.from_bytes(data[i:i + 2], "big")] for i in range(0, len(data), 2)))
    return found


def csv_rows(body: bytes) -> list[list[str]]:
    assert body.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))


def xlsx_rows(body: bytes) -> list[list[object]]:
    sheet = load_workbook(io.BytesIO(body)).active
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def table(rows: list[list], lang: str) -> tuple[dict[str, object], list[list], list[list]]:
    """An export's header lines (label → value), its step rows, and its total row(s)."""
    words = WORDS[lang]
    start = next(i for i, row in enumerate(rows) if row and row[0] == words["columns"][0])
    assert list(rows[start][:10]) == words["columns"]
    header = {row[0]: row[1] for row in rows[:start] if row and row[0] not in (None, "")}
    body = [row for row in rows[start + 1:] if row and row[0] not in (None, "")]
    steps = [row for row in body if row[0] != words["total"] and row[0] != words["bundle_note"]]
    totals = [row for row in body if row[0] == words["total"]]
    return header, steps, totals


def figure(value: object) -> Decimal:
    return Decimal(repr(value)) if isinstance(value, float) else Decimal(str(value))


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("kind", ("csv", "xlsx"))
def test_a_table_exports_figures_equal_the_minutes_route(server: tuple[str, int], versions: list[str],
                                                          kind: str, lang: str) -> None:
    words = WORDS[lang]
    for key in versions:
        minutes = get_json(server, f"/api/products/{key}/versions/1/minutes")
        file = get_json(server, f"/api/products/{key}/versions/1")
        body = export(server, key, kind, lang)
        header, steps, totals = table(csv_rows(body) if kind == "csv" else xlsx_rows(body), lang)
        assert figure(header[words["personal_fatigue"]]) == Decimal(minutes["personal_fatigue_percent"])
        assert figure(header[words["machine_delay"]]) == Decimal(minutes["machine_delay_percent"])
        assert header[words["pace_level"]] == words["pace_word"][file["settings"]["pace_level"]]
        assert header[words["speed_term"]] == words["speed_word"][file["settings"]["speed_term"]]
        assert [str(row[1]) for row in steps] == [step["op_id"] for step in minutes["steps"]]
        for row, step, op in zip(steps, minutes["steps"], file["operations"], strict=True):
            assert row[5] == words["method_word"].get(op["method"], op["method"])
            assert (figure(row[7]), figure(row[8]), figure(row[9])) == (
                Decimal(step["basic_min"]), Decimal(step["allowance_factor"]), Decimal(step["allowed_min"]))
        total = minutes["per_piece_total"]
        assert len(totals) == 1
        assert (figure(totals[0][7]), figure(totals[0][9])) == (Decimal(total["basic_min"]),
                                                                 Decimal(total["allowed_min"]))


@pytest.mark.parametrize("lang", LANGS)
def test_the_pdfs_figures_equal_the_minutes_route_with_the_languages_decimal_mark(
        server: tuple[str, int], versions: list[str], lang: str) -> None:
    words = WORDS[lang]
    for key in versions:
        minutes = get_json(server, f"/api/products/{key}/versions/1/minutes")
        file = get_json(server, f"/api/products/{key}/versions/1")
        body = export(server, key, "pdf", lang)
        assert body.startswith(b"%PDF-")
        text = pdf_text(body)
        shown = lambda value: value.replace(".", words["decimal"])  # noqa: E731
        # Each step's row starts with its number and id, in the file's order.
        starts, at = [], 0
        for op in file["operations"]:
            at = next(i for i in range(at, len(text) - 1) if text[i:i + 2] == [str(op["step"]), op["op_id"]])
            starts.append(at)
            at += 2
        total_at = text.index(words["total"], starts[-1])
        for k, (step, op) in enumerate(zip(minutes["steps"], file["operations"], strict=True)):
            row = text[starts[k]:starts[k + 1] if k + 1 < len(starts) else total_at]
            method = row.index(words["method_word"].get(op["method"], op["method"]), 2)
            assert row[method + 1] == words["basis_word"][op["time_basis"]]
            assert row[method + 2:method + 5] == [shown(step["basic_min"]), shown(step["allowance_factor"]),
                                                  shown(step["allowed_min"])]
        total = minutes["per_piece_total"]
        assert text[total_at + 1:total_at + 3] == [shown(total["basic_min"]), shown(total["allowed_min"])]
        assert shown(minutes["personal_fatigue_percent"]) in text
        assert words["pace_word"][file["settings"]["pace_level"]] in text


def test_the_mixed_version_shows_each_steps_system_and_no_warning(server: tuple[str, int],
                                                                  versions: list[str]) -> None:
    rows = csv_rows(export(server, "mixed-systems", "csv", "en"))
    _, steps, _ = table(rows, "en")
    assert [row[5] for row in steps] == ["Minutes typed", "Estimate", "MTM-SD", "Timed"]
    # No line beyond the header's 11, the headings, the 4 steps, the total and the note on the step per bundle, which
    # is listed and left out of the total per piece: no warning about mixed systems.
    assert len([row for row in rows if row]) == 11 + 1 + 4 + 1 + 1
    assert rows[-1] == [WORDS["en"]["bundle_note"]]


def test_the_samples_exported_total_is_the_published_smv(server: tuple[str, int], versions: list[str]) -> None:
    for key, places, total in (("sample-basic-t-shirt", "0.001", "6.840"), ("sample-placket-t-shirt", "0.01", "16.08")):
        _, _, totals = table(csv_rows(export(server, key, "csv", "en")), "en")
        assert Decimal(totals[0][9]).quantize(Decimal(places)) == Decimal(total)


@pytest.mark.parametrize("lang", LANGS)
def test_a_character_the_pdfs_fonts_lack_is_marked_and_named_and_the_csv_keeps_it(
        server: tuple[str, int], versions: list[str], lang: str) -> None:
    name, key = "Fold → ≤ 2 cm, 折", f"wide-text-{lang}"
    status, _, _ = send(server, "POST", f"/api/products/{key}/versions",
                        {"based_on_version": None, "content": mixed(key, name)})
    assert status == 201
    text = pdf_text(export(server, key, "pdf", lang))
    assert "Fold ? ? 2 cm, ?" in text
    assert WORDS[lang]["missing_note"] in text
    assert text.index(WORDS[lang]["missing_note"]) > text.index(WORDS[lang]["total"])
    _, steps, _ = table(csv_rows(export(server, key, "csv", lang)), lang)
    assert steps[0][2] == name
    # A PDF whose text the fonts draw has no such line.
    assert WORDS[lang]["missing_note"] not in pdf_text(export(server, "mixed-systems", "pdf", lang))


def test_step_and_version_numbers_are_xlsx_number_cells(server: tuple[str, int], versions: list[str]) -> None:
    rows = xlsx_rows(export(server, "mixed-systems", "xlsx", "en"))
    header, steps, _ = table(rows, "en")
    assert header[WORDS["en"]["version"]] == 1
    assert header[WORDS["en"]["based_on"]] == WORDS["en"]["none"]
    assert [row[0] for row in steps] == [10, 20, 30, 40]
    assert all(type(row[0]) is int for row in steps)


@pytest.mark.parametrize("n, formula", list(enumerate([" =SUM(A1:A9)", "\t+1", "  -1+2", " \t@A1"])))
def test_text_that_reads_as_a_formula_after_spaces_or_tabs_stays_text(server: tuple[str, int], versions: list[str],
                                                                      n: int, formula: str) -> None:
    key = f"formula-spaced-{n}"
    status, _, _ = send(server, "POST", f"/api/products/{key}/versions",
                        {"based_on_version": None, "content": mixed(key, formula)})
    assert status == 201
    _, steps, _ = table(csv_rows(export(server, key, "csv", "en")), "en")
    assert steps[0][2] == "'" + formula
    sheet = load_workbook(io.BytesIO(export(server, key, "xlsx", "en"))).active
    cell = next(c for row in sheet.iter_rows() for c in row if c.value == formula)
    assert cell.data_type == "s"


def test_the_fonts_licence_names_the_copyright_holder_the_fonts_name() -> None:
    fonts = Path(exports.__file__).resolve().parent / "fonts"
    # Name 0 of each font's name table is its copyright notice.
    holders = {TTFont(fonts / f"SourceSans3-{weight}.ttf")["name"].getDebugName(0)
               for weight in ("Regular", "SemiBold")}
    assert len(holders) == 1
    assert (fonts / "SourceSans3-OFL.txt").read_text(encoding="utf-8").split("\n", 1)[0] == holders.pop()


def test_text_that_reads_as_a_formula_stays_text(server: tuple[str, int], versions: list[str]) -> None:
    status, _, _ = send(server, "POST", "/api/products/formula-text/versions",
                        {"based_on_version": None, "content": mixed("formula-text", "=SUM(A1:A9)")})
    assert status == 201
    _, steps, _ = table(csv_rows(export(server, "formula-text", "csv", "en")), "en")
    assert steps[0][2] == "'=SUM(A1:A9)"
    sheet = load_workbook(io.BytesIO(export(server, "formula-text", "xlsx", "en"))).active
    cell = next(c for row in sheet.iter_rows() for c in row if c.value == "=SUM(A1:A9)")
    assert cell.data_type == "s"


def test_an_xlsx_figure_a_number_cannot_hold_exactly_is_written_as_its_text(server: tuple[str, int],
                                                                             versions: list[str]) -> None:
    body = mixed("long-figure")
    # 0.12345678901234566 × 1.125 has more digits than a double holds.
    body["operations"][0]["basic_time_min"] = 0.12345678901234566
    assert send(server, "POST", "/api/products/long-figure/versions", {"based_on_version": None, "content": body})[0] == 201
    minutes = get_json(server, "/api/products/long-figure/versions/1/minutes")
    _, steps, _ = table(xlsx_rows(export(server, "long-figure", "xlsx", "en")), "en")
    assert steps[0][9] == minutes["steps"][0]["allowed_min"]
    assert isinstance(steps[1][9], float)


def test_a_missing_version_or_an_unknown_format_or_language_is_refused(server: tuple[str, int],
                                                                       versions: list[str]) -> None:
    assert send(server, "GET", "/api/products/mixed-systems/versions/9/export/csv")[0] == 404
    assert send(server, "GET", "/api/products/mixed-systems/versions/1/export/doc")[0] == 422
    assert send(server, "GET", "/api/products/mixed-systems/versions/1/export/csv?lang=fr")[0] == 422
