"""
Nexus Harness — a minimal, learnable agent harness.

Read in this order to understand the whole thing:

  1. config.py       — knobs and settings, zero magic
  2. tools/base.py   — what a "tool" is
  3. tools/registry.py — how tools get dispatched
  4. memory/storage.py — the two-table memory schema
  5. memory/reader.py  — how memory gets injected into the prompt
  6. memory/writer.py  — how memory gets extracted after a conversation
  7. prompts/system.py — how the system prompt is assembled
  8. agent_loop.py   — THE loop (the heart of the harness)
  9. harness.py      — the orchestrator that wires it all together

Every file is < 200 lines on purpose. If you can't read it in one sitting,
it's doing too much.
"""

__version__ = "0.1.0"
