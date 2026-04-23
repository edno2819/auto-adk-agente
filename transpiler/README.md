# Transpilador ADK — Desafio Técnico Sênior de IA

> Transpilador que converte uma especificação JSON em código Python executável usando o **Google ADK**.

## Visão Geral

O **Transpilador ADK** recebe um JSON descrevendo as propriedades de um agente (modelo, ferramentas, fluxo de orquestração, guardrails) e gera automaticamente um projeto Python válido e executável que instancia agentes usando exclusivamente o [Google ADK](https://google.github.io/adk-docs/).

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
            ...
            LoopAgent(          # self-repair (max 2 tentativas)
                CodeGenerator(),
                gate=ast_parse_ok,
            )
        ),
        Reviewer(),             # LlmAgent — checklist de qualidade
    ],
)
```

O cliente LLM é abstraído em uma interface `LLMClient` com implementações para **Gemini** e **Claude** — ver [Suporte Multi-Provider LLM](#suporte-multi-provider-llm).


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

### Princípio de design

- **Determinismo onde possível.** Validação de schema, resolução de defaults, probe de conectividade e validação semântica são determinísticos — sem LLM.
- **LLM onde agrega valor.** Design de casos de uso, geração de código/testes e revisão crítica usam LLM com prompts especializados.
- **Self-repair na geração.** Código que falha em `ast.parse` é regenerado com o traceback no contexto (máx. 2 tentativas) usando `LoopAgent` do ADK.
- **Bloqueios explícitos vs. advisory.** Probe de tools bloqueia (evita gerar código para infra offline). Adequacy check e Reviewer emitem relatórios, mas só bloqueiam em red flags críticos.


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

## Pré-requisitos

- **Docker** >= 24.0 e **Docker Compose** >= 2.20
- **Python** 3.12 (fixo para compatibilidade com Google ADK e Presidio)
- Chave de API do Google (Gemini) e Anthropc — necessária para rodar o agente
- Chave de API da Antropick — necessária para rodar o agente

---

## Iniciando o Ambiente

### 1. Configure as variáveis de ambiente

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
| `guardrails` | ❌ | Camadas de segurança (PII masking) |
| `error_handling` | ❌ | Retries, fallbacks e ação ao detectar PII |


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
- **Transparência**: `transpiler_meta.json` registra qual provider/modelo gerou cada arquivo e .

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


### Comandos — Transpilador

```bash
```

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
