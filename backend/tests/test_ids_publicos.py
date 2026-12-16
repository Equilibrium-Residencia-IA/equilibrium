"""B2.8 (§3, decisão 8): IDs públicos opacos com prefixo de tipo (`trn_`, `act_`, `mom_`...), só na borda HTTP."""

import re
import unittest
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.api import ids
from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

from test_turno_assistente import memoria, momento

AUTH = {"Authorization": "Bearer x"}
UUID = str(uuid4())
PUBLICO = re.compile(r"^(cnv|trn|act|mom|mem|msg|usr|dia|job)_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class TestConversao(unittest.TestCase):
    def test_publico(self):
        self.assertEqual(ids.publico("trn", UUID), f"trn_{UUID}")
        self.assertEqual(ids.publico("trn", f"trn_{UUID}"), f"trn_{UUID}")  # não duplica
        for opaco in ("rel_abc123", "conv_1", "", None):
            self.assertEqual(ids.publico("trn", opaco), opaco)

    def test_interno(self):
        self.assertEqual(ids.interno("trn", f"trn_{UUID}"), UUID)
        self.assertEqual(ids.interno("trn", UUID), UUID)  # UUID cru ainda é aceito
        self.assertEqual(ids.interno("trn", "trn_1"), "trn_1")  # ID opaco de teste passa direto

    def test_prefixo_de_outro_tipo_nunca_aponta_para_recurso_real(self):
        errado = ids.interno("trn", f"act_{UUID}")
        self.assertNotEqual(errado, UUID)
        self.assertEqual(errado, ids.INEXISTENTE)
        self.assertEqual(ids.interno("mom", "xyz_" + UUID), "xyz_" + UUID)  # prefixo desconhecido: inalterado


class TestApiComIdsPublicos(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo, fuso_iana) VALUES"
                                         " ('teste', %s, 'America/Sao_Paulo') RETURNING id", (self.externo,)).fetchone()[0])
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (self.usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (self.usuario,)).fetchone()[0])
        self.chat, self.perfil = ChatRepoPostgres(), PerfilRepoPostgres()
        self.momentos, self.acoes = fakes.FakeMomentoRepo(), fakes.FakeAcaoRepo()
        self.modelo = ModeloRoteirizado(roteiro=[
            [momento("Hoje caminhei no parque com calma", categoria="rotina_lazer"),
             memoria("Prefere caminhar de manhã.", "Hoje caminhei no parque com calma")],
            "Que bom."])
        self.servico = ServicoTurno(chat=self.chat, acoes=self.acoes, momentos=self.momentos, perfil=self.perfil,
                                    triagem=fakes.FakeTriagem(), classificacao=fakes.FakeClassificacao(),
                                    referencias=fakes.FakeReferencias(), modelo=self.modelo)
        app = criar_app(repo=self.chat, perfil_repo=self.perfil, momento_repo=self.momentos, turno_service=self.servico,
                        acao_repo=self.acoes, classificacao=fakes.FakeClassificacao(), places=fakes.FakePlaces(),
                        resolver=lambda _tk: t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="r"))
        self.http = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _turno(self):
        ativo = self.http.get("/v1/chat/ativo", headers=AUTH)
        if ativo.json()["conversa"] is None:
            ativo = self.http.post("/v1/chat/ativo", headers=AUTH, json={"conversa_esperada": None, "confirmar_exclusao": True})
        conversa = ativo.json().get("conversa") or ativo.json()
        r = self.http.post(f"/v1/chats/{conversa['id']}/turnos", json={"mensagem": "Hoje caminhei no parque com calma."},
                           headers={**AUTH, "Idempotency-Key": "k1"})
        return conversa, r

    def test_me_e_chat_ativo_trazem_ids_com_prefixo(self):
        me = self.http.get("/v1/me", headers=AUTH).json()
        self.assertRegex(me["usuario_id"], PUBLICO)
        self.assertRegex(me["diario_id"], PUBLICO)
        conversa, _ = self._turno()
        self.assertRegex(conversa["id"], PUBLICO)
        self.assertTrue(conversa["id"].startswith("cnv_"))

    def test_turno_efeitos_e_mensagens(self):
        conversa, r = self._turno()
        self.assertEqual(r.status_code, 200, r.text)
        corpo = r.json()
        self.assertRegex(corpo["turno_id"], PUBLICO)
        for efeito in corpo["efeitos"]:
            self.assertRegex(efeito["acao_id"], PUBLICO)
            self.assertTrue(efeito["acao_id"].startswith("act_"))
            self.assertRegex(efeito["recurso_id"], PUBLICO)
        self.assertEqual({e["recurso_id"].split("_")[0] for e in corpo["efeitos"]}, {"mom", "mem"})
        msgs = self.http.get(f"/v1/chats/{conversa['id']}/mensagens", headers=AUTH).json()["itens"]
        self.assertTrue(msgs and all(PUBLICO.match(m["id"]) for m in msgs))

    def test_recursos_acessiveis_pelo_id_publico_e_prefixo_errado_da_404(self):
        _, r = self._turno()
        efeitos = {e["tipo"]: e for e in r.json()["efeitos"]}
        mom, mem = efeitos["momento_criado"]["recurso_id"], efeitos["memoria_perfil_criada"]["recurso_id"]
        self.assertEqual(self.http.get(f"/v1/momentos/{mom}", headers=AUTH).json()["id"], mom)
        self.assertEqual(self.http.get(f"/v1/momentos/{mom.removeprefix('mom_')}", headers=AUTH).status_code, 200)
        self.assertEqual(self.http.get(f"/v1/momentos/act_{mom.removeprefix('mom_')}", headers=AUTH).status_code, 404)
        listados = self.http.get("/v1/perfil/memorias", headers=AUTH).json()["itens"]
        self.assertEqual([m["id"] for m in listados], [mem])
        edicao = self.http.patch(f"/v1/perfil/memorias/{mem}", headers=AUTH, json={"revisao": 1, "texto": "Caminha de manhã."})
        self.assertEqual(edicao.status_code, 200, edicao.text)
        self.assertEqual(edicao.json()["id"], mem)

    def test_desfazer_e_apoio_aceitam_ids_publicos(self):
        _, r = self._turno()
        act = r.json()["efeitos"][0]["acao_id"]
        d = self.http.post(f"/v1/acoes/{act}/desfazer", headers=AUTH)
        self.assertEqual(d.status_code, 200, d.text)
        self.assertEqual(d.json()["acao_id"], act)
        self.assertRegex(d.json()["recurso_id"], PUBLICO)
        self.assertEqual(self.http.post(f"/v1/acoes/mom_{UUID}/desfazer", headers=AUTH).status_code, 404)

    def test_erros_de_turno_tambem_usam_o_prefixo(self):
        conversa, _ = self._turno()
        conflito = self.http.post(f"/v1/chats/{conversa['id']}/turnos", json={"mensagem": "outra fala diferente"},
                                  headers={**AUTH, "Idempotency-Key": "k1"})
        self.assertEqual(conflito.json()["codigo"], "chave_idempotencia_em_conflito")
        self.assertRegex(conflito.json()["turno_id"], PUBLICO)

    def test_openapi_documenta_o_formato(self):
        descricao = self.http.get("/openapi.json").json()["info"]["description"]
        for prefixo in ("trn_", "act_", "mom_", "mem_", "cnv_"):
            self.assertIn(prefixo, descricao)


if __name__ == "__main__":
    unittest.main()
