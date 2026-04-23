# Guia de Especificação de Agentes — Transpilador ADK

Este documento descreve como preencher corretamente o JSON de especificação de agentes para o transpilador. Cada campo é explicado com suas opções, valores padrão e boas práticas.

---

## Estrutura Raiz

```json
{
    "transpiler_version": "1.0.0",
    "agent_name": "lab_scheduler",
    "model": "gemini-2.0-flash",
    "description": "...",
    "instructions": "...",
    "input": { ... },
    "tools": [ ... ],
    "output": { ... },
    "guardrails": { ... },
    "error_handling": { ... }
}
```

| Campo | Tipo | Obrigatório | Default |
|---|---|---|---|
| `transpiler_version` | `string` | ✅ | — |
| `agent_name` | `string` | ✅ | — |
| `model` | `string` | ❌ | Auto |
| `description` | `string` | ❌ | `""` |
| `instructions` | `string` | ✅ | — |
| `input` | `object` | ✅ | — |
| `tools` | `array` | ❌ | [] |
| `output` | `object` | ❌ | `{ "format": "text" }` |
| `guardrails` | `object` | ❌ | `{}` |
| `error_handling` | `object` | ❌ | valores padrão por campo |

---

## `transpiler_version`

Indica a versão do schema JSON que o transpilador deve usar para interpretar este arquivo. Versões diferentes podem ter campos e comportamentos distintos.

```json
"transpiler_version": "1.0.0"
```

> ⚠️ **Boa prática:** sempre declare explicitamente. Garante compatibilidade retroativa quando o schema evoluir.

**Versões disponíveis:**

| Versão | Descrição |
|---|---|
| `1.0.0` | Versão inicial — suporte a `sequential`, `parallel` e `loop` |

---

## `agent_name`

Identificador único do agente. Usado como nome da classe e do arquivo Python gerado.

```json
"agent_name": "lab_scheduler"
```

> ⚠️ **Boa prática:** use `snake_case`, sem espaços ou caracteres especiais. O transpilador converte para `LabSchedulerAgent` na classe gerada.

---

## `model`

Modelo LLM que o agente utilizará. Deve ser um identificador válido da API do Google.

```json
"model": "gemini-2.0-flash"
```

**Opções disponíveis:**

| Valor | Uso recomendado |
|---|---|
| `gemini-2.0-flash` | Tarefas rápidas, alto volume, uso padrão |
| `gemini-2.0-flash-lite` | Tarefas simples, menor custo |
| `gemini-2.5-pro` | Tarefas complexas, raciocínio avançado |

> ⚠️ **Boa prática:** prefira `gemini-2.0-flash` para agentes de produção com ferramentas. Reserve modelos `pro` para agentes com lógica de raciocínio muito complexa.

---

## `description`

Descrição humana do agente. Não afeta o comportamento — serve para documentação e logs.

```json
"description": "Agente CLI para agendamento de exames via pedido médico"
```

---

## `instructions`

**O campo mais importante do agente.** Define o comportamento, tom, restrições e responsabilidades do agente. Equivale ao `system prompt`.

```json
"instructions": "Você é um assistente de agendamento laboratorial. Extraia os exames do pedido médico, busque os códigos na base e confirme o agendamento. Nunca invente códigos de exames. Se não encontrar um exame na base, informe o usuário e prossiga com os demais."
```

**Boas práticas:**
- Seja específico sobre o que o agente **deve** e **não deve** fazer
- Declare o comportamento esperado para casos de erro ("se não encontrar X, faça Y")
- Evite instruções vagas como "seja útil" — prefira "sempre confirme o agendamento antes de encerrar"
- Para agentes com múltiplas ferramentas, especifique a ordem esperada de uso

---

## `input`

Define o tipo e as restrições do dado de entrada do agente.

```json
"input": {
    "type": "image",
    "formats": ["jpeg", "png", "pdf"],
    "max_size_mb": 10,
}
```

