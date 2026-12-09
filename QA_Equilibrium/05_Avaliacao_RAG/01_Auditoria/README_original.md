# RAG-002 — correção de chunking para QA

O critério de tamanho passou com o tokenizer real de intfloat/multilingual-e5-base. A verificação dos JSONs exportados comparou a sequência completa de IDs com a sequência limitada a 512 e obteve igualdade em todas as 1.023 entradas.

| Variante | Excedentes antes | Excedentes depois | Máximo depois | Entradas com contexto | Pendências por fragmento |
| --- | ---: | ---: | ---: | ---: | ---: |
| A — original | 130/217 | 0/341 | 512 | 71 | 219 |
| B — curada | 116/217 | 0/341 | 512 | 42 | 82 |
| C — sem contexto | 104/217 | 0/341 | 512 | 0 | 0 |

## Segmentação e integridade

- A intervenção é uma etapa offline sobre a exportação do pipeline do ticket 241. Subdividiu 116 dos 217 textos originais e manteve 101 textos e IDs. O mapa registra cada ID anterior, a lista ordenada de novos IDs, a faixa de caracteres no original, a origem de cada cabeçalho repetido e a decisão de contexto por variante. Posições foram recalculadas por documento.
- A/B/C têm os mesmos IDs, textos, ordem, breadcrumbs e pais. Os 217 textos originais foram reconstituídos integralmente pelas fatias. Em 45 continuações foi repetido um cabeçalho tabular existente. Os cortes ocorreram em limites de blocos, frases, itens e linhas inteiras de tabela. Nenhum corte precisou recorrer à divisão entre palavras dentro de uma frase.
- As seis cópias Markdown foram comparadas byte a byte com o ZIP. Todas as linhas tabulares identificadas nos Markdown foram encontradas no corpus de entrada após a normalização de espaços e quebras HTML. Todas as linhas tabulares já representadas na entrada foram preservadas nas saídas. O corpo textual foi verificado contra os chunks da exportação original. Os campos 'parent_text' são metadados de citação e ficam fora de 'index_text'.
- O campo 'embedding_tokens' mede a entrada inteira, composta por 'passage: ', breadcrumb, contexto quando presente, texto e dois tokens especiais. O campo histórico 'tokens' foi recalculado e agora mede só o corpo com o E5.

## Contextos e limites do aceite

- A foi reconstruída pelo campo 'antes' do log para as 114 alterações e pelo contexto da entrada curada nos demais casos. Para os trechos intactos, A preserva o sinal experimental original, incluindo 35 contextos com ressalva na curadoria anterior. Os IDs e motivos constam da verificação e do mapa. Para novos trechos, os contextos originais com defeitos já registrados ficaram pendentes.
- B incorpora as 104 remoções e os 10 cortes históricos. Contextos curados de corpos intactos foram herdados. Para aplicar contexto a um fragmento, foram exigidos o contexto integral no corpo ou evidências textuais registradas em 'revisao-contextos.json'. O arquivo de revisão registra reutilizações pontuais verificadas. As demais ocorrências ficaram vazias, com justificativa por ID e variante. Um mesmo contexto anterior pode suscitar pendências em vários fragmentos.
- A aprovação cobre tamanho, alinhamento A/B/C e preservação da exportação original. O aceite semântico completo segue pendente. A menor cobertura contextual após os cortes e os alertas herdados de A devem acompanhar a leitura dos resultados do piloto.

## Reprodução

A partir da pasta 'Residencia IA', com Python e tokenizers 0.23.3. Nesta máquina a biblioteca está em 'rag002-qa-runtime'. O script usa o tokenizer e a auditoria de 'validacao-rag002-e5', o corpus curado e o log de 'revisao-ticket-241', e o ZIP original em Downloads. 'revisao-ticket-241/chunks_hf.json' tem o mesmo SHA-256 da cópia curada usada na auditoria. A opção '--zip' permite apontar para outra localização do ZIP.

```powershell
$env:PYTHONPATH = (Resolve-Path rag002-qa-runtime).Path
$env:PYTHONUTF8 = '1'
python rag002-qa/corrigir.py
python rag002-qa/verificar.py
```

Os arquivos 'corpus-A.json', 'corpus-B.json' e 'corpus-C.json' contêm as passagens de entrada do piloto. 'resultado.json' registra contagens, hashes e pendências, 'mapa-ids.json' registra os recortes e 'verificacao.json' registra a validação dos arquivos exportados. Para reproduzir em outro diretório, use o mesmo '--saida' nos dois comandos.

Uma segunda execução em diretório isolado reproduziu byte a byte os 12 arquivos finais. A execução de validar.py também reproduziu byte a byte o resultado da auditoria anterior.

A execução foi local ao QA e carregou apenas o tokenizer. A branch do Enzo, a integração A1 e o GitHub ficaram fora da execução.
