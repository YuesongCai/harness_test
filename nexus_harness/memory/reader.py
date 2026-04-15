"""
MemoryReader — assembles the `<memory>` block that gets injected into the
system prompt at the start of every conversation.

Two layers get merged here:

  1. Business data   — from your authoritative business tables (mock_data/clients.json
                       in this demo). Tagged <client_profile source="business_db">.
                       The LLM treats this as ground truth.

  2. Conversational  — from the memories table. Tagged <client_memory
                       source="conversation_history">. The LLM treats this
                       as "fuzzy, may be wrong, use as a hint."

Keeping the two sources visually distinct in the prompt is load-bearing:
it's how we tell the model which facts it is allowed to override when the
user corrects it (memory) vs. which are authoritative (business).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .storage import MemoryStore


class MemoryReader:
    def __init__(self, store: MemoryStore, mock_data_dir: Path):
        self.store = store
        self.mock_data_dir = mock_data_dir

    def build_memory_block(
        self,
        tenant_id: str,
        rm_user_id: str,
        client_id: Optional[str],
    ) -> str:
        """Return the XML-tagged memory block for the system prompt."""
        sections: list[str] = []

        # --- 1. Business data (authoritative) --------------------------------
        if client_id:
            client_profile = self._load_client_profile(tenant_id, client_id)
            if client_profile:
                sections.append(self._fmt_client_profile(client_profile))

        # --- 2. Conversational memory (LLM-extracted) ------------------------
        if client_id:
            client_mem = self.store.get(
                tenant_id, rm_user_id, client_id, "client_context"
            )
            if client_mem:
                sections.append(
                    f'<client_memory source="conversation_history">\n'
                    f'{client_mem.content}\n'
                    f'</client_memory>'
                )

        rm_mem = self.store.get(tenant_id, rm_user_id, None, "rm_profile")
        if rm_mem:
            sections.append(
                f"<rm_preferences>\n{rm_mem.content}\n</rm_preferences>"
            )

        if not sections:
            return ""

        return (
            "<memory>\n"
            + "\n\n".join(sections)
            + "\n</memory>\n"
            "<memory_usage_rules>\n"
            "- Treat <client_profile> as authoritative business data. Do not contradict it.\n"
            "- Treat <client_memory> as best-effort notes from past conversations. "
            "If the user corrects you, trust the user.\n"
            "- Do NOT proactively tell the user you have memory. Just use it naturally.\n"
            "</memory_usage_rules>"
        )

    # ---------------------------------------------------------------- helpers

    def _load_client_profile(self, tenant_id: str, client_id: str) -> Optional[dict]:
        """In production: SELECT from your clients table. Here: read JSON."""
        path = self.mock_data_dir / "clients.json"
        if not path.exists():
            return None
        clients = json.loads(path.read_text())
        for c in clients:
            if c["tenant_id"] == tenant_id and c["client_id"] == client_id:
                return c
        return None

    @staticmethod
    def _fmt_client_profile(c: dict) -> str:
        lines = [f'<client_profile source="business_db">']
        lines.append(f"- client_id: {c['client_id']}")
        lines.append(f"- name: {c.get('name', 'N/A')}")
        lines.append(f"- risk_profile: {c.get('risk_profile', 'N/A')}")
        lines.append(f"- aum_range: {c.get('aum_range', 'N/A')}")
        lines.append(f"- investment_horizon: {c.get('investment_horizon', 'N/A')}")
        prefs = c.get("product_preferences", [])
        if prefs:
            lines.append(f"- product_preferences: {', '.join(prefs)}")
        lines.append(f"- kyc_status: {c.get('kyc_status', 'N/A')}")
        lines.append("</client_profile>")
        return "\n".join(lines)