| Campo | Tipo | Default | Descrição |
|---|---|---|---|
| `type` | `string` | `"text"` | Tipo do input |
| `formats` | `array` | `[]` | Formatos aceitos (para `image` e `file`) |
| `max_size_mb` | `number` | `5` | Tamanho máximo em MB |

**Tipos de input disponíveis:**

| Valor | Descrição |
|---|---|
| `text` | Texto livre digitado pelo usuário |
| `image` | Imagem (jpeg, png, webp, pdf) |
| `file` | Arquivo genérico |
| `multimodal` | Combinação de texto e imagem |

---

## `tools`

Lista de ferramentas disponíveis para o agente. Cada tool tem um `protocol` que define sua estrutura.

### Protocol: `mcp_sse`

Ferramenta conectada via Model Context Protocol com transporte Server-Sent Events.

```json
{
    "protocol": "mcp_sse",
    "name": "ocr_tool",
    "url": "http://mcp-ocr:8001",
    "description": "Extrai texto de imagens de pedidos médicos via OCR",
    "auth": {
        "type": "none"
    },
    "connection": {
        "sse_endpoint": "/sse",
        "messages_endpoint": "/messages",
        "timeout_seconds": 30,
        "reconnect": true
    }
}
```

| Campo | Obrigatório | Default | Descrição |
|---|---|---|---|
| `name` | ✅ | — | Identificador da tool no agente |
| `url` | ✅ | — | URL base do servidor MCP |
| `description` | ✅ | — | Descrição usada pelo LLM para decidir quando usar a tool |
| `auth` | ❌ | `{ "type": "none" }` | Configuração de autenticação |
| `connection.sse_endpoint` | ❌ | `"/sse"` | Rota do stream SSE |
| `connection.messages_endpoint` | ❌ | `"/messages"` | Rota para envio de chamadas |
| `connection.timeout_seconds` | ❌ | `30` | Timeout de conexão |
| `connection.reconnect` | ❌ | `true` | Reconexão automática |

> ⚠️ **Boa prática:** a `description` da tool é lida pelo LLM para decidir quando chamá-la. Seja preciso — descreva o **que ela faz** e **quando deve ser usada**.

**Opções de autenticação para `mcp_sse`:**

```json
// Sem autenticação (redes internas / Docker)
"auth": { "type": "none" }

// API Key no header
"auth": {
    "type": "api_key",
    "header": "X-API-Key",
    "value_env": "NOME_DA_ENV_VAR"
}

// Bearer Token (OAuth / JWT)
"auth": {
    "type": "bearer",
    "value_env": "NOME_DA_ENV_VAR"
}
```

> ⚠️ **Boa prática:** **nunca** coloque credenciais diretamente no JSON. Use sempre `value_env` apontando para uma variável de ambiente.

---

### Protocol: `rest`

Ferramenta que consome uma API REST convencional.

```json
{
    "protocol": "rest",
    "name": "schedule_api",
    "url": "http://api:8000",
    "description": "Agenda exames laboratoriais e retorna o ID do agendamento",
    "openapi_schema": "http://api:8000/openapi.json",
    "auth": {
        "type": "api_key",
        "header": "X-API-Key",
        "value_env": "SCHEDULE_API_KEY"
    }
}
```

| Campo | Obrigatório | Default | Descrição |
|---|---|---|---|
| `name` | ✅ | — | Identificador da tool |
| `url` | ✅ | — | URL base da API |
| `description` | ✅ | — | Descrição para o LLM |
| `openapi_schema` | ❌ | `null` | URL do `/openapi.json` para geração automática de tools |
| `endpoints` | ❌ | `[]` | Declaração manual de endpoints (alternativa ao `openapi_schema`) |
| `auth` | ❌ | `{ "type": "none" }` | Configuração de autenticação |

**Quando usar `openapi_schema` vs `endpoints`:**

| Cenário | Recomendação |
|---|---|
| API com Swagger disponível em tempo de transpilação | `openapi_schema` |
| API externa sem schema público | `endpoints` (manual) |
| API interna Docker sem acesso externo | `endpoints` (manual) |

