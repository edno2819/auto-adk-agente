"""Hierarquia de exceções do transpilador.

Cada tipo mapeia para um exit code distinto na CLI (ver transpiler.cli).
Stages levantam essas exceções em vez de usar `escalate` porque
`SequentialAgent` do ADK não honra `escalate` como early-exit.
"""
from __future__ import annotations


class TranspilerError(Exception):
    """Base de todas as falhas esperadas do transpilador."""


class SchemaValidationError(TranspilerError):
    """Schema.json violou o contrato Pydantic (Stage 2)."""


class ToolProbeError(TranspilerError):
    """MCP ou REST endpoint inalcançável no probe (Stage 3)."""


class FeasibilityRejected(TranspilerError):
    """Agente especialista concluiu que o caso de uso é inviável (Stage 4)."""

    def __init__(self, reason: str, gaps: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.gaps = gaps or []


class MaxIterationsReached(TranspilerError):
    """Loop de refinamento (Stage 6↔7) esgotou as 3 iterações sem aprovação.

    Diferente das demais, esta NÃO impede a escrita do arquivo final —
    o Writer ainda materializa a última tentativa e marca a flag no meta.
    """

    def __init__(self, last_output_path: str, issues: list[str]):
        super().__init__(f"Max iterations reached. Output saved at {last_output_path}")
        self.last_output_path = last_output_path
        self.issues = issues
