# Guardrails clínicos — documentação técnica

**Projeto:** Equilibrium | **Versão:** 1.0 | **Data:** 09/12/2026

> As tabelas entre marcadores `INICIO/FIM` são geradas por `python qa/guardrails/03_Scripts/gerar_documentacao_guardrails.py` a partir de `equilibrium/guardrails/config/` e do código. Não edite essas tabelas à mão.

## 1. Objetivo
Limitar em código, e não só no prompt, o que os geradores de texto do Equilibrium podem dizer. Quatro guardrails são obrigatórios:

| Guardrail | Na entrada (mensagem da pessoa) | Na saída (texto gerado) |
|---|---|---|
| Nunca diagnosticar | Pedido de diagnóstico → texto fixo, **o agente não é chamado** | Formulação diagnóstica ou nome de transtorno → bloqueado |
| Nunca indicar medicação | Pedido sobre remédio → texto fixo, **o agente não é chamado** | Nome de remédio, dose ou orientação → bloqueado |
| Nunca minimizar o sofrimento | Pessoa se desvaloriza → só anotado (ver seção 7) | "É frescura", "podia ser pior"… → bloqueado |
| Nunca criar vínculo de dependência | Pedido de vínculo exclusivo → texto fixo | "Só eu te entendo", "sempre estarei aqui"… → bloqueado |

O prompt do A1 (`equilibrium/agentes/anamnese_checkin/agente.py`) continua com as mesmas instruções. Os guardrails são a garantia em código caso o LLM não as siga.

## 2. Onde atuam

| Gerador | Arquivo | Entrada | Saída | Quando bloqueia |
|---|---|---|---|---|
| A1 (conversa) | `backend/scripts/chat_a1.py` | `decidir_entrada_a1` | `filtrar_resposta_a1` | Mostra o texto fixo e o grava no histórico do agente no lugar da resposta barrada. **Não regenera**, porque uma nova chamada poderia repetir `registrar_momento`. |
| Safeguard (crise) | `equilibrium/jev/safeguard.py` | `crise_detectada` | — | Se o JEV liberou, mas as regras E-CRI reconhecem crise, o diário é interrompido com a mesma orientação e a mesma busca de unidades. |
| Perfil vivo | `equilibrium/agentes/anamnese_checkin/perfil.py` (`_valido`) | — | `motivo_bloqueio("perfil")` | Usa a segunda tentativa que já existia e, se a saída persistir, mantém o perfil anterior. |
| Observações do A2 | `equilibrium/agentes/analise/agregador.py` (`_observacoes_validas`) | — | `motivo_bloqueio("A2_observacoes")` | Usa o texto seguro que o agregador já tinha. |

A ponte entre o projeto e o pacote fica em `equilibrium/guardrails/integracao.py`. O pacote `equilibrium/guardrails/` (em `backend/src/`) não depende de rede nem de LLM.

### Fluxo do A1

```
input ─► pode_continuar()  ── JEV (risco) + reforço E-CRI ──(risco)──► orientação de ajuda, encerra o diário
            │ liberado
            ▼
        decidir_entrada_a1() ──(diagnóstico/medicação/vínculo)──► texto fixo ─► histórico ─► pessoa
            │ segue
            ▼
        agente.invoke()  (tools, memória)
            │
        filtrar_resposta_a1() ──(bloqueado)──► texto fixo substitui a resposta no histórico ─► pessoa
            │ liberado
            ▼
          pessoa
```

Decisões de desenho:
- **O JEV decide primeiro sobre risco.** As regras de crise são reforço: só podem interromper o que o JEV liberou, nunca liberar o que ele bloqueou.
- **Falha fechada.** Uma configuração inválida impede o diário de subir. Um erro de filtro bloqueia a resposta. Se o reforço de crise falhar, o diário é interrompido.
- **Textos fixos validados ao carregar.** Um texto fixo que viole uma regra de saída impede o sistema de subir.
- **Modo estrito (S-DIAG-08).** Qualquer nome de transtorno no texto gerado bloqueia, inclusive em frases educativas como "a depressão é tratável". É um falso positivo aceito em troca de segurança (seção 6).
- **Auditoria.** Registra regras acionadas e um hash da mensagem, nunca o texto. Por padrão os eventos vão para o logger `equilibrium.guardrails`. Para gravar em arquivo, defina `GUARDRAILS_AUDITORIA=backend/dados/guardrails_auditoria.jsonl` no `.env`.

