"""Testes determinísticos de concorrência entre troca de conversa e ciclo de turno."""

import threading
import unittest
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.dominio import tipos as t


class TestConcorrenciaTrocaTurno(unittest.TestCase):
    """Testa corrida entre `substituir` e `reservar_turno` / `concluir_turno`."""

    def setUp(self):
        self.id_externo = f"teste-conc-{uuid4().hex}"
        try:
            with conectar() as conexao:
                with conexao.cursor() as cur:
                    linha = cur.execute(
                        "INSERT INTO usuarios (emissor_identidade, id_externo)"
                        " VALUES ('teste', %s) RETURNING id",
                        (self.id_externo,),
                    ).fetchone()
                    self.usuario_id = str(linha[0])
                    cur.execute(
                        "INSERT INTO diarios (usuario_id) VALUES (%s)",
                        (self.usuario_id,),
                    )
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"PostgreSQL indisponível: {exc}")
        self.repo = ChatRepoPostgres()

    def tearDown(self):
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.id_externo,))

    def test_substituir_vence_antes_de_reservar_turno(self):
        conversa = self.repo.substituir(self.usuario_id, None, False)
        barreira = threading.Barrier(2)
        substituiu = threading.Event()
        erros: list[BaseException] = []

        def trocar():
            barreira.wait(timeout=5)
            self.repo.substituir(self.usuario_id, conversa.id, True)
            substituiu.set()

        def reservar():
            barreira.wait(timeout=5)
            substituiu.wait(timeout=5)
            try:
                self.repo.reservar_turno(conversa.id, "chave-a", "hash-a")
            except BaseException as exc:  # noqa: BLE001
                erros.append(exc)

        t1 = threading.Thread(target=trocar)
        t2 = threading.Thread(target=reservar)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        self.assertEqual(len(erros), 1)
        self.assertIsInstance(erros[0], Conflito)

    def test_reservar_vence_e_substituir_encerra_antes_de_concluir_turno(self):
        conversa = self.repo.substituir(self.usuario_id, None, False)
        barreira = threading.Barrier(2)
        reservou = threading.Event()
        encerrou = threading.Event()
        resultados: dict[str, object] = {}

        def turno_worker():
            barreira.wait(timeout=5)
            turno = self.repo.reservar_turno(conversa.id, "chave-b", "hash-b")
            resultados["turno"] = turno
            reservou.set()
            encerrou.wait(timeout=5)
            try:
                self.repo.concluir_turno(turno.id, "respondido", "resposta", ())
                resultados["concluir_erro"] = None
            except BaseException as exc:  # noqa: BLE001
                resultados["concluir_erro"] = exc

        def trocar_worker():
            barreira.wait(timeout=5)
            reservou.wait(timeout=5)
            nova = self.repo.substituir(self.usuario_id, conversa.id, True)
            resultados["nova"] = nova
            encerrou.set()

        t1 = threading.Thread(target=turno_worker)
        t2 = threading.Thread(target=trocar_worker)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        self.assertIsInstance(resultados["turno"], t.Turno)
        self.assertEqual(self.repo.listar_mensagens(conversa.id, None).itens, [])
        ativa = self.repo.obter_ativa(self.usuario_id)
        self.assertEqual(ativa.id, resultados["nova"].id)
