<#
.SYNOPSIS
  Sobe o ambiente local para o protótipo web com UM comando: Postgres e RabbitMQ (Docker), migrações,
  seed de 2 contas sintéticas, worker de relatórios e a API com provedores falsos.

.DESCRIPTION
  Define ENVIRONMENT=local e EQ_PROVIDERS=fake: nenhum provedor real é chamado e nenhuma chave é lida.
  A API fica em http://localhost:8000 (docs em /docs, esquema em /openapi.json). Ctrl+C encerra a API e o worker.
  Uso (na raiz do repositório):   powershell -File backend/scripts/dev.ps1
  Variáveis opcionais: PORTA_API (padrão 8000), DATABASE_URL (padrão: o Postgres do docker-compose).
#>
$ErrorActionPreference = "Stop"
$raiz = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $raiz
$py = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Falta o venv em .venv (python -m venv .venv; pip install -e ./backend)." }

$env:ENVIRONMENT = "local"
$env:EQ_PROVIDERS = "fake"
$env:PYTHONIOENCODING = "utf-8"
$porta = if ($env:PORTA_API) { $env:PORTA_API } else { "8000" }

Write-Host "[dev] subindo Postgres e RabbitMQ (docker compose)..."
docker compose up -d --wait postgres rabbitmq
if ($LASTEXITCODE -ne 0) { throw "docker compose falhou" }

Write-Host "[dev] migrações e seed (2 contas sintéticas)..."
& $py backend/scripts/migrar.py
if ($LASTEXITCODE -ne 0) { throw "migração falhou" }
& $py backend/scripts/semear.py
if ($LASTEXITCODE -ne 0) { throw "seed falhou" }

Write-Host "[dev] iniciando o worker..."
$worker = Start-Process -FilePath $py -ArgumentList "backend/scripts/worker.py" -PassThru -NoNewWindow
try {
    Write-Host "[dev] API em http://localhost:$porta/docs  (contas: dev-1 e dev-2, token em POST /dev/token)"
    & $py -m uvicorn equilibrium.api.app:criar_app_producao --factory --host 127.0.0.1 --port $porta
} finally {
    if ($worker -and -not $worker.HasExited) { Stop-Process -Id $worker.Id -Force }
}
