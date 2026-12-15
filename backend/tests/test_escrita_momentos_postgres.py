"""Testes de integração de `EscritaMomentosPostgres` contra PostgreSQL."""

from __future__ import annotations

import hashlib
import os
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.momentos.escrita_postgres import EscritaMomentosPostgres

DIMENSOES_EMBED = 384


def fake384(textos: list[str]) -> list[list[float]]:
    """Vetor determinístico de 384 floats derivado do hash do texto."""
    vetores: list[list[float]] = []
    for texto in textos:
        digest = hashlib.sha256(texto.encode("utf-8")).digest()
        base = [byte / 255.0 for byte in digest]
        vetores.append((base * (DIMENSOES_EMBED // len(base) + 1))[:DIMENSOES_EMBED])
    return vetores


@unittest.skipUnless(
    os.getenv("TESTAR_PGVECTOR") == "1",
    "TESTAR_PGVECTOR=1 requerido para testes PostgreSQL",
)
class TestEscritaMomentosPostgres(unittest.TestCase):
    """Cobre atomicidade, idempotência, desfazer e conflito de revisão no Postgres."""

    def setUp(self):
        self.escrita = EscritaMomentosPostgres(embed=fake384)
        self.usuario_id, self.diario_id = self._provisionar_usuario_e_diario()

    def _provisionar_usuario_e_diario(self) -> tuple[str, str]:
        usuario_id = str(uuid4())
        diario_id = str(uuid4())
        id_externo = f"teste-{uuid4().hex}"
        with conectar() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO usuarios (id, emissor_identidade, id_externo) VALUES (%s, %s, %s)",
                    (usuario_id, "teste_integracao", id_externo),
                )
                cur.execute(
                    "INSERT INTO diarios (id, usuario_id) VALUES (%s, %s)",
                    (diario_id, usuario_id),
                )
            conn.commit()
        self.addCleanup(self._limpar_usuario, usuario_id)
        return usuario_id, diario_id

    def _limpar_usuario(self, usuario_id: str) -> None:
        with conectar() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))
            conn.commit()

    def _momento(self, **campos) -> t.Momento:
        dados = {
            "id": f"mom_{uuid4().hex[:12]}",
            "diario_id": self.diario_id,
            "revisao": 1,
            "resumo": "Reunião difícil no trabalho",
            "trecho_original": "discuti com o chefe",
            "categoria": "trabalho_estudos",
            "envolve_conflito": True,
            "data_do_acontecimento": None,
            "data_do_registro": date(2026, 1, 1),
            "dia_ordinal": 0,
            "estado_classificacao": "classificada",
            "emocoes": [
                {"rotulo": "anger", "grupo": "anger", "score": 0.9, "origem": "classificada"}
            ],
        }
        dados.update(campos)
        return t.Momento(**dados)

    def _acao(self, operacao: t.OperacaoAcao, alvo_id: str, **campos) -> t.Acao:
        dados = {
            "id": str(uuid4()),
            "usuario_id": self.usuario_id,
            "diario_id": self.diario_id,
            "turno_id": None,
            "dominio": "momentos",
            "operacao": operacao,
            "alvo_id": alvo_id,
            "estado": "pendente",
            "revisao_esperada": None,
        }
        dados.update(campos)
        return t.Acao(**dados)

    def _revisao_diario(self) -> int:
        with conectar() as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    "SELECT revisao FROM diarios WHERE id = %s", (self.diario_id,)
                ).fetchone()
                return int(row[0])

    def _estado_acao(self, acao_id: str) -> str | None:
        with conectar() as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    "SELECT estado FROM acoes_dominio WHERE id = %s", (acao_id,)
                ).fetchone()
                return row[0] if row else None

    def _momento_db(self, momento_id: str) -> tuple[str, int] | None:
        with conectar() as conn:
            with conn.cursor() as cur:
                row = cur.execute(
                    "SELECT resumo, revisao FROM momentos WHERE id = %s", (momento_id,)
                ).fetchone()
                return (row[0], int(row[1])) if row else None

    def test_criacao_idempotencia_e_desfazer(self):
        rev_inicial = self._revisao_diario()
        momento = self._momento()
        acao = self._acao("criar", momento.id)

        efeito = self.escrita.criar(acao, momento)
        self.assertEqual(efeito.acao_id, acao.id)
        self.assertEqual(self._estado_acao(acao.id), "confirmado")
        self.assertEqual(self._momento_db(momento.id), (momento.resumo, 1))
        self.assertEqual(self._revisao_diario(), rev_inicial + 1)

        # Retry com mesmo id de ação não deve incrementar revisão do diário.
        self.escrita.criar(acao, momento)
        self.assertEqual(self._revisao_diario(), rev_inicial + 1)

        # Desfazer remove momento, marca ação como desfeita e incrementa revisão.
        self.escrita.desfazer(acao)
        self.assertIsNone(self._momento_db(momento.id))
        self.assertEqual(self._estado_acao(acao.id), "desfeita")
        self.assertEqual(self._revisao_diario(), rev_inicial + 2)

        # Retry de desfazer não ressuscita nem altera estado/revisão.
        with self.assertRaises(Conflito):
            self.escrita.desfazer(acao)
        self.assertIsNone(self._momento_db(momento.id))
        self.assertEqual(self._revisao_diario(), rev_inicial + 2)

    def test_falha_ao_marcar_faz_rollback_de_momento_acao_e_revisao(self):
        rev_inicial = self._revisao_diario()
        momento = self._momento()
        acao = self._acao("criar", momento.id)

        with patch.object(
            AcaoRepoPostgres, "marcar", side_effect=RuntimeError("falha simulada")
        ):
            with self.assertRaises(RuntimeError):
                self.escrita.criar(acao, momento)

        self.assertIsNone(self._momento_db(momento.id))
        self.assertIsNone(self._estado_acao(acao.id))
        self.assertEqual(self._revisao_diario(), rev_inicial)

    def test_patch_com_revisao_obsoleta_nao_persiste_acao_e_mantem_momento(self):
        momento = self._momento(resumo="Resumo original", revisao=1)
        acao_criar = self._acao("criar", momento.id)
        self.escrita.criar(acao_criar, momento)
        rev_apos_criar = self._revisao_diario()

        acao_patch = self._acao("editar", momento.id, revisao_esperada=999)
        with self.assertRaises(Conflito):
            self.escrita.editar(acao_patch, {"resumo": "Resumo alterado"})

        self.assertIsNone(self._estado_acao(acao_patch.id))
        self.assertEqual(self._momento_db(momento.id), ("Resumo original", 1))
        self.assertEqual(self._revisao_diario(), rev_apos_criar)

    def test_retry_sequencial_editar_confirmado_retorna_momento_sem_recalcular(self):
        momento = self._momento(resumo="Resumo original", revisao=1)
        self.escrita.criar(self._acao("criar", momento.id), momento)

        acao_patch = self._acao("editar", momento.id, revisao_esperada=1)
        editado = self.escrita.editar(acao_patch, {"resumo": "Resumo editado"})
        self.assertEqual(editado.resumo, "Resumo editado")
        self.assertEqual(editado.revisao, 2)
        rev_apos_editar = self._revisao_diario()

        with patch.object(
            self.escrita, "_embed", side_effect=AssertionError("não deve recalcular embedding")
        ):
            retentativa = self.escrita.editar(acao_patch, {"resumo": "Resumo editado"})

        self.assertEqual(retentativa.resumo, "Resumo editado")
        self.assertEqual(retentativa.revisao, 2)
        self.assertEqual(self._momento_db(momento.id), ("Resumo editado", 2))
        self.assertEqual(self._revisao_diario(), rev_apos_editar)

    def test_colisao_editar_mesmo_id_identidade_divergente(self):
        momento = self._momento(resumo="Resumo original", revisao=1)
        self.escrita.criar(self._acao("criar", momento.id), momento)

        acao_patch = self._acao("editar", momento.id, revisao_esperada=1)
        self.escrita.editar(acao_patch, {"resumo": "Resumo editado"})

        for divergente in (
            self._acao("editar", momento.id, id=acao_patch.id, revisao_esperada=2),
            self._acao("editar", f"mom_{uuid4().hex[:12]}", id=acao_patch.id, revisao_esperada=1),
            self._acao("editar", momento.id, id=acao_patch.id, diario_id=str(uuid4()), revisao_esperada=1),
        ):
            with self.assertRaises(Conflito):
                self.escrita.editar(divergente, {"resumo": "Outro"})

    def test_retry_editar_apos_edicao_posterior_lanca_conflito(self):
        momento = self._momento(resumo="Resumo original", revisao=1)
        self.escrita.criar(self._acao("criar", momento.id), momento)

        acao_1 = self._acao("editar", momento.id, revisao_esperada=1)
        self.escrita.editar(acao_1, {"resumo": "Edição 1"})

        acao_2 = self._acao("editar", momento.id, revisao_esperada=2)
        self.escrita.editar(acao_2, {"resumo": "Edição 2"})

        with self.assertRaises(Conflito):
            self.escrita.editar(acao_1, {"resumo": "Edição 1"})
        self.assertEqual(self._momento_db(momento.id), ("Edição 2", 3))
