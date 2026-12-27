"""The built-in lists and the starter step library, editable per install (SPEC › Expectations, D4, D5).

Five lists, each kept as numbered versions in SQLite (app/storage.py), never edited: an edit saves the list's next
version. The newest version of each is the one the page offers.

- `phases_sewing` and `phases_harness`: the phases per domain, exactly SPEC D5's lists. Each entry's key is the
  phase key a sequence file holds (format v1, `phases[].key`).
- `machine_types`: generic machine names only, no brand or model.
- `stitch_classes`: stitch types by their ISO 4915 numbers, with plain names. The numbers are those ISO 4915:1991
  lists in its classes 100 to 600 (the standard's preview page,
  https://standards.iteh.ai/catalog/standards/iso/1d92a437-bb08-4296-82d6-3f49a145866c/iso-4915-1991, retrieved
  2026-12-27); the names are the ones a thread maker's stitch guide gives each number
  (https://www.coats.com/tr/?p=12500, retrieved 2026-12-27). Only numbers both pages give are listed.
- `starter_steps`: generic steps written in the app's own words from the two public sample studies of SPEC D4, each
  with the study's SMV, marked an estimate. Neither study names a machine for some operations; there, and for the
  whole of the first study, which names none, the machine type is the app's estimate (`machine_type_from:
  "estimate"`). The phase (from D5's sewing list) and the kind of every study step are the app's estimates too.
  Steps added on an install carry no study.

A starter step's figure is an SMV, which already holds its allowances; neither study prints its allowance percentage.
So a starter step added to a version keeps that SMV as its allowed minutes: its basic minutes are worked back from it
(starter_basic, below), so allowances are counted once. This is the app's rule, decided with the owner on 2026-12-27;
STARTER_FIGURE_IS_SMV turns it back, to the figure used as basic minutes unchanged.

A list entry is `{"key", "en", "es"}`: its key, and its name in English and in Spanish. A starter step is
`{"key", "study", "en", "es", "phase", "machine_type", "machine_type_from", "kind", "smv"}`, and a study's step also
`published_smv`, its SMV as the study prints it, which an edit of `smv` never changes.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app import allowances, gsd

PHASE_LISTS = ("phases_sewing", "phases_harness")
ENTRY_LISTS = (*PHASE_LISTS, "machine_types", "stitch_classes")
STARTER = "starter_steps"
NAMES = (*ENTRY_LISTS, STARTER)

MAX_NAME = 200
MAX_ENTRIES = 1000
# The format's limit on basic minutes (format v1, operation.basic_time_min).
MAX_MINUTES = 10000
KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
KINDS = ("manual", "machine_held", "bundle_handling")
LANGUAGES = (("en", "English"), ("es", "Spanish"))


class ListError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _entries(rows: list[tuple[str, str, str]]) -> dict[str, Any]:
    return {"entries": [{"key": key, "en": en, "es": es} for key, en, es in rows]}


SEED: dict[str, dict[str, Any]] = {
    # SPEC D5, sewing.
    "phases_sewing": _entries([
        ("cutting", "Cutting", "Corte"), ("prep", "Prep", "Preparación"), ("fusing", "Fusing", "Fusionado"),
        ("assembly", "Assembly", "Ensamble"), ("attachment", "Attachment", "Pegado"), ("closure", "Closure", "Cierre"),
        ("finishing", "Finishing", "Acabado"), ("hemming", "Hemming", "Dobladillo"),
        ("labeling", "Labeling", "Etiquetado"), ("qc", "QC", "Calidad"), ("pressing", "Pressing", "Planchado"),
        ("packing", "Packing", "Empaque"),
    ]),
    # SPEC D5, harness or assembly. Its assembly phase keeps the key it had before the lists were editable, so it never
    # meets the sewing list's in one sequence.
    "phases_harness": _entries([
        ("kitting", "Kitting", "Kiteo"), ("cut_strip", "Cut and strip", "Corte y pelado"),
        ("crimp", "Crimp", "Crimpado"), ("route", "Route", "Ruteo"), ("splice", "Splice", "Empalme"),
        ("harness_assembly", "Assembly", "Ensamble"), ("test", "Test", "Prueba"), ("label", "Label", "Etiqueta"),
        ("pack", "Pack", "Empaque"),
    ]),
    "machine_types": _entries([
        ("single_needle_lockstitch", "Single-needle lockstitch", "Recta de una aguja"),
        ("overlock", "Overlock", "Overlock"), ("coverstitch", "Coverstitch", "Recubridora"),
        ("flatlock", "Flatlock", "Flatlock"), ("chainstitch", "Chainstitch", "Cadeneta"),
        ("bartack", "Bartack", "Presilladora"), ("buttonhole", "Buttonhole", "Ojaladora"),
        ("button_sew", "Button sew", "Botonadora"), ("fusing_press", "Fusing press", "Prensa de fusionado"),
        ("iron", "Iron", "Plancha"), ("cutting", "Cutting", "Corte"), ("manual_table", "Manual table", "Mesa manual"),
    ]),
    "stitch_classes": _entries([
        ("101", "101 single-thread chainstitch", "101 cadeneta de un hilo"),
        ("103", "103 single-thread blindstitch", "103 puntada invisible de un hilo"),
        ("301", "301 lockstitch", "301 pespunte"),
        ("401", "401 chainstitch", "401 cadeneta"),
        ("406", "406 coverseam", "406 recubierta"),
        ("407", "407 three-needle coverseam", "407 recubierta de tres agujas"),
        ("503", "503 two-thread overedge", "503 sobrehilado de dos hilos"),
        ("504", "504 three-thread overedge", "504 sobrehilado de tres hilos"),
        ("512", "512 four-thread overedge, half cover", "512 sobrehilado de cuatro hilos, cobertura parcial"),
        ("514", "514 four-thread overedge, full cover", "514 sobrehilado de cuatro hilos, cobertura completa"),
        ("602", "602 two-needle coverseam with top cover", "602 recubierta de dos agujas con hilo superior"),
        ("605", "605 three-needle coverseam with top cover", "605 recubierta de tres agujas con hilo superior"),
        ("607", "607 flatseam", "607 costura plana"),
    ]),
}

# The two public sample studies (SPEC D4). Each figure below was transcribed from the study's own table and the sums
# rechecked against its printed total: the first study's conventional-line SMVs (its Table 1), the second's SMVs
# before its modification (its Table 2), with the machines its Table 1 names.
STUDIES = [
    {"key": "rahman-2023",
     "citation": "Rahman, Baten, Hoque and Mahmud (2023), International Journal of Industrial Management 17(3)",
     "short": "Rahman et al. 2023, IJIM 17(3)",
     "url": "https://journal.ump.edu.my/ijim/article/download/8955/2955", "retrieved": "2026-12-27",
     "operations": 19, "printed_total": "6.840"},
    {"key": "aziz-parvin-2019",
     "citation": "Aziz and Parvin (2019), Journal of Engineering Science 10(2), pp. 13-18",
     "short": "Aziz and Parvin 2019, JES 10(2)",
     "url": "https://www2.kuet.ac.bd/JES/images/files/v102/02_JES_225_21-10-2019.pdf", "retrieved": "2026-12-27",
     "operations": 31, "printed_total": "16.06"},
]
STUDY_KEYS = tuple(study["key"] for study in STUDIES)

M, S = "machine_held", "manual"
# (key, English, Spanish, phase, machine type, from the study or an estimate, kind, SMV)
_RAHMAN = [
    ("r01", "Match front and back panels", "Emparejar delantero y espalda", "prep", "manual_table", S, 0.268),
    ("r02", "Join the shoulders", "Unir los hombros", "assembly", "overlock", M, 0.336),
    ("r03", "Topstitch the shoulders", "Pespuntear los hombros", "assembly", "flatlock", M, 0.308),
    ("r04", "Trim threads", "Cortar hilos", "finishing", "manual_table", S, 0.241),
    ("r05", "Make the neck rib", "Hacer el cuello de rib", "prep", "single_needle_lockstitch", M, 0.416),
    ("r06", "Tack the neck rib", "Asegurar el cuello de rib", "prep", "single_needle_lockstitch", M, 0.282),
    ("r07", "Attach the neck rib", "Pegar el cuello de rib", "attachment", "overlock", M, 0.523),
    ("r08", "Attach the neck tape", "Pegar la cinta del cuello", "attachment", "single_needle_lockstitch", M, 0.336),
    ("r09", "Attach the main label", "Pegar la etiqueta principal", "labeling", "single_needle_lockstitch", M, 0.322),
    ("r10", "Match sleeves to the body", "Emparejar mangas con el cuerpo", "prep", "manual_table", S, 0.255),
    ("r11", "Join sleeves to the body", "Unir mangas al cuerpo", "attachment", "overlock", M, 0.470),
    ("r12", "Sew the side seams", "Coser los costados", "closure", "overlock", M, 0.764),
    ("r13", "Attach the care label", "Pegar la etiqueta de cuidado", "labeling", "single_needle_lockstitch", M, 0.215),
    ("r14", "Turn the body right side out", "Voltear el cuerpo", "finishing", "manual_table", S, 0.429),
    ("r15", "Hem the sleeves", "Dobladillar las mangas", "hemming", "flatlock", M, 0.348),
    ("r16", "Tack the sleeve hems", "Asegurar el dobladillo de mangas", "hemming", "single_needle_lockstitch", M,
     0.241),
    ("r17", "Hem the bottom", "Dobladillar el bajo", "hemming", "flatlock", M, 0.389),
    ("r18", "Tack the bottom hem", "Asegurar el dobladillo del bajo", "hemming", "single_needle_lockstitch", M, 0.268),
    ("r19", "Final thread trim", "Corte final de hilos", "finishing", "manual_table", S, 0.429),
]
# The machine type is the study's where it names one (True), else the app's estimate (False).
_AZIZ = [
    ("a01", "Fuse the lining", "Fusionar la entretela", "fusing", "iron", True, S, 0.37),
    ("a02", "Mark button places", "Marcar lugares de botón", "prep", "manual_table", False, S, 0.26),
    ("a03", "Cut the placket", "Cortar la tapeta", "cutting", "cutting", False, S, 0.35),
    ("a04", "Pipe the placket", "Ribetear la tapeta", "prep", "flatlock", True, M, 0.55),
    ("a05", "Sew a tuck", "Coser una alforza", "prep", "flatlock", True, M, 0.44),
    ("a06", "Sew a box pleat", "Coser un pliegue encontrado", "prep", "flatlock", True, M, 0.64),
    ("a07", "Match front and back panels", "Emparejar delantero y espalda", "prep", "manual_table", False, S, 0.27),
    ("a08", "Serge the shoulders", "Sobrehilar los hombros", "assembly", "overlock", True, M, 0.56),
    ("a09", "Pipe the neck", "Ribetear el cuello", "attachment", "flatlock", True, M, 0.73),
    ("a10", "Close the neck tuck", "Cerrar la alforza del cuello", "assembly", "flatlock", True, M, 0.35),
    ("a11", "Mark button places on the placket", "Marcar botones en la tapeta", "prep", "manual_table", False, S,
     0.28),
    ("a12", "Join the facing at the shoulders", "Unir la vista en los hombros", "assembly", "overlock", True, M, 0.38),
    ("a13", "Pipe the front neck facing", "Ribetear la vista del cuello delantero", "attachment", "flatlock", True,
     M, 0.72),
    ("a14", "Serge the neck", "Sobrehilar el cuello", "attachment", "overlock", True, M, 0.57),
    ("a15", "Sew the neck tuck", "Coser la alforza del cuello", "assembly", "flatlock", True, M, 0.40),
    ("a16", "Sew the V tuck", "Coser la alforza en V", "assembly", "flatlock", True, M, 0.49),
    ("a17", "Attach the centre back label", "Pegar la etiqueta del centro de la espalda", "labeling", "flatlock",
     True, M, 0.46),
    ("a18", "Attach placket and facing", "Pegar tapeta y vista", "attachment", "flatlock", True, M, 0.62),
    ("a19", "Attach neck and facing", "Pegar cuello y vista", "attachment", "flatlock", True, M, 0.89),
    ("a20", "Tack the back piping", "Asegurar el ribete de la espalda", "assembly", "chainstitch", True, M, 0.60),
    ("a21", "Sew the back tuck", "Coser la alforza de la espalda", "assembly", "flatlock", True, M, 0.49),
    ("a22", "Hem the sleeves", "Dobladillar las mangas", "hemming", "flatlock", True, M, 0.67),
    ("a23", "Match sleeves to the body", "Emparejar mangas con el cuerpo", "prep", "manual_table", False, S, 0.31),
    ("a24", "Join sleeves to the body", "Unir mangas al cuerpo", "attachment", "overlock", True, M, 0.90),
    ("a25", "Sew the side seams", "Coser los costados", "closure", "overlock", True, M, 1.10),
    ("a26", "Close the side seam tuck", "Cerrar la alforza del costado", "closure", "flatlock", True, M, 0.39),
    ("a27", "Attach the care label", "Pegar la etiqueta de cuidado", "labeling", "flatlock", True, M, 0.31),
    ("a28", "Hem the body", "Dobladillar el cuerpo", "hemming", "flatlock", True, M, 0.89),
    ("a29", "Make the buttonholes", "Hacer los ojales", "finishing", "buttonhole", True, M, 0.38),
    ("a30", "Sew the buttons", "Pegar los botones", "finishing", "button_sew", True, M, 0.45),
    ("a31", "Button up", "Abotonar", "finishing", "manual_table", False, S, 0.26),
]


def _step(key: str, study: str, en: str, es: str, phase: str, machine: str, from_study: bool, kind: str,
          minutes: float) -> dict[str, Any]:
    return {"key": key, "study": study, "en": en, "es": es, "phase": phase, "machine_type": machine,
            "machine_type_from": "study" if from_study else "estimate", "kind": kind, "smv": minutes,
            "published_smv": minutes}


SEED[STARTER] = {"steps": [
    *(_step(key, "rahman-2023", en, es, phase, machine, False, kind, minutes)
      for key, en, es, phase, machine, kind, minutes in _RAHMAN),
    *(_step(key, "aziz-parvin-2019", en, es, phase, machine, from_study, kind, minutes)
      for key, en, es, phase, machine, from_study, kind, minutes in _AZIZ),
]}
# Each study step's printed SMV, by key: an edit may change a step's SMV, never what the study printed.
PUBLISHED = {step["key"]: (step["study"], step["published_smv"]) for step in SEED[STARTER]["steps"]}


def show(value: Any, limit: int = 40) -> str:
    text = value if isinstance(value, str) else repr(value)
    text = text.replace("\n", " ")
    return f'"{text[:limit]}..."' if len(text) > limit else f'"{text}"'


def _same(text: str) -> str:
    """A name as compared for repeats: case and runs of spaces ignored."""
    return " ".join(text.split()).casefold()


def _names(item: dict[str, Any], label: str, seen: dict[str, set[str]], found: list[str]) -> str:
    """Check an entry's two names, record them as seen, and return how messages name it."""
    shown = show(item["en"]) if isinstance(item.get("en"), str) and item["en"].strip() else label
    for language, word in LANGUAGES:
        name = item.get(language)
        if not isinstance(name, str) or not name.strip():
            found.append(f"{shown}: the {word} name is blank")
        elif len(name) > MAX_NAME:
            found.append(f"{show(name)}: the {word} name is longer than {MAX_NAME} characters")
        elif _same(name) in seen[language]:
            found.append(f"{show(name)}: the {word} name appears twice in this list")
        else:
            seen[language].add(_same(name))
    return shown


