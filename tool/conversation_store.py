"""Durable, isolated conversation storage for the local RA7IM server."""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "storage" / "conversations.sqlite3"
MAX_CONVERSATIONS = 200
MAX_MESSAGES = 1000
MAX_CONVERSATION_BYTES = 2 * 1024 * 1024
MESSAGE_FIELDS = {
    "role", "text", "attachments", "attachment_id", "attachment_name",
    "attachment_type", "skill_attachment_id", "skill_id",
    "question_task_id", "question_skill_id", "is_question",
    "question_text", "question_options",
}
ATTACHMENT_FIELDS = {
    "name", "type", "attachment_id", "skill_attachment_id", "skill_id",
}


def _valid_id(value):
    try:
        return isinstance(value, str) and uuid.UUID(value).hex == value
    except (ValueError, TypeError, AttributeError):
        return False


def _connect(db_path=None):
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            project_id TEXT,
            messages_json TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )
    """)
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_conversations_updated "
        "ON conversations(updated_at DESC)"
    )
    return connection




@contextmanager
def _database(db_path=None):
    db = _connect(db_path)
    try:
        with db:
            yield db
    finally:
        db.close()


def _normalize_messages(messages):
    if not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
        raise ValueError("سجل المحادثة غير صالح أو يتجاوز الحد")
    normalized = []
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}:
            raise ValueError("رسالة المحادثة غير صالحة")
        message = {key: item[key] for key in MESSAGE_FIELDS if key in item}
        if not isinstance(message.get("text", ""), str):
            raise ValueError("نص الرسالة غير صالح")
        if len(message.get("text", "")) > 500_000:
            raise ValueError("إحدى الرسائل تتجاوز الحد المسموح")
        attachments = message.get("attachments", [])
        if not isinstance(attachments, list) or len(attachments) > 10:
            raise ValueError("قائمة المرفقات غير صالحة")
        clean_attachments = []
        for attachment in attachments:
            if not isinstance(attachment, dict):
                raise ValueError("بيانات المرفق غير صالحة")
            clean = {k: attachment[k] for k in ATTACHMENT_FIELDS if k in attachment}
            if clean.get("type") not in {"skill", "audio", "image", "file"}:
                raise ValueError("نوع المرفق غير صالح")
            if not isinstance(clean.get("name", ""), str) or len(clean.get("name", "")) > 255:
                raise ValueError("اسم المرفق غير صالح")
            clean_attachments.append(clean)
        if "attachments" in message:
            message["attachments"] = clean_attachments
        if "question_options" in message:
            options = message["question_options"]
            if not isinstance(options, list) or len(options) > 20 or any(
                not isinstance(option, str) or len(option) > 500 for option in options
            ):
                raise ValueError("خيارات السؤال غير صالحة")
        normalized.append(message)
    encoded = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_CONVERSATION_BYTES:
        raise ValueError("حجم المحادثة يتجاوز 2MB")
    return encoded


def save_conversation(payload, db_path=None):
    if not isinstance(payload, dict):
        raise ValueError("بيانات المحادثة غير صالحة")
    conversation_id = payload.get("id")
    if not _valid_id(conversation_id):
        raise ValueError("معرّف المحادثة غير صالح")
    title = payload.get("title", "محادثة جديدة")
    project_id = payload.get("project_id")
    updated_at = payload.get("updated_at")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        raise ValueError("عنوان المحادثة غير صالح")
    if project_id is not None and (
        not isinstance(project_id, str) or len(project_id) > 80
    ):
        raise ValueError("معرّف المشروع غير صالح")
    if isinstance(updated_at, bool) or not isinstance(updated_at, int) or updated_at < 0:
        raise ValueError("تاريخ تحديث المحادثة غير صالح")
    messages_json = _normalize_messages(payload.get("messages"))
    with _database(db_path) as db:
        existing = db.execute(
            "SELECT created_at, updated_at FROM conversations WHERE id=?",
            (conversation_id,),
        ).fetchone()
        created_at = existing["created_at"] if existing else updated_at
        if existing and updated_at < existing["updated_at"]:
            return get_conversation(conversation_id, db_path)
        if not existing:
            count = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            if count >= MAX_CONVERSATIONS:
                raise ValueError("وصل التخزين إلى الحد الأقصى للمحادثات")
        db.execute("""
            INSERT INTO conversations(id,title,project_id,messages_json,created_at,updated_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title,
                project_id=excluded.project_id,
                messages_json=excluded.messages_json,
                updated_at=excluded.updated_at
        """, (conversation_id, title.strip(), project_id, messages_json, created_at, updated_at))
    return get_conversation(conversation_id, db_path)


def get_conversation(conversation_id, db_path=None):
    if not _valid_id(conversation_id):
        raise ValueError("معرّف المحادثة غير صالح")
    with _database(db_path) as db:
        row = db.execute(
            "SELECT * FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"], "title": row["title"],
        "project_id": row["project_id"],
        "messages": json.loads(row["messages_json"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def list_conversations(db_path=None):
    with _database(db_path) as db:
        rows = db.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (MAX_CONVERSATIONS,),
        ).fetchall()
    return [{
        "id": row["id"], "title": row["title"],
        "project_id": row["project_id"],
        "messages": json.loads(row["messages_json"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    } for row in rows]


def delete_conversation(conversation_id, db_path=None):
    if not _valid_id(conversation_id):
        raise ValueError("معرّف المحادثة غير صالح")
    with _database(db_path) as db:
        cursor = db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
        return cursor.rowcount > 0
