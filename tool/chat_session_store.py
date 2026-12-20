"""Durable chat request and SSE event storage.

A request ID is an idempotency key. Reusing it with a different payload is rejected.
Events are append-only and sequence-numbered so a reconnecting client can replay them.
"""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from time import time

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "storage" / "chat_sessions.sqlite3"
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_EVENT_BYTES = 256 * 1024
TERMINAL_STATES = {"completed", "failed", "cancelled"}


def _valid_id(value):
    try:
        return isinstance(value, str) and uuid.UUID(value).hex == value
    except (ValueError, TypeError, AttributeError):
        return False


@contextmanager
def _database(db_path=None):
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    request_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    next_sequence INTEGER NOT NULL DEFAULT 1,
                    error TEXT,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_chat_sessions_conversation
                ON chat_sessions(conversation_id, created_at DESC)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS chat_session_events (
                    request_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    event_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY(request_id, sequence),
                    FOREIGN KEY(request_id) REFERENCES chat_sessions(request_id)
                    ON DELETE CASCADE
                )
            """)
            yield db
    finally:
        db.close()


def create_session(request_id, conversation_id, payload, db_path=None):
    if (
        not _valid_id(request_id)
        or not isinstance(conversation_id, str)
        or not conversation_id
        or len(conversation_id) > 128
        or any(ord(char) < 33 or ord(char) > 126 for char in conversation_id)
    ):
        raise ValueError("Invalid chat session identifier")
    if not isinstance(payload, dict):
        raise ValueError("Invalid chat request payload")
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise ValueError("Chat request payload exceeds the size limit")
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    now = int(time() * 1000)
    with _database(db_path) as db:
        row = db.execute(
            "SELECT * FROM chat_sessions WHERE request_id=?", (request_id,)
        ).fetchone()
        if row:
            if row["conversation_id"] != conversation_id or row["payload_hash"] != digest:
                raise ValueError("Request ID already exists with a different payload")
            return _session_dict(row), False
        db.execute("""
            INSERT INTO chat_sessions(
                request_id, conversation_id, payload_hash, payload_json,
                state, next_sequence, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?)
        """, (request_id, conversation_id, digest, encoded, "running", 1, now, now))
        row = db.execute(
            "SELECT * FROM chat_sessions WHERE request_id=?", (request_id,)
        ).fetchone()
    return _session_dict(row), True


def _session_dict(row):
    return {
        "request_id": row["request_id"],
        "conversation_id": row["conversation_id"],
        "payload": json.loads(row["payload_json"]),
        "state": row["state"],
        "next_sequence": row["next_sequence"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_session(request_id, db_path=None):
    if not _valid_id(request_id):
        raise ValueError("Invalid chat session identifier")
    with _database(db_path) as db:
        row = db.execute(
            "SELECT * FROM chat_sessions WHERE request_id=?", (request_id,)
        ).fetchone()
    return _session_dict(row) if row else None


def append_event(request_id, event, db_path=None):
    if not _valid_id(request_id) or not isinstance(event, dict):
        raise ValueError("Invalid chat event")
    encoded = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_EVENT_BYTES:
        raise ValueError("Chat event exceeds the size limit")
    now = int(time() * 1000)
    with _database(db_path) as db:
        row = db.execute(
            "SELECT state, next_sequence FROM chat_sessions WHERE request_id=?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Chat session does not exist")
        if row["state"] != "running":
            raise ValueError("Cannot append events to a terminal chat session")
        sequence = row["next_sequence"]
        db.execute("""
            INSERT INTO chat_session_events(request_id, sequence, event_json, created_at)
            VALUES(?,?,?,?)
        """, (request_id, sequence, encoded, now))
        db.execute("""
            UPDATE chat_sessions SET next_sequence=?, updated_at=?
            WHERE request_id=? AND state='running'
        """, (sequence + 1, now, request_id))
    return sequence


def get_events(request_id, after_sequence=0, limit=500, db_path=None):
    if not _valid_id(request_id):
        raise ValueError("Invalid chat session identifier")
    if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
        raise ValueError("Invalid event cursor")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("Invalid event page size")
    with _database(db_path) as db:
        rows = db.execute("""
            SELECT sequence, event_json, created_at
            FROM chat_session_events
            WHERE request_id=? AND sequence>?
            ORDER BY sequence ASC LIMIT ?
        """, (request_id, after_sequence, limit)).fetchall()
    return [{
        "sequence": row["sequence"],
        "event": json.loads(row["event_json"]),
        "created_at": row["created_at"],
    } for row in rows]



def recover_interrupted_sessions(db_path=None):
    """Mark requests left running by a previous server process as interrupted."""
    now = int(time() * 1000)
    message = "انقطع الخادم قبل اكتمال الطلب؛ لا تعِد تنفيذ الأدوات تلقائيًا."
    with _database(db_path) as db:
        rows = db.execute(
            "SELECT request_id, next_sequence FROM chat_sessions WHERE state='running'"
        ).fetchall()
        for row in rows:
            event = json.dumps(
                {"type": "error", "error": message},
                ensure_ascii=False, separators=(",", ":"),
            )
            db.execute("""
                INSERT INTO chat_session_events(request_id, sequence, event_json, created_at)
                VALUES(?,?,?,?)
            """, (row["request_id"], row["next_sequence"], event, now))
            db.execute("""
                UPDATE chat_sessions
                SET state='failed', error=?, next_sequence=?, updated_at=?
                WHERE request_id=? AND state='running'
            """, (message, row["next_sequence"] + 1, now, row["request_id"]))
    return len(rows)


def finish_session(request_id, state="completed", error=None, db_path=None):
    if not _valid_id(request_id) or state not in TERMINAL_STATES:
        raise ValueError("Invalid terminal chat session state")
    if error is not None and (not isinstance(error, str) or len(error) > 1000):
        raise ValueError("Invalid chat session error")
    now = int(time() * 1000)
    with _database(db_path) as db:
        cursor = db.execute("""
            UPDATE chat_sessions SET state=?, error=?, updated_at=?
            WHERE request_id=? AND state='running'
        """, (state, error, now, request_id))
        if cursor.rowcount == 0:
            row = db.execute(
                "SELECT state, error FROM chat_sessions WHERE request_id=?", (request_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Chat session does not exist")
            if row["state"] != state or row["error"] != error:
                raise ValueError("Chat session is already terminal")
    return get_session(request_id, db_path)
