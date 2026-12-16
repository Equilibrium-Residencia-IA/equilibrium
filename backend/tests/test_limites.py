"""B6.9 (§3): tamanho de mensagem, paginação e intervalos são configuração, publicados em /v1/limites e aplicados com 422."""

import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient

from equilibrium import limites
from equilibrium.api import rotas_apoio
from equilibrium.api.app import criar_app
from equilibrium.bordas.postgres import acoes as acoes_pg
from equilibrium.dominio import fakes, paginacao
from equilibrium.dominio import tipos as t

AUTH = {"Authorization": "Bearer x"}
CTX = t.Contexto("u1", "d1", "req-1")


def cliente():
    chat = fakes.FakeChatRepo()
    app = criar_app(repo=chat, perfil_repo=fakes.FakePerfilRepo(), momento_repo=fakes.FakeMomentoRepo(),
                    job_repo=fakes.FakeJobRepo(), turno_service=lambda ctx, mensagem: t.ResultadoTurno(estado="respondido", resposta="ok"),
                    resolver=lambda _t: CTX)
    return TestClient(app, raise_server_exceptions=False), chat


def com_env(**valores):
    return patch.dict(os.environ, {k: str(v) for k, v in valores.items()})


def assert_422(teste, resposta, codigo):
    teste.assertEqual(resposta.status_code, 422, resposta.text)
    corpo = resposta.json()
    teste.assertEqual(set(corpo), {"codigo", "mensagem", "request_id"})  # formato da spec
    teste.assertEqual(corpo["codigo"], codigo)
    teste.assertTrue(corpo["request_id"])


class TestPublicacao(unittest.TestCase):
    def test_limites_publicados_com_os_valores_da_decisao_9(self):
        http, _ = cliente()
        r = http.get("/v1/limites")  # público: o cliente precisa saber antes de montar a tela
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {
            "mensagem_max_caracteres": 4000, "pagina_padrao": 20, "pagina_maxima": 100, "relatorio_max_dias": 366,
            "consulta_max_dias": 366, "desfazer_horas": 24.0, "apoio_validade_minutos": 15, "apoio_buscas_por_janela": 5,
            "apoio_janela_segundos": 600})

    def test_valor_configurado_aparece_na_publicacao_e_valor_invalido_cai_no_padrao(self):
        http, _ = cliente()
        with com_env(MENSAGEM_MAX_CARACTERES=500, PAGINA_MAXIMA=50, CONSULTA_MAX_DIAS="abc", RELATORIO_MAX_DIAS=0):
            corpo = http.get("/v1/limites").json()
        self.assertEqual((corpo["mensagem_max_caracteres"], corpo["pagina_maxima"]), (500, 50))
        self.assertEqual((corpo["consulta_max_dias"], corpo["relatorio_max_dias"]), (366, 366))  # inválido nunca derruba

    def test_o_que_e_publicado_e_o_que_os_modulos_aplicam(self):
        atuais = limites.atuais()
        self.assertEqual(paginacao.maximo(), atuais.pagina_maxima)
        self.assertEqual(paginacao.padrao(), atuais.pagina_padrao)
        self.assertEqual(rotas_apoio.JANELA, timedelta(minutes=atuais.apoio_validade_minutos))
        self.assertEqual(rotas_apoio.LIMITE_BUSCAS, atuais.apoio_buscas_por_janela)
        self.assertEqual(acoes_pg.janela_desfazer(), timedelta(hours=atuais.desfazer_horas))

    def test_openapi_menciona_os_limites(self):
        http, _ = cliente()
        self.assertIn("/v1/limites", http.get("/openapi.json").json()["paths"])


class TestMensagem(unittest.TestCase):
    def enviar(self, http, chat, texto):
        criada = http.post("/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False}, headers=AUTH)
        return http.post(f"/v1/chats/{criada.json()['id']}/turnos", headers={**AUTH, "Idempotency-Key": os.urandom(4).hex()}, json={"mensagem": texto})

    def test_acima_do_limite_e_422_mensagem_longa_e_no_limite_passa(self):
        http, chat = cliente()
        self.assertEqual(self.enviar(http, chat, "a" * 4000).status_code, 200)
        assert_422(self, self.enviar(http, chat, "a" * 4001), "mensagem_longa")

    def test_limite_configuravel(self):
        http, chat = cliente()
        with com_env(MENSAGEM_MAX_CARACTERES=10):
            self.assertEqual(self.enviar(http, chat, "a" * 10).status_code, 200)
            assert_422(self, self.enviar(http, chat, "a" * 11), "mensagem_longa")

    def test_mensagem_recusada_nao_reserva_turno(self):
        http, chat = cliente()
        self.enviar(http, chat, "a" * 5000)
        self.assertEqual(chat.turnos, {} if isinstance(chat.turnos, dict) else [])


class TestPaginaEIntervalo(unittest.TestCase):
    def test_limite_de_pagina_acima_do_maximo_configurado_e_422_nas_tres_listagens(self):
        http, _ = cliente()
        rotas = ("/v1/momentos", "/v1/perfil/memorias", "/v1/relatorios")
        with com_env(PAGINA_MAXIMA=5):
            for rota in rotas:
                with self.subTest(rota=rota):
                    self.assertEqual(http.get(f"{rota}?limite=5", headers=AUTH).status_code, 200)
                    assert_422(self, http.get(f"{rota}?limite=6", headers=AUTH), "limite_invalido")
                    assert_422(self, http.get(f"{rota}?limite=0", headers=AUTH), "limite_invalido")

    def test_padrao_vem_da_configuracao(self):
        http, _ = cliente()
        with com_env(PAGINA_PADRAO=7):
            self.assertEqual(http.get("/v1/momentos", headers=AUTH).status_code, 200)

    def test_intervalo_de_consulta_de_momentos(self):
        http, _ = cliente()
        base = date(2026, 1, 1)
        self.assertEqual(http.get(f"/v1/momentos?inicio={base}&fim={base + timedelta(days=365)}", headers=AUTH).status_code, 200)  # 366 dias, inclusivo
        assert_422(self, http.get(f"/v1/momentos?inicio={base}&fim={base + timedelta(days=366)}", headers=AUTH), "intervalo_excedido")
        assert_422(self, http.get(f"/v1/momentos?inicio={base + timedelta(days=5)}&fim={base}", headers=AUTH), "intervalo_invalido")
        with com_env(CONSULTA_MAX_DIAS=30):
            assert_422(self, http.get(f"/v1/momentos?inicio={base}&fim={base + timedelta(days=30)}", headers=AUTH), "intervalo_excedido")

    def test_intervalo_do_relatorio_segue_a_mesma_configuracao(self):
        http, _ = cliente()
        base = date(2026, 1, 1)
        corpo = {"inicio": str(base), "fim": str(base + timedelta(days=400)), "sintese": False}
        r = http.post("/v1/relatorios", headers={**AUTH, "Idempotency-Key": "k1"}, json=corpo)
        assert_422(self, r, "intervalo_excedido")
        with com_env(RELATORIO_MAX_DIAS=500):
            self.assertNotEqual(http.post("/v1/relatorios", headers={**AUTH, "Idempotency-Key": "k2"}, json=corpo).status_code, 422)


if __name__ == "__main__":
    unittest.main()
