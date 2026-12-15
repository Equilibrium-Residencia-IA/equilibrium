from __future__ import annotations

import chromadb

from equilibrium.config import DADOS_DIR

CHROMA_DIR = DADOS_DIR / "chroma"


def cliente_padrao() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=str(CHROMA_DIR))


def obter_colecao(cliente: chromadb.ClientAPI, nome: str):
    return cliente.get_collection(nome)


def recriar_colecao(cliente: chromadb.ClientAPI, nome: str, versao: str):
    try:
        cliente.delete_collection(nome)
    except Exception:  # noqa: BLE001 - não existia
        pass
    return cliente.create_collection(nome, metadata={"hnsw:space": "cosine", "versao": versao})
