"""Exports of a saved version: CSV, XLSX and PDF. The fourth export, JSON, is the sequence file itself, as stored
(the version's file route in app/main.py).

An export is a copy of a saved version, never a new calculation: every figure is the minutes route's own text, from
app/allowances.py (minutes), the one place allowed minutes are worked out, so an export and the page never disagree.
Each export lists every step in the file's order with its system or method, its basic minutes, allowance factor and
allowed minutes, then the total per piece, and above them the version's pace level, speed term and allowance settings.
Steps timed by different systems sit side by side with no warning (SPEC › Expectations).

CSV and XLSX keep each figure with every digit, written with a decimal point whatever the language; a spreadsheet set
to a decimal comma may need its import set to a point. An XLSX figure is a number cell when the number reads back as
exactly that decimal, else a text cell with every digit; step and version numbers are number cells. The PDF shows each
figure as the page shows it, with the decimal mark of its language. Its fonts cover Latin-1 and a few more characters:
a character they lack is drawn as "?", and a line under the table says so; CSV, XLSX and JSON keep it. Headings
are in the language asked for, English or Spanish. The libraries are the ones the owner's published calculators export
with, at the same versions: openpyxl 3.1.5 and fpdf2 2.9.0. The PDF's fonts are Source Sans 3 (SIL Open Font License
1.1, its text in app/fonts/), as in those calculators.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace
from openpyxl import Workbook
from openpyxl.styles import Font

EXPORTS = ("csv", "xlsx", "pdf")
LANGS = ("en", "es")
FONTS = Path(__file__).resolve().parent / "fonts"
# A text cell that a spreadsheet would read as a formula starts with one of these, also after spaces or tabs; CSV
# writes it behind a quote.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
# What the PDF draws in place of a character its fonts lack.
MISSING_MARK = "?"
MEDIA = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}

WORDS: dict[str, dict[str, Any]] = {
    "en": {
        "app": "Sequence builder", "product": "Product", "key": "Product key", "version": "Version",
        "based_on": "Based on version", "none": "None", "status": "Status", "saved_at": "Saved at (UTC)",
        "pace_level": "Pace level", "speed_term": "Speed term", "allowance_form": "Allowance form",
        "personal_fatigue": "Personal and fatigue, %", "machine_delay": "Machine delay, % (machine steps only)",
        "columns": ["Step", "Step id", "Operation", "Phase", "Kind", "System or method", "Time basis",
                    "Basic minutes", "Allowance factor", "Allowed minutes"],
        "total": "Total per piece", "bundle_note": "Steps per bundle are not in the total per piece.",
        "footer": "Sequence builder · Made by Manuel Campos · Page {n}",
        "status_word": {"draft": "Draft", "released": "Released"},
        "form_word": {"add-on": "Add-on"},
        "kind_word": {"manual": "Manual", "machine_held": "Machine", "bundle_handling": "Bundle handling"},
        "basis_word": {"per_piece": "Per piece", "per_bundle": "Per bundle"},
        "method_word": {"timed": "Timed", "typed": "Minutes typed", "estimate": "Estimate", "calculator": "Calculator"},
        "pace_word": {"MTM100": "MTM100 (100,000 TMU per hour)", "BSI100": "BSI 100 (2,000 TMU per minute)"},
        "speed_word": {"banded_rpm": "Banded by RPM", "high_speed_factor": "High-speed factor"},
        "sheet": "Sequence", "decimal": ".",
        "missing_note": "Some characters could not be shown in this PDF and appear as ?; the CSV, XLSX and JSON "
                        "exports keep them.",
    },
    "es": {
        "app": "Sequence builder", "product": "Producto", "key": "Clave del producto", "version": "Versión",
        "based_on": "Basada en la versión", "none": "Ninguna", "status": "Estado", "saved_at": "Guardada (UTC)",
        "pace_level": "Nivel de ritmo", "speed_term": "Término de velocidad", "allowance_form": "Forma de tolerancia",
        "personal_fatigue": "Personal y fatiga, %", "machine_delay": "Demora de máquina, % (solo pasos de máquina)",
        "columns": ["Paso", "Id del paso", "Operación", "Fase", "Tipo", "Sistema o método", "Base de tiempo",
                    "Minutos básicos", "Factor de tolerancia", "Minutos permitidos"],
        "total": "Total por pieza", "bundle_note": "Los pasos por bulto no están en el total por pieza.",
        "footer": "Sequence builder · Hecho por Manuel Campos · Página {n}",
        "status_word": {"draft": "Borrador", "released": "Liberada"},
        "form_word": {"add-on": "Sumadas"},
        "kind_word": {"manual": "Manual", "machine_held": "Máquina", "bundle_handling": "Manejo de bulto"},
        "basis_word": {"per_piece": "Por pieza", "per_bundle": "Por bulto"},
        "method_word": {"timed": "Cronometrado", "typed": "Minutos escritos", "estimate": "Estimación",
                        "calculator": "Calculadora"},
        "pace_word": {"MTM100": "MTM100 (100 000 TMU por hora)", "BSI100": "BSI 100 (2000 TMU por minuto)"},
        "speed_word": {"banded_rpm": "Por bandas de RPM", "high_speed_factor": "Factor de alta velocidad"},
        "sheet": "Secuencia", "decimal": ",",
        "missing_note": "Algunos caracteres no se pudieron mostrar en este PDF y aparecen como ?; las exportaciones "
                        "CSV, XLSX y JSON los conservan.",
    },
}

# The columns that hold figures, by position.
FIGURE_COLUMNS = (7, 8, 9)


class Figure(str):
    """A figure from the minutes route: exact decimal text, written with a point."""


class Count(str):
    """A whole number, a step's or a version's: an XLSX number cell, the same text elsewhere."""


def method_text(op: dict[str, Any], words: dict[str, Any]) -> str:
    """A step's system or method: a time system by its name; a calculator by its name and version."""
    shown = words["method_word"].get(op["method"], op["method"])
    if op["method"] == "calculator":
        shown += f": {op['calculator']['name']} {op['calculator']['version']}"
    return shown


