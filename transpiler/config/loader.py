"""Carregador tipado do `models.yaml`.

Converte o YAML em dataclasses imutáveis e expõe `resolve_agent_config(name)`
para que cada agente do pipeline obtenha seu provider/modelo/temperatura sem
precisar conhecer o formato do arquivo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml


Provider = Literal["anthropic", "google"]

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "models.yaml"


class ModelsConfigError(RuntimeError):
    """Erro ao carregar ou validar o `models.yaml`."""


@dataclass(frozen=True)
class AgentModelConfig:
    provider: Provider
    model: str
    temperature: float = 0.2

    def __post_init__(self) -> None:
        if self.provider not in ("anthropic", "google"):
            raise ModelsConfigError(
                f"provider inválido: '{self.provider}'. Use 'anthropic' ou 'google'."
            )
        if not self.model:
            raise ModelsConfigError("campo 'model' é obrigatório.")
        if not 0.0 <= self.temperature <= 2.0:
            raise ModelsConfigError(
                f"temperature fora do intervalo [0.0, 2.0]: {self.temperature}"
            )


@dataclass(frozen=True)
class ModelsConfig:
    default: AgentModelConfig
    agents: dict[str, AgentModelConfig] = field(default_factory=dict)
    fallbacks: dict[str, AgentModelConfig] = field(default_factory=dict)

    def resolve(self, agent_name: str) -> AgentModelConfig:
        """Retorna a config do agente, caindo no default quando ausente."""
        return self.agents.get(agent_name, self.default)

    def fallback(self, agent_name: str) -> AgentModelConfig | None:
        """Fallback explícito para o agente (ou None se não houver)."""
        return self.fallbacks.get(agent_name)


def _build_agent_config(raw: dict, context: str) -> AgentModelConfig:
    required = {"provider", "model"}
    missing = required - set(raw.keys())
    if missing:
        raise ModelsConfigError(
            f"{context}: campos obrigatórios ausentes: {sorted(missing)}"
        )
    return AgentModelConfig(
        provider=raw["provider"],
        model=raw["model"],
        temperature=float(raw.get("temperature", 0.2)),
    )


def load_models_config(path: Path | str | None = None) -> ModelsConfig:
    """Carrega `models.yaml` e devolve a estrutura tipada.

    Se `path` for None, usa `transpiler/config/models.yaml`.
    """
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise ModelsConfigError(f"arquivo de configuração não encontrado: {config_path}")

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ModelsConfigError(f"YAML inválido em {config_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ModelsConfigError(
            f"estrutura raiz de {config_path} deve ser um objeto YAML."
        )

    if "default" not in raw:
        raise ModelsConfigError("'default' é obrigatório em models.yaml.")

    default = _build_agent_config(raw["default"], "default")

    agents_raw = raw.get("agents") or {}
    if not isinstance(agents_raw, dict):
        raise ModelsConfigError("'agents' deve ser um mapeamento agent_name → config.")
    agents = {
        name: _build_agent_config(cfg, f"agents.{name}")
        for name, cfg in agents_raw.items()
    }

    fallbacks_raw = raw.get("fallbacks") or {}
    if not isinstance(fallbacks_raw, dict):
        raise ModelsConfigError("'fallbacks' deve ser um mapeamento agent_name → config.")
    fallbacks = {
        name: _build_agent_config(cfg, f"fallbacks.{name}")
        for name, cfg in fallbacks_raw.items()
    }

    return ModelsConfig(default=default, agents=agents, fallbacks=fallbacks)


def resolve_agent_config(
    agent_name: str, path: Path | str | None = None
) -> AgentModelConfig:
    """Atalho: carrega o YAML e resolve a config de um agente."""
    return load_models_config(path).resolve(agent_name)


__all__ = [
    "AgentModelConfig",
    "ModelsConfig",
    "ModelsConfigError",
    "Provider",
    "DEFAULT_CONFIG_PATH",
    "load_models_config",
    "resolve_agent_config",
]
