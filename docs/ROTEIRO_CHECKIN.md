# Roteiro do check-in (5 etapas)

O check-in segue um roteiro fixo. **As perguntas e a ordem são do backend, não do modelo.**

| # | Etapa | Pergunta geral (sem dado no Perfil) |
|---|---|---|
| 1 | Ocupação | Como anda o seu dia a dia, no trabalho ou nos estudos? |
| 2 | Lazer e bem-estar | Como você aproveitou o seu tempo livre hoje? |
| 3 | Convívio social | Você teve alguma interação social hoje, com colegas, familiares ou amigos? |
| 4 | Sono | Como você classifica a qualidade do seu sono na noite passada, e como está o seu nível de energia hoje? |
| 5 | Situações desafiadoras | Existe alguma situação que está gerando preocupação, estresse ou cansaço emocional hoje? |

## Como funciona

- Cada resposta do assistente tem duas partes: um **comentário curto do modelo** (reconhece o que a pessoa disse, usa as
  ferramentas de sempre) e **a pergunta da próxima etapa, acrescentada pelo backend palavra por palavra** depois dos
  guardrails de saída. Perguntas que o modelo fizer por conta própria são removidas da resposta.
- **A etapa é derivada do histórico**: a resposta N do assistente pergunta a etapa N (orientações de risco não contam).
  Nada é gravado à parte; conversa e roteiro nunca divergem. Terminadas as 5, o assistente volta a conversar livremente.
- **Personalização pelo Perfil** (nas palavras da própria pessoa, sem interpretar nem classificar):
  - Ocupação: "Como anda o trabalho?", "Como anda a faculdade?" ou "Como anda o trabalho e a faculdade?".
  - Lazer: "Você registrou no seu perfil: “…”. Como foi isso hoje?".
  - Convívio: "Você teve alguma interação com {pessoa da rede de apoio} hoje?".
  - Situações: "Sobre o que você contou (“…”): como você tem lidado com isso hoje?".
- **Risco e privacidade**: a triagem e os guardrails rodam antes e não mudam. Alerta de risco interrompe o roteiro (nenhuma
  pergunta é acrescentada e o modelo não é chamado). O modelo recebe só o *tema* da etapa, nunca a pergunta nem o texto do
  Perfil citado nela.
- **Encerrar**: se a pessoa pede para parar ("quero encerrar", "tchau", "chega por hoje"), nenhuma pergunta é acrescentada.
- Os dados que a pessoa citar em cada etapa seguem o fluxo de sempre (Momentos e propostas de memória do Perfil, com
  efeitos e Desfazer). Isso alimenta as perguntas personalizadas dos próximos check-ins.

## Configuração

`EQ_ROTEIRO=0` volta à conversa livre. Padrão: ligado (inclusive no modo local com provedores falsos).
Código: `backend/src/equilibrium/agentes/anamnese_checkin/roteiro.py`; integração em `turno.py`. Testes: `backend/tests/test_roteiro.py`.

## Questionário `anamnese-v2`

A v2 (`dominio/formularios/anamnese-v2.json`) mantém os 8 campos da v1 (mesmos ids e chaves; respostas já dadas continuam
valendo) e acrescenta as 4 áreas do roteiro, todas opcionais e não sensíveis:

| Campo | Tipo | Alimenta a pergunta de |
|---|---|---|
| `ocupacao` | múltipla (trabalho, faculdade/estudos, outra) | Ocupação |
| `lazer_bem_estar` | texto curto | Lazer e bem-estar |
| `convivio_social` | múltipla (colegas, familiares, amigos, outras) | Convívio social |
| `situacoes_desafiadoras` | texto curto | Situações desafiadoras (só contexto declarado; sem alerta, nota ou tendência) |

O sono segue no `sono_recente` (sensível, sob a flag `ONBOARDING_PERGUNTA_SONO`). `VERSAO_ATUAL` passou para v2; a v1 continua
disponível e imutável. Instalações existentes passam a servir a v2 depois de `python backend/scripts/publicar_formulario.py`
(o `dev.ps1`/`dev-real.ps1` já fazem isso no seed).

## Pendente

- Revisão profissional (psicologia) do texto das perguntas e das opções da v2; sem validação clínica.
- Fechamento do roteiro: hoje o modelo conversa livremente depois da etapa 5; um texto fixo de encerramento é opcional.
