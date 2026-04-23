"""Helper para stages determinísticas (preflight, tool_discovery, writer).

Um `DeterministicStage` é um `BaseAgent` do ADK que encapsula uma
operação síncrona/async que escreve em `session.state` via `state_delta`
e emite seu próprio log no `MetaCollector`.

Não há LLM aqui — é apenas cola entre código Python e o grafo ADK.
"""
from __future__ import annotations

import time
from typing import Any, AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.events import Event, EventActions

from transpiler.observability.console import log_stage_end, log_stage_start
from transpiler.observability.meta import MetaCollector


class DeterministicStage(BaseAgent):
    """Base class para stages sem LLM.

    Subclasses sobrescrevem `execute(ctx) -> dict[str, Any]` (o dict vira
    `state_delta`). Timing e log vão automaticamente para o `MetaCollector`.
    """

    meta: MetaCollector
    model_config = {"arbitrary_types_allowed": True}

    async def _run_async_impl(  # type: ignore[override]
        self, ctx
    ) -> AsyncGenerator[Event, None]:
        log_stage_start(self.name)
        t0 = time.perf_counter()
        try:
            delta = await self.execute(ctx)
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            self.meta.emit_deterministic(
                agent=self.name,
                duration_ms=duration_ms,
                status="error",
                error=f"{type(exc).__name__}: {exc}",
            )
            log_stage_end(self.name, duration_ms, status="error")
            # Propaga — CLI mapeia a exceção para o exit code.
            raise

        duration_ms = int((time.perf_counter() - t0) * 1000)
        self.meta.emit_deterministic(
            agent=self.name,
            duration_ms=duration_ms,
            status="ok",
        )
        log_stage_end(self.name, duration_ms, status="ok")
        yield Event(
            author=self.name,
            actions=EventActions(state_delta=delta or {}),
        )

    async def execute(self, ctx) -> dict[str, Any]:
        raise NotImplementedError
