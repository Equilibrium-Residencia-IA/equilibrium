"""Verify corpus/index hashes and reproduce the stored Top-5 scores."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rag002-qa-runtime"))

import numpy as np
from sentence_transformers import SentenceTransformer

OUT = Path(__file__).resolve().parent
RESULTS = json.loads((OUT / "resultados.json").read_text(encoding="utf-8"))
REVISION = RESULTS["revision"]
MODEL_PATH = Path.home() / ".cache" / "huggingface" / "hub" / (
    "models--intfloat--multilingual-e5-base/snapshots/" + REVISION
)


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


model = SentenceTransformer(str(MODEL_PATH), device="cpu", local_files_only=True)
query = model.encode(
    ["query: " + RESULTS["query"]], batch_size=1, show_progress_bar=False,
    convert_to_numpy=True,
).astype(np.float32)[0]
query = query / max(float(np.linalg.norm(query)), 1e-12)
verified = {}
for variant, corpus_meta in RESULTS["corpora"].items():
    corpus_path = ROOT / corpus_meta["path"]
    index_path = OUT / corpus_meta["index_file"]
    if digest(corpus_path) != corpus_meta["sha256"]:
        raise ValueError(f"Hash do corpus {variant} diverge")
    if digest(index_path) != corpus_meta["index_sha256"]:
        raise ValueError(f"Hash do índice {variant} diverge")
    vectors = np.load(index_path, allow_pickle=False)
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))["chunks"]
    scores = vectors @ query
    top = np.argsort(-scores, kind="stable")[:5]
    actual = RESULTS["rankings"][variant]
    for rank, index in enumerate(top):
        if actual[rank]["id"] != corpus[index]["id"]:
            raise ValueError(f"ID diverge em {variant}, posição {rank + 1}")
        if abs(actual[rank]["score"] - float(scores[index])) > 1e-7:
            raise ValueError(f"Score diverge em {variant}, posição {rank + 1}")
    verified[variant] = {
        "corpus_sha256_ok": True,
        "index_sha256_ok": True,
        "query_top5_ids_and_scores_ok": True,
        "chunks": len(corpus),
        "dimension": int(vectors.shape[1]),
        "norm_min": float(np.linalg.norm(vectors, axis=1).min()),
        "norm_max": float(np.linalg.norm(vectors, axis=1).max()),
    }

report = {"verified": True, "variants": verified}
(OUT / "verificacao.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False, indent=2))
