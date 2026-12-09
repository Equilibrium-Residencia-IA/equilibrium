# RAG-002 — recuperação vetorial real E5 A/B/C

## Execução

Executada em 08/12/2026 com `intfloat/multilingual-e5-base`, revisão Hugging Face `d128750597153bb5987e10b1c3493a34e5a4502a`. Foram gerados três índices independentes de 341 vetores cada. A pergunta foi codificada uma vez e comparada a cada índice por produto escalar entre vetores L2 normalizados, equivalente à similaridade cosseno.

**Consulta**

> Estou tão estressada com o trabalho que até quando chego em casa continuo pensando nos problemas. Tem alguma coisa que eu possa tentar?

Prefixos: `passage: ` antes de cada `index_text` e `query: ` antes da pergunta. Inferência em CPU, `float32`, lote 32, dimensões 768. O limite de 512 tokens foi validado para os três corpora, sem truncamentos.

## Comparação

Os mesmos cinco IDs aparecem na mesma ordem nas três variantes. Todos os resultados pertencem ao documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores cosseno com nove casas decimais:

| Posição | ID | Documento | Score A | Score B | Score C |
|---:|---|---|---:|---:|---:|
| 1 | `dd32d0cee29d` | `fazer-o-que-importa-em-tempo-de-estresse.md` | 0.845591247 | 0.845591307 | 0.845591187 |
| 2 | `35fb6c8bc19d` | `fazer-o-que-importa-em-tempo-de-estresse.md` | 0.844902873 | 0.844902873 | 0.845093548 |
| 3 | `995925c3776b` | `fazer-o-que-importa-em-tempo-de-estresse.md` | 0.843567967 | 0.843567908 | 0.843567967 |
| 4 | `ecadb08068db` | `fazer-o-que-importa-em-tempo-de-estresse.md` | 0.843219280 | 0.843219280 | 0.843219280 |
| 5 | `057a22427b7a` | `fazer-o-que-importa-em-tempo-de-estresse.md` | 0.843101978 | 0.843101978 | 0.843101978 |

## Trechos recuperados

### 1. `dd32d0cee29d`

Documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores A/B/C: 0.845591247 / 0.845591307 / 0.845591187.

> Você pode praticar como se engajar ou se concentrar durante várias outras atividades, por exemplo: **Quando estiver conversando com a família ou os amigos**, observe o que estão dizendo, o tom de voz e a expressão facial. Dê toda sua atenção para eles. [Imagem: Dois homens sentados em uma mesa conversando.] **Quando estiver limpando, cozinhando ou fazendo outras tarefas**, basta dar toda a sua atenção para a atividade. [Imagem: Um homem com chapéu cavando a terra com uma enxada.] **Quando estiver jogando um jogo ou fazendo alguma outra atividade com crianças**, como ensinando-as a ler, basta dar toda a sua atenção para as crianças e o jogo. [Imagem: Uma mulher lendo um livro para uma criança.] --- [descrição visual: Um personagem segura uma placa escrita "PENSAMENTOS E EMOÇÕES" enquanto outro trabalha ao fundo.] **E SEMPRE QUE NOTAR QUE…

### 2. `35fb6c8bc19d`

Documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores A/B/C: 0.844902873 / 0.844902873 / 0.845093548.

> A publicação é uma adaptação para o Caribe de “Doing What Matters in Times of Stress: An Illustrated Guide”, uma publicação da Organização Mundial da Saúde para auxiliar na implementação das suas recomendações para controle do estresse. Este guia é para todos os que estejam vivenciando estresse, desde pais e outros cuidadores até profissionais de saúde que trabalham em situações difíceis. Baseado nas evidências disponíveis e extensos testes no campo, o guia fornece informações e habilidades práticas para ajudar a lidar com as adversidades. Os fatores que causam a adversidade precisam ser abordados, mas também é necessário proteger e apoiar a saúde mental das pessoas. Esta publicação tem cinco seções, cada uma com uma ideia e uma técnica nova para lidar com o estresse. Elas são fáceis de aprender e podem ser usadas alguns minutos por dia…

### 3. `995925c3776b`

Documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores A/B/C: 0.843567967 / 0.843567908 / 0.843567967.

> ### Concentre-se novamente [descrição visual: Uma mulher com expressão de estresse olha para uma cafeteira rotulada como "SITUAÇÃO ESTRESSANTE". Uma nuvem de pensamento acima dela diz "PENSAMENTOS E EMOÇÕES".] **LEMBRE-SE DE QUE É NATURAL QUE APAREÇAM PENSAMENTOS E EMOÇÕES DIFÍCEIS QUANDO ESTAMOS ESTRESSADOS. ISSO ACONTECE COM TODO MUNDO!** **PODEMOS SEGUIR OS MESMOS TRÊS PASSOS TODAS AS VEZES QUE FICARMOS PRESO(S) E DEIXARMOS DE NOS ENGAJAR COM A VIDA:** 1. Note seus pensamentos e emoções difíceis. 2. Dê nome aos pensamentos e emoções (silenciosamente). 3. Volte a se concentrar no que está fazendo. [descrição visual: Duas mulheres sentadas à mesa. Uma está servindo bebida para a outra.] **ESTOU NOTANDO UM SENTIMENTO DE RAIVA.** **E EMBORA ESTEJA SENTINDO ISSO, ESCOLHO AGIR CONFORME MEU VALOR DE SER ZELOSA, VOLTANDO A ME CONCENTRAR E…

