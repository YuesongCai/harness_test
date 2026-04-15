# 03 — The Memory Subsystem

The whole memory subsystem is four files:

```
memory/
├── schema.sql    — two tables (memories + audit_log)
├── storage.py    — thin CRUD + lock
├── reader.py     — builds the <memory> block for the prompt
└── writer.py     — extract → consolidate → upsert pipeline
```

## The four-step mental model

```
    [Step 1] EXTRACT           after a conversation ends, a cheap LLM
                               reads the transcript and emits bullet facts

    [Step 2] CONSOLIDATE       a mid-tier LLM merges new facts with
                               existing memory, resolves contradictions,
                               enforces a length cap

    [Step 3] STORE             single upsert, atomic with audit row

    [Step 4] INJECT            on the next conversation, we read the
                               memory markdown and splice it into the
                               system prompt as <client_memory>
```

Steps 1-3 are the write path (async, off-critical-path). Step 4 is the
read path (sync, in the hot path).

## Why two-layer memory

Every `<memory>` block in the system prompt contains **two sources**
with different semantics:

```xml
<memory>
  <client_profile source="business_db">
    - risk_profile: Conservative
    - aum_range: 5M-10M HKD
    - kyc_status: approved
  </client_profile>

  <client_memory source="conversation_history">
    - Client prefers Cantonese for conversations
    - Client expressed interest in FCN products this session
  </client_memory>
</memory>

<memory_usage_rules>
- Treat <client_profile> as authoritative.
- Treat <client_memory> as best-effort notes.
- If the user corrects you, trust the user.
</memory_usage_rules>
```

This separation exists because:

1. Business data is signed off by compliance. It cannot be overwritten
   by an LLM extracting facts from an RM's casual statement.
2. Conversational memory is useful but probabilistic. You want the model
   to cite it lightly, not bet the recommendation on it.
3. When the user says "actually the client changed jobs", that updates
   memory, never business data. Those have separate data-ops pipelines.

The tags are the fence. Tell the model about the fence explicitly
(`<memory_usage_rules>`), and it will respect it.

## Why full-inject and not semantic search

Nexus scale:

| Dimension | Upper bound | Tokens |
|---|---|---|
| RM profile memory | ~50 bullets | ~1,500 |
| Client-context memory | ~100 bullets | ~3,000 |
| Business profile data | ~10 fields | ~300 |
| **Total per conversation** | | **~5,000 tokens** |

On a 200K-context model, 5K tokens is noise. We pay ~$0.01 per
conversation to inject everything and get zero retrieval mistakes.
Introducing a vector index saves maybe $0.005 per conversation but adds
a retrieval-quality failure mode and requires embeddings, an index,
and reranking. Not worth it until a single (RM, client) memory exceeds
~5K tokens.

Upgrade path when that day comes:

1. Add a `memory_facts` table keyed to `conversation_memories.id`, one
   row per bullet, with an embedding column.
2. Change `MemoryWriter._consolidate` to also split bullets into fact rows.
3. Change `MemoryReader` to do a top-K query against `memory_facts`
   instead of reading the full `content` blob.

Everything else stays the same.

## Why a dedicated extraction prompt

You could let the conversation LLM write memory directly (give it a
`memory_write` tool). **Don't do that.** Reasons:

1. Every memory operation costs inference tokens from the main model.
2. You lose control — the main model decides what's worth keeping based
   on its current conversational frame, not on what's actually useful
   long-term.
3. You can't A/B test extraction strategies.
4. You can't audit the extraction logic separately from the conversation.

Keep the extractor as its own cheap-model call with its own prompt.
This is the single biggest cost-and-quality win in the system.

## Why `previous_content` in the audit log

Regulatory asks of the form "show me exactly what the agent knew about
client X on date Y" need the *full state* at that time, not a delta.
The audit log stores `new_content` in full every write. You can
reconstruct any historical state by reading the latest audit row with
`created_at <= target_date`.

This is more disk than a delta log, but disk is free and auditors are
not.

## The no-op detection

`MemoryWriter` checks `if merged == existing_content: skip`. Without
this, every conversation produces an audit row even when nothing
changed (because LLMs are noisy and often re-emit the same consolidated
list). You end up with 10x the audit rows you need and a hard time
telling what actually changed.

The check is free and critical.
