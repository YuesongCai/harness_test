# 02 — The Agent Loop

The loop lives in `nexus_harness/agent_loop.py`. It is ~80 lines. Read
the file first; this document explains *why* it looks that way.

## The mental model

The agent loop is a ping-pong between the model and your tools:

```
     YOU          MODEL          HARNESS        TOOLS
      │            │                │             │
      │─ msg ────►│                │             │
      │            │─ tool_use ───►│             │
      │            │                │── call ───►│
      │            │                │◄── result ─│
      │            │◄── results ───│             │
      │            │─ tool_use ───►│             │
      │            │                │── call ───►│
      │            │                │◄── result ─│
      │            │◄── results ───│             │
      │            │                │             │
      │            │─ text ────────►│             │
      │◄── text ──│                │             │
```

Each "iteration" is one round-trip to the model. The model either calls
tools (we dispatch, loop back) or returns text (we exit).

## Why `stop_reason == "tool_use"` is the only exit check

Claude's API returns a `stop_reason` on every response. The ones you'll see:

| stop_reason | meaning | loop action |
|---|---|---|
| `end_turn` | model is done | return `final_text` |
| `tool_use` | model wants to call tool(s) | dispatch, loop back |
| `max_tokens` | hit the output cap | return partial text |
| `stop_sequence` | hit a sequence | return |

We check `!= "tool_use"` (not `== "end_turn"`) so we gracefully handle
`max_tokens` and future stop reasons without hanging.

## Multiple tool calls in one iteration

Claude can emit several `tool_use` blocks in a single response (watch
iteration 1 of `run_demo.py` — it asks for `get_client_profile` AND
`get_portfolio` at once). We dispatch them sequentially today, but the
API contract supports parallel dispatch. The code change to go parallel
is:

```python
# today
for call in resp.tool_calls:
    result = registry.dispatch(...)

# parallel
results = asyncio.gather(*[registry.dispatch(c) for c in resp.tool_calls])
```

Only worth doing once individual tools actually block on I/O.

## Why `max_iterations`

A misbehaving model (or a bug in your prompt) can keep calling tools
forever. `max_iterations=10` is a hard stop — in production it's also
bounded by total token budget and wallclock time. Think of it as a
fuse, not a target.

## What the loop deliberately doesn't do

- **No streaming.** The demo uses the non-streaming API for clarity.
  Adding streaming is a swap of `llm.converse` for `llm.stream_converse`
  and accumulating content blocks.
- **No retries.** A real harness wraps the `converse` call in
  exponential-backoff retry for transient API errors. Omitted here for
  clarity.
- **No context compaction.** When `messages` grows too large, you
  summarize early turns and replace them with the summary. Omitted
  here; the demo runs in 3 iterations so it never hits the limit.
- **No parallelism.** As noted above.

Each of these is 50-100 lines of code added in one place. They compose
onto the naked loop without changing its shape.