def _key(item: dict[str, Any], shown: str, keys: set[str], found: list[str]) -> None:
    key = item.get("key")
    if not isinstance(key, str) or KEY.fullmatch(key) is None:
        found.append(f"{shown}: its key must be lower-case letters, digits, \"_\" or \"-\", at most 64")
    elif key in keys:
        found.append(f"{shown}: its key {show(key)} appears twice in this list")
    else:
        keys.add(key)


def _items(content: Any, field: str, allowed: set[str]) -> list[Any]:
    if not isinstance(content, dict) or set(content) != {field}:
        raise ListError([f"the list must be an object with \"{field}\" only"])
    items = content[field]
    if not isinstance(items, list):
        raise ListError([f"\"{field}\" must be a list"])
    if len(items) > MAX_ENTRIES:
        raise ListError([f"the list has more than {MAX_ENTRIES} entries"])
    found = [f"entry {i + 1}: must be an object with {', '.join(sorted(allowed))}"
             for i, item in enumerate(items) if not isinstance(item, dict) or not set(item) <= allowed]
    if found:
        raise ListError(found)
    return items


def check_entries(name: str, content: Any, other_phase_keys: set[str]) -> dict[str, Any]:
    """Check a list's next version and return it as stored. A phase key the other domain's list holds is refused, so
    two phases of one sequence never share a key."""
    items = _items(content, "entries", {"key", "en", "es"})
    found: list[str] = []
    seen: dict[str, set[str]] = {"en": set(), "es": set()}
    keys: set[str] = set()
    for i, item in enumerate(items):
        shown = _names(item, f"entry {i + 1}", seen, found)
        _key(item, shown, keys, found)
        if name in PHASE_LISTS and item.get("key") in other_phase_keys:
            found.append(f"{shown}: its key {show(item['key'])} is in the other domain's phase list")
    if found:
        raise ListError(found)
    return {"entries": [{"key": item["key"], "en": item["en"].strip(), "es": item["es"].strip()} for item in items]}


