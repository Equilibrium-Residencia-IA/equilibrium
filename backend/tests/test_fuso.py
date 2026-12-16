"""B2.7 (§1 "Datas do domínio"): sem fuso IANA válido, a data de registro é UTC e "ontem" não resolve."""

import unittest
from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.dominio import tipos as t

from test_turno_assistente import Base, momento


class TestFusoNoTurno(Base):
    def _post(self, fuso_resolvido):
        self.montar([[momento("Ontem fui ao médico com minha mãe", temporal="Ontem")], "Entendi."])
        self.chat.fuso_resolvido = fuso_resolvido
        resolver = lambda _tk: t.Contexto(usuario_id="usr_1", diario_id="dia_1", request_id="r")  # noqa: E731
        app = criar_app(repo=self.chat, perfil_repo=self.perfil, momento_repo=self.momentos, turno_service=self.servico,
                        resolver=resolver, acao_repo=self.acoes, classificacao=self.classificacao)
        conversa = self.chat.substituir("usr_1", None, True)
        return TestClient(app).post(f"/v1/chats/{conversa.id}/turnos", json={"mensagem": "Ontem fui ao médico com minha mãe."},
                                    headers={"Authorization": "Bearer x", "Idempotency-Key": "k"})

    def test_com_fuso_valido_ontem_resolve(self):
        efeito = self._post(True).json()["efeitos"][0]
        self.assertEqual(efeito["data_do_acontecimento"], "2026-12-09")

    def test_sem_fuso_valido_ontem_fica_nulo_e_o_registro_usa_utc(self):
        r = self._post(False)
        self.assertEqual(r.status_code, 200, r.text)
        efeito = r.json()["efeitos"][0]
        self.assertIsNone(efeito["data_do_acontecimento"])
        self.assertEqual(efeito["data_do_registro"], datetime.now(timezone.utc).date().isoformat())
        self.assertIn("indisponível", self.modelo.chamadas[0][0].content)  # o prompt avisa que não há data local


class TestFusoNoPostgres(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _turno(self, fuso):
        with conectar() as c:
            usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo, fuso_iana)"
                                    " VALUES ('teste', %s, %s) RETURNING id", (self.externo, fuso)).fetchone()[0])
        repo = ChatRepoPostgres()
        conversa = repo.substituir(usuario, None, False)
        return repo.reservar_turno(conversa.id, "k", "h")

    def test_fuso_valido_e_invalido_ou_ausente(self):
        self.assertTrue(self._turno("America/Sao_Paulo").fuso_resolvido)

    def test_fuso_invalido(self):
        self.assertFalse(self._turno("Fuso/Invalido").fuso_resolvido)

    def test_fuso_ausente(self):
        turno = self._turno(None)
        self.assertFalse(turno.fuso_resolvido)
        self.assertEqual(turno.data_local, datetime.now(timezone.utc).date())

    def test_o_valor_persiste_para_o_reenvio(self):
        turno = self._turno(None)
        outra = ChatRepoPostgres().turno_por_chave(turno.conversa_id, "k")
        self.assertFalse(outra.fuso_resolvido)


if __name__ == "__main__":
    unittest.main()