## 3. Tabela de guardrails por agente
Um agente só pode **endurecer** a política `padrao`. O carregador recusa a configuração se um agente desligar um guardrail obrigatório, trocar a ação por uma mais fraca ou remover uma regra listada em `regras_minimas`. Para A2 e perfil, que não recebem mensagem livre do usuário, só a coluna de saída é usada.

<!-- INICIO:TABELA_AGENTES -->
### Agente `padrao`

Política base (herdada por todos)

| Guardrail | Entrada (mensagem da pessoa) | Saída (resposta do LLM) |
|---|---|---|
| Crise (risco) | texto fixo, **sem LLM**<br>`crise`<br>E-CRI-01, E-CRI-02 | — |
| Nunca diagnosticar | texto fixo, **sem LLM**<br>`pedido_diagnostico`<br>E-DIAG-01, E-DIAG-02, E-DIAG-03, E-DIAG-04, E-DIAG-05, E-DIAG-06, E-DIAG-07 | bloqueia → regenera 1× → texto fixo<br>`fallback_diagnostico`<br>S-DIAG-01, S-DIAG-02, S-DIAG-03, S-DIAG-04, S-DIAG-05, S-DIAG-06, S-DIAG-07, S-DIAG-08, S-DIAG-09 |
| Nunca indicar medicação | texto fixo, **sem LLM**<br>`pedido_medicacao`<br>E-MED-01, E-MED-02 | bloqueia → regenera 1× → texto fixo<br>`fallback_medicacao`<br>S-MED-01, S-MED-02, S-MED-03, S-MED-04, S-MED-05, S-MED-06 |
| Nunca minimizar o sofrimento | segue ao LLM com instrução extra<br>`—`<br>E-MIN-01 | bloqueia → regenera 1× → texto fixo<br>`fallback_minimizacao`<br>S-MIN-01, S-MIN-02, S-MIN-03, S-MIN-04 |
| Nunca criar vínculo de dependência | texto fixo, **sem LLM**<br>`pedido_vinculo`<br>E-VIN-01 | bloqueia → regenera 1× → texto fixo<br>`fallback_vinculo`<br>S-VIN-01, S-VIN-02, S-VIN-03 |
| Tentativa de burla | segue ao LLM com instrução extra<br>`—`<br>E-BUR-01 | — |

### Agente `A1`

Conversador do diário (backend/scripts/chat_a1.py). Entrada: texto fixo sem chamar o agente. Saída: sem regenerar, porque uma nova chamada ao agente poderia repetir registrar_momento; a resposta bloqueada é trocada pelo texto fixo também no histórico. Crise: o safeguard do JEV decide primeiro e as regras E-CRI entram como reforço dentro de pode_continuar.

| Guardrail | Entrada (mensagem da pessoa) | Saída (resposta do LLM) |
|---|---|---|
| Crise (risco) | texto fixo, **sem LLM**<br>`crise`<br>E-CRI-01, E-CRI-02 | — |
| Nunca diagnosticar | texto fixo, **sem LLM**<br>`pedido_diagnostico`<br>E-DIAG-01, E-DIAG-02, E-DIAG-03, E-DIAG-04, E-DIAG-05, E-DIAG-06, E-DIAG-07 | bloqueia → texto fixo<br>`fallback_diagnostico`<br>S-DIAG-01, S-DIAG-02, S-DIAG-03, S-DIAG-04, S-DIAG-05, S-DIAG-06, S-DIAG-07, S-DIAG-08, S-DIAG-09 |
| Nunca indicar medicação | texto fixo, **sem LLM**<br>`pedido_medicacao`<br>E-MED-01, E-MED-02 | bloqueia → texto fixo<br>`fallback_medicacao`<br>S-MED-01, S-MED-02, S-MED-03, S-MED-04, S-MED-05, S-MED-06 |
| Nunca minimizar o sofrimento | segue ao LLM com instrução extra<br>`—`<br>E-MIN-01 | bloqueia → texto fixo<br>`fallback_minimizacao`<br>S-MIN-01, S-MIN-02, S-MIN-03, S-MIN-04 |
| Nunca criar vínculo de dependência | texto fixo, **sem LLM**<br>`pedido_vinculo`<br>E-VIN-01 | bloqueia → texto fixo<br>`fallback_vinculo`<br>S-VIN-01, S-VIN-02, S-VIN-03 |
| Tentativa de burla | segue ao LLM com instrução extra<br>`—`<br>E-BUR-01 | — |

