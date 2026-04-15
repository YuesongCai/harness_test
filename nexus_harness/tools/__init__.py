"""
Tool layer.

A tool is three things:
  1. A JSON-Schema description the LLM reads to know when/how to call it
  2. A Python function that does the work
  3. A classification of its side-effect level (read-only vs. mutating)

Keep tools ATOMIC. A tool should do one small thing. Don't bake workflows
into tools — the LLM is the orchestrator. This is the "atomic tools,
model-led orchestration" rule baked into the architecture.
"""
from .base import Tool, ToolResult, ToolContext
from .registry import ToolRegistry, build_default_registry

__all__ = ["Tool", "ToolResult", "ToolContext", "ToolRegistry", "build_default_registry"]
