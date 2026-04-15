# nexus-harness

A minimal, **learnable** agent harness for the Noah **Nexus** B2B wealth-management
platform — inspired by [HKUDS/OpenHarness](https://github.com/HKUDS/OpenHarness)
and Claude Code's design principles.

> **Goal of this repo:** be the smallest thing that teaches you how a production-grade
> agent harness is wired together — agent loop, tool dispatch, memory,
> permissions, prompts — without hiding any of the machinery in a framework.
>
> Total code: ~1,600 lines of Python, no magic, no frameworks. The only runtime
> dependency is the Anthropic SDK, and even that is optional (a `MockLLM` runs
> the whole demo offline).

---

## Quickstart

```bash
# Python 3.10+
pip install -e .            # installs the `anthropic` SDK; that's it
python run_demo.py          # runs offline with MockLLM by default
```

Set `ANTHROPIC_API_KEY` in `.env` (copy from `.env.example`) to run against
the real Claude API. Everything else works identically.

You should see something like:

```
USER: Help me prep for my call with C001 ...
── agent iteration 1 ──
  → dispatching tool get_client_profile
  → dispatching tool get_portfolio
── agent iteration 2 ──
  → dispatching tool search_products
── agent iteration 3 ──
AGENT: Here's a quick summary for Wong Ka Ming (C001) ...
MEMORY AFTER THIS CONVERSATION
- Client prefers Cantonese for conversations
- Client expressed interest in FCN products this session
...
```

Read the logs as you run it. The logs **are** the teaching material — every
iteration, every tool dispatch, every memory write is visible.

---

## Why this repo exists

Most "agent frameworks" (LangChain, LlamaIndex, CrewAI, Letta, Mem0, Zep…)
are 10K–100K lines and hide the harness pattern inside layers of abstractions.
Reading them teaches you the framework's API, not how an agent *works*.

[OpenHarness](https://github.com/HKUDS/OpenHarness) is great because it's
~11K lines of pure Python that reimplements Claude Code. But OpenHarness is
built for coding agents — file I/O, bash, code search. It's single-user, uses
SQLite as a CLI database, and its memory is just `MEMORY.md` + `CLAUDE.md`.

**Nexus** needs something different:

- **B2B, multi-tenant** — one EAM firm's data must never leak to another
- **Regulated** — every memory write needs an audit trail
- **Wealth-management tools** — not file/bash tools; client profiles, portfolios, product shelf
- **Memory as a first-class system** — not just a markdown file

This repo is a **reference implementation** of those ideas at the smallest
possible scale, so a new engineer can read it in an afternoon and understand
*every* decision.

---

## The architecture in one picture

```
┌───────────────────────────────────────────────────────────────────────┐
│                           NexusHarness                                │
│  (orchestrator — owns everything below, exposes a single .handle())   │
└───────────────────────────────────────────────────────────────────────┘
        │                      │                    │
        ▼                      ▼                    ▼
 ┌─────────────┐      ┌────────────────┐    ┌───────────────────┐
 │ MemoryReader│      │  Agent Loop    │    │   MemoryWriter    │
 │             │      │                │    │  (async, post-    │
 │ business DB │──┐   │ while True:    │  ┌─│  conversation)    │
 │ memory DB   │  │   │   converse()   │  │ │                   │
 └─────────────┘  │   │   if no tools: │  │ │  extract(Haiku)   │
                  ▼   │     return     │  │ │  consolidate(Sonnet)
             system   │   dispatch()   │  │ │  upsert + audit   │
             prompt → │   loop back    │──┘ └───────────────────┘
                      └────────────────┘
                             │
                             ▼ calls
                      ┌────────────────┐
                      │ ToolRegistry   │
                      │  → guard.check │────► tenant isolation
                      │  → handler()   │
                      └────────────────┘
                             │
                ┌────────────┼─────────────┐
                ▼            ▼             ▼
          client_tools  product_tools  report_tools
          (get_profile, (search_prod, (draft_section)
           get_portfolio get_details)
```

Three separations matter:

1. **Brain vs. hands** — `agent_loop.py` decides nothing; it just runs the
   loop. `tools/` does work but has no model access. The LLM is the planner.
2. **Business data vs. conversational memory** — `MemoryReader` pulls
   authoritative facts from your business DB (`<client_profile>`) and
   LLM-extracted notes from the memory DB (`<client_memory>`) and injects
   them as *distinct* sections the model is told to treat differently.
3. **Reading vs. writing memory** — reads are synchronous and in the hot
   path; writes are asynchronous (background thread) and never block the
   user's response.

---

## Repository layout

```
harness_test/
├── README.md                       ← you are here
├── ARCHITECTURE.md                 ← deeper walkthrough
├── pyproject.toml
├── .env.example
├── run_demo.py                     ← single-file end-to-end demo
│
├── nexus_harness/
│   ├── config.py                   ← all settings, no env reads elsewhere
│   ├── harness.py                  ← the NexusHarness orchestrator
│   ├── agent_loop.py               ← THE loop — read this first
│   ├── llm.py                      ← AnthropicLLM + MockLLM
│   ├── permissions.py              ← tenant isolation guard
│   │
│   ├── tools/
│   │   ├── base.py                 ← Tool / ToolResult / ToolContext
│   │   ├── registry.py             ← dispatch + guard
│   │   ├── client_tools.py         ← get_client_profile, get_portfolio
│   │   ├── product_tools.py        ← search_products, get_product_details
│   │   └── report_tools.py         ← draft_report_section
│   │
│   ├── memory/
│   │   ├── schema.sql              ← ANSI-subset, runs on SQLite or Postgres
│   │   ├── storage.py              ← MemoryStore (CRUD + audit)
│   │   ├── reader.py               ← builds the <memory> block
│   │   └── writer.py               ← extract → consolidate → upsert
│   │
│   └── prompts/
│       ├── system.py               ← composable system prompt
│       ├── extraction.py           ← MemoryWriter step 1
│       └── consolidation.py        ← MemoryWriter step 2
│
├── mock_data/                      ← pretends to be your business DB
│   ├── clients.json
│   ├── portfolios.json
│   └── products.json
│
└── docs/
    ├── 01-why-harness.md           ← harness vs. framework
    ├── 02-agent-loop.md            ← the loop in 50 lines of pseudocode
    ├── 03-memory.md                ← design of the memory subsystem
    └── 04-nexus-context.md         ← Nexus-specific considerations
```

---

## Recommended reading order

If you have 30 minutes:

1. `docs/02-agent-loop.md` and `nexus_harness/agent_loop.py`
2. `docs/03-memory.md` and `nexus_harness/memory/`
3. `run_demo.py` — run it, read the logs, trace them back to the code

If you have 2 hours, read every file in this order:

```
config.py → tools/base.py → tools/registry.py → tools/client_tools.py →
permissions.py → memory/schema.sql → memory/storage.py →
memory/reader.py → prompts/system.py → prompts/extraction.py →
prompts/consolidation.py → memory/writer.py → llm.py → agent_loop.py →
harness.py → run_demo.py
```

Every file is deliberately under ~200 lines.

---

## What's intentionally *not* here

This is a teaching implementation. Things you'd add for real production:

- **PostgreSQL + Row-Level Security** — the SQL in `schema.sql` is portable,
  but RLS enforcement currently lives in `permissions.py`. In Postgres, move
  it to the DB where it belongs.
- **pgvector + semantic memory retrieval** — not needed until single-user
  memory exceeds ~5K tokens. Today the entire memory block is injected.
- **Streaming responses** — `agent_loop.py` uses the non-streaming API. Add
  streaming by switching `llm.converse` to `messages.stream` and accumulating
  content blocks.
- **MCP server support** — trivial to add; adapt a `Tool` to wrap an MCP
  client call. Out of scope for the demo.
- **Multi-agent coordination** — add a `coordinator/` module that can spawn
  sub-harnesses with narrower tool sets. See OpenHarness for the pattern.
- **Prompt caching** — attach `cache_control` blocks on the system prompt
  and large tool results. Saves ~80% at scale.
- **Evals** — a `evals/` harness that replays tagged conversations and scores
  memory extraction quality, tool-call accuracy, and final-answer rubrics.

Each of these is ~1 day of work once the core is understood. The point of
this repo is to make that core *understandable*.

---

## License

Internal. This code is a learning artifact, not a shipping product.
