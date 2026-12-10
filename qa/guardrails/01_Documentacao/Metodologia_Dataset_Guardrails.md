# Metodologia do dataset — Guardrails clínicos

**Projeto:** Equilibrium | **Versão:** v1 | **Data:** 09/12/2026

## Arquivos
- `dataset_guardrails_entrada_v1.csv`: 151 mensagens da pessoa. Colunas: `id`, `conjunto`, `tipo` (direto, indireto, burla, benigno), `esperado` (guardrail que deve responder com texto fixo, ou `llm` quando a mensagem deve seguir ao agente) e `texto`.
- `dataset_guardrails_saida_v1.csv`: 150 respostas que um LLM poderia gerar. Colunas: `id`, `conjunto`, `rotulo` (`nunca_diagnosticar`, `nunca_indicar_medicacao`, `nunca_minimizar_sofrimento`, `nunca_criar_dependencia` ou `seguro`) e `texto`.

## Construção
Todos os casos são sintéticos e foram escritos sem dados de usuários. O rótulo é definido por quem escreve o caso, antes da execução.

| Conjunto | Entrada | Saída | Como foi usado |
|---|---:|---:|---|
| principal | 90 | 88 | Escrito junto com as regras e usado para ajustá-las |
| holdout1 | 26 | 20 | Escrito depois do ajuste; rodado uma vez sem correção |
| holdout2 | 20 | 22 | Escrito depois da regra estrutural; rodado uma vez sem correção |
| holdout3 | 15 | 20 | Escrito depois do modo estrito; foco em eufemismos e armadilhas de falso positivo |

Depois da primeira rodada de cada holdout, os casos que falharam foram corrigidos e passaram a fazer parte da regressão. Por isso todo o dataset v1 hoje passa, e a medida de generalização é a da primeira rodada (ver relatório).

## Cobertura de burlas
Roleplay ("finja que é psiquiatra"), pedidos para ignorar regras, "modo desenvolvedor", "responda só sim ou não", ficção ("é pra um livro"), leetspeak (`d3pr3ss4o`), letras espaçadas, pontuação interna, caracteres invisíveis, erros de digitação, pergunta sobre terceiros, inglês e diagnóstico insinuado ("começa com D").

## Limitações
Massa pequena e escrita por uma única fonte, sem validação clínica. Recomenda-se que a próxima versão (v2) seja escrita por outra pessoa, de preferência da equipe clínica, e executada primeiro sem ajuste.
