"""Registro mínimo de exclusões de conta, FORA do alcance dos backups restauráveis (§6).

Arquivo JSONL só de anexar, num volume próprio (`EQ_REGISTRO_EXCLUSOES`). Cada linha tem apenas ids e o HMAC da
identidade externa, nenhum conteúdo. Depois de restaurar um backup, as linhas posteriores ao backup são reaplicadas
antes de reabrir o tráfego. Este arquivo NÃO entra no backup: copie-o por um caminho separado e mais protegido.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

CAMPOS = {"usuario_id", "diario_id", "identidade_hash", "em"}


def caminho() -> Path:
    from equilibrium.config import DADOS_DIR

    return Path(os.getenv("EQ_REGISTRO_EXCLUSOES") or DADOS_DIR / "registro_exclusoes.jsonl")


def ler(arquivo: Path | None = None) -> list[dict]:
    """Entradas sem repetição, em ordem. Linha corrompida falha alto: o registro não pode ser ignorado."""
    arquivo = arquivo or caminho()
    if not arquivo.exists():
        return []
    vistos: dict[str, dict] = {}
    for numero, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1):
        if not linha.strip():
            continue
        try:
            entrada = json.loads(linha)
        except ValueError as erro:
            raise ValueError(f"registro de exclusões corrompido na linha {numero}") from erro
        if set(entrada) != CAMPOS:
            raise ValueError(f"registro de exclusões com campos inesperados na linha {numero}")
        vistos.setdefault(entrada["usuario_id"], entrada)
    return list(vistos.values())


def registrar_conta(usuario_id: str, diario_id: str, identidade_hash: str, arquivo: Path | None = None) -> bool:
    """Acrescenta a exclusão (idempotente) e força a gravação em disco. Devolve se acrescentou agora."""
    arquivo = arquivo or caminho()
    if any(e["usuario_id"] == usuario_id for e in ler(arquivo)):
        return False
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    linha = json.dumps({"usuario_id": usuario_id, "diario_id": diario_id, "identidade_hash": identidade_hash,
                        "em": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False)
    with open(arquivo, "a", encoding="utf-8") as f:
        f.write(linha + "\n")
        f.flush()
        os.fsync(f.fileno())
    return True
