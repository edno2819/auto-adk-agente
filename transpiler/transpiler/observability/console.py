"""Logger user-facing de progresso do pipeline (imprime em stderr).

Cada stage emite uma linha ao começar e outra ao terminar, com
rotulagem consistente para o usuário identificar rapidamente em
qual etapa o pipeline está. Separado do MetaCollector (que escreve
o meta.json) porque os objetivos são distintos: o collector é
estruturado/offline, este é linha-a-linha ao vivo.
"""
from __future__ import annotations

import sys


CYAN = "\033[36m"
GREEN = "\033[32m"
RED = "\033[31m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"


# (stage-id, descrição curta) por nome de agente do pipeline.
STAGE_INFO: dict[str, tuple[str, str]] = {
    "PreflightStage":        ("stage 1+2", "schema parse & validation"),
    "ToolDiscoveryStage":    ("stage 3",   "tool discovery"),
    "FeasibilityAnalyst":    ("stage 4",   "feasibility (LLM)"),
    "FeasibilityGate":       ("stage 4",   "feasibility gate"),
    "FlowSynthesizer":       ("stage 5",   "flow synthesis (LLM)"),
    "FlowSynthGate":         ("stage 5",   "flow synth gate"),
    "CodeGenerator":         ("stage 6",   "code generator (LLM)"),
    "CodeGenerationCollect": ("stage 6",   "code generation collect"),
    "Reviewer":              ("stage 7",   "reviewer (LLM)"),
    "ReviewerGate":          ("stage 7",   "reviewer gate"),
    "WriterStage":           ("stage 8",   "writer (atomic write)"),
}


def _label(agent: str) -> str:
    info = STAGE_INFO.get(agent)
    if not info:
        return agent
    stage, desc = info
    return f"{BOLD}{stage}{RESET} · {agent} {DIM}— {desc}{RESET}"


def log_stage_start(agent: str) -> None:
    print(f"  {CYAN}▸{RESET} {_label(agent)} {DIM}…{RESET}", file=sys.stderr, flush=True)


def log_stage_end(agent: str, duration_ms: int, status: str = "ok") -> None:
    marker = f"{GREEN}✓{RESET}" if status == "ok" else f"{RED}✗{RESET}"
    print(
        f"  {marker} {_label(agent)} {DIM}({duration_ms} ms){RESET}",
        file=sys.stderr,
        flush=True,
    )


__all__ = ["log_stage_start", "log_stage_end", "STAGE_INFO"]
