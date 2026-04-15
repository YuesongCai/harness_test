"""
LLM client — the ONLY place that talks to an LLM provider.

Two implementations:

  AnthropicLLM   — wraps the real SDK
  MockLLM        — scripted, zero-dependency, used when no API key is set

Both expose the same pair of methods:

    .converse(system, messages, tools, max_tokens) -> ClaudeResponse
    .complete(prompt, max_tokens)                  -> str

`converse` is the agent-loop entry point (tool-using, multi-turn).
`complete` is the "one shot, text in, text out" call used by the memory
extractor and consolidator.

If you want to swap in DeepSeek / Qwen / Kimi tomorrow, you write ONE more
class that implements these two methods. Nothing else in the codebase changes.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Uniform response shape — harness never touches the raw SDK type.
# ---------------------------------------------------------------------------
@dataclass
class ClaudeResponse:
    stop_reason: str                    # "end_turn" | "tool_use" | "max_tokens"
    text_blocks: list[str] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)  # [{id, name, input}, ...]
    raw: Any = None                     # for debugging only


# ---------------------------------------------------------------------------
# AnthropicLLM — real API
# ---------------------------------------------------------------------------
class AnthropicLLM:
    def __init__(self, api_key: str, model_name: str):
        from anthropic import Anthropic  # lazy: avoid hard dep when using MockLLM
        self._client = Anthropic(api_key=api_key)
        self.model_name = model_name

    def converse(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict],
        max_tokens: int = 2048,
    ) -> ClaudeResponse:
        resp = self._client.messages.create(
            model=self.model_name,
            system=system,
            messages=messages,
            tools=tools or None,
            max_tokens=max_tokens,
        )
        return _normalize(resp)

    def complete(self, prompt: str, max_tokens: int = 1024) -> str:
        resp = self._client.messages.create(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
        )
        out = []
        for block in resp.content:
            if getattr(block, "type", None) == "text":
                out.append(block.text)
        return "".join(out)


def _normalize(resp) -> ClaudeResponse:
    text_blocks: list[str] = []
    tool_calls: list[dict] = []
    for block in resp.content:
        bt = getattr(block, "type", None)
        if bt == "text":
            text_blocks.append(block.text)
        elif bt == "tool_use":
            tool_calls.append({"id": block.id, "name": block.name, "input": dict(block.input)})
    return ClaudeResponse(
        stop_reason=resp.stop_reason or "end_turn",
        text_blocks=text_blocks,
        tool_calls=tool_calls,
        raw=resp,
    )


# ---------------------------------------------------------------------------
# MockLLM — scripted, runs without any network.
# ---------------------------------------------------------------------------
# Scripting model: each call to converse() pops from a queue of canned
# responses. This is enough to walk through the agent loop in a demo and
# see every mechanism fire (tool calls, tool results, final text).
#
# For memory extraction/consolidation we key off the prompt's content.
class MockLLM:
    def __init__(self, model_name: str = "mock-model"):
        self.model_name = model_name
        self._script: list[ClaudeResponse] = []

    # Tests / demo set the script; the harness pops from it as conversations run.
    def set_script(self, responses: list[ClaudeResponse]) -> None:
        self._script = list(responses)

    def converse(self, *, system, messages, tools, max_tokens=2048) -> ClaudeResponse:
        if not self._script:
            return ClaudeResponse(
                stop_reason="end_turn",
                text_blocks=["[MockLLM] No scripted response available."],
            )
        return self._script.pop(0)

    def complete(self, prompt: str, max_tokens: int = 1024) -> str:
        # Route based on which prompt this is.
        if "memory-extraction" in prompt.lower() or "extracted facts" in prompt.lower():
            return _mock_extract(prompt)
        if "consolidation" in prompt.lower() or "updated memory" in prompt.lower():
            return _mock_consolidate(prompt)
        return "[MockLLM completion]"


def _mock_extract(prompt: str) -> str:
    """Deterministic extraction for the demo — pulls a couple of plausible facts."""
    t = prompt.lower()
    facts = []
    if "cantonese" in t:
        facts.append("- Client prefers Cantonese for conversations")
    if "fcn" in t:
        facts.append("- Client expressed interest in FCN products this session")
    if "daughter" in t or "child" in t:
        facts.append("- Client mentioned family-related liquidity needs")
    if "conservative" in t or "保守" in prompt:
        facts.append("- Client reiterated conservative risk posture")
    if not facts:
        return "NONE"
    return "\n".join(facts)


def _mock_consolidate(prompt: str) -> str:
    """Naive merge for the demo: take the 'New facts' section verbatim if no existing, else concat+dedupe."""
    # Split on the headers we know are in the prompt template.
    import re
    existing_m = re.search(r"## Existing memory\s*(.*?)\s*## New facts", prompt, re.S)
    new_m = re.search(r"## New facts\s*(.*?)\s*## Updated memory", prompt, re.S)
    existing = (existing_m.group(1).strip() if existing_m else "").strip()
    new_facts = (new_m.group(1).strip() if new_m else "").strip()

    if existing == "(none)":
        existing = ""

    existing_lines = [l for l in existing.splitlines() if l.strip().startswith("-")]
    new_lines = [l for l in new_facts.splitlines() if l.strip().startswith("-")]

    seen = set()
    out = []
    for line in existing_lines + new_lines:
        key = line.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(line.strip())
    return "\n".join(out) if out else ""


# ---------------------------------------------------------------------------
# Factory — pick the right backend based on config.
# ---------------------------------------------------------------------------
def build_llms(settings) -> tuple[object, object]:
    """
    Returns (main_llm, cheap_llm). Cheap is used for extraction; main for
    the agent loop and consolidation.
    """
    if settings.use_mock_llm:
        logger.warning("ANTHROPIC_API_KEY not set — using MockLLM. Demo runs offline.")
        return MockLLM(settings.model_main), MockLLM(settings.model_cheap)
    return (
        AnthropicLLM(settings.anthropic_api_key, settings.model_main),
        AnthropicLLM(settings.anthropic_api_key, settings.model_cheap),
    )
