# Desafio Sênior de IA — Transpilador ADK

Transpilador que converte uma especificação JSON de agente em código Python executável usando o [Google ADK](https://google.github.io/adk-docs/), junto com a infraestrutura (MCP OCR, MCP RAG, API FastAPI de agendamento) necessária para executar o caso de uso proposto no desafio: **agendamento de exames a partir de uma imagem de pedido médico**.

> **Documentação técnica completa** (arquitetura, pipeline multi-agente, decisões de design, plano de execução): [Documentation.md](Documentation.md).

---

## Sumário

- [Desafio Sênior de IA — Transpilador ADK](#desafio-sênior-de-ia--transpilador-adk)
  - [Sumário](#sumário)
  - [Sobre esta versão](#sobre-esta-versão)
  - [Pré-requisitos](#pré-requisitos)
  - [Setup do ambiente](#setup-do-ambiente)
    - [1. Clone o repositório e configure as variáveis de ambiente](#1-clone-o-repositório-e-configure-as-variáveis-de-ambiente)
    - [2. Python (para rodar o transpilador e/ou o agente gerado localmente)](#2-python-para-rodar-o-transpilador-eou-o-agente-gerado-localmente)
    - [3. Docker Compose — sobe a infraestrutura do caso de uso](#3-docker-compose--sobe-a-infraestrutura-do-caso-de-uso)
  - [Executando o transpilador](#executando-o-transpilador)
  - [Executando o agente gerado](#executando-o-agente-gerado)
  - [Estrutura do repositório](#estrutura-do-repositório)
  - [Pontos de melhoria para próximas versões](#pontos-de-melhoria-para-próximas-versões)
  - [Referências](#referências)

---

## Sobre esta versão

Esta é a **segunda versão do transpilador**. Ela foi simplificada para gerar um **único arquivo Python** (`agente.py`) por agente, em vez da estrutura modular completa da v1.

**Por quê?** A v1 gerava projetos seguindo uma estrutura padrão de pastas por módulo (tools/, flow/, guardrails/, config/, tests/) e aplicava TDD dirigindo o código pelos testes gerados antes. Funcionou, mas o custo em tokens era alto demais para um desafio técnico (estou apertado) — cada geração consumia uma quantidade significativa de chamadas ao LLM apenas para montar o scaffolding e iterar sobre testes antes de produzir código útil. Gerava um agente mais completo, porém com mais frequência era preciso fazer alguns ajustes a mais para fazer tudo funcionar.

A v2 mantém o mesmo pipeline multi-agente de validação, design e revisão descrito em [Documentation.md](Documentation.md), mas consolida a saída em um único arquivo. Isso barateia a iteração durante o teste e ainda entrega um agente executável com todas as tools e guardrails configurados e mais fácil e simples de validar.

---

## Pré-requisitos

- **Docker** >= 24.0 e **Docker Compose** >= 2.20
- **Python** 3.11 (recomendado pela compatibilidade com `google-adk` e `presidio`)
- Pelo menos uma chave de API de LLM:
  - `ANTHROPIC_API_KEY` (Claude — default do transpilador)
  - `GOOGLE_API_KEY` (Gemini — fallback e default do agente gerado)

---

## Setup do ambiente

### 1. Clone o repositório e configure as variáveis de ambiente

```bash
git clone <repo-url>
cd auto-adk-agente

# Cada serviço tem seu próprio .env — copie os .env.example e preencha as chaves
cp scheduling_api/.env.example scheduling_api/.env
cp mcp_servers/ocr/.env.example mcp_servers/ocr/.env
cp mcp_servers/rag/.env.example mcp_servers/rag/.env
```

### 2. Python (para rodar o transpilador e/ou o agente gerado localmente)

```bash
python3.11 -m venv .venv
source .venv/bin/activate

pip install -r transpiler/requirements.txt
```

### 3. Docker Compose — sobe a infraestrutura do caso de uso

```bash
docker compose up --build
```

Isso inicializa três serviços em uma rede compartilhada (`adk-net`):

| Serviço | Porta | Descrição |
|---|---|---|
| `scheduling-api` | `8000` | API FastAPI de agendamento (Swagger em `/docs`) |
| `mcp-ocr` | `8001` | Servidor MCP-SSE de OCR |
| `mcp-rag` | `8002` | Servidor MCP-SSE de RAG (base vetorial de exames) |

Verifique que tudo subiu:

```bash
curl http://localhost:8000/health
curl http://localhost:8001/health
curl http://localhost:8002/health
```

---

## Executando o transpilador

Com o Docker Compose no ar (o `ToolProber` precisa dos MCPs para fazer o probe de conectividade), rode:

```bash
cd transpiler
python main.py examples/clinica_lab_scheduler.json
```

A saída é gerada em `transpiler/output/<agent_name>/` com:

- `agente.py` — agente ADK executável
- `requirements.txt` — dependências mínimas
- `README.md` — instruções específicas do agente gerado
- `transpiler_meta.json` — metadados da geração (hash da spec, tokens consumidos por agente do pipeline, provider/modelo usado)

---

## Executando o agente gerado

Com os serviços Docker no ar:

```bash
cd transpiler/output/clinica_lab_scheduler

# Instala as dependências do agente
pip install -r requirements.txt

# Baixa os modelos de linguagem do spaCy usados pelo Presidio (PII masking)
python -m spacy download pt_core_news_sm
python -m spacy download en_core_web_sm

# Executa o agente com uma imagem de teste incluída no repo
python agente.py ./transpiler/examples/exames_images/HEM001.png
```

O agente vai:

1. Carregar a imagem do pedido médico
2. Chamar o MCP-OCR para extrair o texto
3. Aplicar PII masking (Presidio) — antes de qualquer envio ao LLM
4. Consultar o MCP-RAG para obter os códigos oficiais de cada exame identificado
5. Chamar a API FastAPI de agendamento
6. Imprimir no terminal uma tabela com os exames, códigos e o ID de confirmação do agendamento

> Há algumas imagens de teste disponível em [transpiler/examples/exames_images/HEM002.png](transpiler/examples/exames_images/HEM002.png).

---

## Estrutura do repositório

```
auto-adk-agente/
├── transpiler/                    ← transpilador (pipeline multi-agente ADK)
│   ├── main.py                    ← CLI
│   ├── transpiler/                ← código do pipeline
│   ├── config/models.yaml         ← seleção de provider/modelo por agente
│   ├── examples/                  ← specs JSON de exemplo + imagens de teste
│   └── output/                    ← agentes gerados
│       ├── clinica_lab_scheduler/       (v2 — atual)
│       └── clinica_lab_scheduler_v1/    (v1 — referência)
│
├── mcp_servers/
│   ├── ocr/                       ← MCP SSE de OCR
│   └── rag/                       ← MCP SSE de RAG (≥100 exames fictícios)
│
├── scheduling_api/                ← API FastAPI de agendamento
│
├── docker-compose.yml
├── Documentation.md               ← documentação técnica completa
├── DESAFIO_SENIOR_IA.pdf
└── README.md
```

---

## Metodologia de desenvolvimento com IA

O projeto foi construído de forma deliberada em **três fases**, cada uma com um papel distinto para a IA:

### 1. Exploração — conversação e discussão de arquitetura

Antes de qualquer linha de código, dediquei rodadas de conversação com a IA focadas puramente em **entender o problema**:

- Leitura crítica do PDF do desafio, extraindo requisitos explícitos e implícitos.
- Discussão de alternativas arquiteturais (orquestração sequencial vs. multi-agente, transpilador como template engine vs. como pipeline de agentes, geração arquivo-único vs. estrutura modular).
- Levantamento dos campos que o `schema.json` do agente precisaria cobrir (tools, flow, guardrails, error_handling, input/output) e os trade-offs entre ser restritivo ou extensível.
- Identificação de pontos sensíveis: onde determinismo agrega valor (validação, probe de conectividade) vs. onde o LLM é indispensável (design de casos de uso, geração de código, revisão).

Nessa fase a IA atuou como **interlocutora de arquitetura**, não como executora. O objetivo era sair com um modelo mental claro antes de decidir o que construir.

### 2. Consolidação — definição de escopo e plano de ação

Com o entendimento amadurecido, isolei o que considero **indispensável** para o projeto (pipeline multi-agente usando o próprio ADK, PII masking antes de qualquer LLM call, probe de tools bloqueante, multi-provider LLM) e produzi dois artefatos de referência:

- Uma **descrição geral do projeto** com a arquitetura em alto nível — hoje consolidada em [Documentation.md](Documentation.md).
- Um **plano de execução em etapas incrementais** (Etapas 0 a 11 em [Documentation.md](Documentation.md#plano-de-execução)), cada uma com critérios de aceitação objetivos. Isso tornou cada etapa auto-contida — uma unidade de trabalho que podia entrar como prompt numa sessão sem depender de contexto externo.

Essa fase foi conduzida por mim com a IA validando consistência, identificando lacunas e propondo alternativas — mas a autoria das decisões ficou comigo.

### 3. Execução — plan mode por etapa, com revisão antes da codificação

Com o plano em mão, executei etapa por etapa usando o Claude Code em **plan mode**. O fluxo de cada etapa foi:

1. **Abrir a etapa como prompt** — título, escopo e critérios de aceitação diretamente do plano.
2. **Plan mode primeiro** — o Claude propõe um plano de implementação detalhado (arquivos a tocar, ordem das mudanças, pontos de atenção). Nenhuma escrita de código acontece nesse momento.
3. **Revisão e ajuste** — leio o plano, questiono decisões que parecem frágeis, peço alternativas quando o caminho proposto destoa do que havia planejado, e só então aprovo.
4. **Codificação guiada** — o Claude implementa dentro do plano aprovado; qualquer desvio relevante encontrado durante a implementação volta para discussão antes de seguir.
5. **Validação** — rodo o critério de aceitação da etapa (teste, execução manual, probe) antes de fechar.

O plan mode foi o controle mais importante do processo. Ele força uma **pausa obrigatória entre decisão e escrita**, dando espaço para corrigir rumo antes que o código exista — o que é substancialmente mais barato do que revisar depois. Também alinha expectativas: o plano aprovado vira um contrato da sessão.

---

## Pontos de melhoria para próximas versões

- **Homologação de versões.** Fixar versões estáveis de Python e das libs principais (`google-adk`, `anthropic`, `google-genai`, `presidio-*`) e **adicionar a documentação oficial como contexto** dos agentes geradores — isso reduz alucinações de API (imports inexistentes, assinaturas antigas) que hoje dependem exclusivamente do conhecimento interno do modelo.
- **Mais parâmetros no schema JSON.** Enriquecer o `schema.json` com opções como:
  - toggle para repassar ou não variáveis de ambiente específicas ao agente gerado
  - toggle para tornar o probe de tools em tempo real (`ToolProber`) obrigatório ou opcional
  - seleção de estratégia de output (arquivo único vs. estrutura modular — reaproveitando a v1)
  - configuração granular de retries/timeouts por tool
- **Cache efetivo de geração.** O `spec_hash` já está registrado em `transpiler_meta.json`, mas o curto-circuito de geração a partir do cache ainda não está ativo — é economia imediata em iterações repetidas da mesma spec.
- **Voltar a suportar TDD e estrutura modular como opção.** A abordagem da v1 tinha valor real em projetos maiores; deveria voltar como um modo `--tdd` / `--modular` opcional, custoso mas disponível.
- **Suite de testes do transpilador.** A pipeline tem observabilidade boa (logs estruturados, `transpiler_meta.json`), mas ainda falta cobertura de testes unitários/integração nos próprios agentes do pipeline para garantir que uma mudança no prompt de um agente não regresse os demais.
- **CLI mais rica.** Flags como `--fast` (pula revisor e advisor), `--dry-run` (só valida spec) e `--provider` (override global) facilitariam iteração durante o desenvolvimento.

---

## Referências

- [Google ADK](https://google.github.io/adk-docs/)
- [Model Context Protocol](https://modelcontextprotocol.io/)
- [Microsoft Presidio](https://microsoft.github.io/presidio/)
- [Anthropic Claude API](https://docs.anthropic.com/)
