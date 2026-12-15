# Equilibrium e seu público

[Documentação](../README.md)

O Equilibrium é um diário emocional para quem quer registrar experiências em conversa e reconhecer padrões ao longo do tempo. A pessoa pode consultar o que foi salvo, corrigir registros e solicitar um relatório de um período.

## Três perguntas, três fontes

| Pergunta | Fonte usada pelo backend |
|---|---|
| Quando me senti assim no trabalho? | Seleção por similaridade entre os Momentos do próprio diário. |
| O que é regulação emocional? | Trechos educativos do corpus com identificação da fonte e limites de uso. |
| Quantas vezes isso aconteceu em novembro? | Relatório dos registros elegíveis no período. A consulta por similaridade não serve para contar ocorrências. |

## Limites

O assistente apoia a reflexão e o registro. Diagnósticos, prescrições e aplicação das escalas do corpus ficam fora do escopo. O score emocional representa confiança da classificação. A pessoa pode mudar de assunto ou recusar uma proposta. Consulte o [prompt](../../backend/src/equilibrium/agentes/anamnese_checkin/prompt.py) e as [limitações das fontes](../../rag/fontes.json).

## Disponibilidade

A API opera com contas provisionadas. O aplicativo móvel, o cadastro e o login pelo produto ainda estão em planejamento. O onboarding pressupõe uma sessão válida. Veja as [regras de negócio](regras-de-negocio.md) e a [visão técnica](../arquitetura/visao-geral.md).
