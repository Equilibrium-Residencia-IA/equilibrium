"""D.5 / item 48: /openapi.json cobre as rotas da §3 e documenta o formato de erro com exemplo."""

import unittest

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app

ROTAS = {
    ("get", "/v1/me"), ("get", "/v1/chat/ativo"), ("post", "/v1/chat/ativo"),
    ("get", "/v1/chats/{conversa_id}/mensagens"), ("post", "/v1/chats/{conversa_id}/turnos"),
    ("post", "/v1/apoio-proximo"),
    ("get", "/v1/momentos"), ("get", "/v1/momentos/{id}"), ("patch", "/v1/momentos/{id}"),
    ("delete", "/v1/momentos/{id}"),
    ("get", "/v1/perfil/memorias"), ("patch", "/v1/perfil/memorias/{id}"), ("delete", "/v1/perfil/memorias/{id}"),
    ("get", "/v1/perfil/onboarding"), ("put", "/v1/perfil/onboarding"),
    ("post", "/v1/acoes/{acao_id}/desfazer"),
    ("post", "/v1/relatorios"), ("get", "/v1/relatorios"), ("get", "/v1/relatorios/{relatorio_id}"),
}


class TestOpenApi(unittest.TestCase):
    def setUp(self):
        self.doc = TestClient(criar_app()).get("/openapi.json").json()

    def test_cobre_as_rotas_da_secao_3(self):
        publicadas = {(m, p) for p, ops in self.doc["paths"].items() for m in ops}
        self.assertEqual(sorted(ROTAS - publicadas), [])

    def test_erro_padrao_documentado_com_exemplo(self):
        erro = self.doc["components"]["schemas"]["Erro"]
        self.assertEqual(set(erro["required"]), {"codigo", "mensagem", "request_id"})
        self.assertIn("example", erro)
        operacao = self.doc["paths"]["/v1/momentos/{id}"]["get"]
        for status in ("401", "404", "422", "503"):
            self.assertIn(status, operacao["responses"], status)
            self.assertEqual(operacao["responses"][status]["content"]["application/json"]["schema"],
                             {"$ref": "#/components/schemas/Erro"})

    def test_rotas_com_chave_documentam_409_e_429_so_onde_existem(self):
        turnos = self.doc["paths"]["/v1/chats/{conversa_id}/turnos"]["post"]["responses"]
        self.assertIn("409", turnos)
        self.assertNotIn("429", turnos)
        self.assertIn("429", self.doc["paths"]["/v1/apoio-proximo"]["post"]["responses"])

    def test_nenhuma_rota_de_dev_no_schema(self):
        self.assertFalse([p for p in self.doc["paths"] if "dev" in p])


if __name__ == "__main__":
    unittest.main()
