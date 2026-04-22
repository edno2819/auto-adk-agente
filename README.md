# Transpilador ADK — Desafio Técnico Sênior de IA

> Transpilador que converte uma especificação JSON em código Python executável usando o **Google ADK**.

---

## Sumário

- [Transpilador ADK — Desafio Técnico Sênior de IA](#transpilador-adk--desafio-técnico-sênior-de-ia)
  - [Sumário](#sumário)
  - [Visão Geral](#visão-geral)
  - [Arquitetura do Sistema](#arquitetura-do-sistema)
    - [Separação de Responsabilidades](#separação-de-responsabilidades)
  - [Componentes](#componentes)
    - [1. Transpilador](#1-transpilador)
    - [2. Código Gerado](#2-código-gerado)
  - [Pipeline Multi-Agente](#pipeline-multi-agente)
    - [Princípio de design](#princípio-de-design)
    - [Fase 1 — Validação e Descoberta](#fase-1--validação-e-descoberta)
    - [Fase 2 — Design](#fase-2--design)
    - [Fase 3 — Geração Iterativa](#fase-3--geração-iterativa)
    - [Fluxo de artefatos (session state do ADK)](#fluxo-de-artefatos-session-state-do-adk)
    - [Observabilidade](#observabilidade)
  - [Fluxo do Agente (Caso de Uso)](#fluxo-do-agente-caso-de-uso)
  - [Estrutura do Repositório](#estrutura-do-repositório)
  - [Pré-requisitos](#pré-requisitos)
  - [Iniciando o Ambiente](#iniciando-o-ambiente)
    - [1. Configure as variáveis de ambiente](#1-configure-as-variáveis-de-ambiente)
    - [2. Suba todos os serviços com Docker Compose](#2-suba-todos-os-serviços-com-docker-compose)
    - [3. Verifique os serviços](#3-verifique-os-serviços)
  - [Rodando o Transpilador](#rodando-o-transpilador)
  - [Especificação JSON do Agente](#especificação-json-do-agente)
    - [Estrutura Raiz](#estrutura-raiz)
    - [Tipos de Flow](#tipos-de-flow)
    - [Exemplo Completo](#exemplo-completo)
  - [Suporte Multi-Provider LLM](#suporte-multi-provider-llm)
    - [Interface](#interface)
    - [Providers suportados](#providers-suportados)
    - [Configuração por agente](#configuração-por-agente)
    - [Variáveis de ambiente](#variáveis-de-ambiente)
    - [Por que multi-provider?](#por-que-multi-provider)
  - [Camada de Segurança (PII)](#camada-de-segurança-pii)
    - [Entidades detectadas por padrão](#entidades-detectadas-por-padrão)
    - [Estratégias de anonimização](#estratégias-de-anonimização)
    - [Configuração no JSON](#configuração-no-json)
  - [API FastAPI de Agendamento](#api-fastapi-de-agendamento)
    - [Endpoints principais](#endpoints-principais)
    - [Contrato do POST `/appointments`](#contrato-do-post-appointments)
  - [Servidores MCP (SSE)](#servidores-mcp-sse)
    - [MCP OCR (`mcp-ocr:8001`)](#mcp-ocr-mcp-ocr8001)
    - [MCP RAG (`mcp-rag:8002`)](#mcp-rag-mcp-rag8002)
  - [Testes](#testes)
    - [Comandos — Transpilador](#comandos--transpilador)
    - [Cobertura esperada](#cobertura-esperada)
  - [Transparência e Uso de IA](#transparência-e-uso-de-ia)
    - [Abordagem de Desenvolvimento](#abordagem-de-desenvolvimento)
    - [Principais Referências](#principais-referências)
    - [Estratégia de Orquestração](#estratégia-de-orquestração)
  - [Plano de Execução](#plano-de-execução)
    - [Etapa 0 — Preparação da base (pré-requisito)](#etapa-0--preparação-da-base-pré-requisito)
    - [Etapa 1 — Multi-provider LLMClient](#etapa-1--multi-provider-llmclient)
    - [Etapa 2 — ToolProber (1.3)](#etapa-2--toolprober-13)
    - [Etapa 3 — Agentes determinísticos como `BaseAgent` do ADK (1.1, 1.2, 1.5)](#etapa-3--agentes-determinísticos-como-baseagent-do-adk-11-12-15)
    - [Etapa 4 — AdequacyAdvisor (1.4)](#etapa-4--adequacyadvisor-14)
    - [Etapa 5 — UseCaseArchitect (2.1)](#etapa-5--usecasearchitect-21)
    - [Etapa 6 — TestGenerator (3.1)](#etapa-6--testgenerator-31)
    - [Etapa 7 — CodeGenerator + SelfRepairLoop (3.2 + 3.3)](#etapa-7--codegenerator--selfrepairloop-32--33)
    - [Etapa 8 — Reviewer (3.4)](#etapa-8--reviewer-34)
    - [Etapa 9 — Orquestrador (`SequentialAgent` raiz)](#etapa-9--orquestrador-sequentialagent-raiz)
    - [Etapa 10 — MCP Servers + Imagem de teste](#etapa-10--mcp-servers--imagem-de-teste)
    - [Etapa 11 — Evidências e entrega final](#etapa-11--evidências-e-entrega-final)
    - [Resumo de dependências entre etapas](#resumo-de-dependências-entre-etapas)
  - [Glossário](#glossário)

---

## Visão Geral

O **Transpilador ADK** recebe um JSON descrevendo as propriedades de um agente (modelo, ferramentas, fluxo de orquestração, guardrails) e gera automaticamente um projeto Python válido e executável que instancia agentes usando exclusivamente o [Google ADK](https://google.github.io/adk-docs/).

---

## Arquitetura do Sistema

O transpilador é orquestrado como um **pipeline multi-agente** usando `SequentialAgent` e `LoopAgent` do próprio Google ADK — meta-uso intencional do framework. Determinismo onde possível (validação estrutural, probe de conectividade), LLM onde necessário (design, geração, revisão).

```
┌────────────────────────────────────────────────────────────────────────┐
│                 TRANSPILADOR (SequentialAgent — ADK)                   │
│                                                                        │
│  spec.json                                                             │
│     │                                                                  │
│     ▼                                                                  │
│  FASE 1 — Validação e Descoberta                                       │
│   ├─ SchemaValidator (det.)    ─► Pydantic                             │
│   ├─ Resolver (det.)           ─► defaults + flow inferido             │
│   ├─ ToolProber (det.) *BLOQ.* ─► MCP list_tools / OpenAPI             │
│   ├─ AdequacyAdvisor (LLM)     ─► warnings advisory                    │
│   └─ SemanticValidator (det.)  ─► coerência                            │
│                    ⇓  ValidatedPlan                                    │
│  FASE 2 — Design                                                       │
│   └─ UseCaseArchitect (LLM)    ─► AgentDesignDoc (casos de uso + I/O)  │
│                    ⇓  AgentDesignDoc                                   │
│  FASE 3 — Geração Iterativa                                            │
│   ├─ TestGenerator (LLM)       ─► tests/ (TDD primeiro)                │
│   ├─ CodeGenPerFile (SeqAgent) ─► por arquivo:                         │
│   │     └─ LoopAgent SelfRepair (max 2)                                │
│   │          └─ CodeGenerator (LLM) + ast.parse gate                   │
│   └─ Reviewer (LLM)            ─► checklist PII / ADK / credenciais    │
│                    ⇓  TranspileResult                                  │
│                                    │                                   │
│                                    ▼                                   │
│                         output/<agent_name>/                           │
└────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     AGENTE GERADO (lab_scheduler)                   │
│                                                                     │
│  [Imagem do Pedido]                                                 │
│       │                                                             │
│       ▼                                                             │
│  ┌──────────┐   ┌───────────────┐   ┌──────────┐   ┌───────────┐  │
│  │ MCP-OCR  │──►│  PII Masking  │──►│ MCP-RAG  │──►│ FastAPI   │  │
│  │ (SSE)    │   │  (Presidio)   │   │ (SSE)    │   │ Schedule  │  │
│  │ :8001    │   │               │   │ :8002    │   │ :8000     │  │
│  └──────────┘   └───────────────┘   └──────────┘   └───────────┘  │
│                                                          │          │
│                                                          ▼          │
│                                               [Saída CLI — tabela] │
└─────────────────────────────────────────────────────────────────────┘
```

### Separação de Responsabilidades

| Camada | Responsabilidade |
|---|---|
| **Transpilador** | Converte JSON → código Python ADK. Valida, infere defaults, formata. |
| **Runtime (Agente)** | Orquestra o fluxo sequencial usando Google ADK. |
| **MCP OCR** | Servidor SSE que extrai texto de imagens de pedidos médicos. |
| **MCP RAG** | Servidor SSE que busca códigos de exames numa base vetorial (≥100 exames). |
| **FastAPI** | API REST de agendamento fictícia, documentada no Swagger `/docs`. |
| **Guardrails (PII)** | Detecta e mascara dados sensíveis *antes* de qualquer chamada ao LLM. |

---

## Componentes

### 1. Transpilador

O transpilador é um **pipeline multi-agente orquestrado com `SequentialAgent` do Google ADK** (ver seção [Pipeline Multi-Agente](#pipeline-multi-agente)). Cada agente produz um artefato estruturado (Pydantic) que alimenta o próximo via `session.state` do ADK:

```
spec.json → ValidatedPlan → AgentDesignDoc → TranspileResult
```

Orquestração de alto nível:

```python
TranspilerOrchestrator = SequentialAgent(
    name="transpiler",
    sub_agents=[
        # Fase 1 — Validação e Descoberta
        SchemaValidator(),      # Pydantic (determinístico)
        Resolver(),             # defaults + flow inference (determinístico)
        ToolProber(),           # MCP list_tools + OpenAPI probe (bloqueante)
        AdequacyAdvisor(),      # LlmAgent — gaps advisory
        SemanticValidator(),    # coerência (determinístico)

        # Fase 2 — Design
        UseCaseArchitect(),     # LlmAgent — casos de uso + contratos I/O

        # Fase 3 — Geração Iterativa
        TestGenerator(),        # LlmAgent — TDD primeiro
        CodeGenPerFile(         # SequentialAgent por arquivo
            LoopAgent(          # self-repair (max 2 tentativas)
                CodeGenerator(),
                gate=ast_parse_ok,
            )
        ),
        Reviewer(),             # LlmAgent — checklist de qualidade
    ],
)
```

Para cada protocolo de ferramenta, o `CodeGenerator` usa o padrão **Strategy** com recomendações markdown em [transpiler/templates/](transpiler/templates/):

```python
generators = {
    "mcp_sse": McpSseToolGenerator(),   # → MCPToolset + SseServerParams
    "rest":    RestToolGenerator(),      # → OpenApiToolset ou RestApiTool
}
```

O cliente LLM é abstraído em uma interface `LLMClient` com implementações para **Gemini** e **Claude** — ver [Suporte Multi-Provider LLM](#suporte-multi-provider-llm).

### 2. Código Gerado

Para cada `agent_name` no JSON, o transpilador cria a seguinte estrutura — **código de produção e testes lado a lado**:

```
output/
└── lab_scheduler/
    ├── agent.py                 ← agente principal (LlmAgent + tools)
    ├── run.py                   ← entry point CLI
    ├── requirements.txt         ← dependências inferidas das tools
    ├── .env.example             ← variáveis de ambiente necessárias
    ├── Dockerfile               ← imagem Docker do agente
    ├── Makefile                 ← comandos de setup (venv, .env, run, test)
    │
    ├── guardrails/
    │   └── pii_masking.py       ← camada Presidio (detecção + anonimização)
    │
    ├── tools/
    │   └── schedule_api.py      ← gerado somente para tools REST manuais
    │
    ├── schemas/
    │   └── output_schema.py     ← modelo Pydantic do output.schema
    │
    ├── tests/                   ← gerado junto com o código de produção
    │   ├── conftest.py          ← fixtures: mocks dos MCPs e da API
    │   ├── test_agent.py        ← LlmAgent instancia com as tools configuradas
    │   ├── test_pii_masking.py  ← PII é mascarado antes de qualquer LLM call
    │   ├── test_schedule_api.py ← tool REST serializa payload corretamente
    │   └── test_flow.py         ← sequência das steps respeita o flow declarado
    │
    └── transpiler_meta.json     ← metadados da geração
```

O `transpiler_meta.json` registra metadados que permitem rastrear, cachear e auditar cada geração:

```json
{
    "transpiler_version": "1.0.0",
    "generated_at": "2025-01-15T14:32:00Z",
    "spec_hash": "a3f2c1...",
    "agent_name": "lab_scheduler",
    "tools_count": 3,
    "flow_inferred": true,
    "pii_masking": true,
    "tokens_used": {
        "prompt_tokens": 1840,
        "completion_tokens": 3120,
        "total_tokens": 4960
    }
}
```

> `spec_hash` garante que, se o JSON de entrada não mudou, o transpilador retorna o output em cache sem regenerar. `tokens_used` registra o consumo real do LLM para cada geração — útil para auditar custo e comparar a eficiência de versões diferentes do system prompt.

---

## Pipeline Multi-Agente

O transpilador é composto por **10 agentes** distribuídos em **3 fases sequenciais**. Cada agente tem responsabilidade única e saída estruturada, permitindo observabilidade por etapa e substituição independente.

### Princípio de design

- **Determinismo onde possível.** Validação de schema, resolução de defaults, probe de conectividade e validação semântica são determinísticos — sem LLM.
- **LLM onde agrega valor.** Design de casos de uso, geração de código/testes e revisão crítica usam LLM com prompts especializados.
- **Self-repair na geração.** Código que falha em `ast.parse` é regenerado com o traceback no contexto (máx. 2 tentativas) usando `LoopAgent` do ADK.
- **Bloqueios explícitos vs. advisory.** Probe de tools bloqueia (evita gerar código para infra offline). Adequacy check e Reviewer emitem relatórios, mas só bloqueiam em red flags críticos.

### Fase 1 — Validação e Descoberta

| # | Agente | Tipo | Saída | Bloqueante? |
|---|---|---|---|---|
| 1.1 | **SchemaValidator** | Determinístico (Pydantic) | `SpecValidated` | Sim (schema inválido) |
| 1.2 | **Resolver** | Determinístico | `SpecResolved` (defaults + flow inferido) | Não |
| 1.3 | **ToolProber** | Determinístico (async) | `ToolCapabilityReport` | **Sim** (MCP/API offline) |
| 1.4 | **AdequacyAdvisor** | LLM | `AdequacyReport` (warnings) | Não (advisory) |
| 1.5 | **SemanticValidator** | Determinístico | `SpecSemanticallyValid` | Sim (incoerências) |

**Saída da Fase 1:** `ValidatedPlan` — spec + capabilities descobertas + warnings.

**Detalhes do ToolProber (1.3):**
- MCP SSE: abre conexão em `{endpoint}/sse`, envia `tools/list`, registra nomes e schemas.
- REST: baixa `/openapi.json`, extrai paths, métodos e schemas.
- Execução paralela via `asyncio.gather`.
- Falhas produzem erro detalhado: `{tool_name, endpoint, protocol, cause, http_status?}`.

### Fase 2 — Design

| # | Agente | Tipo | Saída |
|---|---|---|---|
| 2.1 | **UseCaseArchitect** | LLM | `AgentDesignDoc` |

O `UseCaseArchitect` recebe o `ValidatedPlan` e produz o `AgentDesignDoc`:

- **Casos de uso numerados**: happy path + 2-3 edge cases realistas.
- **Contratos de I/O entre steps do flow**: ex.: saída do OCR → input do PII masker → input do RAG.
- **Docstrings** para cada tool wrapper (comportamento esperado, erros).
- **Restrição crítica no prompt:** o agente NÃO pode inventar features fora da spec — apenas documentar o que a spec descreve.

### Fase 3 — Geração Iterativa

| # | Agente | Tipo | Saída |
|---|---|---|---|
| 3.1 | **TestGenerator** | LLM | `tests/` (TDD primeiro) |
| 3.2 | **CodeGenerator** | LLM (por arquivo) | `*.py` files |
| 3.3 | **SelfRepairLoop** | `LoopAgent` (max 2) | Código válido (`ast.parse` OK) |
| 3.4 | **Reviewer** | LLM | `ReviewReport` |

**3.1 TestGenerator** — gera testes pytest baseados no `AgentDesignDoc`. Templates fixos para estruturas repetitivas (`conftest.py` com mocks MCP, `test_pii_masking.py` base); LLM para casos específicos. **Testes são salvos primeiro** — o `CodeGenerator` é orientado por eles (TDD real).

**3.2 CodeGenerator** — geração arquivo-a-arquivo, guiada pelas recomendações markdown em [transpiler/templates/](transpiler/templates/). Usa a interface `LLMClient` (multi-provider).

**3.3 SelfRepairLoop** — `LoopAgent` do ADK:
1. Gera o arquivo.
2. Executa `ast.parse` no resultado.
3. Se falhar, re-gera incluindo o traceback no prompt. Máx. 2 iterações.
4. Após 2 falhas: agente registra falha e segue para o próximo arquivo (o Reviewer captura).

**3.4 Reviewer** — checklist final em linguagem natural:

- [ ] PII masking aplicado **antes** de qualquer chamada ao LLM?
- [ ] Todas as tools declaradas na spec são usadas?
- [ ] Nenhuma credencial hardcoded (tudo vem de env var)?
- [ ] `LlmAgent` / `Runner` / `MCPToolset` instanciados conforme padrões ADK?
- [ ] Output estruturado (Pydantic) conforme `output.schema` da spec?
- [ ] Mensagens de erro são claras (não `except: pass`)?

Emite `ReviewReport` com `status: pass | warnings | critical`. Em `critical`, volta para 3.2 com o feedback no contexto.

### Fluxo de artefatos (session state do ADK)

```
session.state:
  ├─ spec_raw                    (input inicial)
  ├─ spec_validated              (após 1.1)
  ├─ spec_resolved               (após 1.2)
  ├─ tool_capabilities           (após 1.3)
  ├─ adequacy_warnings           (após 1.4)
  ├─ validated_plan              (após 1.5)  ← Fase 1 completa
  ├─ agent_design_doc            (após 2.1)  ← Fase 2 completa
  ├─ generated_tests             (após 3.1)
  ├─ generated_files             (após 3.2 + 3.3)
  ├─ review_report               (após 3.4)
  └─ transpile_result            (output final)
```

### Observabilidade

Cada agente registra em log estruturado (JSON):

```json
{
  "agent": "CodeGenerator",
  "file": "agent.py",
  "provider": "anthropic",
  "model": "claude-sonnet-4-6",
  "tokens_in": 1840,
  "tokens_out": 3120,
  "retries": 0,
  "duration_ms": 4310,
  "status": "ok"
}
```

Logs são consolidados em `transpiler_meta.json` do output (com totais agregados por fase).

---

## Fluxo do Agente (Caso de Uso)

O agente `lab_scheduler` gerado pelo transpilador implementa o seguinte fluxo **sequencial**:

```
1. ENTRADA
   └─ Imagem do pedido médico (JPEG, PNG ou PDF) fornecida via CLI

2. OCR (MCP-SSE :8001)
   └─ Extrai o texto da imagem e identifica os nomes dos exames solicitados

3. PII MASKING (Guardrail — Presidio)
   └─ Detecta e mascara dados sensíveis (nome do paciente, CPF, CRM, telefone)
      ANTES de qualquer envio ao LLM ou persistência

4. RAG (MCP-SSE :8002)
   └─ Para cada exame extraído, busca o código correspondente
      na base vetorial (≥ 100 exames fictícios)

5. AGENDAMENTO (FastAPI :8000)
   └─ Submete os exames com seus códigos para a API de agendamento

6. SAÍDA (CLI)
   └─ Exibe tabela com exames, códigos e ID de confirmação do agendamento
```

---

## Estrutura do Repositório

```
adk-agentes/
│
├── transpiler/                        ← projeto independente do transpilador
│   ├── core.py                        ← pipeline principal (Template Method)
│   ├── validators/                    ← validação Pydantic + semântica
│   ├── generators/                    ← Strategy por protocolo (mcp_sse, rest)
│   ├── templates/                     ← templates Jinja2 para geração de código
│   │
│   ├── docs/
│   │   └── agent_spec_guide.md        ← referência completa do schema JSON
│   │
│   ├── examples/
│   │   └── schema_transpilador.json   ← JSON de especificação de exemplo
│   │
│   ├── prompt.py                      ← system prompt do transpilador (LLM)
│   │
│   └── tests/                         ← testes do transpilador
│       ├── unit/                      ← validação, inferência, geração por protocolo
│       ├── integration/               ← pipeline completo com specs reais
│       └── e2e/                       ← geração + execução do agente gerado
│
├── mcp_servers/
│   ├── ocr/                           ← servidor MCP-SSE de OCR
│   │   ├── server.py
│   │   └── Dockerfile
│   └── rag/                           ← servidor MCP-SSE de RAG (≥100 exames)
│       ├── server.py
│       ├── data/exams_db.json         ← base de exames fictícios
│       └── Dockerfile
│
├── scheduling_api/                    ← API FastAPI de agendamento
│   ├── main.py
│   ├── routers/
│   └── Dockerfile
│
├── output/                            ← artefatos gerados pelo transpilador (gitignore)
│   └── lab_scheduler/                 ← exemplo: agente gerado para o caso de uso
│
├── docker-compose.yml                 ← orquestração de todos os serviços
├── DESAFIO_SENIOR_IA.pdf
└── Readme.md
```

---

## Pré-requisitos

- **Docker** >= 24.0 e **Docker Compose** >= 2.20
- **Python** 3.11 (fixo para compatibilidade com Google ADK e Presidio)
- Chave de API do Google (Gemini) — necessária para rodar o agente

---

## Iniciando o Ambiente

### 1. Configure as variáveis de ambiente

```bash
cp .env.example .env
# Edite .env e preencha GOOGLE_API_KEY e as demais chaves
```

### 2. Suba todos os serviços com Docker Compose

```bash
docker compose up --build
```

Isso inicializa:

| Serviço | Porta | Descrição |
|---|---|---|
| `mcp-ocr` | `8001` | Servidor MCP-SSE de OCR |
| `mcp-rag` | `8002` | Servidor MCP-SSE de RAG |
| `scheduling-api` | `8000` | API FastAPI de agendamento |

### 3. Verifique os serviços

```bash
# Swagger da API de agendamento
open http://localhost:8000/docs

# Health check dos servidores MCP
curl http://localhost:8001/health
curl http://localhost:8002/health
```

---

## Rodando o Transpilador

O transpilador possui três modos via CLI:

```bash
# Gera o projeto no diretório atual
python transpiler.py run schema_transpilador.json

# Gera num diretório específico
python transpiler.py run schema_transpilador.json --output ./output

# Gera e executa imediatamente com uma imagem de teste (modo dev)
python transpiler.py run schema_transpilador.json --execute --image pedido_medico.jpg
```

Após a geração, o projeto em `output/lab_scheduler/` está pronto para uso:

```bash
cd output/lab_scheduler

# Setup (cria venv, instala dependências, cria .env)
make setup

# Executa o agente com uma imagem
make run IMAGE=pedido_medico.jpg
```

---

## Especificação JSON do Agente

O JSON de especificação define completamente o comportamento do agente gerado. Abaixo estão os campos principais. Para a referência completa, consulte [Agent spec guide.md](Agent%20spec%20guide.md).

### Estrutura Raiz

```json
{
    "transpiler_version": "1.0.0",
    "agent_name": "lab_scheduler",
    "model": "gemini-2.0-flash",
    "description": "Agente CLI para agendamento de exames via pedido médico",
    "instructions": "...",
    "input": { ... },
    "tools": [ ... ],
    "flow": { ... },
    "output": { ... },
    "guardrails": { ... },
    "error_handling": { ... }
}
```

| Campo | Obrigatório | Descrição |
|---|---|---|
| `transpiler_version` | ✅ | Versão do schema — garante compatibilidade retroativa |
| `agent_name` | ✅ | Identificador em `snake_case` — vira nome da classe e da pasta gerada |
| `model` | ❌ | Modelo Gemini. Default: `gemini-2.0-flash` |
| `instructions` | ✅ | System prompt do agente — define comportamento, restrições e fallbacks |
| `input` | ✅ | Tipo de entrada (`text`, `image`, `file`, `multimodal`) |
| `tools` | ❌ | Ferramentas disponíveis (`mcp_sse` ou `rest`) |
| `flow` | ❌ | Orquestração. Se omitido, o transpilador infere automaticamente |
| `guardrails` | ❌ | Camadas de segurança (PII masking) |
| `error_handling` | ❌ | Retries, fallbacks e ação ao detectar PII |

### Tipos de Flow

| Tipo | Quando usar |
|---|---|
| `sequential` | Cada step depende do resultado da anterior (padrão do caso de uso) |
| `parallel` | Tools independentes que podem ser executadas simultaneamente |
| `loop` | Processar uma lista de itens individualmente (ex: um exame por vez) |
| `conditional` | Caminhos distintos com base em condições (ex: confiança do OCR) |

> O campo `flow` é **opcional**. Quando omitido, o transpilador infere `sequential` com as tools na ordem declarada. Se `guardrails.pii_masking.enabled` for `true`, a step de mascaramento é injetada automaticamente antes do primeiro LLM call.

### Exemplo Completo

Veja [schema_transpilador.json](schema_transpilador.json) para o JSON de referência do `lab_scheduler`.

---

## Suporte Multi-Provider LLM

O transpilador abstrai o cliente LLM numa interface `LLMClient`, permitindo usar **Gemini** (Google) e **Claude** (Anthropic) de forma intercambiável. Cada agente da pipeline pode usar um provider/modelo diferente, otimizando custo e qualidade por etapa.

### Interface

```python
# transpiler/llm/base.py
class LLMClient(ABC):
    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse: ...

# LLMResponse = {content, tokens_in, tokens_out, model, provider, raw}
```

### Providers suportados

| Provider | Implementação | Modelos recomendados |
|---|---|---|
| **Gemini** (Google) | `GeminiClient` via `google-genai` | `gemini-2.5-pro`, `gemini-2.5-flash` |
| **Claude** (Anthropic) | `ClaudeClient` via `anthropic` | `claude-opus-4-7`, `claude-sonnet-4-6`, `claude-haiku-4-5-20251001` |

### Configuração por agente

A seleção é feita em `transpiler/config/models.yaml`:

```yaml
# Default global (pode ser override por agente)
default:
  provider: anthropic
  model: claude-sonnet-4-6
  temperature: 0.2

agents:
  adequacy_advisor:
    provider: anthropic
    model: claude-haiku-4-5-20251001   # rápido e barato para advisory
    temperature: 0.1

  use_case_architect:
    provider: anthropic
    model: claude-sonnet-4-6           # qualidade arquitetural
    temperature: 0.3

  test_generator:
    provider: anthropic
    model: claude-sonnet-4-6
    temperature: 0.2

  code_generator:
    provider: anthropic
    model: claude-sonnet-4-6           # código Python ADK idiomático
    temperature: 0.1

  reviewer:
    provider: anthropic
    model: claude-sonnet-4-6           # checklist/análise crítica
    temperature: 0.1

# Fallbacks (se provider principal falhar ou estiver sem API key)
fallbacks:
  code_generator: { provider: google, model: gemini-2.5-pro }
```

### Variáveis de ambiente

```bash
# Pelo menos uma é obrigatória. Se ambas presentes, a config decide.
ANTHROPIC_API_KEY=sk-ant-...
GEMINI_API_KEY=...
```

A inicialização valida que as API keys dos providers configurados estão presentes — falha cedo com mensagem clara caso contrário.

### Por que multi-provider?

- **Qualidade por etapa**: modelos diferentes se saem melhor em tarefas diferentes (design vs. código vs. checklist).
- **Custo/latência**: Haiku para tarefas simples, Sonnet para código complexo.
- **Resiliência**: fallback automático se um provider estiver indisponível.
- **Transparência**: `transpiler_meta.json` registra qual provider/modelo gerou cada arquivo — auditabilidade requerida pelo desafio.

---

## Camada de Segurança (PII)

Antes de qualquer envio ao LLM ou persistência, o agente detecta e anonimiza dados sensíveis usando [Microsoft Presidio](https://microsoft.github.io/presidio/).

### Entidades detectadas por padrão

| Entidade | Exemplo |
|---|---|
| `PERSON` | Nome do paciente ou médico |
| `BR_CPF` | `123.456.789-00` |
| `BR_RG` | `12.345.678-9` |
| `PHONE_NUMBER` | `(11) 99999-9999` |
| `EMAIL_ADDRESS` | `paciente@email.com` |
| `MEDICAL_LICENSE` | CRM do médico solicitante |

### Estratégias de anonimização

| Estratégia | Saída | Uso |
|---|---|---|
| `replace` (padrão) | `[PERSON]` | Legível e auditável |
| `redact` | *(vazio)* | Remove completamente |
| `hash` | `a3f2c1...` | Rastrear sem expor |
| `mask` | `***` | Logs e exibição na CLI |

### Configuração no JSON

```json
"guardrails": {
    "pii_masking": {
        "enabled": true,
        "entities": ["PERSON", "BR_CPF", "PHONE_NUMBER", "EMAIL_ADDRESS"],
        "strategy": "replace"
    }
}
```

Quando `on_pii_detected` está configurado como `"abort"` (padrão), o fluxo é interrompido e a `fallback_message` é exibida ao usuário — impedindo que qualquer dado sensível alcance o LLM ou a API.

---

## API FastAPI de Agendamento

A API fictícia de agendamento fica disponível em `http://localhost:8000`. Toda a documentação dos endpoints está no Swagger em `/docs`.

### Endpoints principais

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/appointments` | Cria um agendamento com lista de exames e códigos |
| `GET` | `/appointments/{id}` | Consulta o status de um agendamento |
| `GET` | `/appointments` | Lista todos os agendamentos (paginado) |

### Contrato do POST `/appointments`

```json
{
    "exams": ["Hemograma Completo", "Glicemia em Jejum"],
    "exam_codes": ["HEM001", "GLI002"]
}
```

**Resposta:**

```json
{
    "appointment_id": "APT-2025-0042",
    "status": "confirmed",
    "scheduled_exams": [
        { "name": "Hemograma Completo", "code": "HEM001" },
        { "name": "Glicemia em Jejum",  "code": "GLI002" }
    ]
}
```

---

## Servidores MCP (SSE)

Ambos os servidores MCP se comunicam exclusivamente via **Server-Sent Events (SSE)**. O agente abre uma conexão SSE no endpoint `/sse` e envia chamadas de ferramenta no endpoint `/messages`.

Referência: https://modelcontextprotocol.io/docs/getting-started/intro

### MCP OCR (`mcp-ocr:8001`)

Processa a imagem do pedido médico e extrai o texto dos exames solicitados. Suporta JPEG, PNG e PDF. Notas manuscritas são processadas com melhor esforço.

```
GET  /sse       ← stream SSE (agente conecta aqui)
POST /messages  ← chamadas de ferramenta
GET  /health    ← health check
```

### MCP RAG (`mcp-rag:8002`)

Busca semântica na base de exames laboratoriais (≥ 100 exames fictícios com nomes e códigos). Usa embeddings vetoriais para encontrar o código correto mesmo com variações ortográficas no nome do exame.

```
GET  /sse       ← stream SSE
POST /messages  ← chamadas de ferramenta
GET  /health    ← health check
```

Autenticação via API Key no header `X-API-Key` (configurado em `.env`).

---

## Testes

Os testes existem em dois lugares com responsabilidades distintas:

| Onde | O que cobre | Quem escreve |
|---|---|---|
| `transpiler/tests/` | O transpilador em si: validação, inferência, geração de código, cache
| `output/<agent>/tests/` | O agente gerado: instanciação, PII, tools, flow | Gerado pelo transpilador junto com o código de produção, utilizando a métodologia TDD

- Foi optado utilizar a métodologia TDD no desenvolvimento dos agentes pelo própio agente, pois o modelo tendo de antemão os casos espécificos de uso ele pode ser direcionado de maneira mais precisa para desenvolver o código sem erros. Também em seu fluxo de iteração para codificação, com os testes em mão o agente tem mais recursos para encontrar e corrigir falhas.

```
RED   → test_transpiler_gera_test_pii_masking() falha (TestGenerator não existe)
GREEN → implementa TestGenerator que produz test_pii_masking.py com fixtures corretas
```

Quando o transpilador gera um agente, os testes chegam prontos para rodar. Se `pii_masking.py` tiver um bug, `test_pii_masking.py` captura na hora:

```bash
# Dentro do agente gerado
cd output/lab_scheduler
make test
# → pytest tests/ -v
```

### Comandos — Transpilador

```bash
cd transpiler

# Instalar dependências de desenvolvimento
make setup-dev

# Rodar todos os testes do transpilador
make test

# Por camada
make test-unit          # validação, inferência, geração por protocolo
make test-integration   # pipeline completo com specs reais
make test-e2e           # geração + execução do agente (requer Docker Compose)
```

### Cobertura esperada

**Transpilador (`transpiler/tests/`)**

| Camada | O que é testado |
|---|---|
| **Validação** | JSON inválido, campos obrigatórios ausentes, tipos incorretos, tool referenciada no flow que não existe |
| **Inferência** | Flow inferido corretamente quando omitido; step PII injetada antes do primeiro LLM call quando `enabled: true` |
| **Geração** | Python gerado passa em `ast.parse`; contém classes e imports esperados por protocolo (`mcp_sse`, `rest`) |
| **TestGenerator** | `tests/` gerado contém `conftest.py`, arquivos de teste por módulo, fixtures com mocks das dependências externas |
| **Cache** | Mesmo `spec_hash` retorna output cacheado; spec alterada regenera e atualiza `tokens_used` |

**Agente gerado (`output/<agent>/tests/`)**

| Arquivo gerado | O que verifica |
|---|---|
| `test_agent.py` | `LlmAgent` instancia sem erro com as tools configuradas |
| `test_pii_masking.py` | Dados sensíveis são mascarados antes de qualquer LLM call; `on_pii_detected: abort` interrompe o fluxo |
| `test_schedule_api.py` | Tool REST serializa payload corretamente; mock da API retorna resposta esperada |
| `test_flow.py` | Steps executam na ordem declarada; output de cada step chega como input da próxima |

**Serviços de infraestrutura**

| Serviço | O que é testado |
|---|---|
| **MCP OCR** | Extração de texto de imagens sintéticas (JPEG, PNG, PDF) |
| **MCP RAG** | Busca semântica com variações de nome, exame ausente na base |
| **FastAPI** | Criação e consulta de agendamentos, validação de payload, códigos de erro |
| **E2E** | Fluxo completo: imagem → OCR → PII → RAG → API → saída CLI |

---

## Transparência e Uso de IA

### Abordagem de Desenvolvimento

O desenvolvimento utiliza IA (Claude Code / Gemini) como assistente de programação, com as seguintes diretrizes:

- Todo código gerado por IA é revisado, testado e validado antes de ser integrado.
- A arquitetura e as decisões de design são tomadas pelo desenvolvedor; a IA auxilia na implementação dos detalhes.
- Nenhum código é aceito sem entender seu funcionamento — a validação pelo conjunto de testes é mandatória.
- **Multi-provider por design**: o próprio transpilador usa múltiplos LLMs (Claude + Gemini) em etapas diferentes, selecionados por adequação à tarefa (ver [Suporte Multi-Provider LLM](#suporte-multi-provider-llm)).
- **Meta-uso do ADK**: o transpilador orquestra seus próprios 10 agentes usando `SequentialAgent` e `LoopAgent` do Google ADK — o mesmo framework que os agentes gerados consomem. Isso serve como prova de domínio e como suíte de teste viva do ADK.
- **Revisor como guardrail de IA**: o Reviewer agent (etapa 3.4) é uma camada explícita de revisão do código gerado por IA, alinhada à diretriz do desafio de "revisão consciente sobre cópia sem critério".

### Principais Referências

- [Documentação oficial do Google ADK](https://google.github.io/adk-docs/)
- [Google ADK — Workflow Agents (Sequential, Loop, Parallel)](https://google.github.io/adk-docs/agents/workflow-agents/)
- [Google ADK — MCPToolset e SseServerParams](https://google.github.io/adk-docs/tools/mcp-tools/)
- [Anthropic Claude — Messages API + Prompt Caching](https://docs.anthropic.com/)
- [Model Context Protocol — Especificação](https://modelcontextprotocol.io/)
- [Microsoft Presidio — Documentação](https://microsoft.github.io/presidio/)
- [FastAPI — Documentação oficial](https://fastapi.tiangolo.com/)

### Estratégia de Orquestração

Há **dois níveis** de orquestração no projeto — ambos usando padrões do Google ADK:

**1. Orquestração do transpilador** (meta-nível):

```
SequentialAgent
 ├─ Fase 1: Validação/Descoberta  (5 agentes, det. + LLM advisor)
 ├─ Fase 2: Design                (1 agente LLM)
 └─ Fase 3: Geração Iterativa     (3 agentes + LoopAgent self-repair)
```

**2. Orquestração do agente gerado** (`lab_scheduler`):

```
OCR → PII Masking → RAG → Agendamento  (flow sequencial)
```

Cada step do agente gerado recebe o output da anterior via seletor JSONPath (`$.steps.<nome>.output`). A step de PII Masking é injetada automaticamente pelo transpilador quando `guardrails.pii_masking.enabled` é `true`, garantindo que dados sensíveis nunca alcancem o LLM.

O transpilador também suporta `parallel`, `loop` e `conditional` para cenários mais complexos — como processar múltiplas páginas de pedidos em paralelo ou iterar exame a exame num loop.

---

## Plano de Execução

Roadmap incremental para implementar o pipeline multi-agente. Cada etapa é auto-contida (pode virar um prompt de sessão do Claude) e tem **critérios de aceitação objetivos**.

> **Como usar:** abra uma sessão e cole o título + descrição + critérios de aceitação da etapa como prompt. O Claude deve entregar a etapa sem depender de conhecimento fora do repo.

### Etapa 0 — Preparação da base (pré-requisito)

**Escopo:** estabelecer a infraestrutura de código que as demais etapas vão estender.

- [ ] Criar `transpiler/config/models.yaml` com defaults documentados acima.
- [ ] Criar `transpiler/config/loader.py` (carrega YAML → dataclass tipada).
- [ ] Criar pacote `transpiler/pipeline/` (onde viverão os agentes do pipeline).
- [ ] Criar `transpiler/pipeline/state.py` com os Pydantic models de artefatos (`ValidatedPlan`, `AgentDesignDoc`, `TranspileResult`, `ToolCapabilityReport`, `AdequacyReport`, `ReviewReport`).

**Aceitação:** `pytest transpiler/tests/unit/test_state.py` passa validando instanciação de cada modelo com fixtures mínimas.

### Etapa 1 — Multi-provider LLMClient

**Escopo:** abstrair o cliente LLM e adicionar suporte ao Claude.

- [ ] Criar `transpiler/llm/base.py` com a interface `LLMClient` + `LLMResponse`.
- [ ] Refatorar [transpiler/llm/client.py](transpiler/llm/client.py) existente em `transpiler/llm/gemini.py` (`GeminiClient`) implementando a interface.
- [ ] Criar `transpiler/llm/anthropic.py` (`ClaudeClient`) usando o SDK `anthropic`. Usar prompt caching para system prompts repetidos entre agentes.
- [ ] Criar `transpiler/llm/factory.py` com `get_client(agent_name: str) -> LLMClient` que lê `models.yaml`.
- [ ] Adicionar `anthropic` ao `pyproject.toml`.
- [ ] Atualizar `.env.example` com `ANTHROPIC_API_KEY`.

**Aceitação:** testes unitários com mocks de ambos SDKs passam; `get_client("code_generator")` retorna o provider configurado; falta de API key produz erro claro com nome do agente.

### Etapa 2 — ToolProber (1.3)

**Escopo:** probe de conectividade bloqueante de MCP e REST.

- [ ] Criar `transpiler/pipeline/tool_prober.py`.
- [ ] MCP SSE: conectar em `{endpoint}/sse`, chamar `tools/list`, capturar `name + inputSchema`.
- [ ] REST: `GET {base}/openapi.json`, extrair paths/métodos/schemas.
- [ ] Executar probes em paralelo (`asyncio.gather`).
- [ ] Timeout configurável (default 5s por tool).
- [ ] Erro estruturado: `ProbeError(tool_name, endpoint, protocol, cause, http_status?)`.
- [ ] Wrapper `BaseAgent` do ADK para encaixar no `SequentialAgent`.

**Aceitação:** dado um `docker compose up` com MCPs fake, o prober retorna `ToolCapabilityReport` populado. Com MCP offline, falha com erro identificando a tool.

### Etapa 3 — Agentes determinísticos como `BaseAgent` do ADK (1.1, 1.2, 1.5)

**Escopo:** encapsular os validadores Pydantic/semânticos existentes como agentes ADK.

- [ ] `SchemaValidator` (wraps [transpiler/validators/spec.py](transpiler/validators/spec.py)).
- [ ] `Resolver` (wraps [transpiler/validators/resolver.py](transpiler/validators/resolver.py)).
- [ ] `SemanticValidator` (wraps [transpiler/validators/semantic.py](transpiler/validators/semantic.py)).
- [ ] Cada um lê/escreve em `session.state` conforme Fluxo de Artefatos.

**Aceitação:** testes de integração validam que os 3 agentes rodam em sequência via `SequentialAgent` e produzem `spec_validated → spec_resolved → spec_semantically_valid` corretamente.

### Etapa 4 — AdequacyAdvisor (1.4)

**Escopo:** primeiro agente LLM do pipeline.

- [ ] Criar `transpiler/pipeline/adequacy_advisor.py` como `LlmAgent`.
- [ ] Prompt: recebe `spec + tool_capabilities`, retorna `AdequacyReport` JSON (lista de gaps + severity).
- [ ] Usa `get_client("adequacy_advisor")` (Haiku por default).
- [ ] Advisory: nunca bloqueia; registra warnings em `session.state`.

**Aceitação:** teste com spec pedindo tool "ocr_ultra_premium" que a capability report não expõe → advisor retorna warning identificando o gap. Teste com match perfeito → zero warnings.

### Etapa 5 — UseCaseArchitect (2.1)

**Escopo:** agente de design.

- [ ] Criar `transpiler/pipeline/use_case_architect.py` como `LlmAgent`.
- [ ] Prompt especializado: gera `AgentDesignDoc` (markdown + JSON estruturado). Restrição dura: "nunca inventar features fora da spec".
- [ ] Output schema validado com Pydantic.
- [ ] Input: `ValidatedPlan`. Output: `AgentDesignDoc`.

**Aceitação:** para [transpiler/examples/clinica_lab_scheduler.json](transpiler/examples/clinica_lab_scheduler.json), o doc gerado contém ≥1 happy path + ≥2 edge cases + contratos de I/O explícitos para cada step do flow.

### Etapa 6 — TestGenerator (3.1)

**Escopo:** geração TDD-first.

- [ ] Criar `transpiler/pipeline/test_generator.py`.
- [ ] Templates fixos: `conftest.py` com mocks MCP, `test_pii_masking.py` base (se `guardrails.pii_masking.enabled`).
- [ ] LLM gera: `test_agent.py`, `test_flow.py`, `test_<tool>.py` por tool REST.
- [ ] Saída: dict `{filename: content}` + metadados.

**Aceitação:** testes gerados passam em `ast.parse` e `pytest --collect-only`; `test_pii_masking.py` inclui caso "PII é mascarado antes de qualquer llm.generate call".

### Etapa 7 — CodeGenerator + SelfRepairLoop (3.2 + 3.3)

**Escopo:** portar o gerador atual para o novo pipeline com self-repair.

- [ ] Refatorar [transpiler/llm/generator.py](transpiler/llm/generator.py) em `transpiler/pipeline/code_generator.py`.
- [ ] Implementar `SelfRepairLoop` usando `LoopAgent` do ADK; gate = `ast.parse`; max_iterations = 2.
- [ ] Em falha de 2 tentativas, agente continua e Reviewer vê a falha.
- [ ] Usar provider/modelo de `code_generator` do `models.yaml`.
- [ ] Cada arquivo gerado é salvo + hash no `session.state.generated_files`.

**Aceitação:** teste com prompt propositalmente quebrado (indução de syntax error) → `LoopAgent` tenta 2x e o segundo sucede. Métrica `retries` registrada.

### Etapa 8 — Reviewer (3.4)

**Escopo:** checklist final.

- [ ] Criar `transpiler/pipeline/reviewer.py` como `LlmAgent`.
- [ ] Prompt de checklist (PII-before-LLM, tools used, no hardcoded creds, ADK patterns, output schema).
- [ ] Output: `ReviewReport(status, findings, suggested_fixes)`.
- [ ] Se `status=critical`, volta para CodeGenerator com feedback. (Loop externo limitado a 1 iteração para evitar custo explosivo.)

**Aceitação:** teste com código gerado contendo credencial hardcoded ("API_KEY = 'sk-...'") → reviewer detecta e marca como `critical`. Código limpo → `status=pass`.

### Etapa 9 — Orquestrador (`SequentialAgent` raiz)

**Escopo:** montar tudo.

- [ ] Criar `transpiler/pipeline/orchestrator.py` com `TranspilerOrchestrator` = `SequentialAgent(sub_agents=[...])`.
- [ ] Atualizar [transpiler/core.py](transpiler/core.py) para delegar ao orquestrador (manter API pública estável).
- [ ] CLI: adicionar flag `--fast` (pula 1.4 e 3.4), `--verbose` (logs estruturados por agente).
- [ ] Consolidar `transpiler_meta.json` com totais de tokens por agente/fase.

**Aceitação:** `uv run transpile transpiler/examples/clinica_lab_scheduler.json` executa o pipeline completo ponta a ponta com docker-compose ativo; output gerado em `output/lab_scheduler/` passa em `pytest` e `python -m py_compile` para todos os `.py`.

### Etapa 10 — MCP Servers + Imagem de teste

**Escopo:** completar a infra do caso de uso (prereq para o probe funcionar de verdade).

- [ ] Implementar `mcp_servers/ocr/server.py` (SSE, Tesseract ou similar).
- [ ] Implementar `mcp_servers/rag/server.py` (SSE, base fictícia ≥100 exames).
- [ ] Ativar os dois no [docker-compose.yml](docker-compose.yml) (remover o `#`).
- [ ] Adicionar `tests/fixtures/pedido_medico.jpg` (imagem sintética de pedido).

**Aceitação:** `docker compose up --build` sobe os 3 serviços; `curl http://localhost:8001/health` e `curl http://localhost:8002/health` respondem 200; RAG retorna códigos para queries de nome de exame.

### Etapa 11 — Evidências e entrega final

**Escopo:** cumprir "evidências de funcionamento" do desafio.

- [ ] Script `make demo` que: transpila → sobe compose → executa agente com imagem fixture → imprime resultado na CLI.
- [ ] Screenshots: Swagger `/docs`, CLI rodando, logs estruturados do pipeline.
- [ ] Atualizar README final com link para vídeo/gif de demo (opcional).

**Aceitação:** um avaliador segue o README e consegue reproduzir o fluxo completo em <10 minutos.

### Resumo de dependências entre etapas

```
Etapa 0  ─┬─► Etapa 1 ─┬─► Etapa 4 ─┐
          │            │            │
          ├─► Etapa 2  │            ├─► Etapa 9 ─► Etapa 11
          │            ├─► Etapa 5 ─┤
          └─► Etapa 3  │            │
                       ├─► Etapa 6 ─┤
                       ├─► Etapa 7 ─┤
                       └─► Etapa 8 ─┘

Etapa 10 pode rodar em paralelo a partir da Etapa 2 (precisa para testar probe).
```

---

## Glossário

| Termo | Definição |
|---|---|
| **ADK** | Google Agent Development Kit — framework para construir agentes com LLMs Gemini |
| **MCP** | Model Context Protocol — protocolo padrão para conectar ferramentas externas a agentes LLM |
| **SSE** | Server-Sent Events — protocolo HTTP unidirecional (servidor → cliente) usado pelo MCP para streaming de eventos |
| **RAG** | Retrieval-Augmented Generation — técnica que combina busca em base de dados com geração de texto pelo LLM |
| **PII** | Personally Identifiable Information — dados pessoais sensíveis (nome, CPF, telefone, etc.) |
| **Transpilador** | Componente que converte uma representação de alto nível (JSON) em código executável (Python ADK) |
| **Guardrail** | Camada de proteção que valida ou transforma dados antes/depois de chamadas ao LLM |
