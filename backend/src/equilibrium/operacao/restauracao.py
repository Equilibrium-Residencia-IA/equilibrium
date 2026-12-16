"""Restauração coordenada em banco isolado (B6.7, §7): confere, carrega, reaplica exclusões, verifica e MANTÉM FECHADO.

Passos: (1) confere `COMPLETO`, o manifesto e o SHA-256 de cada arquivo; recusa antes de tocar no destino;
(2) aplica as migrações no destino e exige que esteja vazio; (3) liga a pausa de mutações; (4) carrega o PostgreSQL
na ordem das chaves estrangeiras e o ChromaDB; (5) reaplica as exclusões de conta do registro externo (posteriores ao
backup); (6) verifica vínculos conta-diário, órfãos, contagens por conta, revisões e migrações. O tráfego só reabre
com `reabrir()`, e só se a verificação passou. Índice de referências (derivado) não é copiado: reconstrua-o.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from equilibrium.operacao import backup, manutencao, registro_exclusoes

RAIZ = Path(__file__).resolve().parents[4]


class BackupInvalido(Exception):
    """Backup incompleto, adulterado ou de formato desconhecido."""


class DestinoNaoVazio(Exception):
    """O destino já tem dados: restaurar por cima poderia misturar contas."""


class ReaberturaRecusada(Exception):
    """A verificação não passou (ou não houve restauração): o tráfego continua fechado."""


def conferir(pasta: Path) -> dict:
    pasta = Path(pasta)
    if not (pasta / "COMPLETO").exists():
        raise BackupInvalido("backup sem marcador COMPLETO (incompleto ou interrompido)")
    try:
        manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise BackupInvalido("manifesto ausente ou ilegível") from erro
    if manifesto.get("formato") != backup.VERSAO_FORMATO:
        raise BackupInvalido("formato de backup desconhecido")
    for tabela, info in manifesto["tabelas"].items():
        arquivo = pasta / "postgres" / f"{tabela}.csv"
        if not arquivo.exists() or backup.sha256_arquivo(arquivo) != info["sha256"]:
            raise BackupInvalido(f"arquivo adulterado ou ausente: {tabela}")
    chroma = manifesto["chroma"]["momentos"]
    arquivo = pasta / "chroma" / "momentos.jsonl"
    if not arquivo.exists() or backup.sha256_arquivo(arquivo) != chroma["sha256"]:
        raise BackupInvalido("arquivo adulterado ou ausente: chroma/momentos")
    return manifesto


def _migrar(url: str) -> None:
    subprocess.run([sys.executable, "-X", "utf8", str(RAIZ / "backend" / "scripts" / "migrar.py")], check=True,
                   capture_output=True, env={**os.environ, "DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"})


def _carregar_postgres(cur, pasta: Path, manifesto: dict) -> None:
    tabelas = list(manifesto["tabelas"])
    todas = backup.ordem_das_tabelas(cur)
    cur.execute(sql.SQL("TRUNCATE {} CASCADE").format(sql.SQL(", ").join(sql.Identifier(x) for x in todas)))  # tira o que a migração semeou
    for tabela in todas:
        if tabela not in tabelas:
            raise BackupInvalido(f"tabela {tabela} existe no destino mas não no backup")
        arquivo = pasta / "postgres" / f"{tabela}.csv"
        with open(arquivo, "r", encoding="utf-8", newline="") as f:
            colunas = next(csv.reader([f.readline()]))
        with open(arquivo, "rb") as f, cur.copy(sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv, HEADER true)").format(
                sql.Identifier(tabela), sql.SQL(", ").join(sql.Identifier(c) for c in colunas))) as copia:
            while bloco := f.read(1 << 16):
                copia.write(bloco)
        tem_id = cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'"
                             " AND table_name = %s AND column_name = 'id'", (tabela,)).fetchone()
        sequencia = cur.execute("SELECT pg_get_serial_sequence(%s, 'id')", (tabela,)).fetchone()[0] if tem_id else None
        if sequencia:
            cur.execute(sql.SQL("SELECT setval(%s, GREATEST((SELECT coalesce(max(id), 0) FROM {}), 1))").format(sql.Identifier(tabela)),
                        (sequencia,))


def _carregar_chroma(colecao, pasta: Path) -> None:
    lote: dict[str, list] = {"ids": [], "documents": [], "metadatas": [], "embeddings": []}
    def descarregar():
        if lote["ids"]:
            colecao.add(**lote)
            for v in lote.values():
                v.clear()
    with open(pasta / "chroma" / "momentos.jsonl", encoding="utf-8") as f:
        for linha in f:
            item = json.loads(linha)
            lote["ids"].append(item["id"])
            lote["documents"].append(item["documento"])
            lote["metadatas"].append(item["metadados"])
            lote["embeddings"].append(item["embedding"])
            if len(lote["ids"]) >= backup.LOTE_CHROMA:
                descarregar()
    descarregar()


def _reaplicar_exclusoes(url: str, colecao, arquivo_registro: Path | None) -> int:
    """Reaplica as exclusões de conta do registro externo. Devolve quantas contas precisaram ser apagadas de novo."""
    from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
    from equilibrium.bordas.postgres.conta import ContaRepoPostgres

    entradas = registro_exclusoes.ler(arquivo_registro)
    with psycopg.connect(url) as c:
        for e in entradas:
            c.execute("INSERT INTO exclusoes_conta (usuario_id, diario_id, identidade_hash) VALUES (%s, %s, %s)"
                      " ON CONFLICT (usuario_id) DO NOTHING", (e["usuario_id"], e["diario_id"], e["identidade_hash"]))
    repo = ContaRepoPostgres(MomentoRepoChroma(colecao, lambda textos: [[0.0] * 384 for _ in textos]),
                             conectar_fn=lambda: psycopg.connect(url), registro=arquivo_registro)
    return repo.reaplicar_exclusoes()


def _verificar(url: str, colecao, manifesto: dict, entradas: list[dict]) -> dict:
    excluidos = {e["usuario_id"] for e in entradas}
    diarios_excluidos = {e["diario_id"] for e in entradas}
    v: dict[str, dict] = {}
    with psycopg.connect(url) as c:
        sem_diario = c.execute("SELECT count(*) FROM usuarios u WHERE NOT EXISTS (SELECT 1 FROM diarios d WHERE d.usuario_id = u.id)").fetchone()[0]
        sem_usuario = c.execute("SELECT count(*) FROM diarios d WHERE NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.id = d.usuario_id)").fetchone()[0]
        v["vinculo_conta_diario"] = {"ok": sem_diario == 0 and sem_usuario == 0, "usuarios_sem_diario": sem_diario, "diarios_sem_usuario": sem_usuario}
        diarios = {str(d): r for d, r in c.execute("SELECT id, revisao FROM diarios")}
        esperados = {d["diario_id"]: d["revisao"] for d in manifesto["diarios"] if d["usuario_id"] not in excluidos}
        v["revisoes"] = {"ok": diarios == esperados}
        atuais = {str(u): {"memorias": m, "conversas": cv, "jobs": j, "acoes": a} for u, m, cv, j, a in c.execute(
            "SELECT u.id, (SELECT count(*) FROM memorias_perfil x WHERE x.usuario_id = u.id),"
            " (SELECT count(*) FROM conversas x WHERE x.usuario_id = u.id),"
            " (SELECT count(*) FROM jobs_relatorio x JOIN diarios d ON d.id = x.diario_id WHERE d.usuario_id = u.id),"
            " (SELECT count(*) FROM acoes_dominio x WHERE x.usuario_id = u.id) FROM usuarios u")}
        esperado_por_conta = {u: n for u, n in manifesto["por_usuario"].items() if u not in excluidos}
        v["contagens_por_conta"] = {"ok": atuais == esperado_por_conta}
        v["migracoes"] = {"ok": [l[0] for l in c.execute("SELECT arquivo FROM schema_migrations ORDER BY arquivo")] == manifesto["migracoes"]}
        ainda_la = c.execute("SELECT count(*) FROM usuarios WHERE id = ANY(%s::uuid[])", (list(excluidos),)).fetchone()[0] if excluidos else 0
    por_diario: dict[str, int] = {}
    deslocamento = 0
    while True:
        lote = colecao.get(include=["metadatas"], limit=backup.LOTE_CHROMA, offset=deslocamento)
        if not lote["ids"]:
            break
        for meta in lote["metadatas"]:
            por_diario[meta["diario_id"]] = por_diario.get(meta["diario_id"], 0) + 1
        deslocamento += len(lote["ids"])
    orfaos = sorted(d for d in por_diario if d not in diarios)
    v["sem_orfaos_chroma"] = {"ok": not orfaos, "diarios_orfaos": len(orfaos)}
    esperado_chroma = {d: n for d, n in manifesto["chroma"]["momentos"]["por_diario"].items() if d not in diarios_excluidos}
    v["chroma_por_diario"] = {"ok": por_diario == esperado_chroma}
    v["exclusoes_reaplicadas"] = {"ok": ainda_la == 0 and not (set(por_diario) & diarios_excluidos), "contas_ainda_presentes": ainda_la}
    return v


def restaurar(pasta: Path, url_destino: str, colecao_destino, *, registro: Path | None = None) -> dict:
    """Restaura `pasta` em `url_destino` e `colecao_destino` (ambos vazios) e devolve o relatório. O tráfego fica fechado."""
    pasta = Path(pasta)
    manifesto = conferir(pasta)  # nada do destino é tocado antes disto passar
    _migrar(url_destino)
    with psycopg.connect(url_destino) as c:
        if c.execute("SELECT count(*) FROM usuarios").fetchone()[0]:
            raise DestinoNaoVazio("o banco de destino já tem contas")
    if colecao_destino.count():
        raise DestinoNaoVazio("a coleção de destino já tem Momentos")
    manutencao.definir(True, "restauracao", url_destino)
    manutencao.definir_restauracao("em_andamento", url_destino)
    with psycopg.connect(url_destino) as c:
        _carregar_postgres(c.cursor(), pasta, manifesto)
    _carregar_chroma(colecao_destino, pasta)
    entradas = registro_exclusoes.ler(registro)
    reaplicadas = _reaplicar_exclusoes(url_destino, colecao_destino, registro)
    verificacoes = _verificar(url_destino, colecao_destino, manifesto, entradas)
    ok = all(x["ok"] for x in verificacoes.values())
    manutencao.definir_restauracao("verificada" if ok else "reprovada", url_destino)
    return {"ok": ok, "verificacoes": verificacoes, "exclusoes_reaplicadas": reaplicadas, "backup_de": manifesto["criado_em"],
            "avisos": ["Reconstrua o índice de referências (python -m equilibrium.integracoes.referencias construir)."]}


def reabrir(url_destino: str) -> None:
    """Desliga a pausa. Recusa se a restauração não foi verificada com sucesso."""
    with psycopg.connect(url_destino) as c:
        estado = c.execute("SELECT valor FROM controle_operacao WHERE chave = 'restauracao'").fetchone()
    if estado is None or estado[0] != "verificada":
        raise ReaberturaRecusada("a restauração não foi verificada com sucesso; o tráfego continua fechado")
    manutencao.definir(False, "", url_destino)
