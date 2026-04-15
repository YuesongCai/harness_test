"""
MemoryWriter — the "after-conversation" side of the memory pipeline.

Flow:

    conversation ends
        │
        ▼
    (1) EXTRACT  — cheap LLM scans the transcript, emits bullet-list of new facts
        │
        ▼
    (2) CONSOLIDATE — mid-tier LLM merges new facts with existing memory,
                      resolves contradictions, enforces soft length cap
        │
        ▼
    (3) WRITE + AUDIT — single upsert into conversation_memories + audit row

Everything here is ASYNC w.r.t. the user-facing conversation. The harness
fires `writer.process()` as a background task after returning the response
to the user. If it fails, it fails silently — memory is nice-to-have, not
on the critical path.

We deliberately do NOT give the LLM a tool to write memory directly. All
writes go through this pipeline so we keep full audit control. If later you
want to let Claude manage its own scratchpad, use the Anthropic memory_tool
as a separate layer — don't co-mingle with the "user profile" memory here.
"""
from __future__ import annotations

import logging
from typing import Optional

from ..prompts.extraction import EXTRACTION_PROMPT
from ..prompts.consolidation import CONSOLIDATION_PROMPT
from .storage import MemoryStore

logger = logging.getLogger(__name__)


class MemoryWriter:
    def __init__(
        self,
        store: MemoryStore,
        llm_cheap,          # e.g. Haiku-class model for extraction
        llm_mid,            # e.g. Sonnet-class model for consolidation
        row_soft_cap: int = 200,
    ):
        self.store = store
        self.llm_cheap = llm_cheap
        self.llm_mid = llm_mid
        self.row_soft_cap = row_soft_cap

    def process(
        self,
        *,
        tenant_id: str,
        rm_user_id: str,
        client_id: Optional[str],
        transcript: list[dict],         # [{role, content}, ...]
        conversation_id: Optional[str] = None,
    ) -> None:
        """
        Run extract → consolidate → write for a finished conversation.
        Safe to call in a background thread; errors are logged, not raised.
        """
        try:
            # Decide which memory bucket this conversation updates. If there
            # is a client_id, we're writing client-specific context. Otherwise
            # it's RM-level profile info.
            memory_type = "client_context" if client_id else "rm_profile"

            # -------------------------------------------------- 1. extract
            facts = self._extract(transcript)
            if not facts:
                logger.debug("No new facts extracted, skipping memory write")
                return

            # -------------------------------------------------- 2. consolidate
            existing = self.store.get(tenant_id, rm_user_id, client_id, memory_type)
            existing_content = existing.content if existing else ""
            merged = self._consolidate(existing_content, facts)

            if merged == existing_content:
                logger.debug("Merge is a no-op, skipping write")
                return

            # -------------------------------------------------- 3. write + audit
            self.store.upsert(
                tenant_id=tenant_id,
                rm_user_id=rm_user_id,
                client_id=client_id,
                memory_type=memory_type,
                new_content=merged,
                token_count=_rough_token_count(merged),
                change_source="auto_extraction",
                conversation_id=conversation_id,
                model_used=self.llm_mid.model_name,
            )
            logger.info(
                "Memory written: tenant=%s rm=%s client=%s type=%s",
                tenant_id, rm_user_id, client_id, memory_type,
            )
        except Exception:  # noqa: BLE001
            # Memory is best-effort. Never let it take down the conversation.
            logger.exception("Memory pipeline failed")

    # ------------------------------------------------------------- internals

    def _extract(self, transcript: list[dict]) -> str:
        formatted = _format_transcript(transcript)
        prompt = EXTRACTION_PROMPT.format(transcript=formatted)
        facts = self.llm_cheap.complete(prompt, max_tokens=512).strip()
        # The extraction prompt tells the model to return "NONE" when nothing
        # is worth keeping. Respect that signal.
        if facts.upper() in {"", "NONE", "NONE."}:
            return ""
        return facts

    def _consolidate(self, existing: str, new_facts: str) -> str:
        prompt = CONSOLIDATION_PROMPT.format(
            existing=existing or "(none)",
            new_facts=new_facts,
            row_soft_cap=self.row_soft_cap,
        )
        return self.llm_mid.complete(prompt, max_tokens=1024).strip()


def _format_transcript(msgs: list[dict]) -> str:
    lines = []
    for m in msgs:
        content = m.get("content", "")
        if isinstance(content, list):
            # Claude-style content blocks — flatten text parts only.
            content = " ".join(
                b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        lines.append(f"{m['role'].upper()}: {content}")
    return "\n".join(lines)


def _rough_token_count(text: str) -> int:
    """A cheap approximation — 1 token ≈ 4 chars for English/CJK mix."""
    return max(1, len(text) // 4)
