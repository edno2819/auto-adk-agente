"""Stage 1+2 — Ingestão e validação do schema.json.

Lê o arquivo em `session.state["schema_path"]`, valida com Pydantic
(`AgentSpec`) e publica `validated_spec` (dict) em `session.state`.

Falha de validação → `SchemaValidationError` com mensagem legível para CLI.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from transpiler.errors import SchemaValidationError
from transpiler.schemas.spec import AgentSpec
from transpiler.stages._base import DeterministicStage
from transpiler.state_keys import SCHEMA_PATH, VALIDATED_SPEC


VALIDATED_SPEC_JSON = "validated_spec_json"


class PreflightStage(DeterministicStage):
    name: str = "Preflight"
    description: str = "Reads schema.json and validates it against the Pydantic contract."

    async def execute(self, ctx) -> dict[str, Any]:
        schema_path = ctx.session.state.get(SCHEMA_PATH)
        if not schema_path:
            raise SchemaValidationError("schema_path missing from session state.")

        path = Path(schema_path)
        if not path.is_file():
            raise SchemaValidationError(f"schema file not found: {path}")

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(
                f"{path}: invalid JSON — {exc.msg} (line {exc.lineno}, col {exc.colno})"
            ) from exc

        try:
            spec = AgentSpec.model_validate(raw)
        except ValidationError as exc:
            raise SchemaValidationError(_format_pydantic_error(path, exc)) from exc

        dumped = spec.model_dump(by_alias=True)
        return {
            VALIDATED_SPEC: dumped,
            VALIDATED_SPEC_JSON: json.dumps(dumped, ensure_ascii=False, indent=2),
        }


def _format_pydantic_error(path: Path, exc: ValidationError) -> str:
    lines = [f"{path}: schema validation failed ({exc.error_count()} error(s)):"]
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "<root>"
        lines.append(f"  - {loc}: {err['msg']}")
    return "\n".join(lines)
