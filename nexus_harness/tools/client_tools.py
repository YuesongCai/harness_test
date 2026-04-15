"""
Client-facing tools — everything the agent can do to look up information
about a specific HNW client the RM manages.

In production these would hit your CRM / custody / OMS APIs. Here they
read flat JSON in `mock_data/`, so the demo runs with zero backend.
"""
from __future__ import annotations

import json
from pathlib import Path

from .base import Tool, ToolContext, ToolResult


def make_client_tools(mock_data_dir: Path) -> list[Tool]:
    clients_path = mock_data_dir / "clients.json"
    portfolios_path = mock_data_dir / "portfolios.json"

    # ------------------------------------------------------- get_client_profile
    def get_client_profile(ctx: ToolContext, client_id: str) -> ToolResult:
        """Look up a client's basic profile."""
        clients = json.loads(clients_path.read_text())
        for c in clients:
            if c["tenant_id"] == ctx.tenant_id and c["client_id"] == client_id:
                return ToolResult(ok=True, content=c)
        return ToolResult(ok=False, content=None, error=f"client {client_id} not found")

    # ------------------------------------------------------- get_portfolio
    def get_portfolio(ctx: ToolContext, client_id: str) -> ToolResult:
        """Return current holdings for a client."""
        portfolios = json.loads(portfolios_path.read_text())
        for p in portfolios:
            if p["tenant_id"] == ctx.tenant_id and p["client_id"] == client_id:
                return ToolResult(ok=True, content=p)
        return ToolResult(
            ok=True, content={"client_id": client_id, "holdings": [], "note": "no holdings on record"}
        )

    return [
        Tool(
            name="get_client_profile",
            description=(
                "Fetch a client's authoritative profile: risk rating, AUM band, "
                "investment horizon, KYC status, product preferences. Use this "
                "BEFORE giving any recommendation."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "client_id": {"type": "string", "description": "e.g. 'C001'"},
                },
                "required": ["client_id"],
            },
            handler=get_client_profile,
            side_effect="read",
        ),
        Tool(
            name="get_portfolio",
            description=(
                "Fetch a client's current portfolio holdings with market values "
                "and allocation percentages."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "client_id": {"type": "string"},
                },
                "required": ["client_id"],
            },
            handler=get_portfolio,
            side_effect="read",
        ),
    ]