### 4. `ecadb08068db`

Documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores A/B/C: 0.843219280 / 0.843219280 / 0.843219280.

> Note seu pensamento difícil... [descrição visual: Mulher com uma nuvem de pensamento contendo a frase SOU FRACO(A).] ...e imagine que sejam palavras e imagens nas páginas de um livro. [descrição visual: Livro aberto com a palavra FRAQUEZA na página direita.] ...imagine que esse livro está apoiado delicadamente no seu colo, [descrição visual: Mulher sentada lendo um livro no colo.] ...e se engaje com o mundo ao seu redor. [descrição visual: Mulher lendo perto de uma janela enquanto observa pessoas do lado de fora.] Você também pode se imaginar colocando o livro sob o braço e levando-o com você. [descrição visual: Mulher caminhando segurando a mão de uma criança, com um livro sob o braço.] Assim, o pensamento continua com você, mas você pode se engajar com o mundo ao seu redor. [descrição visual: Mulher sentada na praia com um livro ao…

### 5. `057a22427b7a`

Documento `fazer-o-que-importa-em-tempo-de-estresse.md`. Scores A/B/C: 0.843101978 / 0.843101978 / 0.843101978.

> 5 a 10 min Primeiro, **note** como está se sentindo e o que está pensando. Em seguida, **conecte-se** com seu corpo. Expire lentamente. Estique os braços lentamente. Pressione os pés no chão lentamente. Agora respire ainda mais devagar. De forma lenta e calma, esvazie os pulmões. Observe sua respiração com **curiosidade**, como se fosse a primeira vez em que você se depara com a respiração. Agora expire de uma forma ainda mais **lenta**. E, quando os pulmões estiverem vazios, conte silenciosamente até 3 antes de inspirar novamente. Em seguida deixe os pulmões se encherem novamente **o mais lentamente possível**. > Certifique-se de respirar de forma lenta e calma. Se você respirar com muito vigor, profundidade ou rapidez, isso pode fazer com que você sinta pânico, ansiedade, tontura ou falta de ar. Se isso acontecer, respire mais devagar.…

O arquivo `resultados.json` preserva o texto integral dos chunks retornados e o contexto associado a cada variante.

## Integridade e execução

| Variante | Chunks | SHA-256 corpus | Índice | SHA-256 índice | Norma L2 mínima–máxima |
|---|---:|---|---|---|---|
| A | 341 | `ca8abe4e6c40069e65625b302f90019a9ca460f19dd016601160181598f42852` | `indice-A.npy` | `ab140b0b6490a0eabdf772357e98bff96f444bee74073ce116aeac6b65f9d6f9` | 0.999999940–1.000000119 |
| B | 341 | `ba1c54f595ef7f6740b157012537e65f78262a714772e830eb36fb0c5676c758` | `indice-B.npy` | `a0cd7efd60a7a1afae67c40996f18ab36e7341ea0a576f9e20d6b85136f1cc6b` | 0.999999940–1.000000119 |
| C | 341 | `c41a807070b278652cd2d1e561f8b689c2b9cf05725a9a5ef7953ee7e30c004a` | `indice-C.npy` | `26603ea39fba0ceb9459128479af1f79049e5ff0d025acf5c9c7b275bd9c0724` | 0.999999940–1.000000119 |

SHA-256 de `model.safetensors` (1.112.201.288 bytes): `a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7`. Os hashes de `config.json` e `tokenizer.json` estão registrados em `resultados.json`.

Ambiente: Python 3.12.10, PyTorch 2.15.0+cpu, sentence-transformers 6.3.0, Transformers 5.27.0.

`verificar_resultados.py` recarrega o mesmo snapshot local, recalcula a pergunta, valida os hashes dos corpora e dos índices, e confere os IDs e scores Top-5. Verificação aprovada para A, B e C. Resultado em `verificacao.json`.

Reprodução no PowerShell, com dependências no `rag002-qa-runtime` e o modelo já baixado no cache Hugging Face:

```powershell
$env:PYTHONPATH = (Resolve-Path rag002-qa-runtime).Path
python rag002-qa/piloto-vetorial/executar.py
python rag002-qa/piloto-vetorial/verificar_resultados.py
```

## Limites

Este piloto mede somente recuperação vetorial isolada. Não rodou busca híbrida, reranker nem A1. Os rankings e scores são observações da consulta. Sem golden set, não atribuo relevância julgada nem declaro uma variante superior.
