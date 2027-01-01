"""The two sample sequences: both public full-sleeve t-shirt studies of SPEC D4, for the front door, the guide and the
demo (SPEC S1, D1).

Each sample is built from the app's own starter library (app/builtin_lists.py, SEED, the version every install starts
with), never from an edited version of it, so a sample is the same on every install: one step per study operation, in
the study's order, as "Add from starter library" makes it in the step editor (frontend/src/lib/lists.ts, starterRow):
method estimate, source estimated, its machine type by its English name, and a note naming its study. Its basic
minutes are worked back from the study's printed SMV with the default allowances by the same function the step editor
calls (builtin_lists.starter_basic), so its allowed minutes are the SMV, to 5 places. The version's note
names the study in full, with its address. Each sample is saved as version 1, released, so the front door shows it.

Each step's predecessors are the app's estimate of standard garment build order (LINKS, below), since neither study
gives links: Rahman et al. 2023 (Table 1, p. 155) lists 19 operations in order, and Aziz and Parvin 2019 (pp. 14-15)
draws 31 in a single-line flowchart. A join waits for its parts, a hem for the seams it closes, side seams for the
shoulder and sleeve joins. The owner chose build order on 2027-01-01 ("By build order, correct."). The version's note
says the links are an estimate; each step's note stays as "Add from starter library" writes it.

The samples stay backend data, not files in format/examples/valid/: those examples are made up to show the format
(README), and ALB-SAM keeps an exact copy of every file listed in format/CHECKSUMS.sha256, so a sample there would be a
change to the other app's copy too.
"""

from __future__ import annotations

from typing import Any

from app import builtin_lists

# The settings a new product starts with (SPEC › Expectations; frontend/src/lib/api.ts, DEFAULT_SETTINGS).
DEFAULT_SETTINGS = {"settings_version": 1, "pace_level": "MTM100", "speed_term": "banded_rpm",
                    "allowance_form": "add-on", "personal_fatigue_percent": 15, "machine_delay_percent": 5,
                    "figure_name": "SAM"}

SAMPLES = (
    {"key": "sample-basic-t-shirt", "study": "rahman-2023", "product_name": "Basic t-shirt (sample)"},
    {"key": "sample-placket-t-shirt", "study": "aziz-parvin-2019", "product_name": "Placket t-shirt (sample)"},
)
KEYS = tuple(sample["key"] for sample in SAMPLES)

# Each study step's predecessors, by the starter steps' keys (builtin_lists._RAHMAN, _AZIZ), an estimate of standard
# build order; a step not listed has none. content() writes them as the op ids of those steps.
LINKS: dict[str, dict[str, tuple[str, ...]]] = {
    "rahman-2023": {
        "r02": ("r01",), "r03": ("r02",), "r04": ("r03",), "r06": ("r05",), "r07": ("r04", "r06"),
        "r08": ("r07",), "r09": ("r08",), "r10": ("r09",), "r11": ("r10",), "r12": ("r11",), "r13": ("r12",),
        "r14": ("r13",), "r15": ("r14",), "r16": ("r15",), "r17": ("r14",), "r18": ("r17",), "r19": ("r16", "r18"),
    },
    "aziz-parvin-2019": {
        "a02": ("a01",), "a03": ("a02",), "a04": ("a03",), "a07": ("a05", "a06"), "a08": ("a07",), "a09": ("a08",),
        "a10": ("a09",), "a11": ("a04",), "a13": ("a12",), "a14": ("a10",), "a15": ("a14",), "a16": ("a15",),
        "a17": ("a16",), "a18": ("a11", "a13", "a17"), "a19": ("a18",), "a20": ("a19",), "a21": ("a20",),
        "a23": ("a21", "a22"), "a24": ("a23",), "a25": ("a24",), "a26": ("a25",), "a27": ("a25",),
        "a28": ("a26", "a27"), "a29": ("a28",), "a30": ("a29",), "a31": ("a30",),
    },
}


def _study(key: str) -> dict[str, Any]:
    return next(study for study in builtin_lists.STUDIES if study["key"] == key)


def content(sample: dict[str, Any]) -> dict[str, Any]:
    """A sample's sequence content, as the products route takes it (without version and based_on_version)."""
    study = _study(sample["study"])
    steps = [step for step in builtin_lists.SEED[builtin_lists.STARTER]["steps"] if step["study"] == sample["study"]]
    phase_names = {entry["key"]: entry["en"] for entry in builtin_lists.SEED["phases_sewing"]["entries"]}
    machine_names = {entry["key"]: entry["en"] for entry in builtin_lists.SEED["machine_types"]["entries"]}
    op_ids = {step["key"]: f"S{n * 10}" for n, step in enumerate(steps, start=1)}
    links = LINKS[sample["study"]]
    operations = []
    for n, step in enumerate(steps, start=1):
        basic = builtin_lists.starter_basic({"smv": step["published_smv"], "kind": step["kind"],
                                             "settings": DEFAULT_SETTINGS})
        operations.append({
            "op_id": f"S{n * 10}", "step": n * 10, "phase": step["phase"], "operation": step["en"],
            "kind": step["kind"], "machine_tool": machine_names[step["machine_type"]],
            "predecessors": [op_ids[key] for key in links.get(step["key"], ())],
            "method": "estimate", "basic_time_min": basic["basic_time_min"], "time_basis": "per_piece",
            "source": "estimated", "notes": f"Starter step: {study['short']}, estimate",
        })
    phases = [{"key": key, "name": phase_names[key]} for key in dict.fromkeys(op["phase"] for op in operations)]
    return {
        "sequence": {
            "key": sample["key"], "product_name": sample["product_name"], "category": "Sample", "language": "en",
            "status": "released",
            "note": (f"Sample sequence from {study['citation']}, {study['url']} (retrieved {study['retrieved']}): "
                     f"its {study['operations']} operations in the app's own words, each with the study's SMV as its "
                     "allowed minutes, marked estimates. Step links are an estimate of standard build order; the "
                     "study gives the operation order and SMV only."),
        },
        "settings": dict(DEFAULT_SETTINGS),
        "phases": phases,
        "operations": operations,
    }