def _minutes(item: dict[str, Any], shown: str, found: list[str]) -> None:
    value = item.get("smv")
    if value is None or (isinstance(value, str) and not value.strip()):
        found.append(f"{shown}: the SMV is blank")
    elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        found.append(f"{shown}: the SMV {show(value, 20)} is not a number")
    elif value <= 0:
        found.append(f"{shown}: the SMV must be more than 0")
    elif value > MAX_MINUTES:
        found.append(f"{shown}: the SMV must be at most {MAX_MINUTES} minutes")


STEP_FIELDS = {"key", "study", "en", "es", "phase", "machine_type", "machine_type_from", "kind", "smv",
               "published_smv"}


def check_starter(content: Any) -> dict[str, Any]:
    """Check the starter library's next version and return it as stored. Names are compared for repeats within each
    study, and among the steps added on this install. A step that names a study must be one of that study's steps,
    with the SMV the study prints."""
    items = _items(content, "steps", STEP_FIELDS)
    found: list[str] = []
    seen: dict[Any, dict[str, set[str]]] = {}
    keys: set[str] = set()
    for i, item in enumerate(items):
        study = item.get("study")
        shown = _names(item, f"step {i + 1}", seen.setdefault(study, {"en": set(), "es": set()}), found)
        _key(item, shown, keys, found)
        _minutes(item, shown, found)
        if study is None:
            if "published_smv" in item:
                found.append(f"{shown}: a step added on this install has no published SMV")
            if item.get("machine_type_from") == "study":
                found.append(f"{shown}: a step added on this install has no study to take its machine type from")
        elif PUBLISHED.get(item.get("key")) != (study, item.get("published_smv")):
            found.append(f"{shown}: is not a step of the study {show(study)} with the SMV it prints")
        phase = item.get("phase")
        if not isinstance(phase, str) or KEY.fullmatch(phase) is None:
            found.append(f"{shown}: its phase must be a phase key")
        machine = item.get("machine_type")
        if machine is not None and (not isinstance(machine, str) or KEY.fullmatch(machine) is None):
            found.append(f"{shown}: its machine type must be a machine type's key, or none")
        if item.get("machine_type_from") not in ((None,) if machine is None else ("study", "estimate")):
            found.append(f"{shown}: says where its machine type is from only when it has one (study or estimate)")
        if item.get("kind") not in KINDS:
            found.append(f"{shown}: its kind must be one of {', '.join(KINDS)}")
    if found:
        raise ListError(found)
    return {"steps": [{**item, "en": item["en"].strip(), "es": item["es"].strip()} for item in items]}


