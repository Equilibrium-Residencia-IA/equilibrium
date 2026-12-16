"""B2.4 (§3): turno abandonado com a mesma chave nunca fica em 409 eterno; relatório com chave em conflito."""

import unittest
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

AUTH = {"Authorization": "Bearer x"}


class Base(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo, fuso_iana) VALUES"
                                         " ('teste', %s, 'America/Sao_Paulo') RETURNING id", (self.externo,)).fetchone()[0])
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (self.usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (self.usuario,)).fetchone()[0])

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def envelhecer(self, turno_id, minutos=10):
        with conectar() as c:
            c.execute("UPDATE turnos SET criado_em = now() - make_interval(mins => %s) WHERE id = %s", (minutos, turno_id))


class TestTurnoAbandonado(Base):
    def setUp(self):
        super().setUp()
        self.chat = ChatRepoPostgres()
        self.conversa = self.chat.substituir(self.usuario, None, False)

    def test_dentro_da_janela_continua_em_processamento(self):
        self.chat.reservar_turno(self.conversa.id, "k1", "h")
        self.assertEqual(self.chat.reservar_turno(self.conversa.id, "k1", "h"), "turno_em_processamento")

    def test_passada_a_janela_a_mesma_chave_vai_para_reconciliacao(self):
        turno = self.chat.reservar_turno(self.conversa.id, "k1", "h")
        self.envelhecer(turno.id)
        de_novo = self.chat.reservar_turno(self.conversa.id, "k1", "h")
        self.assertIsInstance(de_novo, t.Turno)
        self.assertEqual((de_novo.id, de_novo.codigo), (turno.id, "turno_em_reconciliacao"))
        # estável: não volta a ser 409 eterno nem muda de recibo
        self.assertEqual(self.chat.reservar_turno(self.conversa.id, "k1", "h").codigo, "turno_em_reconciliacao")

    def test_outro_corpo_com_a_mesma_chave_continua_em_conflito(self):
        turno = self.chat.reservar_turno(self.conversa.id, "k1", "h")
        self.envelhecer(turno.id)
        self.assertEqual(self.chat.reservar_turno(self.conversa.id, "k1", "outro"), "chave_idempotencia_em_conflito")


class TestReconciliacaoDoAbandonado(unittest.TestCase):
    def _servico(self):
        acoes = fakes.FakeAcaoRepo()
        servico = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=acoes, momentos=fakes.FakeMomentoRepo(),
                               perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(),
                               classificacao=fakes.FakeClassificacao(), referencias=fakes.FakeReferencias(),
                               modelo=ModeloRoteirizado(roteiro=[]))
        return servico, acoes

    def _acao(self, acoes, id_, estado):
        efeito = {"acao_id": id_, "tipo": "momento_criado", "recurso_id": id_, "resumo": "R", "desfazivel": True}
        acoes.registrar(t.Acao(id=id_, usuario_id="u", diario_id="d", turno_id="trn_1", dominio="momentos",
                               operacao="criar", alvo_id=id_, estado="pendente", payload={"efeito": efeito}))
        if estado != "pendente":
            acoes.marcar(id_, estado, 1)

    def test_sem_resposta_entregue_vira_turno_falhou_com_os_efeitos_ja_confirmados(self):
        servico, acoes = self._servico()
        self._acao(acoes, "mom_ok", "confirmado")
        self._acao(acoes, "mom_nunca_gravado", "pendente")
        turno = t.Turno(id="trn_1", conversa_id="c", chave_idempotencia="k", hash_requisicao="h",
                        data_local=date(2026, 12, 10), codigo="turno_em_reconciliacao", recibo={})
        r = servico.reconciliar(t.Contexto("u", "d", "r"), turno)
        self.assertEqual((r.estado, r.codigo), (None, "turno_falhou"))
        self.assertEqual([e.recurso_id for e in r.efeitos], ["mom_ok"])

    def test_turno_com_resposta_ja_gravada_continua_respondido(self):
        servico, _ = self._servico()
        turno = t.Turno(id="trn_1", conversa_id="c", chave_idempotencia="k", hash_requisicao="h",
                        data_local=date(2026, 12, 10), codigo="turno_em_reconciliacao",
                        recibo={"resposta": "Oi", "efeitos": []})
        self.assertEqual(servico.reconciliar(t.Contexto("u", "d", "r"), turno).estado, "respondido")


class TestRotaComTurnoAbandonado(Base):
    def test_reenvio_devolve_turno_falhou_estavel_e_chave_nova_funciona(self):
        chat = ChatRepoPostgres()
        conversa = chat.substituir(self.usuario, None, False)
        servico = ServicoTurno(chat=chat, acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                               perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(),
                               classificacao=fakes.FakeClassificacao(), referencias=fakes.FakeReferencias(),
                               modelo=ModeloRoteirizado(roteiro=["Olá!", "Olá de novo!"]))
        app = criar_app(repo=chat, turno_service=servico, acao_repo=servico.acoes,
                        resolver=lambda _tk: t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="r"))
        http = TestClient(app, raise_server_exceptions=False)
        url = f"/v1/chats/{conversa.id}/turnos"
        corpo = {"mensagem": "Oi"}
        # simula a queda: aceite feito, nenhum recibo, mesmo corpo (hash igual ao da rota)
        turno = None
        r0 = http.post(url, json=corpo, headers={**AUTH, "Idempotency-Key": "k-abandonada"})
        self.assertEqual(r0.status_code, 200, r0.text)  # caminho feliz grava o recibo...
        with conectar() as c:  # ...então apagamos o recibo para parecer que o processo caiu no meio
            c.execute("UPDATE turnos SET estado = NULL, codigo = NULL, recibo = '{}'::jsonb,"
                      " criado_em = now() - interval '10 minutes' WHERE chave_idempotencia = 'k-abandonada'")
        primeira = http.post(url, json=corpo, headers={**AUTH, "Idempotency-Key": "k-abandonada"})
        segunda = http.post(url, json=corpo, headers={**AUTH, "Idempotency-Key": "k-abandonada"})
        self.assertEqual((primeira.status_code, primeira.json()["codigo"]), (503, "turno_falhou"), primeira.text)
        self.assertEqual((segunda.status_code, segunda.json()["codigo"]), (503, "turno_falhou"))
        nova = http.post(url, json=corpo, headers={**AUTH, "Idempotency-Key": "k-nova"})
        self.assertEqual(nova.status_code, 200, nova.text)


class TestRelatorioChaveEmConflito(Base):
    def test_mesma_chave_com_outro_corpo_devolve_codigo_proprio(self):
        app = criar_app(job_repo=JobRepoPostgres(),
                        resolver=lambda _tk: t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="r"))
        http = TestClient(app)
        h = {**AUTH, "Idempotency-Key": "rel-1"}
        a = http.post("/v1/relatorios", json={"inicio": "2026-01-01", "fim": "2026-01-31"}, headers=h)
        mesma = http.post("/v1/relatorios", json={"inicio": "2026-01-01", "fim": "2026-01-31"}, headers=h)
        outra = http.post("/v1/relatorios", json={"inicio": "2026-02-01", "fim": "2026-02-28"}, headers=h)
        self.assertEqual(a.status_code, 202)
        self.assertEqual(mesma.json()["relatorio_id"], a.json()["relatorio_id"])
        self.assertEqual((outra.status_code, outra.json()["codigo"]), (409, "chave_idempotencia_em_conflito"))


if __name__ == "__main__":
    unittest.main()
