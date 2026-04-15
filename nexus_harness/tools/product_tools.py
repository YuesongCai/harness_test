"""
Product-shelf tools — search and inspect the Nexus product catalog.
"""
from __future__ import annotations

import json
from pathlib import Path

from .base import Tool, ToolContext, ToolResult


def make_product_tools(mock_data_dir: Path) -> list[Tool]:
    products_path = mock_data_dir / "products.json"

    def _load_products() -> list[dict]:
        return json.loads(products_path.read_text())

    # ---------------------------------------------------------- search_products
    def search_products(
        ctx: ToolContext,
        category: str | None = None,
        risk_level: str | None = None,
        min_yield: float | None = None,
    ) -> ToolResult:
        products = _load_products()
        matches = []
        for p in products:
            if category and p.get("category", "").lower() != category.lower():
                continue
            if risk_level and p.get("risk_level", "").lower() != risk_level.lower():
                continue
            if min_yield is not None and p.get("indicative_yield", 0) < min_yield:
                continue
            matches.append(p)
        return ToolResult(ok=True, content={"count": len(matches), "results": matches})

    # ---------------------------------------------------------- get_product_details
    def get_product_details(ctx: ToolContext, product_id: str) -> ToolResult:
        for p in _load_products():
            if p["product_id"] == product_id:
                return ToolResult(ok=True, content=p)
        return ToolResult(ok=False, content=None, error=f"product {product_id} not found")

    return [
        Tool(
            name="search_products",
            description=(
                "Search the Nexus product shelf. Filter by category "
                "('FCN', 'ELI', 'Fixed Income', 'Fund', 'Alternative'), "
                "risk level ('Conservative', 'Moderate', 'Aggressive'), "
                "and a minimum indicative yield."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "category":   {"type": "string"},
                    "risk_level": {"type": "string"},
                    "min_yield":  {"type": "number", "description": "e.g. 0.05 for 5%"},
                },
            },
            handler=search_products,
            side_effect="read",
        ),
        Tool(
            name="get_product_details",
            description="Fetch the full spec sheet for one product by product_id.",
            input_schema={
                "type": "object",
                "properties": {"product_id": {"type": "string"}},
                "required": ["product_id"],
            },
            handler=get_product_details,
            side_effect="read",
        ),
    ]
