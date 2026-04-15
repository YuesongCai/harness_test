"""
MemoryStore — the thinnest possible CRUD layer over SQLite.

Why SQLite? Because `python run_demo.py` should just work with zero setup.
In production this would be PostgreSQL with pgvector + RLS. The schema.sql
file is written in the ANSI subset so porting is a 10-line diff.

Design rule: this file does NOT know anything about LLMs, prompts, or tools.
It's pure data plumbing. If you find yourself reaching for an LLM here,
you're in the wrong file — go to writer.py.
"""
from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


@dataclass
class MemoryRecord:
    """A single memory row. Dumb data carrier — no behavior."""
    id: str
    tenant_id: str
    rm_user_id: str
    client_id: Optional[str]
    memory_type: str            # 'rm_profile' | 'client_context' | 'workflow_state'
    content: str                # markdown bullet list
    token_count: int
    version: int
    created_at: str
    updated_at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    """
    Owns the SQLite connection and exposes narrow, intention-revealing methods.
    No transactions are exposed — each public method is its own unit of work.
    """

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: the memory writer runs in a background
        # thread; we serialize access with `_lock` below instead.
        self._conn = sqlite3.connect(
            str(self.db_path), isolation_level=None, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        schema_sql = (Path(__file__).parent / "schema.sql").read_text()
        self._conn.executescript(schema_sql)

    # ------------------------------------------------------------------ reads

    def get(
        self,
        tenant_id: str,
        rm_user_id: str,
        client_id: Optional[str],
        memory_type: str,
    ) -> Optional[MemoryRecord]:
        with self._lock:
            cur = self._conn.execute(
                """SELECT * FROM conversation_memories
                   WHERE tenant_id = ? AND rm_user_id = ?
                     AND (client_id IS ? OR client_id = ?)
                     AND memory_type = ?""",
                (tenant_id, rm_user_id, client_id, client_id, memory_type),
            )
            row = cur.fetchone()
        return _row_to_record(row) if row else None

    def list_audit(
        self, tenant_id: str, rm_user_id: str, limit: int = 50
    ) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(
                """SELECT * FROM memory_audit_log
                   WHERE tenant_id = ? AND rm_user_id = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (tenant_id, rm_user_id, limit),
            )
            rows = cur.fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ writes

    def upsert(
        self,
        *,
        tenant_id: str,
        rm_user_id: str,
        client_id: Optional[str],
        memory_type: str,
        new_content: str,
        token_count: int,
        change_source: str,
        conversation_id: Optional[str] = None,
        model_used: Optional[str] = None,
    ) -> MemoryRecord:
        """
        Insert-or-update in a single call. Always writes an audit row.
        Returns the resulting record.
        """
        existing = self.get(tenant_id, rm_user_id, client_id, memory_type)
        now = _now()

        with self._lock:
            if existing is None:
                record = MemoryRecord(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    rm_user_id=rm_user_id,
                    client_id=client_id,
                    memory_type=memory_type,
                    content=new_content,
                    token_count=token_count,
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
                self._conn.execute(
                    """INSERT INTO conversation_memories
                       (id, tenant_id, rm_user_id, client_id, memory_type,
                        content, token_count, version, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    tuple(asdict(record).values()),
                )
                prev_content = None
            else:
                self._conn.execute(
                    """UPDATE conversation_memories
                       SET content = ?, token_count = ?, version = version + 1,
                           updated_at = ?
                       WHERE id = ?""",
                    (new_content, token_count, now, existing.id),
                )
                record = MemoryRecord(
                    **{**asdict(existing),
                       "content": new_content,
                       "token_count": token_count,
                       "version": existing.version + 1,
                       "updated_at": now},
                )
                prev_content = existing.content

            # Audit — we never skip this, even on first write.
            self._conn.execute(
                """INSERT INTO memory_audit_log
                   (memory_id, tenant_id, rm_user_id, client_id, memory_type,
                    previous_content, new_content, change_source,
                    conversation_id, model_used, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (record.id, tenant_id, rm_user_id, client_id, memory_type,
                 prev_content, new_content, change_source,
                 conversation_id, model_used, now),
            )
        return record

    def close(self) -> None:
        self._conn.close()


def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
    return MemoryRecord(**{k: row[k] for k in row.keys()})
