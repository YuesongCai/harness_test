"""
The Tool abstraction.

Every tool in this harness — whether it hits the mock JSON files in
`mock_data/`, calls a real Nexus microservice, or wraps an MCP server
somewhere — looks the same to the agent loop:

    result = tool.run(ctx, **inputs)

`ctx` carries tenant/rm/client IDs so every tool can enforce isolation.
Tools NEVER read settings or DB connections from globals — everything
is passed through the registry, which is passed through the harness.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# ---------------------------------------------------------------------------
# ToolContext — the per-request blob every tool gets.
# ---------------------------------------------------------------------------
@dataclass
class ToolContext:
    tenant_id: str
    rm_user_id: str
    client_id: Optional[str]
    conversation_id: str
    # Extras the harness wants to pass through without each tool knowing.
    extras: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# ToolResult — a uniform envelope for tool output.
# ---------------------------------------------------------------------------
@dataclass
class ToolResult:
    ok: bool
    content: Any                           # serializable — we JSON it back to the LLM
    error: Optional[str] = None

    def to_llm_text(self) -> str:
        """Render for the tool_result message block the LLM consumes."""
        import json
        if not self.ok:
            return f"ERROR: {self.error or 'unknown error'}"
        if isinstance(self.content, str):
            return self.content
        return json.dumps(self.content, indent=2, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# Tool — a callable wrapped with its schema and side-effect class.
# ---------------------------------------------------------------------------
@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict                      # valid JSON Schema draft-07
    handler: Callable[..., ToolResult]
    side_effect: str = "read"               # "read" | "write" | "external"

    def as_llm_spec(self) -> dict:
        """Shape the tool definition into Claude's tools-API format."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }
