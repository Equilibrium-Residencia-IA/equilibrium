# equilibrium

## Execução

O A1 é a única interface conversacional: execute `python A1/main.py` a partir da raiz.

O A2 é um worker interno automático. Execute `python A2/main.py` para analisar o período
mensal atual, ou informe limites explícitos:

```text
python A2/main.py --inicio 2026-11-01T00:00:00 --fim 2026-11-30T23:59:59
python A2/main.py --forcar
```

O A2 lê o ChromaDB local usado pela A1 e salva relatórios em `A2/relatorios`. O A2 não
recebe mensagens livres do usuário. Relatórios repetidos para o mesmo período são reutilizados,
a menos que `--forcar` seja usado pelo chamador interno.

## Validação

```text
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m py_compile A1/*.py A2/*.py
```