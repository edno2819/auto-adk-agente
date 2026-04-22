# MCP RAG — Servidor SSE de Busca de Exames

Servidor [Model Context Protocol](https://modelcontextprotocol.io/) com transporte **SSE (Server-Sent Events)** que expõe uma base vetorial de exames laboratoriais fictícios. Usa **FAISS** como índice vetorial e **Sentence-Transformers** (multilíngue) para gerar embeddings.

Esse servidor é um dos componentes de infraestrutura citados em [../../README.md](../../README.md) — consumido pelo agente `lab_scheduler` para resolver *nomes de exames → códigos* durante o fluxo de agendamento.

---

## Sumário

- [MCP RAG — Servidor SSE de Busca de Exames](#mcp-rag--servidor-sse-de-busca-de-exames)
  - [Sumário](#sumário)
  - [Arquitetura](#arquitetura)
  - [Base de exames](#base-de-exames)
  - [Ferramentas MCP expostas](#ferramentas-mcp-expostas)
  - [Endpoints HTTP](#endpoints-http)
  - [Execução local (Docker)](#execução-local-docker)
  - [Execução local (Python nativo)](#execução-local-python-nativo)
  - [Variáveis de ambiente](#variáveis-de-ambiente)
  - [Consumindo pelo agente ADK](#consumindo-pelo-agente-adk)
  - [Testando manualmente via curl](#testando-manualmente-via-curl)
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
│    • search_exam        (semântica via FAISS)             │
│    • get_exam_by_code   (lookup exato)                    │
│    • list_exams         (paginado + filtro)               │
│    • list_categories    (metadados)                       │
└───────────────┬───────────────────────────────────────────┘
                ▼
┌───────────────────────────────────────────────────────────┐
│ ExamVectorStore                                           │
│  ├─ JSON (≥100 exames) → lista de dicts                   │
│  ├─ SentenceTransformer(EMBEDDING_MODEL)                  │
│  └─ faiss.IndexFlatIP  (cosseno com vetores normalizados) │
└───────────────────────────────────────────────────────────┘
```

Na inicialização o servidor carrega o JSON, gera os embeddings das entradas (nome + sinônimos + categoria) e popula um índice FAISS em memória. As buscas subsequentes são O(N) em vetores — barato para 100–10k exames e suficiente para o caso de uso.

---

## Base de exames

O arquivo [app/data/exams_db.json](app/data/exams_db.json) contém **127 exames fictícios** distribuídos em 13 categorias:

| Categoria | Quantidade | Prefixo do código |
|---|---|---|
| Hematologia | 10 | `HEM` |
| Bioquímica | 30 | `BIO` |
| Hormônios | 20 | `HOR` |
| Sorologia | 21 | `SOR` |
| Urina | 6 | `URI` |
| Parasitologia | 6 | `PAR` |
| Coagulação | 5 | `COA` |
| Marcadores Tumorais | 7 | `TUM` |
| Cardiologia | 5 | `CAR` |
| Microbiologia | 4 | `MIC` |
| Endocrinologia | 4 | `END` |
| Imagem | 6 | `IMG` |
| Genética | 3 | `GEN` |

Cada exame tem o formato:

```json
{
  "code": "HEM001",
  "name": "Hemograma Completo",
  "category": "Hematologia",
  "material": "Sangue total com EDTA",
  "synonyms": ["hemograma", "contagem global", "CBC"],
  "preparo": "Jejum não obrigatório"
}
```

> **Dados 100% fictícios** — códigos, materiais e preparos foram gerados para fins de desenvolvimento/demo e não correspondem a padrões reais (TUSS, AMB, etc.).

---

## Ferramentas MCP expostas

| Ferramenta | Descrição | Parâmetros |
|---|---|---|
| `search_exam` | Busca semântica por nome ou descrição. | `query: string` (obrigatório), `top_k: int` (default 5, max 20) |
| `get_exam_by_code` | Lookup exato pelo código. | `code: string` (obrigatório, case-insensitive) |
| `list_exams` | Listagem paginada. | `category?: string`, `limit?: int` (default 20), `offset?: int` (default 0) |
| `list_categories` | Enumera categorias e contagem. | — |

**Exemplo de resposta de `search_exam`:**

```json
{
  "query": "glicemia",
  "count": 3,
  "results": [
    {
      "code": "BIO001",
      "name": "Glicemia em Jejum",
      "category": "Bioquímica",
      "material": "Soro",
      "synonyms": ["glicose", "glicemia", "açúcar no sangue"],
      "preparo": "Jejum de 8 horas",
      "score": 0.91
    }
  ]
}
```

O campo `score` é a similaridade de cosseno (quanto maior, mais próximo).

---

## Endpoints HTTP

| Método | Rota | Auth | Descrição |
|---|---|---|---|
| `GET` | `/` | não | Metadados do servidor (nome, versão, tools) |
| `GET` | `/health` | não | Status + contagem de exames + modelo de embeddings |
| `GET` | `/sse` | sim* | Stream SSE do MCP (cliente conecta aqui) |
| `POST` | `/messages/` | sim* | Chamadas de ferramentas (JSON-RPC do MCP) |

\* Autenticação apenas quando `API_KEY` está definida no `.env`.

---

## Execução local (Docker)

A maneira recomendada: via `docker compose` na raiz do repositório, onde o `mcp-rag` já está declarado como serviço ao lado da `scheduling-api`.

```bash
# Na raiz do projeto
cp mcp_servers/rag/.env.example mcp_servers/rag/.env
docker compose up --build mcp-rag

# Health check
curl -s http://localhost:8002/health | jq
```

Build standalone (somente este servidor):

```bash
cd mcp_servers/rag
docker build -t mcp-rag:local .
docker run --rm -p 8002:8002 --env-file .env mcp-rag:local
```

> O build **baixa o modelo de embeddings durante a construção da imagem** (`RUN python -c "SentenceTransformer(...)"`). A primeira build leva ~2–3 minutos e resulta numa imagem que sobe offline. Para trocar de modelo, passe `--build-arg EMBEDDING_MODEL=<nome>`.

---

## Execução local (Python nativo)

Útil para debug e iteração rápida sem rebuild de container.

```bash
cd mcp_servers/rag

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env

uvicorn server:app --host 0.0.0.0 --port 8002 --reload
```

---

## Variáveis de ambiente

Todas as variáveis têm defaults sãos em [app/config.py](app/config.py) — apenas `API_KEY` precisa ser ajustada para produção.

| Variável | Default | Descrição |
|---|---|---|
| `HOST` | `0.0.0.0` | Interface de bind |
| `PORT` | `8002` | Porta HTTP |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `MCP_SERVER_NAME` | `mcp-rag-exames` | Identificação no handshake MCP |
| `MCP_SERVER_VERSION` | `1.0.0` | Versão reportada no handshake |
| `API_KEY` | *(vazio)* | Se preenchido, exigido no header `X-API-Key` |
| `EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Modelo Sentence-Transformers (pt-BR) |
| `FAISS_INDEX_TYPE` | `flat_ip` | `flat_ip` (cosseno) ou `flat_l2` |
| `EXAMS_DATA_PATH` | `app/data/exams_db.json` | Caminho da base de exames |
| `DEFAULT_TOP_K` | `5` | Resultados padrão da busca |
| `MAX_TOP_K` | `20` | Limite superior de `top_k` |

---

## Consumindo pelo agente ADK

Exemplo de configuração via `MCPToolset + SseServerParams` (Google ADK):

```python
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset
from google.adk.tools.mcp_tool.mcp_session_manager import SseServerParams

rag_tools = MCPToolset(
    connection_params=SseServerParams(
        url="http://mcp-rag:8002/sse",
        headers={"X-API-Key": "sua-chave-aqui"},  # opcional
    ),
)
```

No JSON de especificação do transpilador:

```json
{
  "name": "rag_exames",
  "type": "mcp_sse",
  "endpoint": "http://mcp-rag:8002",
  "auth": { "type": "api_key", "header": "X-API-Key", "env": "MCP_RAG_API_KEY" }
}
```

---

## Testando manualmente via curl

Health check (sempre aberto, independente de `API_KEY`):

```bash
curl -s http://localhost:8002/health | jq
```

Chamada MCP completa requer a sessão SSE (handshake + JSON-RPC). Para validar *semanticamente* o que a busca retorna sem abrir sessão MCP, use o cliente Python de exemplo:

```bash
python -c "
from app.vector_store import ExamVectorStore
from app.config import settings
s = ExamVectorStore(settings.EXAMS_DATA_PATH, settings.EMBEDDING_MODEL)
for r in s.search('hemograma', top_k=3):
    print(r['code'], r['name'], round(r['score'], 3))
"
```

---

## Estrutura do diretório

```
mcp_servers/rag/
├── app/
│   ├── __init__.py
│   ├── config.py            ← settings Pydantic (env vars)
│   ├── server.py            ← MCP Server + SSE + Starlette app
│   ├── vector_store.py      ← FAISS + Sentence-Transformers
│   └── data/
│       └── exams_db.json    ← 127 exames fictícios
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```
