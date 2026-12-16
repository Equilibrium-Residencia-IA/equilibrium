"""Cliente do ChromaDB: serviço HTTP na rede interna em produção, pasta local só em desenvolvimento (D11, #3).

- `CHROMA_HOST` definido → `HttpClient` (`CHROMA_PORT`, `CHROMA_SSL=1`, `CHROMA_TOKEN` opcional).
- Sem `CHROMA_HOST` → `PersistentClient` na pasta local, **exceto em produção**, onde a ausência falha fechada:
  o índice não pode viver no disco de uma instância da API.
"""

from __future__ import annotations

import os
from pathlib import Path

import chromadb

from equilibrium.bordas import ambiente


class ChromaMalConfigurado(RuntimeError):
    """Configuração do ChromaDB inválida para o ambiente."""


def configurado_http() -> bool:
    return bool(os.getenv("CHROMA_HOST", "").strip())


def criar_cliente(pasta_local: Path) -> chromadb.ClientAPI:
    """Cliente HTTP quando `CHROMA_HOST` existe; senão o persistente em `pasta_local` (nunca em produção)."""
    host = os.getenv("CHROMA_HOST", "").strip()
    if host:
        try:
            porta = int(os.getenv("CHROMA_PORT", "").strip() or "8000")
        except ValueError:
            raise ChromaMalConfigurado("CHROMA_PORT precisa ser um número") from None
        token = os.getenv("CHROMA_TOKEN", "").strip()
        return chromadb.HttpClient(
            host=host, port=porta, ssl=os.getenv("CHROMA_SSL") == "1",
            headers={"Authorization": f"Bearer {token}"} if token else None,
        )
    if ambiente.resolvido() == "producao":
        raise ChromaMalConfigurado("em produção o ChromaDB é um serviço: defina CHROMA_HOST")
    return chromadb.PersistentClient(path=str(pasta_local))
