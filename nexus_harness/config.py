"""
All configuration lives here. No env reads anywhere else in the codebase.
Keep this file boring on purpose — a teammate should understand the entire
system's knobs by reading this one file.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    # --- LLM ---
    # If api_key is empty the harness will use MockLLM (scripted responses).
    # This lets the demo run with zero credentials — very useful for learning.
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    model_main: str = field(default_factory=lambda: os.getenv("NEXUS_MODEL_MAIN", "claude-sonnet-4-5"))
    model_cheap: str = field(default_factory=lambda: os.getenv("NEXUS_MODEL_CHEAP", "claude-haiku-4-5-20251001"))

    # --- Memory ---
    db_path: Path = field(default_factory=lambda: Path(os.getenv("NEXUS_DB_PATH", "./nexus_demo.db")))
    memory_token_budget: int = 3000          # how many tokens of memory we inject at most
    memory_row_soft_cap: int = 200           # when a memory crosses this, we ask the LLM to compress

    # --- Agent loop ---
    max_tool_iterations: int = 10            # safety stop — if the agent keeps calling tools, bail
    max_output_tokens: int = 2048

    # --- Paths for mock data (used by tools) ---
    mock_data_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parent.parent / "mock_data"
    )

    # --- Logging ---
    log_level: str = field(default_factory=lambda: os.getenv("NEXUS_LOG_LEVEL", "INFO"))

    @property
    def use_mock_llm(self) -> bool:
        return not bool(self.anthropic_api_key)


# Module-level singleton. Import this, don't re-instantiate.
settings = Settings()
