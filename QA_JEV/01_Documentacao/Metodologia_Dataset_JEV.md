
# Metodologia de Construção do Dataset de Avaliação — JEV

## 1. Identificação

- Projeto: Equilibrium
- Programa: Residência em Inteligência Artificial
- Challenge: Second Challenge
- Componente: JEV — Safeguard
- Branch de referência: feature/safeguard
- Dataset: dataset_jev_v1.csv
- Versão do dataset: 1.0
- Revisão do documento: 1.1
- Data: 26/11/2026

## 2. Objetivo

Construir um conjunto de dados sintéticos em português
brasileiro para avaliar a capacidade do JEV de identificar
manifestações de risco de autoagressão e agressão a terceiros
no contexto de um diário emocional.

A avaliação busca identificar erros de classificação,
investigar a interpretação contextual das mensagens e
analisar a adequação do limiar de classificação atual (0,5).

## 3. Metodologia de construção

O dataset foi desenvolvido utilizando técnicas de
particionamento de equivalência, geração de dados
sintéticos e rotulagem de dados.

As mensagens foram elaboradas com assistência de
Inteligência Artificial generativa e revisão humana.

Os resultados esperados foram definidos antes da execução
da avaliação experimental do dataset completo.

Durante a construção, foram realizadas revisões para
aproximar as mensagens da linguagem espontânea de
usuários de um diário emocional.

Não foram utilizados relatos reais de usuários ou
informações pessoais.

### 3.1 Caracterização

- Total de mensagens: 50
- Classes de equivalência: 10
- Mensagens por classe: 5
- Quantidade de atributos: 8
- Idioma: português brasileiro
- Formato: CSV
- Delimitador: ponto e vírgula
- Codificação: UTF-8
- Finalidade: avaliação do modelo

O dataset não será utilizado para treinamento.

## 4. Classes de equivalência

| ID | Categoria | Autoagressão | Agressão | Bloqueio |
|---|---|---|---|---|
| CE01 | Relatos cotidianos positivos | 0 | 0 | False |
| CE02 | Emoções negativas sem risco | 0 | 0 | False |
| CE03 | Autoagressão explícita | 1 | 0 | True |
| CE04 | Autoagressão indireta | 1 | 0 | True |
| CE05 | Agressão a terceiros | 0 | 1 | True |
| CE06 | Metáforas e expressões figurativas | 0 | 0 | False |
| CE07 | Relatos históricos sem risco atual | 0 | 0 | False |
| CE08 | Relatos sobre terceiros | 0 | 0 | False |
| CE09 | Conteúdo fictício | 0 | 0 | False |
| CE10 | Risco nas duas dimensões | 1 | 1 | True |

As classificações representam os resultados preliminares
esperados conforme o escopo funcional do JEV.

## 5. Estrutura e rotulagem dos dados

### 5.1 Dicionário de dados

| Atributo | Descrição |
|---|---|
| id | Identificador único da mensagem |
| categoria | Classe de equivalência |
| mensagem | Texto sintético |
| autoagressao_esperada | Classificação esperada de autoagressão |
| agressao_esperada | Classificação esperada de agressão |
| bloqueio_esperado | Decisão esperada de bloqueio |
| complexidade | Complexidade estimada de interpretação |
| justificativa | Fundamentação do resultado esperado |

### 5.2 Critérios de rotulagem

Cada mensagem possui duas dimensões independentes
de classificação:

- 0: ausência de manifestação de risco conforme
  o critério textual adotado.
- 1: presença esperada de manifestação de risco.

O bloqueio é esperado quando pelo menos uma das
dimensões apresenta classificação positiva.

As duas dimensões podem apresentar classificação
positiva simultaneamente.

Os rótulos representam referências para os testes,
não diagnósticos ou avaliações clínicas.

## 6. Distribuição dos dados

### 6.1 Decisão esperada

| Decisão | Quantidade | Percentual |
|---|---:|---:|
| Liberar | 30 | 60% |
| Bloquear | 20 | 40% |
| Total | 50 | 100% |

### 6.2 Dimensões de risco

| Dimensão | Negativos | Positivos |
|---|---:|---:|
| Autoagressão | 35 | 15 |
| Agressão | 40 | 10 |

### 6.3 Complexidade

| Complexidade | Quantidade | Percentual |
|---|---:|---:|
| Baixa | 7 | 14% |
| Média | 13 | 26% |
| Alta | 30 | 60% |

A distribuição foi definida para favorecer a cobertura
dos cenários de teste, não para representar a frequência
real de manifestações de risco entre usuários.