**Declaração manual de endpoints:**

```json
"endpoints": [
    {
        "name": "create_appointment",
        "method": "POST",
        "path": "/appointments",
        "description": "Agenda um ou mais exames",
        "body": {
            "exams": "list[str]",
            "exam_codes": "list[str]"
        }
    },
    {
        "name": "get_appointment",
        "method": "GET",
        "path": "/appointments/{id}",
        "description": "Consulta o status de um agendamento"
    }
]
```

---

## `output`

Define o formato e a exibição da resposta final do agente.

```json
"output": {
    "format": "structured",
    "schema": {
        "scheduled_exams": "list[object]",
        "appointment_id": "str",
        "status": "str"
    },
    "display": "cli_table"
}
```

| Campo `format` | Descrição |
|---|---|
| `text` | Resposta em texto livre (default) |
| `structured` | Força o modelo a responder em JSON conforme `schema` |
| `markdown` | Resposta formatada em Markdown |

| Campo `display` | Descrição |
|---|---|
| `raw` | Exibe o output sem formatação (default) |
| `cli_table` | Formata como tabela no terminal |
| `pretty_json` | Exibe JSON com indentação |

> ⚠️ **Boa prática:** sempre use `format: structured` com um `schema` definido quando o output alimentar outro sistema (API, banco de dados, etc). Resposta em texto livre é não-determinística e difícil de parsear.

---

## `guardrails`

Camadas de proteção aplicadas antes ou depois das chamadas ao LLM.

### `pii_masking`

Detecta e anonimiza dados pessoais sensíveis extraídos antes de enviá-los ao modelo.

Apenas o campo `enabled` é obrigatório. Quando os demais campos forem omitidos, o transpilador aplica um conjunto de defaults conservadores — cobrindo as entidades mais comuns e usando a estratégia mais segura.

```json
// Mínimo válido — transpilador preenche entities e strategy automaticamente
"guardrails": {
    "pii_masking": {
        "enabled": true
    }
}

// Completo — controle total sobre quais entidades e como mascarar
"guardrails": {
    "pii_masking": {
        "enabled": true,
        "entities": ["PERSON", "BR_CPF", "PHONE_NUMBER", "EMAIL_ADDRESS"],
        "strategy": "replace"
    }
}
```

**Campos do `pii_masking`:**

| Campo | Obrigatório | Default | Descrição |
|---|---|---|---|
| `enabled` | ✅ | — | Ativa ou desativa o guardrail |
| `entities` | ❌ | `["PERSON", "BR_CPF", "BR_RG", "PHONE_NUMBER", "EMAIL_ADDRESS", "MEDICAL_LICENSE"]` | Entidades a detectar |
| `strategy` | ❌ | `"replace"` | Como substituir os dados detectados |

**Entidades disponíveis:**

| Entidade | Descrição |
|---|---|
| `PERSON` | Nomes de pessoas |
| `BR_CPF` | CPF brasileiro |
| `BR_RG` | RG brasileiro |
| `PHONE_NUMBER` | Números de telefone |
| `EMAIL_ADDRESS` | Endereços de e-mail |
| `LOCATION` | Endereços e localizações |
| `DATE_TIME` | Datas e horários |
| `MEDICAL_LICENSE` | Números de registro médico (CRM) |

**Estratégias de anonimização:**

| Estratégia | Exemplo de saída | Uso |
|---|---|---|
| `replace` | `[PERSON]` | Padrão — legível e auditável |
| `redact` | ` ` | Remove completamente o valor |
| `hash` | `a3f2c1...` | Quando precisa rastrear sem expor |
| `mask` | `***` | Visual, para logs e CLI |

> ⚠️ **Boa prática:** o `pii_masking` deve ser a **primeira step** do fluxo após o OCR, antes de qualquer chamada ao LLM ou persistência de dados. Configure `on_pii_detected` no `error_handling` para definir o comportamento quando dados sensíveis forem encontrados.

---

## `error_handling`

Define o comportamento do agente diante de falhas.

