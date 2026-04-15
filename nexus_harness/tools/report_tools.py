"""
Report-generation tools — the "write" side of the tool set.

In production these would persist into a `client_reports` table. For the
demo we just echo back what was generated so you can see the call shape
and confirm the permission layer lets it through.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .base import Tool, ToolContext, ToolResult


def make_report_tools() -> list[Tool]:

    def draft_report_section(
        ctx: ToolContext,
        section_title: str,
        body_markdown: str,
    ) -> ToolResult:
        return ToolResult(
            ok=True,
            content={
                "section_title": section_title,
                "body_markdown": body_markdown,
                "drafted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "drafted_for_client_id": ctx.client_id,
                "drafted_for_tenant_id": ctx.tenant_id,
            },
        )

    return [
        Tool(
            name="draft_report_section",
            description=(
                "Draft ONE section of a client report. The RM reviews and "
                "assembles the final report. Keep sections focused: portfolio "
                "summary, market commentary, product recommendations, etc."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "section_title": {"type": "string"},
                    "body_markdown": {"type": "string"},
                },
                "required": ["section_title", "body_markdown"],
            },
            handler=draft_report_section,
            side_effect="write",
        ),
    ]
