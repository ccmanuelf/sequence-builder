"""Team mode: accounts, sign-in and the sessions that follow it (SPEC AC7).

In solo mode, the default, the app runs on its user's own machine with no sign-in, and that one user is Admin. An Admin
turns team mode on by naming their own account and its password first, so the install never ends with no one able to
sign in as an Admin. In team mode every call but a sign-in needs a signed-in account, and the account's role decides
what it may do (app/access.py).

Passwords are kept only as salted scrypt hashes (Python's standard library), compared in constant time. A sign-in
starts a server-side session: a random token in an HttpOnly, SameSite=Strict cookie, kept here only as its SHA-256, with
an expiry, ended by signing out. A few wrong passwords for one account name from one client address make each further
try for that name from that address wait, longer each time, and so do more wrong tries from one address across names; a
right password from another address is not held, so no one can keep an account out by guessing at it. A disabled
account's right password gets the same answer as a wrong one. An account is never removed: it is disabled, which ends
its sessions and keeps its history. Nothing here logs a password or a token, and no answer holds one.
"""

import hashlib
import hmac
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.access import NAMES, ROLES

# The scrypt parameters, in one place: N = 2^14, r = 8, p = 1, the interactive-login parameters of the scrypt paper
# (Percival, "Stronger key derivation via sequential memory-hard functions", 2009, https://www.tarsnap.com/scrypt/scrypt.pdf,
# retrieved 2026-12-28), with a 16-byte salt and a 32-byte key. A stored hash names its own parameters, so a hash made
# with other ones still checks.
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
SALT_BYTES = 16
# Engineering choices (the agent's, 2026-12-28, reversible here): a session lasts 12 hours, about one long shift. Wrong
# passwords are counted per account name and client address: three for one name from one address are free, then each
# further try for that name from that address waits 2 seconds, doubling with each further wrong one, at most 5 minutes;
# ten from one address across names are free, then each further try from that address waits the same way. A count is
# forgotten an hour after its last wrong try.
SESSION_SECONDS = 12 * 60 * 60
FREE_TRIES = 3
ADDRESS_FREE_TRIES = 10
FIRST_WAIT_SECONDS = 2.0
LONGEST_WAIT_SECONDS = 5 * 60
FORGET_SECONDS = 60 * 60
# At least 15 characters: a password is this app's only factor, and NIST SP 800-63B-4, §3.1.1.2 "Password Verifiers",
# says verifiers "SHALL require passwords that are used as a single-factor authentication mechanism to be a minimum of
# 15 characters in length", https://pages.nist.gov/800-63-4/sp800-63b.html (retrieved 2026-12-27). The longest taken
# keeps one hash's work bounded (the agent's call, 2026-12-28), and is above the 64 that section says to permit.
PASSWORD_MIN = 15
PASSWORD_MAX = 1024
NAME_MAX = 64
COOKIE = "sequence_builder_session"

SCHEMA = """
CREATE TABLE IF NOT EXISTS account (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL CHECK (role IN ('reader', 'creator', 'poweruser', 'admin')),
    password_hash TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
    created_at TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS account_is_never_removed BEFORE DELETE ON account
BEGIN SELECT RAISE(ABORT, 'an account is never removed: disable it'); END;
CREATE TABLE IF NOT EXISTS sign_in (
    token_hash TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES account (id),
    signed_in_at TEXT NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS failed_sign_in (
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    failures INTEGER NOT NULL,
    last_at REAL NOT NULL,
    PRIMARY KEY (name, address)
);
"""


class Refused(Exception):
    """A request refused, with its status and a message that names why."""

    def __init__(self, status: int, message: str, wait: float | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.wait = wait


def hash_password(password: str) -> str:
    """A new salted scrypt hash, naming its parameters: scrypt$N$r$p$salt$key, in hex."""
    salt = secrets.token_bytes(SALT_BYTES)
    key = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${key.hex()}"


def check_password(password: str, stored: str) -> bool:
    """Whether a password gives the stored hash, compared in constant time."""
    try:
        kind, n, r, p, salt, key = stored.split("$")
        if kind != "scrypt":
            return False
        expected = bytes.fromhex(key)
        found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                               dklen=len(expected))
    except ValueError:
        return False
    return hmac.compare_digest(found, expected)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def check_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise Refused(422, "name: type the account's name")
    name = name.strip()
    if len(name) > NAME_MAX or any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise Refused(422, f"name: at most {NAME_MAX} characters, with no control characters")
    return name


def check_new_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN:
        raise Refused(422, f"password: at least {PASSWORD_MIN} characters")
    if len(password) > PASSWORD_MAX:
        raise Refused(422, f"password: at most {PASSWORD_MAX} characters")
    return password


def check_role(role: Any) -> str:
    if role not in ROLES:
        raise Refused(422, "role: one of " + ", ".join(NAMES[r] for r in ROLES))
    return str(role)


