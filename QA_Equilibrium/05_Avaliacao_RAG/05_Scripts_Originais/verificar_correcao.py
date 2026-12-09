"""Verifica os arquivos finais do RAG-002 a partir do disco."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from zipfile import ZipFile

from tokenizers import Tokenizer

from corrigir import AUDIT, HERE, LIMIT, REVIEW, VARIANTS, ZIP_NAME, digest, read, require, table_spans, write


def table_rows(text):
    for _, head_end, ends in table_spans(text):
        for start, end in zip((head_end, *ends), ends):
            yield re.sub(r"\s+", "", text[start:end])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=Path.home() / "Downloads" / ZIP_NAME)
    parser.add_argument("--curada", type=Path, default=REVIEW / "chunks_hf.json")
    parser.add_argument("--saida", type=Path, default=HERE)
    args = parser.parse_args()
    out = args.saida
    old = {c["id"]: c for c in read(args.curada)["chunks"]}
    review = {c["id"]: c for c in read(REVIEW / "log-contextos.json")["alteracoes"]}
    mapping = read(out / "mapa-ids.json")
    result = read(out / "resultado.json")
    token_path = AUDIT / "tokenizer.json"
    require(digest(token_path.read_bytes()) == read(AUDIT / "resultado.json")["sha256"]["tokenizer"],
            "Arquivo de tokenizer divergente.")
    unbounded = Tokenizer.from_file(str(token_path))
    unbounded.no_truncation()
    unbounded.no_padding()
    bounded = Tokenizer.from_str(unbounded.to_str())
    bounded.enable_truncation(max_length=LIMIT)

    corpora = {key: read(out / f"corpus-{key}.json")["chunks"] for key in VARIANTS}
    reference = [{k: v for k, v in c.items() if k not in {"context", "index_text", "embedding_tokens"}}
                 for c in corpora["C"]]
    require(list(mapping) == list(old), "Mapa não cobre os originais em ordem.")
    ids = [child["id"] for row in mapping.values() for child in row["novos"]]
    require(len(ids) == len(set(ids)) and ids == [c["id"] for c in reference], "IDs finais divergentes.")

    variants = {}
    for key, chunks in corpora.items():
        require(reference == [
            {k: v for k, v in c.items() if k not in {"context", "index_text", "embedding_tokens"}}
            for c in chunks
        ], f"Campos comuns divergentes em {key}.")
        counts = []
        for chunk in chunks:
            context = f"\n{chunk['context']}" if chunk["context"] else ""
            require(chunk["index_text"] == chunk["breadcrumb"] + context + "\n\n" + chunk["text"],
                    f"Serialização divergente em {key}/{chunk['id']}.")
            entry = ("passage: " + chunk["index_text"]).strip()
            full = unbounded.encode(entry, add_special_tokens=True)
            limited = bounded.encode(entry, add_special_tokens=True)
            count = len(full.ids)
            require(full.ids == limited.ids and sum(full.special_tokens_mask) == 2
                    and count <= LIMIT and count == chunk["embedding_tokens"],
                    f"Excedente ou contagem divergente em {key}/{chunk['id']}.")
            counts.append(count)
        variants[key] = {"entradas": len(counts), "maximo": max(counts),
                         "ids_alterados_pelo_limite": 0, "contextos": sum(bool(c["context"]) for c in chunks)}
    require(variants["C"]["contextos"] == 0, "Controle com contexto.")

    by_id = {key: {c["id"]: c for c in chunks} for key, chunks in corpora.items()}
    positions = Counter()
    inherited_a = []
    for original_id, row in mapping.items():
        source = old[original_id]
        source_text = source["text"]
        original_a = review[original_id]["antes"] if original_id in review else source["context"]
        cursor = 0
        for child in row["novos"]:
            start, end = child["inicio"], child["fim_exclusivo"]
            require(start == cursor and start < end <= len(source_text), f"Fatia inválida em {original_id}.")
            cursor = end
            prefix = child["cabecalho_repetido"]
            if prefix:
                require(any(prefix == source_text[begin:head] and start in ends[:-1]
                            for begin, head, ends in table_spans(source_text)),
                        f"Cabeçalho repetido não rastreável em {original_id}.")
            text = (prefix + source_text[start:end]).strip()
            chunk = by_id["C"][child["id"]]
            require(chunk["text"] == text and chunk["doc_path"] == source["doc_path"]
                    and chunk["parent_id"] == source["parent_id"] and chunk["parent_text"] == source["parent_text"],
                    f"Texto ou proveniência divergente em {child['id']}.")
            require(chunk["position"] == positions[chunk["doc_path"]], f"Ordem divergente em {child['id']}.")
            positions[chunk["doc_path"]] += 1
            for key, expected in (("A", original_a), ("B", source["context"])):
                found = by_id[key][child["id"]]["context"]
                require(found in ("", expected), f"Contexto novo ou alterado em {key}/{child['id']}.")
                if found and key == "A" and original_id in review:
                    require(len(row["novos"]) == 1 and text == source_text, f"Contexto reprovado reaplicado em {original_id}.")
                    inherited_a.append(original_id)
        require(cursor == len(source_text), f"Perda textual em {original_id}.")

    document_checks = {}
    with ZipFile(args.zip) as archive:
        for name in result["documentos_sha256"]:
            data = (out / "docs" / name).read_bytes()
            archive_name = next(n for n in archive.namelist() if n.endswith("/RAG/docs/" + name))
            require(data == archive.read(archive_name) and digest(data) == result["documentos_sha256"][name],
                    f"Markdown divergente em {name}.")
            before = Counter(row for c in old.values() if c["doc_path"] == name for row in table_rows(c["text"]))
            after = Counter(row for c in reference if c["doc_path"] == name for row in table_rows(c["text"]))
            require(not before - after, f"Linha tabular do corpus perdida em {name}.")
            # Espelha a limpeza de quebras HTML da branch para comparar linhas de dados.
            body = data.decode("utf-8", errors="replace")
            body = re.sub(r"<br\s*/?>", " ", body, flags=re.I)
            body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
            source_rows = set(table_rows(body))
            document_checks[name] = {
                "sha256": digest(data),
                "linhas_tabulares_do_corpus_preservadas": sum(before.values()),
                "linhas_distintas_do_markdown": len(source_rows),
                "linhas_sem_correspondencia_literal_no_corpus_de_entrada": sorted(source_rows - before.keys()),
                "entradas_finais": positions[name],
            }
    report = {"variantes": variants, "originais_reconstituidos": len(old),
              "curadoria": {"remocoes": sum(not c["depois"] for c in review.values()),
                           "cortes": sum(bool(c["depois"]) for c in review.values()),
                           "contextos_originais_sinalizados_retidos_em_A_intacto": inherited_a},
              "documentos": document_checks}
    write(out / "verificacao.json", report)
    print(json.dumps({"variantes": variants, "originais_reconstituidos": len(old),
                      "fontes": len(document_checks), "A_com_alerta_previo": len(inherited_a)}, indent=2))


if __name__ == "__main__":
    main()
