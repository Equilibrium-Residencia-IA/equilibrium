# Lacunas do protótipo web

`frontend-proto/` ainda não existe no repositório (e, por decisão, não foi criado por conta própria).

## Tela de Anamnese (onboarding `anamnese-v1`)

Quando o protótipo existir, a tela deve **renderizar a partir do esquema devolvido pelo `GET /v1/perfil/onboarding`**,
sem texto de pergunta fixo no cliente:

- Um passo por campo, na ordem de `campos[].ordem`, com **barra de progresso** (campos respondidos / total visível).
- Tipos: `texto` (uma linha ou várias, conforme `regras.uma_linha` e `max_caracteres`), `opcao` (escolha única),
  `multipla` (várias), `lista` (até `regras.max_itens` pessoas com `nome_ou_apelido` e `relacao`).
- Todo campo tem **"Prefiro não responder"**, que **omite** o campo do `PUT` (nunca envia esse texto).
- Campos com `regras.texto_livre` mostram **"Escrever com minhas palavras"** (`texto_livre`, até
  `regras.texto_livre.max_caracteres`).
- Campos `sensivel: true` (sono) só aparecem se vierem no `GET`; o cliente não decide isso.
- Reenvio: guardar `memoria_id` e `revisao` de cada item e mandar `revisao_esperada` ao alterar (item novo: `null`).
  No campo `lista`, a revisão vai **dentro de cada item** da lista. 409 = recarregar o estado e perguntar de novo.
- Não mostrar nada que lembre pontuação, nível, tendência ou alerta a partir das respostas.

---

# Lacunas gerais do protótipo (fatias Base, Check-in/Apoio, Perfil, Relatório e Ajustes)

Legenda: **BLOQUEIO** = impede o fluxo correto; **MOCK** = o protótipo usa um substituto local com selo na UI;
**DIVERGE** = comportamento diferente da spec; **DECISÃO** = depende do dono do produto.
O backend não foi alterado; tudo abaixo é registro, não correção.

## Contrato da API

