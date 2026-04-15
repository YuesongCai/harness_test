"""
PermissionGuard — centralised check every tool call passes through.

In production this is where you plug in:
  * tenant isolation (tenant_id in ctx must match tenant_id in inputs)
  * RM-to-client authorization (can this RM see this client?)
  * tool-level allowlists per tenant (some EAMs may not license `generate_report`)
  * write-path guards (read-only demo accounts)

For the demo we enforce just the essentials so the tenant-isolation story
is visible in the logs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .tools.base import Tool, ToolContext


@dataclass
class PermissionGuard:
    # Future knobs go here — allowlists, role rules, etc.
    strict_tenant_match: bool = True

    def check(self, tool: "Tool", ctx: "ToolContext", inputs: dict) -> None:
        """Raise PermissionError if the call is not allowed. Return None if fine."""

        # Rule 1. If the inputs declare a tenant_id it must match the context.
        #         Prevents an LLM-constructed call from reaching across tenants.
        inbound_tenant = inputs.get("tenant_id")
        if self.strict_tenant_match and inbound_tenant and inbound_tenant != ctx.tenant_id:
            raise PermissionError(
                f"cross-tenant call blocked (ctx={ctx.tenant_id}, inputs={inbound_tenant})"
            )

        # Rule 2. If inputs declare a client_id, the RM must have a ctx.client_id
        #         that matches OR the tool must be declared cross-client-safe.
        inbound_client = inputs.get("client_id")
        if inbound_client and ctx.client_id and inbound_client != ctx.client_id:
            raise PermissionError(
                f"cross-client call blocked (ctx={ctx.client_id}, inputs={inbound_client})"
            )

        # Rule 3. Write tools in demo mode are gated — harmless but makes the
        #         intent visible. Real deployment would check RM roles here.
        if tool.side_effect == "write" and ctx.extras.get("read_only"):
            raise PermissionError(f"write tool {tool.name!r} blocked in read-only session")
