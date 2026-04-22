# MCP OCR — Servidor SSE de Extração de Texto (Google Cloud Vision)

Servidor [Model Context Protocol](https://modelcontextprotocol.io/) com transporte **SSE (Server-Sent Events)** que extrai texto de imagens de pedidos médicos usando a **Google Cloud Vision API**.

Esse servidor é um dos componentes de infraestrutura citados em [../../README.md](../../README.md) — consumido pelo agente `lab_scheduler` como primeira etapa do fluxo (imagem do pedido → texto → PII masking → RAG → agendamento).

---

## Sumário

- [MCP OCR — Servidor SSE de Extração de Texto (Google Cloud Vision)](#mcp-ocr--servidor-sse-de-extração-de-texto-google-cloud-vision)
  - [Sumário](#sumário)
  - [Arquitetura](#arquitetura)
  - [Ferramentas MCP expostas](#ferramentas-mcp-expostas)
    - [Modos de extração](#modos-de-extração)
    - [Exemplo de resposta de `extract_text`](#exemplo-de-resposta-de-extract_text)
  - [Endpoints HTTP](#endpoints-http)
  - [Autenticação Google Cloud Vision](#autenticação-google-cloud-vision)
    - [Opção A — API key (mais simples para dev)](#opção-a--api-key-mais-simples-para-dev)
    - [Opção B — Service account (recomendado para produção)](#opção-b--service-account-recomendado-para-produção)
  - [Execução local (Docker)](#execução-local-docker)
  - [Execução local (Python nativo)](#execução-local-python-nativo)
  - [Variáveis de ambiente](#variáveis-de-ambiente)
  - [Consumindo pelo agente ADK](#consumindo-pelo-agente-adk)
  - [Testando manualmente](#testando-manualmente)
  - [Estrutura do diretório](#estrutura-do-diretório)

---

## Arquitetura

```
┌───────────────────────────────────────────────────────────┐
│ Cliente (agente ADK — MCPToolset + SseServerParams)       │
└───────────────┬───────────────────────────────────────────┘
                │ GET /sse           (stream servidor→cliente)
                │ POST /messages/    (chamadas de ferramenta)
                ▼
┌───────────────────────────────────────────────────────────┐
│ Starlette + Uvicorn                                       │
│  ├─ ApiKeyMiddleware  (X-API-Key opcional)                │
│  ├─ /sse → SseServerTransport                             │
│  └─ /messages/ → POST handler                             │
└───────────────┬───────────────────────────────────────────┘
                ▼
┌───────────────────────────────────────────────────────────┐
│ MCP Server (mcp.server.Server)                            │
│  Tools:                                                   │
│    • extract_text        (document ou text)               │
│    • detect_languages    (atalho só de idiomas)           │
└───────────────┬───────────────────────────────────────────┘
                ▼
┌───────────────────────────────────────────────────────────┐
│ VisionOCRClient                                           │
│  ├─ google-cloud-vision SDK                               │
│  ├─ Auth: API key  ou  service account JSON               │
│  └─ Normaliza resposta (texto + páginas + idiomas)        │
└───────────────────────────────────────────────────────────┘
```

A aplicação é **stateless** — cada chamada chega com a imagem completa (base64 ou URI) e o servidor só encaminha para o Vision. Não há cache local nem persistência.

---

## Ferramentas MCP expostas

| Ferramenta | Descrição | Parâmetros |
|---|---|---|
| `extract_text` | Extrai texto da imagem. | `image_base64?: string`, `image_uri?: string` (exatamente **um** dos dois), `mode?: "document"\|"text"` (default `document`), `language_hints?: string[]` |
| `detect_languages` | Atalho que devolve apenas os idiomas detectados com confiança. | `image_base64?: string`, `image_uri?: string` |

### Modos de extração

| Modo | Vision API | Quando usar |
|---|---|---|
| `document` (default) | `document_text_detection` | Pedidos médicos, formulários, textos densos. Preserva estrutura de página/bloco/parágrafo. |
| `text` | `text_detection` | Legendas, placas, texto esparso em fotos. Mais rápido e barato. |

### Exemplo de resposta de `extract_text`

```json
{
  "mode": "document",
  "text": "CLÍNICA FICTÍCIA\nPaciente: ...\nExames solicitados:\n- Hemograma\n- Glicemia em Jejum\n",
  "char_count": 142,
  "languages": [
    { "language": "pt", "confidence": 0.98 }
  ],
  "pages": [
    { "width": 1240, "height": 1754, "confidence": 0.96, "blocks": 8, "languages": [{"language": "pt", "confidence": 0.98}] }
  ],
  "bounding_box": [
    {"x": 12, "y": 8}, {"x": 1230, "y": 8}, {"x": 1230, "y": 1746}, {"x": 12, "y": 1746}
  ]
}
```

---

## Endpoints HTTP

| Método | Rota | Auth | Descrição |
|---|---|---|---|
| `GET` | `/` | não | Metadados do servidor (nome, versão, tools) |
| `GET` | `/health` | não | Status + modo de auth do Vision + limites |
| `GET` | `/sse` | sim* | Stream SSE do MCP (cliente conecta aqui) |
| `POST` | `/messages/` | sim* | Chamadas de ferramentas (JSON-RPC do MCP) |

\* Autenticação apenas quando `API_KEY` está definida no `.env` (independente da auth do Google Cloud).

---

## Autenticação Google Cloud Vision

O servidor suporta **dois modos** de autenticação — escolha um:

### Opção A — API key (mais simples para dev)

1. No [Google Cloud Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials), gere uma API key.
2. Habilite a *Cloud Vision API* no projeto.
3. Restrinja a key ao serviço "Cloud Vision API" para limitar escopo.
4. Preencha `GOOGLE_CLOUD_API_KEY` no `.env`.

### Opção B — Service account (recomendado para produção)

1. No Console, crie uma service account com o role *Cloud Vision AI User*.
2. Baixe a chave JSON da service account.
3. Monte o arquivo no container e aponte `GOOGLE_APPLICATION_CREDENTIALS` para o caminho interno:

   ```bash
   docker run --rm -p 8001:8001 \
     -v /caminho/local/sa.json:/secrets/sa.json:ro \
     -e GOOGLE_APPLICATION_CREDENTIALS=/secrets/sa.json \
     mcp-ocr:local
   ```

> Se ambas as variáveis estiverem preenchidas, a **API key tem precedência**. Se nenhuma estiver, o servidor falha na inicialização com mensagem clara.

---

## Execução local (Docker)

A maneira recomendada: via `docker compose` na raiz do repositório, onde o `mcp-ocr` está declarado como serviço ao lado da `scheduling-api` e do `mcp-rag`.

```bash
# Na raiz do projeto
cp mcp_servers/ocr/.env.example mcp_servers/ocr/.env
# Edite mcp_servers/ocr/.env e preencha GOOGLE_CLOUD_API_KEY
#   ou aponte GOOGLE_APPLICATION_CREDENTIALS (ajustando volumes no compose).

docker compose up --build mcp-ocr

# Health check
curl -s http://localhost:8001/health | jq
```

Build standalone (somente este servidor):

```bash
cd mcp_servers/ocr
docker build -t mcp-ocr:local .
docker run --rm -p 8001:8001 --env-file .env mcp-ocr:local
```

> A imagem não baixa nenhum modelo — todo o OCR acontece remotamente no Cloud Vision. Build e cold-start são rápidos (<30s).

---

## Execução local (Python nativo)

Útil para debug e iteração rápida sem rebuild de container.

```bash
cd mcp_servers/ocr

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Preencha GOOGLE_CLOUD_API_KEY ou GOOGLE_APPLICATION_CREDENTIALS

uvicorn server:app --host 0.0.0.0 --port 8001 --reload
```

---

## Variáveis de ambiente

| Variável | Default | Descrição |
|---|---|---|
| `HOST` | `0.0.0.0` | Interface de bind |
| `PORT` | `8001` | Porta HTTP |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `MCP_SERVER_NAME` | `mcp-ocr-vision` | Identificação no handshake MCP |
| `MCP_SERVER_VERSION` | `1.0.0` | Versão reportada no handshake |
| `API_KEY` | *(vazio)* | Se preenchido, exigido no header `X-API-Key` |
| `GOOGLE_CLOUD_API_KEY` | *(vazio)* | API key do Cloud Vision (precedência sobre service account) |
| `GOOGLE_APPLICATION_CREDENTIALS` | *(vazio)* | Caminho do JSON da service account |
| `DEFAULT_MODE` | `document` | `document` (denso) ou `text` (esparso) |
| `MAX_IMAGE_BYTES` | `10485760` | Limite do payload decodificado (10 MiB) |
| `REQUEST_TIMEOUT_S` | `30` | Timeout da chamada à Vision API (segundos) |

---

## Consumindo pelo agente ADK

Exemplo de configuração via `MCPToolset + SseServerParams` (Google ADK):

```python
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset
from google.adk.tools.mcp_tool.mcp_session_manager import SseServerParams

ocr_tools = MCPToolset(
    connection_params=SseServerParams(
        url="http://mcp-ocr:8001/sse",
        headers={"X-API-Key": "sua-chave-aqui"},  # opcional
    ),
)
```

No JSON de especificação do transpilador:

```json
{
  "name": "ocr_pedido",
  "type": "mcp_sse",
  "endpoint": "http://mcp-ocr:8001",
  "auth": { "type": "api_key", "header": "X-API-Key", "env": "MCP_OCR_API_KEY" }
}
```

---

## Testando manualmente

Health check (sempre aberto, independente de `API_KEY`):

```bash
curl -s http://localhost:8001/health | jq
```

Teste de extração sem abrir sessão MCP — use o cliente Python direto:

```bash
python -c "
import base64
from app.vision_client import VisionOCRClient
from app.config import settings

c = VisionOCRClient(
    api_key=settings.GOOGLE_CLOUD_API_KEY or None,
    credentials_path=settings.GOOGLE_APPLICATION_CREDENTIALS,
)
with open('pedido_medico.jpg', 'rb') as f:
    r = c.extract_text(image_bytes=f.read(), mode='document', language_hints=['pt'])
print(r['text'][:400])
print('Idiomas:', r['languages'])
"
```

Para exercitar via MCP de fato, use o cliente oficial (`mcp` CLI ou o agente ADK). Requisições curl diretas em `/messages/` exigem o handshake completo SSE — não são convenientes para validação manual.

---

## Estrutura do diretório

```
mcp_servers/ocr/
├── app/
│   ├── __init__.py
│   ├── config.py            ← settings Pydantic (env vars)
│   ├── server.py            ← MCP Server + SSE + Starlette app
│   └── vision_client.py     ← wrapper Google Cloud Vision
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```
