"""Who may call each route: the one permission table (SPEC AC7, D2).

The four account roles every app of the family shares, least first: a Reader opens and reviews, a Creator also makes and
edits drafts, a PowerUser also releases and sets the values others use, an Admin also manages accounts and turns team
mode on or off. Each route maps to the least role that may call it; a higher role may call it too. "public" routes are
the ones a page needs before anyone signs in. In solo mode the one user is Admin; in team mode the role comes from the
signed-in account (app/accounts.py).

Supervisor, planner-scheduler, line leader and operations manager are positions, not roles. Each scenario's default
owner (SPEC S2, S4 to S7) makes or edits a draft, so each is at least a Creator: a study's approval, a teardown's save and
a parts map's save each save a new version as a draft, and so need a Creator. The engineer is an optional position too
(SPEC: "an optional role, off by default"); its switch changes no permission here, so every floor path completes with it
off (SPEC AC10).
"""

from typing import Any

ROLES = ("reader", "creator", "poweruser", "admin")
RANK = {role: n for n, role in enumerate(ROLES)}
PUBLIC = "public"
# How a role is named in a message, as the page names it.
NAMES = {"reader": "Reader", "creator": "Creator", "poweruser": "PowerUser", "admin": "Admin"}

PERMISSIONS: dict[tuple[str, str], str] = {
    # Before anyone signs in: the page's health check, who is using it, signing in and out.
    ("GET", "/api/health"): PUBLIC,
    ("GET", "/api/session"): PUBLIC,
    ("POST", "/api/session"): PUBLIC,
    ("DELETE", "/api/session"): PUBLIC,
    # A Reader opens and reviews: the front door, versions, the math, exports, and what each capture holds.
    ("GET", "/api/products"): "reader",
    ("GET", "/api/released"): "reader",
    ("GET", "/api/products/{key}/versions"): "reader",
    ("GET", "/api/products/{key}/versions/{version}"): "reader",
    ("GET", "/api/products/{key}/versions/{version}/file"): "reader",
    ("GET", "/api/products/{key}/versions/{version}/export/{kind}"): "reader",
    ("GET", "/api/products/{key}/versions/{version}/minutes"): "reader",
    ("GET", "/api/libraries"): "reader",
    ("GET", "/api/lists"): "reader",
    ("GET", "/api/lists/{name}/versions"): "reader",
    ("GET", "/api/lists/{name}/versions/{version}"): "reader",
    ("GET", "/api/features"): "reader",
    ("GET", "/api/settings"): "reader",
    ("GET", "/api/products/{key}/studies"): "reader",
    ("GET", "/api/studies/{study_id}"): "reader",
    ("GET", "/api/studies/{study_id}/video"): "reader",
    ("GET", "/api/studies/{study_id}/stills/{cycle}"): "reader",
    ("GET", "/api/products/{key}/teardowns"): "reader",
    ("GET", "/api/teardowns"): "reader",
    ("GET", "/api/teardowns/{teardown_id}"): "reader",
    ("GET", "/api/teardowns/{teardown_id}/video"): "reader",
    ("GET", "/api/teardowns/{teardown_id}/stills/{n}"): "reader",
    ("GET", "/api/products/{key}/anatomies"): "reader",
    ("GET", "/api/anatomies"): "reader",
    ("GET", "/api/anatomies/{anatomy_id}"): "reader",
    ("GET", "/api/anatomies/{anatomy_id}/pictures/{n}"): "reader",
    # A Creator makes and edits drafts: new versions (always drafts), imports, studies, teardowns and parts maps, and
    # the step editor's helpers.
    ("POST", "/api/products/{key}/versions"): "creator",
    ("POST", "/api/handoff"): "creator",
    ("POST", "/api/products/{key}/imports"): "creator",
    ("POST", "/api/codes/evaluate"): "creator",
    ("POST", "/api/starter-steps/basic"): "creator",
    ("POST", "/api/products/{key}/studies"): "creator",
    ("PUT", "/api/studies/{study_id}/video"): "creator",
    ("PUT", "/api/studies/{study_id}"): "creator",
    ("PUT", "/api/studies/{study_id}/stills/{cycle}"): "creator",
    ("DELETE", "/api/studies/{study_id}"): "creator",
    ("POST", "/api/studies/{study_id}/approve"): "creator",
    ("POST", "/api/products/{key}/teardowns"): "creator",
    ("PUT", "/api/teardowns/{teardown_id}/video"): "creator",
    ("POST", "/api/teardowns/{teardown_id}/seams"): "creator",
    ("DELETE", "/api/teardowns/{teardown_id}/seams/last"): "creator",
    ("PUT", "/api/teardowns/{teardown_id}/seams/{n}"): "creator",
    ("PUT", "/api/teardowns/{teardown_id}/stills/{n}"): "creator",
    ("DELETE", "/api/teardowns/{teardown_id}"): "creator",
    ("POST", "/api/teardowns/{teardown_id}/save"): "creator",
    ("POST", "/api/products/{key}/anatomies"): "creator",
    ("POST", "/api/anatomies/{anatomy_id}/pictures"): "creator",
    ("DELETE", "/api/anatomies/{anatomy_id}/pictures/{n}"): "creator",
    ("PUT", "/api/anatomies/{anatomy_id}/parts"): "creator",
    ("POST", "/api/anatomies/{anatomy_id}/ai-draft"): "creator",
    ("DELETE", "/api/anatomies/{anatomy_id}"): "creator",
    ("POST", "/api/anatomies/{anatomy_id}/save"): "creator",
    # A PowerUser also releases (SPEC D2) and sets what others use: libraries, built-in lists and the starter library,
    # the AI draft's switch and its notice. Loading the samples saves them released, so it is a release too.
    ("POST", "/api/products/{key}/versions/{version}/release"): "poweruser",
    ("POST", "/api/samples"): "poweruser",
    ("POST", "/api/libraries"): "poweruser",
    ("POST", "/api/lists/{name}/versions"): "poweruser",
    ("PUT", "/api/settings/ai-draft"): "poweruser",
    ("POST", "/api/settings/ai-notice"): "poweruser",
    # An Admin also manages accounts, turns team mode on or off, and switches the engineer position on or off.
    ("GET", "/api/accounts"): "admin",
    ("POST", "/api/accounts"): "admin",
    ("PUT", "/api/accounts/{account_id}"): "admin",
    ("PUT", "/api/accounts/{account_id}/password"): "admin",
    ("PUT", "/api/team"): "admin",
    ("PUT", "/api/settings/engineer-role"): "admin",
}

