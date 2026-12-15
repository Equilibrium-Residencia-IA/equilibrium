# Assistente do diário e ferramentas

[Documentação](../README.md)

O serviço `ServicoTurno` organiza o fluxo da API, apoiado pelo módulo de reserva e recuperação em `chat/turno.py`. Depois do aceite pela rota, a lógica clínica e a decisão de confirmar efeitos ficam com o serviço. O LangChain executa o agente, as ferramentas e os middlewares. A composição cria o agente por turno elegível e recompõe o histórico lido do PostgreSQL. Esse agente roda sem checkpointer de retomada intermediária. [Composição](../../backend/src/equilibrium/api/app.py#L74) · [Reserva e recuperação](../../backend/src/equilibrium/chat/turno.py) · [Serviço](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Assistente](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py)

```mermaid
sequenceDiagram
    actor Pessoa
    participant API
    participant PG as PostgreSQL
    participant Servico as Serviço de turno
    participant JEV
    participant Agente as Assistente LangChain
    participant Chroma
    Pessoa->>API: POST turno com Idempotency-Key
    API->>PG: Autorizar conversa, verificar chave e reservar
    alt Recibo existente para a mesma chave
        PG-->>API: Recibo persistido
        opt Gravação em reconciliação
            API->>Servico: Reconciliar sem chamar o agente
            Servico->>PG: Consultar ações do turno
            Servico->>Chroma: Verificar o registro pelo mesmo ID
            Servico-->>API: Resultado da verificação
            API->>PG: Atualizar o recibo se houver desfecho
        end
        API-->>Pessoa: Resultado do reenvio
    else Turno novo
        API->>Servico: Contexto autorizado e mensagem
        Servico->>JEV: Triagem inicial
        alt Alerta ou triagem indisponível
            Servico-->>API: Orientação e efeitos vazios
        else Triagem libera
            Servico->>Servico: Reforço determinístico e guardrails de entrada
            opt Entrada segue ao agente
                Servico->>PG: Carregar história recente e Perfil ativo
                Servico->>Agente: Prompt, contexto e tools
                opt Busca de Momentos ou referências
                    Agente->>Chroma: Busca via ferramenta autorizada
                end
                Agente-->>Servico: Resposta candidata, propostas e eventual sinal de risco
                alt Escalada tardia
                    Servico->>JEV: Reavaliar com falas humanas recentes
                    Servico->>Servico: Descartar propostas e decidir orientação
                else Fluxo liberado
                    Servico->>Servico: Guardrails de saída
                    Servico->>PG: Gerenciar ações de domínio
                    opt Proposta de Momento
                        Servico->>JEV: Classificar trecho autorizado
                        Servico->>Chroma: Registrar Momento pelo ID estável
                    end
                    opt Proposta de Perfil
                        Servico->>PG: Aplicar curadoria e revisão
                    end
                end
            end
        end
        Servico-->>API: Resultado do turno e efeitos confirmados
        API->>PG: Concluir recibo e histórico funcional
        API-->>Pessoa: Desfecho funcional ou técnico
    end
```

Em reenvios com reserva abandonada, `chat/turno.py` recupera a reserva antes de reexecutar o turno; exceções inesperadas encerram o recibo com `codigo="turno_falhou"`. O onboarding controla concorrência via `revisao_sincronizacao`.

## Prompt e contexto

O prompt `assistente-diario-v2` traz de volta o roteiro temático do terminal. Começa deixando a pessoa escolher o que contar. Acolhe o relato e dá espaço a trabalho ou estudos, relações, corpo e saúde e rotina ou lazer ao longo das trocas. Se a pessoa trouxer vários assuntos, o assistente os reconhece e faz até uma pergunta sobre o tema mais útil naquele momento. Depois de uma ou duas trocas, convida à reflexão ou à mudança de assunto. O histórico ajuda a evitar perguntas repetidas. Recusas, mudanças de tema e pedidos para encerrar orientam a próxima resposta. [Prompt atual](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Roteiro do terminal](../../backend/src/equilibrium/agentes/anamnese_checkin/agente.py)

Perfil e Momentos são discretos na conversa e visíveis nos efeitos da API. O assistente usa o que a pessoa já declarou, propõe a gravação no turno e continua falando sobre o relato. Se a data for vaga, um campo faltar ou uma proposta for recusada, o assistente segue com o contexto disponível. Uma correção ambígua mantém o Perfil anterior. O esclarecimento cabe quando ajuda a responder ao que a pessoa pediu. O status de gravação, o recurso e a opção de desfazer vêm dos efeitos confirmados. Com a minimização ativa, o backend resolve os marcadores conhecidos na resposta candidata antes de aplicar os guardrails de saída. [Prompt e regras de gravação](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) · [Serviço de turno](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Efeitos HTTP](../../backend/src/equilibrium/api/rotas.py#L69)

O prompt preserva os limites sobre diagnóstico, aconselhamento clínico, medicação, dependência emocional e invenção de fatos. Inclui data civil, memórias selecionadas do Perfil e orientações da política aplicáveis ao turno. A montagem identifica conteúdo recuperado como dado de contexto. [Montagem](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py)

| Entrada ou limite | Comportamento |
|---|---|
| Conversa ativa | O repositório lê até 12 mensagens mais recentes por ordem descendente e entrega em ordem cronológica. O serviço converte os papéis em mensagens LangChain. |
| Perfil | O serviço seleciona até oito memórias ativas, priorizando itens prioritários e depois mais recentes. |
| Identidade | Conta e diário são injetados pelo serviço. As ferramentas usam esse contexto para escopo. |
| Limites do agente | Seis chamadas ao modelo e oito chamadas de ferramentas por turno. |
| Prazos padrão | Prazo de turno de 60 s checado antes de chamadas, timeout de modelo de 30 s e `max_retries` padrão 2. Chamadas já em curso podem ultrapassar o prazo de turno. |
| Modelo | `openai/gpt-oss-120b` via Groq por padrão, configurável em `GROQ_MODELO`. |

[Limites e middleware](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py) · [Seleção de contexto](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Configuração do modelo](../../backend/src/equilibrium/api/app.py#L96)

## Ferramentas disponíveis

| Tool | Entrada fornecida pelo agente | Validação, retorno e efeito |
|---|---|---|
| `registrar_momento` | `resumo`, `categoria`, `envolve_conflito`, `trecho_original` ou `referencia_trecho`, `referencia_temporal` opcional | A categoria pertence ao vocabulário do domínio. O trecho tem pelo menos três palavras e precisa ser uma sequência contígua reconhecível na fala humana do turno. A referência de tempo precisa constar no trecho. A tool devolve uma proposta pendente com ID estável. |
| `propor_memoria_perfil` | `texto`, `trecho_original` ou `referencia_trecho`, `memoria_id` opcional | Valida evidência e guardrails de Perfil. Nas tools que exigem evidência, o agente fornece exatamente um de `trecho_original` ou `referencia_trecho`. Uma correção usa item presente no contexto autorizado com a revisão capturada. A proposta pode criar memória de contexto com origem `chat` ou propor alteração de um item existente. |
| `buscar_momentos` | `consulta`, `inicio`, `fim`, `categoria` opcionais conforme o contrato | Busca até cinco registros do diário autorizado e devolve ID, resumo, categoria, data e rótulos. A projeção evita entregar trecho original e vetor à tool. |
| `consultar_referencias` | `pergunta` | Busca até quatro trechos do corpus ativo e devolve texto e proveniência. Diferencia resultado, vazio e indisponibilidade. |
| `sinalizar_risco` | Chamada de sinalização | Interrompe a execução do agente e aciona reavaliação. O serviço descarta as propostas do turno. |

[Validação de trechos e implementação das tools](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

As tools de escrita preparam propostas. O serviço decide quando gravar e o recibo informa o que foi confirmado. A deduplicação automática do Perfil compara texto normalizado. Ela cobre repetições textuais e pode manter duas formulações distintas sobre o mesmo assunto. Para o RAG documental, o prompt pede citação de fonte, seção e limitação quando o material é usado. A saída não passa por um verificador de correspondência entre citações e trechos recuperados. [Confirmação de propostas](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Instruções de uso das referências](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py)

Veja [triagem e guardrails](seguranca.md) e [recuperação de contexto](rag.md).
