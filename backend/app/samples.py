"""The two sample sequences: both public full-sleeve t-shirt studies of SPEC D4, for the front door, the guide and the
demo (SPEC S1, D1).

Each sample is built from the app's own starter library (app/builtin_lists.py, SEED, the version every install starts
with), never from an edited version of it, so a sample is the same on every install: one step per study operation, in
the study's order, as "Add from starter library" makes it in the step editor (frontend/src/lib/lists.ts, starterRow):
method estimate, source estimated, no predecessors, its machine type by its English name, and a note naming its study.
Its basic minutes are worked back from the study's printed SMV with the default allowances by the same function the
step editor calls (builtin_lists.starter_basic), so its allowed minutes are the SMV, to 5 places. The version's note
names the study in full, with its address. Each sample is saved as version 1, released, so the front door shows it.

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


def _study(key: str) -> dict[str, Any]:
    return next(study for study in builtin_lists.STUDIES if study["key"] == key)


def content(sample: dict[str, Any]) -> dict[str, Any]:
    """A sample's sequence content, as the products route takes it (without version and based_on_version)."""
    study = _study(sample["study"])
    steps = [step for step in builtin_lists.SEED[builtin_lists.STARTER]["steps"] if step["study"] == sample["study"]]
    phase_names = {entry["key"]: entry["en"] for entry in builtin_lists.SEED["phases_sewing"]["entries"]}
    machine_names = {entry["key"]: entry["en"] for entry in builtin_lists.SEED["machine_types"]["entries"]}
    operations = []
    for n, step in enumerate(steps, start=1):
        basic = builtin_lists.starter_basic({"smv": step["published_smv"], "kind": step["kind"],
                                             "settings": DEFAULT_SETTINGS})
        operations.append({
            "op_id": f"S{n * 10}", "step": n * 10, "phase": step["phase"], "operation": step["en"],
            "kind": step["kind"], "machine_tool": machine_names[step["machine_type"]], "predecessors": [],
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
                     "allowed minutes, marked estimates."),
        },
        "settings": dict(DEFAULT_SETTINGS),
        "phases": phases,
        "operations": operations,
    }
