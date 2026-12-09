"""Ressegmenta a exportação documental do RAG-002 sem carregar modelos."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from statistics import mean
from zipfile import ZipFile

import tokenizers
from tokenizers import Tokenizer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
AUDIT = ROOT / "validacao-rag002-e5"
REVIEW = ROOT / "revisao-ticket-241"
ZIP_NAME = "equilibrium-feature-ticket-241-chunking-context.zip"
LIMIT = 512
VARIANTS = {"A": "original", "B": "curada", "C": "controle"}
TABLE_SEP = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*")
CAPTION = re.compile(r"\s*[*_]*\s*(?:tabela|table|quadro|tab\.)\s*\d+", re.I)
ITEM = re.compile(r"(?m)^(?:[-*+]|[0-9]+[.)])[ 	]+")
SENTENCE = re.compile(r"""(?<![.!?])(?:[!?]+|\.(?!\.))["'”’»)]*(?=\s|$)""")
ABBREVIATION = re.compile(
    r"\b(?:[A-ZÀ-ÖØ-Þ]|et al|Dr|Dra|Sr|Sra|Vol|Núm|pp|p|Fig|Tab|No|e\.g|i\.e|vs)\.$", re.I
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def index_text(breadcrumb, context, text):
    ctx = f"\n{context}" if context else ""
    return f"{breadcrumb}{ctx}\n\n{text}"


def table_spans(text):
    """Identifica a legenda, o cabeçalho e os limites de linha de cada tabela."""
    lines = list(re.finditer(r"[^\n]+(?:\n|$)|\n", text))
    for i in range(1, len(lines) - 1):
        header, sep = lines[i - 1:i + 1]
        if "|" not in header[0] or not TABLE_SEP.fullmatch(sep[0]):
            continue
        rows = []
        for row in lines[i + 1:]:
            if "|" not in row[0]:
                break
            rows.append(row)
        if not rows:
            continue
        start = header.start()
        before = text[:start].rstrip()
        previous = before.split("\n")[-1]
        if CAPTION.match(previous):
            start = len(before) - len(previous)
        yield start, sep.end(), tuple(r.end() for r in rows)


def split_text(text, fits):
    """Preserva fatias exatas e repete apenas cabeçalhos de tabelas já presentes."""
    tables = list(table_spans(text))
    boundaries = {len(text): "fim"}
    for match in SENTENCE.finditer(text):
        if not ABBREVIATION.search(text[max(0, match.start() - 15):match.start() + 1]):
            boundaries[match.end()] = "frase"
    for match in re.finditer(r"\n{2,}|(?m:^[ \t]*#{1,6}[ \t]+)", text):
        if not text[match.start():match.end()].lstrip().startswith("#"):
            boundaries[match.end()] = "bloco"
        elif match.start():
            boundaries[match.start()] = "bloco"
    items = list(ITEM.finditer(text))
    for i, match in enumerate(items):
        next_item = items[i + 1].start() if i + 1 < len(items) else len(text)
        paragraph = text.find("\n\n", match.end(), next_item)
        item_end = paragraph if paragraph != -1 else next_item
        if fits(text[match.start():item_end]):
            boundaries = {pos: kind for pos, kind in boundaries.items()
                          if not match.start() < pos < item_end}
        if match.start():
            boundaries[match.start()] = "item"
    continuations = {}
    for start, head_end, rows in tables:
        boundaries = {pos: kind for pos, kind in boundaries.items() if not start < pos < rows[-1]}
        boundaries[start] = "antes_da_tabela"
        for end in rows:
            boundaries[end] = "linha_de_tabela"
        for end in rows[:-1]:
            continuations[end] = text[start:head_end]

    offset = 0
    cuts = sorted(boundaries, reverse=True)
    pieces = []
    while offset < len(text):
        prefix = continuations.get(offset, "")
        # Um corte já escolhido pode deixar espaços antes do próximo bloco.
        def rendered(end):
            return prefix + text[offset:end].rstrip()

        end = next(
            (end for end in cuts if end > offset and text[offset:end].strip() and fits(rendered(end))),
            None,
        )
        if end is not None:
            kind = boundaries[end]
        else:
            first = min(end for end in cuts if end > offset and text[offset:end].strip())
            require(
                not any(start <= offset < rows[-1] or offset < start < first for start, _, rows in tables),
                f"Uma linha de tabela com seu cabeçalho excede a janela na posição {offset}.",
            )
            words = (offset + m.end() for m in re.finditer(r"\S+(?:\s+|$)", text[offset:first]))
            end = next((end for end in reversed(list(words)) if fits(rendered(end))), None)
            require(end is not None, f"Unidade indivisível acima da janela na posição {offset}.")
            kind = "entre_palavras"
        # A camada de indexação usa texto sem whitespace periférico; o mapa retém a fatia integral.
        pieces.append((offset, end, prefix, (prefix + text[offset:end]).strip(), kind))
        offset = end
    return pieces


def normalized(text):
    return " ".join(text.casefold().split())


def context_decision(variant, context, change, piece, child_id, manual, split):
    if not context:
        return "", "remocao_curada" if variant == "B" and change else "ausente", None
    if not split:
        note = change["motivo"] if variant == "A" and change else None
        return context, "herdado_no_trecho_intacto", note
    if variant == "A" and change:
        return "", "pendente", "O contexto original foi removido ou cortado na revisão. " + change["motivo"]
    evidence = manual.get(child_id, {}).get(variant)
    if evidence:
        require(context == evidence["contexto"], f"Contexto da revisão manual diverge em {child_id}/{variant}.")
        require(all(normalized(q) in normalized(piece) for q in evidence["evidencias"]),
                f"Evidência da revisão manual mudou em {child_id}/{variant}.")
        return context, "reutilizado_revisado", evidence["motivo"]
    if normalized(context) in normalized(piece):
        return context, "reutilizado_literal", "Contexto integral encontrado no trecho."
    return "", "pendente", "Sem evidência suficiente de que o contexto integral descreve esta parte."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=Path.home() / "Downloads" / ZIP_NAME)
    parser.add_argument("--curada", type=Path, default=REVIEW / "chunks_hf.json")
    parser.add_argument("--saida", type=Path, default=HERE)
    args = parser.parse_args()
    source, history, baseline = read(args.curada), read(REVIEW / "log-contextos.json"), read(AUDIT / "resultado.json")
    hashes = {
        "curada": digest(args.curada.read_bytes()),
        "log": digest((REVIEW / "log-contextos.json").read_bytes()),
        "tokenizer": digest((AUDIT / "tokenizer.json").read_bytes()),
    }
    require(hashes == baseline["sha256"], "Entradas divergem da auditoria anterior.")
    require(digest(args.zip.read_bytes()) == history["sha256_originais"][ZIP_NAME], "ZIP divergente.")
    require(read(AUDIT / "sentence_bert_config.json")["max_seq_length"] ==
            read(AUDIT / "tokenizer_config.json")["model_max_length"] == LIMIT, "Limite divergente.")
    tokenizer = Tokenizer.from_file(str(AUDIT / "tokenizer.json"))
    tokenizer.no_padding()
    tokenizer.no_truncation()

    def count(breadcrumb, context, text):
        entry = (source["config"]["passage_prefix"] + index_text(breadcrumb, context, text)).strip()
        encoding = tokenizer.encode(entry, add_special_tokens=True)
        require(sum(encoding.special_tokens_mask) == 2, "Esperados dois tokens especiais.")
        return len(encoding.ids)

    require(source["config"]["passage_prefix"] == "passage: ", "Prefixo inesperado.")
    changes = {change["id"]: change for change in history["alteracoes"]}
    require(len(changes) == 114 and sum(not c["depois"] for c in changes.values()) == 104,
            "Curadoria esperada: 104 remoções e 10 cortes.")
    require(len(source["chunks"]) == len({c["id"] for c in source["chunks"]}) == 217,
            "Corpus original divergente.")
    manual_path = HERE / "revisao-contextos.json"
    manual = read(manual_path) if manual_path.exists() else {}
    used_manual = set()
    baseline_counts = {
        key: {row["id"]: row["total"] for row in baseline["variantes"][name]["por_entrada"]}
        for key, name in VARIANTS.items()
    }

    out = args.saida
    out.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.zip) as archive:
        documents = {Path(name).name: archive.read(name) for name in archive.namelist()
                     if "/RAG/docs/" in name and name.endswith(".md")}
        pipeline = archive.read(next(name for name in archive.namelist() if name.endswith("/RAG/rag_md_pipeline.py")))
    require(len(documents) == 6 and documents.keys() == {c["doc_path"] for c in source["chunks"]},
            "Inventário de Markdown divergente.")
    (out / "docs").mkdir(exist_ok=True)
    for name, data in documents.items():
        (out / "docs" / name).write_bytes(data)

    variants = {key: [] for key in VARIANTS}
    mapping, pending, positions = {}, [], Counter()
    for old in source["chunks"]:
        old_id, original_text, breadcrumb = old["id"], old["text"], old["breadcrumb"]
        change = changes.get(old_id)
        contexts = {"A": change["antes"] if change else old["context"], "B": old["context"], "C": ""}
        require(not change or change["depois"] == contexts["B"], f"Curadoria divergente: {old_id}.")
        require(old["index_text"] == index_text(breadcrumb, contexts["B"], original_text),
                f"Serialização anterior divergente: {old_id}.")
        original_counts = {key: count(breadcrumb, context, original_text) for key, context in contexts.items()}
        require(all(n == baseline_counts[key][old_id] for key, n in original_counts.items()),
                f"Contagem anterior divergente: {old_id}.")

        needs_split = max(original_counts.values()) > LIMIT
        # Reserva espaço apenas para versões candidatas após subdivisão.
        candidates = {contexts["B"], ""}
        if not change:
            candidates.add(contexts["A"])

        def fits(text):
            return all(count(breadcrumb, candidate, text) <= LIMIT for candidate in candidates)

        if needs_split:
            # Se só o contexto reprovado fazia exceder, preserva toda a unidade textual.
            pieces = split_text(original_text, fits) if not fits(original_text) else [
                (0, len(original_text), "", original_text, "fim")]
        else:
            pieces = [(0, len(original_text), "", original_text, "fim")]
        split = len(pieces) > 1
        require("".join(original_text[start:end] for start, end, *_ in pieces) == original_text,
                f"Falha na reconstrução de {old_id}.")
        children = []
        for start, end, prefix, piece, boundary in pieces:
            child_id = digest(f"{old_id}:{start}:{end}".encode())[:12] if split else old_id
            position = positions[old["doc_path"]]
            positions[old["doc_path"]] += 1
            decisions = {}
            for key, original in contexts.items():
                context, status, reason = context_decision(
                    key, original, change, piece, child_id, manual, needs_split and (split or key == "A")
                )
                if status == "reutilizado_revisado":
                    used_manual.add((child_id, key))
                if status == "pendente":
                    pending.append({"id_original": old_id, "id": child_id, "variante": key, "motivo": reason})
                total = count(breadcrumb, context, piece)
                require(0 < total <= LIMIT and piece.strip(), f"Entrada inválida: {child_id}/{key}.")
                decisions[key] = {"status": status, "motivo": reason, "tokens_e5": total}
                variants[key].append({
                    **old, "id": child_id, "position": position, "text": piece, "context": context,
                    "index_text": index_text(breadcrumb, context, piece),
                    "tokens": len(tokenizer.encode(piece, add_special_tokens=False).ids),
                    "embedding_tokens": total,
                })
            children.append({"id": child_id, "inicio": start, "fim_exclusivo": end,
                             "cabecalho_repetido": prefix, "corte": boundary, "contextos": decisions})
        mapping[old_id] = {"documento": old["doc_path"], "posicao_original": old["position"],
                           "tokens_antes": original_counts, "revisao_previa": change, "novos": children}
    require(used_manual == {(cid, k) for cid, entry in manual.items() for k in entry},
            "Há decisões manuais órfãs.")

    signature_fields = ("id", "doc_path", "position", "breadcrumb", "text", "parent_id", "parent_text")
    signature = [tuple(c[field] for field in signature_fields) for c in variants["C"]]
    require(len(signature) == len({row[0] for row in signature}), "IDs repetidos.")
    summary = {}
    for key, chunks in variants.items():
        require(signature == [tuple(c[field] for field in signature_fields) for c in chunks],
                f"Segmentação divergente: {key}.")
        require(all(c["index_text"] == index_text(c["breadcrumb"], c["context"], c["text"]) for c in chunks),
                f"Texto de indexação divergente: {key}.")
        counts = [count(c["breadcrumb"], c["context"], c["text"]) for c in chunks]
        require(counts == [c["embedding_tokens"] for c in chunks] and max(counts) <= LIMIT,
                f"Validação final de tokens falhou: {key}.")
        summary[key] = {
            "entradas": len(chunks), "contextos": sum(bool(c["context"]) for c in chunks),
            "maximo": max(counts), "media": round(mean(counts), 4), "excedentes": 0,
            "excedentes_antes": sum(n > LIMIT for n in baseline_counts[key].values()),
            "pendencias": sum(p["variante"] == key for p in pending),
        }
        stats = {"n_documents": len(documents), "n_chunks": len(chunks), "n_with_context": summary[key]["contextos"],
                 "tokens_avg": round(mean(c["tokens"] for c in chunks), 1),
                 "tokens_min": min(c["tokens"] for c in chunks), "tokens_max": max(c["tokens"] for c in chunks)}
        config = {**source["config"], "model_max_tokens": LIMIT, "context_backend": "none"}
        write(out / f"corpus-{key}.json", {"config": config, "stats": stats, "chunks": chunks})
    require(not any(c["context"] for c in variants["C"]), "C contém contexto.")
    write(out / "mapa-ids.json", mapping)
    write(out / "resultado.json", {
        "modelo": baseline["modelo"], "revisao": baseline["revisao"], "tokenizers": tokenizers.__version__,
        "limite": LIMIT, "sha256": {**hashes, ZIP_NAME: digest(args.zip.read_bytes()),
                                    "rag_md_pipeline.py_no_zip": digest(pipeline),
                                    "validar.py": digest((AUDIT / "validar.py").read_bytes()),
                                    "resultado_anterior": digest((AUDIT / "resultado.json").read_bytes()),
                                    "script": digest(Path(__file__).read_bytes()),
                                    "revisao_contextos": digest(manual_path.read_bytes()) if manual_path.exists() else None},
        "documentos_sha256": {name: digest(data) for name, data in documents.items()},
        "originais_subdivididos": sum(len(row["novos"]) > 1 for row in mapping.values()),
        "originais_com_texto_intacto": sum(len(row["novos"]) == 1 for row in mapping.values()),
        "cortes": dict(Counter(child["corte"] for row in mapping.values() for child in row["novos"])),
        "cabecalhos_repetidos": sum(bool(child["cabecalho_repetido"])
                                   for row in mapping.values() for child in row["novos"]),
        "variantes": summary, "pendencias": pending,
    })
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