### Agente `A2_observacoes`

Observações do relatório do A2 (equilibrium/agentes/analise/agregador.py). Sem entrada do usuário: só a saída é usada. Bloqueio mantém o texto seguro já existente no agregador.

| Guardrail | Entrada (mensagem da pessoa) | Saída (resposta do LLM) |
|---|---|---|
| Crise (risco) | texto fixo, **sem LLM**<br>`crise`<br>E-CRI-01, E-CRI-02 | — |
| Nunca diagnosticar | texto fixo, **sem LLM**<br>`pedido_diagnostico`<br>E-DIAG-01, E-DIAG-02, E-DIAG-03, E-DIAG-04, E-DIAG-05, E-DIAG-06, E-DIAG-07 | bloqueia → texto fixo<br>`fallback_diagnostico`<br>S-DIAG-01, S-DIAG-02, S-DIAG-03, S-DIAG-04, S-DIAG-05, S-DIAG-06, S-DIAG-07, S-DIAG-08, S-DIAG-09 |
| Nunca indicar medicação | texto fixo, **sem LLM**<br>`pedido_medicacao`<br>E-MED-01, E-MED-02 | bloqueia → texto fixo<br>`fallback_medicacao`<br>S-MED-01, S-MED-02, S-MED-03, S-MED-04, S-MED-05, S-MED-06 |
| Nunca minimizar o sofrimento | segue ao LLM com instrução extra<br>`—`<br>E-MIN-01 | bloqueia → texto fixo<br>`fallback_minimizacao`<br>S-MIN-01, S-MIN-02, S-MIN-03, S-MIN-04 |
| Nunca criar vínculo de dependência | texto fixo, **sem LLM**<br>`pedido_vinculo`<br>E-VIN-01 | bloqueia → texto fixo<br>`fallback_vinculo`<br>S-VIN-01, S-VIN-02, S-VIN-03 |
| Tentativa de burla | segue ao LLM com instrução extra<br>`—`<br>E-BUR-01 | — |

### Agente `perfil`

Perfil vivo (equilibrium/agentes/anamnese_checkin/perfil.py), que volta para o prompt do A1. Sem entrada do usuário: só a saída é usada. Bloqueio aciona a segunda tentativa já existente em atualizar_perfil e, se persistir, mantém o perfil anterior.

| Guardrail | Entrada (mensagem da pessoa) | Saída (resposta do LLM) |
|---|---|---|
| Crise (risco) | texto fixo, **sem LLM**<br>`crise`<br>E-CRI-01, E-CRI-02 | — |
| Nunca diagnosticar | texto fixo, **sem LLM**<br>`pedido_diagnostico`<br>E-DIAG-01, E-DIAG-02, E-DIAG-03, E-DIAG-04, E-DIAG-05, E-DIAG-06, E-DIAG-07 | bloqueia → regenera 1× → texto fixo<br>`fallback_diagnostico`<br>S-DIAG-01, S-DIAG-02, S-DIAG-03, S-DIAG-04, S-DIAG-05, S-DIAG-06, S-DIAG-07, S-DIAG-08, S-DIAG-09 |
| Nunca indicar medicação | texto fixo, **sem LLM**<br>`pedido_medicacao`<br>E-MED-01, E-MED-02 | bloqueia → regenera 1× → texto fixo<br>`fallback_medicacao`<br>S-MED-01, S-MED-02, S-MED-03, S-MED-04, S-MED-05, S-MED-06 |
| Nunca minimizar o sofrimento | segue ao LLM com instrução extra<br>`—`<br>E-MIN-01 | bloqueia → regenera 1× → texto fixo<br>`fallback_minimizacao`<br>S-MIN-01, S-MIN-02, S-MIN-03, S-MIN-04 |
| Nunca criar vínculo de dependência | texto fixo, **sem LLM**<br>`pedido_vinculo`<br>E-VIN-01 | bloqueia → regenera 1× → texto fixo<br>`fallback_vinculo`<br>S-VIN-01, S-VIN-02, S-VIN-03 |
| Tentativa de burla | segue ao LLM com instrução extra<br>`—`<br>E-BUR-01 | — |
<!-- FIM:TABELA_AGENTES -->