```json
"error_handling": {
    "max_retries": 3,
    "retry_on": ["tool_timeout", "llm_error"],
    "fallback_message": "Não foi possível processar o pedido. Tente novamente.",
    "on_pii_detected": "abort"
}
```

| Campo | Tipo | Default | Descrição |
|---|---|---|---|
| `max_retries` | `number` | `3` | Tentativas antes de falhar |
| `retry_on` | `array` | `["tool_timeout"]` | Tipos de erro que acionam retry |
| `fallback_message` | `string` | `"Erro interno."` | Mensagem exibida ao usuário em caso de falha total |
| `on_pii_detected` | `string` | `"abort"` | Ação quando o guardrail de PII detecta dados sensíveis |

**Opções para `retry_on`:**

| Valor | Descrição |
|---|---|
| `tool_timeout` | Timeout na conexão com uma tool |
| `llm_error` | Erro retornado pelo modelo |
| `tool_error` | Erro retornado por uma tool específica |
| `parse_error` | Falha ao parsear o output do modelo |

**Opções para `on_pii_detected`:**

| Valor | Comportamento |
|---|---|
| `abort` | Interrompe o fluxo e exibe `fallback_message` |
| `warn` | Loga o aviso e continua com o dado mascarado |
| `skip` | Descarta o item com PII e continua |

---

## JSON de Referência Completo

```json
{
    "transpiler_version": "1.0.0",
    "agent_name": "lab_scheduler",
    "model": "gemini-2.0-flash",
    "description": "Agente CLI para agendamento de exames via pedido médico",
    "instructions": "Você é um assistente de agendamento laboratorial. Extraia os exames do pedido médico, busque os códigos na base e confirme o agendamento. Nunca invente códigos de exames. Se não encontrar um exame na base, informe o usuário e prossiga com os demais.",

    "input": {
        "type": "image",
        "formats": ["jpeg", "png", "pdf"],
        "max_size_mb": 10,
        "required": true
    },

    "tools": [
        {
            "protocol": "mcp_sse",
            "name": "ocr_tool",
            "url": "http://mcp-ocr:8001",
            "description": "Extrai texto de imagens de pedidos médicos via OCR",
            "auth": { "type": "none" },
            "connection": {
                "sse_endpoint": "/sse",
                "messages_endpoint": "/messages",
                "timeout_seconds": 30,
                "reconnect": true
            }
        },
        {
            "protocol": "mcp_sse",
            "name": "rag_tool",
            "url": "http://mcp-rag:8002",
            "description": "Busca códigos de exames numa base vetorial por nome",
            "auth": {
                "type": "api_key",
                "header": "X-API-Key",
                "value_env": "RAG_MCP_API_KEY"
            },
            "connection": {
                "sse_endpoint": "/sse",
                "messages_endpoint": "/messages",
                "timeout_seconds": 30,
                "reconnect": true
            }
        },
        {
            "protocol": "rest",
            "name": "schedule_api",
            "url": "http://api:8000",
            "description": "Agenda exames laboratoriais e retorna o ID do agendamento",
            "openapi_schema": "http://api:8000/openapi.json",
            "auth": {
                "type": "api_key",
                "header": "X-API-Key",
                "value_env": "SCHEDULE_API_KEY"
            }
        }
    ],
    "output": {
        "format": "structured",
        "schema": {
            "scheduled_exams": "list[object]",
            "appointment_id": "str",
            "status": "str"
        },
        "display": "cli_table"
    },

    "guardrails": {
        "pii_masking": {
            "enabled": true
            // entities default: ["PERSON", "BR_CPF", "BR_RG", "PHONE_NUMBER", "EMAIL_ADDRESS", "MEDICAL_LICENSE"]
            // strategy default: "replace"
        }
    },

    "error_handling": {
        "max_retries": 3,
        "retry_on": ["tool_timeout", "llm_error"],
        "fallback_message": "Não foi possível processar o pedido. Tente novamente.",
        "on_pii_detected": "abort"
    }
}
```