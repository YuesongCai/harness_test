"""
Memory subsystem.

Two tables, three classes. That's it.

  Tables:
    conversation_memories   — one row per (tenant, rm_user, client, memory_type)
    memory_audit_log        — immutable log of every write

  Classes:
    MemoryStore   — thin CRUD layer over SQLite (memory/storage.py)
    MemoryReader  — reads memory before a conversation (memory/reader.py)
    MemoryWriter  — extracts + consolidates memory after a conversation (memory/writer.py)

In production this runs on PostgreSQL with Row-Level Security. For the demo
we use SQLite so `python run_demo.py` works with zero setup. The SQL dialect
is deliberately kept in the shared `ANSI` subset so porting is trivial.
"""

from .storage import MemoryStore, MemoryRecord
from .reader import MemoryReader
from .writer import MemoryWriter

__all__ = ["MemoryStore", "MemoryRecord", "MemoryReader", "MemoryWriter"]
