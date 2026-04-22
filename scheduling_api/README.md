# Scheduling API

> Serviço FastAPI de agendamento de exames laboratoriais — consumido pelo agente `lab_scheduler` gerado pelo Transpilador ADK.

---

## Sumário

- [Visão Geral](#visão-geral)
- [Arquitetura do Projeto](#arquitetura-do-projeto)
- [Boas Práticas Aplicadas](#boas-práticas-aplicadas)
- [Segurança](#segurança)
- [Endpoints](#endpoints)
- [Configuração (Variáveis de Ambiente)](#configuração-variáveis-de-ambiente)
- [Executando Localmente](#executando-localmente)
- [Executando com Docker](#executando-com-docker)
- [Testes](#testes)
- [Estrutura de Diretórios](#estrutura-de-diretórios)

---

## Visão Geral

Este serviço expõe uma API REST para criar e consultar agendamentos de exames laboratoriais. Ele segue exatamente o contrato consumido pelo agente `lab_scheduler`, conforme a especificação do transpilador ADK:

- Recebe uma lista de exames com seus respectivos códigos (recuperados via RAG).
- Persiste o agendamento e retorna um `appointment_id` público no padrão `APT-YYYY-NNNN`.
- Permite consultar agendamentos individualmente ou paginados.

A documentação interativa fica disponível em [http://localhost:8000/docs](http://localhost:8000/docs) (Swagger UI) e [/redoc](http://localhost:8000/redoc).

---

## Arquitetura do Projeto

Separação clara de responsabilidades em camadas, cada uma com um único motivo para mudar:

```
┌─────────────────────────────────────────────────────────────┐
│  HTTP Layer      — routers/      (validação de request/IO) │
│  Business Layer  — services/     (regras de agendamento)   │
│  Data Layer      — models/ + db/ (SQLAlchemy + sessões)    │
│  Cross-Cutting   — core/         (security, logging, mw)   │
│  Schemas         — schemas/      (Pydantic DTOs)           │
│  Config          — config.py     (pydantic-settings)       │
└─────────────────────────────────────────────────────────────┘
```

- **Routers** não conhecem SQL — apenas chamam `services.*`.
- **Services** não conhecem HTTP — retornam objetos Pydantic.
- **Models** (ORM) nunca vazam para fora da camada de persistência.

---

## Boas Práticas Aplicadas

| Área | Prática |
|---|---|
| **Design** | Factory `create_app()` + `lifespan` para setup/teardown de DB e logging |
| **Config** | `pydantic-settings` com validação de tipo e defaults, carregado via `.env` |
| **Validação** | Schemas Pydantic v2 com `model_validator` para invariantes (ex: `exams` e `exam_codes` têm o mesmo tamanho) |
| **Erros** | Handlers centralizados — `422` para validação, `401` para auth, `500` genérico sem vazar stack trace |
| **Observabilidade** | Middleware que adiciona `X-Request-ID` e `X-Response-Time-Ms` em cada resposta e loga o acesso |
| **Persistência** | SQLAlchemy 2.0 (`Mapped`/`mapped_column`) com sessão isolada por request via `Depends(get_db)` |
| **Testes** | `TestClient` + `monkeypatch` + DB SQLite em `tmp_path` — cada teste é isolado |
| **Docker** | Imagem `python:3.11-slim`, usuário não-root (UID 1001), healthcheck integrado |
| **API Docs** | Swagger com botão "Authorize" funcional (esquema `APIKeyHeader` exportado automaticamente) |

---

## Segurança

### Autenticação

Todas as rotas de `/appointments` exigem o header `X-API-Key`. A chave é comparada em tempo constante (`secrets.compare_digest`) contra `SCHEDULE_API_KEY` definido no `.env`, evitando ataques de timing.

```http
POST /appointments HTTP/1.1
Host: localhost:8000
Content-Type: application/json
X-API-Key: <sua-chave>
```

- A chave deve ter **pelo menos 16 caracteres** (validado em startup).
- Gere com: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- `/health` **não** exige autenticação (probes de orquestradores).

### Outras Camadas

- **CORS** restrito a origens declaradas em `CORS_ORIGINS`; métodos limitados a `GET`/`POST`.
- **Erros genéricos em produção** — stack traces não são expostos (ver `core/exceptions.py`).
- **Validação estrita** na borda — Pydantic rejeita payloads malformados com `422` antes de qualquer lógica.
- **Docker não-root** — o container executa como `appuser` (UID 1001).
- **PII** — esta API *nunca* recebe dados pessoais. O agente aplica `Presidio` antes de chamar esta API; qualquer PII que chegar aqui é um bug a montante.

---

## Endpoints

Contrato completo e exemplos no Swagger (`/docs`). Resumo:

| Método | Rota | Auth | Descrição |
|---|---|---|---|
| `GET` | `/health` | não | Health check (liveness/readiness). |
| `POST` | `/appointments` | sim | Cria um agendamento. |
| `GET` | `/appointments/{id}` | sim | Consulta um agendamento pelo seu `appointment_id`. |
| `GET` | `/appointments?page=&page_size=` | sim | Lista agendamentos paginados. |

### `POST /appointments`

**Request**

```json
{
    "exams": ["Hemograma Completo", "Glicemia em Jejum"],
    "exam_codes": ["HEM001", "GLI002"]
}
```

**Response — 201 Created**

```json
{
    "appointment_id": "APT-2026-0001",
    "status": "confirmed",
    "scheduled_exams": [
        { "name": "Hemograma Completo", "code": "HEM001" },
        { "name": "Glicemia em Jejum",  "code": "GLI002" }
    ],
    "created_at": "2026-04-19T14:32:01.123456+00:00"
}
```

**Regras de validação**

- `exams` e `exam_codes` são obrigatórios, 1..50 itens, mesma cardinalidade.
- Nomes e códigos não podem ser strings vazias.

**Códigos de erro**

| Código | Quando |
|---|---|
| `401` | `X-API-Key` ausente ou inválido |
| `404` | `appointment_id` não existe |
| `422` | Payload malformado ou listas com tamanhos diferentes |
| `500` | Erro inesperado (logado; detalhes não expostos) |

---

## Configuração (Variáveis de Ambiente)

Copie `.env.example` para `.env` e preencha:

```bash
cp .env.example .env
# Gere uma chave forte:
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

| Variável | Default | Descrição |
|---|---|---|
| `SCHEDULE_API_KEY` | — (obrigatório) | Chave aceita no header `X-API-Key`. Min. 16 chars. |
| `ENVIRONMENT` | `development` | `development` / `staging` / `production` |
| `LOG_LEVEL` | `INFO` | Nível de log |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | Bind do uvicorn |
| `DATABASE_URL` | `sqlite:///./data/scheduling.db` | URL do banco (SQLite default; Postgres suportado) |
| `CORS_ORIGINS` | `http://localhost` | Lista separada por vírgula |

---

## Executando Localmente

Pré-requisitos: **Python 3.11**.

```bash
cd scheduling_api

# Setup
make setup-dev          # cria .venv e instala deps de dev

# Configurar .env
cp .env.example .env
# edite SCHEDULE_API_KEY

# Rodar com reload
make run

# → http://localhost:8000/docs
```

### Smoke test manual

```bash
# Health
curl -s http://localhost:8000/health | jq

# Criar agendamento
curl -s -X POST http://localhost:8000/appointments \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $SCHEDULE_API_KEY" \
  -d '{"exams":["Hemograma"], "exam_codes":["HEM001"]}' | jq

# Listar
curl -s -H "X-API-Key: $SCHEDULE_API_KEY" http://localhost:8000/appointments | jq
```

---

## Executando com Docker

### Standalone

```bash
cd scheduling_api
cp .env.example .env         # ajuste SCHEDULE_API_KEY
make docker-build
make docker-run
```

### Via Docker Compose (a partir da raiz do repo)

```bash
# Na raiz do repositório
cp scheduling_api/.env.example scheduling_api/.env
docker compose up --build api
```

O serviço sobe em `http://localhost:8000` com volume persistente `scheduling_data` montado em `/app/data`.

---

## Testes

```bash
cd scheduling_api
make test               # roda toda a suíte
make test-cov           # com cobertura
```

Cobertura esperada:

| Arquivo | Cobre |
|---|---|
| `test_health.py` | Endpoint público; headers de observabilidade |
| `test_security.py` | Bloqueio sem API key, com chave errada, em rotas diferentes |
| `test_appointments.py` | Criação, validação, consulta, 404, paginação, unicidade de IDs |

Cada teste roda contra um banco SQLite descartável em `tmp_path` e faz reset do engine e do cache de settings, garantindo isolamento.

---

## Estrutura de Diretórios

```
scheduling_api/
├── app/
│   ├── main.py                  ← FastAPI factory + lifespan
│   ├── config.py                ← Settings (pydantic-settings)
│   ├── core/
│   │   ├── security.py          ← X-API-Key auth (constant-time compare)
│   │   ├── middleware.py        ← X-Request-ID + timing
│   │   ├── logging.py           ← logger setup
│   │   └── exceptions.py        ← error handlers globais
│   ├── db/
│   │   └── session.py           ← engine + get_db + init_db
│   ├── models/
│   │   └── appointment.py       ← ORM (SQLAlchemy 2.0 Mapped)
│   ├── schemas/
│   │   └── appointment.py       ← Pydantic DTOs + validators
│   ├── services/
│   │   └── appointments.py      ← regras de negócio (CRUD)
│   └── routers/
│       ├── health.py
│       └── appointments.py
├── tests/
│   ├── conftest.py              ← TestClient + env isolado por teste
│   ├── test_health.py
│   ├── test_security.py
│   └── test_appointments.py
├── Dockerfile
├── Makefile
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── .env.example
├── .dockerignore
├── .gitignore
└── README.md
```
