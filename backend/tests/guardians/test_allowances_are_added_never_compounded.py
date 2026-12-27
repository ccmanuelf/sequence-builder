"""Guardian, SPEC AC9: allowances are added to 1, never compounded.

The owner's allowance is add-on (Dec 25): allowed = basic × (1 + personal and fatigue + machine delay). Two other
forms look just as reasonable and give other figures: multiplying the factors (basic × 1.15 × 1.05) and dividing by
what is left of the hour (basic ÷ 0.85, basic ÷ (1 − allowance)). This scans every source file of the app, the
language files with the User Guide's text included, for those forms, and checks that the app's own results are
never the compounded figures.

What to use instead: app/allowances.py, the one place allowed minutes are worked out.
"""

import re
from decimal import Decimal
from pathlib import Path

from app.allowances import minutes

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "compounded_allowances.txt"

PATTERNS = {
    "factors multiplied (1.15 × 1.05)": re.compile(r"\b1\.\d+\)*\s*[*×]\s*\(*\s*1\.\d+"),
    "(1 + a) × (1 + b)": re.compile(r"\(\s*1\s*\+[^()]*\)\s*\)*\s*[*×]\s*\(*\s*1\s*\+"),
    "divided by a fraction of the hour (÷ 0.85)": re.compile(r"[/÷]\s*\(*\s*0\.\d"),
    "divided by (1 − allowance)": re.compile(r"[/÷]\s*\(*\s*1\s*[-−]"),
}

SOURCES = [
    *(ROOT / "backend" / "app").rglob("*.py"),
    *(path for path in (ROOT / "frontend" / "src").rglob("*")
      if path.suffix in {".ts", ".vue", ".js", ".json"} and "vendor" not in path.parts),
]

# Each allowed hit: (file relative to the repository, the text on that line it may hold, the reason).
EXCEPTIONS = [
    ("frontend/src/components/calc/AnswerCard.vue", "/0.95",
     "a CSS font shorthand: 0.95 is the line height, not a division"),
    ("frontend/src/locales/en.json", "((12.5) × (4) × (1.2) × (1.01))",
     "the User Guide's GSD sewing term: the guide factor M (1.2) times the speed term (1.01), not allowances"),
    ("frontend/src/locales/en.json", "((3.33) × (1.25) × (1.2) × (1.08))",
     "the User Guide's GSD sewing term: the length 1.25 times the guide factor M (1.2), not allowances"),
    ("frontend/src/locales/en.json", "((5) × (20) × (1.2) × (1.03))",
     "the User Guide's teardown sewing term: the guide factor M (1.2) times the speed term (1.03), not allowances"),
    ("frontend/src/locales/en.json", "((12) × ((0.129) ÷ (0.036)))",
     "the User Guide's MODAPTS TMU: 0.129 s per MOD over 0.036 s per TMU, not a fraction of the hour"),
]


def hits(path: Path) -> list[tuple[int, str, str]]:
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for name, pattern in PATTERNS.items():
            for match in pattern.finditer(line):
                found.append((number, name, match.group(0)))
    return found


def allowed(path: Path, line: str) -> bool:
    where = path.relative_to(ROOT).as_posix()
    return any(where == file and text in line for file, text, _ in EXCEPTIONS)


def test_no_source_file_compounds_allowances() -> None:
    assert SOURCES, "the scan found no source files"
    problems = []
    for path in SOURCES:
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, name, text in hits(path):
            if not allowed(path, lines[number - 1]):
                problems.append(f"{path.relative_to(ROOT)}:{number}: {name}: {text!r}; "
                                "add the allowances to 1 instead, with app/allowances.py")
    assert problems == []


def test_every_exception_still_matches_a_line() -> None:
    for file, text, reason in EXCEPTIONS:
        assert reason
        assert text in (ROOT / file).read_text(encoding="utf-8"), f"{file} no longer holds {text!r}: drop the exception"


def test_the_guardian_flags_every_form_in_its_fixture() -> None:
    assert FIXTURE not in SOURCES
    flagged = {number for number, _, _ in hits(FIXTURE)}
    wrong = [number for number, line in enumerate(FIXTURE.read_text(encoding="utf-8").splitlines(), start=1)
             if not line.startswith("#")]
    assert wrong and flagged == set(wrong)
    assert {name for _, name, _ in hits(FIXTURE)} == set(PATTERNS)


def test_the_results_are_never_the_compounded_figures() -> None:
    settings = {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm", "allowance_form": "add-on",
                "personal_fatigue_percent": 15, "machine_delay_percent": 5, "figure_name": "SAM"}
    operations = [
        {"op_id": "S10", "kind": "machine_held", "basic_time_min": 0.5, "time_basis": "per_piece"},
        {"op_id": "S20", "kind": "manual", "basic_time_min": 0.2, "time_basis": "per_piece"},
    ]
    machine, manual = minutes({"settings": settings, "operations": operations})["steps"]
    compounded_machine = {Decimal("0.5") * Decimal("1.15") * Decimal("1.05"), Decimal("0.5") / Decimal("0.85"),
                          Decimal("0.5") / Decimal("0.80")}
    compounded_manual = {Decimal("0.2") / Decimal("0.85")}
    assert Decimal(machine["allowed_min"]) not in compounded_machine
    assert Decimal(manual["allowed_min"]) not in compounded_manual
    assert (Decimal(machine["allowed_min"]), Decimal(manual["allowed_min"])) == (Decimal("0.600"), Decimal("0.230"))
