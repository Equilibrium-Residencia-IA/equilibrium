"""Build independent E5 indexes for the RAG-002 A/B/C corpus pilot."""
import hashlib
import json
import os
import platform
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rag002-qa-runtime"))

import numpy as np
import sentence_transformers
import torch
import transformers
from sentence_transformers import SentenceTransformer

OUT = Path(__file__).resolve().parent
REVISION = "d128750597153bb5987e10b1c3493a34e5a4502a"
MODEL_PATH = Path.home() / ".cache" / "huggingface" / "hub" / (
    "models--intfloat--multilingual-e5-base/snapshots/" + REVISION
)
QUERY = (
    "Estou tão estressada com o trabalho que até quando chego em casa "
    "continuo pensando nos problemas. Tem alguma coisa que eu possa tentar?"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_corpus(variant: str):
    path = ROOT / "rag002-qa" / f"corpus-{variant}.json"
    data = path.read_bytes()
    chunks = json.loads(data)["chunks"]
    if len(chunks) != 341 or len({chunk["id"] for chunk in chunks}) != 341:
        raise ValueError(f"Corpus {variant} deve conter 341 IDs únicos")
    return path, data, chunks


def l2_normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


def main():
    model = SentenceTransformer(
        str(MODEL_PATH),
        device="cpu",
        local_files_only=True,
        model_kwargs={"torch_dtype": torch.float32},
    )
    model.eval()
    model_hashes = {
        name: sha256(MODEL_PATH / name)
        for name in ("model.safetensors", "config.json", "tokenizer.json")
    }
    output = {
        "status": "completed",
        "model": "intfloat/multilingual-e5-base",
        "revision": REVISION,
        "model_files_sha256": model_hashes,
        "execution": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "sentence_transformers": sentence_transformers.__version__,
            "transformers": transformers.__version__,
            "device": "cpu",
            "dtype": "float32",
            "batch_size": 32,
            "normalized_embeddings": True,
            "normalization": "float32 NumPy L2 normalization, matching the original pipeline",
            "similarity": "dot product of L2-normalized float32 vectors (cosine)",
            "passage_prefix": "passage: ",
            "query_prefix": "query: ",
            "top_k": 5,
        },
        "query": QUERY,
        "corpora": {},
        "rankings": {},
    }
    query_vector = model.encode(
        ["query: " + QUERY], batch_size=1, show_progress_bar=False,
        convert_to_numpy=True,
    ).astype(np.float32, copy=False)[0]
    query_vector = query_vector / max(float(np.linalg.norm(query_vector)), 1e-12)
    for variant in "ABC":
        path, raw, chunks = load_corpus(variant)
        passages = ["passage: " + chunk["index_text"] for chunk in chunks]
        vectors = model.encode(
            passages,
            batch_size=32,
            show_progress_bar=True,
            convert_to_numpy=True,
        ).astype(np.float32, copy=False)
        vectors = l2_normalize(vectors)
        norms = np.linalg.norm(vectors, axis=1)
        if vectors.shape != (341, 768) or not np.allclose(norms, 1.0, atol=1e-5):
            raise ValueError(f"Dimensão ou normalização inválida no índice {variant}")
        scores = vectors @ query_vector
        ranking = np.argsort(-scores, kind="stable")[:5]
        index_path = OUT / f"indice-{variant}.npy"
        np.save(index_path, vectors, allow_pickle=False)
        output["corpora"][variant] = {
            "path": str(path.relative_to(ROOT)),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "chunks": len(chunks),
            "embedding_dimension": int(vectors.shape[1]),
            "index_file": index_path.name,
            "index_sha256": sha256(index_path),
            "norm_min": float(norms.min()),
            "norm_max": float(norms.max()),
        }
        output["rankings"][variant] = [
            {
                "rank": rank,
                "id": chunks[i]["id"],
                "document": chunks[i]["doc_path"],
                "title": chunks[i]["doc_title"],
                "score": float(scores[i]),
                "text": chunks[i]["text"],
                "context": chunks[i]["context"],
                "index_text": chunks[i]["index_text"],
            }
            for rank, i in enumerate(ranking, start=1)
        ]
    results_path = OUT / "resultados.json"
    results_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "results": str(results_path),
        "model_sha256": model_hashes["model.safetensors"],
        "rankings": {
            key: [(row["rank"], row["id"], round(row["score"], 6))
                 for row in value]
            for key, value in output["rankings"].items()
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
