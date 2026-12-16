# PROMPT — Questionário de onboarding (anamnese inicial) v1

Você é um engenheiro sênior de backend Python. Sua tarefa é definir e implementar o **questionário de onboarding do Equilibrium** (anamnese inicial determinística), que a spec deixa em aberto.

## Antes de começar (leia, nesta ordem)

1. `docs/DECISOES.md` (decisões aprovadas; valem sobre o PDF).
2. O PDF `C:\Users\Enzo\Downloads\equilibrium-arquitetura-backend.pdf`: §1 (Perfil, "Perfil relevante e anamnese inicial", regras de curadoria, datas do domínio), §2 (tabelas `memorias_perfil`, `formularios_anamnese`/`campos_anamnese`), §3 (contratos de onboarding e erros), §6 (privacidade), §11 (matriz REQ).
3. `docs/AUDITORIA_ARQUITETURA.md` e `docs/BACKLOG.md`, para ver o que já existe do Perfil e do onboarding. Reaproveite o que existir; não duplique.

Se algo for ambíguo, **pare e me pergunte** em vez de decidir sozinho. **Não rode `git commit`, `git push` nem abra PR sem meu consentimento explícito**; ao final mostre o `git status` e uma mensagem de commit sugerida. Trabalhe no branch atual, sem trocar de branch sem me avisar.

## Princípios do questionário (não negociáveis)

