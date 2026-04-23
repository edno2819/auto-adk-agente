# Transpilador ADK — Desafio Técnico Sênior de IA

> Transpilador que converte uma especificação JSON em código Python executável usando o **Google ADK**. Esta é a documentação técnica da **v2** — saída single-file, pipeline multi-agente em 8 stages, meta-uso do ADK.

---

## Visão Geral

O **Transpilador ADK** recebe um `schema.json` descrevendo as propriedades de um agente (modelo, ferramentas, input/output, guardrails, error handling) e gera automaticamente um **único arquivo Python** executável (`agente.py`) que instancia o agente usando exclusivamente o [Google ADK](https://google.github.io/adk-docs/), junto com os artefatos mínimos para rodar (`requirements.txt`, `.env.example`, `README.md`).

O transpilador em si é um **pipeline multi-agente** orquestrado com `SequentialAgent` + `LoopAgent` do próprio Google ADK — meta-uso intencional do framework. Determinismo onde possível (validação estrutural, probe de conectividade, escrita atômica); LLM onde agrega valor (feasibility, síntese de fluxo, geração de código, revisão).

### Por que v2 é single-file

A v1 gerava um projeto modular (pastas `tools/`, `flow/`, `guardrails/`, `tests/`) seguindo TDD: o `TestGenerator` produzia os testes primeiro e o `CodeGenerator` iterava até passarem. Funcionou, mas o custo em tokens era alto demais para um desafio técnico — cada geração consumia muitas chamadas apenas para montar o scaffolding e iterar sobre os testes antes de produzir código útil.

A v2 mantém o mesmo pipeline multi-agente de **validação → design → geração → revisão**, mas consolida a saída em um único arquivo Python. Isso barateia a iteração e ainda entrega um agente executável com tools, guardrails e flow configurados — mais simples de validar ponta a ponta. A abordagem modular da v1 está preservada em `transpiler/output/clinica_lab_scheduler_v1/` como referência e volta na roadmap como modo `--modular` opcional.

---

## Pipeline do Transpilador

O pipeline é composto por **8 stages** num `SequentialAgent`, com um `LoopAgent` interno responsável pelo ciclo gerar → revisar → corrigir do código produzido.

![Fluxo do Transpilador](docs_prints/transpilador_agentes.svg)

### Composição (o que o `build_pipeline` monta)

```python
SequentialAgent(name="TranspilerPipeline")
├── PreflightStage             (stages 1+2 — determinístico)
├── ToolDiscoveryStage         (stage 3   — determinístico, bloqueante)
├── FeasibilityAnalyst         (stage 4a  — LlmAgent)
├── FeasibilityGate            (stage 4b  — parse + abort se infeasible)
├── FlowSynthesizer            (stage 5a  — LlmAgent)
├── FlowSynthGate              (stage 5b  — parse + publica VerbalFlow)
├── LoopAgent(max_iterations=3)              ┐
│   ├── CodeGenerator          (stage 6a)   │
│   ├── CodeGenerationCollect  (stage 6b)   │  ciclo 6↔7
│   ├── Reviewer               (stage 7a)   │
│   └── ReviewerGate           (stage 7b)   ┘  escalate=True se approved
└── WriterStage                (stage 8   — escrita atômica)
```

### Artefatos que trafegam em `session.state`

Cada stage publica um Pydantic model no `session.state` do ADK — a próxima stage consome via `state_delta` (stages determinísticas) ou via interpolação de template no `instruction` (LlmAgents).

```
session.state:
  ├─ schema_path                 (input — caminho do JSON)
  ├─ output_dir                  (input — pasta de destino)
  ├─ validated_spec              (após Preflight)         → AgentSpec
  ├─ tool_report                 (após ToolDiscovery)     → ToolDiscoveryReport
  ├─ feasibility_verdict         (após FeasibilityGate)   → FeasibilityVerdict
  ├─ verbal_flow                 (após FlowSynthGate)     → VerbalFlow
  ├─ generation_attempts[]       (append por iteração)    → GeneratedAgentBundle[]
  ├─ review_verdict              (após ReviewerGate)      → ReviewVerdict
  └─ (WriterStage grava os arquivos em disco)
```

### Princípio de design

- **Determinismo onde possível.** Leitura/validação do schema (Pydantic), probe de MCP/REST e escrita do output são todos determinísticos — sem LLM, sem alucinação.
- **LLM onde agrega valor.** Feasibility, síntese do fluxo, geração do código e revisão crítica usam LLM com prompts especializados em [transpiler/transpiler/prompts/](transpiler/transpiler/prompts/).
- **Self-repair na geração.** Uma SyntaxError detectada em `CodeGenerationCollect` (`ast.parse`) e lint de padrões proibidos (símbolos que não existem no `google-adk`, ex. `LlmAgentEvent`, `runner.run_stream`) força o `ReviewerGate` a exigir refinement mesmo se o LLM aprovou. O `LoopAgent` re-gera (máx. 3 iterações).
- **Bloqueios explícitos.** `ToolDiscovery` é fail-fast: qualquer tool inalcançável vira `ToolProbeError` (exit code 4). `FeasibilityAnalyst` pode vetar a geração antes de gastar tokens em código inútil (exit code 3).
- **Escrita atômica.** `WriterStage` escreve num `tempfile.TemporaryDirectory` e move para o destino só no fim — nunca deixa output parcial.

### Stage a stage

| # | Stage | Tipo | Saída | Bloqueia? |
|---|---|---|---|---|
| 1+2 | **PreflightStage** | Determinístico (Pydantic) | `validated_spec` | Sim (`SchemaValidationError` — exit 2) |
| 3 | **ToolDiscoveryStage** | Determinístico (async MCP + HTTP) | `tool_report` | **Sim** (`ToolProbeError` — exit 4) |
| 4 | **FeasibilityAnalyst + Gate** | LLM + parser | `feasibility_verdict` | Sim se `infeasible` (exit 3) |
| 5 | **FlowSynthesizer + Gate** | LLM + parser | `verbal_flow` | Erro se JSON malformado ou steps vazios |
| 6 | **CodeGenerator + Collect** | LLM + parser + lint | `generation_attempts[]` | Não (lint gera needs_refinement) |
| 7 | **Reviewer + Gate** | LLM + parser | `review_verdict` | Aprovação rompe o loop (`escalate=True`) |
| 8 | **WriterStage** | Determinístico (atômico) | Arquivos em disco | `MaxIterationsReached` (exit 5) |

**Detalhes do ToolDiscovery (stage 3):**
- `mcp_sse`: abre conexão SSE em `{url}{sse_endpoint}`, chama `session.list_tools()`, mapeia `name + inputSchema` para `ToolCapability`. Timeout configurável no schema (default 30s).
- `rest`: combina endpoints declarados manualmente no schema com os descobertos via `GET {openapi_schema}`. Pelo menos um dos dois é obrigatório.
- Qualquer tool inalcançável aborta com `ToolProbeError` — evita que o FeasibilityAnalyst e o CodeGenerator trabalhem em cima de infra fantasma.

**Detalhes do Self-Repair (stages 6 + 7):**
1. `CodeGenerator` produz um `GeneratedAgentBundle` em JSON estrito (code + requirements + env_vars + readme_extras).
2. `CodeGenerationCollect` parseia, roda `ast.parse` e um lint estático de padrões proibidos do `google-adk`. Se houver SyntaxError, pré-popula o `review_verdict` com um issue crítico — o Reviewer não precisa detectar sozinho.
3. `Reviewer` lê o último bundle + veredicto anterior + syntax_error detectado e responde `approved` ou `needs_refinement` com issues.
4. `ReviewerGate` força rejeição se havia SyntaxError (não confia no LLM para captar isso) e emite `Event(actions=EventActions(escalate=True))` em caso de aprovação, rompendo o `LoopAgent`.
5. Após 3 iterações sem aprovação, o pipeline segue para o `WriterStage`, que grava o último bundle e emite `MaxIterationsReached` (exit code 5) — output parcial nunca é descartado.

### Padrões proibidos (lint do Stage 6)

O `CodeGenerationCollect` rejeita alucinações comuns do LLM sobre a API do `google-adk`:

- `LlmAgentEvent` (não existe)
- `event.event_type` (usar `event.is_final_response()` + `event.content.parts[*].function_call`)
- `runner.run_stream(...)` (usar `async for event in runner.run_async(...)`)
- `LlmAgent.CallbackContext` (callbacks recebem `callback_context` sem type annotation)
- `from google.adk.tools.openapi_tool.auth import ...` (path errado — `APIKey/APIKeyIn` vêm de `fastapi.openapi.models`; `AuthCredential` de `google.adk.auth.auth_credential`)
- `llm_request["contents"]` / `llm_request.get(...)` (é Pydantic, usar acesso por atributo)

Isso cobre a maior fonte de retrabalho observada em iterações reais sem precisar gastar uma passada do Reviewer.

---

## Suporte Multi-Provider LLM

O transpilador usa a seam `resolve_model(agent_name)` em [transpiler/transpiler/llm/factory.py](transpiler/transpiler/llm/factory.py) para montar cada `LlmAgent` com o provider/modelo configurado em `models.yaml`. Gemini entra como string direto no `LlmAgent(model=...)`; Claude entra via `google.adk.models.lite_llm.LiteLlm` (abstração oficial do ADK, via LiteLLM).

### Providers suportados

| Provider | Modelos usados no projeto |
|---|---|
| **Google** (`google-genai`) | `gemini-2.5-pro`, `gemini-2.5-flash` |
| **Anthropic** (`anthropic` + `litellm` + ADK `LiteLlm`) | `claude-sonnet-4-6`, `claude-haiku-4-5-20251001` |

### Configuração atual ([transpiler/config/models.yaml](transpiler/config/models.yaml))

```yaml
default:
  provider: google
  model: gemini-2.5-flash
  temperature: 0.2

agents:
  FeasibilityAnalyst:      # Stage 4 — veredicto viável/inviável
    provider: google
    model: gemini-2.5-pro
    temperature: 0.0

  FlowSynthesizer:         # Stage 5 — fluxo passo a passo
    provider: google
    model: gemini-2.5-pro
    temperature: 0.3

  CodeGenerator:           # Stage 6 — Python ADK idiomático
    provider: anthropic
    model: claude-sonnet-4-6
    temperature: 0.1

  Reviewer:                # Stage 7 — checklist / análise crítica
    provider: anthropic
    model: claude-sonnet-4-6
    temperature: 0.0

fallbacks:
  CodeGenerator:
    provider: google
    model: gemini-2.5-pro
  Reviewer:
    provider: google
    model: gemini-2.5-pro
```

### Por que essa divisão

- **Gemini 2.5 Pro nas stages de julgamento/design** (FeasibilityAnalyst, FlowSynthesizer): `temperature` baixa para veredicto estável; bom em raciocínio estruturado sobre JSON.
- **Claude Sonnet 4.6 nas stages de código** (CodeGenerator, Reviewer): consistentemente mais idiomático com `google-adk` e melhor em revisão crítica de código Python nas iterações que rodei.
- **Gemini 2.5 Flash como default** barato para qualquer stage futura que não declare override.
- **Fallback Gemini** em CodeGenerator/Reviewer: se `ANTHROPIC_API_KEY` estiver ausente ou LiteLLM falhar, o pipeline continua funcional em Gemini puro.

### Variáveis de ambiente

```bash
GOOGLE_API_KEY=...          # obrigatória (default + fallback)
ANTHROPIC_API_KEY=sk-ant-... # obrigatória se manter o config default para Code/Review
```

---

## Observabilidade

Cada stage emite uma entrada estruturada no `MetaCollector` que é consolidada em `transpiler_meta.json` no output. Shape da entrada:

```json
{
  "agent": "CodeGenerator",
  "file": "",
  "provider": "anthropic",
  "model": "claude-sonnet-4-6",
  "tokens_in": 1840,
  "tokens_out": 3120,
  "retries": 0,
  "duration_ms": 4310,
  "status": "ok"
}
```

Os tokens são capturados via callbacks ADK (`before_model_callback` / `after_model_callback`) consolidados em [transpiler/transpiler/observability/callbacks.py](transpiler/transpiler/observability/callbacks.py). Stages determinísticas registram só duração e status.

O `transpiler_meta.json` final traz:

```json
{
  "agent_name": "clinica_lab_scheduler",
  "generation_attempts": 2,
  "max_iterations_reached": false,
  "totals": { "tokens_in": ..., "tokens_out": ..., "duration_ms": ... },
  "stages": [ /* MetaEntry por execução de stage/iteração */ ]
}
```

`generation_attempts` mostra quantas vezes o LoopAgent rodou antes da aprovação — métrica direta de qualidade do prompt do `CodeGenerator`.

---

## Agente Gerado (Caso de Uso)

O exemplo do projeto é `clinica_lab_scheduler` — agente CLI que agenda exames a partir da imagem de um pedido médico. O `agente.py` gerado implementa o seguinte fluxo sequencial:

```
1. ENTRADA
   └─ Imagem do pedido médico (JPEG/PNG) via CLI

2. OCR (MCP-SSE :8001)
   └─ Extrai o texto da imagem e identifica os nomes dos exames solicitados

3. PII MASKING (Presidio)
   └─ Mascara PERSON / BR_CPF / BR_RG / PHONE / EMAIL / MEDICAL_LICENSE
      ANTES de qualquer envio ao LLM ou persistência

4. RAG (MCP-SSE :8002)
   └─ Para cada exame extraído, recupera o código oficial na base vetorial

5. AGENDAMENTO (FastAPI :8000)
   └─ POST /appointments com exams + exam_codes (autenticado via X-API-Key)

6. SAÍDA (CLI)
   └─ Tabela com exames, códigos e ID de confirmação
```

Separação de responsabilidades:

| Camada | Responsabilidade |
|---|---|
| **Transpilador** | `schema.json` → `agente.py` (Google ADK). Valida, descobre tools, gera, revisa. |
| **Runtime (agente gerado)** | Orquestra o fluxo sequencial usando `LlmAgent` + `MCPToolset` + `RestApiTool` do ADK. |
| **MCP OCR** | Servidor SSE que extrai texto de pedidos médicos. |
| **MCP RAG** | Servidor SSE que busca códigos de exames numa base vetorial (≥100 exames). |
| **FastAPI** | API REST de agendamento, documentada em `/docs`. |

---

## Especificação JSON de Entrada

O `schema.json` é validado pelo Pydantic `AgentSpec` em [transpiler/transpiler/schemas/spec.py](transpiler/transpiler/schemas/spec.py) — `extra="forbid"` em todos os níveis, então typos no JSON abortam cedo com mensagem precisa. Referência completa em [agent_spec_guide.md](agent_spec_guide.md).

### Estrutura raiz

```json
{
  "transpiler_version": "1.0.0",
  "agent_name": "clinica_lab_scheduler",
  "model": "gemini-2.5-flash",
  "description": "...",
  "instructions": "...",
  "input":  { "type": "image", "formats": ["jpeg","png"], "max_size_mb": 10 },
  "tools":  [ /* mcp_sse | rest */ ],
  "output": { "format": "structured", "schema": {...}, "display": "cli_table" },
  "guardrails":     { "pii_masking": { "enabled": true, ... } },
  "error_handling": { "max_retries": 3, "on_pii_detected": "abort" }
}
```

| Campo | Obrigatório | Descrição |
|---|---|---|
| `transpiler_version` | ✅ | Versão do schema. Suportado: `1.0.0` |
| `agent_name` | ✅ | `snake_case`; vira nome da classe e da pasta gerada |
| `model` | ❌ | Modelo do agente gerado. Default: `gemini-2.5-flash` |
| `instructions` | ✅ | System prompt do agente — define comportamento, restrições e fallbacks |
| `input` | ✅ | `text` / `image` / `file` / `multimodal` + formatos e tamanho |
| `tools` | ❌ | `mcp_sse` ou `rest` (com `openapi_schema` ou `endpoints[]`) |
| `guardrails.pii_masking` | ❌ | Entidades + estratégia (`replace`/`redact`/`hash`/`mask`) |
| `error_handling` | ❌ | Retries, `on_pii_detected` (`abort`/`warn`/`skip`), fallback message |

### Auth de tools

Cada tool declara seu próprio `auth`:

- `{"type": "none"}` — sem auth
- `{"type": "api_key", "header": "X-API-Key", "value_env": "SCHEDULE_API_KEY"}` — lido de env var
- `{"type": "bearer", "value_env": "MY_TOKEN"}` — lido de env var

O `main.py` do transpilador, em modo interativo, detecta `value_env` nas tools e pede o segredo via `getpass` antes de iniciar — valores ficam apenas no ambiente do processo, nunca entram em prompts nem em `transpiler_meta.json`.

### Exemplo completo

[transpiler/examples/clinica_lab_scheduler.json](transpiler/examples/clinica_lab_scheduler.json).

---

## Camada de Segurança (PII)

O `instructions` do agente gerado exige mascaramento via [Microsoft Presidio](https://microsoft.github.io/presidio/) antes de qualquer chamada ao LLM ou persistência. Configuração no `schema.json`:

```json
"guardrails": {
  "pii_masking": {
    "enabled": true,
    "entities": ["PERSON","BR_CPF","BR_RG","PHONE_NUMBER","EMAIL_ADDRESS","MEDICAL_LICENSE"],
    "strategy": "replace"
  }
}
```

### Entidades suportadas (defaults)

| Entidade | Exemplo |
|---|---|
| `PERSON` | Nome do paciente ou médico |
| `BR_CPF` | `123.456.789-00` |
| `BR_RG` | `12.345.678-9` |
| `PHONE_NUMBER` | `(11) 99999-9999` |
| `EMAIL_ADDRESS` | `paciente@email.com` |
| `MEDICAL_LICENSE` | CRM do médico solicitante |

### Estratégias

| Estratégia | Saída | Uso |
|---|---|---|
| `replace` (padrão) | `[PERSON]` | Legível e auditável |
| `redact` | *(vazio)* | Remove completamente |
| `hash` | `a3f2c1...` | Rastrear sem expor |
| `mask` | `***` | Logs e exibição na CLI |

### `on_pii_detected`

- `abort` — interrompe o fluxo com `fallback_message` (default restritivo recomendado)
- `warn` — segue o fluxo mas marca o evento
- `skip` — suprime o dado e continua

---

## Estrutura do Repositório

```
auto-adk-agente/
│
├── transpiler/                          ← projeto do transpilador
│   ├── main.py                          ← CLI interativo (wrapper de transpiler.cli)
│   ├── requirements.txt
│   ├── config/
│   │   ├── models.yaml                  ← provider/modelo por agente do pipeline
│   │   └── loader.py                    ← carrega YAML → dataclass tipada
│   ├── examples/
│   │   ├── clinica_lab_scheduler.json   ← spec de referência
│   │   └── exames_images/               ← imagens de teste
│   ├── output/                          ← agentes gerados
│   │   ├── clinica_lab_scheduler/       (v2 — atual, single-file)
│   │   └── clinica_lab_scheduler_v1/    (v1 — referência, modular)
│   └── transpiler/                      ← pacote Python do pipeline
│       ├── cli.py                       ← entrada programática + exit codes
│       ├── pipeline.py                  ← build_pipeline → SequentialAgent raiz
│       ├── errors.py                    ← exceções mapeadas a exit codes
│       ├── state_keys.py                ← constantes dos keys de session.state
│       ├── schemas/
│       │   ├── spec.py                  ← AgentSpec (Pydantic do schema.json)
│       │   └── artifacts.py             ← artefatos intermediários do pipeline
│       ├── stages/
│       │   ├── _base.py                 ← DeterministicStage (BaseAgent wrapper)
│       │   ├── preflight.py             ← Stage 1+2
│       │   ├── tool_discovery.py        ← Stage 3 (MCP SSE + OpenAPI probe)
│       │   ├── feasibility.py           ← Stage 4 (LlmAgent + gate)
│       │   ├── flow_synth.py            ← Stage 5 (LlmAgent + gate)
│       │   ├── code_gen.py              ← Stage 6 (LlmAgent + lint + collect)
│       │   ├── reviewer.py              ← Stage 7 (LlmAgent + escalate gate)
│       │   ├── writer.py                ← Stage 8 (escrita atômica)
│       │   └── _parse.py                ← parse_strict_json helper
│       ├── llm/factory.py               ← resolve_model + build_llm_agent
│       ├── prompts/                     ← prompts por agente (markdown)
│       │   ├── feasibility.md
│       │   ├── flow_synth.md
│       │   ├── code_gen.md
│       │   └── reviewer.md
│       └── observability/
│           ├── meta.py                  ← MetaCollector → transpiler_meta.json
│           ├── callbacks.py             ← tokens via callbacks ADK
│           └── console.py               ← logs de stage em runtime
│
├── mcp_servers/
│   ├── ocr/                             ← MCP SSE de OCR
│   └── rag/                             ← MCP SSE de RAG (≥100 exames)
│
├── scheduling_api/                      ← FastAPI de agendamento
│
├── docs_prints/
│   └── transpilador_agentes.svg         ← imagem do pipeline (referenciada acima)
│
├── docker-compose.yml                   ← OCR + RAG + scheduling-api
├── Documentation.md                     ← este arquivo
├── agent_spec_guide.md                  ← referência completa do schema.json
├── DESAFIO_SENIOR_IA.pdf
└── README.md
```

---

## Pré-requisitos

- **Docker** >= 24.0 e **Docker Compose** >= 2.20
- **Python** 3.11 (recomendado pela compatibilidade com `google-adk` e `presidio`)
- **`GOOGLE_API_KEY`** — obrigatória
- **`ANTHROPIC_API_KEY`** — obrigatória com o `models.yaml` default (CodeGenerator + Reviewer em Claude). Se ausente, ajuste `models.yaml` para apontar tudo para `google` ou deixe os fallbacks ativos.

---

## Rodando o Transpilador

```bash
# 1. Sobe a infra (OCR, RAG, scheduling-api)
docker compose up --build

# 2. Modo interativo
cd transpiler
python main.py
# → pergunta spec, output dir, coleta segredos das tools via getpass, roda pipeline

# Modo CLI direto (para CI / scripting)
python -m transpiler --schema examples/clinica_lab_scheduler.json --output ./output
```

### Exit codes

| Code | Significado |
|---|---|
| 0 | Sucesso |
| 1 | Erro inesperado (`TranspilerError` genérico) |
| 2 | `SchemaValidationError` (Stage 1+2) |
| 3 | `FeasibilityRejected` (Stage 4) |
| 4 | `ToolProbeError` (Stage 3 — MCP/REST inalcançável) |
| 5 | `MaxIterationsReached` (Stage 7 — output ainda gravado) |
| 130 | Interrompido pelo usuário |

### Saída

```
<output>/<agent_name>/
├── agente.py              ← código ADK executável (single-file)
├── requirements.txt       ← deps (baseline: google-adk, python-dotenv, google-genai + extras)
├── .env.example           ← env vars declaradas pelo CodeGenerator
├── README.md              ← overview + setup + tools + flow + guardrails
└── transpiler_meta.json   ← observabilidade consolidada
```

---

## Escolhas de Design — Resumo

### Arquiteturais

- **Meta-uso do ADK.** O transpilador orquestra seus próprios 8 stages usando `SequentialAgent` + `LoopAgent` — o mesmo framework que os agentes gerados consomem. Prova de domínio + suite de teste viva do ADK.
- **Determinismo como backbone, LLM como feature.** 4 de 8 stages não são LLM; isso reduz superfície de alucinação e torna a pipeline reproduzível (mesmo schema → mesmas validações/probes).
- **Tool discovery bloqueante.** Evita o pior caso: agente gerado e revisado em cima de infra que não existe. `ToolProbeError` antes de qualquer token gasto.
- **Feasibility gate antes da geração.** Gasta uma chamada LLM curta para vetar specs impossíveis (ex: pede OCR mas nenhuma tool expõe essa capability) — barato comparado a gerar, revisar e descartar.
- **Self-repair em 2 camadas.** (1) lint estático de padrões proibidos do `google-adk` + `ast.parse` no `CodeGenerationCollect`; (2) Reviewer LLM com o syntax_error injetado e `ReviewerGate` que força rejeição se ainda houver erro. Máx. 3 iterações.
- **Escrita atômica.** `WriterStage` usa `tempfile.TemporaryDirectory` + `shutil.move` — output parcial nunca contamina o destino.
- **Segredos fora do contexto LLM.** Tools com `auth.value_env` são resolvidas por `os.environ` no runtime do agente gerado; o segredo nunca entra no prompt do transpilador.

### Multi-provider LLM

- **Gemini 2.5 Pro** em stages de julgamento estruturado (FeasibilityAnalyst, FlowSynthesizer).
- **Claude Sonnet 4.6** em stages de código (CodeGenerator, Reviewer).
- **Fallback Gemini** em CodeGenerator/Reviewer — projeto continua executável sem `ANTHROPIC_API_KEY`.
- Seleção em [transpiler/config/models.yaml](transpiler/config/models.yaml); `transpiler_meta.json` registra provider/modelo/tokens por stage.

### Output

- **Single-file (`agente.py`)** pelo custo em tokens da v1 modular.
- **Baseline mínima em `requirements.txt`** (`google-adk`, `python-dotenv`, `google-genai`) mesclada com extras declarados pelo CodeGenerator.
- **`README.md` do agente composto deterministicamente** (Writer + spec + verbal_flow) — não depende do LLM preencher boilerplate.

---

## Pontos de Melhoria para Próximas Versões

- **Homologar versões + injetar docs oficiais no contexto.** Fixar `google-adk` / `anthropic` / `google-genai` / `presidio-*` e adicionar a documentação como contexto dos agentes geradores — reduz alucinações de API.
- **Cache de geração por `spec_hash`.** Estrutura já preparada no `MetaCollector`; o curto-circuito a partir do hash ainda não está ativo.
- **Modo `--modular` / `--tdd`.** Reativar a abordagem da v1 como opção cara e opcional para projetos maiores.
- **Schema mais rico.** Toggle de probe obrigatório vs. best-effort; seleção de output (single vs. modular); retries/timeouts por tool.
- **Suite de testes do próprio transpilador.** Observabilidade está boa; falta cobrir cada stage com unit + integração para travar regressão de prompt.
- **Flags de CLI.** `--fast` (pula Reviewer), `--dry-run` (só Preflight + ToolDiscovery), `--provider` (override global).

---

## Referências

- [Google ADK](https://google.github.io/adk-docs/)
- [Google ADK — Workflow Agents (Sequential, Loop, Parallel)](https://google.github.io/adk-docs/agents/workflow-agents/)
- [Google ADK — MCPToolset + SseServerParams](https://google.github.io/adk-docs/tools/mcp-tools/)
- [Google ADK — LiteLlm (multi-provider)](https://google.github.io/adk-docs/agents/models/)
- [Anthropic Claude — Messages API](https://docs.anthropic.com/)
- [Model Context Protocol — Especificação](https://modelcontextprotocol.io/)
- [Microsoft Presidio](https://microsoft.github.io/presidio/)
- [FastAPI](https://fastapi.tiangolo.com/)

---

## Glossário

| Termo | Definição |
|---|---|
| **ADK** | Google Agent Development Kit — framework para construir agentes LLM |
| **MCP** | Model Context Protocol — protocolo padrão para expor ferramentas a agentes LLM |
| **SSE** | Server-Sent Events — transporte HTTP unidirecional usado pelo MCP |
| **RAG** | Retrieval-Augmented Generation — recupera contexto de uma base e injeta no prompt |
| **PII** | Personally Identifiable Information — dados pessoais sensíveis |
| **Transpilador** | Converte uma representação de alto nível (JSON) em código executável (Python ADK) |
| **Guardrail** | Camada de proteção que valida ou transforma dados antes/depois do LLM |
| **Stage** | Um nó do `SequentialAgent` raiz — determinístico (`DeterministicStage`) ou `LlmAgent` |
