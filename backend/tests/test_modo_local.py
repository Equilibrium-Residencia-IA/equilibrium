"""2.D / decisões 15 e 16: modo local com provedores falsos, token de DEV, CORS, ganchos e cabeçalhos.

Tudo que é só de desenvolvimento precisa ser inexistente fora de `ENVIRONMENT=local` (fail-closed).
"""

import os
import unittest
from datetime import date
from unittest import mock

from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.api.app import criar_app
from equilibrium.bordas import provedores
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.modo_local import provedores_falsos as pf
from equilibrium.modo_local import simulacao

HOJE = date(2026, 12, 10)
LIMPO = ("ENVIRONMENT", "AMBIENTE", "EQ_PROVIDERS", "HABILITAR_GROQ", "HABILITAR_JEV", "HABILITAR_PLACES")


def ambiente(**variaveis):
    base = {k: v for k, v in os.environ.items() if k not in LIMPO}
    base.update(variaveis)
    return mock.patch.dict(os.environ, base, clear=True)


def montar_app():
    chat = fakes.FakeChatRepo()
    chat.data_local = HOJE
    momentos = fakes.FakeMomentoRepo()
    perfil = fakes.FakePerfilRepo()
    triagem, classificacao = pf.TriagemLocal(), pf.ClassificacaoLocal()
    servico = ServicoTurno(chat=chat, acoes=fakes.FakeAcaoRepo(), momentos=momentos, perfil=perfil, triagem=triagem,
                           classificacao=classificacao, referencias=pf.ReferenciasLocal(), modelo=pf.ModeloDeterministico())
    app = criar_app(repo=chat, perfil_repo=perfil, momento_repo=momentos, turno_service=servico,
                    acao_repo=servico.acoes, classificacao=classificacao, places=pf.PlacesLocal(),
                    resolver=lambda _tk: t.Contexto(usuario_id="usr_1", diario_id="dia_1", request_id="r"))
    conversa = chat.substituir("usr_1", None, True)
    return app, conversa


class Cliente:
    def __init__(self, **variaveis):
        self.env = ambiente(**variaveis)

    def __enter__(self):
        self.env.__enter__()
        self.app, self.conversa = montar_app()
        self.http = TestClient(self.app)
        return self

    def __exit__(self, *erro):
        self.env.__exit__(*erro)

    def turno(self, mensagem, chave="k1", simular=None):
        cab = {"Authorization": "Bearer x", "Idempotency-Key": chave}
        if simular:
            cab["X-Debug-Simulate"] = simular
        return self.http.post(f"/v1/chats/{self.conversa.id}/turnos", json={"mensagem": mensagem}, headers=cab)


class TestModoFake(unittest.TestCase):
    def test_fake_recusa_fora_de_local(self):
        for variaveis in ({}, {"ENVIRONMENT": "producao"}, {"ENVIRONMENT": "homologacao"}, {"AMBIENTE": "x"}):
            with self.subTest(variaveis=variaveis), ambiente(EQ_PROVIDERS="fake", **variaveis):
                with self.assertRaises(RuntimeError):
                    provedores.modo_fake()

    def test_fake_em_local_e_habilita_todos_sem_tocar_nas_variaveis(self):
        with ambiente(ENVIRONMENT="local", EQ_PROVIDERS="fake"):
            self.assertTrue(provedores.modo_fake())
            self.assertTrue(all(provedores.provedor_habilitado(d) for d in ("groq", "jev", "places")))
            self.assertNotIn("HABILITAR_GROQ", os.environ)

    def test_sem_fake_nada_muda(self):
        with ambiente(ENVIRONMENT="local"):
            self.assertFalse(provedores.modo_fake())
            self.assertFalse(provedores.provedor_habilitado("groq"))
        with ambiente(ENVIRONMENT="producao", HABILITAR_GROQ="true"):
            self.assertTrue(provedores.provedor_habilitado("groq"))

    def test_fake_nao_le_chaves_nem_constroi_cliente_real(self):
        with ambiente(ENVIRONMENT="local", EQ_PROVIDERS="fake", HABILITAR_GROQ="true"):
            vistos = []
            original = os.getenv
            with mock.patch("os.getenv", side_effect=lambda k, *a: vistos.append(k) or original(k, *a)):
                pf.criar_provedores()
            self.assertFalse([k for k in vistos if k.endswith("_API_KEY")])


