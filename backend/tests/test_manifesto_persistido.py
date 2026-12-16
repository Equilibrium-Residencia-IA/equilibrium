"""Fecha a E1 / REQ-13: cada turno e cada job guardam só a referência `manifest_hash`; o registro é deduplicado."""

import json
import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.rastreabilidade import manifesto


class TestManifestoPersistido(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            usuario = c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                " RETURNING id", (self.externo,)).fetchone()[0]
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (usuario,)).fetchone()[0])
        self.usuario = str(usuario)
        self.esperado = manifesto.do_processo()  # o mesmo que os repositórios gravam

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def test_turno_guarda_a_referencia_e_o_registro_e_deduplicado(self):
        chat = ChatRepoPostgres()
        conversa = chat.substituir(self.usuario, None, False)
        t1 = chat.reservar_turno(conversa.id, "k1", "h1")
        chat.concluir_turno(t1.id, "respondido", "ok", ())
        t2 = chat.reservar_turno(conversa.id, "k2", "h2")
        with conectar() as c:
            hashes = {r[0] for r in c.execute("SELECT manifest_hash FROM turnos WHERE id = ANY(%s::uuid[])",
                                              ([t1.id, t2.id],))}
            registros = c.execute("SELECT conteudo FROM manifestos_execucao WHERE manifest_hash = %s",
                                  (self.esperado["manifest_hash"],)).fetchall()
        self.assertEqual(hashes, {self.esperado["manifest_hash"]})
        self.assertEqual(len(registros), 1)
        self.assertEqual(registros[0][0]["prompt"]["id"], "assistente-diario-v1")

    def test_job_de_relatorio_guarda_a_referencia(self):
        rel = JobRepoPostgres().criar(self.diario, date(2026, 1, 1), date(2026, 1, 31), False)
        with conectar() as c:
            h = c.execute("SELECT manifest_hash FROM jobs_relatorio WHERE id = %s", (rel.job_id,)).fetchone()[0]
        self.assertEqual(h, self.esperado["manifest_hash"])

    def test_registro_nao_tem_segredo_nem_conteudo(self):
        with conectar() as c:
            JobRepoPostgres().criar(self.diario, date(2026, 1, 1), date(2026, 1, 31), False)
            texto = json.dumps([r[0] for r in c.execute("SELECT conteudo FROM manifestos_execucao")])
        for proibido in ("JWT_SECRET", "postgresql://", "API_KEY"):
            self.assertNotIn(proibido, texto)


if __name__ == "__main__":
    unittest.main()
