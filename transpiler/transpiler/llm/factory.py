"""Factory que resolve provider/modelo do `config/models.yaml` e produz
um `LlmAgent` do ADK com callbacks de observability já ligados.

- Google (Gemini): passa a string do modelo direto para `LlmAgent(model=...)`.
- Anthropic (Claude): usa `google.adk.models.lite_llm.LiteLlm` (abstração
  oficial do ADK). Requer `litellm` instalado + `ANTHROPIC_API_KEY`.

Mantendo uma única seam (`resolve_model`) evita duplicar uma camada
`LLMClient` paralela e preserva o token accounting nativo do ADK.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from google.adk.agents.llm_agent import LlmAgent

from config.loader import AgentModelConfig, resolve_agent_config
from transpiler.observability.callbacks import (
    make_after_agent_cb,
    make_after_model_cb,
    make_before_agent_cb,
    make_before_model_cb,
)
from transpiler.observability.meta import MetaCollector


def resolve_model(agent_name: str) -> tuple[Any, AgentModelConfig]:
    """Retorna (model_spec_para_LlmAgent, config_resolvida).

    `model_spec_para_LlmAgent` é str para Gemini ou `LiteLlm(...)` para Anthropic.
    """
    cfg = resolve_agent_config(agent_name)
    if cfg.provider == "google":
        return cfg.model, cfg
    if cfg.provider == "anthropic":
        # Import tardio: LiteLlm requer litellm instalado; só falha se realmente usado.
        from google.adk.models.lite_llm import LiteLlm

        return LiteLlm(model=f"anthropic/{cfg.model}"), cfg
    raise ValueError(f"Unknown provider: {cfg.provider!r}")


def load_prompt(name: str) -> str:
    """Carrega um prompt .md do diretório prompts/ (em inglês)."""
    path = Path(__file__).resolve().parent.parent / "prompts" / f"{name}.md"
    return path.read_text(encoding="utf-8")


def build_llm_agent(
    *,
    name: str,
    instruction: str,
    description: str,
    meta: MetaCollector,
    output_key: str | None = None,
    tools: list[Any] | None = None,
) -> LlmAgent:
    """Constrói um LlmAgent do ADK com:
    - modelo resolvido via config/models.yaml,
    - callbacks de observability (tokens, duração) alimentando o MetaCollector,
    - opcional `output_key` para materializar a saída do agente em session.state.
    """
    model_spec, cfg = resolve_model(name)
    return LlmAgent(
        name=name,
        model=model_spec,
        instruction=instruction,
        description=description,
        tools=tools or [],
        output_key=output_key,
        before_agent_callback=make_before_agent_cb(meta),
        before_model_callback=make_before_model_cb(meta),
        after_model_callback=make_after_model_cb(meta),
        after_agent_callback=make_after_agent_cb(meta, cfg.provider, cfg.model),
    )


__all__ = ["resolve_model", "load_prompt", "build_llm_agent"]
