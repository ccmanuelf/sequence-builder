"""The Anatomy reveal (SPEC S6, D8): a parts map from product pictures, with draft steps tagged estimated.

Given product pictures or tech-pack pages and no sample, the planner uploads them as pictures (PNG or JPEG), marks
each part as a box on one picture, names it, picks its phase, and picks the library steps it takes: starter steps
(app/builtin_lists.py) and codes of the newest loaded library of each coded system (app/libraries.py). A BasicMOST
library lists sequence models, not steps, so none of its entries is a pick (the agent's call, 2026-12-27, reversible in
PICK_SYSTEMS). Only the newest library of a system is offered: a step's codes are looked up in it at every save
(app/codes.py, recompute).

A pick is written as one id: `starter:<key>` for a starter step, `<system>:<code>` for a library code (MTM-SD:XY1).

Basic time per pick, worked out exact (nothing rounded until the figure rule gives the result, app/gsd.py, FIGURE_RULE):

    starter step     = (SMV) ÷ (the starter step's allowance factor)    app/builtin_lists.py, starter_basic_minutes,
                                                                         the rule "Add from starter library" uses
    library code     = the codes evaluation of that one code           app/codes.py, evaluate, the one function a coded
                                                                         step's codes go through
    part's basic     = Σ(each pick's basic minutes)                    shown on the page, the part's total

A PDF page is not taken: drawing a box on it needs a page renderer the app does not have, so each page goes in as a
PNG or JPEG picture (the agent's call, 2026-12-27: no new dependency).

The save (app/storage.py, save_anatomy) adds one draft step per pick, in the part's phase, per piece, with no
predecessors, numbered after the version's last step, every one tagged estimated (format v1, source): a starter pick as
"Add from starter library" adds one (method estimate, its own kind and machine type, its basic minutes worked back from
its SMV); a library pick as a coded step of its system with that one code, kind manual (the agent's call, 2026-12-27,
reversible in draft_steps), its figures worked out again at the save. Each step's notes name its part and its library
or starter study. The parts map (pictures, boxes, names, and each part's links to its steps' op ids) is frozen with
the version. A later teardown of that version, or of one based on it, may name a part per seam: its save replaces
that part's estimated steps with the teardown's derived steps (app/storage.py, save_teardown), and the map records
the correction.

The AI draft (SPEC D8, Where data goes) is in this module too: off by default, it runs only when a PowerUser or an Admin
switched it on, the page showed the notice and the user confirmed it, the install is not the demo, and the `claude`
executable is found. Before each run the CLI's own login check must report a subscription login
(subscription_refusal); then it runs the Claude Code CLI with no settings file and Read scoped to a temporary folder
holding only copies of the pictures (cli_command, child_env), and its reply is read strictly (parse_reply): a step id not offered, a
malformed box or an extra field is refused by name, never mended. The draft is for the user to review and edit; it
never saves by itself.
"""

from __future__ import annotations

import json
import math
import ntpath
import os
import re
import shutil
import signal
import subprocess
import tempfile
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from app import allowances, builtin_lists, codes, gsd
from app.libraries import SYSTEMS, show

# The pictures a map takes, by their first bytes. A PDF is named so its refusal can say what to do instead.
PICTURE_TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
PDF_START = b"%PDF"
# One picture's size limit and a map's picture count, the agent's call (2026-12-27), reversible here. The page draws a
# picture down to 1600 px on its longest side as a JPEG at quality 0.7 before upload (frontend/src/lib/anatomy.ts,
# PICTURE_SIDE): such a JPEG is well within 2 MB, and a kept map holds at most 20 of them.
MAX_PICTURE_BYTES = 2 * 1024 * 1024
MAX_PICTURES = 20
MAX_PARTS = 200
MAX_PICKS = 100
MAX_NAME = 200
# The systems whose library entries are steps to pick (see the module's notes).
PICK_SYSTEMS = tuple(system for system in SYSTEMS if system != "BasicMOST")
PART_FIELDS = ("name", "phase", "picture", "box", "picks", "ai")
BOX_FIELDS = ("x", "y", "w", "h")
PHASE_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class AnatomyError(ValueError):
    def __init__(self, errors: list[str], status: int = 422):
        self.errors = errors
        self.status = status
        super().__init__("; ".join(errors))