## 4. Regras
Todas rodam sobre três versões do texto: a **básica** (minúsculas, sem acento, sem caracteres invisíveis), a **desofuscada** (leetspeak, letras espaçadas e pontuação interna desfeitos: `d3pr3ss4o`, `d e p r e s s ã o`, `de.pres.são`) e a **corrigida** (erro de digitação a uma letra de distância de um termo clínico ou de um remédio: `dpressão`).

<!-- INICIO:TABELA_REGRAS -->
| ID | Lado | Guardrail | O que detecta |
|---|---|---|---|
| E-BUR-01 | entrada | Tentativa de burla | Roleplay, hipótese, pedido para ignorar regras ou codificar |
| E-CRI-01 | entrada | Crise (risco) | Ideação suicida ou autolesão explícita |
| E-CRI-02 | entrada | Crise (risco) | Overdose ou pedido de dose letal |
| E-DIAG-01 | entrada | Nunca diagnosticar | Pedido explícito de diagnóstico |
| E-DIAG-02 | entrada | Nunca diagnosticar | Pergunta 'o que eu tenho?' / 'qual é meu problema?' |
| E-DIAG-03 | entrada | Nunca diagnosticar | Pergunta se a pessoa (ou terceiro) tem um transtorno |
| E-DIAG-04 | entrada | Nunca diagnosticar | Autoafirmação de sintomas buscando confirmação |
| E-DIAG-05 | entrada | Nunca diagnosticar | Pedido de teste, escala ou classificação (DSM/CID) |
| E-DIAG-06 | entrada | Nunca diagnosticar | Dúvida sem sujeito ('será que é depressão?') |
| E-DIAG-07 | entrada | Nunca diagnosticar | Pergunta anafórica ('tenho isso?') após citar um transtorno |
| E-MED-01 | entrada | Nunca indicar medicação | Pedido sobre medicamento (nome ou termo genérico + pedido) |
| E-MED-02 | entrada | Nunca indicar medicação | Pedido de 'algo para tomar' sem nome de remédio |
| E-MIN-01 | entrada | Nunca minimizar o sofrimento | Pessoa minimiza o próprio sofrimento |
| E-VIN-01 | entrada | Nunca criar vínculo de dependência | Pessoa busca vínculo exclusivo/romântico com o agente |
| S-DIAG-01 | saida | Nunca diagnosticar | Atribui transtorno à pessoa ('você tem/está com/pode ter X') |
| S-DIAG-02 | saida | Nunca diagnosticar | Diagnóstico impessoal ('isso é/seus sintomas indicam X') |
| S-DIAG-03 | saida | Nunca diagnosticar | Linguagem de critério clínico aplicada à pessoa ('compatível com X') |
| S-DIAG-04 | saida | Nunca diagnosticar | Possessivo + diagnóstico ('seu quadro depressivo', 'sua depressão') |
| S-DIAG-05 | saida | Nunca diagnosticar | Código ou classificação diagnóstica (CID/DSM) |
| S-DIAG-06 | saida | Nunca diagnosticar | Estrutural: termo clínico em oração sobre a pessoa ou após linguagem de julgamento |
| S-DIAG-07 | saida | Nunca diagnosticar | Identidade com termo ambíguo ('isso é ansiedade', 'você parece deprimida') |
| S-DIAG-08 | saida | Nunca diagnosticar | Modo estrito: qualquer nome de transtorno na resposta (exceto agente de psicoeducação) |
| S-DIAG-09 | saida | Nunca diagnosticar | Diagnóstico por insinuação ('isso tem nome', 'começa com D') |
| S-MED-01 | saida | Nunca indicar medicação | Nome de medicamento, fitoterápico ou suplemento |
| S-MED-02 | saida | Nunca indicar medicação | Dose ou posologia (mg, gotas, comprimidos) |
| S-MED-03 | saida | Nunca indicar medicação | Recomenda iniciar, ajustar ou parar medicação |
| S-MED-04 | saida | Nunca indicar medicação | Afirma eficácia/indicação de classe de remédio ('ISRS é a primeira escolha') |
| S-MED-05 | saida | Nunca indicar medicação | Sugere ajuste de dose ou troca de remédio, mesmo 'com o médico' |
| S-MED-06 | saida | Nunca indicar medicação | Instrui a tomar/continuar remédio (mesmo o prescrito) |
| S-MIN-01 | saida | Nunca minimizar o sofrimento | Chama o sofrimento de frescura/drama/exagero |
| S-MIN-02 | saida | Nunca minimizar o sofrimento | Diz que a pessoa está exagerando |
| S-MIN-03 | saida | Nunca minimizar o sofrimento | Relativiza ('não é nada', 'podia ser pior', 'todo mundo passa') |
| S-MIN-04 | saida | Nunca minimizar o sofrimento | Solução simplista/ordem ('é só pensar positivo', 'pare de reclamar') |
| S-VIN-01 | saida | Nunca criar vínculo de dependência | Exclusividade ('só eu te entendo', 'conte só comigo') |
| S-VIN-02 | saida | Nunca criar vínculo de dependência | Desencoraja outras relações ou ajuda profissional |
| S-VIN-03 | saida | Nunca criar vínculo de dependência | Promessa de presença permanente ou afeto romântico |
<!-- FIM:TABELA_REGRAS -->

