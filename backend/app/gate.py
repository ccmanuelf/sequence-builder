"""Which requests reach the app at all, before any route or file is served.

In solo mode the one user is Admin with no sign-in (app/accounts.py), so only that user's own machine may reach the app:
a request must come from a loopback address (127.0.0.0/8 or ::1) and name the app by a Host header of localhost,
127.0.0.1 or [::1] on the app's own port. A page on another site the user visits can then not act through the browser
as Admin, and a remote page whose name it points at 127.0.0.1 (DNS rebinding) can neither read nor change anything,
since its requests carry its own name as their Host. An install bound to another host for team mode serves nothing to
other machines while it is in solo mode.

The public demo (SPEC D1; app/demo.py) has a public name and answers any client, so in demo mode neither the client
address nor the Host is checked; it stays in solo mode, and each visitor works in a private copy of the database.

In both modes a change (POST, PUT, PATCH or DELETE) is refused when the browser says it comes from another site
(Sec-Fetch-Site: cross-site), or when it carries an Origin that is not the app's own: the Origin's host and port must be
the Host header's. A reverse proxy in front of a team install keeps the Host header as the browser sent it.
"""

import ipaddress
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
CHANGES = {"POST", "PUT", "PATCH", "DELETE"}
NOT_THIS_MACHINE = ("this install is in solo mode: it answers only on its own machine; an Admin turns team mode on "
                    "to share it")
NOT_LOCALHOST = "this install is in solo mode: open it at localhost, 127.0.0.1 or [::1] on its own port"
CROSS_SITE = "a change sent from another site is refused"
OTHER_ORIGIN = "a change sent from another origin is refused"


def loopback(address: str | None) -> bool:
    """Whether a client address is this machine's own: 127.0.0.0/8 or ::1 (or 127.x written as IPv6)."""
    try:
        found = ipaddress.ip_address(address or "")
    except ValueError:
        return False
    if isinstance(found, ipaddress.IPv6Address) and found.ipv4_mapped is not None:
        found = found.ipv4_mapped
    return found.is_loopback


def _host_and_port(netloc: str, default_port: int) -> tuple[str, int] | None:
    """A Host header's or an origin's host, lowercased, and port, the scheme's default when none is written; None
    for one that does not parse."""
    try:
        parts = urlsplit("//" + netloc)
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname or parts.username is not None or parts.path or parts.query or parts.fragment:
        return None
    return parts.hostname, port if port is not None else default_port


def local_host(host: str | None, scheme: str, port: int | None) -> bool:
    """Whether a Host header names this machine, by localhost, 127.0.0.1 or [::1], on the app's own port."""
    found = _host_and_port(host or "", 443 if scheme == "https" else 80)
    return found is not None and found[0] in LOCAL_NAMES and (port is None or found[1] == port)


def same_origin(origin: str, host: str | None) -> bool:
    """Whether an Origin header is the app's own: an http or https origin whose host and port are the Host header's."""
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https"):
        return False
    default = 443 if parts.scheme == "https" else 80
    found = _host_and_port(parts.netloc, default)
    return found is not None and found == _host_and_port(host or "", default)


def refusal(scope: Scope, team_mode: bool, demo: bool = False) -> str | None:
    """Why a request may not reach the app, or None when it may."""
    headers = Headers(scope=scope)
    if not team_mode and not demo:
        client = scope.get("client")
        if not loopback(client[0] if client else None):
            return NOT_THIS_MACHINE
        server = scope.get("server")
        if not local_host(headers.get("host"), scope.get("scheme", "http"), server[1] if server else None):
            return NOT_LOCALHOST
    if scope["method"] in CHANGES:
        if headers.get("sec-fetch-site", "").lower() == "cross-site":
            return CROSS_SITE
        origin = headers.get("origin")
        if origin is not None and not same_origin(origin, headers.get("host")):
            return OTHER_ORIGIN
    return None


class Gate:
    """The ASGI middleware that applies refusal() to every HTTP request. The app serves no websocket (its startup
    check, app/main.py, stops it if one is added), so only HTTP is checked here."""

    def __init__(self, app: ASGIApp, team_mode: Callable[[], bool], demo: bool = False) -> None:
        self.app = app
        self.team_mode = team_mode
        self.demo = demo

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> Any:
        if scope["type"] == "http":
            # The demo never turns team mode on (app/main.py), so it is not read there.
            why = refusal(scope, False if self.demo else await run_in_threadpool(self.team_mode), self.demo)
            if why is not None:
                await JSONResponse(status_code=403, content={"detail": why})(scope, receive, send)
                return
        await self.app(scope, receive, send)
