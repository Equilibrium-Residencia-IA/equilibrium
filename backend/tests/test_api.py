"""Testes da camada HTTP + identidade, com `FakeChatRepo` injetado (§3)."""

from __future__ import annotations

import unittest

import jwt
from fastapi.testclient import TestClient

from equilibrium.api import criar_app
from equilibrium.bordas.erros import Conflito, NaoAutorizado
from equilibrium.bordas.identidade import ALGORITMO, SEGREDO, emitir_token, resolver_identidade
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakeChatRepo

TOKEN_U1 = "token-u1"
TOKEN_U2 = "token-u2"

_CONTEXTOS = {
    TOKEN_U1: t.Contexto(usuario_id="u1", diario_id="d1", request_id="req-u1"),
    TOKEN_U2: t.Contexto(usuario_id="u2", diario_id="d2", request_id="req-u2"),
}


def _resolver(token: str) -> t.Contexto:
    """Resolvedor de teste: mapeia tokens fixos para contextos."""
    if token not in _CONTEXTOS:
        raise NaoAutorizado("Sessão inválida")
    return _CONTEXTOS[token]


class TestIdentidade(unittest.TestCase):
    def test_token_jwt_tem_sub_e_exp(self):
        token = emitir_token("00000000-0000-0000-0000-000000000001")
        dados = jwt.decode(token, SEGREDO, algorithms=[ALGORITMO])
        self.assertEqual(dados["sub"], "00000000-0000-0000-0000-000000000001")
        self.assertIn("exp", dados)

    def test_token_invalido_levanta_nao_autorizado(self):
        with self.assertRaises(NaoAutorizado):
            resolver_identidade("isto-nao-e-um-jwt")


