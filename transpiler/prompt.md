Me ajude a criar um plano de execução para meu transpilador: Ele deve receber um arquivo json no qual defini as configurações de um agente assim como tools e o transpilador deve criar um código python com o agente definido no schema.json. O transpilador deve receber como parâmetro o path para o schema.json assim como a saida output.

Eu tenho o exemplo de um agente que funciona em /output/example_agente.py esse é um exemplo do código q meu agente deve gerar.

Se baseie na documentação já existente em docs/agent_spec_guide.md

Meu agente vai receber as configurações vindas do config/loader.py e config/loader.py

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

O google ADK deve ser a principal ferramento de orquestração de agentes.

Observações do agente criado pelo transpilador:
deve ter no minimo:
.env.example
requeriments.txt
agente.py
readme.md

### 🏗️ Transpilador de Agentes — Descrição do Pipeline

---

#### **Etapa 1 — Ingestão do Schema**
O transpilador recebe um `schema.json` como entrada principal. Este arquivo define o caso de uso, as ferramentas esperadas, os parâmetros de configuração e as especificações do agente a ser gerado.

---

#### **Etapa 2 — Validação Inicial do Schema**
O schema passa por validação estrutural: campos obrigatórios, tipos de dados, consistência semântica e conformidade com o contrato esperado. **Em caso de falha**, os erros são formatados em linguagem clara e objetiva e retornados imediatamente ao usuário, sem avançar no pipeline.

---

#### **Etapa 3 — Módulo de Descoberta de Tools**
Um módulo dedicado consulta e mapeia as ferramentas disponíveis — tanto **MCP** quanto **REST APIs**. O resultado é um resumo estruturado contendo: endpoints disponíveis, funcionalidades expostas, métodos de autenticação e restrições de uso. Esse resumo é propagado para as etapas seguintes.

---

#### **Etapa 4 — Agente Especialista: Análise de Viabilidade**
Um agente analisa o cruzamento entre o caso de uso descrito no schema e as tools mapeadas na etapa anterior. Ele determina se é **tecnicamente possível** construir o agente solicitado com as capacidades disponíveis. **Em caso negativo**, o pipeline é interrompido e o motivo detalhado da inviabilidade é retornado ao usuário.

---

#### **Etapa 5 — Agente Especialista: Síntese do Fluxo Verbal**
Com a viabilidade confirmada, este agente lê o caso de uso e as tools disponíveis e **constrói um fluxo verbal ordenado** — uma descrição passo a passo em linguagem natural do comportamento esperado do agente a ser gerado. Esse fluxo serve como especificação funcional para a etapa de codificação.

> *Exemplo: "Receba uma imagem via CLI → formate para o tipo aceito pelo MCP OCR → extraia o texto → envie ao MCP RAG → se encontrar dados do exame, cadastre via API → retorne confirmação ou alerta ao usuário."*

---

#### **Etapa 6 — Agente Especialista: Geração de Código**
Recebe o fluxo verbal, o `schema.json` e as especificações do prompt. Gera o **código concreto do agente** com rodadas internas de refinamento iterativo, buscando coerência, completude e aderência às especificações.

---

#### **Etapa 7 — Agente Avaliador: Revisão e Controle de Qualidade**
O código gerado é submetido a um agente avaliador que verifica erros lógicos, inconsistências estruturais e desvios das especificações. **Se houver problemas**, o código retorna à Etapa 6 para uma nova rodada de refinamento.

**Controle de loop:**
- Até **3 iterações** são permitidas para refinamento automático.
- Se o limite for atingido sem aprovação, o pipeline encerra e retorna ao usuário o **path do arquivo final** acompanhado dos **metadados de desenvolvimento**, com aviso explícito de encerramento por limite de iterações.

---

#### **Etapa 8 — Output Final**
O agente gerado é entregue com:
- 📁 Path do arquivo gerado
- 📋 Metadados de desenvolvimento (versão, iterações, tools utilizadas, status de aprovação)
- ⚠️ Flag de encerramento forçado, se aplicável

---

pontos_importantes:
Utilize o google adk
não invente fluxos desnecessários
Opte pela simplicidade do código quando possível
Faça o prompt dos agentes em inglês para uma melhor performace dos modelos.