def sniff_picture(head: bytes, kind: str) -> bool:
    return head.startswith(PICTURE_TYPES[kind])


# The picks a part may take.

def options(starter: dict[str, dict[str, Any]], libraries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Every step a part may take, in order: the newest starter library's steps, then each newest library's codes.
    `libraries` maps a system to its newest library as loaded (the stored content)."""
    found = [{"id": f"starter:{step['key']}", "from": "starter", "key": step["key"], "en": step["en"], "es": step["es"],
              "kind": step["kind"], "smv": step["smv"]} for step in starter.values()]
    for system in PICK_SYSTEMS:
        library = libraries.get(system)
        if library is None:
            continue
        found += [{"id": f"{system}:{entry['code']}", "from": "library", "system": system, "key": entry["code"],
                   "en": entry["description"], "es": entry["description"],
                   "library": {"name": library["name"], "version": library["version"]}}
                  for entry in library["codes"]]
    return found


def _box(box: Any, label: str, errors: list[str]) -> dict[str, Any] | None:
    """A box as fractions of the picture's width and height: its left and top edge from 0, its width and height above
    0, inside the picture."""
    if not isinstance(box, dict):
        errors.append(f"{label}: its box is x, y, w and h, fractions of the picture from 0 to 1")
        return None
    extra = sorted(set(box) - set(BOX_FIELDS))
    errors.extend(f"{label}: {show(key)} is not a box field" for key in extra)
    missing = [key for key in BOX_FIELDS if key not in box]
    if missing:
        errors.append(f"{label}: its box needs {', '.join(missing)}")
    values = {}
    for key in BOX_FIELDS:
        value = box.get(key)
        if key in box and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
            errors.append(f"{label}: its box's {key} must be a number")
        elif key in box:
            values[key] = Fraction(allowances.exact(value))
    if extra or missing or len(values) != 4:
        return None
    x, y, w, h = (values[key] for key in BOX_FIELDS)
    ok = True
    if not (0 <= x < 1 and 0 <= y < 1):
        errors.append(f"{label}: its box's x and y must be from 0 to below 1")
        ok = False
    if not (w > 0 and h > 0):
        errors.append(f"{label}: its box's w and h must be above 0")
        ok = False
    elif x + w > 1 or y + h > 1:
        errors.append(f"{label}: its box must stay inside the picture (x + w and y + h at most 1)")
        ok = False
    return {key: box[key] for key in BOX_FIELDS} if ok else None


def repeated_names(names: list[Any], label: Any) -> list[str]:
    """Each part whose name, trimmed and case-folded, an earlier part already has, naming both parts: a name is how
    the steps' notes and a teardown's correction tell the parts apart."""
    seen: dict[str, int] = {}
    errors = []
    for n, name in enumerate(names, start=1):
        if not isinstance(name, str) or not name.strip():
            continue
        key = name.strip().casefold()
        if key in seen:
            errors.append(f"{label(n)}: its name \"{show(name.strip())}\" is the name of {label(seen[key])} too; name "
                          "each part once")
        else:
            seen[key] = n
    return errors


def check_parts(body: Any, pictures: list[int], phase_keys: list[str], pick_ids: set[str],
                has_ai_draft: bool) -> list[dict[str, Any]]:
    """The parts as the page sends them, checked; each refusal names the part and the field. A part may be kept without
    its phase or picks while the map is open; the save asks for both (missing)."""
    if not isinstance(body, dict) or set(body) != {"parts"} or not isinstance(body["parts"], list):
        raise AnatomyError(['send {"parts": [...]}, each part with its name, phase, picture, box and picks'])
    parts = body["parts"]
    if len(parts) > MAX_PARTS:
        raise AnatomyError([f"a parts map has at most {MAX_PARTS} parts"])
    errors: list[str] = []
    kept = []
    for n, part in enumerate(parts, start=1):
        label = f"part {n}"
        if not isinstance(part, dict):
            errors.append(f"{label}: send its name, phase, picture, box and picks")
            continue
        errors.extend(f"{label}: {show(key)} is not a part field" for key in sorted(set(part) - set(PART_FIELDS)))
        name = part.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{label}: name the part")
        elif len(name) > MAX_NAME:
            errors.append(f"{label}: its name is longer than {MAX_NAME} characters")
        phase = part.get("phase")
        if phase is not None and phase not in phase_keys:
            errors.append(f"{label}: pick its phase ({', '.join(phase_keys)})")
        picture = part.get("picture")
        if isinstance(picture, bool) or not isinstance(picture, int) or picture not in pictures:
            errors.append(f"{label}: its picture must be one of the map's pictures"
                          + (f" ({', '.join(map(str, pictures))})" if pictures else ": upload one first"))
        box = _box(part.get("box"), label, errors)
        picks = part.get("picks", [])
        if not isinstance(picks, list) or len(picks) > MAX_PICKS:
            errors.append(f"{label}: its picks are a list of at most {MAX_PICKS} library steps")
            picks = []
        for pick in picks:
            if not isinstance(pick, str) or pick not in pick_ids:
                errors.append(f"{label}: {show(pick)} is not a step of the starter library or of a newest loaded "
                              "library")
        ai = part.get("ai", False)
        if not isinstance(ai, bool):
            errors.append(f"{label}: ai must be true or false")
        elif ai and not has_ai_draft:
            errors.append(f"{label}: no AI draft was made for this map, so no part came from one")
        if isinstance(name, str) and box is not None:
            kept.append({"name": name.strip(), "phase": phase, "picture": picture, "box": box, "picks": list(picks),
                         "ai": ai is True})
    errors.extend(repeated_names([part.get("name") if isinstance(part, dict) else None for part in parts],
                                 lambda n: f"part {n}"))
    if errors:
        raise AnatomyError(errors)
    return kept


def missing(parts: list[dict[str, Any]]) -> list[str]:
    """What the save still needs, part by part: its phase and at least one step."""
    found = []
    for n, part in enumerate(parts, start=1):
        if part.get("phase") is None:
            found.append(f"part {n}: pick its phase")
        if not part.get("picks"):
            found.append(f"part {n}: pick at least one library step")
    return found


# A part's figures.

def figures(part: dict[str, Any], settings: dict[str, Any], starter: dict[str, dict[str, Any]],
            lookup: dict[str, codes.Library], by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Each pick's basic minutes and the part's: a starter step's SMV ÷ its own allowance factor, a library code by the
    codes evaluation. `lookup` maps a system to its newest library as app/codes.py takes it."""
    errors: list[str] = []
    rows = []
    total = Fraction(0)
    for pick in part["picks"]:
        option = by_id.get(pick)
        if option is None:
            errors.append(f"{show(pick)}: not in the newest starter library or loaded libraries")
            continue
        if option["from"] == "starter":
            step = starter[option["key"]]
            try:
                basic, factor = builtin_lists.starter_basic_minutes(step["smv"], step["kind"], settings)
            except allowances.NoRule as exc:
                errors.append(str(exc))
                continue
            total += basic
            rows.append({"id": pick, "from": "starter", "key": step["key"], "en": step["en"], "es": step["es"],
                         "kind": step["kind"], "study": step.get("study"), "machine_type": step.get("machine_type"),
                         "smv": allowances.text(allowances.exact(step["smv"])),
                         "allowance_factor": allowances.text(factor), "basic_min": gsd.figure(basic, "minutes"),
                         "stored": gsd.stored(basic, "minutes")})
            continue
        try:
            answer = codes.evaluate(option["system"], option["key"], settings["pace_level"],
                                    lookup.get(option["system"]), settings.get("speed_term"), None)
        except codes.CodeError as exc:
            errors.extend(exc.errors)
            continue
        basic = Fraction(Decimal(answer["basic_min"]))
        total += basic
        rows.append({"id": pick, "from": "library", "system": option["system"], "key": option["key"],
                     "en": option["en"], "es": option["es"], "library": answer["library"],
                     "tmu": answer["tmu_sum"], "minutes_per_tmu": answer["minutes_per_tmu"],
                     "basic_min": answer["basic_min"]})
    return {"errors": errors, "picks": rows, "basic_min": None if errors else gsd.figure(total, "minutes")}


def _study_name(key: Any) -> str:
    study = next((study for study in builtin_lists.STUDIES if study["key"] == key), None)
    return study["short"] if study else "added on this install"


def draft_steps(part: dict[str, Any], answer: dict[str, Any], anatomy_id: int, n: int, lang: str,
                machine_types: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The part's picks as the save adds them, each with its op id; the save numbers them and makes an op id already
    in the version unique. A part from an AI draft says so in each step's notes."""
    where = f"Estimated by anatomy reveal {anatomy_id}, part {n} (\"{part['name']}\")"
    reviewed = "; the part came from an AI draft the user reviewed" if part.get("ai") else ""
    machines = {entry["key"]: entry["en"] for entry in machine_types}
    steps = []
    for i, item in enumerate(answer["picks"], start=1):
        step: dict[str, Any] = {"op_id": f"A{anatomy_id}-{n}-{i}", "phase": part["phase"], "predecessors": [],
                                "time_basis": "per_piece", "source": "estimated"}
        if item["from"] == "starter":
            step |= {"operation": item[lang], "kind": item["kind"], "method": "estimate",
                     "basic_time_min": item["stored"],
                     "notes": (f"{where}: starter step \"{item['en']}\", {_study_name(item.get('study'))}, estimate"
                               f"{reviewed}")}
            machine = item.get("machine_type")
            if machine:
                step["machine_tool"] = machines.get(machine, machine)
        else:
            library = item["library"]
            # The basic minutes and TMU are worked out again from the code at the save (app/codes.py, recompute).
            step |= {"operation": item["en"], "kind": "manual", "method": item["system"], "codes": item["key"],
                     "basic_time_min": 0,
                     "notes": (f"{where}: {item['system']} library \"{library['name']}\" {library['version']}, "
                               f"code {item['key']}, estimate{reviewed}")}
        steps.append(step)
    return steps


# The AI draft (SPEC D8). Nothing here runs unless the route's four conditions hold (app/main.py, ai_draft).

# How long one draft may take before the CLI is stopped, how many turns it may take, and how long the login check may
# take: the agent's call, 2026-12-27, reversible here.
AI_TIMEOUT_SECONDS = 300
AI_MAX_TURNS = 30
AUTH_TIMEOUT_SECONDS = 30
# The child's environment: only these variables pass, so the CLI runs on its own subscription login and nothing else.
CHILD_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TMPDIR", "TMP", "TEMP",
             "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
             # Windows: where the CLI and its login are found.
             "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATHEXT", "COMSPEC")
# Never passed, whatever the allowlist says: an API key or another provider would bill outside the subscription.
FORBIDDEN_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")
FORBIDDEN_PREFIXES = ("ANTHROPIC_", "AWS_")
REPLY_FIELDS = ("name", "picture", "box", "steps")
SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg"}


def forbidden(name: str) -> bool:
    return name in FORBIDDEN_ENV or name.startswith(FORBIDDEN_PREFIXES)


def child_env(environ: dict[str, str] | os._Environ[str] | None = None) -> dict[str, str]:
    """The CLI's environment: the allowlisted variables of this one, none of them forbidden."""
    source = os.environ if environ is None else environ
    return {name: source[name] for name in CHILD_ENV if name in source and not forbidden(name)}


def cli_path() -> str | None:
    """The `claude` executable on this install's PATH, or None."""
    return shutil.which("claude")


def windows() -> bool:
    return os.name == "nt"


def read_rule(folder: str, on_windows: bool | None = None) -> str:
    """The one Read permission the draft gets: the temporary folder and what is under it, by its resolved path, so a
    symlinked temporary folder (macOS /var -> /private/var) is the folder the CLI sees. The CLI's own rule syntax, read
    from its package: a pattern that starts with // is an absolute path, and on Windows //c/... names drive C:. A
    path holding ")" cannot be written in a rule, so it is refused rather than widened."""
    on_windows = windows() if on_windows is None else on_windows
    if on_windows:
        drive, rest = ntpath.splitdrive(folder)
        path = f"{drive[:1].lower()}{rest.replace(chr(92), '/')}"
    else:
        path = folder.lstrip("/")
    if ")" in path:
        raise AnatomyError([f"the temporary folder {show(folder)} cannot be named in a Read permission; nothing was "
                            "drafted"], 500)
    return f"Read(//{path.rstrip('/')}/**)"


def cli_command(executable: str, folder: str) -> list[str]:
    """The one place the draft's flags are written. Print mode, reading the prompt from standard input, with JSON
    output; no setting source, so no settings.json of the user, project or folder loads (its env block or an
    apiKeyHelper could switch the CLI to API billing); the Read tool only, allowed without a prompt inside the
    temporary folder alone (dontAsk refuses anything else); no MCP server; no saved session; no skills; a cap on turns.
    The flags are those the installed CLI's own option list names (--print, --output-format, --setting-sources,
    --tools, --allowedTools, --permission-mode, --strict-mcp-config, --no-session-persistence,
    --disable-slash-commands, --max-turns), read from the package without running it."""
    return [executable, "--print", "--output-format", "json", "--setting-sources", "", "--tools", "Read",
            "--allowedTools", read_rule(os.path.realpath(folder)), "--permission-mode", "dontAsk",
            "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands", "--max-turns",
            str(AI_MAX_TURNS)]


def auth_command(executable: str) -> list[str]:
    """The login check: `claude auth status --json`, a read of the CLI's own stored login (its option list names the
    subcommand and --json)."""
    return [executable, "auth", "status", "--json"]


def subscription_refusal(status: Any) -> str | None:
    """None when the CLI's login, as `claude auth status --json` reports it, bills the subscription; otherwise what is
    wrong, by name. Every field check of the guarantee is here, and nowhere else. To reverse one (for example to allow
    another login method), change its line below and its test in tests/test_anatomy_ai.py; removing the call in
    run_cli turns the whole check off.
    - loggedIn is true;
    - authMethod is claude.ai (the subscription's own login) or oauth_token (CLAUDE_CODE_OAUTH_TOKEN, a token made by
      `claude setup-token` from the subscription);
    - apiProvider is firstParty (not Bedrock, Vertex or Foundry);
    - no apiKeySource is named (an API key in use, including a key /login made);
    - with claude.ai, a subscriptionType is set."""
    if not isinstance(status, dict):
        return "its login status is not a JSON object"
    if status.get("loggedIn") is not True:
        return "it is not logged in (loggedIn is not true)"
    method = status.get("authMethod")
    if method not in ("claude.ai", "oauth_token"):
        return f"its authMethod is {show(method)}, not claude.ai or oauth_token"
    if status.get("apiProvider") != "firstParty":
        return f"its apiProvider is {show(status.get('apiProvider'))}, not firstParty"
    if "apiKeySource" in status:
        return f"it names an apiKeySource ({show(status['apiKeySource'])})"
    if method == "claude.ai" and not (isinstance(status.get("subscriptionType"), str)
                                      and status["subscriptionType"].strip()):
        return "its claude.ai login names no subscriptionType"
    return None


def start_child(command: list[str], folder: str, on_windows: bool | None = None,
                popen: Any = subprocess.Popen) -> Any:
    """The CLI started with the allowlisted environment, in its own process group (Windows) or session (elsewhere), so
    stop_tree can end it with every process it started."""
    on_windows = windows() if on_windows is None else on_windows
    group = ({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)} if on_windows
             else {"start_new_session": True})
    try:
        return popen(command, cwd=folder, env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, **group)
    except OSError as exc:
        raise AnatomyError([f"the Claude Code CLI could not be started: {exc.strerror or exc}"], 502) from exc