- **Não clínico.** Nada de escalas validadas (PHQ-9, GAD-7 etc.), pontuação, nível, tendência, classificação ou alerta a partir das respostas. As respostas são o que a pessoa declara.
- **Tudo opcional.** Todo campo aceita omissão. "Prefiro não responder" significa **omitir o campo** (preserva o valor anterior, conforme a spec), nunca gravar o texto "prefiro não responder".
- **Só pergunte o que o assistente usa.** Cada campo tem um campo `uso` documentado. Não acrescente perguntas fora da lista abaixo sem me perguntar.
- **Sem diagnóstico, medicação, trauma, ideação suicida, orientação sexual, religião, renda ou idade exata.** Risco é papel da triagem no chat.
- **O onboarding nunca cria Momentos** e nunca aciona classificação emocional nem triagem.
- Texto livre vindo do onboarding segue a política de desidentificação por destino (docs/DECISOES.md #6 e a seção de anonimização do Prompt 2) quando for enviado a qualquer provedor.

## Esquema v1 (`anamnese-v1`)

Versão do formulário: `anamnese-v1`. Uma versão publicada é **imutável**; mudanças criam `anamnese-v2`. Cada campo tem: `id_campo`, `chave_semantica` (estável, independente da versão e do ID, formato `onboarding.<nome>`), `tipo_memoria` (um dos tipos do Perfil), `tipo_resposta`, `obrigatorio=false`, `uso`, validações e o texto exibido. Para campos de escolha, todos aceitam também um texto livre opcional ("Escrever com minhas palavras").

| # | `chave_semantica` | Pergunta (texto exibido) | Resposta | Tipo de memória | Uso |
|---|---|---|---|---|---|
| 1 | `onboarding.nome_preferido` | Como você quer ser chamado(a)? | texto curto, 1 a 40 caracteres, sem quebra de linha | identificação e preferência | tratamento nas conversas |
| 2 | `onboarding.estilo_conversa` | Como você prefere conversar? | escolha única: `uma_pergunta_por_vez` "Uma pergunta por vez" / `respostas_longas` "Respostas mais longas e detalhadas" / `mais_ouvir` "Prefiro mais ouvir do que ser perguntado(a)" | identificação e preferência | ritmo e estilo do assistente |
| 3 | `onboarding.motivo_uso` | O que te trouxe ao Equilibrium? | múltipla escolha: `organizar_sentimentos` "Organizar o que sinto" / `lembrar_acontecimentos` "Lembrar do que aconteceu" / `entender_padroes` "Entender padrões ao longo do tempo" / `desabafar` "Desabafar" / `outro` "Outro motivo" (+ texto livre se `outro`) | objetivo e contexto atual | direcionar o foco das conversas |
| 4 | `onboarding.momento_do_dia` | Em que momento do dia você costuma preferir registrar? | escolha única: `manha` / `tarde` / `noite` / `varia` | objetivo e contexto atual | organizar o hábito do check-in |
| 5 | `onboarding.rede_apoio` | Quem são as pessoas com quem você pode contar? (ex.: "Clara, minha irmã") | lista de até 5 itens `{nome_ou_apelido, relacao}`; cada item até 60 caracteres | pessoas importantes e rede de apoio | recuperar quando a pessoa ou o tema de apoio for relevante |
| 6 | `onboarding.assuntos_a_evitar` | Tem algum assunto que prefere que eu não puxe sozinho? | texto livre até 300 caracteres | limites declarados | respeitar limites ao selecionar contexto e orientar o assistente |
| 7 | `onboarding.areas_de_interesse` | Quais áreas da vida você mais quer acompanhar? | múltipla escolha: `trabalho_estudos` / `familia` / `relacionamentos` / `saude` / `rotina` / `outra` (alinhe os valores às categorias de Momento que já existem no código; me avise se divergirem) | objetivo e contexto atual | alinhar o foco com as categorias dos Momentos |
| 8 | `onboarding.sono_recente` | Como tem sido o seu sono nas últimas semanas? | escolha única: `durmo_bem` "Durmo bem" / `acordo_varias_vezes` "Acordo várias vezes" / `dificuldade_para_dormir` "Tenho dificuldade para dormir" (opção "Prefiro não responder" = omitir) | objetivo e contexto atual | **somente contexto declarado, com data** |

Regras da pergunta 8 (mais sensível):
- Marcada `sensivel: true` no esquema e controlada por flag de configuração (ex.: `ONBOARDING_PERGUNTA_SONO`): **ligada em local e homologação, desligada em produção até eu aprovar**.
- A resposta **não pode** gerar alerta, nota, tendência, classificação, nem entrar em relatório ou triagem. Só entra no Perfil como "declarou, em DD/MM/AAAA, ...".
- O texto exibido deve ser neutro, sem sugerir problema.

Os textos acima são rascunho para **revisão profissional** (psicologia) antes do lançamento. Gere `docs/ONBOARDING_QUESTIONARIO.md` com o texto exato de cada pergunta e opção, o `uso`, a justificativa de cada campo e um lembrete de que não houve validação clínica.

## O que implementar

1. **Esquema versionado em arquivo** (JSON ou YAML) no local que o repositório já usa para políticas/prompts versionados, com hash registrado (entra no manifesto da rastreabilidade, se existir).
2. **Persistência** nas tabelas `formularios_anamnese` e `campos_anamnese` (e `memorias_perfil` com `origem = onboarding`, `chave_semantica` e `versao_formulario`), via migração reversível na ferramenta decidida em docs/DECISOES.md (#4). Semeie a versão `anamnese-v1` como publicada (imutável). Reaproveite as tabelas se já existirem.
3. **`GET /v1/perfil/onboarding`:** versão em uso, esquema dos campos (para o cliente renderizar) e o estado do preenchimento já gravado por campo.
4. **`PUT /v1/perfil/onboarding`:** recebe `versao_formulario` e respostas por `id_campo`. Valida o lote contra o esquema aceito; aplica as alterações numa **única transação**; devolve os IDs e as revisões gravadas. Idempotente: reenviar a mesma resposta mantém o item sem duplicar; alterar uma resposta **revisa** o item existente. Revisão antiga devolve 409 e cancela o lote inteiro. Omissão preserva o valor anterior. Arquivar e excluir um item prevalecem sobre formulários antigos; restaurar ou recadastrar um item excluído exige ação explícita. Respostas fora do esquema ou inválidas devolvem 422 com `codigo`, `mensagem` e `request_id`.
5. **Curadoria (§1):** cada resposta vira item do Perfil com `origem=onboarding`, chave semântica estável, `declarado_em` e `atualizado_em`. Para a pergunta 5 (lista), defina uma chave por item estável (ex.: derivada do nome normalizado); se houver ambiguidade sobre como identificar um item entre reenvios, **pare e me pergunte**.
6. **Datas:** só datas de calendário, no fuso da conta (regra de datas do domínio).
7. **Contexto do turno:** as respostas entram no Perfil usado pelo chat e pela edição direta (fonte única). Itens arquivados não vão ao modelo.
8. **Privacidade:** o esquema e as respostas não aparecem em logs, spans nem métricas; a varredura com strings sentinela do REQ-13/REQ-14 deve cobrir o onboarding.
9. **Frontend:** só se `frontend-proto/` existir, faça a tela de Anamnese renderizar a partir do esquema devolvido pelo `GET`, com progresso, "Prefiro não responder" e "Escrever com minhas palavras". Se não existir, registre em `docs/PROTOTIPO_LACUNAS.md`. Não crie `frontend-proto/` por conta própria.

## Testes de aceite (escreva primeiro)

- Repetir o onboarding com as mesmas respostas não duplica memórias.
- Corrigir uma preferência pelo chat e reencontrá-la atualizada no Perfil (e no `GET`).
- Arquivar uma memória do onboarding a retira do contexto automático e permite restaurá-la.
- O onboarding não cria nenhum Momento (nem grava no ChromaDB) e não dispara triagem nem classificação.
- Omissão preserva valor anterior; "prefiro não responder" nunca vira texto gravado.
- Revisão antiga devolve 409 sem alteração parcial (a transação inteira é cancelada).
- Pergunta 8 com a flag desligada não aparece no `GET` nem é aceita no `PUT`.
- Validações: tamanhos máximos, valores fora das opções, lista da pergunta 5 acima de 5 itens, texto com quebra de linha no nome.
- Isolamento: uma conta nunca lê nem grava o onboarding de outra.
- Varredura de privacidade: nenhuma resposta aparece em logs, spans ou artefatos.

## Entrega

Código, migração, testes, esquema versionado, `docs/ONBOARDING_QUESTIONARIO.md` e atualização da nota dos itens afetados em `docs/AUDITORIA_ARQUITETURA.md` (e `docs/PROGRESSO.md`, se existir). Relate: o que ficou pronto, o resultado real da suíte, o que ficou pendente e as decisões que dependem de mim. Sem commit.
