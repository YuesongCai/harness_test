# Architecture deep-dive

This document walks through the moving parts from the outside in. Read it
after you've run `run_demo.py` once.

---

## 1. The single conversation — end-to-end trace

When your app calls `harness.handle(req)`, here is exactly what happens,
in order:

```
1.  HARNESS              Build ToolContext(tenant, rm, client, conv_id)
2.  MEMORY READER        SELECT from clients table  → dict
                         SELECT from memories table → markdown bullets
3.  PROMPT BUILDER       Compose system prompt:
                           role
                           capabilities
                           <memory>
                             <client_profile source="business_db">...</client_profile>
                             <client_memory source="conversation_history">...</client_memory>
                             <rm_preferences>...</rm_preferences>
                           </memory>
                           <memory_usage_rules>...</memory_usage_rules>
                           tool_rules
                           output_style
4.  AGENT LOOP           Iteration 1:
                           LLM → "let me look up the client. "
                                  tool_use get_client_profile(C001)
                                  tool_use get_portfolio(C001)
                           REGISTRY.dispatch for each call
                             → guard.check(ctx, tool, inputs)
                             → handler(ctx, **inputs)
                             → ToolResult → tool_result content block
                         Iteration 2:
                           LLM → tool_use search_products(...)
                         Iteration 3:
                           LLM → text blocks, stop_reason=end_turn  ← EXIT
5.  RETURN               Send final_text to caller. Done from user's POV.
6.  BACKGROUND THREAD    MemoryWriter.process(transcript)
                           extract (Haiku)    → new facts
                           consolidate (Sonnet) → merged markdown
                           store.upsert + audit row
```

No magic anywhere. The LLM never reaches into the store directly; every
read goes through `MemoryReader`, every write goes through `MemoryWriter`.

---

## 2. The agent loop (`nexus_harness/agent_loop.py`)

This is the file you want on a whiteboard when explaining the system.

```python
def run_agent_loop(llm, registry, system_prompt, user_message, ctx, ...):
    messages = [{"role": "user", "content": user_message}]

    for i in range(max_iterations):
        resp = llm.converse(
            system=system_prompt,
            messages=messages,
            tools=registry.as_llm_specs(),
        )

        messages.append({"role": "assistant", "content": resp.raw_blocks})

        if resp.stop_reason != "tool_use":
            return AgentRunResult(final_text=..., messages=messages)

        tool_results = []
        for call in resp.tool_calls:
            result = registry.dispatch(call.name, call.input, ctx)
            tool_results.append(tool_result_block(call.id, result))

        messages.append({"role": "user", "content": tool_results})
```

Properties:

- **Stateless with respect to the harness** — the whole loop is a pure
  function of (llm, registry, system_prompt, user_message, ctx). No
  globals, no singletons.
- **Bounded** — `max_iterations` is a safety stop. In production, also
  bound by token budget.
- **Parallel-friendly** — Claude can emit multiple tool_use blocks in one
  iteration (as you see in the demo). The registry dispatches them in
  sequence today; swap in `asyncio.gather` for true parallel.

Claude Code's real loop has more around this (streaming, retries, cache
hints) but the kernel is identical.

---

## 3. Tool dispatch (`nexus_harness/tools/`)

A tool is:
- a **name** and **description** (what the LLM sees)
- a **JSON Schema** for inputs (type-safe surface)
- a **handler** function
- a **side_effect** classification (read | write | external)

Everything else in the tool layer exists to enforce **uniformity**:

- `ToolRegistry.dispatch()` is the ONE place tools get called from
- `PermissionGuard.check()` runs before every handler
- `ToolResult` is the uniform return shape
- `ToolContext` is the uniform input shape (carries tenant/rm/client)

Why this matters: when you have 20 tools, you cannot have 20 different
auth patterns, 20 different error-handling styles, 20 different logging
formats. The registry forces consistency.

### Atomic tools, model-led orchestration

Tools do ONE thing. There is **no** `prepare_client_report_end_to_end`
tool that calls 5 other tools internally. If the model needs a 5-step
workflow, the model plans the 5 steps and calls 5 tools.

This is load-bearing. Workflow-shaped tools are how LangGraph-style
systems accumulate brittle, graph-encoded business logic. Keeping tools
atomic keeps the orchestration in the model (and in your prompts), where
it is easy to change.

---

## 4. Memory (`nexus_harness/memory/`)

### 4.1 Two tables, nothing else

```
conversation_memories
  PK        id
  keys      (tenant_id, rm_user_id, client_id, memory_type) UNIQUE
  body      content (markdown bullets), token_count, version
  times     created_at, updated_at

memory_audit_log
  PK        id (auto)
  keys      tenant_id, rm_user_id, client_id, memory_type
  deltas    previous_content, new_content
  source    change_source, conversation_id, model_used
  time      created_at
```

