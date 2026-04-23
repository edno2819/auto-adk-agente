"""Stage 6 — Code generation.

LlmAgent `CodeGenerator` produz um `GeneratedAgentBundle` em JSON estrito.
`CodeGenerationCollect` faz o parse, valida que `agent_code` é sintaxe
Python válida, e faz APPEND em `generation_attempts[]` (preserva histórico
de todas as iterações do loop para o meta log).
"""
from __future__ import annotations

import ast
from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from pydantic import ValidationError

from transpiler.errors import TranspilerError
from transpiler.llm.factory import build_llm_agent, load_prompt
from transpiler.observability.meta import MetaCollector
from transpiler.schemas.artifacts import GeneratedAgentBundle
from transpiler.stages._base import DeterministicStage
from transpiler.stages._parse import parse_strict_json
from transpiler.state_keys import GENERATION_ATTEMPTS, REVIEW_VERDICT


CODE_RAW_KEY = "_code_raw"


def build_code_generator_llm(meta: MetaCollector) -> LlmAgent:
    instruction = (
        load_prompt("code_gen")
        + "\n\n---\n\n"
        + "## validated_spec\n\n```json\n{validated_spec_json}\n```\n\n"
        + "## tool_report\n\n```json\n{tool_report_json}\n```\n\n"
        + "## verbal_flow\n\n```json\n{verbal_flow_json}\n```\n\n"
        + "## review_verdict (empty on first iteration)\n\n"
        + "```json\n{review_verdict_json}\n```\n"
    )
    return build_llm_agent(
        name="CodeGenerator",
        instruction=instruction,
        description="Generates the complete Python agent code targeting Google ADK.",
        meta=meta,
        output_key=CODE_RAW_KEY,
    )


class CodeGenerationCollect(DeterministicStage):
    name: str = "CodeGenerationCollect"
    description: str = "Parses the generated bundle and appends to generation_attempts."

    async def execute(self, ctx) -> dict[str, Any]:
        raw = ctx.session.state.get(CODE_RAW_KEY, "")
        try:
            data = parse_strict_json(raw)
            bundle = GeneratedAgentBundle.model_validate(data)
        except (ValueError, ValidationError) as exc:
            raise TranspilerError(f"CodeGenerator returned malformed JSON: {exc}") from exc

        # Guard sintaxe: se o código não parseia, o Reviewer vai rejeitar;
        # marcamos isso aqui para o Reviewer ver sem ambiguidade.
        syntax_error: str | None = None
        try:
            ast.parse(bundle.agent_code)
        except SyntaxError as exc:
            syntax_error = f"SyntaxError at line {exc.lineno}: {exc.msg}"

        prior = list(ctx.session.state.get(GENERATION_ATTEMPTS) or [])
        bundle.iteration = len(prior) + 1
        prior.append(bundle.model_dump())

        import json as _json

        latest_json = _json.dumps(bundle.model_dump(), ensure_ascii=False)

        delta: dict[str, Any] = {
            GENERATION_ATTEMPTS: prior,
            "latest_generation_json": latest_json,
            "_code_syntax_error": syntax_error or "",
        }

        # Keep review_verdict_json always defined so the LlmAgent interpolation
        # doesn't choke on iteration 1. If syntax error was detected, pre-seed
        # the review with it so even an over-lenient Reviewer still loops.
        if syntax_error:
            delta["review_verdict_json"] = _json.dumps(
                {
                    "status": "needs_refinement",
                    "issues": [
                        {
                            "severity": "critical",
                            "message": syntax_error,
                            "location": "global",
                        }
                    ],
                }
            )
        return delta
