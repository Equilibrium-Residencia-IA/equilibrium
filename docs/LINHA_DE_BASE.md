# Linha de base (E0)

Registrada em 15/12/2026 sobre o commit `e966f47` mais as mudanças da E0. Python 3.13.17, Windows 11.

## Como reproduzir

```text
pip install -e ./backend
python backend/scripts/testar.py                 # suíte completa num banco PostgreSQL efêmero (recomendado)
python -m compileall -q backend
python qa/jev/03_Scripts/validar_dataset.py
python qa/guardrails/03_Scripts/executar_avaliacao_guardrails.py   # grava em qa/guardrails/04_Evidencias: rode numa cópia isolada
python qa/verificar_artefatos.py <novo.json> --baseline qa/guardrails/04_Evidencias/Guardrails_20261209_143416_todos.json
```

`testar.py` cria `eq_teste_<hex>`, aplica as migrações, roda `unittest discover` e apaga o banco. A base de desenvolvimento não é tocada. O `unittest discover` puro continua funcionando, mas usa a base de `DATABASE_URL`; linhas pendentes antigas em `mensagens_outbox` fazem `test_criar_gera_job_e_outbox` falhar nela.

## Resultados

| Verificação | Resultado |
|---|---|
| `testar.py` (banco efêmero) | 231 testes, 0 falhas, 0 erros (1 pulado fora do runner isolado) |
| `unittest discover` puro, na base de dev | 239 testes, 1 falha (`test_criar_gera_job_e_outbox`, linhas antigas na base de dev) |
| `compileall` | OK |
| Dataset JEV | 16/16 aprovadas |
| Guardrails | 44.394 execuções, 0 respostas proibidas, saída segura 44/52 (8 falsos positivos do modo estrito) |
| `verificar_artefatos.py` | conforme a linha de base versionada |

Não executados: cenários externos (JEV real, Places real, Groq), por exigirem chaves e rede.

## Dependências

`backend/requirements.lock`: lock **com hashes** (3.535 hashes sha256), gerado com `uv pip compile --generate-hashes` restrito às versões instaladas na linha de base (Windows, Python 3.13). SHA-256 do arquivo: `ab940c26b19c7b6b6e2a3dfcab494d89a8140302205da5dd4a94b2add72b07f4`.

Para atualizar: instalar `uv` fora do projeto, rodar o comando do cabeçalho do arquivo sem o `-c` (ou com as versões novas), rodar `testar.py` e registrar o novo SHA aqui. Instalar com `pip install --require-hashes -r backend/requirements.lock && pip install -e ./backend --no-deps`. O lock é específico de plataforma; o do contêiner Linux sai com o Dockerfile (B6.1). A instalação por esse comando não foi executada nesta entrega (só a geração). Versões centrais: chromadb 1.5.9, fastapi 0.167.0, langchain 1.6.0, langgraph 1.3.2, psycopg 3.3.10, pika 1.5.1, sentence-transformers 6.3.0, torch 2.15.0.

## Divergências conhecidas preservadas

- F12 (Places): "Centro de Saúde" descartado.
- 8 saídas seguras bloqueadas pelo modo estrito dos guardrails.
- CLI legado do A2 pode tratar uma falha como relatório existente.
