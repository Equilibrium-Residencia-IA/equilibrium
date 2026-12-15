"""Migração e operação do índice de referências no pgvector.

Uso (a partir da raiz ou com PYTHONPATH=backend/src):
    python backend/scripts/migrar_referencias_pgvector.py copiar --colecao NOME
    python backend/scripts/migrar_referencias_pgvector.py ativar ID
    python backend/scripts/migrar_referencias_pgvector.py reverter
    python backend/scripts/migrar_referencias_pgvector.py status
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys

from equilibrium.rag.corpus import carregar_manifesto, ler_corpus
from equilibrium.rag.indexador import TOP_K_VALIDACAO, Indexador
from equilibrium.rag.repositorio import cliente_padrao, obter_colecao
from equilibrium.rag.repositorio_pgvector import RepositorioPgvector

LOTE_COPIA = 128


def _float4(vetor: list[float]) -> list[float]:
    return [struct.unpack("f", struct.pack("f", float(v)))[0] for v in vetor]


def _fingerprint(versao_corpus: str, trechos: list[tuple[str, str, dict, list[float]]]) -> str:
    h = hashlib.sha256()
    h.update(json.dumps({"versao_corpus": versao_corpus}, sort_keys=True).encode("utf-8"))
    for id_, texto, meta, emb in sorted(trechos, key=lambda x: x[0]):
        payload = json.dumps(
            {"id": id_, "texto": texto, "meta": meta, "vetor": _float4(emb)},
            sort_keys=True,
            ensure_ascii=False,
        )
        h.update(payload.encode("utf-8"))
    return h.hexdigest()[:16]


def _validar_pg(repo: RepositorioPgvector, id_versao: str, esperado: int, embed) -> list[str]:
    problemas: list[str] = []
    qtd = repo.quantidade(id_versao)
    if qtd != esperado:
        problemas.append(f"quantidade no PG ({qtd}) difere do esperado ({esperado})")
    # Valida consultas de teste do manifesto no PG usando o mesmo embedding
    fontes = carregar_manifesto()
    vistos: set[str] = set()
    for _arquivo, fonte in fontes.items():
        pergunta = fonte.get("pergunta_teste")
        if not pergunta:
            continue
        vetor = embed([pergunta])[0]
        achados = repo.buscar(id_versao, vetor, TOP_K_VALIDACAO)
        if fonte["id"] not in {meta["fonte_id"] for _, _, meta, _ in achados}:
            problemas.append(f"{fonte['id']}: pergunta de teste não recupera a própria fonte no PG")
        vistos.update(id_ for id_, _, _, _ in achados)
    if esperado > 0 and not vistos:
        problemas.append("nenhum trecho retornado pelas consultas de teste no PG")
    return problemas


def _cmd_copiar(colecao_nome: str) -> int:
    from equilibrium.integracoes.armazenamento import embed

    versao_corpus, trechos_corpus = ler_corpus()
    cliente = cliente_padrao()
    problemas = Indexador(cliente, embed).validar(colecao_nome, trechos_corpus)
    if problemas:
        print(f"Coleção {colecao_nome} inválida para o corpus vigente:")
        for p in problemas:
            print(f"- {p}")
        return 1

    colecao = obter_colecao(cliente, colecao_nome)
    total = colecao.count()
    if total == 0:
        print(f"Coleção {colecao_nome} está vazia.")
        return 1

    esperados = {t.id: t for t in trechos_corpus}
    trechos: list[tuple[str, str, dict, list[float]]] = []
    vistos_ids: set[str] = set()
    for offset in range(0, total, LOTE_COPIA):
        lote = colecao.get(
            limit=LOTE_COPIA,
            offset=offset,
            include=["documents", "metadatas", "embeddings"],
        )
        for id_, doc, meta, emb in zip(
            lote["ids"], lote["documents"], lote["metadatas"], lote["embeddings"]
        ):
            if id_ in vistos_ids:
                print(f"ID duplicado na coleção Chroma: {id_}")
                return 1
            vistos_ids.add(id_)
            t = esperados.get(id_)
            if t is None:
                print(f"ID inesperado na coleção Chroma (ausente do corpus): {id_}")
                return 1
            meta_esperado = {
                "fonte_id": t.fonte_id,
                "titulo": t.titulo,
                "secao": t.secao,
                "limitacao": t.limitacao,
                "arquivo": t.arquivo,
                "versao": versao_corpus,
            }
            meta_dict = dict(meta)
            if doc != t.texto or meta_dict != meta_esperado:
                print(f"Divergência de texto ou metadados no trecho {id_}")
                return 1
            trechos.append((id_, doc, meta_dict, [float(v) for v in emb]))

    if len(trechos) != total or len(vistos_ids) != len(esperados):
        print(f"Contagem divergente ao ler Chroma: esperado {len(esperados)}, lido {len(trechos)}")
        return 1

    id_versao = _fingerprint(versao_corpus, trechos)
    modelo = "origem_chroma:revisao_desconhecida"
    configuracao = {
        "origem": "chroma",
        "colecao": colecao_nome,
        "revisao": "desconhecida",
    }

    repo = RepositorioPgvector()
    repo.gravar_versao(id_versao, versao_corpus, modelo, configuracao, trechos)
    print(f"Versão gravada no PG: {id_versao} ({len(trechos)} trechos, corpus {versao_corpus})")

    problemas_pg = _validar_pg(repo, id_versao, len(trechos), embed)
    if problemas_pg:
        print("Validação no PG falhou (não validada nem ativada):")
        for p in problemas_pg:
            print(f"- {p}")
        return 1

    repo.marcar_validada(id_versao)
    print(f"Validação no PG OK (marcada como validada). Para ativar manualmente: ativar {id_versao}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migração de referências para pgvector")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_copiar = sub.add_parser("copiar", help="Copia coleção Chroma validada para o PG")
    p_copiar.add_argument("--colecao", required=True, help="Nome da coleção Chroma")

    p_ativar = sub.add_parser("ativar", help="Ativa uma versão no PG")
    p_ativar.add_argument("id_versao", help="ID da versão a ativar")

    sub.add_parser("reverter", help="Reverte para a versão anterior no PG")
    sub.add_parser("status", help="Mostra a versão ativa no PG")

    args = parser.parse_args(argv)
    if args.comando == "copiar":
        return _cmd_copiar(args.colecao)

    repo = RepositorioPgvector()
    if args.comando == "ativar":
        repo.ativar(args.id_versao)
        print(f"Versão ativa no PG: {repo.ativa()}")
        return 0
    if args.comando == "reverter":
        print(f"Versão ativa no PG: {repo.reverter()}")
        return 0
    if args.comando == "status":
        print(json.dumps({"ativa": repo.ativa()}, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