def view(data: dict[str, Any], answer: dict[str, Any], lang: str) -> dict[str, Any]:
    """What every export shows, in the language asked for: the version's header lines, the step table and the total
    per piece. `answer` is the minutes route's answer for the same file (app/allowances.py, minutes)."""
    words = WORDS[lang]
    sequence, settings = data["sequence"], data["settings"]
    based_on = sequence["based_on_version"]
    header = [
        (words["product"], sequence["product_name"]),
        (words["key"], sequence["key"]),
        (words["version"], Count(sequence["version"])),
        (words["based_on"], words["none"] if based_on is None else Count(based_on)),
        (words["status"], words["status_word"][sequence["status"]]),
        (words["saved_at"], data["created_at"]),
        (words["pace_level"], words["pace_word"][settings["pace_level"]]),
        (words["speed_term"], words["speed_word"][settings["speed_term"]]),
        (words["allowance_form"], words["form_word"][answer["allowance_form"]]),
        (words["personal_fatigue"], Figure(answer["personal_fatigue_percent"])),
        (words["machine_delay"], Figure(answer["machine_delay_percent"])),
    ]
    phases = {phase["key"]: phase["name"] for phase in data["phases"]}
    figures = {step["op_id"]: step for step in answer["steps"]}
    rows = []
    for op in data["operations"]:
        step = figures[op["op_id"]]
        rows.append([Count(op["step"]), op["op_id"], op["operation"], phases[op["phase"]],
                     words["kind_word"][op["kind"]],
                     method_text(op, words), words["basis_word"][op["time_basis"]], Figure(step["basic_min"]),
                     Figure(step["allowance_factor"]), Figure(step["allowed_min"])])
    total = answer["per_piece_total"]
    totals = [] if total is None else [
        [words["total"], "", "", "", "", "", "", Figure(total["basic_min"]), "", Figure(total["allowed_min"])]]
    bundled = any(op["time_basis"] == "per_bundle" for op in data["operations"])
    return {"title": sequence["product_name"], "header": header, "columns": words["columns"], "rows": rows,
            "totals": totals, "notes": [words["bundle_note"]] if bundled else [], "words": words}


def _reads_as_formula(value: str) -> bool:
    return value.startswith(FORMULA_STARTS) or value.lstrip(" \t").startswith(FORMULA_STARTS)


def _csv_cell(value: str) -> str:
    return "'" + value if not isinstance(value, (Figure, Count)) and _reads_as_formula(value) else value


