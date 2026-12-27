"""Guardian, SPEC AC9: the value 2.15 TMU per MOD never appears.

The SPEC lists 2.15 TMU per MOD as a "must not appear" value. A figure that close to a real conversion looks
reasonable and is easy to write into a time base, a library or the guide, so this scans every source file of the app
(the backend, the page with its language files and the User Guide's text, and the format files) for the number 2.15,
written with a point or a comma, trailing zeros included.

What to use instead: the time base in app/time_base.py, which holds TMU, minutes and the pace levels from their
sources, and no MOD figure until the piece that adds MODAPTS names its source.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mod_as_2_15_tmu.txt"
PATTERN = re.compile(r"(?<![\d.,])2[.,]150*(?![\d])")

SOURCES = [
    *(ROOT / "backend" / "app").rglob("*.py"),
    *(path for path in (ROOT / "frontend" / "src").rglob("*")
      if path.suffix in {".ts", ".vue", ".js", ".json", ".css"} and "vendor" not in path.parts),
    *(ROOT / "format").rglob("*.json"),
]

# Each allowed hit: (file relative to the repository, the text on that line it may hold, the reason). None yet.
EXCEPTIONS: list[tuple[str, str, str]] = []


def hits(path: Path) -> list[tuple[int, str]]:
    return [(number, match.group(0))
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
            for match in PATTERN.finditer(line)]


def allowed(path: Path, line: str) -> bool:
    where = path.relative_to(ROOT).as_posix()
    return any(where == file and text in line for file, text, _ in EXCEPTIONS)


def test_no_source_file_holds_2_15_tmu_per_mod() -> None:
    assert SOURCES, "the scan found no source files"
    problems = []
    for path in SOURCES:
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, found in hits(path):
            if not allowed(path, lines[number - 1]):
                problems.append(f"{path.relative_to(ROOT)}:{number}: {found!r} is the value SPEC AC9 says must not "
                                "appear; take TMU figures from app/time_base.py")
    assert problems == []


def test_every_exception_still_matches_a_line() -> None:
    for file, text, reason in EXCEPTIONS:
        assert reason
        assert text in (ROOT / file).read_text(encoding="utf-8"), f"{file} no longer holds {text!r}: drop the exception"


def test_the_guardian_flags_every_line_of_its_fixture() -> None:
    assert FIXTURE not in SOURCES
    flagged = {number for number, _ in hits(FIXTURE)}
    wrong = [number for number, line in enumerate(FIXTURE.read_text(encoding="utf-8").splitlines(), start=1)
             if not line.startswith("#")]
    assert wrong and flagged == set(wrong)


def test_the_guardian_leaves_other_numbers_alone() -> None:
    assert [found for line in ("12.15", "2.1", "0.215", "2,155", "2.151") for found in PATTERN.findall(line)] == []
