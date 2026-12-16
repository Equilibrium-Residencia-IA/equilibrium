"""2.D: `broker_lento` adia a publicação da outbox (o relatório fica `pendente` por mais tempo)."""

import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.modo_local import simulacao


class TestGanchoBroker(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            usuario = c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                " RETURNING id", (self.externo,)).fetchone()[0]
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (usuario,)).fetchone()[0])
        self.repo = JobRepoPostgres()

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _pendente(self, job_id):
        return job_id in self.repo.obter_outbox_pendente()

    def test_sem_gancho_publica_na_hora(self):
        rel = self.repo.criar(self.diario, date(2026, 1, 1), date(2026, 1, 31), False)
        self.assertTrue(self._pendente(rel.job_id))

    def test_com_gancho_a_publicacao_e_adiada_e_depois_libera(self):
        token = simulacao.definir(frozenset({"broker_lento"}))
        try:
            rel = self.repo.criar(self.diario, date(2026, 1, 1), date(2026, 1, 31), False)
        finally:
            simulacao.restaurar(token)
        self.assertFalse(self._pendente(rel.job_id))
        with conectar() as c:
            c.execute("UPDATE mensagens_outbox SET proxima_tentativa = now() - interval '1 second' WHERE job_id = %s",
                      (rel.job_id,))
        self.assertTrue(self._pendente(rel.job_id))


if __name__ == "__main__":
    unittest.main()
