"""CLI do transpilador.

Uso:
    python -m transpiler --schema path/to/schema.json --output ./out

Exit codes:
    0  sucesso
    1  erro inesperado
    2  SchemaValidationError (Stage 2)
    3  FeasibilityRejected   (Stage 4)
    4  ToolProbeError        (Stage 3)
    5  MaxIterationsReached  (Stage 7 — arquivo ainda escrito)
  130  interrompido pelo usuário
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

from transpiler.errors import (
    FeasibilityRejected,
    MaxIterationsReached,
    SchemaValidationError,
    ToolProbeError,
    TranspilerError,
)
from transpiler.observability.meta import MetaCollector
from transpiler.pipeline import build_pipeline
from transpiler.state_keys import (
    OUTPUT_DIR,
    SCHEMA_PATH,
)


APP_NAME = "transpiler"
USER_ID = "cli"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="transpiler",
        description="JSON spec → Google ADK Python project (single-agent).",
    )
    p.add_argument(
        "--schema",
        required=True,
        type=Path,
        help="Path to the schema.json describing the agent.",
    )
    p.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output directory — the transpiler creates <output>/<agent_name>/ inside it.",
    )
    return p


async def run_pipeline(schema_path: Path, output_dir: Path) -> int:
    """Dispara o pipeline ADK e retorna o exit code."""
    load_dotenv()

    if not schema_path.is_file():
        print(f"[erro] schema não encontrado: {schema_path}", file=sys.stderr)
        return 2

    # Para o meta.json final precisamos do agent_name logo — lemos o JSON cedo
    # só para extrair o nome (a validação Pydantic propriamente acontece no Stage 1+2).
    try:
        raw = json.loads(schema_path.read_text(encoding="utf-8"))
        agent_name = raw.get("agent_name") or "agent"
    except (json.JSONDecodeError, OSError):
        agent_name = "agent"

    meta = MetaCollector(agent_name=agent_name)

    # Import tardio para não exigir google-adk quando só rodamos --help.
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types as genai_types

    session_service = InMemorySessionService()
    session_id = f"cli_{uuid.uuid4().hex[:12]}"
    initial_state = {
        SCHEMA_PATH: str(schema_path.resolve()),
        OUTPUT_DIR: str(output_dir.resolve()),
        # Mirrors JSON pré-populados para que LlmAgents interpolem sem KeyError
        # antes dos stages que os produzem rodarem.
        "validated_spec_json": "{}",
        "tool_report_json": "{}",
        "verbal_flow_json": "{}",
        "latest_generation_json": "{}",
        "review_verdict_json": "{}",
        "_code_syntax_error": "",
    }
    await session_service.create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=session_id,
        state=initial_state,
    )

    pipeline = build_pipeline(meta)
    runner = Runner(
        agent=pipeline,
        app_name=APP_NAME,
        session_service=session_service,
    )

    # ADK exige uma mensagem inicial para kickoff; o pipeline lê tudo de state.
    new_message = genai_types.Content(
        role="user",
        parts=[genai_types.Part.from_text(text="run")],
    )

    exit_code = 0
    output_root = output_dir.resolve()
    target_dir = output_root / agent_name

    try:
        async for event in runner.run_async(
            user_id=USER_ID,
            session_id=session_id,
            new_message=new_message,
        ): _ = event
    except SchemaValidationError as exc:
        print(f"[erro] {exc}", file=sys.stderr)
        exit_code = 2
    except FeasibilityRejected as exc:
        print(f"[inviável] {exc.reason}", file=sys.stderr)
        for gap in exc.gaps:
            print(f"  - {gap}", file=sys.stderr)
        exit_code = 3
    except ToolProbeError as exc:
        print(f"[erro] tool probe falhou: {exc}", file=sys.stderr)
        exit_code = 4
    except MaxIterationsReached as exc:
        print(
            f"[aviso] limite de iterações atingido. Output salvo em {exc.last_output_path}",
            file=sys.stderr,
        )
        for issue in exc.issues:
            print(f"  - {issue}", file=sys.stderr)
        exit_code = 5
    except TranspilerError as exc:
        print(f"[erro] {type(exc).__name__}: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        meta_path = target_dir / "transpiler_meta.json"
        try:
            meta.dump(meta_path)
        except OSError as exc:
            print(f"[aviso] falha ao gravar meta: {exc}", file=sys.stderr)

    if exit_code == 0:
        print(f"[ok] projeto gerado em {target_dir}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return asyncio.run(run_pipeline(args.schema, args.output))
    except KeyboardInterrupt:
        print("\n[interrompido]", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
