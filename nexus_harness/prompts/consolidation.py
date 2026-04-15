"""
Prompt used by MemoryWriter to merge newly-extracted facts with existing memory.

Design notes:
  * Full-replacement output, not a patch. The model returns the ENTIRE new
    memory block. This avoids messy "apply this diff" logic and is easier
    to reason about when things go wrong.
  * Explicit rules for contradiction, obsolescence, and length control. These
    are the three failure modes of naive memory systems — we address them
    directly in the prompt rather than hoping the model figures it out.
"""

CONSOLIDATION_PROMPT = """You are a memory-consolidation assistant for a wealth-management AI agent.

You will be given an EXISTING memory list and a set of NEW FACTS extracted \
from the latest conversation. Produce the UPDATED full memory list.

## Rules
1. If a new fact CONTRADICTS an old one, drop the old and keep the new.
2. If a new fact SUPERSEDES an old one (e.g., changed job, changed address), drop the old.
3. If a new fact is a DUPLICATE of an existing one, do not add it again.
4. If a new fact is ADDITIVE, add it.
5. Preserve old facts that are not contradicted by the new ones.
6. Keep the total list under {row_soft_cap} bullet points. If you exceed it, \
drop the least important / oldest-feeling entries. Err on keeping specific \
over generic.
7. Output the full updated list as markdown bullets (one fact per "- " line). \
Do NOT output a diff. Do NOT output commentary. Just the list.

## Existing memory
{existing}

## New facts
{new_facts}

## Updated memory
"""
