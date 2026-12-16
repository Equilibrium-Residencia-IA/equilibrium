"""Smoke pós-deploy (§12.5) contra uma API em execução. Só dados sintéticos; a conversa de smoke é concluída no fim.

    python backend/scripts/smoke_deploy.py --url http://127.0.0.1:8000 [--token-dev dev-1] [--logs-cmd "..."|--logs arquivo]

A sessão vem de `--token` ou da variável EQ_SMOKE_TOKEN (conta dedicada ao smoke; nunca use conta de pessoa).
`--token-dev CONTA` pede um token em /dev/token e só funciona com ENVIRONMENT=local. Use uma conta SEM conversa ativa:
o smoke recusa (e preserva) uma conversa existente. Para conferir o rastreio, os logs são lidos depois do fluxo:
    --logs-cmd "docker compose -p <projeto> logs --no-log-prefix api worker"   (sem shell; o comando é do operador)
Saída: uma linha por etapa e código de saída 0 (aprovado) ou 1 (reprovado). Nunca imprime o token.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import httpx  # noqa: E402

from equilibrium.operacao import smoke  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", required=True, help="base da API, ex.: http://127.0.0.1:8000")
    p.add_argument("--token", help="token de sessão da conta de smoke (ou EQ_SMOKE_TOKEN)")
    p.add_argument("--token-dev", metavar="CONTA", help="conta de seed; só com ENVIRONMENT=local")
    p.add_argument("--logs", metavar="ARQUIVO", help="arquivo de logs JSON do deploy (lido depois do fluxo)")
    p.add_argument("--logs-cmd", metavar="COMANDO", help="comando que imprime os logs JSON do deploy (executado depois do fluxo, sem shell)")
    p.add_argument("--exigir-momento", action="store_true", help="o turno deve criar um Momento (use com provedores falsos)")
    p.add_argument("--timeout", type=float, default=120.0, help="segundos de espera pelo relatório (padrão 120)")
    a = p.parse_args()

    with httpx.Client(base_url=a.url.rstrip("/"), timeout=30.0) as http:
        token = a.token or os.getenv("EQ_SMOKE_TOKEN")
        if a.token_dev:
            r = http.post("/dev/token", json={"conta": a.token_dev})
            if r.status_code != 200:
                print(f"FALHA token-dev - HTTP {r.status_code} (rota só existe com ENVIRONMENT=local; contas de seed: dev-1, dev-2, após semear.py)")
                return 1
            token = r.json().get("access_token") or r.json().get("token")
        if not token:
            print("FALHA sessao - informe --token, EQ_SMOKE_TOKEN ou --token-dev")
            return 1
        http.headers["Authorization"] = f"Bearer {token}"
        logs = None
        if a.logs_cmd:
            logs = lambda: subprocess.run(shlex.split(a.logs_cmd), capture_output=True, text=True, encoding="utf-8",  # noqa: E731
                                          errors="replace", timeout=60).stdout.splitlines()
        elif a.logs:
            logs = lambda: Path(a.logs).read_text(encoding="utf-8", errors="replace").splitlines()  # noqa: E731
        relato = smoke.executar(http, exigir_momento=a.exigir_momento, tempo_limite=a.timeout, logs=logs)
    print(relato.texto())
    return 0 if relato.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
