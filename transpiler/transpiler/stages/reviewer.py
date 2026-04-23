"""Stage 7 — Reviewer.

LlmAgent `Reviewer` inspeciona a última tentativa e devolve JSON com veredicto.
`ReviewerGate`:
- parseia o JSON,
- publica `review_verdict` em state (CodeGenerator lê na próxima iteração),
- refresca `review_verdict_json` (usado na interpolação do prompt),
- se `status == "approved"`, yield `Event(actions=EventActions(escalate=True))`
  para romper o `LoopAgent` imediatamente.

Se o código tinha SyntaxError detectado em `CodeGenerationCollect`, o gate
forçosamente trata como `needs_refinement` — não confia no LLM para captar isso.
"""
from __future__ import annotations

import json
import time
from typing import Any, AsyncGenerator

from google.adk.agents.llm_agent import LlmAgent
from google.adk.events import Event, EventActions
from pydantic import ValidationError

from transpiler.errors import TranspilerError
from transpiler.llm.factory import build_llm_agent, load_prompt
from transpiler.observability.meta import MetaCollector, MetaEntry
from transpiler.schemas.artifacts import ReviewVerdict
from transpiler.stages._base import DeterministicStage
from transpiler.stages._parse import parse_strict_json
from transpiler.state_keys import GENERATION_ATTEMPTS, REVIEW_VERDICT


REVIEW_RAW_KEY = "_review_raw"


def build_reviewer_llm(meta: MetaCollector) -> LlmAgent:
    instruction = (
        load_prompt("reviewer")
        + "\n\n---\n\n"
        + "## validated_spec\n\n```json\n{validated_spec_json}\n```\n\n"
        + "## verbal_flow\n\n```json\n{verbal_flow_json}\n```\n\n"
        + "## latest_generation\n\n```json\n{latest_generation_json}\n```\n\n"
        + "## detected_syntax_error (empty if none)\n\n"
        + "```\n{_code_syntax_error}\n```\n"
    )
    return build_llm_agent(
        name="Reviewer",
        instruction=instruction,
        description="Inspects the latest generated bundle and approves or requests refinement.",
        meta=meta,
        output_key=REVIEW_RAW_KEY,
    )


class ReviewerGate(DeterministicStage):
    """Post-processa o veredicto e decide se o LoopAgent deve encerrar.

    Diferente das demais deterministic stages, emite um Event customizado
    com `escalate=True` em caso de aprovação — por isso overrides
    `_run_async_impl` diretamente em vez de depender do fluxo de `execute()`.
    """

    name: str = "ReviewerGate"
    description: str = "Parses the review verdict, escalates on approval."

    async def _run_async_impl(  # type: ignore[override]
        self, ctx
    ) -> AsyncGenerator[Event, None]:
        t0 = time.perf_counter()
        raw = ctx.session.state.get(REVIEW_RAW_KEY, "")
        syntax_error = ctx.session.state.get("_code_syntax_error") or ""

        try:
            data = parse_strict_json(raw)
            verdict = ReviewVerdict.model_validate(data)
        except (ValueError, ValidationError) as exc:
            raise TranspilerError(f"Reviewer returned malformed JSON: {exc}") from exc

        # Se houve SyntaxError na geração, força rejeição independente do LLM.
        if syntax_error and verdict.status == "approved":
            verdict = ReviewVerdict(
                status="needs_refinement",
                issues=[
                    {
                        "severity": "critical",
                        "message": syntax_error,
                        "location": "global",
                    }
                ],
                iteration=verdict.iteration,
            )

        attempts = ctx.session.state.get(GENERATION_ATTEMPTS) or []
        verdict.iteration = len(attempts)

        approved = verdict.status == "approved"
        duration_ms = int((time.perf_counter() - t0) * 1000)
        self.meta.emit_deterministic(
            agent=self.name,
            duration_ms=duration_ms,
            status="ok",
        )

        delta: dict[str, Any] = {
            REVIEW_VERDICT: verdict.model_dump(),
            "review_verdict_json": json.dumps(verdict.model_dump()),
        }

        yield Event(
            author=self.name,
            actions=EventActions(
                state_delta=delta,
                escalate=approved,
            ),
        )
