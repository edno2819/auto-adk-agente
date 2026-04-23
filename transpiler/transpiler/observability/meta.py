"""MetaCollector — acumula eventos estruturados por stage e dumpa
`transpiler_meta.json` ao final.

Shape de cada entrada segue o exigido pelo usuário:
{
  "agent": "CodeGenerator", "file": "agent.py",
  "provider": "anthropic", "model": "claude-sonnet-4-6",
  "tokens_in": 1840, "tokens_out": 3120,
  "retries": 0, "duration_ms": 4310, "status": "ok"
}
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal


Status = Literal["ok", "error", "skipped"]


@dataclass
class MetaEntry:
    agent: str
    file: str = ""
    provider: str = ""
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    retries: int = 0
    duration_ms: int = 0
    status: Status = "ok"
    error: str = ""


@dataclass
class MetaCollector:
    agent_name: str = ""
    entries: list[MetaEntry] = field(default_factory=list)
    generation_attempts: int = 0
    max_iterations_reached: bool = False

    # Tokens acumulados por agente (alimentado pelos callbacks ADK).
    # { agent_name: [tokens_in, tokens_out] }
    _live_tokens: dict[str, list[int]] = field(default_factory=dict)

    def record_llm_usage(self, agent: str, tokens_in: int, tokens_out: int) -> None:
        bucket = self._live_tokens.setdefault(agent, [0, 0])
        bucket[0] += int(tokens_in or 0)
        bucket[1] += int(tokens_out or 0)

    def pop_llm_totals(self, agent: str) -> tuple[int, int]:
        """Lê e zera o contador de tokens do agente (usado no after_agent_callback)."""
        bucket = self._live_tokens.pop(agent, [0, 0])
        return bucket[0], bucket[1]

    def emit(self, entry: MetaEntry) -> None:
        self.entries.append(entry)

    # --- Helpers para stages determinísticas ---

    def emit_deterministic(
        self,
        agent: str,
        duration_ms: int,
        *,
        status: Status = "ok",
        file: str = "",
        error: str = "",
    ) -> None:
        self.entries.append(
            MetaEntry(
                agent=agent,
                file=file,
                duration_ms=duration_ms,
                status=status,
                error=error,
            )
        )

    # --- Dump final ---

    def dump(self, path: Path) -> None:
        totals_tokens_in = sum(e.tokens_in for e in self.entries)
        totals_tokens_out = sum(e.tokens_out for e in self.entries)
        totals_duration_ms = sum(e.duration_ms for e in self.entries)

        payload: dict[str, Any] = {
            "agent_name": self.agent_name,
            "generation_attempts": self.generation_attempts,
            "max_iterations_reached": self.max_iterations_reached,
            "totals": {
                "tokens_in": totals_tokens_in,
                "tokens_out": totals_tokens_out,
                "duration_ms": totals_duration_ms,
            },
            "stages": [asdict(e) for e in self.entries],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
