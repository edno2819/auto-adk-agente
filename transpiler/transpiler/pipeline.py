"""Monta o grafo ADK do pipeline do transpilador.

Composição:

    SequentialAgent(TranspilerPipeline)
    ├── PreflightStage              (stages 1+2, determinístico)
    ├── ToolDiscoveryStage          (stage 3, determinístico)
    ├── FeasibilityAnalyst (LLM)    ┐
    ├── FeasibilityGate             ┘ stage 4: LLM + post-processor
    ├── FlowSynthesizer (LLM)       ┐
    ├── FlowSynthGate               ┘ stage 5: LLM + post-processor
    ├── LoopAgent(max_iterations=3)                ← stages 6↔7
    │   ├── CodeGenerator (LLM)
    │   ├── CodeGenerationCollect
    │   ├── Reviewer (LLM)
    │   └── ReviewerGate           (escalate=True on approval)
    └── WriterStage                (stage 8, atomic write)
"""
from __future__ import annotations

from google.adk.agents import LoopAgent, SequentialAgent

from transpiler.observability.meta import MetaCollector
from transpiler.stages.code_gen import CodeGenerationCollect, build_code_generator_llm
from transpiler.stages.feasibility import FeasibilityGate, build_feasibility_llm
from transpiler.stages.flow_synth import FlowSynthGate, build_flow_synth_llm
from transpiler.stages.preflight import PreflightStage
from transpiler.stages.reviewer import ReviewerGate, build_reviewer_llm
from transpiler.stages.tool_discovery import ToolDiscoveryStage
from transpiler.stages.writer import WriterStage


def build_pipeline(meta: MetaCollector) -> SequentialAgent:
    """Monta e retorna o `SequentialAgent` raiz do pipeline do transpilador."""
    refinement_loop = LoopAgent(
        name="CodeRefinementLoop",
        description="Regenerates code until Reviewer approves or max_iterations reached.",
        max_iterations=3,
        sub_agents=[
            build_code_generator_llm(meta),
            CodeGenerationCollect(meta=meta),
            build_reviewer_llm(meta),
            ReviewerGate(meta=meta),
        ],
    )

    return SequentialAgent(
        name="TranspilerPipeline",
        description="JSON spec → Google ADK Python project.",
        sub_agents=[
            PreflightStage(meta=meta),
            ToolDiscoveryStage(meta=meta),
            build_feasibility_llm(meta),
            FeasibilityGate(meta=meta),
            build_flow_synth_llm(meta),
            FlowSynthGate(meta=meta),
            refinement_loop,
            WriterStage(meta=meta),
        ],
    )


__all__ = ["build_pipeline"]
