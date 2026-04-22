"""Servidor MCP RAG (SSE) — busca semântica de códigos de exames.

Expõe um servidor MCP via Server-Sent Events integrando FAISS como
backend vetorial. As ferramentas são consumíveis pelo agente ADK
através de `MCPToolset + SseServerParams`.

Endpoints HTTP:
    GET  /sse       → fluxo SSE do MCP (stream do servidor → cliente)
    POST /messages/ → chamadas de ferramenta (cliente → servidor)
    GET  /health    → status + métricas da base
    GET  /          → metadados do servidor
"""

from __future__ import annotations

import json
import logging

import uvicorn

from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import TextContent, Tool
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Receive, Scope, Send


from app.config import settings
from app.vector_store import ExamVectorStore

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("mcp-rag")


store = ExamVectorStore(
    data_path=settings.EXAMS_DATA_PATH,
    model_name=settings.EMBEDDING_MODEL,
    index_type=settings.FAISS_INDEX_TYPE,
)


mcp_server: Server = Server(
    name=settings.MCP_SERVER_NAME,
    version=settings.MCP_SERVER_VERSION,
)


@mcp_server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="search_exam",
            description=(
                "Busca semântica de exames laboratoriais por nome ou descrição. "
                "Ideal quando o nome do exame vem com variações ortográficas ou "
                "abreviações (ex.: 'hemograma', 'glicemia'). Retorna os top_k "
                "exames mais similares com código, nome, categoria e score."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Nome ou descrição do exame a ser buscado.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": f"Número de resultados (1..{settings.MAX_TOP_K}).",
                        "default": settings.DEFAULT_TOP_K,
                        "minimum": 1,
                        "maximum": settings.MAX_TOP_K,
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_exam_by_code",
            description=(
                "Busca exata de exame pelo código (ex.: 'HEM001'). "
                "Útil após a busca semântica para confirmar o match."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Código do exame (case-insensitive).",
                    }
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="list_exams",
            description=(
                "Lista exames da base com paginação opcional e filtro por "
                "categoria (ex.: 'Hematologia', 'Bioquímica')."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "Filtro por categoria."},
                    "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 100},
                    "offset": {"type": "integer", "default": 0, "minimum": 0},
                },
            },
        ),
        Tool(
            name="list_categories",
            description="Lista as categorias de exames disponíveis e a contagem por categoria.",
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


def _ok(payload: object) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))]


def _err(message: str) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps({"error": message}, ensure_ascii=False))]


@mcp_server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    arguments = arguments or {}
    logger.info("call_tool name=%s keys=%s", name, sorted(arguments.keys()))

    if name == "search_exam":
        query = arguments.get("query", "").strip()
        top_k = int(arguments.get("top_k", settings.DEFAULT_TOP_K))
        if not query:
            return _err("Campo 'query' é obrigatório e não pode ser vazio.")
        results = store.search(query=query, top_k=top_k)
        logger.info("search_exam ok top_k=%d hits=%d", top_k, len(results))
        return _ok({"query": query, "count": len(results), "results": results})

    if name == "get_exam_by_code":
        code = arguments.get("code", "").strip()
        if not code:
            return _err("Campo 'code' é obrigatório.")
        exam = store.get_by_code(code)
        if exam is None:
            logger.info("get_exam_by_code miss code=%s", code)
            return _err(f"Exame com código '{code}' não encontrado.")
        logger.info("get_exam_by_code ok code=%s", code)
        return _ok(exam)

    if name == "list_exams":
        result = store.list_exams(
            category=arguments.get("category"),
            limit=int(arguments.get("limit", 20)),
            offset=int(arguments.get("offset", 0)),
        )
        logger.info(
            "list_exams ok category=%s returned=%d",
            arguments.get("category") or "-",
            len(result.get("items", [])) if isinstance(result, dict) else 0,
        )
        return _ok(result)

    if name == "list_categories":
        return _ok({"categories": store.categories()})

    return _err(f"Ferramenta desconhecida: {name}")


sse_transport = SseServerTransport("/messages/")


async def handle_sse(request: Request) -> Response:
    client = f"{request.client.host}:{request.client.port}" if request.client else "?"
    logger.info("SSE connect client=%s", client)
    try:
        async with sse_transport.connect_sse(
            request.scope, request.receive, request._send
        ) as (read_stream, write_stream):
            await mcp_server.run(
                read_stream,
                write_stream,
                mcp_server.create_initialization_options(),
            )
    finally:
        logger.info("SSE disconnect client=%s", client)
    return Response()


async def health(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "server": settings.MCP_SERVER_NAME,
            "version": settings.MCP_SERVER_VERSION,
            "exams_count": store.count(),
            "embedding_model": settings.EMBEDDING_MODEL,
            "index_type": settings.FAISS_INDEX_TYPE,
        }
    )


async def root(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "server": settings.MCP_SERVER_NAME,
            "version": settings.MCP_SERVER_VERSION,
            "transport": "sse",
            "endpoints": {
                "sse": "/sse",
                "messages": "/messages/",
                "health": "/health",
            },
            "tools": [
                "search_exam",
                "get_exam_by_code",
                "list_exams",
                "list_categories",
            ],
        }
    )


class ApiKeyMiddleware:
    """Exige header X-API-Key quando settings.API_KEY está configurada.

    Rotas abertas: /health e / (raiz). O MCP/SSE e /messages exigem auth.
    """

    OPEN_PATHS: frozenset[str] = frozenset({"/health", "/"})

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "")
            if settings.API_KEY and path not in self.OPEN_PATHS:
                headers = dict(scope.get("headers", []))
                provided = headers.get(b"x-api-key", b"").decode()
                if provided != settings.API_KEY:
                    logger.warning("Acesso negado em %s — API key inválida ou ausente.", path)
                    response = JSONResponse({"error": "unauthorized"}, status_code=401)
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


app = Starlette(
    debug=False,
    routes=[
        Route("/", endpoint=root),
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ],
    middleware=[Middleware(ApiKeyMiddleware)],
)

if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8002,
        log_level=settings.LOG_LEVEL.lower(),
    )