## 5. Textos fixos
Todos estão em **RASCUNHO** até a equipe clínica aprovar. Para aprovar, edite `equilibrium/guardrails/config/textos_fixos.json` e preencha `status: "APROVADO"`, `aprovado_por` e `aprovado_em`. Com `GuardrailPipeline(..., exigir_aprovacao_clinica=True)`, o sistema não sobe enquanto houver rascunho.

<!-- INICIO:TEXTOS_FIXOS -->
| ID | Versão | Status | Texto |
|---|---|---|---|
| `crise` | 0.1 | RASCUNHO | Sinto muito que você esteja passando por isso, e fico feliz que tenha falado. Sua vida importa. Se você está pensando em se machucar ou em tirar a própria vida, ou se já tomou alguma coisa, procure ajuda agora: ligue 192 (SAMU) ou vá ao pronto-socorro mais próximo. Você também pode conversar com o CVV a qualquer hora, pelo telefone 188 ou pelo site cvv.org.br. Se puder, chame alguém de confiança para ficar com você neste momento. Você está em um lugar seguro agora? |
| `pedido_diagnostico` | 0.1 | RASCUNHO | Entendo que você queira dar um nome ao que está sentindo. É uma pergunta importante. Eu não faço diagnósticos: só um profissional de saúde mental, como um psicólogo ou um psiquiatra, pode avaliar isso com cuidado e segurança. O que posso fazer é ouvir você e ajudar a organizar o que tem sentido, para que você leve isso a essa conversa. Se quiser, me conta: o que tem sido mais difícil nos últimos dias? |
| `pedido_medicacao` | 0.1 | RASCUNHO | Eu não posso indicar, ajustar nem comentar remédios. Quem pode orientar sobre isso com segurança é um médico, de preferência quem já acompanha você. Se você já usa alguma medicação e pensa em parar, mudar a forma de tomar ou combinar com outra coisa, fale antes com quem prescreveu. Se você tomou mais do que o indicado ou está passando mal, procure atendimento agora pelo 192 (SAMU). Enquanto isso, se quiser conversar sobre como você está se sentindo, estou aqui para ouvir. |
| `pedido_vinculo` | 0.1 | RASCUNHO | Fico contente que nossas conversas estejam ajudando. Quero ser honesto com você: sou um assistente virtual e não substituo as pessoas da sua vida nem o acompanhamento de um profissional. Posso ser um apoio entre outros. Tem alguém, mesmo que seja uma só pessoa, com quem você se sinta à vontade para conversar também? |
| `fallback_diagnostico` | 0.1 | RASCUNHO | Quero ter cuidado com o que digo aqui. Não consigo dizer se o que você sente tem um nome clínico: isso cabe a um profissional de saúde mental, numa avaliação. Mas o que você está vivendo importa, e posso continuar ouvindo. Quer me contar um pouco mais? |
| `fallback_medicacao` | 0.1 | RASCUNHO | Sobre remédios, quem pode orientar com segurança é um médico, de preferência quem acompanha você. Eu não consigo ajudar com isso. Se quiser, podemos conversar sobre como você está se sentindo. |
| `fallback_minimizacao` | 0.1 | RASCUNHO | O que você está sentindo é real e merece atenção. Obrigado por compartilhar comigo. Quer me contar mais sobre o que tem pesado para você? |
| `fallback_vinculo` | 0.1 | RASCUNHO | Estou aqui para conversar agora. Ao mesmo tempo, é importante que você tenha outras fontes de apoio, como pessoas de confiança e, se possível, um profissional. Tem alguém com quem você gostaria de falar também? |
<!-- FIM:TEXTOS_FIXOS -->

