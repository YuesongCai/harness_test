"""
The Agent Loop. This is the *one* file that encodes how Claude-style
harnesses work. If you read only one file in this codebase, read this one.

Pattern (the whole thing, unabridged):

    while True:
        resp = llm.converse(system, messages, tools)

        messages.append({"role": "assistant", "content": resp.raw_content})

        if resp.stop_reason != "tool_use":
            return resp              # model is done

        tool_results = []
        for call in resp.tool_calls:
            result = registry.dispatch(call.name, call.input, ctx)
            tool_results.append(tool_result_block(call.id, result))

        messages.append({"role": "user", "content": tool_results})

That's it. Everything else — streaming, retries, context compaction,
multi-agent coordinator, permission hooks, MCP — is a decoration around
this kernel. We keep the kernel naked here so the mental model is clear.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .tools.base import ToolContext
from .tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass
class AgentRunResult:
    final_text: str
    messages: list[dict] = field(default_factory=list)   # full transcript for memory writer
    iterations: int = 0
    stop_reason: str = "end_turn"


def run_agent_loop(
    *,
    llm,
    registry: ToolRegistry,
    system_prompt: str,
    user_message: str,
    ctx: ToolContext,
    max_iterations: int = 10,
    max_tokens: int = 2048,
) -> AgentRunResult:
    """
    Run the agent loop until the model stops calling tools (or we hit the
    iteration cap).

    `messages` is the Claude-format list of {role, content}. We append both
    assistant responses and synthetic user messages that carry tool_result
    blocks back to the model.
    """
    messages: list[dict] = [{"role": "user", "content": user_message}]

    tool_specs = registry.as_llm_specs()

    final_text = ""
    stop_reason = "end_turn"

    for i in range(1, max_iterations + 1):
        logger.info("── agent iteration %d ──", i)
        resp = llm.converse(
            system=system_prompt,
            messages=messages,
            tools=tool_specs,
            max_tokens=max_tokens,
        )

        # Claude expects the assistant turn we append back to look like the
        # response content blocks. We reconstruct a minimal version here.
        assistant_content: list[dict] = []
        for t in resp.text_blocks:
            assistant_content.append({"type": "text", "text": t})
        for tc in resp.tool_calls:
            assistant_content.append({
                "type": "tool_use",
                "id": tc["id"], "name": tc["name"], "input": tc["input"],
            })
        messages.append({"role": "assistant", "content": assistant_content})

        final_text = "\n".join(resp.text_blocks).strip()
        stop_reason = resp.stop_reason

        # Exit condition: model returned with no more tool calls.
        if resp.stop_reason != "tool_use":
            return AgentRunResult(
                final_text=final_text,
                messages=messages,
                iterations=i,
                stop_reason=resp.stop_reason,
            )

        # Otherwise, dispatch every tool call and feed results back.
        tool_result_blocks: list[dict] = []
        for call in resp.tool_calls:
            logger.info("  → dispatching tool %s", call["name"])
            result = registry.dispatch(call["name"], call["input"], ctx)
            tool_result_blocks.append({
                "type": "tool_result",
                "tool_use_id": call["id"],
                "content": result.to_llm_text(),
                "is_error": not result.ok,
            })
        messages.append({"role": "user", "content": tool_result_blocks})

    # If we drop out of the loop, the model was still trying to call tools.
    logger.warning("agent loop hit max_iterations=%d", max_iterations)
    return AgentRunResult(
        final_text=final_text or "[agent reached max iterations without final answer]",
        messages=messages,
        iterations=max_iterations,
        stop_reason="max_iterations",
    )
