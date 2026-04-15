"""
NexusHarness — the orchestrator that wires everything together.

You hold a NexusHarness instance for the lifetime of your process; each
incoming conversation is ONE call to `harness.handle(...)`.

Lifecycle of a single conversation:

    1. Build ToolContext (tenant/rm/client)
    2. MemoryReader → memory block
    3. build_system_prompt(memory_block) → system string
    4. run_agent_loop(...) → final_text + transcript
    5. MemoryWriter.process(transcript) in a background thread
    6. return final_text to the caller

You do NOT instantiate tools, LLMs, or the DB directly — let the harness
own them. If you need a new capability, add a tool (and maybe a prompt
section). Don't monkey-patch internals from the outside.
"""
from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass
from typing import Optional

from .agent_loop import AgentRunResult, run_agent_loop
from .config import Settings, settings as default_settings
from .llm import build_llms
from .memory import MemoryReader, MemoryStore, MemoryWriter
from .permissions import PermissionGuard
from .prompts import build_system_prompt
from .tools import ToolContext, build_default_registry

logger = logging.getLogger(__name__)


@dataclass
class ConversationRequest:
    tenant_id: str
    rm_user_id: str
    user_message: str
    client_id: Optional[str] = None
    conversation_id: Optional[str] = None
    read_only: bool = False


@dataclass
class ConversationResponse:
    text: str
    conversation_id: str
    iterations: int
    stop_reason: str


class NexusHarness:
    def __init__(self, settings: Settings = default_settings):
        self.settings = settings

        # --- LLMs -----------------------------------------------------------
        self.llm_main, self.llm_cheap = build_llms(settings)

        # --- Memory --------------------------------------------------------
        self.store = MemoryStore(settings.db_path)
        self.memory_reader = MemoryReader(self.store, settings.mock_data_dir)
        self.memory_writer = MemoryWriter(
            store=self.store,
            llm_cheap=self.llm_cheap,
            llm_mid=self.llm_main,
            row_soft_cap=settings.memory_row_soft_cap,
        )

        # --- Tools ---------------------------------------------------------
        self.guard = PermissionGuard()
        self.registry = build_default_registry(settings, self.guard)

        logger.info(
            "NexusHarness ready: %d tools registered, memory db=%s, mock_llm=%s",
            len(self.registry.names()), settings.db_path, settings.use_mock_llm,
        )

    # ------------------------------------------------------------------ main

    def handle(self, req: ConversationRequest) -> ConversationResponse:
        conv_id = req.conversation_id or str(uuid.uuid4())
        ctx = ToolContext(
            tenant_id=req.tenant_id,
            rm_user_id=req.rm_user_id,
            client_id=req.client_id,
            conversation_id=conv_id,
            extras={"read_only": req.read_only},
        )

        # 1. Build the memory block that will live in the system prompt.
        memory_block = self.memory_reader.build_memory_block(
            tenant_id=req.tenant_id,
            rm_user_id=req.rm_user_id,
            client_id=req.client_id,
        )
        system_prompt = build_system_prompt(memory_block)

        # 2. Run the agent loop.
        result: AgentRunResult = run_agent_loop(
            llm=self.llm_main,
            registry=self.registry,
            system_prompt=system_prompt,
            user_message=req.user_message,
            ctx=ctx,
            max_iterations=self.settings.max_tool_iterations,
            max_tokens=self.settings.max_output_tokens,
        )

        # 3. Fire-and-forget memory write. The user already got their answer.
        #    We include the initial user_message at the head of the transcript
        #    so the extractor sees what the user actually said.
        transcript: list[dict] = [{"role": "user", "content": req.user_message}]
        transcript.extend(result.messages[1:])  # skip the duplicate first user msg

        threading.Thread(
            target=self.memory_writer.process,
            kwargs={
                "tenant_id": req.tenant_id,
                "rm_user_id": req.rm_user_id,
                "client_id": req.client_id,
                "transcript": transcript,
                "conversation_id": conv_id,
            },
            daemon=True,
        ).start()

        return ConversationResponse(
            text=result.final_text,
            conversation_id=conv_id,
            iterations=result.iterations,
            stop_reason=result.stop_reason,
        )

    def close(self) -> None:
        self.store.close()
