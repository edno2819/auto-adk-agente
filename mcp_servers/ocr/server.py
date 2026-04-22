"""Servidor MCP OCR (SSE) — extração de texto via Google Cloud Vision.

Expõe um servidor MCP via Server-Sent Events que processa imagens de
pedidos médicos (JPEG, PNG, PDF renderizado como imagem) e devolve o
texto extraído. As ferramentas são consumíveis pelo agente ADK através
de `MCPToolset + SseServerParams`.

Endpoints HTTP:
    GET  /sse       → fluxo SSE do MCP (stream do servidor → cliente)
    POST /messages/ → chamadas de ferramenta (cliente → servidor)
    GET  /health    → status + modo de autenticação
    GET  /          → metadados do servidor
"""

from __future__ import annotations

import os
import base64
import binascii
import json
import logging

import uvicorn

from google.oauth2 import service_account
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
from app.vision_client import VisionConfigError, VisionOCRClient

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("mcp-ocr")

try:
    raw = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if raw:
        info = json.loads(raw)
        credentials = service_account.Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/cloud-vision"],
        )
    else:
        credentials = None 

    vision_client = VisionOCRClient(
        credentials=credentials,          
        timeout=settings.REQUEST_TIMEOUT_S,
    )
except VisionConfigError as exc:
    logger.error("Falha de configuração do Vision: %s", exc)
    raise


mcp_server: Server = Server(
    name=settings.MCP_SERVER_NAME,
    version=settings.MCP_SERVER_VERSION,
)


@mcp_server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="extract_text",
            description=(
                "Extrai texto de uma imagem usando Google Cloud Vision. "
                "Aceita a imagem como base64 (`image_base64`) OU como URI "
                "pública/GCS (`image_uri`) — exatamente uma das duas. "
                "Suporta modo 'document' (default, ideal para pedidos "
                "médicos e documentos densos) e 'text' (texto esparso). "
                "Formatos suportados: JPEG, PNG, GIF, BMP, WEBP, RAW, ICO, "
                "PDF e TIFF (limites conforme Vision API)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "image_base64": {
                    "type": "string",
                    "description": "Imagem codificada em base64 (sem prefixo data URI).",
                    },
                    "image_uri": {
                    "type": "string",
                    "description": "URL pública (https://…) ou URI GCS (gs://bucket/obj).",
                    },
                    "mode": {
                    "type": "string",
                    "enum": ["document", "text"],
                    "default": settings.DEFAULT_MODE,
                    "description": (
                    "'document' preserva estrutura e é melhor para "
                    "textos densos; 'text' é mais barato para textos "
                    "curtos ou esparsos."
                    ),
                    },
                    "language_hints": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                    "Códigos ISO de idiomas (ex.: ['pt','en']) para "
                    "melhorar a acurácia."
                    ),
                    },
                },
            },
        ),
        Tool(
            name="detect_languages",
            description=(
                "Atalho que executa `extract_text` e devolve apenas os "
                "idiomas detectados com suas confianças. Útil para "
                "pipeline condicional antes de chamar o LLM."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "image_base64": {"type": "string"},
                    "image_uri": {"type": "string"},
                },
            },
        ),
    ]


def _ok(payload: object) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))]


def _err(message: str) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps({"error": message}, ensure_ascii=False))]


def _decode_image(arguments: dict) -> tuple[bytes | None, str | None, str | None]:
    """Valida e decodifica a entrada da imagem.

    Retorna `(image_bytes, image_uri, error_message)`. Se `error_message`
    for truthy, as outras duas são `None`.
    """
    b64 = (arguments.get("image_base64") or "").strip()
    uri = (arguments.get("image_uri") or "").strip()

    if bool(b64) == bool(uri):
        return None, None, (
            "Forneça exatamente um de: 'image_base64' ou 'image_uri'."
        )

    if uri:
        if not (uri.startswith("https://") or uri.startswith("gs://")):
            return None, None, (
                "image_uri deve começar com 'https://' ou 'gs://'."
            )
        return None, uri, None

    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return None, None, "image_base64 inválido: não é base64 bem-formado."

    if len(data) > settings.MAX_IMAGE_BYTES:
        return None, None, (
            f"Imagem excede o limite de {settings.MAX_IMAGE_BYTES} bytes."
        )
    if not data:
        return None, None, "image_base64 decodificado está vazio."

    return data, None, None


@mcp_server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    arguments = arguments or {}
    logger.info(
        "call_tool name=%s keys=%s", name, sorted(arguments.keys())
    )

    if name not in {"extract_text", "detect_languages"}:
        return _err(f"Ferramenta desconhecida: {name}")

    image_bytes, image_uri, error = _decode_image(arguments)
    if error:
        return _err(error)

    mode = (arguments.get("mode") or settings.DEFAULT_MODE).strip().lower()
    language_hints = arguments.get("language_hints") or None

    try:
        result = vision_client.extract_text(
            image_bytes=image_bytes,
            image_uri=image_uri,
            mode=mode if name == "extract_text" else "document",
            language_hints=language_hints,
        )
    except ValueError as exc:
        return _err(str(exc))
    except Exception as exc:
        logger.exception("Vision API falhou")
        return _err(f"Falha na Vision API: {exc}")

    if name == "detect_languages":
        langs = result.get("languages") or []
        logger.info("detect_languages ok languages=%d", len(langs))
        return _ok({"languages": langs})

    text_len = len(result.get("text") or "")
    logger.info("extract_text ok mode=%s text_len=%d", mode, text_len)
    return _ok(result)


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
            "auth_mode": vision_client.auth_mode,
            "default_mode": settings.DEFAULT_MODE,
            "max_image_bytes": settings.MAX_IMAGE_BYTES,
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
            "tools": ["extract_text", "detect_languages"],
        }
    )


class ApiKeyMiddleware:
    """Exige header X-API-Key quando settings.API_KEY está configurada.

    Middleware ASGI puro — compatível com SSE e respostas raw (sem
    BaseHTTPMiddleware, que quebra streams e handlers ASGI diretos).

    Rotas abertas: /health e / (raiz). O MCP/SSE e /messages exigem auth.
    """

    OPEN_PATHS: frozenset[str] = frozenset({"/health", "/"})

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        if not settings.API_KEY or path in self.OPEN_PATHS:
            await self.app(scope, receive, send)
            return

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
        port=8001,
        log_level=settings.LOG_LEVEL.lower(),
    )