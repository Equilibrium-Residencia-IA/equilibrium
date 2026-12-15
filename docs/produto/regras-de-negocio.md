# Regras de negócio e vocabulário

[Documentação](../README.md)

## Glossário

| Termo | Significado no projeto |
|---|---|
| **Conta** | Usuário autenticado, resolvido pelo backend. Cada conta tem um diário. |
| **Diário** | Agrupador privado dos Momentos da conta. Sua revisão ajuda a validar leituras de relatórios. |
| **Chat** | Conversa ativa da conta. O histórico de mensagens está ligado à conversa. |
| **Turno** | Uma mensagem enviada ao assistente e a execução correspondente, identificada por chave de idempotência dentro do Chat. |
| **Recibo de turno** | Resultado persistido para responder a reenvios e informar estado, texto e efeitos conforme o desfecho. |
| **Momento** | Experiência ou situação vivida, sustentada por um trecho da fala da pessoa. A data em que aconteceu pode ficar desconhecida. |
| **Perfil** | Memórias pessoais consultadas entre conversas. Inclui preferências, contexto recorrente e itens do onboarding. |
| **Onboarding ou anamnese** | Formulário versionado. Campos e regras determinísticas transformam respostas em memórias do Perfil. |
| **Ação** | Registro interno de uma mutação. Identifica o alvo, o estado da escrita e, quando disponível, a informação necessária para desfazer. |
| **Efeito** | Representação pública de uma alteração confirmada, com identificadores e resumo. |
| **Triagem** | Avaliação de risco que controla se o turno pode seguir para o agente. |
| **Classificação emocional** | Avaliação do trecho de um Momento. Cada score representa confiança do classificador. |
| **Guardrail** | Regra de entrada ou saída que pode limitar a instrução do assistente ou substituir o texto entregue. |
| **RAG** | Busca de material para contextualizar uma resposta. Aqui há buscas separadas para Momentos privados e para referências documentais. |
| **Embedding** | Vetor usado para ordenar textos por similaridade. O Chroma indexa o resumo do Momento e os trechos de referência. |
| **Outbox** | Registro PostgreSQL de uma mensagem a publicar no broker. Nasce na mesma transação que o job. |
| **Lease** | Prazo da tentativa de um job. O token da tentativa autoriza a gravação final enquanto vigente. |
| **Identificadores de correlação** | IDs de requisição e rastreamento usados para relacionar logs e erros de uma operação. |

## Quando algo vira Momento ou Perfil

O **Momento** guarda uma experiência sustentada pela fala. A pessoa poderia dizer “Ontem apresentei um trabalho e fiquei nervosa”. O agente pode extrair esse trecho como um Momento de trabalho ou estudos. O **Perfil** guarda contexto que ajuda em conversas futuras, como “Prefiro que me chamem de Lu” ou uma preferência declarada pelo onboarding. Uma fala composta pode sustentar ambos, desde que o assistente proponha cada gravação com sua própria evidência. A emoção classificada integra o Momento. A memória do Perfil tem origem `onboarding`, `chat` ou `edicao_direta`. [Tools de escrita](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py) · [Tipos](../../backend/src/equilibrium/dominio/tipos.py) · [Escritas no serviço](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py)

**Histórico de Chat** é a conversa da sessão. Um turno funcional insere a fala humana e a resposta entregue na conclusão, com ordem no PostgreSQL. Desfechos técnicos guardam recibo técnico. O agente lê uma janela recente de mensagens. O Perfil ativo e os Momentos consultáveis atravessam a troca de Chat. Os scripts legados usam sua própria memória e seus próprios arquivos. [Persistência do turno](../../backend/src/equilibrium/bordas/postgres/chat.py) · [Entrada de contexto do assistente](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py)