def to_csv(shown: dict[str, Any]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for label, value in shown["header"]:
        writer.writerow([_csv_cell(label), _csv_cell(value)])
    writer.writerow([])
    writer.writerow([_csv_cell(c) for c in shown["columns"]])
    for row in [*shown["rows"], *shown["totals"]]:
        writer.writerow([_csv_cell(v) for v in row])
    for note in shown["notes"]:
        writer.writerow([_csv_cell(note)])
    # With a byte-order mark, so a spreadsheet opens the file as UTF-8.
    return buffer.getvalue().encode("utf-8-sig")


def _xlsx_value(value: str) -> tuple[Any, bool]:
    """A cell's value, and whether it is text. A step or version number is a whole number. A figure is a number when
    that number reads back as exactly its decimal text, else text with every digit."""
    if isinstance(value, Count):
        return int(value), False
    if isinstance(value, Figure):
        number = float(value)
        if Decimal(repr(number)) == Decimal(value):
            return (int(number) if number.is_integer() else number), False
    return str(value), True


def to_xlsx(shown: dict[str, Any]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = shown["words"]["sheet"]
    bold = Font(bold=True)

    def put(row: int, column: int, value: str, strong: bool = False) -> None:
        cell = sheet.cell(row=row, column=column)
        cell.value, is_text = _xlsx_value(value)
        if is_text:
            # Text stays text: openpyxl would take "=..." for a formula.
            cell.data_type = "s"
        if strong:
            cell.font = bold

    line = 1
    for label, value in shown["header"]:
        put(line, 1, label, strong=True)
        put(line, 2, value)
        line += 1
    line += 1
    for column, heading in enumerate(shown["columns"], start=1):
        put(line, column, heading, strong=True)
    sheet.freeze_panes = sheet.cell(row=line + 1, column=1)
    for row in shown["rows"]:
        line += 1
        for column, value in enumerate(row, start=1):
            put(line, column, value)
    for row in shown["totals"]:
        line += 1
        for column, value in enumerate(row, start=1):
            put(line, column, value, strong=True)
    for note in shown["notes"]:
        line += 1
        put(line, 1, note)
    for column, width in zip("ABCDEFGHIJ", (14, 10, 40, 16, 16, 22, 14, 16, 16, 16), strict=True):
        sheet.column_dimensions[column].width = width
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class _Pdf(FPDF):
    def __init__(self, footer: str):
        super().__init__(orientation="L", unit="mm", format="Letter")
        self.footer_text = footer
        self.add_font("Sans", "", str(FONTS / "SourceSans3-Regular.ttf"))
        self.add_font("Sans", "B", str(FONTS / "SourceSans3-SemiBold.ttf"))
        self.set_auto_page_break(True, margin=16)
        self.set_margins(14, 14, 14)
        # The characters both fonts draw; any other is drawn as MISSING_MARK (to_pdf).
        self.covered = set(self.fonts["sans"].cmap) & set(self.fonts["sansB"].cmap)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Sans", "", 8)
        self.set_text_color(79, 87, 103)
        self.cell(0, 5, self.footer_text.format(n=self.page_no()), align="R")


def to_pdf(shown: dict[str, Any]) -> bytes:
    words = shown["words"]

    pdf = _Pdf(words["footer"])
    missing = False

    def text(value: str) -> str:
        # A figure as the page shows it: only the decimal mark changes. A character the fonts lack would be dropped
        # without a word, so it is drawn as MISSING_MARK and the line under the table says so.
        nonlocal missing
        if isinstance(value, Figure):
            return value.replace(".", words["decimal"])
        drawn = "".join(ch if ord(ch) in pdf.covered or ch == "\n" else MISSING_MARK for ch in value)
        missing = missing or drawn != value
        return drawn

    pdf.set_title(f"{shown['title']} · {words['app']}")
    pdf.add_page()
    pdf.set_text_color(21, 26, 36)
    pdf.set_font("Sans", "B", 16)
    pdf.multi_cell(0, 8, text(shown["title"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    for label, value in shown["header"]:
        pdf.set_font("Sans", "", 9.5)
        pdf.cell(70, 5.5, text(label))
        pdf.set_font("Sans", "B", 9.5)
        pdf.multi_cell(0, 5.5, text(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Sans", "", 8.5)
    align = tuple("RIGHT" if i in FIGURE_COLUMNS or i == 0 else "LEFT" for i in range(len(shown["columns"])))
    strong = FontFace(emphasis="BOLD")
    with pdf.table(col_widths=(10, 10, 46, 20, 16, 24, 15, 17, 17, 17), text_align=align, line_height=5,
                   headings_style=strong) as table:
        table.row([text(column) for column in shown["columns"]])
        for row in shown["rows"]:
            table.row([text(value) for value in row])
        for row in shown["totals"]:
            # The total's label spans the columns before the figures.
            cells = table.row(style=strong)
            cells.cell(text(row[0]), align="LEFT", colspan=FIGURE_COLUMNS[0])
            for value in row[FIGURE_COLUMNS[0]:]:
                cells.cell(text(value))
    for note in [*shown["notes"], *([words["missing_note"]] if missing else [])]:
        pdf.ln(2)
        pdf.multi_cell(0, 5, note, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def export(kind: str, data: dict[str, Any], answer: dict[str, Any], lang: str) -> bytes:
    shown = view(data, answer, lang)
    return {"csv": to_csv, "xlsx": to_xlsx, "pdf": to_pdf}[kind](shown)