| ID | Tipo | O que falta ou diverge | O que o protótipo faz | Proposta |
|---|---|---|---|---|
| L-01 | RESOLVIDA | Aceite dos Termos (dois consentimentos separados: termos+política e dados de saúde). Decisão 10a. | Usa `GET/POST /v1/me/consentimentos` (e `DELETE /v1/me/consentimentos/{finalidade}` na API). O aceite só vale quando a API confirma; sem o endpoint (404) a tela avisa em vez de fingir. Sem mock. | Pendente de produto: a API só informa o estado, não bloqueia as outras rotas sem aceite (quem bloqueia é o cliente); falta UI de retirar consentimento em Ajustes; texto dos termos depende de revisão jurídica. |
| L-02 | DIVERGE | `GET /v1/me` devolve só `usuario_id` e `diario_id`: sem nome, e-mail, fuso ou termo aceito. | Nome vem da anamnese (`nome_preferido`); e-mail não é exibido (aviso em Ajustes). | Acrescentar `nome`, `email`, `fuso`, `termos_aceitos` a `/v1/me`. |
| L-03 | RESOLVIDA | Login por e-mail/senha, criar conta e recuperar senha (decisão 1: provedor de identidade em aberto). | Usa o login próprio da API (`/v1/auth/*`): cadastro, entrada, renovação, saída e redefinição de senha. Contas de seed têm e-mail e senha reais só em `local` (`voce@local.dev` e `voce2@local.dev`, senha `equilibrium`). Pendente de produto: envio de e-mail (em `local` o código da recuperação vem na resposta), confirmação de e-mail, limite por IP e política final de senha. | Se o provedor real for outro (OIDC), troque `api/rotas_auth.py` e `src/api/auth.ts`. |
| L-04 | DIVERGE | O cliente não pode enviar nem ler data/fuso (o corpo do turno só tem `mensagem`; o fuso vem do banco). | O relógio simulado do painel só afeta o que o **cliente** calcula (períodos de relatório, limite de data). | Se for necessário testar "ontem"/meia-noite pela UI, o backend precisaria de um gancho de relógio em modo local. |
| L-05 | DECISÃO | O Apoio aberto pelo Início ("Preciso de ajuda agora") não tem `turno_id` de alerta; a busca de unidades exige um. | Mostra só CVV 188 e SAMU 192 (ligação) e explica que a busca de unidades aparece quando um alerta é detectado no check-in. | Decidir se o atalho permanente deve poder buscar unidades (muda a regra de elegibilidade da §3). |
| L-06 | **BLOQUEIO** | `MomentoResposta` não traz `revisao`, mas `PATCH`/`DELETE /v1/momentos/{id}` exigem `revisao`. | Contador local por Momento (começa em 1) em `src/lib/revisoes.ts`; um 409 bloqueia a edição até "Ver a versão salva". Funciona só para uma sessão do navegador: não detecta edição feita em outro lugar. | Devolver `revisao` em `MomentoResposta` e na listagem. |
| L-07 | DIVERGE | O `tipo` da memória é texto livre na API (observados: `preferencia`, `identificacao`, `limite`, `contexto`, `objetivo_contexto`, `identificacao_preferencia`, `pessoas_rede_apoio`). | Rótulo amigável por mapa local; valor desconhecido aparece como veio. | Publicar o conjunto de tipos (enum no OpenAPI). |
| L-08 | DIVERGE | O relatório não expõe a revisão **atual** do diário, só a do momento da geração (`revisao_diario`). | O aviso "Você registrou ou apagou Momentos desde então" compara a contagem de Momentos do período com o total do relatório (aproximação; rotulada como tal). | Devolver `revisao_diario_atual` (ou `desatualizado: bool`) em `GET /v1/relatorios/{id}`. |
| L-09 | **BLOQUEIO operacional** | O **publicador do outbox no worker não reconecta** ao RabbitMQ depois que a conexão cai por ociosidade: o relatório fica `pendente` (job com `tentativas=0` e `ultima_publicacao` vazia) até reiniciar o worker. Reproduzido 2× em 2026-12-16 na stack local (último job às 07:32:25; o primeiro publish seguinte, às 07:36:06, falhou com erros `pika` em `blocking_connection` e nunca se recuperou; o consumo seguia saudável, 1 consumidor). Reiniciar o worker destravou. | A tela mostra "Está demorando mais do que o normal" depois de 3 min e oferece "Verificar agora" e "Gerar de novo". | Reabrir a conexão (com backoff) quando `publicar` falhar em `bordas/broker/rabbitmq.py`/`publicar_pendentes`; healthcheck do worker que falhe quando a publicação parar; teste com broker que derruba a conexão. |
| L-10 | DIVERGE | Relatório: não há "dias com Momentos" (o mockup mostra "12 Momentos em 9 de 30 dias"). | Omitido; mostra só o total e a cobertura. | Acrescentar `dias_com_momentos` às contagens. |
| L-11 | MOCK | "Salvar em PDF" não tem endpoint. | `window.print()` com CSS de impressão (só o conteúdo do relatório). | Manter assim no protótipo; PDF no servidor só se o produto exigir. |
| L-12 | DIVERGE | Desfazer a partir das listas de Momentos/Memórias é impossível: as listagens não expõem `acao_id` e o histórico do chat não devolve `efeitos`. | O cartão de gravação com "Desfazer" só existe na sessão do chat em que a gravação aconteceu; depois mostra "Ver em Momentos/Memórias". Arquivar memória tem Desfazer próprio (restaurar). | Devolver `acao_id`/`desfazivel` nas listagens, ou `efeitos` no histórico. |
| L-13 | DIVERGE | `POST /v1/acoes/{id}/desfazer` não recebe revisão esperada. | Trata 409/404 pelo estado devolvido ("Isto mudou em outro lugar"). | Avaliar se a spec (§4) pede revisão também aqui. |
| L-14 | DIVERGE | `turno_falhou` (503) é **terminal** no servidor: repetir com a mesma chave devolve a mesma falha. | 1ª vez: "Tentar de novo" (mesma chave, pode ser transitório). Se falhar de novo no mesmo turno: "Enviar como nova mensagem" (chave nova, por ação explícita) com aviso para conferir Momentos antes. | Esclarecer na spec se um turno falho pode ser reaberto com a mesma chave. |
| L-15 | DIVERGE | O limite de buscas de Apoio (5 por 10 min por conta) é por conta, não por turno. | Tela "Muitas buscas em pouco tempo" mantendo CVV/SAMU. Os testes E2E reconhecem o 429 e se pulam; `E2E_CONTA=dev-2` usa a outra conta. | Confirmar se o limite deve valer para uma pessoa em crise. |
| L-16 | DIVERGE | A tentativa por categoria do Apoio ("Tentar de novo" em `parcial`) refaz a busca inteira. | Refaz tudo (gasta mais uma busca do limite). | Aceitar `categorias` no corpo de `/v1/apoio-proximo`. |
| L-17 | DECISÃO | Busca por CEP/cidade no Apoio conflita com a spec (a busca usa coordenadas; endereço digitado implicaria geocodificação por terceiros). | Atrás de `VITE_FEATURE_APOIO_CEP` (desligada), com selo "a decidir"; sem integração. | Decidir produto + privacidade (DECISOES.md #6) antes de implementar. |
| L-18 | DIVERGE | A API não informa se os provedores (LLM/JEV/Places) são falsos ou reais. | O banner diz só "LOCAL · API local com token de DEV" (antes afirmava "provedores falsos", o que era falso com `dev-real.ps1`). | Expor `provedores: fake\|real` em `/v1/limites` ou `/ready` no modo local, e o banner passa a mostrar o valor. |
| L-19 | DIVERGE | `GET /v1/chats/{id}/mensagens`: a ordem/paginação do histórico não está documentada (cursor para mensagens mais antigas). | Assume o cursor como "mais antigas"; só carrega a primeira página no início. | Documentar a ordem e o sentido do cursor no OpenAPI. |
| L-20 | MOCK | "Pequena ação" sugerida pelo mockup (ex.: respirar) não tem contrato. | Não implementada; sem tela simulada. | Definir contrato (tipo `efeito` próprio?) se o produto quiser. |

## O que ficou em mock

- **Termos**: aceite em `localStorage` (L-01), por conta; o "Sair" da tela de termos limpa a sessão.
- **Login por e-mail/senha**, criar conta, esqueci a senha (L-03).
- **`VITE_USE_MOCK=true`** só liga o selo "modo mock". **Não existe API simulada completa**: sem a API real no ar, o protótipo mostra os estados de erro/offline, não dados falsos. (Decisão consciente: um mock paralelo duplicaria regras do servidor, o que o Prompt 3 proíbe.)
- **PDF** por impressão do navegador (L-11).
- **Concluir check-in** (`POST /v1/chats/{id}/concluir`) existe na API local e é usado de verdade; o flag `VITE_FEATURE_FECHAMENTO` só esconde a tela se o dono do produto quiser desligar.

## Verificação feita (sem promessa além disso)

- `npm run build` (tipos + produção) limpo; 5 testes unitários de datas (Vitest).
- 16 testes E2E (Playwright) contra a API local real com provedores falsos: login/`GET /v1/me`; isolamento entre `dev-1` e `dev-2`;
  sessão expirada (401 → login); Momento salvo **antes** da resposta + Desfazer; 503 com mesma chave e depois chave nova;
  alerta de risco sem cartão de gravação; Apoio (encontrado, parcial, sem resultados, indisponível) com `tel:188`/`tel:192` sempre presentes
  e coordenadas ausentes de storage/URL; concluir apaga a conversa (`conversa: null` na API) e "Agora não" não apaga;
  Memórias (criar, arquivar com Desfazer, restaurar); edição de Momento; Anamnese sem criar Momentos nem gravar "prefiro não responder";
  Relatório (pronto, mesmo id ao repetir, período invertido barrado); Ajustes (apagar conta com 2 passos **sem confirmar**, exportar, sair).
- **Não coberto por teste automatizado**: conflito 409 de edição de Momento/Memória e da Anamnese (implementados; exercitar à mão, pois dependem de edição concorrente
  e de L-06), exclusão de conta de ponta a ponta (a conta de seed não é apagada de propósito), tela Termos completos, acessibilidade por leitor de tela
  (foram aplicados `aria-live`, foco inicial seguro e alvos ≥ 44 px, mas sem auditoria automática), contraste AA (revisado a olho nas capturas, não medido).

## Decisões que dependem de você

1. **L-06 (bloqueio)**: devolver `revisao` no Momento? Sem isso a edição/exclusão de Momentos só é segura numa única sessão.
2. **L-09 (bloqueio operacional)**: reconexão do worker e healthcheck do consumo.
3. **L-02**: campos de `/v1/me` (nome, e-mail, fuso). O consentimento (L-01) já tem endpoint próprio; falta decidir se a API deve bloquear as demais rotas sem aceite.
4. **L-05**: o atalho "Preciso de ajuda agora" deve poder buscar unidades sem um alerta?
5. **L-17**: busca por CEP/cidade no Apoio (produto + privacidade).
6. **L-14**: um turno com falha técnica pode ser reaberto com a mesma chave?
7. **L-20**: haverá "pequena ação" sugerida no chat? Se sim, qual contrato.
