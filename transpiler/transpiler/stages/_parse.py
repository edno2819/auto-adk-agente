"""Helper para parsear JSON emitido por LLMs.

LLMs frequentemente embrulham JSON em fences markdown (```json … ```)
mesmo quando o prompt proíbe. Este helper remove fences comuns antes de
tentar `json.loads`.
"""
from __future__ import annotations

import json
import re
from typing import Any


_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*\n?(?P<body>.*?)\n?\s*```\s*$",
    re.DOTALL | re.IGNORECASE,
)


def parse_strict_json(raw: str) -> Any:
    """Tenta parsear uma string que esperamos ser JSON.

    Remove fences markdown e texto antes/depois do bloco JSON quando possível.
    Levanta `ValueError` com mensagem objetiva em caso de falha.
    """
    if not raw or not raw.strip():
        raise ValueError("empty LLM response")

    text = raw.strip()

    match = _FENCE_RE.match(text)
    if match:
        text = match.group("body").strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback: localiza o maior bloco {…} ou […] válido.
        snippet = _extract_json_block(text)
        if snippet is not None:
            return json.loads(snippet)
        raise ValueError(
            f"LLM response is not valid JSON. First 200 chars: {text[:200]!r}"
        )


def _extract_json_block(text: str) -> str | None:
    """Retorna o primeiro bloco JSON bem-formado (object ou array) em `text`."""
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        if start == -1:
            continue
        depth = 0
        for i in range(start, len(text)):
            ch = text[i]
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    candidate = text[start : i + 1]
                    try:
                        json.loads(candidate)
                        return candidate
                    except json.JSONDecodeError:
                        break
    return None
