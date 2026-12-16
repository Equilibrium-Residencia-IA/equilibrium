"""B3.7 (§2): CHECKs de domínio e FK composta mensagem↔conversa."""

import unittest
from uuid import uuid4

import psycopg

from equilibrium.bordas.db import conectar


class TestRestricoes(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                     " RETURNING id", (self.externo,)).fetchone()[0]
            self.diario = c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0]
            self.conversa_a = c.execute("INSERT INTO conversas (usuario_id, estado) VALUES (%s, 'encerrada') RETURNING id",
                                        (self.usuario,)).fetchone()[0]
            self.conversa_b = c.execute("INSERT INTO conversas (usuario_id) VALUES (%s) RETURNING id",
                                        (self.usuario,)).fetchone()[0]
            self.turno_a = c.execute("INSERT INTO turnos (conversa_id, chave_idempotencia, hash_requisicao, data_local)"
                                     " VALUES (%s, 'k', 'h', '2026-12-10') RETURNING id", (self.conversa_a,)).fetchone()[0]

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def recusa(self, sql, params=()):
        with self.assertRaises(psycopg.errors.IntegrityError):
            with conectar() as c:
                c.execute(sql, params)

    def test_mensagem_nao_aponta_turno_de_outra_conversa(self):
        self.recusa("INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto) VALUES (%s, %s, 1, 'usuario', 'x')",
                    (self.conversa_b, self.turno_a))

    def test_mensagem_da_mesma_conversa_e_aceita_e_sem_turno_tambem(self):
        with conectar() as c:
            c.execute("INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto) VALUES (%s, %s, 1, 'usuario', 'x')",
                      (self.conversa_a, self.turno_a))
            c.execute("INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto) VALUES (%s, NULL, 2, 'assistente', 'y')",
                      (self.conversa_a,))

    def test_excluir_turno_zera_so_o_turno_da_mensagem(self):
        with conectar() as c:
            c.execute("INSERT INTO mensagens (conversa_id, turno_id, ordem, papel, texto) VALUES (%s, %s, 1, 'usuario', 'x')",
                      (self.conversa_a, self.turno_a))
            c.execute("DELETE FROM turnos WHERE id = %s", (self.turno_a,))
            linha = c.execute("SELECT conversa_id, turno_id FROM mensagens WHERE ordem = 1 AND conversa_id = %s",
                              (self.conversa_a,)).fetchone()
        self.assertEqual((linha[0], linha[1]), (self.conversa_a, None))

    def test_checks_de_dominio(self):
        self.recusa("INSERT INTO mensagens (conversa_id, ordem, papel, texto) VALUES (%s, 9, 'sistema', 'x')", (self.conversa_a,))
        self.recusa("UPDATE conversas SET estado = 'apagada' WHERE id = %s", (self.conversa_a,))
        self.recusa("UPDATE turnos SET estado = 'qualquer' WHERE id = %s", (self.turno_a,))
        self.recusa("UPDATE turnos SET codigo = 'qualquer' WHERE id = %s", (self.turno_a,))
        self.recusa("UPDATE usuarios SET estado = 'x' WHERE id = %s", (self.usuario,))
        self.recusa("INSERT INTO memorias_perfil (usuario_id, tipo, texto, origem, estado) VALUES (%s, 'v', 't', 'chat', 'x')",
                    (self.usuario,))
        self.recusa("INSERT INTO memorias_perfil (usuario_id, tipo, texto, origem) VALUES (%s, 'v', 't', 'robo')", (self.usuario,))
        self.recusa("INSERT INTO acoes_dominio (id, usuario_id, diario_id, dominio, operacao, alvo_id, estado)"
                    " VALUES (%s, %s, %s, 'momentos', 'criar', 'a', 'x')", (uuid4(), self.usuario, self.diario))
        self.recusa("INSERT INTO acoes_dominio (id, usuario_id, diario_id, dominio, operacao, alvo_id)"
                    " VALUES (%s, %s, %s, 'outro', 'criar', 'a')", (uuid4(), self.usuario, self.diario))
        self.recusa("INSERT INTO acoes_dominio (id, usuario_id, diario_id, dominio, operacao, alvo_id)"
                    " VALUES (%s, %s, %s, 'momentos', 'apagar', 'a')", (uuid4(), self.usuario, self.diario))
        self.recusa("INSERT INTO jobs_relatorio (relatorio_id, diario_id, inicio, fim, estado) VALUES ('r', %s, '2026-01-01', '2026-01-02', 'x')",
                    (self.diario,))

    def test_valores_validos_continuam_aceitos(self):
        with conectar() as c:
            c.execute("UPDATE conversas SET estado = 'concluida' WHERE id = %s", (self.conversa_a,))  # Adendo A
            c.execute("UPDATE turnos SET estado = 'respondido', codigo = NULL WHERE id = %s", (self.turno_a,))
            c.execute("UPDATE turnos SET estado = NULL, codigo = 'turno_em_reconciliacao' WHERE id = %s", (self.turno_a,))


if __name__ == "__main__":
    unittest.main()
