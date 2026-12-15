"""Testes de integração da migração de Momentos entre ChromaDB e PostgreSQL."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from datetime import date
from uuid import uuid4

import chromadb

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.momentos.migracao import exportar, importar

DIMENSOES_EMBED = 384


def _embed_384(textos: list[str]) -> list[list[float]]:
    """Vetor determinístico de 384 floats derivado do hash do texto."""
    vetores: list[list[float]] = []
    for texto in textos:
        digest = hashlib.sha256(texto.encode("utf-8")).digest()
        base = [byte / 255.0 for byte in digest]
        vetor = (base * (DIMENSOES_EMBED // len(base) + 1))[:DIMENSOES_EMBED]
        vetores.append(vetor)
    return vetores


@unittest.skipUnless(
    os.getenv("TESTAR_PGVECTOR") == "1",
    "TESTAR_PGVECTOR=1 requerido para testes PostgreSQL",
)
class TestMigracaoMomentos(unittest.TestCase):
    """Cobre `importar` (Chroma -> PG) e `exportar` (PG -> Chroma) com dois diários."""

    def setUp(self):
        self._cm = conectar()
        self._conn = self._cm.__enter__()
        self.addCleanup(self._fechar_conexao_principal)

        self._pasta_chroma = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._pasta_chroma.cleanup)
        self._cliente_chroma = chromadb.PersistentClient(path=self._pasta_chroma.name)

        self.colecao_origem = self._cliente_chroma.get_or_create_collection(
            f"momentos_origem_{uuid4().hex[:8]}",
            metadata={"hnsw:space": "cosine"},
        )
        self.repo_chroma = MomentoRepoChroma(colecao=self.colecao_origem, embed=_embed_384)
        self.repo_pg = MomentoRepoPostgres(conexao=self._conn, embed=_embed_384)

        self.diario_a = self._criar_usuario_e_diario()
        self.diario_b = self._criar_usuario_e_diario()

    def _fechar_conexao_principal(self):
        self._cm.__exit__(None, None, None)

    def _criar_usuario_e_diario(self) -> str:
        usuario_id = str(uuid4())
        diario_id = str(uuid4())
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios (id, emissor_identidade, id_externo)
                VALUES (%s, %s, %s)
                """,
                (usuario_id, "teste_migracao", f"mig-{uuid4().hex}"),
            )
            cur.execute(
                """
                INSERT INTO diarios (id, usuario_id)
                VALUES (%s, %s)
                """,
                (diario_id, usuario_id),
            )
        self._conn.commit()
        self.addCleanup(self._limpar_usuario, usuario_id)
        return diario_id

    def _limpar_usuario(self, usuario_id: str):
        self._conn.rollback()
        with conectar() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))
            conn.commit()

    def _nova_colecao_vazia(self, prefixo: str = "momentos_destino"):
        return self._cliente_chroma.get_or_create_collection(
            f"{prefixo}_{uuid4().hex[:8]}",
            metadata={"hnsw:space": "cosine", "equilibrium:rollback_momentos": True},
        )

    def _momento(self, diario_id: str, **campos) -> t.Momento:
        dados = {
            "id": f"mom_{uuid4().hex[:12]}",
            "diario_id": diario_id,
            "revisao": 1,
            "resumo": "Conversa importante no trabalho",
            "trecho_original": "conversei sobre o projeto",
            "categoria": "trabalho_estudos",
            "envolve_conflito": False,
            "data_do_acontecimento": date(2026, 2, 10),
            "data_do_registro": date(2026, 2, 10),
            "dia_ordinal": date(2026, 2, 10).toordinal(),
            "estado_classificacao": "classificada",
            "emocoes": [
                {"rotulo": "joy", "grupo": "joy", "score": 0.85, "origem": "classificada"}
            ],
        }
        dados.update(campos)
        acontecimento = dados["data_do_acontecimento"]
        if acontecimento is not None and "dia_ordinal" not in campos:
            dados["dia_ordinal"] = acontecimento.toordinal()
        return t.Momento(**dados)

    def test_importar_dois_diarios_idempotente_e_projecao_equivalente(self):
        m_a1 = self._momento(self.diario_a, resumo="Caminhada matinal", categoria="saude_habitos")
        m_a2 = self._momento(
            self.diario_a,
            resumo="Reunião de alinhamento",
            data_do_acontecimento=date(2026, 2, 15),
            data_do_registro=date(2026, 2, 15),
        )
        m_b1 = self._momento(self.diario_b, resumo="Jantar em família", categoria="relacoes")
        for m in (m_a1, m_a2, m_b1):
            self.repo_chroma.criar(m)

        importar(self.colecao_origem, self.diario_a)
        # Reimportação idempotente não duplica nem falha
        importar(self.colecao_origem, self.diario_a)
        importar(self.colecao_origem, self.diario_b)

        self.assertEqual(self.repo_pg.obter(self.diario_a, m_a1.id), m_a1)
        self.assertEqual(self.repo_pg.obter(self.diario_a, m_a2.id), m_a2)
        self.assertIsNone(self.repo_pg.obter(self.diario_a, m_b1.id))
        self.assertEqual(self.repo_pg.obter(self.diario_b, m_b1.id), m_b1)

        proj_chroma = self.repo_chroma.projecao_worker(
            self.diario_a, inicio=date(2026, 2, 1), fim=date(2026, 2, 28), cursor=None
        )
        proj_pg = self.repo_pg.projecao_worker(
            self.diario_a, inicio=date(2026, 2, 1), fim=date(2026, 2, 28), cursor=None
        )
        self.assertEqual(
            sorted(proj_chroma.itens, key=lambda x: x["id"]),
            sorted(proj_pg.itens, key=lambda x: x["id"]),
        )

        # Vetores preservados no Postgres permitem busca semântica
        busca_pg = self.repo_pg.buscar_semantico(
            self.diario_a,
            consulta="Caminhada matinal",
            inicio=None,
            fim=None,
            categoria=None,
        )
        self.assertEqual(busca_pg[0].id, m_a1.id)

    def test_corte_edicao_criacao_exclusao_e_exportar_para_colecao_nova(self):
        m_editar = self._momento(self.diario_a, resumo="Resumo inicial")
        m_excluir = self._momento(self.diario_a, resumo="Momento a remover")
        m_outro = self._momento(self.diario_b, resumo="Pertence ao diário B")
        for m in (m_editar, m_excluir, m_outro):
            self.repo_chroma.criar(m)

        importar(self.colecao_origem, self.diario_a)
        importar(self.colecao_origem, self.diario_b)

        # Operações no Postgres após o corte
        editado = self.repo_pg.editar(
            self.diario_a,
            m_editar.id,
            revisao=1,
            campos={"resumo": "Resumo atualizado pós-corte", "categoria": "relacoes"},
        )
        self.repo_pg.excluir(self.diario_a, m_excluir.id, revisao=1)
        m_novo = self._momento(
            self.diario_a,
            resumo="Criado diretamente no Postgres",
            data_do_acontecimento=date(2026, 2, 20),
            data_do_registro=date(2026, 2, 20),
        )
        self.repo_pg.criar(m_novo)
        self._conn.commit()

        colecao_nova = self._nova_colecao_vazia()
        exportar(colecao_nova, self.diario_a)
        repo_destino = MomentoRepoChroma(colecao=colecao_nova, embed=_embed_384)

        self.assertEqual(repo_destino.obter(self.diario_a, m_editar.id), editado)
        self.assertEqual(repo_destino.obter(self.diario_a, m_novo.id), m_novo)
        self.assertIsNone(repo_destino.obter(self.diario_a, m_excluir.id))
        self.assertIsNone(repo_destino.obter(self.diario_b, m_outro.id))

        # Vetores preservados na coleção nova do Chroma
        dados_chroma = colecao_nova.get(
            ids=[m_editar.id, m_novo.id], include=["embeddings"]
        )
        self.assertEqual(len(dados_chroma["embeddings"]), 2)
        for emb in dados_chroma["embeddings"]:
            self.assertEqual(len(emb), DIMENSOES_EMBED)

        busca_chroma = repo_destino.buscar_semantico(
            self.diario_a,
            consulta="Criado diretamente no Postgres",
            inicio=None,
            fim=None,
            categoria=None,
        )
        self.assertEqual(busca_chroma[0].id, m_novo.id)

    def test_exportar_dois_diarios_idempotente_e_recusa_divergencia(self):
        m_a = self._momento(self.diario_a, resumo="Momento A original")
        m_b = self._momento(self.diario_b, resumo="Momento B original", categoria="relacoes")
        self.repo_pg.criar(m_a)
        self.repo_pg.criar(m_b)
        self._conn.commit()

        colecao_nova = self._nova_colecao_vazia("momentos_compartilhada")
        exportar(colecao_nova, self.diario_a)
        exportar(colecao_nova, self.diario_b)
        # Repetição idêntica é idempotente
        exportar(colecao_nova, self.diario_a)

        repo_destino = MomentoRepoChroma(colecao=colecao_nova, embed=_embed_384)
        self.assertEqual(repo_destino.obter(self.diario_a, m_a.id), m_a)
        self.assertEqual(repo_destino.obter(self.diario_b, m_b.id), m_b)

        # Edição no Postgres gera divergência e deve ser recusada preservando dados anteriores
        self.repo_pg.editar(
            self.diario_a,
            m_a.id,
            revisao=1,
            campos={"resumo": "Momento A alterado no PG"},
        )
        self._conn.commit()

        with self.assertRaises(Conflito):
            exportar(colecao_nova, self.diario_a)

        self.assertEqual(repo_destino.obter(self.diario_a, m_a.id), m_a)
        self.assertEqual(repo_destino.obter(self.diario_b, m_b.id), m_b)

    def test_exportar_recusa_colecao_sem_marcador_rollback(self) -> None:
        colecao_sem_marcador = self._cliente_chroma.get_or_create_collection(
            f"sem_marcador_{uuid4().hex[:8]}",
            metadata={"hnsw:space": "cosine"},
        )
        with self.assertRaises(Conflito):
            exportar(colecao_sem_marcador, self.diario_a)

    def test_cli_offline_com_state_dir_temporario_e_erro_sanitizado(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from equilibrium.integracoes import armazenamento
        from equilibrium.momentos.migracao import main

        m = self._momento(self.diario_a, resumo="Segredo íntimo do usuário")
        self.repo_pg.criar(m)
        self._conn.commit()

        with TemporaryDirectory() as tmpdir:
            with patch.object(armazenamento, "STATE_DIR", Path(tmpdir)):
                nome_rb = f"rb_{uuid4().hex[:8]}"
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    rc = main(["exportar", "--diario-id", self.diario_a, "--colecao", nome_rb])
                self.assertEqual(rc, 0)
                self.assertIn("exportar: 1 momento(s) processado(s)", stdout.getvalue())
                self.assertNotIn(self.diario_a, stdout.getvalue())
                self.assertEqual(stderr.getvalue(), "")

                stdout_err, stderr_err = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout_err), redirect_stderr(stderr_err):
                    rc_err = main(["importar", "--diario-id", self.diario_a, "--colecao", "inexistente"])
                self.assertEqual(rc_err, 1)
                self.assertIn("erro na migração (", stderr_err.getvalue())
                self.assertNotIn("inexistente", stderr_err.getvalue())
                self.assertNotIn(self.diario_a, stderr_err.getvalue())
