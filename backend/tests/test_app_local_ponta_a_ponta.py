"""2.D ponta a ponta: `criar_app_producao()` com EQ_PROVIDERS=fake + seed + token de DEV, sem rede e sem chaves."""

import os
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app_producao
from equilibrium.modo_local import semente

from limpeza_seed import limpar_seed_se_isolado


class TestAppLocal(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = {k: v for k, v in os.environ.items()
                if k not in ("ENVIRONMENT", "AMBIENTE", "EQ_PROVIDERS", "GROQ_API_KEY", "OPENCODE_API_KEY",
                             "GOOGLE_PLACES_API_KEY", "HABILITAR_GROQ", "HABILITAR_JEV", "HABILITAR_PLACES")}
        base.update(ENVIRONMENT="local", EQ_PROVIDERS="fake", EQ_CHROMA_LOCAL_DIR=self._pasta.name)
        self._env = mock.patch.dict(os.environ, base, clear=True)
        self._env.start()
        semente.semear()
        self.http = TestClient(criar_app_producao())

    def tearDown(self):
        self._env.stop()
        self._pasta.cleanup()
        limpar_seed_se_isolado()

    def _auth(self, conta):
        token = self.http.post("/dev/token", json={"conta": conta}).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    def test_duas_contas_entram_e_um_turno_completa_com_momento(self):
        a, b = self._auth("dev-1"), self._auth("dev-2")
        chat_a = self.http.get("/v1/chat/ativo", headers=a).json()["conversa"]["id"]
        chat_b = self.http.get("/v1/chat/ativo", headers=b).json()["conversa"]["id"]
        self.assertNotEqual(chat_a, chat_b)
        r = self.http.post(f"/v1/chats/{chat_a}/turnos", json={"mensagem": "Hoje passei a tarde lendo no parque."},
                           headers={**a, "Idempotency-Key": "k-e2e-1"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([e["tipo"] for e in r.json()["efeitos"]], ["momento_criado"])
        self.assertTrue(r.headers["x-debug-manifest-hash"])

    def test_isolamento_entre_as_contas_de_seed(self):
        a, b = self._auth("dev-1"), self._auth("dev-2")
        chat_b = self.http.get("/v1/chat/ativo", headers=b).json()["conversa"]["id"]
        r = self.http.post(f"/v1/chats/{chat_b}/turnos", json={"mensagem": "Tentando entrar no chat alheio hoje."},
                           headers={**a, "Idempotency-Key": "k-e2e-2"})
        self.assertEqual(r.status_code, 404)
        momentos_a = {m["id"] for m in self.http.get("/v1/momentos", headers=a).json()["itens"]}
        momentos_b = {m["id"] for m in self.http.get("/v1/momentos", headers=b).json()["itens"]}
        self.assertTrue(momentos_a and momentos_b)
        self.assertFalse(momentos_a & momentos_b)

    def test_openapi_acessivel_com_as_rotas_da_v1(self):
        caminhos = self.http.get("/openapi.json").json()["paths"]
        for rota in ("/v1/chat/ativo", "/v1/momentos", "/v1/apoio-proximo", "/v1/relatorios", "/v1/perfil/memorias"):
            self.assertIn(rota, caminhos)
        self.assertNotIn("/dev/token", caminhos)


class TestAppProducaoNaoTemModoLocal(unittest.TestCase):
    def test_producao_recusa_fake_e_nao_tem_token(self):
        with mock.patch.dict(os.environ, {"ENVIRONMENT": "producao", "EQ_PROVIDERS": "fake", "JWT_SECRET": "x"}):
            with self.assertRaises(RuntimeError):
                criar_app_producao()


if __name__ == "__main__":
    unittest.main()
