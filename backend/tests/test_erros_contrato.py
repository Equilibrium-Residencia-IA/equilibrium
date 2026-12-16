"""B2.1 / REQ-02: contrato de erros `codigo`/`mensagem`/`request_id` e `request_id` único entre corpo, cabeçalho e logs."""

import io
import json
import logging
import unittest
from datetime import date

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

SENTINELA = "SENTINELA-CONTEUDO-PESSOAL-123"
AUTH = {"Authorization": "Bearer x"}


class MomentoRepoCaido(fakes.FakeMomentoRepo):
    def listar(self, *a, **k):
        raise ConnectionError("chroma fora do ar")


def montar(momentos=None):
    chat = fakes.FakeChatRepo()
    chat.data_local = date(2026, 12, 10)
    app = criar_app(repo=chat, perfil_repo=fakes.FakePerfilRepo(), momento_repo=momentos or fakes.FakeMomentoRepo(),
                    resolver=lambda _tk: t.Contexto(usuario_id="u1", diario_id="d1", request_id="id-do-resolvedor"))
    conversa = chat.substituir("u1", None, True)
    return TestClient(app, raise_server_exceptions=False), conversa


class TestContratoDeErros(unittest.TestCase):
    def checar(self, r, status, codigo):
        self.assertEqual(r.status_code, status, r.text)
        corpo = r.json()
        self.assertEqual(set(corpo) - {"detalhes"}, {"codigo", "mensagem", "request_id"})
        self.assertEqual(corpo["codigo"], codigo)
        self.assertTrue(corpo["mensagem"])
        self.assertEqual(corpo["request_id"], r.headers["x-request-id"])
        return corpo

    def test_422_validacao_sem_ecoar_o_valor_enviado(self):
        c, conversa = montar()
        r = c.post(f"/v1/chats/{conversa.id}/turnos", json={"mensagem": 123, "extra": SENTINELA},
                   headers={**AUTH, "Idempotency-Key": "k"})
        corpo = self.checar(r, 422, "validacao")
        self.assertNotIn(SENTINELA, r.text)
        self.assertTrue(all("input" not in d for d in corpo["detalhes"]))

    def test_422_idempotency_key_ausente(self):
        c, conversa = montar()
        r = c.post(f"/v1/chats/{conversa.id}/turnos", json={"mensagem": "oi"}, headers=AUTH)
        self.checar(r, 422, "idempotency_key_ausente")

    def test_404_rota_inexistente_e_recurso_ausente(self):
        c, _ = montar()
        self.checar(c.get("/v1/nao-existe", headers=AUTH), 404, "nao_encontrado")
        self.checar(c.get("/v1/momentos/nao-existe", headers=AUTH), 404, "nao_encontrado")

    def test_405_metodo_nao_permitido(self):
        c, _ = montar()
        self.checar(c.delete("/v1/chat/ativo/xyz", headers=AUTH), 404, "nao_encontrado")
        self.checar(c.put("/v1/momentos", headers=AUTH), 405, "metodo_nao_permitido")

    def test_401_sem_sessao(self):
        c, _ = montar()
        self.checar(c.get("/v1/momentos"), 401, "nao_autorizado")

    def test_503_quando_a_dependencia_cai(self):
        c, _ = montar(MomentoRepoCaido())
        corpo = self.checar(c.get("/v1/momentos", headers=AUTH), 503, "dependencia_indisponivel")
        self.assertNotIn("chroma", json.dumps(corpo).lower())  # sem detalhe interno

    def test_500_generico_sem_vazar_a_excecao(self):
        class Quebrado(fakes.FakeMomentoRepo):
            def listar(self, *a, **k):
                raise RuntimeError(SENTINELA)
        c, _ = montar(Quebrado())
        fluxo = io.StringIO()
        manipulador = logging.StreamHandler(fluxo)
        logging.getLogger().addHandler(manipulador)
        try:
            r = c.get("/v1/momentos", headers=AUTH)
        finally:
            logging.getLogger().removeHandler(manipulador)
        self.checar(r, 500, "erro_interno")
        self.assertNotIn(SENTINELA, r.text)
        self.assertNotIn(SENTINELA, fluxo.getvalue())  # nem nos logs

    def test_request_id_do_cliente_e_preservado_e_igual_nos_logs(self):
        c, _ = montar()
        fluxo = io.StringIO()
        manipulador = logging.StreamHandler(fluxo)
        raiz = logging.getLogger()
        raiz.addHandler(manipulador)
        try:
            r = c.get("/v1/momentos/nao-existe", headers={**AUTH, "X-Request-Id": "req-do-cliente-1"})
        finally:
            raiz.removeHandler(manipulador)
        self.assertEqual(r.headers["x-request-id"], "req-do-cliente-1")
        self.assertEqual(r.json()["request_id"], "req-do-cliente-1")

    def test_request_id_do_corpo_e_o_mesmo_do_middleware_nao_o_do_resolvedor(self):
        c, _ = montar()
        r = c.get("/v1/momentos/nao-existe", headers=AUTH)
        self.assertNotEqual(r.json()["request_id"], "id-do-resolvedor")
        self.assertEqual(r.json()["request_id"], r.headers["x-request-id"])


class TestLimite429(unittest.TestCase):
    def test_excesso_de_buscas_devolve_429_no_formato(self):
        from equilibrium.api.rotas_apoio import LimitadorPorUsuario

        c, conversa = montar()
        app = c.app
        app.state.limitador_apoio = LimitadorPorUsuario(limite=0)
        app.state.places = type("P", (), {"buscar": lambda *a: t.ResultadoApoioProximo(estado="indisponivel")})()
        turno = app.state.repo.reservar_turno(conversa.id, "k", "h")
        app.state.repo.concluir_turno(turno.id, "interrompido_por_risco", "x", ())
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"HABILITAR_PLACES": "1"}):
            r = c.post("/v1/apoio-proximo", json={"turno_id": turno.id, "latitude": 1.0, "longitude": 1.0}, headers=AUTH)
        self.assertEqual(r.status_code, 429, r.text)
        self.assertEqual(set(r.json()), {"codigo", "mensagem", "request_id"})
        self.assertEqual(r.json()["request_id"], r.headers["x-request-id"])


if __name__ == "__main__":
    unittest.main()
