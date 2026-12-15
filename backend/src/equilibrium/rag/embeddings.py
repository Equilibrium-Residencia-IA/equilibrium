"""Geração local de embeddings com carregamento preguiçoso."""

from threading import Lock

from sentence_transformers import SentenceTransformer

MODELO_EMBEDDING = "paraphrase-multilingual-MiniLM-L12-v2"  # o mesmo do 03_langgraph

_modelo: SentenceTransformer | None = None
_modelo_lock = Lock()


def embed(textos: list[str]) -> list[list[float]]:
    """Carrega o modelo só no primeiro uso (o carregamento é lento)."""
    global _modelo
    modelo = _modelo
    if modelo is None:
        with _modelo_lock:
            if _modelo is None:
                _modelo = SentenceTransformer(MODELO_EMBEDDING)
            modelo = _modelo
    return modelo.encode(textos, normalize_embeddings=True).tolist()
