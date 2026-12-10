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
## Safeguard do A1

Configure `OPENCODE_API_KEY` no `.env` para classificar cada mensagem com Jev
antes de encaminhá-la ao agente. Se o Jev sinalizar risco ou estiver
indisponível, a conversa é interrompida e o terminal mostra orientação de ajuda.

Para consultar UBS, UPA e CAPS em caso de alerta, configure também
`GOOGLE_PLACES_API_KEY` e forneça coordenadas opcionais ao iniciar o chat.
O terminal não coleta a localização automaticamente.

```text
python A1/main.py --localizacao -23.55 -46.63
```

A busca roda apenas em caso de alerta com localização disponível e mostra as
unidades em ordem de distância, em um raio de 5 km. O OpenCode
recebe a mensagem para classificação. O Google Places recebe as coordenadas e
os termos de busca das unidades. O limiar inicial de classificação é 0,5 e
ainda precisa ser validado com exemplos de diário em português.

## Emoções no diário

Ao registrar um momento, o A1 envia o trecho original do usuário ao JEV no
OpenCode, usando a mesma `OPENCODE_API_KEY` da triagem. Uma requisição avalia os
oito grupos de Plutchik (alegria, confiança, medo, surpresa, tristeza, repulsa,
raiva e antecipação) e `neutral`, com critérios explícitos para cada rótulo.
O diário guarda até três emoções com score igual ou superior ao limiar de 0,50. O rótulo `neutral` só é registrado
quando atinge o limiar e nenhuma emoção é selecionada.

Se a classificação de emoções estiver indisponível, o momento é salvo com a
lista de emoções vazia e o terminal sinaliza a falha sem expor o trecho.
O limiar de emoções precisa ser validado com trechos rotulados em português.
