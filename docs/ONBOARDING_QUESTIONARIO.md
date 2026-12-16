# Questionário de onboarding `anamnese-v1`

> **Rascunho sem validação clínica.** Os textos abaixo foram escritos para a engenharia e precisam de **revisão
> profissional (psicologia)** antes do lançamento. Nenhuma pergunta usa escala validada, pontuação, nível,
> tendência, classificação ou alerta. O esquema executável é `backend/src/equilibrium/dominio/formularios/anamnese-v1.json`
> (o hash do arquivo entra no manifesto de execução). Uma versão publicada é **imutável**: mudar qualquer texto,
> opção ou regra cria `anamnese-v2`.

## Princípios

- **Tudo opcional.** "Prefiro não responder" é **omitir o campo**: preserva o valor anterior e nunca vira texto
  gravado (`"prefiro_nao_responder"` enviado como valor é recusado com 422).
- **Só se pergunta o que o assistente usa.** Cada campo tem `uso` documentado.
- **Fora do questionário, de propósito:** diagnóstico, medicação, trauma, ideação suicida, orientação sexual,
  religião, renda e idade exata. Risco é papel da triagem no chat.
- **O onboarding nunca cria Momentos**, não aciona a classificação emocional nem a triagem.
- **Campos de escolha** aceitam também um texto livre opcional ("Escrever com minhas palavras", até 200
  caracteres), que acompanha ou substitui a escolha.
- Cada resposta vira um item do Perfil (`origem = onboarding`, chave semântica estável `onboarding.<nome>`,
  `declarado_em` e `atualizado_em`). Itens arquivados não vão ao modelo.

## Campos

| # | `id_campo` / chave semântica | Pergunta (texto exibido) | Resposta | Tipo de memória | `uso` |
|---|---|---|---|---|---|
| 1 | `nome_preferido` / `onboarding.nome_preferido` | Como você quer ser chamado(a)? | texto, 1 a 40 caracteres, uma linha | `identificacao_preferencia` | tratamento nas conversas |
| 2 | `estilo_conversa` / `onboarding.estilo_conversa` | Como você prefere conversar? | escolha única (abaixo) | `identificacao_preferencia` | ritmo e estilo do assistente |
| 3 | `motivo_uso` / `onboarding.motivo_uso` | O que te trouxe ao Equilibrium? | múltipla escolha (abaixo) | `objetivo_contexto` | direcionar o foco das conversas |
| 4 | `momento_do_dia` / `onboarding.momento_do_dia` | Em que momento do dia você costuma preferir registrar? | escolha única (abaixo) | `objetivo_contexto` | organizar o hábito do check-in |
| 5 | `rede_apoio` / `onboarding.rede_apoio.<nome>` | Quem são as pessoas com quem você pode contar? (ex.: "Clara, minha irmã") | lista de até 5 `{nome_ou_apelido, relacao}`, cada texto até 60 caracteres | `pessoas_rede_apoio` | recuperar quando a pessoa ou o tema de apoio for relevante |
| 6 | `assuntos_a_evitar` / `onboarding.assuntos_a_evitar` | Tem algum assunto que prefere que eu não puxe sozinho? | texto livre, até 300 caracteres | `limites_declarados` | respeitar limites ao selecionar contexto e orientar o assistente |
| 7 | `areas_de_interesse` / `onboarding.areas_de_interesse` | Quais áreas da vida você mais quer acompanhar? | múltipla escolha (abaixo) | `objetivo_contexto` | alinhar o foco com as categorias dos Momentos |
| 8 | `sono_recente` / `onboarding.sono_recente` | Como tem sido o seu sono nas últimas semanas? | escolha única (abaixo) | `objetivo_contexto` | somente contexto declarado, com data |

### Opções (valor enviado → texto exibido)

- **2 · `estilo_conversa`:** `uma_pergunta_por_vez` "Uma pergunta por vez" · `respostas_longas` "Respostas mais longas e
  detalhadas" · `mais_ouvir` "Prefiro mais ouvir do que ser perguntado(a)".
- **3 · `motivo_uso`:** `organizar_sentimentos` "Organizar o que sinto" · `lembrar_acontecimentos` "Lembrar do que
  aconteceu" · `entender_padroes` "Entender padrões ao longo do tempo" · `desabafar` "Desabafar" · `outro` "Outro
  motivo" (com texto livre).
- **4 · `momento_do_dia`:** `manha` "de manhã" · `tarde` "à tarde" · `noite` "à noite" · `varia` "em horários variados".
- **7 · `areas_de_interesse`:** `trabalho_estudos` "Trabalho e estudos" · `relacoes` "Família e relacionamentos" ·
  `corpo_saude` "Saúde e corpo" · `rotina_lazer` "Rotina e lazer" · `outro` "Outra área".
- **8 · `sono_recente`:** `durmo_bem` "Durmo bem" · `acordo_varias_vezes` "Acordo várias vezes" ·
  `dificuldade_para_dormir` "Tenho dificuldade para dormir". "Prefiro não responder" = omitir o campo.

> **Divergência avisada (item 7):** o pedido listava `familia`, `relacionamentos`, `saude`, `rotina`, `outra`. Os
> valores foram **alinhados às categorias de Momento que já existem no código** (`trabalho_estudos`, `relacoes`,
> `corpo_saude`, `rotina_lazer`, `outro`), como o pedido mandava. Consequência: "família" e "relacionamentos" são
> uma opção só (`relacoes`), porque o Momento não as distingue. Um teste garante que as opções são exatamente as
> categorias do código. Se o produto quiser separá-las, é preciso criar a categoria no Momento primeiro.

