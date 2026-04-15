"""
All prompt text lives here. One file per prompt so they are easy to diff,
review, and eval. No prompt strings anywhere else in the codebase.
"""
from .system import build_system_prompt
from .extraction import EXTRACTION_PROMPT
from .consolidation import CONSOLIDATION_PROMPT

__all__ = ["build_system_prompt", "EXTRACTION_PROMPT", "CONSOLIDATION_PROMPT"]
