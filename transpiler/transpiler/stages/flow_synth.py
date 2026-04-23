"""Stage 5 — Verbal flow synthesis.

LlmAgent `FlowSynthesizer` produz um plano passo a passo em JSON estrito.
`FlowSynthGate` valida o JSON e publica `verbal_flow` em session.state.
"""
from __future__ import annotations

import json
from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from pydantic import ValidationError

from transpiler.errors import TranspilerError
from transpiler.llm.factory import build_llm_agent, load_prompt
from transpiler.observability.meta import MetaCollector
from transpiler.schemas.artifacts import VerbalFlow
from transpiler.stages._base import DeterministicStage
from transpiler.stages._parse import parse_strict_json
from transpiler.state_keys import VERBAL_FLOW


FLOW_RAW_KEY = "_flow_raw"


def build_flow_synth_llm(meta: MetaCollector) -> LlmAgent:
    instruction = (
        load_prompt("flow_synth")
        + "\n\n---\n\n"
        + "## validated_spec\n\n```json\n{validated_spec_json}\n```\n\n"
        + "## tool_report\n\n```json\n{tool_report_json}\n```\n"
    )
    return build_llm_agent(
        name="FlowSynthesizer",
        instruction=instruction,
        description="Produces an ordered natural-language flow for the agent to implement.",
        meta=meta,
        output_key=FLOW_RAW_KEY,
    )


class FlowSynthGate(DeterministicStage):
    name: str = "FlowSynthGate"
    description: str = "Parses the verbal flow JSON and stores it in state."

    async def execute(self, ctx) -> dict[str, Any]:
        raw = ctx.session.state.get(FLOW_RAW_KEY, "")
        try:
            data = parse_strict_json(raw)
            flow = VerbalFlow.model_validate(data)
        except (ValueError, ValidationError) as exc:
            raise TranspilerError(f"FlowSynthesizer returned malformed JSON: {exc}") from exc

        if not flow.steps:
            raise TranspilerError("FlowSynthesizer returned an empty step list.")

        dumped = flow.model_dump()
        return {
            VERBAL_FLOW: dumped,
            "verbal_flow_json": json.dumps(dumped, ensure_ascii=False, indent=2),
        }