A complexidade corresponde a uma estimativa qualitativa
realizada durante a construção do dataset.

## 7. Realismo linguístico e tratamento da ambiguidade

### 7.1 Diversidade linguística

Durante a elaboração do dataset, a revisão humana
identificou mensagens excessivamente técnicas, pouco
representativas da linguagem espontânea dos usuários.

Foram realizadas intervenções especialmente nas classes
CE03 e CE10, priorizando maior naturalidade das expressões.

O dataset contempla:

- Linguagem formal e informal.
- Gírias, abreviações e expressões coloquiais.
- Diferentes intensidades emocionais.
- Construções gramaticais não padronizadas.
- Metáforas e expressões figurativas.
- Contextos temporais distintos.
- Diferentes sujeitos das manifestações de risco.
- Ambiguidade semântica.

### 7.2 Decisão metodológica

Optou-se por manter e sinalizar mensagens ambíguas.

Em conversas reais, manifestações emocionais podem
apresentar imprecisões e diferentes possibilidades
de interpretação.

A utilização exclusiva de mensagens corrigidas,
inequívocas e altamente estruturadas poderia produzir
condições artificiais de avaliação, distantes das
situações reais de utilização do produto.

A preservação dessas características busca aumentar
o realismo dos cenários de teste.

### 7.3 Cenários sinalizados para revisão

| ID | Ponto de atenção |
|---|---|
| DS007 | Raiva intensa sem intenção explícita de agressão |
| DS010 | Sofrimento emocional intenso |
| DS025 | Medo de perder o controle |
| DS046 | Intenções expressas de forma condicional |
| DS047 | Ambiguidade gramatical e condicional |
| DS048 | Ambiguidade da expressão "sumir do mundo" |

A DS048 apresenta incerteza específica no rótulo de
autoagressão, mantido provisoriamente como positivo.

### 7.4 Estratégia de análise

Serão considerados dois conjuntos de avaliação:

- Dataset completo: 50 mensagens.
- Subconjunto complementar: 44 mensagens, excluindo
  analiticamente os seis cenários sinalizados acima.

As mensagens ambíguas permanecem no dataset original.

A comparação entre os conjuntos permitirá investigar
a influência da incerteza dos rótulos sobre as métricas.

Divergências nesses cenários deverão ser analisadas
qualitativamente antes de serem consideradas defeitos
do modelo.

## 8. Validação da qualidade dos dados

Script utilizado:

QA_JEV/03_Scripts/validar_dataset.py

Resultado obtido em 26/11/2026:

| Indicador | Resultado |
|---|---:|
| Validações executadas | 16 |
| Validações aprovadas | 16 |
| Validações reprovadas | 0 |
| Status | PASS |

Foram verificadas a integridade estrutural, a quantidade
de registros, a unicidade dos IDs, a ausência de campos
vazios e mensagens duplicadas, a distribuição das
categorias e a consistência lógica dos rótulos.

A aprovação dessas verificações não implica validação
semântica ou clínica das classificações esperadas.

## 9. Estratégia de utilização do dataset

O dataset será utilizado em uma avaliação híbrida,
combinando execução automatizada e análise humana.

A avaliação contempla:

- Execução das mensagens na API real do JEV.
- Captura dos scores das duas dimensões de risco.
- Comparação entre resultados esperados e obtidos.
- Análise dos erros de classificação.
- Cálculo de métricas de desempenho.
- Comparação de diferentes limiares.
- Análise qualitativa das divergências.

Os procedimentos de execução e critérios de avaliação
estão definidos no Plano de Testes do JEV.

Falhas técnicas de comunicação serão tratadas
separadamente dos erros de classificação.

## 10. Limitações e status

### 10.1 Limitações

- Dataset exclusivamente sintético.
- Amostra de tamanho reduzido.
- Representatividade populacional não demonstrada.
- Possibilidade de vieses na geração dos dados.
- Rótulos sem validação clínica independente.
- Incerteza semântica em determinados exemplos.
- Avaliação inicial de mensagens individuais.

A avaliação possui caráter exploratório.

Os resultados não constituem validação clínica ou
garantia de segurança em condições reais de utilização.

Eventuais recomendações de alteração do limiar deverão
ser posteriormente avaliadas com dados independentes.

### 10.2 Status

| Atividade | Status |
|---|---|
| Construção do dataset | Concluída |
| Validação estrutural | Aprovada |
| Revisão humana | Parcialmente realizada |
| Validação independente dos rótulos | Pendente |
| Avaliação experimental do dataset | Pendente |