class TestApi(unittest.TestCase):
    def setUp(self):
        self.repo = FakeChatRepo()
        self.app = criar_app(repo=self.repo, resolver=_resolver)
        self.client = TestClient(self.app)
        self.auth = {"Authorization": f"Bearer {TOKEN_U1}"}

    def _criar_conversa(self) -> str:
        resposta = self.client.post(
            "/v1/chat/ativo",
            json={"conversa_esperada": None, "confirmar_exclusao": False},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        return resposta.json()["id"]

    def test_health(self):
        resposta = self.client.get("/health")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {"status": "ok"})

    def test_me_com_token(self):
        resposta = self.client.get("/v1/me", headers=self.auth)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {"usuario_id": "u1", "diario_id": "d1"})

    def test_chat_ativo_vazio(self):
        resposta = self.client.get("/v1/chat/ativo", headers=self.auth)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {"conversa": None, "mensagens": [], "proximo_cursor": None})

    def test_chat_ativo_cria_e_substitui(self):
        primeira = self._criar_conversa()
        resposta = self.client.get("/v1/chat/ativo", headers=self.auth)
        corpo = resposta.json()
        self.assertEqual(corpo["conversa"]["id"], primeira)
        self.assertEqual(corpo["conversa"]["estado"], "ativa")

        segunda = self._criar_conversa()
        self.assertNotEqual(primeira, segunda)
        self.assertEqual(self.repo.conversas[segunda].usuario_id, "u1")
        msgs = TestClient(self.app).get("/v1/chat/ativo", headers=self.auth).json()["mensagens"]
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["papel"], "assistente")
        self.assertIn("Vamos fazer seu check-in rápido de hoje.", msgs[0]["texto"])

    def test_substituir_com_conflito_retorna_409(self):
        class RepoEmConflito(FakeChatRepo):
            def substituir(self, usuario_id, conversa_esperada, confirmar_exclusao, saudacao_inicial=None):
                raise Conflito("Conversa esperada divergente")

        app = criar_app(repo=RepoEmConflito(), resolver=_resolver)
        resposta = TestClient(app).post(
            "/v1/chat/ativo",
            json={"conversa_esperada": "conv_antiga", "confirmar_exclusao": True},
            headers={**self.auth, "X-Request-Id": "req-u1"},
        )
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(resposta.json()["codigo"], "conflito")
        self.assertEqual(resposta.json()["request_id"], "req-u1")

    def test_mensagens_da_conversa(self):
        conversa_id = self._criar_conversa()
        self.repo.mensagens = [
            t.Mensagem(id="m2", conversa_id=conversa_id, ordem=2, papel="assistente", texto="Oi"),
            t.Mensagem(id="m1", conversa_id=conversa_id, ordem=1, papel="usuario", texto="Olá"),
        ]
        resposta = self.client.get(f"/v1/chats/{conversa_id}/mensagens", headers=self.auth)
        self.assertEqual(resposta.status_code, 200)
        itens = resposta.json()["itens"]
        self.assertEqual([m["id"] for m in itens], ["m1", "m2"])
        self.assertEqual(itens[0]["papel"], "usuario")

    def test_turno_idempotente(self):
        conversa_id = self._criar_conversa()
        cabecalhos = {**self.auth, "Idempotency-Key": "turno-1"}
        corpo = {"mensagem": "Ontem fiquei nervoso."}

        primeira = self.client.post(f"/v1/chats/{conversa_id}/turnos", json=corpo, headers=cabecalhos)
        self.assertEqual(primeira.status_code, 200, primeira.text)
        dados = primeira.json()
        self.assertEqual(dados["estado"], "respondido")
        self.assertEqual(dados["resposta"], "resposta provisória")
        self.assertEqual(dados["efeitos"], [])

        segunda = self.client.post(f"/v1/chats/{conversa_id}/turnos", json=corpo, headers=cabecalhos)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(segunda.json(), dados)
        self.assertEqual(len(self.repo.turnos), 1)

    def test_turno_mesma_chave_outro_corpo_retorna_409(self):
        conversa_id = self._criar_conversa()
        cabecalhos = {**self.auth, "Idempotency-Key": "turno-2"}
        self.client.post(
            f"/v1/chats/{conversa_id}/turnos", json={"mensagem": "a"}, headers=cabecalhos
        )
        resposta = self.client.post(
            f"/v1/chats/{conversa_id}/turnos", json={"mensagem": "b"}, headers=cabecalhos
        )
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(resposta.json()["codigo"], "chave_idempotencia_em_conflito")
        self.assertIn("turno_id", resposta.json())

    def test_turno_em_processamento_retorna_409(self):
        class RepoProcessando(FakeChatRepo):
            def reservar_turno(self, conversa_id, chave_idempotencia, hash_requisicao):
                return "turno_em_processamento"

        repo = RepoProcessando()
        conversa = repo.substituir("u1", None, True)
        app = criar_app(repo=repo, resolver=_resolver)
        resposta = TestClient(app).post(
            f"/v1/chats/{conversa.id}/turnos",
            json={"mensagem": "oi"},
            headers={**self.auth, "Idempotency-Key": "turno-3"},
        )
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(resposta.json()["codigo"], "turno_em_processamento")

    def test_sem_token_retorna_401(self):
        resposta = self.client.get("/v1/me")
        self.assertEqual(resposta.status_code, 401)
        self.assertEqual(resposta.json()["codigo"], "nao_autorizado")

    def test_token_invalido_retorna_401(self):
        resposta = self.client.get("/v1/me", headers={"Authorization": "Bearer invalido"})
        self.assertEqual(resposta.status_code, 401)

    def test_conversa_de_outro_usuario_retorna_404(self):
        conversa_id = self.repo.substituir("u2", None, True).id

        resposta = self.client.get(f"/v1/chats/{conversa_id}/mensagens", headers=self.auth)
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["codigo"], "nao_encontrado")

        resposta = self.client.post(
            f"/v1/chats/{conversa_id}/turnos",
            json={"mensagem": "oi"},
            headers={**self.auth, "Idempotency-Key": "turno-4"},
        )
        self.assertEqual(resposta.status_code, 404)

    def test_requisicoes_simultaneas_preservam_request_id_no_erro_e_no_log(self):
        import json
        import logging
        from concurrent.futures import ThreadPoolExecutor

        from equilibrium.bordas.logs import JSONFormatter

        class _Coletor(logging.Handler):
            def __init__(self):
                super().__init__()
                self.setFormatter(JSONFormatter())
                self.registros: list[dict] = []

            def emit(self, record: logging.LogRecord) -> None:
                self.registros.append(json.loads(self.format(record)))

        coletor = _Coletor()
        logger = logging.getLogger("equilibrium.api.middleware")
        logger.addHandler(coletor)
        try:
            cliente = TestClient(criar_app(repo=FakeChatRepo(), resolver=_resolver))

            def _chamar(req_id: str):
                return cliente.get(
                    "/v1/chats/inexistente/mensagens",
                    headers={**self.auth, "X-Request-Id": req_id},
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                r1, r2 = list(pool.map(_chamar, ["req-a", "req-b"]))
        finally:
            logger.removeHandler(coletor)

        self.assertEqual(r1.status_code, 404)
        self.assertEqual(r2.status_code, 404)
        self.assertEqual(r1.json()["request_id"], "req-a")
        self.assertEqual(r2.json()["request_id"], "req-b")
        eventos = {
            (reg.get("event"), reg.get("request_id"))
            for reg in coletor.registros
            if reg.get("event") == "request.completed"
        }
        self.assertEqual(
            eventos,
            {("request.completed", "req-a"), ("request.completed", "req-b")},
        )


if __name__ == "__main__":
    unittest.main()
