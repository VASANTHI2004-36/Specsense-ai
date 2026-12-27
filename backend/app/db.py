"""SQLite persistence layer for users, documents, chunks, and chat history.

All document and chunk queries filter by ``user_id`` to enforce per-user tenant isolation.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    storage_key TEXT NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 1,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, file_hash),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    page_num INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    citations_json TEXT NOT NULL,
                    refused INTEGER NOT NULL DEFAULT 0,
                    provider TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

    # ---- Users ----
    def create_user(self, email: str, full_name: str, password_hash: str) -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO users (email, full_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (email.lower().strip(), full_name.strip(), password_hash, utc_now()),
            )
            row = conn.execute("SELECT id, email, full_name, created_at FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, email, full_name, password_hash, created_at FROM users WHERE email = ?",
                (email.lower().strip(),),
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id, email, full_name, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    # ---- Documents & Chunks ----
    def get_document_by_hash(self, user_id: int, file_hash: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE user_id = ? AND file_hash = ?",
                (user_id, file_hash),
            ).fetchone()
            return dict(row) if row else None

    def create_document_with_chunks(
        self,
        *,
        user_id: int,
        filename: str,
        content_type: str,
        file_hash: str,
        storage_key: str,
        page_count: int,
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO documents
                    (user_id, filename, content_type, file_hash, storage_key, page_count, chunk_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, filename, content_type, file_hash, storage_key, page_count, len(chunks), utc_now()),
            )
            doc_id = cur.lastrowid
            conn.executemany(
                """
                INSERT INTO chunks (document_id, user_id, filename, page_num, chunk_index, content)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (doc_id, user_id, filename, ch["page_num"], ch["chunk_index"], ch["content"])
                    for ch in chunks
                ],
            )
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            return dict(row)

    def list_documents(self, user_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, filename, content_type, file_hash, page_count, chunk_count, created_at "
                "FROM documents WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_document(self, user_id: int, document_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ? AND user_id = ?",
                (document_id, user_id),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id))
            return dict(row)

    def get_chunks_for_user(self, user_id: int, document_ids: list[int] | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if document_ids:
                placeholders = ",".join("?" for _ in document_ids)
                rows = conn.execute(
                    f"SELECT id, document_id, filename, page_num, chunk_index, content "
                    f"FROM chunks WHERE user_id = ? AND document_id IN ({placeholders}) "
                    f"ORDER BY document_id, chunk_index",
                    (user_id, *document_ids),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, document_id, filename, page_num, chunk_index, content "
                    "FROM chunks WHERE user_id = ? ORDER BY document_id, chunk_index",
                    (user_id,),
                ).fetchall()
            return [dict(r) for r in rows]

    # ---- Chat History ----
    def save_chat_turn(
        self,
        *,
        user_id: int,
        question: str,
        answer: str,
        citations: list[dict[str, Any]],
        refused: bool,
        provider: str,
        latency_ms: float,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO chat_history
                    (user_id, question, answer, citations_json, refused, provider, latency_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    question,
                    answer,
                    json.dumps(citations),
                    1 if refused else 0,
                    provider,
                    round(latency_ms, 2),
                    utc_now(),
                ),
            )
            row = conn.execute("SELECT * FROM chat_history WHERE id = ?", (cur.lastrowid,)).fetchone()
            item = dict(row)
            item["citations"] = json.loads(item.pop("citations_json"))
            item["refused"] = bool(item["refused"])
            return item

    def list_chat_history(self, user_id: int, limit: int = 25) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            items: list[dict[str, Any]] = []
            for r in reversed(rows):
                item = dict(r)
                item["citations"] = json.loads(item.pop("citations_json"))
                item["refused"] = bool(item["refused"])
                items.append(item)
            return items
