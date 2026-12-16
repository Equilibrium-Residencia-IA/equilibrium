"""Backup coordenado e consistente (B6.7, §7): pausa, reconcilia, tira o snapshot e registra o manifesto.

Passos: (1) liga a pausa de mutações; (2) reconcilia ações incertas; (3) PostgreSQL numa transação
REPEATABLE READ somente leitura (um instante único); (4) ChromaDB (Momentos com embeddings); (5) manifesto com
revisões dos diários, contagens, publicações pendentes e SHA-256 de cada arquivo; (6) marcador `COMPLETO` por último.
Sem o marcador, o backup não vale. A pausa é desligada ao final, mesmo em falha, mas só se foi este processo que a ligou.

ATENÇÃO: os arquivos contêm dados pessoais em texto claro. Quem guarda a cópia fora do servidor precisa cifrá-la
em repouso e em trânsito e restringir o acesso. O registro de exclusões NÃO entra aqui (ver `registro_exclusoes`).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql

from equilibrium.bordas.db import conectar
from equilibrium.operacao import manutencao

VERSAO_FORMATO = 1
# Dados derivados ou controlados por migração: não são copiados.
FORA_DO_BACKUP = frozenset({"schema_migrations", "indices_referencia", "controle_operacao"})
LOTE_CHROMA = 500


def ordem_das_tabelas(cur) -> list[str]:
    """Tabelas do esquema público em ordem de dependência (pais antes dos filhos)."""
    tabelas = [l[0] for l in cur.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        " ORDER BY table_name")]
    tabelas = [x for x in tabelas if x not in FORA_DO_BACKUP]
    pais: dict[str, set[str]] = {x: set() for x in tabelas}
    for filho, pai in cur.execute(
            "SELECT cl.relname, cp.relname FROM pg_constraint k JOIN pg_class cl ON cl.oid = k.conrelid"
            " JOIN pg_class cp ON cp.oid = k.confrelid JOIN pg_namespace n ON n.oid = cl.relnamespace"
            " WHERE k.contype = 'f' AND n.nspname = 'public'"):
        if filho in pais and pai in pais and filho != pai:
            pais[filho].add(pai)
    ordem: list[str] = []
    while pais:
        livres = sorted(x for x, p in pais.items() if not p)
        if not livres:
            raise RuntimeError("ciclo de chaves estrangeiras: não há ordem segura de carga")
        for x in livres:
            ordem.append(x)
            del pais[x]
        for p in pais.values():
            p.difference_update(livres)
    return ordem


def sha256_arquivo(arquivo: Path) -> str:
    h = hashlib.sha256()
    with open(arquivo, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _dump_postgres(cur, destino: Path) -> dict:
    destino.mkdir(parents=True, exist_ok=True)
    saida = {}
    for tabela in ordem_das_tabelas(cur):
        arquivo = destino / f"{tabela}.csv"
        with open(arquivo, "wb") as f, cur.copy(
                sql.SQL("COPY (SELECT * FROM {}) TO STDOUT (FORMAT csv, HEADER true)").format(sql.Identifier(tabela))) as copia:
            for dados in copia:
                f.write(bytes(dados))
        linhas = cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela))).fetchone()[0]
        saida[tabela] = {"linhas": linhas, "sha256": sha256_arquivo(arquivo)}
    return saida


def _metadados_do_snapshot(cur) -> dict:
    diarios = [{"diario_id": str(d), "usuario_id": str(u), "revisao": r}
               for d, u, r in cur.execute("SELECT id, usuario_id, revisao FROM diarios ORDER BY id")]
    por_usuario = {str(u): {"memorias": m, "conversas": c, "jobs": j, "acoes": a} for u, m, c, j, a in cur.execute(
        "SELECT u.id,"
        " (SELECT count(*) FROM memorias_perfil x WHERE x.usuario_id = u.id),"
        " (SELECT count(*) FROM conversas x WHERE x.usuario_id = u.id),"
        " (SELECT count(*) FROM jobs_relatorio x JOIN diarios d ON d.id = x.diario_id WHERE d.usuario_id = u.id),"
        " (SELECT count(*) FROM acoes_dominio x WHERE x.usuario_id = u.id) FROM usuarios u")}
    return {
        "diarios": diarios,
        "por_usuario": por_usuario,
        "outbox_pendente": cur.execute("SELECT count(*) FROM mensagens_outbox WHERE estado_publicacao = 'pendente'").fetchone()[0],
        "jobs": dict(cur.execute("SELECT estado, count(*) FROM jobs_relatorio GROUP BY estado").fetchall()),
        "acoes_incertas": cur.execute("SELECT count(*) FROM acoes_dominio WHERE estado IN ('pendente', 'incerto')").fetchone()[0],
        "migracoes": [l[0] for l in cur.execute("SELECT arquivo FROM schema_migrations ORDER BY arquivo")],
    }


def _dump_chroma(colecao, destino: Path) -> dict:
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / "momentos.jsonl"
    por_diario: dict[str, int] = {}
    total = 0
    with open(arquivo, "w", encoding="utf-8") as f:
        deslocamento = 0
        while True:
            lote = colecao.get(include=["documents", "metadatas", "embeddings"], limit=LOTE_CHROMA, offset=deslocamento)
            ids = lote["ids"]
            if not ids:
                break
            for i, id_ in enumerate(ids):
                meta = lote["metadatas"][i]
                f.write(json.dumps({"id": id_, "documento": lote["documents"][i], "metadados": meta,
                                    "embedding": [float(x) for x in lote["embeddings"][i]]}, ensure_ascii=False) + "\n")
                por_diario[meta["diario_id"]] = por_diario.get(meta["diario_id"], 0) + 1
                total += 1
            deslocamento += len(ids)
    return {"itens": total, "por_diario": por_diario, "sha256": sha256_arquivo(arquivo),
            "colecao": {k: v for k, v in (colecao.metadata or {}).items() if k.startswith(("embedding_", "hnsw"))}}


def executar(pasta_base: Path, *, colecao, reconciliador=None, motivo: str = "backup") -> Path:
    """Gera `<pasta_base>/<UTC>/` e devolve o caminho. Levanta se algo falhar (o backup parcial não recebe `COMPLETO`)."""
    pasta_base = Path(pasta_base)
    ja_pausado = manutencao.ativa(ttl=0)
    if not ja_pausado:
        manutencao.definir(True, motivo)
    pasta = pasta_base / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    try:
        if reconciliador is not None:
            reconciliador.executar()
        pasta.mkdir(parents=True)
        with conectar() as conexao:
            conexao.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            conexao.read_only = True
            with conexao.cursor() as cur:
                tabelas = _dump_postgres(cur, pasta / "postgres")
                meta = _metadados_do_snapshot(cur)
        chroma = {"momentos": _dump_chroma(colecao, pasta / "chroma")}
        manifesto = {"formato": VERSAO_FORMATO, "criado_em": datetime.now(timezone.utc).isoformat(), "motivo": motivo,
                     "tabelas": tabelas, "chroma": chroma, **meta}
        (pasta / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8")
        (pasta / "COMPLETO").write_text("ok\n", encoding="utf-8")  # por último: sem ele o backup não vale
        return pasta
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        raise
    finally:
        if not ja_pausado:
            manutencao.definir(False, "")
