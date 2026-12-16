# Protótipo web do app Equilibrium

Cliente web (Vue 3 + TypeScript + Vite) que **simula o app mobile** e conversa com a **API real rodando localmente**.
Serve para testar a API nas fases de teste e validar as regras do produto com olho humano. Não é o app final:
consome só o contrato HTTP `/v1` (o mesmo que o app Android consumirá) e não usa atalhos fora dele.
Só dados sintéticos; nenhuma chave real.

## Como rodar (Windows / PowerShell)

1. **Suba a API local** (Postgres, RabbitMQ, migrações, seed de 2 contas, worker e API com provedores falsos):

   ```powershell
   powershell -File backend/scripts/dev.ps1
   ```

   Detalhes, portas e variáveis em [`docs/API_LOCAL.md`](../docs/API_LOCAL.md). A API fica em `http://localhost:8000`.

2. **Suba o protótipo**:

   ```powershell
   cd frontend-proto
   npm install
   npm run dev
   ```

   Abra <http://localhost:5173>. Em janela larga o app aparece num frame de celular 390×844; em janela estreita ocupa a tela.

3. **Entre**: na tela de login, use o **login fixo** `voce@local.dev` / `equilibrium` (entra como `dev-1`) ou os botões
   `dev-1` e `dev-2` do bloco "Modo local". Tudo usa o token de DEV, ativo só com `ENVIRONMENT=local`.
   Para mudar o login fixo: `VITE_LOGIN_LOCAL_EMAIL` e `VITE_LOGIN_LOCAL_SENHA` no `.env`.

## Comandos

| Comando | O que faz |
|---|---|
| `npm run dev` | servidor de desenvolvimento (porta 5173; proxy `/v1`, `/dev`, `/health`, `/ready` → API) |
| `npm run build` | checagem de tipos + build de produção |
| `npm run typecheck` | só `vue-tsc` |
| `npm run sync:api` | baixa `/openapi.json` da API local e regenera `src/api/schema.d.ts` |
| `npm test` | testes unitários (Vitest) |
| `npm run test:e2e` | smoke E2E (Playwright) contra a **API local real**; precisa da API no ar |
| `npm run capturas` | tira capturas das telas em `e2e/capturas/` (conferência visual com o mockup) |

Primeira vez com Playwright: `npx playwright install chromium`.

## Variáveis (`.env.example`)

| Variável | Padrão | Uso |
|---|---|---|
| `VITE_API_PROXY` | `http://localhost:8000` | destino do proxy do Vite |
| `VITE_API_BASE_URL` | vazio (mesma origem, via proxy) | use para apontar para outra API |
| `VITE_USE_MOCK` | `false` | **só mostra o selo "modo mock"**; não existe API simulada completa (ver lacunas) |
| `VITE_FEATURE_FECHAMENTO` | `true` | tela "Concluir check-in" (apaga a conversa) |
| `VITE_FEATURE_APOIO_CEP` | `false` | busca por CEP no Apoio (decisão de produto pendente) |

## Painel de desenvolvedor

Botão "DEV" flutuante (fechado por padrão). Permite: trocar entre `dev-1` e `dev-2` (teste de isolamento),
ver o último request (método, rota, status, `request_id`, `trace_id`, `manifest_hash`, `Idempotency-Key`, tempo e
corpo sem tokens), **reenviar com a mesma chave** (idempotência), ligar os **simuladores de falha**
(`X-Debug-Simulate`: triagem em alerta, triagem/classificação indisponíveis, falha pós-gravação, Places
parcial/sem resultados/indisponível, broker lento), expirar a sessão (testar 401 → login), simular offline e
simular data/hora/fuso do cliente. Os simuladores só funcionam com a API em modo local.

## Regras que o cliente cumpre

- Uma `Idempotency-Key` por tentativa lógica; retries reutilizam a chave; nova chave só por ação explícita.
- Só datas de calendário `YYYY-MM-DD`; períodos inclusivos; fuso da conta.
- Cartões "Momento salvo"/"Guardei no seu Perfil" nascem de `efeitos` da resposta, nunca do texto do modelo.
- Token só em `sessionStorage`; coordenadas só dentro da chamada de busca (nunca em storage, URL ou log);
  texto de conversa nunca é persistido no navegador.
- Nada de triagem, classificação ou datas relativas calculadas no cliente.

O que está em mock, o que diverge da spec e as decisões pendentes: [`docs/PROTOTIPO_LACUNAS.md`](../docs/PROTOTIPO_LACUNAS.md).

## Usar o backend publicado do time (modo remoto)

```powershell
npm run dev:remoto
```

Lê `.env.remoto` (`VITE_BACKEND=remoto`, proxy para `https://ic-docker.tail44e7f0.ts.net:10000`). O proxy do Vite evita CORS. Diferenças tratadas em `src/api/remoto.ts` e `src/api/auth.ts`:

- Login em `/v1/auth/login`, com `access_token`/`refresh_token`. Não há "esqueci minha senha" nem conta de seed (`/dev/token`).
- Formulário `checkin-v1` (5 perguntas) convertido para a tela de Anamnese; envia só `valor` e `revisao_esperada`.
- Sem `/v1/me/consentimentos`: o aceite dos Termos fica só neste navegador (não é registro no servidor).
- Sem `/v1/chats/{id}/concluir`: "concluir" troca a conversa ativa. Sem `/v1/limites`: valores padrão.
- Não verificado contra o servidor real; o contrato vem do handoff.
