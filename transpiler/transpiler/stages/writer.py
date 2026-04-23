"""Stage 8 — Writer.

Materializa os quatro arquivos mínimos do agente gerado:
- agente.py          (conteúdo vindo do CodeGenerator)
- requirements.txt   (lista vinda do CodeGenerator)
- .env.example       (env_vars vindo do CodeGenerator)
- readme.md          (composto daqui, usando o verbal_flow + spec)

Escrita atômica: tmpdir + shutil.move para o destino final.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

from transpiler.errors import MaxIterationsReached, TranspilerError
from transpiler.schemas.artifacts import (
    GeneratedAgentBundle,
    ReviewVerdict,
    VerbalFlow,
)
from transpiler.schemas.spec import AgentSpec
from transpiler.stages._base import DeterministicStage
from transpiler.state_keys import (
    GENERATION_ATTEMPTS,
    OUTPUT_DIR,
    REVIEW_VERDICT,
    VALIDATED_SPEC,
    VERBAL_FLOW,
)


class WriterStage(DeterministicStage):
    name: str = "Writer"
    description: str = "Writes agente.py, requirements.txt, .env.example, README.md."

    async def execute(self, ctx) -> dict[str, Any]:
        attempts = ctx.session.state.get(GENERATION_ATTEMPTS) or []
        if not attempts:
            raise TranspilerError("No generation attempts in state — CodeGenerator did not run.")

        bundle = GeneratedAgentBundle.model_validate(attempts[-1])
        spec = AgentSpec.model_validate(ctx.session.state[VALIDATED_SPEC])
        flow = VerbalFlow.model_validate(ctx.session.state.get(VERBAL_FLOW) or {"steps": []})
        review_raw = ctx.session.state.get(REVIEW_VERDICT)
        review = ReviewVerdict.model_validate(review_raw) if review_raw else None

        output_root = Path(ctx.session.state[OUTPUT_DIR])
        target_dir = output_root / spec.agent_name

        # Write atomically: stage everything in a tmpdir, then move.
        with tempfile.TemporaryDirectory(prefix="transpiler_") as tmp:
            staged = Path(tmp) / spec.agent_name
            staged.mkdir(parents=True, exist_ok=True)

            _write(staged / "agente.py", bundle.agent_code)
            _write(staged / "requirements.txt", _format_requirements(bundle.requirements))
            _write(staged / ".env.example", _format_env_example(bundle.env_vars))
            _write(staged / "README.md", _compose_readme(spec, flow, bundle, review))

            if target_dir.exists():
                shutil.rmtree(target_dir)
            target_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staged), str(target_dir))

        # Signal to CLI if the loop ran out.
        max_reached = bool(ctx.session.state.get("max_iterations_reached"))
        if max_reached:
            issues = [i.get("message", "") for i in (review_raw or {}).get("issues", [])]
            raise MaxIterationsReached(str(target_dir), issues)

        return {}


def _write(path: Path, content: str) -> None:
    if not content.endswith("\n"):
        content = content + "\n"
    path.write_text(content, encoding="utf-8")


def _format_requirements(reqs: list[str]) -> str:
    # Ensure the essentials are always present.
    baseline = ["google-adk", "python-dotenv", "google-genai"]
    merged: list[str] = []
    seen = set()
    for r in baseline + list(reqs):
        key = r.split("==")[0].split(">=")[0].strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(r.strip())
    return "\n".join(merged)


def _format_env_example(env_vars: list[str]) -> str:
    baseline = ["GOOGLE_API_KEY"]
    merged: list[str] = []
    seen = set()
    for v in baseline + list(env_vars):
        key = v.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(f"{key}=")
    return "\n".join(merged)


def _compose_readme(
    spec: AgentSpec,
    flow: VerbalFlow,
    bundle: GeneratedAgentBundle,
    review: ReviewVerdict | None,
) -> str:
    lines: list[str] = []
    lines.append(f"# {spec.agent_name}")
    lines.append("")
    if spec.description:
        lines.append(spec.description)
        lines.append("")

    lines.append("## Setup")
    lines.append("")
    lines.append("```bash")
    lines.append("cp .env.example .env  # preencha as variáveis")
    lines.append("pip install -r requirements.txt")
    lines.append("python agente.py")
    lines.append("```")
    lines.append("")

    if spec.tools:
        lines.append("## Tools")
        lines.append("")
        for tool in spec.tools:
            lines.append(f"- **{tool.name}** (`{tool.protocol}`) — {tool.description}")
        lines.append("")

    if flow.steps:
        lines.append("## Fluxo esperado")
        lines.append("")
        for i, step in enumerate(flow.steps, 1):
            lines.append(f"{i}. {step}")
        lines.append("")

    if spec.guardrails and spec.guardrails.pii_masking and spec.guardrails.pii_masking.enabled:
        lines.append("## Guardrails")
        lines.append("")
        entities = ", ".join(spec.guardrails.pii_masking.entities)
        strategy = spec.guardrails.pii_masking.strategy
        lines.append(
            f"PII masking ativo via Presidio — entidades: {entities}; estratégia: `{strategy}`."
        )
        lines.append("")

    if review and review.status != "approved":
        lines.append("> ⚠️ Geração encerrada pelo limite de iterações do transpilador.")
        lines.append("> Revise `transpiler_meta.json` para os itens pendentes.")
        lines.append("")

    if bundle.readme_extras:
        lines.append(bundle.readme_extras.strip())
        lines.append("")

    return "\n".join(lines)