class Accounts:
    def __init__(self, path: Path, session_seconds: float = SESSION_SECONDS,
                 first_wait_seconds: float = FIRST_WAIT_SECONDS, clock: Callable[[], float] = time.time):
        """The accounts kept in the app's own database. Its install_setting table (app/storage.py) holds the team-mode
        and engineer switches, so Storage opens the database first."""
        self.path = path
        self.session_seconds = session_seconds
        self.first_wait_seconds = first_wait_seconds
        self.clock = clock
        # A hash no password is known for, checked when the name is unknown, so a wrong name takes as long as a wrong
        # password, the first one too.
        self.stand_in = hash_password(secrets.token_hex(16))
        with self._connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _change(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    # The install's switches.

    def _setting(self, db: sqlite3.Connection, name: str) -> bool:
        row = db.execute("SELECT value FROM install_setting WHERE name = ?", (name,)).fetchone()
        return row is not None and row[0] == "on"

    def _set(self, db: sqlite3.Connection, name: str, on: bool) -> None:
        db.execute("INSERT INTO install_setting (name, value, changed_at) VALUES (?, ?, ?) "
                   "ON CONFLICT (name) DO UPDATE SET value = excluded.value, changed_at = excluded.changed_at",
                   (name, "on" if on else "off", _now()))

    def team_mode(self) -> bool:
        with self._connect() as db:
            return self._setting(db, "team_mode")

    def engineer_role(self) -> bool:
        with self._connect() as db:
            return self._setting(db, "engineer_role")

    def set_engineer_role(self, on: bool) -> bool:
        with self._change() as db:
            self._set(db, "engineer_role", on)
        return on

    # Sessions.

    def current(self, token: str | None) -> dict[str, Any] | None:
        """The signed-in account a session token names, while the session lasts and the account is enabled."""
        if not token:
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT account.id, account.name, account.role, sign_in.expires_at FROM sign_in "
                "JOIN account ON account.id = sign_in.account_id WHERE sign_in.token_hash = ? AND account.disabled = 0",
                (token_hash(token),)).fetchone()
        if row is None or row[3] <= self.clock():
            return None
        return {"mode": "team", "account_id": row[0], "name": row[1], "role": row[2]}

    def _start(self, db: sqlite3.Connection, account_id: int) -> str:
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM sign_in WHERE expires_at <= ?", (self.clock(),))
        db.execute("INSERT INTO sign_in (token_hash, account_id, signed_in_at, expires_at) VALUES (?, ?, ?, ?)",
                   (token_hash(token), account_id, _now(), self.clock() + self.session_seconds))
        return token

    def _wait(self, failures: int, free: int) -> float:
        if failures < free:
            return 0.0
        return min(self.first_wait_seconds * 2 ** (failures - free), LONGEST_WAIT_SECONDS)

    def _held(self, db: sqlite3.Connection, key: str, address: str, now: float) -> float:
        """How long a try for a name from an address still waits: the longer of its name's wait from that address and
        the address's own wait across names."""
        row = db.execute("SELECT failures, last_at FROM failed_sign_in WHERE name = ? AND address = ?",
                         (key, address)).fetchone()
        for_name = row[1] + self._wait(row[0], FREE_TRIES) - now if row else 0.0
        total, last = db.execute("SELECT COALESCE(SUM(failures), 0), MAX(last_at) FROM failed_sign_in "
                                 "WHERE address = ?", (address,)).fetchone()
        for_address = last + self._wait(total, ADDRESS_FREE_TRIES) - now if total else 0.0
        return max(for_name, for_address)

    def sign_in(self, name: Any, password: Any, address: str = "unknown") -> str:
        """A new session's token for the account's name and password, from a client's address; refused alike for a
        wrong password, an unknown name or a disabled account, and refused for a try that comes before its wait is
        over."""
        if not isinstance(name, str) or not isinstance(password, str):
            raise Refused(422, "send the account's name and password")
        key = name.strip().casefold()[:NAME_MAX]
        with self._change() as db:
            if not self._setting(db, "team_mode"):
                raise Refused(409, "this install is in solo mode: it has no sign-in")
            now = self.clock()
            db.execute("DELETE FROM failed_sign_in WHERE last_at <= ?", (now - FORGET_SECONDS,))
            left = self._held(db, key, address, now)
            if left > 0:
                raise Refused(429, f"too many wrong passwords from this address: try again in {int(left) + 1} s",
                              wait=left)
            row = db.execute("SELECT id, password_hash, disabled FROM account WHERE name = ?",
                             (name.strip(),)).fetchone()
            right = check_password(password[:PASSWORD_MAX], row[1] if row else self.stand_in) and row is not None
            if right and not row[2]:
                db.execute("DELETE FROM failed_sign_in WHERE name = ? AND address = ?", (key, address))
                return self._start(db, row[0])
            # A disabled account's right password counts and answers as a wrong one, so a try tells a guesser nothing.
            db.execute("INSERT INTO failed_sign_in (name, address, failures, last_at) VALUES (?, ?, 1, ?) "
                       "ON CONFLICT (name, address) DO UPDATE SET failures = failures + 1, last_at = excluded.last_at",
                       (key, address, now))
        raise Refused(401, "the account name or the password is wrong")

    def sign_out(self, token: str | None) -> None:
        if token:
            with self._change() as db:
                db.execute("DELETE FROM sign_in WHERE token_hash = ?", (token_hash(token),))

    # Team mode on and off.

    def turn_on(self, name: Any, password: Any) -> str:
        """Team mode on, with the Admin's own account named first, so they are not locked out: a new Admin account,
        or an enabled Admin account already kept, whose password must be the one given. Returns their session's
        token."""
        name = check_name(name)
        with self._change() as db:
            if self._setting(db, "team_mode"):
                raise Refused(409, "team mode is already on")
            row = db.execute("SELECT id, role, password_hash, disabled FROM account WHERE name = ?", (name,)).fetchone()
            if row is None:
                password = check_new_password(password)
                cursor = db.execute(
                    "INSERT INTO account (name, role, password_hash, created_at, changed_at) VALUES (?, 'admin', ?, ?, ?)",
                    (name, hash_password(password), _now(), _now()))
                account_id = int(cursor.lastrowid or 0)
            else:
                if row[1] != "admin" or row[3]:
                    raise Refused(409, f"{name} is kept as an account that is not an enabled Admin: name your own "
                                       "Admin account")
                if not isinstance(password, str) or not check_password(password[:PASSWORD_MAX], row[2]):
                    raise Refused(401, f"{name} is kept as an Admin account: type its password")
                account_id = row[0]
            self._set(db, "team_mode", True)
            return self._start(db, account_id)

    def turn_off(self) -> None:
        """Back to solo mode: the one user is Admin again, every session ends, and the accounts are kept."""
        with self._change() as db:
            self._set(db, "team_mode", False)
            db.execute("DELETE FROM sign_in")

    # Accounts, the Admin's.

    def _row(self, row: tuple[Any, ...]) -> dict[str, Any]:
        return {"id": row[0], "name": row[1], "role": row[2], "disabled": bool(row[3]), "created_at": row[4],
                "changed_at": row[5]}

    def _account(self, db: sqlite3.Connection, account_id: int) -> dict[str, Any]:
        row = db.execute("SELECT id, name, role, disabled, created_at, changed_at FROM account WHERE id = ?",
                         (account_id,)).fetchone()
        if row is None:
            raise Refused(404, f"account {account_id} is not kept")
        return self._row(row)

    def accounts(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT id, name, role, disabled, created_at, changed_at FROM account "
                              "ORDER BY name COLLATE NOCASE").fetchall()
        return [self._row(row) for row in rows]

    def create(self, name: Any, role: Any, password: Any) -> dict[str, Any]:
        name, role, password = check_name(name), check_role(role), check_new_password(password)
        with self._change() as db:
            if db.execute("SELECT 1 FROM account WHERE name = ?", (name,)).fetchone() is not None:
                raise Refused(409, f"an account named {name} is already kept")
            cursor = db.execute(
                "INSERT INTO account (name, role, password_hash, created_at, changed_at) VALUES (?, ?, ?, ?, ?)",
                (name, role, hash_password(password), _now(), _now()))
            return self._account(db, int(cursor.lastrowid or 0))

    def update(self, account_id: int, role: Any = None, disabled: Any = None) -> dict[str, Any]:
        """An account's role, or its being disabled or enabled again. The last enabled Admin keeps the role and stays
        enabled, so the install always has one. Disabling ends the account's sessions."""
        if role is None and disabled is None:
            raise Refused(422, 'send "role", "disabled" or both')
        if role is not None:
            role = check_role(role)
        if disabled is not None and not isinstance(disabled, bool):
            raise Refused(422, "disabled: true or false")
        with self._change() as db:
            found = self._account(db, account_id)
            new_role = role if role is not None else found["role"]
            new_disabled = disabled if disabled is not None else found["disabled"]
            if found["role"] == "admin" and not found["disabled"] and (new_role != "admin" or new_disabled):
                others = db.execute("SELECT COUNT(*) FROM account WHERE role = 'admin' AND disabled = 0 AND id != ?",
                                    (account_id,)).fetchone()[0]
                if others == 0:
                    raise Refused(409, f"{found['name']} is the last enabled Admin: make another Admin first")
            db.execute("UPDATE account SET role = ?, disabled = ?, changed_at = ? WHERE id = ?",
                       (new_role, int(new_disabled), _now(), account_id))
            if new_disabled:
                db.execute("DELETE FROM sign_in WHERE account_id = ?", (account_id,))
            return self._account(db, account_id)

    def reset_password(self, account_id: int, password: Any) -> dict[str, Any]:
        """A new password set by an Admin; the account's sessions end, so it signs in again with the new one."""
        password = check_new_password(password)
        with self._change() as db:
            found = self._account(db, account_id)
            db.execute("UPDATE account SET password_hash = ?, changed_at = ? WHERE id = ?",
                       (hash_password(password), _now(), account_id))
            db.execute("DELETE FROM sign_in WHERE account_id = ?", (account_id,))
            db.execute("DELETE FROM failed_sign_in WHERE name = ?", (found["name"].casefold(),))
            return self._account(db, account_id)