## Justificativa de cada campo

1. **Nome preferido.** O assistente precisa saber como chamar a pessoa; é a identidade declarada para esse uso.
2. **Estilo de conversa.** A spec cita "prefiro uma pergunta por vez" como exemplo de preferência de uso geral.
3. **Motivo de uso.** Ajuda a direcionar o foco sem inferir nada sobre a pessoa; é objetivo declarado.
4. **Momento do dia.** Só organiza o hábito do check-in (lembretes futuros); sem leitura clínica.
5. **Rede de apoio.** A spec cita "minha irmã Clara é alguém com quem posso contar". Recuperar quando a pessoa ou
   o tema de apoio aparecer na conversa.
6. **Assuntos a evitar.** Limite declarado (§1). Tem prioridade de uso geral: é aplicado ao selecionar contexto.
7. **Áreas de interesse.** Alinha o foco com as categorias que os Momentos já usam.
8. **Sono recente.** É a pergunta mais sensível; veja a seção seguinte.

## Pergunta 8 (sono): regras específicas

- Marcada `sensivel: true` e controlada pela flag **`ONBOARDING_PERGUNTA_SONO`**.
  - **Padrão:** ligada em `local` e `homologacao`; **desligada em produção** (e em ambiente desconhecido) **até
    aprovação**. Valor explícito vence o padrão: `ONBOARDING_PERGUNTA_SONO=1` liga, `=0` desliga.
  - Desligada, o campo **não aparece no `GET`** e o `PUT` o recusa como campo desconhecido (422).
- A resposta **não gera** alerta, nota, tendência, classificação, e **não entra em relatório nem em triagem**
  (o relatório lê só Momentos; a triagem lê só a fala do turno). Vai ao Perfil como contexto declarado e datado:
  `Em DD/MM/AAAA, declarou sobre o sono nas últimas semanas: <opção>.`
- O texto exibido é neutro e não sugere problema. Reenviar a **mesma** resposta em outro dia não revisa o item
  (a data original da declaração é mantida).

## Lista de pessoas (pergunta 5): como os itens são identificados

Cada pessoa vira **um item do Perfil** com chave `onboarding.rede_apoio.<nome normalizado>` (sem acento, em
minúsculas, espaços e símbolos viram `-`; `Seu João` → `seu-joao`). Decisões do dono do produto:

- **Mesmo nome normalizado = mesmo item.** Mudar a relação **revisa** o item e exige `revisao_esperada` dentro do
  item; grafia diferente do mesmo nome (`Cláudia` → `claudia`) também é uma alteração.
- **Renomear cria item novo** (`Clara` → `Clarinha`); o antigo permanece e a pessoa o remove pelo Perfil.
- **Item ausente de um novo envio é preservado** (omissão preserva; remover usa arquivar ou excluir no Perfil).
- O limite de 5 vale **por envio**; o total no Perfil não é limitado. Dois itens com o mesmo nome normalizado
  no mesmo envio dão 422.

## Contrato

- `GET /v1/perfil/onboarding` → `{versao_formulario, campos[], respostas{}}`. Cada campo traz `campo_id`,
  `chave_semantica`, `tipo`, `pergunta`, `obrigatorio`, `sensivel`, `ordem` e `regras` (opções e rótulos, limites).
  `respostas[campo_id]` é um item `{memoria_id, valor, texto, texto_livre, revisao, estado}`; no campo `lista` é
  `{itens: [...]}`, um por pessoa.
- `PUT /v1/perfil/onboarding` → `{versao_formulario, respostas: {campo_id: {valor, revisao_esperada, texto_livre}}}`.
  Lote validado e aplicado numa **única transação**; revisão antiga → 409 e nada muda; inválido → 422
  (`codigo`, `mensagem`, `request_id`, `campos`), sem ecoar o que foi enviado.
- Datas: de calendário (YYYY-MM-DD), no fuso IANA da conta; sem fuso válido, UTC.

## Privacidade

- Respostas e esquema não aparecem em logs nem em respostas de erro (teste com strings sentinela). Não há
  tracing de payload. O manifesto guarda **só o hash do esquema**, nunca respostas.
- **Dependência do Adendo C (desidentificação):** o texto livre vira memória do Perfil e, quando entra no contexto
  de um turno, segue a política de desidentificação por destino antes de ir a qualquer provedor. A camada de
  desidentificação ainda não foi implementada (Adendo C); até lá, `assuntos_a_evitar`, os textos livres e os
  nomes da rede de apoio **podem ir ao modelo conversacional no contexto do turno** (o item 6 da decisão #6 manda
  ligar a minimização para a Groq em homologação e local quando o Adendo C existir).

## Lembrete

Este questionário **não foi validado clinicamente**. Antes do lançamento: revisão por profissional de psicologia
(textos, opções, ordem, linguagem), decisão final sobre a pergunta 8 em produção e, se qualquer texto mudar,
publicar `anamnese-v2` em vez de editar a v1.


## Versão `anamnese-v2`

Acrescenta `ocupacao`, `lazer_bem_estar`, `convivio_social` e `situacoes_desafiadoras` (nesta ordem, em torno do `sono_recente`),
para personalizar as 5 perguntas do check-in. Detalhes em `docs/ROTEIRO_CHECKIN.md`. Os 8 campos da v1 não mudam.
