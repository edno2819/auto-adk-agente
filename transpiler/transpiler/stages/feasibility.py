"""Stage 4 — Feasibility analysis.

Composto por dois sub-agentes:
- `FeasibilityAnalyst` (LlmAgent): lê `validated_spec_json` + `tool_report_json`
  via interpolação de state, emite JSON com veredicto.
- `FeasibilityGate` (DeterministicStage): parseia o JSON, abre exceção
  `FeasibilityRejected` se o veredicto for `"infeasible"`, caso contrário
  publica o verdict estruturado em `session.state`.
"""
from __future__ import annotations

from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from pydantic import ValidationError

from transpiler.errors import FeasibilityRejected
from transpiler.llm.factory import build_llm_agent, load_prompt
from transpiler.observability.meta import MetaCollector
from transpiler.schemas.artifacts import FeasibilityVerdict
from transpiler.stages._base import DeterministicStage
from transpiler.state_keys import FEASIBILITY_VERDICT
from transpiler.stages._parse import parse_strict_json


FEASIBILITY_RAW_KEY = "_feasibility_raw"


def build_feasibility_llm(meta: MetaCollector) -> LlmAgent:
    instruction = (
        load_prompt("feasibility")
        + "\n\n---\n\n"
        + "## validated_spec\n\n```json\n{validated_spec_json}\n```\n\n"
        + "## tool_report\n\n```json\n{tool_report_json}\n```\n"
    )
    return build_llm_agent(
        name="FeasibilityAnalyst",
        instruction=instruction,
        description="Decides whether the spec is feasible given the discovered tools.",
        meta=meta,
        output_key=FEASIBILITY_RAW_KEY,
    )


class FeasibilityGate(DeterministicStage):
    name: str = "FeasibilityGate"
    description: str = "Parses the feasibility verdict and aborts if infeasible."

    async def execute(self, ctx) -> dict[str, Any]:
        raw = ctx.session.state.get(FEASIBILITY_RAW_KEY, "")
        try:
            data = parse_strict_json(raw)
            verdict = FeasibilityVerdict.model_validate(data)
        except (ValueError, ValidationError) as exc:
            raise FeasibilityRejected(
                f"FeasibilityAnalyst returned malformed verdict: {exc}"
            ) from exc

        if verdict.status == "infeasible":
            raise FeasibilityRejected(verdict.reasoning, verdict.gaps)

        return {FEASIBILITY_VERDICT: verdict.model_dump()}