# What the page may offer, each by the route it calls: the page hides a control its session may not use, and the
# backend refuses the call anyway (the table above is the guard).
ACTIONS: dict[str, tuple[str, str]] = {
    "edit": ("POST", "/api/products/{key}/versions"),
    "release": ("POST", "/api/products/{key}/versions/{version}/release"),
    "load_samples": ("POST", "/api/samples"),
    "approve_study": ("POST", "/api/studies/{study_id}/approve"),
    "save_teardown": ("POST", "/api/teardowns/{teardown_id}/save"),
    "save_anatomy": ("POST", "/api/anatomies/{anatomy_id}/save"),
    "change_settings": ("PUT", "/api/settings/ai-draft"),
    "manage_accounts": ("PUT", "/api/team"),
}


def least_role(method: str, path: str) -> str | None:
    """The least role that may call a route, by its method and path template; None for a route the table does not
    name, which no one may call (and which stops the app at its start, app/main.py)."""
    return PERMISSIONS.get((method, path))


def allows(session: dict[str, Any] | None, method: str, path: str) -> bool:
    """Whether a session may call a route. A session is None in team mode before anyone signs in."""
    need = least_role(method, path)
    if need is None:
        return False
    if need == PUBLIC:
        return True
    return session is not None and RANK[session["role"]] >= RANK[need]


def may(session: dict[str, Any] | None) -> dict[str, bool]:
    """Each action the page offers, and whether this session may take it."""
    return {action: allows(session, *route) for action, route in ACTIONS.items()}


def refusal(session: dict[str, Any] | None, method: str, path: str) -> tuple[int, str] | None:
    """Why a session may not call a route, as a status and a message, or None when it may."""
    if allows(session, method, path):
        return None
    least = least_role(method, path)
    if least is None:
        return 403, f"{method} {path} has no entry in the permission table"
    if session is None:
        return 401, "sign in first: this install is in team mode"
    need = ROLES[RANK[least]:]
    who = " or ".join(("an " if role == "admin" else "a ") + NAMES[role] for role in need)
    return 403, f"only {who} may do this; this session is a {NAMES[session['role']]}"


def missing(routes: list[tuple[str, str]]) -> list[str]:
    """The routes the table does not name, and the entries it holds for no route."""
    named = set(PERMISSIONS)
    found = set(routes)
    return ([f"{method} {path}: no entry in the permission table (app/access.py)" for method, path in sorted(found - named)]
            + [f"{method} {path}: in the permission table, but no such route" for method, path in sorted(named - found)])
