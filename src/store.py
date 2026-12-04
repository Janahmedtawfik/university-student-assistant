"""SQLite storage for everything the application itself changes.

Academic records stay in the CSV files (later: PostgreSQL or a university API).
This database holds password hashes, sessions, login failures, task completion
and settings.
"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS credentials (
    registration_number TEXT PRIMARY KEY, password_hash BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, registration_number TEXT NOT NULL,
    created REAL NOT NULL, last_seen REAL NOT NULL, state TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS login_failures (key TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS task_state (
    registration_number TEXT NOT NULL, deadline_id TEXT NOT NULL,
    status TEXT NOT NULL, updated TEXT NOT NULL,
    PRIMARY KEY (registration_number, deadline_id));
CREATE TABLE IF NOT EXISTS settings (
    registration_number TEXT PRIMARY KEY, reminder_days INTEGER NOT NULL);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as connection:
            connection.executescript(SCHEMA)

    def query(self, sql, values=()):
        """Run one parameterised statement in its own transaction and return all rows."""
        with closing(sqlite3.connect(self.path, timeout=10)) as connection:
            with connection:
                return connection.execute(sql, values).fetchall()

    @contextmanager
    def transaction(self):
        """Several statements that no other writer can interleave with."""
        with closing(sqlite3.connect(self.path, timeout=10, isolation_level=None)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
