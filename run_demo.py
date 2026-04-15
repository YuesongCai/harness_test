"""
End-to-end demo: a single RM conversation that exercises the whole harness.

If ANTHROPIC_API_KEY is set, this runs against the real Claude API.
If not, it runs with a scripted MockLLM so you can see the loop fire
with zero setup:

    python run_demo.py

The MockLLM script below is deliberately written like a real trace so you
can read it to understand what a real agent would do step-by-step. Each
entry corresponds to ONE iteration of the agent loop.
"""
from __future__ import annotations

import logging
import sys
import time

from nexus_harness.config import settings
from nexus_harness.harness import ConversationRequest, NexusHarness
from nexus_harness.llm import ClaudeResponse, MockLLM


# ---------------------------------------------------------------------------
# Logging — verbose on purpose. Read the logs, not just the final text.
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)-5s %(name)-25s %(message)s",
)


def _script_mock_if_needed(harness: NexusHarness) -> None:
    """If we're in mock mode, queue up a realistic-looking agent run."""
    if not isinstance(harness.llm_main, MockLLM):
        return

    # Iteration 1: model decides to look up the client profile and the portfolio
    # IN PARALLEL, before saying anything.
    harness.llm_main.set_script([
        ClaudeResponse(
            stop_reason="tool_use",
            text_blocks=["Let me pull up the client's profile and holdings first."],
            tool_calls=[
                {"id": "t1", "name": "get_client_profile", "input": {"client_id": "C001"}},
                {"id": "t2", "name": "get_portfolio",     "input": {"client_id": "C001"}},
            ],
        ),
        # Iteration 2: model has profile + holdings, decides to search products.
        ClaudeResponse(
            stop_reason="tool_use",
            text_blocks=["Got it. Searching the shelf for conservative income ideas."],
            tool_calls=[
                {"id": "t3", "name": "search_products",
                 "input": {"category": "Fixed Income", "risk_level": "Conservative"}},
            ],
        ),
        # Iteration 3: model synthesizes the final answer — no more tool calls.
        ClaudeResponse(
            stop_reason="end_turn",
            text_blocks=[
                "Here's a quick summary for Wong Ka Ming (C001):\n\n"
                "**Profile** — Conservative, 5-10M HKD AUM, 5-10y horizon, "
                "prefers Fixed Income / FCN.\n\n"
                "**Current allocation** — 35% HK Gov bonds, 25% global equity fund, "
                "20% Tech FCN, 20% cash. Total ~HK$7.85M.\n\n"
                "**Two ideas that fit the mandate:**\n"
                "- *HK Gov Bond 2027* (BOND-HK-AAA-2027): ~3.8% yield, AAA, 30m tenor — "
                "already held, could add to cash bucket.\n"
                "- *IG Corporate Bond 2028* (BOND-IG-CORP-2028): ~5.2% yield, A rated, "
                "36m — picks up ~140bps over the gov bond at a modest credit step.\n\n"
                "I can draft the client-facing note if you want."
            ],
            tool_calls=[],
        ),
    ])

    # The memory writer uses llm_cheap (extract) and llm_main (consolidate) via
    # .complete(); MockLLM routes those automatically based on the prompt text.


def main() -> int:
    harness = NexusHarness(settings)

    _script_mock_if_needed(harness)

    req = ConversationRequest(
        tenant_id="eam_bluepeak",
        rm_user_id="rm_001",
        client_id="C001",
        user_message=(
            "Help me prep for my call with C001 this afternoon. "
            "Show me his profile, current allocation, and a couple of "
            "conservative income ideas I could float. Client prefers "
            "Cantonese, by the way."
        ),
    )

    print("\n" + "=" * 72)
    print("USER:")
    print(req.user_message)
    print("=" * 72)

    resp = harness.handle(req)

    print("\n" + "=" * 72)
    print("AGENT (after %d iterations, stop=%s):" % (resp.iterations, resp.stop_reason))
    print("=" * 72)
    print(resp.text)
    print()

    # Give the background memory writer a moment to finish before we exit,
    # so we can dump the resulting memory to the console for inspection.
    time.sleep(0.5)

    print("=" * 72)
    print("MEMORY AFTER THIS CONVERSATION")
    print("=" * 72)
    mem = harness.store.get(
        tenant_id=req.tenant_id,
        rm_user_id=req.rm_user_id,
        client_id=req.client_id,
        memory_type="client_context",
    )
    if mem:
        print(f"[version={mem.version}, tokens≈{mem.token_count}, updated_at={mem.updated_at}]")
        print(mem.content or "(empty)")
    else:
        print("(no memory recorded — transcript had nothing durable)")

    print()
    print("=" * 72)
    print("AUDIT LOG (last 5 rows)")
    print("=" * 72)
    for row in harness.store.list_audit(req.tenant_id, req.rm_user_id, limit=5):
        print(f" - {row['created_at']} [{row['change_source']}] "
              f"{row['memory_type']} client={row['client_id']} "
              f"via {row['model_used']}")

    harness.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
