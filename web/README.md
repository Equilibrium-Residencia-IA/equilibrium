# Protótipo web do Equilibrium

Protótipo do fluxo principal das telas do Figma, em HTML, CSS e JavaScript puros, sobre a API /v1 real.

Telas: login, primeiro acesso, termos, anamnese (primeiro check-in), início, check-in (Momento salvo, desfazer, erro, nova conversa e conclusão), apoio (CVV, SAMU, unidades próximas, cidade ou CEP), Momentos, Memórias e relatório (período, preparando e pronto).

## Como rodar

Com o Docker Compose (PostgreSQL e RabbitMQ) no ar e as migrações aplicadas:

```powershell
python backend/scripts/semear.py      # cria as contas dev-1 e dev-2 (uma vez)
python backend/scripts/prototipo.py   # API + protótipo em http://127.0.0.1:8000/app/
python backend/scripts/worker.py      # em outro terminal, para os relatórios ficarem prontos
```

- Entre com a conta `dev-1` ou `dev-2`: o backend ainda não tem login, então o script expõe `/dev/token` só neste processo e só com `AMBIENTE=dev`.
- Para respostas do assistente e triagem real, ligue `HABILITAR_GROQ`, `HABILITAR_JEV` (e `HABILITAR_PLACES` para a busca de unidades) com as chaves no `.env`. Sem isso, o check-in responde com a orientação de triagem indisponível.
- Anamnese: se nenhum questionário estiver publicado, o script publica o provisório `prototipo-v1` (6 perguntas). O aceite dos termos fica só no navegador, porque o backend ainda não guarda aceite.
- Busca de unidades: depois de um alerta usa `/v1/apoio-proximo`; pelo botão "Preciso de ajuda agora" usa `/dev/apoio-proximo`, que existe só no protótipo. Precisa de `HABILITAR_PLACES=1` e `GOOGLE_PLACES_API_KEY`; quando falha, a tela mostra o motivo devolvido pelo Google.
