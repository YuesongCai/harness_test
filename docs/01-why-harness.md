# 01 — Why a harness, not a framework

A **framework** tells you how to build your agent. You write code inside
its abstractions (chains, graphs, nodes, edges, retrievers, tools). The
framework owns the loop. You own the config.

A **harness** runs a loop around a model. The model decides what to do;
the harness executes safely, logs everything, enforces limits. You own
the loop. The model owns the decisions.

The distinction matters because **agent quality is almost entirely
determined by the model's ability to plan and self-correct**. Frameworks
that encode planning in graphs replace model reasoning with your
hand-written if-else chains. That works for workflows with 3 known
branches. It breaks as soon as the real world has a 4th branch.

## The harness pattern (the whole thing)

```
while True:
    response = model(system_prompt, messages, tool_definitions)
    if response has no tool_use:
        return response.text
    for call in response.tool_uses:
        result = dispatch(call)
        append tool_result to messages
```

That's the kernel. Everything production-grade (streaming, retries,
permissions, auditing, caching, multi-agent coordination, context
compaction) is a decoration on this kernel.

OpenHarness, Claude Code, Cursor's agent, ChatGPT's Code Interpreter —
they are all this pattern plus decorations. The decorations vary; the
kernel doesn't.

## Why this matters for Nexus

In B2B wealth, your "workflows" are not actually workflows:

- "Prep me for my 2pm call" depends on the client, the RM's style, what
  happened in the last call, what's new in the markets today, what's
  on the product shelf this week.
- "Generate the quarterly report" has 8 sections, each of which depends
  on different data, and the RM wants to intervene at different points.

If you encode these as graphs (LangGraph, Flowise, n8n), you end up with
100 graphs for 100 variations. If you express them as **tools that the
model orchestrates**, you write 10 atomic tools and the model figures
out the 100 variations.

The harness pattern is not just an engineering preference. It's the only
pattern that survives contact with real B2B usage at non-trivial scale.
