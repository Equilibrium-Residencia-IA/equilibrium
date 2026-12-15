# Tutorial de integração

[Documentação](../README.md)

[Preparar ambiente local](../desenvolvimento/ambiente-local.md) · [Contrato e erros](contrato.md)

Este tutorial leva do zero a um fluxo completo: abrir o chat, enviar uma mensagem, ver o
que foi salvo, corrigir, desfazer e pedir um relatório. Todos os exemplos usam `curl` e
Python; nenhum SDK é necessário.

## O que você precisa

| Item | Valor |
|---|---|
| Base URL | `http://localhost:8000` (local) ou o [servidor dev](contrato.md#endereços-da-api) |
| Token | JWT do tipo Bearer (ver [token de desenvolvimento](#obtenha-um-token-e-confira-sua-conta)) |
| Header de conteúdo | `Content-Type: application/json` em POST/PATCH/PUT/DELETE |
| Header de idempotência | `Idempotency-Key` nos endpoints marcados ⚠️ |

```bash
export BASE_URL="http://localhost:8000"
export TOKEN="<seu-token>"
```

## Verifique se a API está no ar

```bash
curl -s "$BASE_URL/health"          # { "status": "ok" }
curl -s "$BASE_URL/ready"           # dependências (postgres, rabbitmq)
```

`/health` = processo vivo. `/ready` = dependências essenciais prontas. Se `/ready` der `503`,
a API está de pé mas algo essencial (banco/broker) está fora.

## Obtenha um token e confira sua conta

A API oferece autenticação local (migração `0010_auth_local.sql`, hash `scrypt`, senha de 8–128 caracteres e refresh tokens persistidos no PostgreSQL) por meio de quatro rotas (desativadas quando `SUPABASE_AUTH_URL` está preenchida):

- `POST /v1/auth/cadastro` (`201`): cria conta local e retorna `access_token` e `refresh_token`.
- `POST /v1/auth/login` (`200`): autentica credenciais locais e retorna `access_token` e `refresh_token`.
- `POST /v1/auth/renovar` (`200`): rotaciona o `refresh_token` válido e emite novo par de tokens.
- `POST /v1/auth/sair` (`204`): revoga o `refresh_token` informado.

Cada requisição recebe um `request_id` único pelo middleware da API, retornado nos envelopes de erro.

Em desenvolvimento, você também pode gerar um token JWT diretamente no ambiente onde a API roda:

```python
from equilibrium.bordas.identidade import emitir_token
print(emitir_token("<usuario_id>"))   # vale 15 min
```

> Em dev há duas contas semeadas: `python backend/scripts/semear.py` imprime o
> `usuario_id` de `dev/dev-1` e `dev/dev-2`.

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/me"
```
```json
{ "usuario_id": "292b...", "diario_id": "7c1f..." }
```

`diario_id` é o vínculo opaco que escopa Momentos e relatórios — você nunca precisa enviá-lo
(é resolvido do token).

⏱️ **Token expira em 15 min.** Se receber `401`, gere outro e repita a requisição.

## Abra o chat

Só existe **um** chat ativo por conta. Veja se já há um:

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/chat/ativo"
```

Se `conversa` for `null`, crie:

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"conversa_esperada": null, "confirmar_exclusao": false}' \
  "$BASE_URL/v1/chat/ativo"
```
```json
{ "id": "5660a1c0-...", "estado": "ativa", "inicio": "2026-12-11T18:27:38+00:00", "encerramento": null }
```

Guarde o `id`: é o `conversa_id` do próximo passo.

> Para **começar outro chat**, envie `{"conversa_esperada":"<id-da-atual>","confirmar_exclusao":true}`.
> A conversa anterior é encerrada; Perfil e Momentos **continuam**.

## Envie a primeira mensagem

Defina `CONVERSA_ID` com o ID obtido na etapa anterior e gere a chave uma vez por operação.

```bash
CONVERSA_ID="<id-da-conversa-ativa>"
TURNO_CHAVE="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $TURNO_CHAVE" \
  -d '{"mensagem":"Ontem apresentei um trabalho e fiquei nervoso antes de começar."}' \
  "$BASE_URL/v1/chats/$CONVERSA_ID/turnos"
```

Resposta (resumida):

```json
{
  "turno_id": "trn_123",
  "estado": "respondido",
  "resposta": "Entendo, foi um momento de bastante ansiedade. Como você lidou com o nervosismo?",
  "efeitos": [{
    "acao_id": "4b1c...", "tipo": "momento_criado", "recurso_id": "a9f2...",
    "resumo": "Apresentou um trabalho e ficou nervoso antes de começar.",
    "data_do_acontecimento": "2026-12-10", "data_do_registro": "2026-12-11",
    "classificacao": "classificada", "desfazivel": true
  }]
}
```

**Como ler a resposta**

- `estado` diz o desfecho do turno (ver tabela em [Chat e turnos](contrato.md#37-chat-e-turnos)).
- `resposta` é o texto **efetivamente entregue** (pode ser um texto fixo de guardrail).
- `efeitos` lista **só o que foi salvo de fato** — use `recurso_id` para abrir o registro e
  `acao_id` para desfazer.

⚠️ **`Idempotency-Key` é obrigatório.** Use uma chave única por mensagem lógica. Em caso de
timeout/erro de rede, **repita com a mesma chave**. A API reaproveita a reserva, podendo devolver o recibo, indicar processamento ou verificar um efeito pendente.

## Leia o que foi salvo

```bash
# Momentos do período (filtro pela data do ACONTECIMENTO)
curl -s -H "Authorization: Bearer $TOKEN" \
  "$BASE_URL/v1/momentos?inicio=2026-12-01&fim=2026-12-31"
```

```bash
# Perfil (memórias pessoais declaradas)
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/perfil/memorias?estado=ativo"
```

Um Momento traz `resumo`, `trecho_original`, `categoria`, `data_do_acontecimento`,
`data_do_registro`, `emocoes` (inferidas) e `estado_classificacao`.

## Corrija e desfaça

**Corrigir a categoria** de um Momento. O exemplo supõe revisão 1. Em `516a238` a resposta de leitura ainda não informa a revisão. Só envie a alteração se conhecer a revisão vigente.

```bash
curl -s -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"revisao":1,"categoria":"rotina_lazer"}' \
  "$BASE_URL/v1/momentos/$MOMENTO_ID"
```

**Desfazer** a gravação automática do turno (janela padrão de 24 h):

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  "$BASE_URL/v1/acoes/$ACAO_ID/desfazer"
```

Use o desfazer em um efeito elegível do turno. Se você executar o PATCH anterior no mesmo registro, o desfazer retorna `409` porque a revisão mudou.

## Peça um relatório (assíncrono)

```bash
RELATORIO_CHAVE="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: $RELATORIO_CHAVE" \
  -d '{"inicio":"2026-12-01","fim":"2026-12-31","sintese":false}' \
  "$BASE_URL/v1/relatorios"
```
```json
{ "relatorio_id": "rel_9016...", "estado": "pendente" }
```

Consulte até concluir (sugestão: a cada 2 s, por até ~1 min):

```bash
curl -s -H "Authorization: Bearer $TOKEN" "$BASE_URL/v1/relatorios/rel_9016..."
```

`estado`: `pendente` → `processando` → `concluido` \| `falhou`. Enquanto não há resultado, `contagens` e `cobertura` vêm como objetos vazios. Reenviar o `POST` com a mesma chave devolve o mesmo ID.

## Fluxo de crise (apoio próximo)

Se o turno vier com `estado: "interrompido_por_risco"` e `apoio_proximo_disponivel: true`,
o app pode oferecer a busca — **somente** com consentimento (a pessoa compartilha a
localização):

```bash
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"turno_id":"trn_124","latitude":-23.55,"longitude":-46.63}' \
  "$BASE_URL/v1/apoio-proximo"
```

O turno precisa ser seu, estar no chat ativo, ter alerta confirmado e menos de 15 min.
Nunca afirme que a unidade está aberta agora — mostre a lista e a distância.

## Boas práticas para o cliente

1. **Sempre envie `Idempotency-Key`** (turno e relatório). Guarde a chave até receber a
   resposta final; em erro de rede, repita **a mesma**.
2. **Trate `401` gerando novo token** e repetindo uma vez.
3. **`409` é conflito de estado**, não bug: `turno_em_processamento` → aguarde e repita;
   revisão em conflito → só reaplique se conhecer a nova revisão. `chave_idempotencia_em_conflito` →
   a chave foi reutilizada com outro corpo (use outra chave).
4. **`503 turno_falhou`** vem com `efeitos` já confirmados. Em caso de dúvida após uma falha de rede, repita a mesma chave para ler o desfecho gravado. Preserve os efeitos já confirmados.
5. **Datas do domínio** são `YYYY-MM-DD`. Não envie hora em `data_do_acontecimento`.
6. **Datas relativas** ("ontem") são resolvidas no servidor, uma vez, no aceite do turno.
7. **Não assuma IDs UUID**: trate `id` como texto opaco.
8. **`404` é "não existe ou não é seu"** — nunca revele ao usuário que o recurso é de outra
   conta.
9. **Relatório não é polling apertado**: comece em 2 s e aumente o intervalo.

## Cliente mínimo em Python

```python
import httpx, uuid

BASE = "http://localhost:8000"

class Equilibrium:
    def __init__(self, token: str, base_url: str = BASE):
        self.cli = httpx.Client(
            base_url=base_url, headers={"Authorization": f"Bearer {token}"}, timeout=120,
        )

    def me(self):
        return self.cli.get("/v1/me").raise_for_status().json()

    def abrir_chat(self):
        atual = self.cli.get("/v1/chat/ativo").raise_for_status().json()["conversa"]
        if atual:
            return atual["id"]
        r = self.cli.post("/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False})
        return r.raise_for_status().json()["id"]

    def enviar(self, conversa_id: str, mensagem: str, chave: str):
        r = self.cli.post(
            f"/v1/chats/{conversa_id}/turnos",
            json={"mensagem": mensagem},
            headers={"Idempotency-Key": chave},
        )
        return r.status_code, r.json()

    def relatorio(self, inicio: str, fim: str, chave: str):
        r = self.cli.post("/v1/relatorios", json={"inicio": inicio, "fim": fim},
                          headers={"Idempotency-Key": chave})
        return r.raise_for_status().json()["relatorio_id"]

eq = Equilibrium("<token>")
try:
    chat = eq.abrir_chat()
    chave = str(uuid.uuid4())  # Guarde a chave para repetir a mesma operação.
    status, turno = eq.enviar(chat, "Hoje tive um dia difícil no trabalho.", chave)
    if status == 200:
        print(turno["estado"], turno["resposta"])
    else:
        print(status, turno.get("codigo"), turno.get("request_id"))
    for efeito in turno.get("efeitos", []):
        print("salvo:", efeito["tipo"], efeito["recurso_id"], "desfazer:", efeito["acao_id"])
finally:
    eq.cli.close()
```

## Troubleshooting

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `401 nao_autorizado` | Token ausente/expirado | Gere novo token e repita. |
| `404` em recurso seu | ID de outra conta, conversa substituída ou inexistente | Confirme o `conversa_id` atual com `GET /v1/chat/ativo`. |
| `409 turno_em_processamento` | Turno anterior da mesma conversa ainda rodando | Aguarde e repita com a mesma chave. |
| `409 conflito` de revisão | Alguém editou antes de você | No Perfil, releia antes de editar. Para Momentos, não tente adivinhar a revisão. |
| `estado: triagem_indisponivel` | JEV desabilitado/fora | Verifique `HABILITAR_JEV=true` e `OPENCODE_API_KEY` no servidor. |
| `estado: respondido` sem `efeitos` | Foi conversa/guardrail, não relato salvável | Normal; a mensagem não gerou Momento. |
| `POST /v1/relatorios` sempre `pendente` | Worker parado | Verifique o contêiner `worker`, os eventos de publicação e a fila no RabbitMQ. `/ready` testa só a conexão com o broker e com o banco. |
| `429 limite` no apoio próximo | Mais de 5 buscas em 10 min | Aguarde a janela; não insista. |
| `/ready` com `503` | Postgres ou RabbitMQ fora | Suba os serviços; a API continua de pé mas degradada. |
