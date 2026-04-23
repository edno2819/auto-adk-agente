"""Stage 3 — Tool discovery.

Para cada tool no schema:
- `mcp_sse`: conecta via SSE e chama `session.list_tools()` para mapear as
  capacidades expostas pelo servidor MCP.
- `rest`: baixa o OpenAPI schema (se URL declarada) OU usa a lista manual
  de `endpoints` do schema.

Fail-fast: qualquer tool inalcançável → `ToolProbeError`. Isso evita que
o FeasibilityAnalyst alucine sobre uma tool que não existe.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

TOOL_REPORT_JSON = "tool_report_json"

import httpx
from mcp import ClientSession
from mcp.client.sse import sse_client

from transpiler.errors import ToolProbeError
from transpiler.schemas.artifacts import (
    ToolCapability,
    ToolDiscoveryReport,
    ToolProbeEntry,
)
from transpiler.schemas.spec import AgentSpec
from transpiler.stages._base import DeterministicStage
from transpiler.state_keys import TOOL_REPORT, VALIDATED_SPEC


class ToolDiscoveryStage(DeterministicStage):
    name: str = "ToolDiscovery"
    description: str = "Probes MCP SSE servers and REST endpoints declared in the spec."

    async def execute(self, ctx) -> dict[str, Any]:
        spec_dict = ctx.session.state.get(VALIDATED_SPEC)
        if spec_dict is None:
            raise ToolProbeError("validated_spec missing — PreflightStage must run first.")
        spec = AgentSpec.model_validate(spec_dict)

        entries: list[ToolProbeEntry] = []
        for tool in spec.tools:
            if tool.protocol == "mcp_sse":
                entries.append(await _probe_mcp_sse(tool))
            elif tool.protocol == "rest":
                entries.append(await _probe_rest(tool))

        report = ToolDiscoveryReport(entries=entries)
        dumped = report.model_dump()
        return {
            TOOL_REPORT: dumped,
            TOOL_REPORT_JSON: json.dumps(dumped, ensure_ascii=False, indent=2),
        }


async def _probe_mcp_sse(tool) -> ToolProbeEntry:
    url = f"{tool.url.rstrip('/')}{tool.connection.sse_endpoint}"
    timeout = tool.connection.timeout_seconds
    try:
        caps = await asyncio.wait_for(_list_mcp_tools(url), timeout=timeout)
    except asyncio.TimeoutError as exc:
        raise ToolProbeError(
            f"mcp_sse tool '{tool.name}' at {url} timed out after {timeout}s"
        ) from exc
    except Exception as exc:
        raise ToolProbeError(
            f"mcp_sse tool '{tool.name}' at {url} unreachable: {exc}"
        ) from exc

    return ToolProbeEntry(
        tool_name=tool.name,
        protocol="mcp_sse",
        url=tool.url,
        status="ok",
        auth_type=tool.auth.type,
        capabilities=caps,
    )


async def _list_mcp_tools(url: str) -> list[ToolCapability]:
    async with sse_client(url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            result: list[ToolCapability] = []
            for t in listed.tools:
                params: dict[str, str] = {}
                schema = getattr(t, "inputSchema", None) or {}
                for prop_name, prop in (schema.get("properties") or {}).items():
                    params[prop_name] = prop.get("type", "any")
                result.append(
                    ToolCapability(
                        name=t.name,
                        description=getattr(t, "description", "") or "",
                        parameters=params,
                    )
                )
            return result


async def _probe_rest(tool) -> ToolProbeEntry:
    caps: list[ToolCapability] = []

    # Endpoints declarados manualmente sempre entram no report.
    for ep in tool.endpoints:
        caps.append(
            ToolCapability(
                name=ep.name,
                description=f"{ep.method} {ep.path} — {ep.description}",
                parameters=ep.body or {},
            )
        )

    # Se houver openapi_schema, valida que está acessível e descobre endpoints extras.
    if tool.openapi_schema:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(tool.openapi_schema)
                resp.raise_for_status()
                spec = resp.json()
        except Exception as exc:
            raise ToolProbeError(
                f"rest tool '{tool.name}' openapi_schema at "
                f"{tool.openapi_schema} unreachable: {exc}"
            ) from exc

        # Adiciona paths do OpenAPI que não estão na lista manual.
        declared = {c.name for c in caps}
        for path, methods in (spec.get("paths") or {}).items():
            for method, meta in (methods or {}).items():
                if method.upper() not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                    continue
                op_id = meta.get("operationId") or f"{method}_{path}".strip("/")
                if op_id in declared:
                    continue
                caps.append(
                    ToolCapability(
                        name=op_id,
                        description=f"{method.upper()} {path} — {meta.get('summary', '')}",
                        parameters={},
                    )
                )
    elif not tool.endpoints:
        raise ToolProbeError(
            f"rest tool '{tool.name}' has neither openapi_schema nor endpoints[]"
        )

    return ToolProbeEntry(
        tool_name=tool.name,
        protocol="rest",
        url=tool.url,
        status="ok",
        auth_type=tool.auth.type,
        capabilities=caps,
    )
