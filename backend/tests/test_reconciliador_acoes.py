"""B3.3 (§5): ações `incerto` de edição/exclusão são reconciliadas em segundo plano pelo mesmo ID."""

import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.dominio.reconciliador import ReconciliadorAcoes

D = date(2026, 12, 10)


def momento(revisao=1, id_="mom_1"):
    return t.Momento(id_, "dia_1", revisao, "Resumo", "trecho", "outro", False, None, D, 0, "sem_rotulo")


def acao(id_, operacao, esperada, alvo="mom_1", turno=None, estado="incerto"):
    return t.Acao(id=id_, usuario_id="u", diario_id="dia_1", turno_id=turno, dominio="momentos", operacao=operacao,
                  alvo_id=alvo, estado=estado, revisao_esperada=esperada)


class TestReconciliador(unittest.TestCase):
    def setUp(self):
        self.acoes, self.momentos = fakes.FakeAcaoRepo(), fakes.FakeMomentoRepo()
        self.rec = ReconciliadorAcoes(self.acoes, self.momentos)

    def test_edicao_que_chegou_ao_chroma_vira_confirmada_e_volta_ao_relatorio(self):
        self.momentos.criar(momento(revisao=2))  # o Chroma já tem a revisão nova (1 → 2)
        self.acoes.registrar(acao("a1", "editar", esperada=1))
        self.assertIn("mom_1", self.acoes.estado_diario("dia_1").pendentes)  # fora da projeção do worker
        self.assertEqual(self.rec.executar().confirmadas, 1)
        self.assertEqual(self.acoes.acoes["a1"].estado, "confirmado")
        self.assertEqual(self.acoes.acoes["a1"].revisao_efetivada, 2)
        self.assertNotIn("mom_1", self.acoes.estado_diario("dia_1").pendentes)
        self.assertEqual(self.acoes.estado_diario("dia_1").revisao, 1)  # confirmar sobe a revisão do diário

    def test_edicao_que_nao_chegou_ao_chroma_e_descartada(self):
        self.momentos.criar(momento(revisao=1))
        self.acoes.registrar(acao("a1", "editar", esperada=1))
        self.assertEqual(self.rec.executar().descartadas, 1)
        self.assertEqual(self.acoes.acoes["a1"].estado, "descartada")
        self.assertEqual(self.acoes.estado_diario("dia_1").revisao, 0)

    def test_exclusao_efetivada_ou_nao(self):
        self.momentos.criar(momento(revisao=1, id_="mom_vivo"))
        self.acoes.registrar(acao("ex1", "excluir", 1, alvo="mom_sumiu"))  # ausente: a exclusão aconteceu
        self.acoes.registrar(acao("ex2", "excluir", 1, alvo="mom_vivo"))   # presente na mesma revisão: não aconteceu
        r = self.rec.executar()
        self.assertEqual((r.confirmadas, r.descartadas), (1, 1))
        self.assertEqual(self.acoes.acoes["ex1"].estado, "confirmado")
        self.assertEqual(self.acoes.acoes["ex2"].estado, "descartada")

    def test_estado_nao_conclusivo_continua_incerto(self):
        self.momentos.criar(momento(revisao=5))  # revisão muito à frente: houve outras edições; não dá para afirmar
        self.acoes.registrar(acao("a1", "editar", esperada=1))
        self.assertEqual(self.rec.executar().inconclusivas, 1)
        self.assertEqual(self.acoes.acoes["a1"].estado, "incerto")

    def test_chroma_fora_do_ar_nao_muda_nada(self):
        class Fora(fakes.FakeMomentoRepo):
            def obter(self, *a):
                raise ConnectionError("chroma fora")
        self.acoes.registrar(acao("a1", "editar", 1))
        r = ReconciliadorAcoes(self.acoes, Fora()).executar()
        self.assertEqual((r.indisponiveis, self.acoes.acoes["a1"].estado), (1, "incerto"))

    def test_acoes_de_turno_ficam_com_o_servico_de_turno(self):
        self.acoes.registrar(acao("a1", "criar", None, turno="trn_1"))
        self.assertEqual(self.rec.executar().total, 0)

    def test_executar_duas_vezes_e_idempotente(self):
        self.momentos.criar(momento(revisao=2))
        self.acoes.registrar(acao("a1", "editar", 1))
        self.rec.executar()
        self.assertEqual(self.rec.executar().total, 0)
        self.assertEqual(self.acoes.estado_diario("dia_1").revisao, 1)


class TestIncertasNoPostgres(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0])
        self.repo = AcaoRepoPostgres()

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _acao(self, estado, turno=None, operacao="editar"):
        a = self.repo.registrar(t.Acao(id=str(uuid4()), usuario_id=self.usuario, diario_id=self.diario, turno_id=turno,
                                       dominio="momentos", operacao=operacao, alvo_id="mom_x", revisao_esperada=1))
        return self.repo.marcar(a.id, estado) if estado != "pendente" else a

    def test_so_incertas_antigas_e_sem_turno(self):
        velha = self._acao("incerto")
        self._acao("confirmado")
        self._acao("pendente")
        with conectar() as c:
            c.execute("UPDATE acoes_dominio SET atualizado_em = now() - interval '5 minutes' WHERE id = %s", (velha.id,))
        recente = self._acao("incerto")
        achadas = self.repo.incertas(ha_segundos=60, limite=10)
        self.assertEqual([a.id for a in achadas], [velha.id])
        self.assertNotIn(recente.id, [a.id for a in achadas])


if __name__ == "__main__":
    unittest.main()