def studies(content: dict[str, Any]) -> list[dict[str, Any]]:
    """The two studies, each with how many of its steps a version of the starter library holds and the exact sum of
    their published SMVs, beside the operations and the total the study prints."""
    found = {key: {"steps": 0, "sum": Decimal(0)} for key in STUDY_KEYS}
    for step in content["steps"]:
        if step.get("study") in found:
            found[step["study"]]["steps"] += 1
            found[step["study"]]["sum"] += Decimal(str(step["published_smv"]))
    return [{**study, "steps": found[study["key"]]["steps"], "published_sum": str(found[study["key"]]["sum"])}
            for study in STUDIES]


# The app's rule, decided with the owner on 2026-12-27: a starter step's figure is an SMV, so its basic minutes are
# worked back from it. False turns the rule back: the figure is then used as basic minutes unchanged.
STARTER_FIGURE_IS_SMV = True
ALLOWANCE_FIELDS = ("personal_fatigue_percent", "machine_delay_percent")
MAX_PERCENT = 100  # the format's limit on each allowance (format v1, settings)


def starter_basic_minutes(smv: int | float, kind: str, settings: dict[str, Any]) -> tuple[Fraction, Decimal]:
    """A starter step's basic minutes, exact, and its allowance factor (its own kind's, in these settings): the SMV ÷
    that factor while STARTER_FIGURE_IS_SMV holds, else the SMV unchanged. The one place the rule is applied, for a
    step added in the step editor (starter_basic) and for a teardown's handling (app/teardowns.py). Raises
    allowances.NoRule when no allowance rule applies."""
    operation = {"kind": kind}
    factor = allowances.allowance_factor(operation, settings)
    basic = allowances.basic_from_allowed(smv, operation, settings) if STARTER_FIGURE_IS_SMV \
        else Fraction(allowances.exact(smv))
    return basic, factor


