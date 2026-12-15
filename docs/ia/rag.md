# RAG e memória pessoal

[Documentação](../README.md)

As buscas atendem duas necessidades distintas. Momentos passados respondem a perguntas sobre a experiência da pessoa. Referências dão material documental para perguntas educativas dentro do escopo do diário. O prompt orienta a decisão de chamar a tool. As respostas e as propostas continuam submetidas às políticas do serviço. [Prompt](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Tools](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

```mermaid
flowchart LR
    Assistente["Assistente"] --> Privada["buscar_momentos"]
    Assistente --> Documental["consultar_referencias"]
    Privada --> Escopo["Diário autenticado e filtros opcionais"]
    Escopo --> Momentos[("Coleção momentos")]
    Documental --> Ativa["Ponteiro do índice ativo"]
    Ativa --> Referencias[("Coleção referencias versionada")]
    Momentos --> Projecao["Até 5 resumos com metadados"]
    Referencias --> Evidencia["Até 4 trechos com fontes"]
    Projecao --> Assistente
    Evidencia --> Assistente
```

| Dimensão | Momentos privados | Referências documentais |
|---|---|---|
| Fonte | Diário da conta. | Corpus Markdown e manifesto em `rag/`. |
| Índice | Resumo do Momento e metadados, coleção `momentos`. | Trecho com título, fonte, seção, limitação e versão do corpus. |
| Escopo | Filtro por diário aplicado antes do ranking, com filtros opcionais de tempo e categoria. | Uma coleção versionada por corpus, selecionada por ponteiro ativo. |
| Seleção | Similaridade vetorial e limite da tool. O adaptador de Momentos atual não tem corte mínimo de score. | Similaridade cosseno `1 − distância`, limiar padrão 0,40 e até quatro trechos. |
| Retorno ao agente | Projeção com resumo e metadados do Momento. | Texto recuperado e proveniência para citação. |
| Falha | A tool indica indisponibilidade quando a consulta falha. | Índice sem ponteiro ou falha operacional resulta em indisponibilidade. Consulta válida sem resultado relevante devolve lista vazia. |

[Busca dos Momentos](../../backend/src/equilibrium/bordas/chroma/momentos.py#L226) · [Referências (`rag/`)](../../backend/src/equilibrium/rag/referencias.py) · [Referências pgvector](../../backend/src/equilibrium/rag/referencias_pgvector.py) · [Manifesto](../../rag/fontes.json)

O índice da API foi construído, validado e ativado em uma cópia isolada durante a auditoria. A versão `f6d425974cdb` tem 633 trechos em seis fontes. A versão é formada pelos primeiros 12 caracteres do SHA-256 do manifesto e dos nomes e conteúdos dos arquivos, em ordem de nome. O indexador exige correspondência entre arquivos e manifesto e uma limitação de uso em cada fonte. O indexador fatia o Markdown em blocos delimitados por seção, com limite-alvo de 500 caracteres. A construção escreve lotes de 128 no Chroma e valida quantidade de trechos, metadados, presença de todas as fontes e recuperação da fonte esperada entre os quatro resultados das perguntas de teste do manifesto. Só então troca o ponteiro, preservando a referência anterior. O resultado da auditoria é específico da cópia testada. O ambiente da API precisa ter seu índice local disponível. [Indexador e ativação](../../backend/src/equilibrium/integracoes/referencias.py#L204)

O núcleo de recuperação fica em `backend/src/equilibrium/rag/`: `corpus.py` (leitura e fatiamento), `embeddings.py`, `indexador.py` (atualização atômica do ponteiro com `NamedTemporaryFile`), `referencias.py` (Chroma), `referencias_pgvector.py` (`buscar_ativa` em query única com log de erro) e `repositorio_pgvector.py`. `rag/pipeline.py` contém experimentos e um pipeline distinto com busca híbrida. `integracoes/avaliacao_referencias.py` permite comparar o índice novo e o antigo e testar HyDE opcionalmente. A rota da API integra o índice `IndiceReferencias` descrito acima. [Corpus](../../backend/src/equilibrium/rag/corpus.py) · [Indexador](../../backend/src/equilibrium/rag/indexador.py) · [Repositório pgvector](../../backend/src/equilibrium/rag/repositorio_pgvector.py) · [Pipeline experimental](../../rag/pipeline.py) · [Avaliação comparativa](../../backend/src/equilibrium/integracoes/avaliacao_referencias.py) · [Composição da API](../../backend/src/equilibrium/api/app.py#L113)

## Preparar o índice

Para preparar o índice de referências, rode na raiz do projeto com o backend importável.

```sh
python -m equilibrium.integracoes.referencias construir
python -m equilibrium.integracoes.referencias status
```

O índice usa `backend/dados/chroma`. O ponteiro ativo fica em `backend/dados/referencias_ativo.json`. A construção pode buscar o modelo de embeddings na primeira execução, dependendo do cache. O comando `buscar "pergunta"` consulta a coleção ativa sem passar pelo assistente. O comando `reverter` alterna para a versão anterior, quando existe, trocando o ponteiro sem reconstruir a coleção. [Gerenciador do índice](../../backend/src/equilibrium/integracoes/referencias.py#L305)

[Ambiente local](../desenvolvimento/ambiente-local.md) · [Avaliações](mlops.md)
