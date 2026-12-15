# Testes e evidências históricas

[Documentação](../README.md)

Os resultados abaixo foram registrados em revisões anteriores. A execução de 11/12/2026 incluía alterações locais em Perfil e Momentos. Não use os números como resultado de uma nova execução da branch.

## Validação em `integration/backend-v2`

- **Suíte `unittest`**: **364 testes OK** com `TESTAR_PGVECTOR=1 TESTAR_RABBITMQ=1` e migrações `0001`–`0010` aplicadas em PostgreSQL descartável.
- **Tipagem estática (`mypy`)**: `python -m mypy backend/src/equilibrium` com **0 erros em 102 arquivos**.
- **Teste de carga**: `backend/scripts/carga.py` concluído com `isolamento_ok: true` e **0 erros**.
- **Smoke Docker ponta a ponta**: API, worker, PostgreSQL (`pgvector`) e RabbitMQ validados em fluxo completo.

## Validação local de 11/12/2026

- Compilação de `backend/` aprovada e 22 operações documentadas conferidas com o OpenAPI gerado pelo entry point real.
- As seis migrações foram aplicadas em PostgreSQL 17 descartável e ignoradas corretamente na segunda execução. A suíte `unittest` passou com **242 testes**, com triagem, Groq e Places desabilitados e embeddings disponíveis em cache.
- A suíte exerce os repositórios PostgreSQL e Chroma, testes de contrato HTTP, a geração de agregados, a recuperação de jobs e o protocolo de confirmação RabbitMQ com canal simulado. A execução no servidor dev e o fluxo com RabbitMQ ou provedores externos reais não foram reexecutados nesta revisão. [Suíte do backend](../../backend/tests/)

## Auditoria histórica da branch `dev`

Os resultados da tabela vieram da revisão do commit `9a2f1c8` em cópias com bases descartáveis e dados sintéticos. O teste de síntese indicado na tabela habilitou a Groq.

| Verificação executada | Resultado |
|---|---|
| Compilação Python | `python -m compileall -q backend` passou. |
| PostgreSQL | Cinco migrações aplicadas em base vazia. Segunda execução pulou as cinco. |
| Suíte backend | **227 testes passaram**. A rodada nas faixas declaradas usou LangChain 1.6.0, LangChain-Groq 1.2.1 e LangGraph 1.3.2. |
| Smoke do repositório | PostgreSQL, Chroma e publicação RabbitMQ. Concluiu dois Momentos, um conflito, dois rótulos e cobertura de classificação 2/2. Esse script chama o processamento diretamente. |
| API e worker juntos | Entry point real confirmou prontidão, JWT, isolamento de contas, reenvio e conflito de chave. Também gravou um formulário sintético publicado pela preparação do teste. Um `POST /v1/relatorios` devolveu 202 e o processo real do worker consumiu o job via RabbitMQ. Com a Groq desabilitada, o relatório concluiu com uma classificação `joy` e síntese indisponível. |
| Síntese via API | Com a Groq habilitada no processo do worker, um novo pedido com `sintese: true` e um Momento sintético classificado como `joy` retornou `estado_sintese: "concluida"` e observações em português. |
| Dataset JEV | 16/16 verificações estruturais. O script valida o dataset de 50 mensagens. |
| Places simulado | 11/12 cenários. O caso F12 de UBS chamada “Centro de Saúde” continua sem retorno. O script exerce a função legada compartilhada como base dos termos e filtros. |
| Guardrails determinísticos | 151/151 entradas esperadas. No modo estrito do assistente, 98/98 saídas proibidas bloqueadas e 44/52 saídas seguras liberadas, com oito falsos positivos. Nenhuma saída proibida foi entregue nas 44.394 combinações simuladas. |
| Construção RAG | Índice `referencias_f6d425974cdb` validado e ativado na cópia isolada, com 633 trechos e seis fontes. |
| Avaliação RAG | 40 perguntas no escopo e oito fora. Hit@1 de 75%, hit@4 de 87,5% e MRR de aproximadamente 0,80. Com limiar 0,40, o primeiro resultado atingiu o corte em 34/40 perguntas no escopo e 6/8 fora foram rejeitadas. A linha de base PDF estava vazia naquela cópia. |

[Suíte backend](../../backend/tests/) · [Smoke versionado](../../backend/scripts/smoke.py) · [Validador do dataset](../../qa/jev/03_Scripts/validar_dataset.py) · [Cenários Places](../../qa/jev/03_Scripts/executar_testes_filtros_places.py) · [Avaliação de guardrails](../../qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py) · [Avaliação RAG](../../backend/src/equilibrium/integracoes/avaliacao_referencias.py)

A métrica hit@k observa se uma fonte esperada aparece nas primeiras posições antes de aplicar o limiar. A retenção mede o score do primeiro resultado. A avaliação de RAG apresentada mede recuperação local, com embeddings em cache e sem HyDE. A análise não verificou a qualidade clínica das respostas, a fidelidade das citações finais ou o desempenho de atendimento dos provedores externos neste commit.

Na revisão local do roteiro `assistente-diario-v2`, **229 testes passaram**, incluindo dois novos casos de continuidade após recusa de uma proposta e de restauração local do nome. Em uma verificação adicional com JEV e Groq reais, duas falas sintéticas retornaram HTTP 200. A primeira gerou efeitos independentes de Perfil e Momento e retornou uma pergunta sobre a experiência. A segunda mudou de assunto, registrou uma experiência dita como “mês passado” com data do acontecimento nula e seguiu falando da oficina. [Testes de aceite do turno](../../backend/tests/test_turno_assistente.py#L92)

## Como reproduzir as verificações versionadas

Use uma base descartável com as migrações aplicadas e os serviços de desenvolvimento em execução. O smoke grava contas e Momentos sintéticos. As avaliações gravam evidências em suas pastas de saída.

```sh
python -m compileall -q backend
python -m unittest discover -s backend/tests -v
python backend/scripts/smoke.py
python qa/jev/03_Scripts/validar_dataset.py
python qa/jev/03_Scripts/executar_testes_filtros_places.py
python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py
python -m equilibrium.integracoes.avaliacao_referencias
```

## Evidências históricas do repositório

- A rodada de JEV de 26–27 de novembro reportou 43/50 mensagens com concordância integral, 45/50 decisões de bloqueio esperadas e 5/5 cenários da integração Safeguard/Places. [Relatório JEV RT01](../../qa/jev/05_Relatorios/Relatorio_Execucao_JEV_RT01.md)
- Os relatórios de guardrails registram rodadas de desenvolvimento e resultados iniciais de holdouts inéditos inferiores aos resultados do dataset ajustado. Os arquivos de configuração dos textos fixos continuam com status `RASCUNHO`, e a [entrada ASGI](../../backend/src/equilibrium/api/principal.py) exige aprovação fora de `AMBIENTE=dev`. [Relatório de guardrails](../../qa/guardrails/05_Relatorios/Relatorio_Execucao_Guardrails_RT01.md) · [Textos fixos](../../backend/src/equilibrium/guardrails/config/textos_fixos.json) · [Exigência de aprovação](../../backend/src/equilibrium/guardrails/pipeline.py#L124)