Every write to `conversation_memories` writes an `audit_log` row in the
same transaction. In regulated contexts this is your only acceptable story
for "what did the agent remember about this client, and why?".

### 4.2 Three memory types

- `rm_profile` — facts about the RM themselves. Shared across all their clients.
- `client_context` — facts about one specific client. Keyed on `client_id`.
- `workflow_state` — cross-session task state (e.g. "report half-drafted").

Stored in the same table, different `memory_type` values. They have
different lifecycles so you often want different retention policies per
type.

### 4.3 Why not vectors / knowledge graphs?

For Nexus's scale (hundreds of RMs × dozens of clients × hundreds of
facts), vectors and graphs are premature. The whole memory for one
(RM, client) pair is a few hundred tokens — cheaper to inject everything
than to run a retriever and occasionally miss.

We only need vector retrieval when a single memory blob would exceed
~5K tokens. We only need a graph when queries require multi-hop
reasoning ("which of this client's related accounts hold FCNs that
overlap with his PB account?"). Neither is true today.

The upgrade path is clean: split `content` into individual fact rows,
embed each, switch `MemoryReader` from full-load to top-K. The rest of
the system doesn't change.

### 4.4 Business data vs. conversational memory

The most important design call in the whole system:

| | Business data | Conversational memory |
|---|---|---|
| Source | your authoritative DB | LLM extraction from transcripts |
| Authority | ground truth | best-effort, may be wrong |
| Lifecycle | managed by compliance / ops | managed by the memory pipeline |
| Prompt tag | `<client_profile source="business_db">` | `<client_memory source="conversation_history">` |
| If user contradicts | keep the DB, log an incident | update memory on next write |

**Never let the LLM-managed memory shadow your authoritative business data.**
That is the point of the two-layer split.

---

## 5. Permissions (`nexus_harness/permissions.py`)

Three rules, enforced at every tool dispatch:

1. **Tenant match** — if a tool input declares a `tenant_id`, it must match
   the request context. No cross-tenant reads, ever.
2. **Client match** — same for `client_id`.
3. **Read-only gate** — if the session is marked read-only, write tools
   are blocked.

In production you also want:

- per-tenant tool allowlists (some EAMs don't license report-generation)
- per-RM role-based rules
- per-client sensitivity flags

All of these fit into the same `check()` method without any tool-level
changes. That's the payoff of centralizing auth.

---

## 6. Prompts (`nexus_harness/prompts/`)

Three prompts, one file each. Rules:

1. No prompt string lives outside `prompts/`. Not in tool handlers, not in
   the harness, not anywhere.
2. Prompts are composable — `build_system_prompt` assembles named sections.
   Change behavior by editing a section, not the whole prompt.
3. Extraction and consolidation prompts include **negative examples**
   (what NOT to extract). This dramatically cuts hallucination.

If you want prompt evals later, co-locate them with the prompts:
`prompts/extraction.py` ↔ `prompts/evals/extraction_fixtures.py`.

---

## 7. LLM abstraction (`nexus_harness/llm.py`)

Two classes implement the same two methods:

- `converse(system, messages, tools, max_tokens) -> ClaudeResponse`
- `complete(prompt, max_tokens) -> str`

`ClaudeResponse` is the neutral shape. The Anthropic SDK's response type
is never imported outside `llm.py`. This is so:

- switching to DeepSeek / Qwen / Kimi is a one-file change
- writing tests with `MockLLM` requires no patching
- the agent loop has no idea who's talking to it

The MockLLM's scripting model makes the whole demo deterministic and
offline — a property the real OpenHarness doesn't have (it always needs
a model endpoint).

---

## 8. What this would look like in production

Swap list (all single-file changes):

| Module | Demo | Production |
|---|---|---|
| `memory/storage.py` | sqlite3 + threading.Lock | asyncpg + connection pool |
| `memory/schema.sql` | UUID-as-TEXT, no RLS | UUID, RLS policies, pgvector column |
| `tools/client_tools.py` | reads JSON files | httpx to CRM / custody services |
| `llm.py` | AnthropicLLM + MockLLM | add streaming, retry with backoff, prompt cache |
| `agent_loop.py` | sync for-loop | async + cancellation + per-call timeout |
| `harness.py` | threading.Thread for memory | Celery / queue worker |
| `permissions.py` | in-process check | fetch RM roles from IAM, add tenant-allowlist table |

Everything else — the module boundaries, the data model, the prompt
composition, the tool abstraction — stays the same.
