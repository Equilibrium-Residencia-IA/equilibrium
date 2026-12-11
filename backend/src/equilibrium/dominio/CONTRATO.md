# Contrato T0 — domínio compartilhado

Fronteira entre a trilha A (domínio e conversa) e a trilha B (bordas e infraestrutura).
Base: o T0 da trilha B (`ec37dd9`, PR #12), que é o que a API, os repositórios e o worker
implementam. Qualquer mudança aqui é avisada antes ao outro lado.

| Arquivo | Conteúdo |
|---|---|
| `tipos.py` | Estados (`Literal`), `Contexto`, `Efeito`, `Momento`, `MemoriaPerfil`, `Turno`, `Relatorio`... |
| `portas.py` | Protocolos que serviços, API e worker consomem |
| `fakes.py` | Implementações em memória de todas as portas, para testes |

## Acréscimos da unificação (todos aditivos, com valor padrão)

| Onde | O quê | Por quê (especificação) |
|---|---|---|
| `Contexto.data_local` | Data do aceite do turno, preenchida pela rota a partir do `Turno` | §1 "Datas do domínio" |
| `ResultadoTurno` | Saiu de `api/rotas.py` para cá (o nome continua exportado lá). Ganhou `codigo` e `apoio_proximo_disponivel` | §3: 409/503 com efeitos confirmados; elegibilidade do apoio próximo |
| `Acao`, `EstadoAcao` e porta `AcaoRepo` | Ação com ID estável antes da escrita: `pendente` → `confirmado` / `incerto` → `desfeita` | §2 `acoes_dominio`; §3 desfazer e reconciliação |
| `StatusLeitura`, `TrechoReferencia` e porta `Referencias` | Leitura do índice de referências ativo | §2 `referencias_<versao>`; §4 `consultar_referencias` |
| `Triagem.avaliar_contexto` | Confirma a escalada tardia lendo as falas humanas recentes | §4 "Escalada tardia" |
| `ChatRepo.concluir_turno(..., codigo, mensagem_usuario)` | Grava o recibo técnico e, num desfecho funcional, a fala e a resposta no histórico | §2 (histórico visível) e §3 |
| `MomentoRepo.criar` | Passa a ser idempotente pelo ID | §2 (retry pelo mesmo ID) |
| `AcaoRepo.estado_diario` e `EstadoDiario` | Revisão do diário + Momentos com ação pendente/incerta; confirmar ou desfazer ação de Momentos sobe a revisão | §5 "Protocolo de leitura consistente" |
| `EstadoAcao` (`descartada`) e `OperacaoAcao` (`editar`, `excluir`) | Edições e exclusões pela API também passam pelo protocolo de escrita | §5 |
| `Turno.criado_em` e `ChatRepo.obter_turno` | Elegibilidade de 15 min do apoio próximo | §4 "Busca de apoio próximo" |
| `CampoAnamnese`, `FormularioAnamnese`, `RespostaOnboarding`, `ItemOnboarding` e porta `OnboardingRepo` | Onboarding determinístico com formulário versionado (migração `0005_onboarding.sql`) | §1 "Contrato proposto do onboarding" |

## Quem implementa o quê

| Porta | Implementação real | Fake |
|---|---|---|
| `ChatRepo` | `bordas/postgres/chat.py` | `FakeChatRepo` |
| `AcaoRepo` | `bordas/postgres/acoes.py` (migração `0004_acoes.sql`) | `FakeAcaoRepo` |
| `MomentoRepo` | `bordas/chroma/momentos.py` | `FakeMomentoRepo` |
| `PerfilRepo` | `bordas/postgres/perfil.py` | `FakePerfilRepo` |
| `JobRepo`, `Broker` | `bordas/postgres/relatorios.py`, `bordas/broker/rabbitmq.py` | `FakeJobRepo`, `FakeBroker` |
| `Triagem`, `Classificacao` | `jev/adaptadores.py` | `FakeTriagem`, `FakeClassificacao` |
| `Referencias` | `integracoes/referencias.py` | `FakeReferencias` |
| `Places` | `integracoes/apoio_proximo.py` | `FakePlaces` |
| `OnboardingRepo` | `bordas/postgres/onboarding.py` | `FakeOnboardingRepo` |
| `TurnoService` | `agentes/anamnese_checkin/turno.py` (`ServicoTurno`) | `api.rotas.turno_provisorio` |

`api/app.py:criar_app_producao` liga tudo; `uvicorn equilibrium.api.principal:app` sobe a API.
