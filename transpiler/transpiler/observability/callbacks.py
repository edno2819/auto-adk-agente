"""Callbacks ADK que alimentam o `MetaCollector`.

São ligados pela factory em `llm/factory.py` a cada `LlmAgent` criado.
Capturam tokens via `llm_response.usage_metadata` e duração por agente.
"""
from __future__ import annotations

import time
from typing import Any

from transpiler.observability.console import log_stage_end, log_stage_start
from transpiler.observability.meta import MetaCollector, MetaEntry


def make_before_agent_cb(meta: MetaCollector):
    """Log e stash do timestamp quando o LlmAgent começa a rodar.

    Usamos `before_agent_callback` (do BaseAgent) porque fire uma única vez
    por execução do agente, enquanto `before_model_callback` pode disparar
    múltiplas vezes se houver chamadas ao modelo em sequência.
    """

    def _cb(callback_context):  # type: ignore[no-untyped-def]
        agent = getattr(callback_context, "agent_name", "unknown")
        callback_context.state[f"_t0_{agent}"] = time.perf_counter()
        log_stage_start(agent)
        return None

    return _cb


def make_before_model_cb(meta: MetaCollector):
    """No-op hoje — mantido como seam caso precisemos de metadata pré-modelo."""

    def _cb(callback_context, llm_request):  # type: ignore[no-untyped-def]
        return None

    return _cb


def make_after_model_cb(meta: MetaCollector):
    """Extrai tokens do `llm_response.usage_metadata` e acumula no collector.

    Guardas com `getattr` porque LiteLlm/Gemini divergem em versões antigas.
    """

    def _cb(callback_context, llm_response):  # type: ignore[no-untyped-def]
        agent = getattr(callback_context, "agent_name", "unknown")
        usage = getattr(llm_response, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        meta.record_llm_usage(agent, tokens_in, tokens_out)
        return None

    return _cb


def make_after_agent_cb(meta: MetaCollector, provider: str, model: str):
    """Emite a linha JSON final quando o LlmAgent termina sua invocação."""

    def _cb(callback_context):  # type: ignore[no-untyped-def]
        agent = getattr(callback_context, "agent_name", "unknown")
        t0 = callback_context.state.get(f"_t0_{agent}")
        duration_ms = int((time.perf_counter() - t0) * 1000) if t0 else 0
        tokens_in, tokens_out = meta.pop_llm_totals(agent)
        meta.emit(
            MetaEntry(
                agent=agent,
                file="",  # LLM stages não escrevem arquivo diretamente
                provider=provider,
                model=model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                retries=0,
                duration_ms=duration_ms,
                status="ok",
            )
        )
        log_stage_end(agent, duration_ms, status="ok")
        return None

    return _cb


__all__ = [
    "make_before_agent_cb",
    "make_before_model_cb",
    "make_after_model_cb",
    "make_after_agent_cb",
]
