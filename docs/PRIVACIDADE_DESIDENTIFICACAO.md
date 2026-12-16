# Desidentificação de dados pessoais (Adendo C, REQ-14)

> **O que é.** Remoção local de identificadores antes de enviar texto a provedores externos. **Não é anonimização**:
> o texto tratado continua sendo dado pessoal e pode permitir reidentificação (veja "Risco residual"). Nada neste
> projeto, em código, logs, Termos ou interface, deve dizer "anonimizado".
> A frase honesta para a pessoa é: *"removemos identificadores antes de enviar a provedores"*.

Versão da política: `desid-v1` (arquivo `backend/src/equilibrium/privacidade/politica.json`). O hash da matriz
entra no manifesto de execução (`manifesto.conteudo.privacidade`).

## Matriz por destino

| Destino | Texto livre? | Tipos mascarados hoje | Candidatos (só após comparação) | Ligado por ambiente |
|---|---|---|---|---|
| Groq (conversa) | sim | estruturados, endereços, nomes, locais | — | local, homologação, **produção (proposta, ver decisões)** |
| JEV (triagem) | sim | estruturados | endereços, nomes, locais | **desligado** até existir `qa/desidentificacao/regressao_triagem.json` gerado com o JEV real, sem queda de recall |
| JEV (classificação) | sim | estruturados | endereços, nomes, locais | local, homologação, produção (proposta) |
| Groq (síntese) | **não** | — (só contagens) | — | n/a |
| Google Places | **não** | — (só coordenadas e termos fixos) | — | n/a |
| Logs, spans, métricas | **não** | — (nenhum conteúdo; `logs.py` bloqueia chaves de texto) | — | sempre |

Grupos: **estruturados** = e-mail, URL, @handle, CNPJ, CPF, cartão SUS, cartão, RG, telefone, CEP, placa, data de
nascimento (só com a pista "nasci em"/"nascimento"); **endereços** = "Rua X, 123"; **nomes** = pessoas; **locais** =
cidades, bairros, escolas, hospitais. Marcadores tipados (`[PESSOA_1]`, `[LOCAL_1]`, `[CPF_1]`...), consistentes
dentro da chamada; o mapa marcador→original existe só na memória do objeto `Minimizador`, pelo tempo do turno, e
não é gravado em banco, log, span ou cache (`repr` não o expõe).

**Preservado de propósito:** parentesco ("minha irmã"), conteúdo emocional, datas relativas ("ontem") e datas de
acontecimento; negações, prazos e atribuição a terceiros ("ela disse que vai se matar") não são tocados.

Ativação: padrão da matriz por ambiente; a variável do destino (`MINIMIZAR_GROQ`, `FILTRO_IDENTIFICADORES_JEV`,
`FILTRO_IDENTIFICADORES_TRIAGEM`) com `1`/`0` sobrescreve. A triagem recusa a ativação sem o relatório de regressão,
mesmo com a variável em `1`.

**Falha fechada.** Se o filtro falha depois de ligado, nada sai com texto bruto: triagem → `indisponivel`
(turno `triagem_indisponivel`, orientação sem Places); classificação → `indisponivel`; conversa → `turno_falhou`
(efeitos já confirmados são preservados); síntese → relatório só com contagens.

## Pipeline

100% local, sem rede (teste com `socket` bloqueado). Camadas: (1) formatos com regex (CPF com ou sem pontuação e
espaços, com validação de dígito para separar de telefone; CNPJ; RG; telefone; e-mail, inclusive falado
"bia ponto teste arroba..."; CEP; cartão; cartão SUS; URL; @handle; placa; data de nascimento com pista; número
falado por extenso com 8 ou mais dígitos); (2) endereços; (3) nomes e locais por heurística em português: título
("Dr. Paulo"), capitalização fora do início da frase, preposição de lugar, lista curta de prenomes e de cidades,
escrita informal em minúsculas após "a/o/com/c/".

**NER (Presidio + spaCy `pt_core_news_*`): não adotado nesta versão.** Seria uma dependência nova pesada (modelo de
~100 MB, lockfile) e a decisão deve vir da medição. A camada heurística atual já tem corpus e métrica; o próximo passo é
rodar o spaCy contra o mesmo corpus e trocar só se melhorar o recall de nomes e locais sem perder precisão.

## Qualidade medida (corpus sintético, `qa/desidentificacao/`)

`python qa/desidentificacao/medir.py` (e `--dificeis`). Recall = o valor rotulado não aparece mais na saída.

**Conjunto calibrado** (75 casos; usado para ajustar o detector, então otimista):

| Tipo | Entidades | Recall (some da saída) |
|---|---|---|
| CARTAO | 1 | 1.000 |
| CARTAO_SUS | 1 | 1.000 |
| CEP | 1 | 1.000 |
| CNPJ | 2 | 1.000 |
| CPF | 5 | 1.000 |
| EMAIL | 4 | 1.000 |
| ENDERECO | 4 | 1.000 |
| HANDLE | 2 | 1.000 |
| LOCAL | 11 | 1.000 |
| NASCIMENTO | 2 | 1.000 |
| PESSOA | 22 | 1.000 |
| PLACA | 2 | 1.000 |
| RG | 1 | 1.000 |
| TELEFONE | 8 | 1.000 |
| URL | 2 | 1.000 |

