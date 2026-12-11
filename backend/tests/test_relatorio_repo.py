"""Testes de integração do `JobRepoPostgres` contra o PostgreSQL real."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date
from unittest.mock import Mock
from uuid import uuid4

from equilibrium.bordas.broker.reconciliador import reconciliar
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import tipos as t

_INICIO = date(2026, 1, 1)
_FIM = date(2026, 1, 31)


class TestJobRepoPostgres(unittest.TestCase):
    """Cada teste usa usuário e diário novos (uuid) e limpa no tearDown."""

    def setUp(self):
        self.id_externo = f"teste-{uuid4().hex}"
        with conectar() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo)"
                    " VALUES ('teste', %s) RETURNING id",
                    (self.id_externo,),
                ).fetchone()
                cur.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (linha[0],))
                self.diario_id = str(
                    cur.execute(
                        "SELECT id FROM diarios WHERE usuario_id = %s", (linha[0],)
                    ).fetchone()[0]
                )
        self.repo = JobRepoPostgres()

    def tearDown(self):
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "DELETE FROM usuarios WHERE id_externo = %s", (self.id_externo,)
                )

    def _criar(self, **campos) -> t.Relatorio:
        dados = {"sintese": False}
        dados.update(campos)
        return self.repo.criar(
            self.diario_id, _INICIO, _FIM, dados.pop("sintese"), **dados
        )

    def _contar(self, tabela: str, coluna: str, job_id: str) -> int:
        with conectar() as conexao:
            with conexao.cursor() as cur:
                return cur.execute(
                    f"SELECT count(*) FROM {tabela} WHERE {coluna} = %s", (job_id,)
                ).fetchone()[0]

    def test_criar_gera_job_e_outbox(self):
        relatorio = self._criar()
        self.assertTrue(relatorio.id.startswith("rel_"))
        self.assertTrue(relatorio.job_id)
        self.assertEqual(relatorio.diario_id, self.diario_id)
        self.assertEqual(relatorio.periodo_inicio, _INICIO)
        self.assertEqual(relatorio.periodo_fim, _FIM)
        self.assertEqual(relatorio.estado, "pendente")

        self.assertEqual(self._contar("jobs_relatorio", "id", relatorio.job_id), 1)
        self.assertEqual(self._contar("mensagens_outbox", "job_id", relatorio.job_id), 1)
        self.assertEqual(self.repo.obter_outbox_pendente(), [relatorio.job_id])

        with conectar() as conexao:
            with conexao.cursor() as cur:
                tipo, versao = cur.execute(
                    "SELECT tipo, versao FROM mensagens_outbox WHERE job_id = %s",
                    (relatorio.job_id,),
                ).fetchone()
        self.assertEqual((tipo, versao), ("gerar_relatorio", 1))

    def test_republica_pendente_apos_janela_e_atualiza_confirmacao(self):
        job_id = self._criar().job_id
        self.assertNotIn(job_id, self.repo.obter_reentregar())
        self.repo.marcar_enviada(job_id)
        self.assertNotIn(job_id, self.repo.obter_reentregar())

        with conectar() as conexao:
            conexao.execute(
                "UPDATE mensagens_outbox SET ultima_publicacao_em = now() - interval '2 minutes'"
                " WHERE job_id = %s",
                (job_id,),
            )
        self.assertIn(job_id, self.repo.obter_reentregar())

        broker = Mock()
        broker.publicar.side_effect = RuntimeError("sem confirmação")
        self.assertEqual(reconciliar(self.repo, broker), 0)
        self.assertIn(job_id, self.repo.obter_reentregar())

        broker.publicar.side_effect = None
        self.assertEqual(reconciliar(self.repo, broker), 1)
        broker.publicar.assert_called_with(job_id)
        self.assertNotIn(job_id, self.repo.obter_reentregar())

    def test_reentrega_envio_anterior_a_migracao_e_tentativa_vencida(self):
        job_id = self._criar().job_id
        with conectar() as conexao:
            conexao.execute(
                "UPDATE mensagens_outbox SET estado_publicacao = 'enviada' WHERE job_id = %s",
                (job_id,),
            )
        self.assertIn(job_id, self.repo.obter_reentregar())

        self.assertIsNotNone(self.repo.reivindicar(job_id))
        self.assertNotIn(job_id, self.repo.obter_reentregar())
        with conectar() as conexao:
            conexao.execute(
                "UPDATE jobs_relatorio SET token_valido_ate = now() - interval '1 second'"
                " WHERE id = %s",
                (job_id,),
            )
        self.assertIn(job_id, self.repo.obter_reentregar())
        token = self.repo.reivindicar(job_id)
        self.repo.falhar(job_id, token, "erro_interno")
        self.assertNotIn(job_id, self.repo.obter_reentregar())

    def test_criar_mesma_chave_devolve_o_mesmo_relatorio(self):
        primeiro = self._criar(chave_idempotencia="chave-1", hash_pedido="hash-1")
        segundo = self._criar(chave_idempotencia="chave-1", hash_pedido="hash-1")
        self.assertEqual(segundo.id, primeiro.id)
        self.assertEqual(segundo.job_id, primeiro.job_id)
        self.assertEqual(self._contar("jobs_relatorio", "id", primeiro.job_id), 1)

    def test_criar_mesma_chave_com_outro_corpo_e_conflito(self):
        self._criar(chave_idempotencia="chave-1", hash_pedido="hash-1")
        with self.assertRaises(Conflito):
            self._criar(chave_idempotencia="chave-1", hash_pedido="hash-2")

    def test_reivindicar_emite_token_e_marca_processando(self):
        relatorio = self._criar()
        token = self.repo.reivindicar(relatorio.job_id)
        self.assertTrue(token)

        job = self.repo.obter_job(relatorio.job_id)
        self.assertEqual(job["estado"], "processando")
        self.assertEqual(job["diario_id"], self.diario_id)
        self.assertEqual(job["inicio"], _INICIO)
        self.assertEqual(job["fim"], _FIM)
        self.assertFalse(job["sintese"])

        # Tentativa vigente: outro worker não assume.
        self.assertIsNone(self.repo.reivindicar(relatorio.job_id))

    def test_concluir_grava_resultado_e_estado(self):
        relatorio = self._criar()
        token = self.repo.reivindicar(relatorio.job_id)
        resultado = replace(
            relatorio,
            revisao_diario=3,
            contagens={"total": 2, "categorias": {"trabalho_estudos": 2}},
            cobertura={"sem_rotulo": 1},
            estado_sintese="ok",
            observacoes="retrato do período",
            estado="concluido",
        )
        self.repo.concluir(relatorio.job_id, token, resultado)

        lido = self.repo.consultar(self.diario_id, relatorio.id)
        self.assertEqual(lido.estado, "concluido")
        self.assertEqual(lido.revisao_diario, 3)
        self.assertEqual(lido.contagens, {"total": 2, "categorias": {"trabalho_estudos": 2}})
        self.assertEqual(lido.cobertura, {"sem_rotulo": 1})
        self.assertEqual(lido.estado_sintese, "ok")
        self.assertEqual(lido.observacoes, "retrato do período")
        self.assertIsNotNone(lido.gerado_em)

        # Concluído é terminal.
        self.assertIsNone(self.repo.reivindicar(relatorio.job_id))

    def test_concluir_com_token_errado_e_conflito(self):
        relatorio = self._criar()
        token = self.repo.reivindicar(relatorio.job_id)
        with self.assertRaises(Conflito):
            self.repo.concluir(relatorio.job_id, "token-alheio", relatorio)
        with self.assertRaises(Conflito):
            self.repo.falhar(relatorio.job_id, "token-alheio", "falha_x")

        self.assertEqual(self.repo.obter_job(relatorio.job_id)["estado"], "processando")
        self.assertIsNone(self.repo.consultar(self.diario_id, relatorio.id).gerado_em)

        # O token vigente conclui normalmente.
        self.repo.falhar(relatorio.job_id, token, "sintese_indisponivel")
        self.assertEqual(self.repo.obter_job(relatorio.job_id)["estado"], "falhou")
        self.assertIsNone(self.repo.reivindicar(relatorio.job_id))

    def test_consultar_isola_outro_diario(self):
        relatorio = self._criar()
        self.assertEqual(self.repo.consultar(self.diario_id, relatorio.id), relatorio)
        self.assertIsNone(self.repo.consultar(str(uuid4()), relatorio.id))
        self.assertIsNone(self.repo.consultar(self.diario_id, "rel_inexistente"))

    def test_listar_mais_recentes_primeiro(self):
        primeiro = self._criar()
        segundo = self._criar()
        self.assertEqual(
            [r.id for r in self.repo.listar(self.diario_id)], [segundo.id, primeiro.id]
        )
        self.assertEqual(self.repo.listar(str(uuid4())), [])


if __name__ == "__main__":
    unittest.main()
