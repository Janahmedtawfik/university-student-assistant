"""Demonstration authentication: bcrypt password hashes and server-side sessions.

For a real deployment, replace PasswordProvider with the university's single
sign-on: anything with `authenticate(registration_number, password) -> bool`.
"""
import hashlib
import json
import os
import re
import secrets
import time

import bcrypt

MIN_LENGTH = 10
MAX_BYTES = 72                  # bcrypt ignores anything longer
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
IDLE_TIMEOUT = 30 * 60
ABSOLUTE_TIMEOUT = 8 * 60 * 60
REGISTRATION_NUMBER = re.compile(r"[0-9]{6}")


class LockedOut(Exception):
    """Too many failed attempts."""


def password_problem(password):
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password.encode("utf-8")) > MAX_BYTES:
        return f"Use at most {MAX_BYTES} bytes."
    return None


class PasswordProvider:
    def __init__(self, store, rounds=12):
        self.store = store
        self.rounds = rounds
        # Compared against when the user is unknown, so timing reveals nothing.
        self._dummy = bcrypt.hashpw(secrets.token_bytes(16), bcrypt.gensalt(rounds))

    def has_password(self, registration_number):
        return bool(self.store.query("SELECT 1 FROM credentials WHERE registration_number=?",
                                     (registration_number,)))

    def set_password(self, registration_number, password):
        problem = password_problem(password)
        if problem:
            raise ValueError(problem)
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(self.rounds))
        self.store.query("INSERT OR REPLACE INTO credentials VALUES (?, ?)",
                         (registration_number, hashed))

    def authenticate(self, registration_number, password):
        rows = self.store.query("SELECT password_hash FROM credentials WHERE registration_number=?",
                                (registration_number,))
        candidate = password.encode("utf-8")
        if len(candidate) > MAX_BYTES:
            candidate, rows = b"too long", []
        matches = bcrypt.checkpw(candidate, rows[0][0] if rows else self._dummy)
        return bool(rows) and matches


class Throttle:
    """Locks a key (account or address) after repeated failures."""

    def __init__(self, store, limit=MAX_FAILURES, window=FAILURE_WINDOW, clock=time.time):
        self.store, self.limit, self.window, self.clock = store, limit, window, clock

    def attempt(self, key):
        """Count an attempt before the password is checked, so parallel guesses cannot slip past.

        Returns a ticket to `release` if the attempt succeeds, or None if the key is locked.
        """
        now = self.clock()
        with self.store.transaction() as db:
            db.execute("DELETE FROM login_failures WHERE at<?", (now - self.window,))
            if db.execute("SELECT COUNT(*) FROM login_failures WHERE key=?", (key,)).fetchone()[0] >= self.limit:
                return None
            return db.execute("INSERT INTO login_failures VALUES (?, ?)", (key, now)).lastrowid

    def release(self, ticket):
        self.store.query("DELETE FROM login_failures WHERE rowid=?", (ticket,))

    def clear(self, key):
        self.store.query("DELETE FROM login_failures WHERE key=?", (key,))


class LoginGuard:
    """The three limits on password guessing.

    One account from one address (so a stranger cannot easily lock the owner out),
    one account from anywhere, and one address across all accounts. Only text shaped
    like a registration number is stored, so a password typed in that box is not.
    """

    def __init__(self, store, clock=time.time):
        self.pair = Throttle(store, MAX_FAILURES, clock=clock)
        self.account = Throttle(store, 20, clock=clock)
        self.address = Throttle(store, 30, clock=clock)

    def check(self, registration_number, address, verify):
        """Run `verify()` if allowed. Returns True or False, or raises LockedOut."""
        limits = [(self.address, f"address:{address}")]
        if REGISTRATION_NUMBER.fullmatch(registration_number):
            limits += [(self.pair, f"user:{registration_number}@{address}"),
                       (self.account, f"account:{registration_number}")]
        tickets = []
        for throttle, key in limits:
            ticket = throttle.attempt(key)
            if ticket is None:
                for earlier, number in tickets:
                    earlier.release(number)
                raise LockedOut
            tickets.append((throttle, ticket))
        if not verify():
            return False
        for throttle, ticket in tickets:
            throttle.release(ticket)
        for throttle, key in limits[1:]:
            throttle.clear(key)
        return True


def _digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class Sessions:
    """Sessions live on the server, so logging out really ends them."""

    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock

    def create(self, registration_number):
        token = secrets.token_urlsafe(32)
        now = self.clock()
        self.store.query("DELETE FROM sessions WHERE last_seen<? OR created<?",
                         (now - IDLE_TIMEOUT, now - ABSOLUTE_TIMEOUT))
        self.store.query("INSERT INTO sessions VALUES (?, ?, ?, ?, '{}')",
                         (_digest(token), registration_number, now, now))
        return token

    def resolve(self, token):
        """Return (registration_number, state) for a live session, else None."""
        if not token:
            return None
        rows = self.store.query(
            "SELECT registration_number, created, last_seen, state FROM sessions WHERE token_hash=?",
            (_digest(token),))
        if not rows:
            return None
        registration_number, created, last_seen, state = rows[0]
        now = self.clock()
        if now - last_seen > IDLE_TIMEOUT or now - created > ABSOLUTE_TIMEOUT:
            self.destroy(token)
            return None
        self.store.query("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, _digest(token)))
        return registration_number, json.loads(state)

    def save_state(self, token, state):
        self.store.query("UPDATE sessions SET state=? WHERE token_hash=?",
                         (json.dumps(state), _digest(token)))

    def destroy(self, token):
        if token:
            self.store.query("DELETE FROM sessions WHERE token_hash=?", (_digest(token),))

    def destroy_all(self, registration_number):
        self.store.query("DELETE FROM sessions WHERE registration_number=?", (registration_number,))


def forget_demo_password(instance_dir, registration_number):
    """Drop a demonstration password from the credentials file once its owner changes it."""
    path = instance_dir / "demo_credentials.txt"
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not line.startswith(f"{registration_number}  ")]
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def setup_demo_credentials(provider, registration_numbers, instance_dir, reset=False):
    """Give every demonstration student a password.

    DEMO_PASSWORD (environment or .env) is used for all of them if set. Otherwise
    a random password is generated per student and written to a file in the
    instance folder, which git ignores. Returns the path of that file, or None.
    """
    shared = os.getenv("DEMO_PASSWORD")
    wanted = [r for r in registration_numbers if reset or not provider.has_password(r)]
    if not wanted:
        return None
    lines = []
    for registration_number in wanted:
        password = shared or secrets.token_urlsafe(9)
        provider.set_password(registration_number, password)
        lines.append(f"{registration_number}  {password}")
    if shared:
        return None
    path = instance_dir / "demo_credentials.txt"
    header = "" if path.exists() and not reset else (
        "Synthetic demonstration accounts: registration number and password.\n")
    with open(path, "w" if header else "a", encoding="utf-8") as handle:
        handle.write(header + "\n".join(lines) + "\n")
    return path
