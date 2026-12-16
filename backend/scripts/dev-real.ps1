<#
.SYNOPSIS
  Sobe o ambiente local com os provedores REAIS (Groq e Google Places), usando as chaves do seu ambiente.

.DESCRIPTION
  Igual ao dev.ps1, mas SEM EQ_PROVIDERS=fake. As chaves podem estar nesta sessão do PowerShell OU no arquivo .env da
  raiz do repositório (o backend já carrega esse .env). O script só confere se cada chave EXISTE, nunca imprime nem
  grava um valor, e não altera o .env.

  Chaves (defina na sessão ou no .env):
    GROQ_API_KEY          obrigatória: conversa do assistente e síntese do relatório
    OPENCODE_API_KEY      necessária para a TRIAGEM (JEV): sem ela a triagem fica indisponível e, pela spec, o
                          assistente NÃO responde (o turno devolve só a orientação)
    GOOGLE_PLACES_API_KEY opcional: sem ela a busca de unidades do Apoio fica indisponível (CVV e SAMU continuam)

  Habilitação por destino (§6): o script liga HABILITAR_GROQ, HABILITAR_JEV e HABILITAR_PLACES SÓ neste processo e só
  para as chaves que existem. Sem esses flags o backend não envia nada, mesmo com a chave configurada. Se você já
  definiu um HABILITAR_* na sessão (ex.: $env:HABILITAR_JEV = "0"), o valor é respeitado.

  ENVIRONMENT=local continua ligado para o protótipo web: token de DEV (dev-1/dev-2) e CORS para http://localhost:5173.
  Os simuladores de falha (X-Debug-Simulate) dependem dos provedores falsos e NÃO funcionam neste modo.

  ATENÇÃO: o texto digitado no chat sai para os provedores. Use só dados inventados.
  Uso (na raiz do repositório):   powershell -File backend/scripts/dev-real.ps1
  Variáveis opcionais: PORTA_API (padrão 8000), DATABASE_URL (padrão: o Postgres do docker-compose).
#>
$ErrorActionPreference = "Stop"
$raiz = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $raiz
$py = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Falta o venv em .venv (python -m venv .venv; pip install -e ./backend)." }

# --- Provedores reais: falha cedo, com mensagem clara, e sem mostrar valores de chave ---
if ($env:EQ_PROVIDERS -and $env:EQ_PROVIDERS.Trim().ToLower() -eq "fake") {
    throw "EQ_PROVIDERS=fake está definido nesta sessão. Remova com: Remove-Item Env:EQ_PROVIDERS (ou use dev.ps1 para o modo falso)."
}
Remove-Item Env:EQ_PROVIDERS -ErrorAction SilentlyContinue

# Só testa a PRESENÇA da chave (sessão ou .env da raiz). Nunca devolve nem imprime o valor.
$arquivoEnv = Join-Path $raiz ".env"
function Test-ChaveDefinida([string]$nome) {
    if ([Environment]::GetEnvironmentVariable($nome, "Process")) { return $true }
    if (Test-Path $arquivoEnv) {
        return [bool](Select-String -Path $arquivoEnv -Pattern "^\s*$nome\s*=\s*[^\s#]" -Quiet)
    }
    return $false
}
$temGroq   = Test-ChaveDefinida "GROQ_API_KEY"
$temJev    = Test-ChaveDefinida "OPENCODE_API_KEY"
$temPlaces = Test-ChaveDefinida "GOOGLE_PLACES_API_KEY"

if (-not $temGroq) {
    throw 'Falta GROQ_API_KEY. Coloque GROQ_API_KEY=... no .env da raiz do repositório ou defina nesta sessão: $env:GROQ_API_KEY = "<sua chave>"'
}
if (-not $temJev) {
    Write-Warning "OPENCODE_API_KEY não encontrada: a triagem (JEV) ficará indisponível e o assistente NÃO vai responder (a spec exige triagem antes do agente). O turno devolve só a orientação."
}
if (-not $temPlaces) {
    Write-Warning "GOOGLE_PLACES_API_KEY não encontrada: a busca de unidades do Apoio ficará indisponível (CVV e SAMU continuam)."
}

# Autorização explícita por destino (§6), só neste processo. Respeita um HABILITAR_* já definido na sessão.
if (-not $env:HABILITAR_GROQ)   { $env:HABILITAR_GROQ   = "1" }
if (-not $env:HABILITAR_JEV)    { $env:HABILITAR_JEV    = $(if ($temJev) { "1" } else { "0" }) }
if (-not $env:HABILITAR_PLACES) { $env:HABILITAR_PLACES = $(if ($temPlaces) { "1" } else { "0" }) }

$env:ENVIRONMENT = "local"
$env:PYTHONIOENCODING = "utf-8"
$porta = if ($env:PORTA_API) { $env:PORTA_API } else { "8000" }

Write-Host "[dev-real] provedores REAIS. Chaves encontradas: Groq=$temGroq, JEV(OpenCode)=$temJev, Places=$temPlaces."
Write-Host "[dev-real] habilitados: HABILITAR_GROQ=$env:HABILITAR_GROQ HABILITAR_JEV=$env:HABILITAR_JEV HABILITAR_PLACES=$env:HABILITAR_PLACES"
Write-Host "[dev-real] use apenas dados inventados: o texto do chat sai para os provedores."

Write-Host "[dev-real] subindo Postgres e RabbitMQ (docker compose)..."
docker compose up -d --wait postgres rabbitmq
if ($LASTEXITCODE -ne 0) { throw "docker compose falhou" }

Write-Host "[dev-real] migrações e seed (2 contas sintéticas)..."
& $py backend/scripts/migrar.py
if ($LASTEXITCODE -ne 0) { throw "migração falhou" }
& $py backend/scripts/semear.py
if ($LASTEXITCODE -ne 0) { throw "seed falhou" }

Write-Host "[dev-real] iniciando o worker (herda este ambiente, com as chaves)..."
$worker = Start-Process -FilePath $py -ArgumentList "backend/scripts/worker.py" -PassThru -NoNewWindow
try {
    Write-Host "[dev-real] API em http://localhost:$porta/docs  (contas: dev-1 e dev-2, token em POST /dev/token)"
    & $py -m uvicorn equilibrium.api.app:criar_app_producao --factory --host 127.0.0.1 --port $porta
} finally {
    if ($worker -and -not $worker.HasExited) { Stop-Process -Id $worker.Id -Force }
}