def starter_basic(body: Any) -> dict[str, Any]:
    """A starter step's basic minutes for one step of a version: its SMV ÷ the step's allowance factor in that
    version's settings (app/allowances.py, basic_from_allowed), stored by the figure rule (app/gsd.py, FIGURE_RULE:
    5 places, half up, when the decimal does not end), and the allowed minutes those basic minutes give, which are the
    SMV, or the SMV to 5 places. The request is `{"smv", "kind", "settings"}`; each refusal names the field."""
    if not isinstance(body, dict):
        raise ListError(["the request must be an object with smv, kind and settings"])
    found: list[str] = []
    item = {"smv": body.get("smv")}
    _minutes(item, "the starter step", found)
    kind = body.get("kind")
    if kind not in KINDS:
        found.append(f"the starter step: its kind must be one of {', '.join(KINDS)}")
    settings = body.get("settings")
    if not isinstance(settings, dict):
        found.append("the version's settings must be an object")
    else:
        for field in ALLOWANCE_FIELDS:
            value = settings.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or not 0 <= value <= MAX_PERCENT:
                found.append(f"the version's {field.replace('_', ' ')} {show(value, 20)} must be a number from 0 to "
                             f"{MAX_PERCENT}")
    if found:
        raise ListError(found)
    smv = body["smv"]
    try:
        basic, factor = starter_basic_minutes(smv, kind, settings)
    except allowances.NoRule as exc:
        raise ListError([str(exc)]) from exc
    stored = gsd.stored(basic, "minutes")
    with allowances.exact_arithmetic():
        allowed = allowances.exact(stored) * factor
    return {"smv": allowances.text(allowances.exact(smv)), "allowance_factor": allowances.text(factor),
            "smv_is_allowed": STARTER_FIGURE_IS_SMV, "basic_min": gsd.figure(basic, "minutes"),
            "basic_time_min": stored, "allowed_min": allowances.text(allowed)}