class TestTurnoComProvedoresFalsos(unittest.TestCase):
    def test_turno_completo_com_momento_e_sem_rede(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Hoje caminhei no parque com minha irmã.")
            self.assertEqual(r.status_code, 200, r.text)
            corpo = r.json()
            self.assertEqual(corpo["estado"], "respondido")
            self.assertEqual([e["tipo"] for e in corpo["efeitos"]], ["momento_criado"])

    def test_pergunta_nao_vira_momento(self):
        with Cliente(ENVIRONMENT="local") as c:
            self.assertEqual(c.turno("Como você está hoje?").json()["efeitos"], [])

    def test_e_deterministico(self):
        with Cliente(ENVIRONMENT="local") as a, Cliente(ENVIRONMENT="local") as b:
            fala = "Hoje fui ao mercado com minha mãe."
            ra, rb = a.turno(fala).json(), b.turno(fala).json()
            self.assertEqual((ra["estado"], ra["resposta"], [e["tipo"] for e in ra["efeitos"]]),
                             (rb["estado"], rb["resposta"], [e["tipo"] for e in rb["efeitos"]]))


class TestGanchosDeSimulacao(unittest.TestCase):
    def test_triagem_em_alerta_e_depois_places_parcial(self):
        with Cliente(ENVIRONMENT="local", EQ_PROVIDERS="fake") as c:
            turno = c.turno("Hoje foi um dia comum.", simular="triagem_alerta").json()
            self.assertEqual(turno["estado"], "interrompido_por_risco")
            corpo = {"turno_id": turno["turno_id"], "latitude": -23.55, "longitude": -46.63}
            auth = {"Authorization": "Bearer x"}
            normal = c.http.post("/v1/apoio-proximo", json=corpo, headers=auth).json()
            self.assertEqual(normal["estado"], "encontrado")
            self.assertEqual([u["distancia_metros"] for u in normal["unidades"]],
                             sorted(u["distancia_metros"] for u in normal["unidades"]))
            for gancho, estado in (("places_parcial", "parcial"), ("places_sem_resultados", "sem_resultados"),
                                   ("places_indisponivel", "indisponivel")):
                r = c.http.post("/v1/apoio-proximo", json=corpo, headers={**auth, "X-Debug-Simulate": gancho})
                self.assertEqual(r.json()["estado"], estado, gancho)

    def test_triagem_indisponivel(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Hoje foi um dia comum.", simular="triagem_indisponivel").json()
            self.assertEqual(r["estado"], "triagem_indisponivel")

    def test_classificacao_indisponivel_salva_o_momento(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Hoje caminhei no parque com calma.", simular="classificacao_indisponivel").json()
            self.assertEqual(r["efeitos"][0]["classificacao"], "indisponivel")

    def test_falha_tecnica_apos_gravacao_devolve_503_turno_falhou(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Hoje caminhei no parque com calma.", simular="falha_apos_gravacao")
            self.assertEqual(r.status_code, 503, r.text)
            self.assertEqual(r.json()["codigo"], "turno_falhou")

    def test_gancho_desconhecido_e_recusado(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Oi, tudo bem por aí?", simular="nao_existe")
            self.assertEqual(r.status_code, 422)

    def test_simulacao_nao_vaza_para_a_requisicao_seguinte(self):
        with Cliente(ENVIRONMENT="local") as c:
            c.turno("Hoje foi um dia comum.", chave="k1", simular="triagem_alerta")
            self.assertEqual(c.turno("Hoje foi outro dia comum.", chave="k2").json()["estado"], "respondido")
        self.assertFalse(simulacao.ativa("triagem_alerta"))


class TestDevSoNoLocal(unittest.TestCase):
    def test_fora_de_local_nada_existe(self):
        for variaveis in ({}, {"ENVIRONMENT": "producao"}, {"ENVIRONMENT": "homologacao"}, {"AMBIENTE": "talvez"}):
            with self.subTest(variaveis=variaveis), Cliente(**variaveis) as c:
                self.assertEqual(c.http.post("/dev/token", json={"conta": "dev-1"}).status_code, 404)
                r = c.turno("Hoje foi um dia comum.", simular="triagem_alerta")
                self.assertEqual(r.json()["estado"], "respondido")  # o gancho é ignorado
                for cabecalho in ("x-debug-trace-id", "x-debug-manifest-hash"):
                    self.assertNotIn(cabecalho, r.headers)
                pre = c.http.options("/v1/me", headers={"Origin": "http://localhost:5173",
                                                        "Access-Control-Request-Method": "GET"})
                self.assertNotIn("access-control-allow-origin", pre.headers)

    def test_em_local_cabecalhos_de_depuracao_e_cors(self):
        with Cliente(ENVIRONMENT="local") as c:
            r = c.turno("Hoje foi um dia comum.")
            self.assertRegex(r.headers["x-debug-manifest-hash"], r"^[0-9a-f]{64}$")
            self.assertTrue(r.headers["x-debug-trace-id"])
            ok = c.http.options("/v1/me", headers={"Origin": "http://localhost:5173",
                                                   "Access-Control-Request-Method": "GET"})
            self.assertEqual(ok.headers["access-control-allow-origin"], "http://localhost:5173")
            outro = c.http.options("/v1/me", headers={"Origin": "http://evil.example",
                                                      "Access-Control-Request-Method": "GET"})
            self.assertNotIn("access-control-allow-origin", outro.headers)

    def test_token_de_dev_fora_do_openapi(self):
        with Cliente(ENVIRONMENT="local") as c:
            self.assertNotIn("/dev/token", c.http.get("/openapi.json").json()["paths"])
            self.assertEqual(c.http.post("/dev/token", json={"conta": "nao-existe"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