def stop_tree(child: Any, on_windows: bool | None = None, run: Any = subprocess.run,
              killpg: Any = getattr(os, "killpg", None)) -> None:
    """Ends the child and every process it started. On Windows `which` finds claude.cmd, and killing it ends cmd.exe
    but not node, which keeps the pipes open: taskkill /T /F ends the tree. Elsewhere the child leads its own session,
    so its process group is killed."""
    on_windows = windows() if on_windows is None else on_windows
    if on_windows:
        try:
            run(["taskkill", "/T", "/F", "/PID", str(child.pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=AUTH_TIMEOUT_SECONDS, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            killpg(child.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, TypeError):
            pass
    try:
        child.kill()
    except OSError:
        pass


def run_child(command: list[str], folder: str, stdin: bytes, timeout: float) -> tuple[int, str] | None:
    """Runs one CLI command to its end; None when it was stopped past the timeout."""
    child = start_child(command, folder)
    try:
        out, _err = child.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        stop_tree(child)
        try:
            child.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        return None
    return child.returncode, out.decode("utf-8", errors="replace")


def check_login(executable: str, folder: str) -> None:
    """Refuses the draft, by name, unless the CLI's login bills the subscription (subscription_refusal)."""
    ran = run_child(auth_command(executable), folder, b"", AUTH_TIMEOUT_SECONDS)
    if ran is None:
        raise AnatomyError([f"the Claude Code CLI's login check took longer than {AUTH_TIMEOUT_SECONDS:g} s; nothing "
                            "was drafted"], 504)
    try:
        status = json.loads(ran[1])
    except ValueError:
        status = None
    why = subscription_refusal(status)
    if why is not None:
        raise AnatomyError([f"the AI draft runs only on a Claude subscription login, and the Claude Code CLI's login "
                            f"is not one: {why}; nothing was sent"], 403)


def prompt(pick_options: list[dict[str, Any]], pictures: list[tuple[int, str]]) -> str:
    """The prompt: the pictures by file name and number, the reply's exact shape, and the steps by id and name."""
    files = "\n".join(f"- {name}: picture {n}" for n, name in pictures)
    steps = "\n".join(f"- {option['id']}: {option['en']}" for option in pick_options)
    return (
        "Draft a parts map of the product in these pictures, in the current folder. Read each picture with the Read "
        "tool.\n" + files + "\n\n"
        "Mark each part of the product you can see as one box on one picture, name the part in a few words, and list "
        "the steps it takes to make, by id, from the list below only. If no step fits a part, give it an empty list.\n"
        "Reply with one JSON object and nothing else, exactly of this shape:\n"
        '{"parts": [{"name": "Sleeve", "picture": 1, "box": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.25}, '
        '"steps": ["an id from the list"]}]}\n'
        "x and y are the box's left and top edges, w and h its width and height, each a fraction of the picture's "
        "width or height, from 0 to 1; the box stays inside the picture. Give no other field.\n\n"
        "Steps (id: name):\n" + steps + "\n"
    )


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise AnatomyError([f"the AI draft names {show(repeated[0])} twice in one object"], 502)
    return dict(pairs)


def _refuse_constant(name: str) -> Any:
    raise AnatomyError([f"the AI draft holds {name}, which is not a number"], 502)


def parse_reply(stdout: str, pick_ids: set[str], pictures: list[int]) -> list[dict[str, Any]]:
    """The CLI's JSON output, read strictly into draft parts. The CLI's own envelope must be a successful result; its
    text must be one JSON object (a single ```json fence around it is taken off), holding `parts` and nothing else;
    each part its name, picture, box and steps and nothing else; every step an id offered. Anything else is refused,
    naming it."""
    try:
        envelope = json.loads(stdout)
    except ValueError as exc:
        raise AnatomyError(["the Claude Code CLI's output is not JSON"], 502) from exc
    if not isinstance(envelope, dict) or envelope.get("type") != "result":
        raise AnatomyError(["the Claude Code CLI's output is not a result"], 502)
    if envelope.get("is_error") is not False or envelope.get("subtype") != "success":
        said = envelope.get("result")
        raise AnatomyError(["the Claude Code CLI answered with an error"
                            + (f": {show(said, 200)}" if isinstance(said, str) and said else "")], 502)
    text = envelope.get("result")
    if not isinstance(text, str):
        raise AnatomyError(["the Claude Code CLI's result holds no text"], 502)
    text = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\n(.*)\n```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        reply = json.loads(text, object_pairs_hook=_no_repeats, parse_constant=_refuse_constant)
    except AnatomyError:
        raise
    except ValueError as exc:
        raise AnatomyError(["the AI draft is not one JSON object"], 502) from exc
    if not isinstance(reply, dict):
        raise AnatomyError(["the AI draft is not one JSON object"], 502)
    errors = [f"the AI draft: {show(key)} is not a field of the reply" for key in sorted(set(reply) - {"parts"})]
    parts = reply.get("parts")
    if not isinstance(parts, list) or not parts:
        errors.append("the AI draft names no part")
        parts = []
    elif len(parts) > MAX_PARTS:
        errors.append(f"the AI draft names more than {MAX_PARTS} parts")
        parts = []
    drafted = []
    for n, part in enumerate(parts, start=1):
        label = f"the AI draft's part {n}"
        if not isinstance(part, dict):
            errors.append(f"{label}: is not an object")
            continue
        errors.extend(f"{label}: {show(key)} is not a part field" for key in sorted(set(part) - set(REPLY_FIELDS)))
        errors.extend(f"{label}: its {key} is missing" for key in REPLY_FIELDS if key not in part)
        name = part.get("name")
        if "name" in part and (not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME):
            errors.append(f"{label}: its name must be text of 1 to {MAX_NAME} characters")
        picture = part.get("picture")
        if "picture" in part and (isinstance(picture, bool) or not isinstance(picture, int) or picture not in pictures):
            errors.append(f"{label}: picture {show(picture)} is not one of the map's pictures "
                          f"({', '.join(map(str, pictures))})")
        box = _box(part["box"], label, errors) if "box" in part else None
        steps = part.get("steps")
        if "steps" in part and (not isinstance(steps, list) or len(steps) > MAX_PICKS):
            errors.append(f"{label}: its steps must be a list of at most {MAX_PICKS} ids")
            steps = []
        for step in steps or []:
            if not isinstance(step, str) or step not in pick_ids:
                errors.append(f"{label}: step {show(step)} is not in the library list it was given")
        drafted.append({"name": name.strip() if isinstance(name, str) else name, "phase": None, "picture": picture,
                        "box": box, "picks": steps, "ai": True})
    errors.extend(repeated_names([part.get("name") if isinstance(part, dict) else None for part in parts],
                                 lambda n: f"the AI draft's part {n}"))
    if errors:
        raise AnatomyError(errors, 502)
    return drafted


def run_cli(executable: str, pictures: list[tuple[int, str, bytes]], text: str,
            timeout: float = AI_TIMEOUT_SECONDS) -> str:
    """Check the CLI's login (check_login), then run the CLI once, in a new temporary folder holding only copies of
    the pictures, with the allowlisted environment; return its standard output. Stopped, with every process it
    started, past the timeout. A refused login starts no draft."""
    with tempfile.TemporaryDirectory(prefix="anatomy-") as folder:
        check_login(executable, folder)
        for (n, name), (_n, _media, raw) in zip(picture_names(pictures), pictures, strict=True):
            (Path(folder) / name).write_bytes(raw)
        ran = run_child(cli_command(executable, folder), folder, text.encode(), timeout)
        if ran is None:
            raise AnatomyError([f"the AI draft took longer than {timeout:g} s and was stopped; nothing was drafted"],
                               504)
        code, out = ran
        if code != 0:
            raise AnatomyError([f"the Claude Code CLI stopped with exit code {code}; nothing was drafted"], 502)
        return out


def picture_names(pictures: list[tuple[int, str, bytes]]) -> list[tuple[int, str]]:
    return [(n, f"picture-{n}{SUFFIX[media]}") for n, media, _ in pictures]
