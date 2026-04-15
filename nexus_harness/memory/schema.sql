-- Nexus memory schema.
--
-- Kept in the ANSI-SQL subset so the same file runs on SQLite (for the demo)
-- and PostgreSQL (for production). The two noteworthy differences are:
--   * In Postgres the primary keys should be UUID (DEFAULT gen_random_uuid()).
--     SQLite doesn't have UUIDs so we use TEXT + a Python-generated uuid4().
--   * In Postgres you would ALTER TABLE ... ENABLE ROW LEVEL SECURITY and add
--     a policy keyed on current_setting('app.current_tenant'). SQLite has no
--     RLS, so we enforce tenant isolation at the Python layer (permissions.py).
--
-- Everything else is identical.

-- ===========================================================================
-- 1. conversation_memories
--    One row per (tenant × rm_user × client × memory_type).
--    `content` holds a markdown bullet list — see docs/03-memory.md.
-- ===========================================================================
CREATE TABLE IF NOT EXISTS conversation_memories (
    id              TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL,          -- EAM company id
    rm_user_id      TEXT NOT NULL,          -- the RM using the agent
    client_id       TEXT,                   -- NULL for rm_profile memories
    memory_type     TEXT NOT NULL,          -- 'rm_profile' | 'client_context' | 'workflow_state'
    content         TEXT NOT NULL,          -- markdown bullet list
    token_count     INTEGER NOT NULL DEFAULT 0,
    version         INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,          -- ISO-8601 timestamp
    updated_at      TEXT NOT NULL,

    -- Composite uniqueness: for a given RM+client+type there is exactly ONE
    -- live memory. Updates overwrite content and bump version.
    UNIQUE (tenant_id, rm_user_id, client_id, memory_type)
);

CREATE INDEX IF NOT EXISTS idx_memories_lookup
    ON conversation_memories (tenant_id, rm_user_id, client_id, memory_type);

-- ===========================================================================
-- 2. memory_audit_log
--    Append-only log. Every INSERT/UPDATE on conversation_memories writes a
--    row here. In regulated settings this is your compliance trail:
--    "what did the agent remember about client X on date Y, and why?"
-- ===========================================================================
CREATE TABLE IF NOT EXISTS memory_audit_log (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id           TEXT,                  -- NULL if this logs a pre-insert state
    tenant_id           TEXT NOT NULL,
    rm_user_id          TEXT NOT NULL,
    client_id           TEXT,
    memory_type         TEXT NOT NULL,
    previous_content    TEXT,                  -- NULL on first write
    new_content         TEXT NOT NULL,
    change_source       TEXT NOT NULL,         -- 'auto_extraction' | 'user_explicit' | 'admin_override'
    conversation_id     TEXT,
    model_used          TEXT,
    created_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_lookup
    ON memory_audit_log (tenant_id, rm_user_id, client_id, memory_type, created_at);
