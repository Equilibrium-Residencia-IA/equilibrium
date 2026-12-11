# Contrato T0 — domínio compartilhado (rascunho para fechar com a Pessoa B)

Este pacote é a fronteira entre a Pessoa A (domínio e conversa) e a Pessoa B (dados,
broker, worker, identidade). **Ainda não está congelado**: revisar juntos e fechar num PR
único. Depois disso, qualquer mudança aqui é avisada antes ao outro lado.

| Arquivo | Conteúdo | Quem mexe |
|---|---|---|
| `tipos.py` | Estados públicos, erros de domínio e dataclasses (Momento, MemoriaPerfil, Efeito, ResultadoTurno, Relatorio...) | A e B, só por acordo |
| `portas.py` | Protocolos que o serviço de turno consome | A define o uso, B implementa |
| `fakes.py` | Implementações em memória de todas as portas, para testes | Os dois |

## O que a Pessoa B implementa (A.4 liga tudo)

| Porta | Regras que o fake já segue e o real precisa manter |
|---|---|
| `ChatRepo` | `reservar_turno` devolve NOVO / EM_ANDAMENTO / CONCLUIDO / CONFLITO / CONVERSA_INATIVA pela chave e pelo hash do corpo. `concluir_turno` grava fala, resposta entregue e recibo numa transação. `guardar_rascunho`/`rascunho` guardam o recibo parcial de um turno com escrita incerta, fora do histórico visível. |
| `AcaoRepo` | Ação `pendente` antes da escrita no Chroma, `confirmado` ou `incerto` depois. `pendentes` filtra pelo turno. |
| `MomentoRepo` | `gravar` idempotente pelo ID (mesmo ID devolve o Momento existente). `EscritaIncerta` quando a confirmação se perde, `Indisponivel` quando o Chroma está fora. Toda leitura filtra por `diario_id`; Momento de outro diário = `NaoEncontrado`. |
| `PerfilRepo` | `aplicar` grava a memória e o registro da ação na mesma transação, idempotente pelo `acao_id`; devolve `proposta_pendente` (aplicada), `sem_alteracao` (repetição) ou `requer_esclarecimento` (revisão divergente). Memória de outra conta = `NaoEncontrado`. |
| `JobRepo`, `Broker` | Usados só pelo fluxo de relatórios (Pessoa B). |

`Triagem` e `Classificacao` já têm adaptador real em `jev/adaptadores.py` (Pessoa A).
`Referencias` tem o real em `integracoes/referencias.py`. `Modelo` embrulha o `ChatGroq`.

## Como o serviço de turno usa as portas

`agentes/anamnese_checkin/turno.py` (`ServicoTurno.processar`) segue a ordem fixa:
reserva → triagem → reforço determinístico → guardrails de entrada → agente → escalada
tardia → guardrails de saída → confirmação de efeitos. Exceções de domínio que a rota HTTP
traduz: `ChaveEmConflito` e `TurnoEmProcessamento` (409), `NaoEncontrado` (404). Os
estados `turno_em_reconciliacao` (409) e `turno_falhou` (503) vêm no `ResultadoTurno`.

## Pontos em aberto para fechar juntos

1. Persistir a `data_local` do primeiro aceite para reutilizar em retries (hoje o chamador
   passa no `ContextoTurno`; o `ChatRepo` real pode guardá-la na reserva).
2. Prazo de retenção dos recibos e dos rascunhos de reconciliação.
3. Se `AcaoRepo` também deve guardar ações do Perfil (o rascunho atual deixa o Perfil fora,
   porque ele é transacional no PostgreSQL).