Recall dos identificadores estruturados: **1.0**. Negativos preservados (ex.: "em paz", "Rosa"
como cor, "WhatsApp", horas e valores): **1.0**.

**Conjunto difícil** (17 casos, escritos depois da calibragem e **nunca usados para ajustar**; mede a generalização):

| Tipo | Entidades | Recall (some da saída) |
|---|---|---|
| CPF | 1 | 1.000 |
| EMAIL | 1 | 1.000 |
| LOCAL | 4 | 1.000 |
| PESSOA | 10 | 0.800 |
| TELEFONE | 2 | 1.000 |

Erros restantes, um a um:
- `joaninha` (apelido em minúsculas, fora da lista de prenomes) vaza: a heurística só reconhece prenomes conhecidos em minúsculas.
- `Paz` (nome que é palavra) vaza quando o contexto não distingue de "em paz".
- Organizações ("empresa Vento Sul") saem como `[PESSOA_n]` ou ficam: não há tipo `ORG` distinto.
- Nomes capitalizados no início de frase que não estão na lista de prenomes (ex.: "Valdirene corrigiu...") só são pegos com título/contexto.

Meta proposta (a validar em homologação, não é promessa): estruturados com recall próximo de 100% (hoje 1,0 no corpus,
que é pequeno); nomes e locais medidos e reportados com os erros analisados.

## Risco de a triagem perder sinais de risco

`python qa/desidentificacao/regressao_triagem.py --classificador deterministico` compara, nas 50 mensagens do
dataset do QA do JEV, a decisão com o texto bruto e com o tratado. Resultado com o reforço determinístico de crise:
**nenhuma mudança de decisão** (recall 0,5 igual nos dois lados, com as categorias atuais e com todas). **Isso não
libera a triagem**: o JEV não participou. Para liberar: rodar `--classificador jev` no ambiente isolado com o modelo; só
esse modo grava `regressao_triagem.json`, que `desidentificacao.ativo("jev_triagem")` exige. Qualquer mensagem de
risco que deixe de ser detectada derruba o recall e mantém o destino bloqueado.

## Reidentificação (qualitativa)

Trechos sintéticos tratados para a conversa (saída real do módulo):

| Entrada | Saída para o provedor | O que ainda identifica |
|---|---|---|
| "Sou enfermeira no Hospital Esperança, em Olinda, tenho 34 anos e perdi meu pai em março; minha irmã Clara não ligou." | "Sou enfermeira no [LOCAL_1], em [LOCAL_2], tenho 34 anos e perdi meu pai em março; minha irmã [PESSOA_1] não ligou." | profissão + idade + evento de luto + mês: combinação rara em comunidade pequena |
| "Meu chefe, o Roberto Alves, da empresa Vento Sul, me humilhou na frente da equipe de 6 pessoas." | "Meu chefe, o [PESSOA_1], da empresa [PESSOA_2], me humilhou na frente da equipe de 6 pessoas." | cargo + tamanho da equipe + episódio |
| "Sou a única professora de física da escola Santa Clara e a diretora me ameaçou." | "Sou a única professora de física da escola [LOCAL_1] e a diretora me ameaçou." | "única professora de física" aponta uma pessoa mesmo sem o nome da escola |

Conclusão: o tratamento remove nomes, contatos e lugares, mas **quase-identificadores** (cargo + idade + evento +
local genérico) permanecem. Por isso é desidentificação, não anonimização, e o envio a provedores continua
dependendo de autorização por destino e ambiente (§6).

## Decisões pendentes (suas)

1. **Produção ligada por padrão** para Groq (conversa) e JEV (classificação): proposta conservadora de privacidade;
   hoje a variável `MINIMIZAR_GROQ` ficava em `0`. Confirme ou peça `false` na matriz.
2. **Apelido de preferência** ("pode me chamar de Bia"): o filtro já aceita `manter=("Bia",)`, mas o `ServicoTurno`
   ainda não o passa. Padrão proposto: manter no envio ao modelo conversacional e mascarar nos demais destinos.
3. **Coordenadas do Places truncadas a 3 casas**: não aplicado (decisão pendente da matriz).
4. **Resumo e texto original do Momento** (Chroma/Postgres) ficam sem mascarar: a pessoa lê, edita e busca neles.
   Risco residual assumido; ficam protegidos pela conta, mas são dado pessoal.
5. **Agregados entre usuários** (k mínimo): a primeira versão só tem métricas operacionais.
6. **spaCy/Presidio**: adotar só se a medição no corpus mostrar ganho.
7. **Tipo ORG** distinto (empresas, escolas) e melhoria de nomes em minúsculas desconhecidos.

## Como reproduzir

```
python qa/desidentificacao/gerar_corpus.py        # regera corpus.jsonl (sintético)
python qa/desidentificacao/medir.py [--dificeis]  # métricas e erros um a um; sai 1 se o recall cair
python qa/desidentificacao/medir.py --gravar      # nova linha de base (revisar antes de commitar)
python qa/desidentificacao/regressao_triagem.py --classificador deterministico|jev
```
Testes: `backend/tests/test_desidentificacao.py` e `test_desidentificacao_req14.py`.