O Perfil permite criação, edição e exclusão pela API, com revisão nas alterações de registros existentes. Em `516a238`, `estado` é um filtro de leitura e ainda não integra o contrato de edição. Memórias arquivadas ficam fora do contexto automático do assistente. A unicidade da chave semântica vale para memórias ativas da mesma conta. A origem aceita no cadastro direto é um campo do contrato, portanto o valor informado pelo cliente não prova que a gravação passou pelo onboarding ou pelo chat. [Rotas do Perfil](../../backend/src/equilibrium/api/rotas_perfil.py) · [Repositório do Perfil](../../backend/src/equilibrium/bordas/postgres/perfil.py) · [Restrição SQL](../../backend/migrations/0002_perfil.sql#L18)

## Datas e revisões

- **Data do registro do Momento** usa a data capturada no aceite do turno. O repositório tenta aplicar o fuso IANA da conta, com UTC como padrão e fallback. O PATCH de Momentos permite corrigir essa data.
- **Data do acontecimento** pode ser uma data exata `YYYY-MM-DD` ou uma relativa que o backend reconheça, como `hoje`, `ontem`, `anteontem` e `antes de ontem`. A referência indicada na tool é ancorada no trecho original. Uma expressão como “mês passado” permanece no trecho e produz data do acontecimento nula. A referência temporal da proposta carece de campo persistido próprio.
- Se a data local do aceite for `2026-12-11`, um Momento dito como “ontem” recebe `data_do_acontecimento=2026-12-10` e `data_do_registro=2026-12-11`. As datas de domínio são civis. Timestamps técnicos continuam úteis em aceite, expiração, leases e logs.
- **Perfil** usa datas de declaração e atualização. A revisão protege edições e permite detectar alterações posteriores antes de desfazer.
- **Relatório por período** usa a data do acontecimento e os limites são inclusivos. Momentos com data desconhecida ficam fora dessa consulta.

[Data local do turno](../../backend/src/equilibrium/bordas/postgres/chat.py) · [Resolução temporal](../../backend/src/equilibrium/agentes/anamnese_checkin/datas.py) · [Proposta de Momento](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py) · [Projeção por período](../../backend/src/equilibrium/bordas/chroma/momentos.py)

## Ações e transparência

O serviço registra uma ação antes de uma escrita de Momento no Chroma, com ID estável. A classificação emocional avalia o trecho validado. Um efeito entra no recibo após confirmação. Se a escrita ficar incerta, o reenvio na mesma chave recupera o contexto gravado e consulta o alvo. Na composição real da API, cada gravação automática de Perfil e sua ação compartilham uma transação PostgreSQL via `transacao_perfil`. O desfazer de Perfil usa a mesma fronteira. Cada efeito é confirmado individualmente e o recibo do turno é gravado em outra transação. Mutações de Momentos confirmadas ou desfeitas avançam a revisão do diário. [Confirmação e reconciliação](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Repositório de ações](../../backend/src/equilibrium/bordas/postgres/acoes.py)

O desfazer verifica dono, diário, estado confirmado, prazo e revisão atual do alvo. A janela padrão é de 24 horas. É possível remover um registro criado pelo turno ou reverter uma atualização de Perfil para o valor anterior em uma nova revisão. Uma edição posterior do alvo invalida o desfazer daquele efeito. [Rota de desfazer](../../backend/src/equilibrium/api/rotas_acoes.py#L51) · [Janela e estado da ação](../../backend/src/equilibrium/bordas/postgres/acoes.py)

A ação de Momento começa em `pendente`. Confirmação grava a revisão resultante e avança a revisão do diário na mesma transação PostgreSQL que atualiza a ação. Se a gravação falhar, o serviço verifica o ID previsto no Chroma. Encontrar o registro confirma o efeito. Uma leitura que também falha deixa a ação `incerto` e o turno em reconciliação. No reenvio da mesma chave, o serviço consulta o mesmo ID. Se a leitura volta a funcionar e o registro está ausente, o turno termina em `turno_falhou` e a ação fica `pendente`. Uma recusa de edição ou exclusão direta antes da escrita, como revisão divergente, marca essa ação como `descartada`. O worker exclui alvos de ações `pendente` e `incerto` de seu conjunto de leitura. [Protocolo do turno](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Edição e exclusão](../../backend/src/equilibrium/api/rotas_momentos.py) · [Contador e pendências do diário](../../backend/src/equilibrium/bordas/postgres/acoes.py)

### Ciclo de uma ação de Momento

```mermaid
stateDiagram-v2
    state "pendente" as Pendente
    state "incerto" as Incerto
    state "confirmado" as Confirmado
    state "descartada" as Descartada
    state "desfeita" as Desfeita
    [*] --> Pendente : registrar ação
    Pendente --> Confirmado : verificar escrita no Chroma
    Pendente --> Incerto : falha com efeito indeterminado
    Pendente --> Descartada : edição ou exclusão recusada
    Incerto --> Confirmado : reenvio encontra o Momento do turno
    Incerto --> Pendente : reenvio confirma ausência e encerra o turno com falha
    Confirmado --> Desfeita : criação do turno revertida
```

Consulte também [onboarding e persistência](../arquitetura/banco-de-dados.md#onboarding) e [segurança do turno](../ia/seguranca.md).
