"""SQLite storage for the Kudos system.

One connection per request, opened lazily and closed by the app context.
Run ``python db.py`` to create the database and load the demo users.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'employee'
                          CHECK (role IN ('employee', 'admin')),
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS kudos (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id             INTEGER NOT NULL REFERENCES users(id),
    recipient_id          INTEGER NOT NULL REFERENCES users(id),
    message               TEXT    NOT NULL,
    message_normalised    TEXT    NOT NULL,
    created_at            TEXT    NOT NULL,
    is_visible            INTEGER NOT NULL DEFAULT 1
                                  CHECK (is_visible IN (0, 1)),
    moderated_by          INTEGER REFERENCES users(id),
    moderated_at          TEXT,
    reason_for_moderation TEXT,
    CHECK (sender_id <> recipient_id),
    CHECK (length(message) BETWEEN 1 AND 500)
);

CREATE INDEX IF NOT EXISTS idx_kudos_feed
    ON kudos (is_visible, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_kudos_recipient
    ON kudos (recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_kudos_sender
    ON kudos (sender_id, created_at DESC);

-- A user can report the same kudos once. Reports are evidence, never visible
-- in the public feed.
CREATE TABLE IF NOT EXISTS kudos_reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kudos_id    INTEGER NOT NULL REFERENCES kudos(id) ON DELETE CASCADE,
    reporter_id INTEGER NOT NULL REFERENCES users(id),
    reason      TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'actioned', 'dismissed')),
    created_at  TEXT    NOT NULL,
    UNIQUE (kudos_id, reporter_id)
);

CREATE INDEX IF NOT EXISTS idx_reports_open
    ON kudos_reports (status, kudos_id);

-- Audit trail. It holds a copy of the message on purpose: deleting kudos must
-- not delete the evidence of what was deleted.
CREATE TABLE IF NOT EXISTS moderation_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    kudos_id         INTEGER NOT NULL,
    action           TEXT    NOT NULL
                             CHECK (action IN ('hide', 'restore', 'delete')),
    admin_id         INTEGER NOT NULL REFERENCES users(id),
    reason           TEXT    NOT NULL DEFAULT '',
    message_snapshot TEXT    NOT NULL DEFAULT '',
    created_at       TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_log_kudos ON moderation_log (kudos_id);
"""


def utcnow() -> str:
    """Current time as a sortable ISO 8601 string in UTC."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def iso_hours_ago(hours: int) -> str:
    """The same format, ``hours`` in the past. Safe to compare as a string."""
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a connection with the settings this app depends on."""
    conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    """The connection for the current request."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(db_path: str | Path) -> None:
    """Create the tables. Safe to run more than once."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


DEMO_USERS = [
    ("Alice Nguyen", "alice@datacom.example", "employee"),
    ("Bob Patel", "bob@datacom.example", "employee"),
    ("Carol Smith", "carol@datacom.example", "employee"),
    ("Dave Lee", "dave@datacom.example", "employee"),
    ("Erin Okafor", "erin@datacom.example", "employee"),
    ("Priya Raman", "admin@datacom.example", "admin"),
]
DEMO_PASSWORD = "Password123!"  # demo only, never use a shared password for real


def seed(db_path: str | Path) -> None:
    """Load demo users and a few kudos so the feed is not empty."""
    init_db(db_path)
    conn = connect(db_path)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing:
            print(f"Database already has {existing} users, seed skipped.")
            return
        now = utcnow()
        for name, email, role in DEMO_USERS:
            conn.execute(
                "INSERT INTO users (name, email, password_hash, role, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, email, generate_password_hash(DEMO_PASSWORD), role, now),
            )
        ids = {row["email"]: row["id"] for row in conn.execute("SELECT id, email FROM users")}
        demo_kudos = [
            ("alice@datacom.example", "bob@datacom.example",
             "Thanks for staying late to fix the release script. You saved the sprint."),
            ("bob@datacom.example", "carol@datacom.example",
             "Your documentation for the migration was clear enough to follow on the first try."),
            ("carol@datacom.example", "alice@datacom.example",
             "Great job running the client demo. The questions did not rattle you at all."),
            ("dave@datacom.example", "erin@datacom.example",
             "Thank you for covering my on-call shift at short notice."),
        ]
        from moderation import clean_message, normalise_message  # local import: avoid a cycle

        for sender, recipient, text in demo_kudos:
            cleaned = clean_message(text)
            conn.execute(
                "INSERT INTO kudos (sender_id, recipient_id, message, message_normalised,"
                " created_at) VALUES (?, ?, ?, ?, ?)",
                (ids[sender], ids[recipient], cleaned, normalise_message(cleaned), now),
            )
        conn.commit()
        print(f"Seeded {len(DEMO_USERS)} users and {len(demo_kudos)} kudos.")
    finally:
        conn.close()


if __name__ == "__main__":
    seed(Path(__file__).resolve().parent / "kudos.db")
