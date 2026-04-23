"""Artefatos intermediários que trafegam em `session.state` entre as stages.

Tudo aqui é Pydantic — stages chamam `.model_dump()` antes de colocar no
`state_delta` (ADK serializa para JSON em session services persistentes).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# --- Stage 3: Tool discovery ------------------------------------------------

ProbeStatus = Literal["ok", "unreachable", "auth_missing"]


class ToolCapability(BaseModel):
    """Uma funcionalidade exposta por uma tool (após o probe)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    parameters: dict[str, str] = Field(default_factory=dict)  # name → type hint


class ToolProbeEntry(BaseModel):
    """Resultado do probe de uma única tool do schema."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str
    protocol: Literal["mcp_sse", "rest"]
    url: str
    status: ProbeStatus
    auth_type: str = "none"
    capabilities: list[ToolCapability] = Field(default_factory=list)
    error: str | None = None


class ToolDiscoveryReport(BaseModel):
    """Resumo consolidado das tools descobertas (Stage 3 → 4+5+6)."""

    model_config = ConfigDict(extra="forbid")

    entries: list[ToolProbeEntry] = Field(default_factory=list)


# --- Stage 4: Feasibility ---------------------------------------------------

FeasibilityStatus = Literal["feasible", "infeasible"]


class FeasibilityVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: FeasibilityStatus
    reasoning: str
    gaps: list[str] = Field(default_factory=list)


# --- Stage 5: Verbal flow ---------------------------------------------------


class VerbalFlow(BaseModel):
    """Plano passo a passo em linguagem natural."""

    model_config = ConfigDict(extra="forbid")

    steps: list[str]
    summary: str = ""


# --- Stage 6: Geração de código --------------------------------------------


class GeneratedAgentBundle(BaseModel):
    """Código e metadados de UMA tentativa de geração.

    CodeGenerator produz isso por iteração — append em `generation_attempts[]`
    para o meta.json guardar histórico completo.
    """

    model_config = ConfigDict(extra="forbid")

    agent_code: str                       # conteúdo final de agente.py
    requirements: list[str] = Field(default_factory=list)
    env_vars: list[str] = Field(default_factory=list)
    readme_extras: str = ""               # seções custom para o readme.md
    iteration: int = 1


# --- Stage 7: Review --------------------------------------------------------

ReviewStatus = Literal["approved", "needs_refinement"]


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["critical", "major", "minor"]
    message: str
    location: str = ""                    # ex.: "build_agent()" ou "line 42"


class ReviewVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ReviewStatus
    issues: list[ReviewIssue] = Field(default_factory=list)
    iteration: int = 1


__all__ = [
    "ToolDiscoveryReport",
    "ToolProbeEntry",
    "ToolCapability",
    "FeasibilityVerdict",
    "VerbalFlow",
    "GeneratedAgentBundle",
    "ReviewVerdict",
    "ReviewIssue",
]
