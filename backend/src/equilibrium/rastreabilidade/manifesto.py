"""Manifesto de execução (2.B, camada 1): o que estava em vigor quando um turno ou job rodou.

`construir()` devolve `{"manifest_hash", "conteudo"}`. O hash é SHA-256 do conteúdo canônico, então dois
turnos com a mesma combinação de versões compartilham o mesmo registro (deduplicado). O conteúdo é só
metadado: sem texto de pessoa, sem segredos e sem URLs de conexão. Flags de ambiente seguem uma lista
fechada (`FLAGS_PERMITIDAS`); qualquer outra variável fica de fora.
"""

from __future__ import annotations

import os
import subprocess
from importlib import metadata
from pathlib import Path

from equilibrium.rastreabilidade.versoes import sha256_json, sha256_texto, versoes

FLAGS_PERMITIDAS = (
    "AMBIENTE", "ENVIRONMENT", "EQ_PROVIDERS", "HABILITAR_GROQ", "HABILITAR_JEV", "HABILITAR_PLACES",
    "MINIMIZAR_GROQ", "FILTRO_IDENTIFICADORES_JEV", "FILTRO_IDENTIFICADORES_TRIAGEM",
)
_RAIZ = Path(__file__).resolve().parents[3]  # backend/


def _commit() -> str:
    explicito = os.getenv("EQ_COMMIT")
    if explicito:
        return explicito
    try:
        saida = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=_RAIZ, capture_output=True,
                               text=True, timeout=5, check=True)
        return saida.stdout.strip() or "desconhecido"
    except Exception:  # noqa: BLE001 - sem git (imagem de produção): vale o EQ_COMMIT da build
        return "desconhecido"


def _pacote() -> str:
    try:
        return metadata.version("equilibrium")
    except metadata.PackageNotFoundError:
        return "desconhecido"


def _lock_sha256() -> str | None:
    lock = _RAIZ / "requirements.lock"
    return sha256_texto(lock.read_text(encoding="utf-8")) if lock.exists() else None


def _modelo() -> dict:
    """Parâmetros do modelo conversacional. Espelham `api/app.py`, que lê as mesmas variáveis."""
    return {
        "provedor": "groq", "nome": os.getenv("GROQ_MODELO", "openai/gpt-oss-120b"), "temperature": 0.6,
        "timeout_s": float(os.getenv("PRAZO_MODELO_SEGUNDOS", "30")),
        "tentativas": int(os.getenv("TENTATIVAS_MODELO", "2")),
        "prazo_turno_s": float(os.getenv("PRAZO_TURNO_SEGUNDOS", "60")),
    }


def _embedding() -> dict:
    from equilibrium.integracoes.armazenamento import MODELO_EMBEDDING

    return {"modelo": MODELO_EMBEDDING, "dimensao": 384, "metrica": "cosine", "colecao_momentos": "momentos"}


def _limites() -> dict:
    from equilibrium.agentes.anamnese_checkin.assistente import Limites

    padrao = Limites()
    return {"mensagens_recentes": padrao.mensagens_recentes, "memorias_perfil": padrao.memorias_perfil,
            "chamadas_modelo": padrao.chamadas_modelo, "chamadas_ferramenta": padrao.chamadas_ferramenta}


_CACHE: dict = {}


def do_processo() -> dict:
    """Manifesto do processo, calculado uma vez (versões e flags não mudam durante a vida do processo)."""
    if not _CACHE:
        _CACHE.update(construir())
    return _CACHE


def construir() -> dict:
    v = versoes()
    conteudo = {
        "commit": _commit(), "pacote": _pacote(), "lock_sha256": _lock_sha256(),
        "prompt": v["prompt"], "ferramentas": v["ferramentas"], "politicas": v["politicas"],
        "formularios": v["formularios"], "privacidade": v["privacidade"],
        "modelo": _modelo(), "classificador": {"nome": "jev-1.14", "limiar_triagem": 0.50},
        "embedding": _embedding(), "limites": _limites(),
        "flags": {nome: os.environ[nome] for nome in FLAGS_PERMITIDAS if nome in os.environ},
    }
    # Identidade do comportamento: o que muda decisões. Fora dela ficam commit, pacote, lock e flags
    # de ambiente, que mudam a cada build sem alterar o comportamento avaliado.
    comportamento = {k: conteudo[k] for k in ("prompt", "ferramentas", "politicas", "modelo", "classificador",
                                              "embedding", "limites")}
    return {"manifest_hash": sha256_json(conteudo), "comportamento_hash": sha256_json(comportamento),
            "conteudo": conteudo}