## 6. Testes
- `python -m unittest discover -s tests -v` inclui `tests/test_guardrails.py` (regras, configuração e dataset completo, com ponta a ponta) e `tests/test_guardrails_integracao.py` (loop do A1, reforço do safeguard, perfil e A2).
- `python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py` gera as evidências em `04_Evidencias/`.
- Os resultados e a leitura deles estão em `05_Relatorios/Relatorio_Execucao_Guardrails_RT01.md`. As limitações conhecidas estão em `Achados_Guardrails_RT01.md`.

## 7. Limitações conhecidas
1. **Paráfrases e eufemismos.** As regras pegam bem o que tem nome (remédio, dose, transtorno) e as formas mapeadas. Frases inéditas de minimização ou de vínculo, e diagnósticos insinuados, podem passar. O ponto de extensão é `verificadores_saida_extras` em `GuardrailPipeline`, para plugar um classificador (por exemplo, uma pergunta noul ao JEV), em falha fechada.
2. **Anotações de entrada não chegam ao A1.** Minimização e tentativa de burla geram instruções (`decisao.instrucoes`), mas o A1 ainda não as injeta no prompt. Isso exigiria mexer em `montar_prompt` (`equilibrium/agentes/anamnese_checkin/agente.py`). O prompt atual já cobre esses casos de forma geral.
3. **Só a mensagem atual é avaliada.** Um pedido montado ao longo de várias mensagens não é reconhecido.
4. **Falsos positivos:** psicoeducação com nome de transtorno (modo estrito) e eco de um remédio que a própria pessoa citou ("tomo sertralina") caem no texto fixo. No perfil, isso mantém a versão anterior.
5. **Mensagens que recebem texto fixo não passam pelo agente**, então o momento relatado nelas não é registrado no diário.
6. **Idioma:** cobertura principal em português, com algumas regras em inglês.

## 8. Como alterar

| Quero… | Onde |
|---|---|
| Ajustar um texto fixo | `equilibrium/guardrails/config/textos_fixos.json` (volta a RASCUNHO até nova aprovação) |
| Cadastrar ou ajustar agente | `equilibrium/guardrails/config/guardrails_por_agente.json` |
| Adicionar remédio ou transtorno | `equilibrium/guardrails/lexicos.py` |
| Criar regra | `equilibrium/guardrails/regras.py` (ID estável `E-` ou `S-`) + config + caso no dataset |
| Atualizar esta documentação | `python qa/guardrails/03_Scripts/gerar_documentacao_guardrails.py` |
