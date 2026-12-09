"""Audita as entradas do RAG-002 somente com o tokenizer."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

import tokenizers
from tokenizers import Tokenizer


REVISAO = "d128750597153bb5987e10b1c3493a34e5a4502a"
TOKENIZER_SHA256 = "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626"
PREFIXO = "passage: "
PASTA = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ler(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def medir(tokenizer, partes):
    # O encoder remove espaços nas extremidades antes de tokenizar.
    entrada = "".join(partes).strip()
    encoding = tokenizer.encode(entrada, add_special_tokens=True)
    campos = ("prefixo", "breadcrumb", "contexto", "texto")
    contagens = dict.fromkeys((*campos, "especiais"), 0)
    limites = []
    fim = 0
    for nome, parte in zip(campos, partes, strict=True):
        fim += len(parte)
        limites.append((nome, fim))
    for especial, (_, fim) in zip(encoding.special_tokens_mask, encoding.offsets, strict=True):
        if especial:
            contagens["especiais"] += 1
            continue
        # Uma peça pertence ao campo que contém seu último caractere.
        campo = next(nome for nome, limite in limites if fim <= limite)
        contagens[campo] += 1
    return encoding, contagens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--curada", type=Path, default=PASTA.parent / "revisao-ticket-241/chunks_hf.json")
    parser.add_argument("--log", type=Path, default=PASTA.parent / "revisao-ticket-241/log-contextos.json")
    parser.add_argument("--saida", type=Path, default=PASTA / "resultado.json")
    args = parser.parse_args()

    curada, log = ler(args.curada), ler(args.log)
    chunks = curada["chunks"]
    ids = {c["id"] for c in chunks}
    mudancas = {a["id"]: a for a in log["alteracoes"]}
    if len(chunks) != 217 or len(ids) != 217 or len(mudancas) != 114 or not mudancas.keys() <= ids:
        raise ValueError("Corpus ou log incompatível com o RAG-002.")
    for c in chunks:
        contexto = c["context"]
        if c["id"] in mudancas and mudancas[c["id"]]["depois"] != contexto:
            raise ValueError(f"Contexto curado diverge do log em {c['id']}.")
        trecho = f"\n{contexto}" if contexto else ""
        if c["index_text"] != f"{c['breadcrumb']}{trecho}\n\n{c['text']}":
            raise ValueError(f"index_text inconsistente em {c['id']}.")

    arquivo_tokenizer = PASTA / "tokenizer.json"
    if sha256(arquivo_tokenizer) != TOKENIZER_SHA256:
        raise ValueError("O arquivo do tokenizer diverge da revisão auditada.")
    limite = ler(PASTA / "sentence_bert_config.json")["max_seq_length"]
    limite_tokenizer = ler(PASTA / "tokenizer_config.json")["model_max_length"]
    if limite != limite_tokenizer or curada["config"].get("model_max_tokens") not in (None, limite):
        raise ValueError("A janela do E5 diverge da configuração auditada.")
    tokenizer = Tokenizer.from_file(str(arquivo_tokenizer))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    limitado = Tokenizer.from_str(tokenizer.to_str())
    limitado.enable_truncation(max_length=limite, direction="right")
    resultado = {
        "modelo": "intfloat/multilingual-e5-base",
        "revisao": REVISAO,
        "tokenizers": tokenizers.__version__,
        "limite": limite,
        "sha256": {"curada": sha256(args.curada), "log": sha256(args.log), "tokenizer": TOKENIZER_SHA256},
        "variantes": {},
    }

    for variante, esperado in (("original", 180), ("curada", 76), ("controle", 0)):
        linhas = []
        contextos = 0
        for c in chunks:
            contexto = c["context"]
            if variante == "original" and c["id"] in mudancas:
                contexto = mudancas[c["id"]]["antes"]
            elif variante == "controle":
                contexto = ""
            contextos += bool(contexto)
            partes = (PREFIXO, c["breadcrumb"], f"\n{contexto}" if contexto else "", f"\n\n{c['text']}")
            completo, contagens = medir(tokenizer, partes)
            truncado = limitado.encode("".join(partes).strip(), add_special_tokens=True)
            total = len(completo.ids)
            especiais = contagens["especiais"]
            if especiais != 2 or sum(contagens.values()) != total:
                raise RuntimeError(f"Contagem inconsistente em {c['id']}.")
            esperado_ids = completo.ids if total <= limite else completo.ids[:limite - 1] + completo.ids[-1:]
            if truncado.ids != esperado_ids:
                raise RuntimeError(f"Truncamento inesperado em {c['id']}.")
            linhas.append({
                "id": c["id"], **contagens, "total": total, "apos_limite": len(truncado.ids),
                "removidos": total - len(truncado.ids),
            })
        if contextos != esperado:
            raise ValueError(f"{variante}: esperados {esperado} contextos, encontrados {contextos}.")
        excedentes = [linha for linha in linhas if linha["removidos"]]
        maximo = max(linha["total"] for linha in linhas)
        resumo = {
            "entradas": len(linhas), "contextos": contextos,
            "media": round(mean(linha["total"] for linha in linhas), 4), "maximo": maximo,
            "ids_no_maximo": [linha["id"] for linha in linhas if linha["total"] == maximo],
            "truncamentos": len(excedentes), "excedentes": excedentes,
        }
        resultado["variantes"][variante] = {**resumo, "por_entrada": linhas}
        print(f"{variante}: {len(excedentes)}/{len(linhas)} truncados, máximo de {maximo} tokens")

    with args.saida.open("x", encoding="utf-8") as arquivo:
        json.dump(resultado, arquivo, ensure_ascii=False, indent=2)
        arquivo.write("\n")


if __name__ == "__main__":
    main()
