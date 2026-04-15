"""
ToolRegistry — the in-memory lookup + dispatcher for tools.

Responsibilities:
  1. Register tools by name
  2. Render the tool definitions for the LLM (`as_llm_specs`)
  3. Dispatch a tool_use block from the LLM to the right handler
  4. Sit behind a permission guard (permissions.py) so tenant isolation
     is enforced at the dispatch point, not inside each tool

Keeping dispatch and permissions centralised means each individual tool
does NOT need to think about auth — a very important simplification when
you're writing the 20th tool.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from ..config import Settings
from ..permissions import PermissionGuard
from .base import Tool, ToolContext, ToolResult

logger = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self, guard: PermissionGuard):
        self._tools: dict[str, Tool] = {}
        self._guard = guard

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def as_llm_specs(self) -> list[dict]:
        return [t.as_llm_spec() for t in self._tools.values()]

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def dispatch(
        self, name: str, inputs: dict, ctx: ToolContext
    ) -> ToolResult:
        """Entrypoint used by the agent loop."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, content=None, error=f"Unknown tool: {name}")

        # Guard — raises PermissionError on violation.
        try:
            self._guard.check(tool, ctx, inputs)
        except PermissionError as e:
            logger.warning("Blocked tool call %s: %s", name, e)
            return ToolResult(ok=False, content=None, error=f"Permission denied: {e}")

        try:
            logger.info("TOOL %s inputs=%s", name, inputs)
            result = tool.handler(ctx, **inputs)
            if not isinstance(result, ToolResult):
                result = ToolResult(ok=True, content=result)
            return result
        except Exception as e:  # noqa: BLE001
            logger.exception("Tool %s raised", name)
            return ToolResult(ok=False, content=None, error=str(e))


# ---------------------------------------------------------------------------
# Default registry construction — the only place tools get wired up.
# ---------------------------------------------------------------------------

def build_default_registry(settings: Settings, guard: PermissionGuard) -> ToolRegistry:
    registry = ToolRegistry(guard)

    # Lazy imports to keep the circular graph simple.
    from .client_tools import make_client_tools
    from .product_tools import make_product_tools
    from .report_tools import make_report_tools

    for t in make_client_tools(settings.mock_data_dir):
        registry.register(t)
    for t in make_product_tools(settings.mock_data_dir):
        registry.register(t)
    for t in make_report_tools():
        registry.register(t)

    return registry
