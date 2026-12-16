"""B2.5: `/ready/chat` e `/ready/relatorios` por função, com ChromaDB; `/ready` geral continua igual."""

import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api import rotas_saude
from equilibrium.dominio import fakes


class Chroma:
    def __init__(self, ok=True):
        self.ok = ok

    def verificar(self):
        if not self.ok:
            raise ConnectionError("chroma:8000 recusou")


def cliente(momentos):
    app = FastAPI()
    app.state.momento_repo = momentos
    app.include_router(rotas_saude.router)
    return TestClient(app)


def sondas(postgres=True, rabbitmq=True):
    return (patch.object(rotas_saude, "_postgres_ok", return_value=postgres),
            patch.object(rotas_saude, "_rabbitmq_ok", return_value=rabbitmq))


class TestProntidaoPorFuncao(unittest.TestCase):
    def get(self, rota, momentos=None, **estado):
        pg, rb = sondas(**estado)
        with pg, rb:
            return cliente(Chroma() if momentos is None else momentos).get(rota)

    def test_broker_fora_chat_ok_e_relatorios_degradado(self):
        chat = self.get("/ready/chat", rabbitmq=False)
        rel = self.get("/ready/relatorios", rabbitmq=False)
        self.assertEqual((chat.status_code, chat.json()["status"]), (200, "ok"))
        self.assertEqual((rel.status_code, rel.json()["status"]), (503, "degradado"))
        self.assertEqual(rel.json()["dependencies"]["rabbitmq"], "falha")
        self.assertNotIn("rabbitmq", chat.json()["dependencies"])

    def test_chroma_fora_derruba_chat_e_relatorios_sem_vazar_detalhe(self):
        for rota in ("/ready/chat", "/ready/relatorios"):
            r = self.get(rota, momentos=Chroma(ok=False))
            self.assertEqual((r.status_code, r.json()["status"]), (503, "degradado"), rota)
            self.assertEqual(r.json()["dependencies"]["chroma"], "falha")
            self.assertNotIn("recusou", r.text)

    def test_postgres_fora_derruba_as_duas(self):
        for rota in ("/ready/chat", "/ready/relatorios"):
            self.assertEqual(self.get(rota, postgres=False).status_code, 503)

    def test_tudo_ok(self):
        r = self.get("/ready/relatorios")
        self.assertEqual(r.json(), {"funcao": "relatorios", "status": "ok",
                                    "dependencies": {"postgres": "ok", "chroma": "ok", "rabbitmq": "ok"}})

    def test_repo_sem_verificar_conta_como_ok_e_sem_repo_como_falha(self):
        self.assertEqual(self.get("/ready/chat", momentos=fakes.FakeMomentoRepo()).status_code, 200)
        self.assertEqual(self.get("/ready/chat", momentos=False).status_code, 503)
        pg, rb = sondas()
        app = FastAPI()
        app.include_router(rotas_saude.router)  # sem momento_repo no estado
        with pg, rb:
            self.assertEqual(TestClient(app).get("/ready/chat").status_code, 503)


if __name__ == "__main__":
    unittest.main()
