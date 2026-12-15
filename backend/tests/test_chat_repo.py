"""Testes de integração do `ChatRepoPostgres` contra o PostgreSQL real."""

import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.dominio import tipos as t


class TestChatRepoPostgres(unittest.TestCase):
    """Cada teste usa um usuário novo (id_externo com uuid) e limpa no tearDown."""

    def setUp(self):
        self.id_externo = f"teste-{uuid4().hex}"
        with conectar() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo)"
                    " VALUES ('teste', %s) RETURNING id",
                    (self.id_externo,),
                ).fetchone()
                self.usuario_id = str(linha[0])
                self.diario_id = str(
                    cur.execute(
                        "INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id",
                        (self.usuario_id,),
                    ).fetchone()[0]
                )
        self.repo = ChatRepoPostgres()

    def tearDown(self):
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.id_externo,))

    def _nova_conversa(self) -> t.Conversa:
        return self.repo.substituir(self.usuario_id, None, False)

    def _inserir_mensagem(self, conversa_id: str, ordem: int, papel: str, texto: str) -> None:
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "INSERT INTO mensagens (conversa_id, ordem, papel, texto)"
                    " VALUES (%s, %s, %s, %s)",
                    (conversa_id, ordem, papel, texto),
                )

    def test_obter_ativa_e_criacao_sem_ativa(self):
        self.assertIsNone(self.repo.obter_ativa(self.usuario_id))
        conversa = self._nova_conversa()
        self.assertEqual(conversa.estado, "ativa")
        self.assertEqual(conversa.usuario_id, self.usuario_id)
        self.assertIsNotNone(conversa.inicio)

        ativa = self.repo.obter_ativa(self.usuario_id)
        self.assertEqual(ativa.id, conversa.id)
        self.assertEqual(ativa.estado, "ativa")

    def test_substituir_exige_confirmacao_e_conversa_esperada(self):
        antiga = self._nova_conversa()

        with self.assertRaises(Conflito):
            self.repo.substituir(self.usuario_id, antiga.id, False)
        with self.assertRaises(Conflito):
            self.repo.substituir(self.usuario_id, "outra-conversa", True)

        nova = self.repo.substituir(self.usuario_id, antiga.id, True)
        self.assertNotEqual(nova.id, antiga.id)
        self.assertEqual(nova.estado, "ativa")
        self.assertEqual(self.repo.obter_ativa(self.usuario_id).id, nova.id)

        with conectar() as conexao:
            estado, encerramento = conexao.execute(
                "SELECT estado, encerramento FROM conversas WHERE id = %s", (antiga.id,)
            ).fetchone()
        self.assertEqual(estado, "encerrada")
        self.assertIsNotNone(encerramento)

    def test_idempotencia_de_reservar_turno(self):
        conversa = self._nova_conversa()
        turno = self.repo.reservar_turno(conversa.id, "chave-1", "hash-1")
        self.assertIsInstance(turno, t.Turno)
        self.assertIsNone(turno.estado)

        # Em processamento: a mesma chave ainda não devolve recibo.
        self.assertEqual(
            self.repo.reservar_turno(conversa.id, "chave-1", "hash-1"),
            "turno_em_processamento",
        )
        self.assertEqual(
            self.repo.reservar_turno(conversa.id, "chave-1", "hash-2"),
            "chave_idempotencia_em_conflito",
        )

        self.repo.concluir_turno(turno.id, "respondido", "resposta", ())
        concluido = self.repo.reservar_turno(conversa.id, "chave-1", "hash-1")
        self.assertIsInstance(concluido, t.Turno)
        self.assertEqual(concluido.id, turno.id)
        self.assertEqual(concluido.estado, "respondido")

        outro = self.repo.reservar_turno(conversa.id, "chave-2", "hash-1")
        self.assertNotEqual(outro.id, turno.id)

    def test_concluir_turno_e_turno_por_chave(self):
        conversa = self._nova_conversa()
        turno = self.repo.reservar_turno(conversa.id, "chave", "hash")
        efeito = t.Efeito(
            acao_id="acao-1",
            tipo="momento_criado",
            recurso_id="momento-1",
            resumo="Resumo do momento",
            data_do_acontecimento=date(2026, 12, 10),
            data_do_registro=date(2026, 12, 11),
            classificacao="classificada",
            desfazivel=True,
        )

        self.repo.concluir_turno(turno.id, "respondido", "Olá", (efeito,))

        lido = self.repo.turno_por_chave(conversa.id, "chave")
        self.assertEqual(lido.id, turno.id)
        self.assertEqual(lido.estado, "respondido")
        self.assertEqual(lido.recibo["resposta"], "Olá")
        self.assertEqual(lido.recibo["efeitos"][0]["tipo"], "momento_criado")
        self.assertEqual(lido.recibo["efeitos"][0]["data_do_registro"], "2026-12-11")
        self.assertIsNone(self.repo.turno_por_chave(conversa.id, "inexistente"))

    def test_listar_mensagens_por_ordem_com_cursor(self):
        conversa = self._nova_conversa()
        self._inserir_mensagem(conversa.id, 3, "assistente", "terceira")
        self._inserir_mensagem(conversa.id, 1, "usuario", "primeira")
        self._inserir_mensagem(conversa.id, 2, "assistente", "segunda")

        pagina = self.repo.listar_mensagens(conversa.id, None)
        self.assertEqual([m.ordem for m in pagina.itens], [1, 2, 3])
        self.assertEqual([m.texto for m in pagina.itens], ["primeira", "segunda", "terceira"])
        self.assertEqual(pagina.itens[0].papel, "usuario")
        self.assertIsNone(pagina.proximo_cursor)

        seguinte = self.repo.listar_mensagens(conversa.id, "1")
        self.assertEqual([m.ordem for m in seguinte.itens], [2, 3])

    def test_reservar_turno_apos_substituicao_rejeitada(self):
        conversa = self._nova_conversa()
        self.repo.substituir(self.usuario_id, conversa.id, True)
        with self.assertRaises(Conflito):
            self.repo.reservar_turno(conversa.id, "chave-antiga", "hash-1")

    def test_encerrar_turno_abandonado_anexa_efeitos_confirmados(self):
        conversa = self._nova_conversa()
        turno = self.repo.reservar_turno(conversa.id, "chave-abandono", "hash-1")
        with self.repo._conexao_aberta() as con, con.cursor() as cur:
            cur.execute(
                "UPDATE turnos SET criado_em = now() - interval '10 minutes' WHERE id = %s",
                (turno.id,),
            )
            cur.execute(
                "INSERT INTO acoes_dominio"
                " (id, usuario_id, diario_id, turno_id, dominio, operacao, alvo_id, estado, payload)"
                " VALUES (%s, %s, %s, %s, 'momento', 'criar', 'alvo-1', 'confirmado', %s::jsonb)",
                (
                    str(uuid4()),
                    self.usuario_id,
                    self.diario_id,
                    turno.id,
                    '{"efeito": {"tipo": "momento_criado", "data_do_registro": "2026-12-11"}}',
                ),
            )

        encerrado = self.repo.encerrar_turno_abandonado(turno.id)
        self.assertIsNotNone(encerrado)
        self.assertEqual(encerrado.codigo, "turno_falhou")
        self.assertTrue(encerrado.recibo["abandonado"])
        self.assertEqual(
            encerrado.recibo["efeitos"],
            [{"tipo": "momento_criado", "data_do_registro": "2026-12-11"}],
        )

    def test_encerrar_turno_abandonado_com_acao_incerta_entra_em_reconciliacao(self):
        conversa = self._nova_conversa()
        turno = self.repo.reservar_turno(conversa.id, "chave-incerta", "hash-1")
        with self.repo._conexao_aberta() as con, con.cursor() as cur:
            cur.execute(
                "UPDATE turnos SET criado_em = now() - interval '10 minutes' WHERE id = %s",
                (turno.id,),
            )
            cur.execute(
                "INSERT INTO acoes_dominio"
                " (id, usuario_id, diario_id, turno_id, dominio, operacao, alvo_id, estado, payload)"
                " VALUES (%s, %s, %s, %s, 'momento', 'criar', 'alvo-2', 'incerto', '{}'::jsonb)",
                (str(uuid4()), self.usuario_id, self.diario_id, turno.id),
            )

        encerrado = self.repo.encerrar_turno_abandonado(turno.id)
        self.assertIsNotNone(encerrado)
        self.assertEqual(encerrado.codigo, "turno_em_reconciliacao")


if __name__ == "__main__":
    unittest.main()
