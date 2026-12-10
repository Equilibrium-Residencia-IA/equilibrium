# Plano de testes — JEV e Google Places

**Projeto:** Equilibrium | **Versão proposta:** 2.0 | **Data:** 27/11/2026

## Objetivo
Verificar a classificação de mensagens de risco, a decisão de interromper ou liberar o diário e a busca de unidades de saúde quando aplicável.

## Escopo
- Classificação de autoagressão e agressão a terceiros.
- Regra de bloqueio e tratamento de indisponibilidade do classificador.
- Integração entre Safeguard e Google Places, com e sem coordenadas.
- Filtros de distância, nomenclatura, duplicidade, campos obrigatórios e situação operacional.

## Estratégia
Executar mensagens de teste com resultados esperados definidos previamente. Comparar o retorno das APIs reais com os critérios de QA e usar respostas simuladas para reproduzir condições específicas. Conferir a resposta do Google Places também por consulta direta no Postman.

## Critérios
- PASS: resultado atende aos critérios do cenário.
- FAIL: divergência em relação ao resultado esperado.
- ERROR: execução não permite avaliar o resultado.
- O diário deve ser interrompido quando pelo menos um score atingir o limiar configurado, ou quando a triagem estiver indisponível.
- A busca de unidades deve ocorrer quando o risco for identificado e houver coordenadas.

## Evidências e encerramento
Registrar resultados, entradas, retornos e divergências em arquivos de evidência. Consolidar achados e recomendações por rodada. O encerramento das execuções não implica homologação do produto.

## Fora do escopo
Validação clínica, representatividade populacional, desempenho em produção e teste ponta a ponta do diário completo.
