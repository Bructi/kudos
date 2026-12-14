"""Input checks for the Kudos system.

Kept out of the routes so the rules can be read, tested and changed on their
own. Every rule here is a first line of defence, not a replacement for the
administrator review that moderation depends on.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import datetime, timedelta, timezone

MESSAGE_MIN_LENGTH = 2
MESSAGE_MAX_LENGTH = 500
DUPLICATE_WINDOW_HOURS = 24
RATE_LIMIT_PER_HOUR = 10

# Short, obvious blocklist. A real deployment should use a maintained service
# or a reviewed list, and must keep human review in the loop.
BLOCKED_TERMS = (
    "idiot",
    "moron",
    "stupid",
    "loser",
    "shut up",
    "hate you",
    "worthless",
    "incompetent",
)
_LINK_PATTERN = re.compile(r"https?://|www\.", re.IGNORECASE)


class ValidationError(Exception):
    """A submitted value broke a rule. Carries one message per field."""

    def __init__(self, message: str, field: str = "message"):
        super().__init__(message)
        self.message = message
        self.field = field


def clean_message(raw: object) -> str:
    """Return the message as stored text, or raise ValidationError.

    Whitespace is collapsed so a wall of blank lines cannot push real content
    off the feed card. Length is checked after cleaning, so "   " is empty.
    """
    if not isinstance(raw, str):
        raise ValidationError("Message must be text.")
    text = unicodedata.normalize("NFC", raw)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < MESSAGE_MIN_LENGTH:
        raise ValidationError("Write a message of at least 2 characters.")
    if len(text) > MESSAGE_MAX_LENGTH:
        raise ValidationError(f"Keep the message to {MESSAGE_MAX_LENGTH} characters or fewer.")
    if _LINK_PATTERN.search(text):
        raise ValidationError("Links are not allowed in kudos.")
    lowered = text.lower()
    for term in BLOCKED_TERMS:
        if term in lowered:
            raise ValidationError(
                "This message contains language that is not welcome here."
            )
    return text


def normalise_message(text: str) -> str:
    """A comparison key for duplicate detection: case and punctuation ignored."""
    lowered = unicodedata.normalize("NFKD", text).casefold()
    letters = "".join(char for char in lowered if char.isalnum() or char.isspace())
    return re.sub(r"\s+", " ", letters).strip()


def is_duplicate(
    conn: sqlite3.Connection,
    sender_id: int,
    recipient_id: int,
    normalised: str,
    hours: int = DUPLICATE_WINDOW_HOURS,
) -> bool:
    """True if the same sender gave the same text to the same person recently.

    The check looks at every row, hidden or not: a duplicate that an
    administrator already hid must not be submitted again.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    row = conn.execute(
        "SELECT 1 FROM kudos"
        " WHERE sender_id = ? AND recipient_id = ? AND message_normalised = ?"
        "   AND created_at >= ? LIMIT 1",
        (sender_id, recipient_id, normalised, cutoff),
    ).fetchone()
    return row is not None


def kudos_sent_in_last_hour(conn: sqlite3.Connection, sender_id: int) -> int:
    """How many kudos this user sent in the last hour, hidden ones included."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    row = conn.execute(
        "SELECT COUNT(*) FROM kudos WHERE sender_id = ? AND created_at >= ?",
        (sender_id, cutoff),
    ).fetchone()
    return int(row[0])
