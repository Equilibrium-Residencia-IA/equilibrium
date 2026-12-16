"""Aceite dos Termos (decisão 10a, §6): API com repositório em memória e repositório PostgreSQL."""

from __future__ import annotations

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.bordas.postgres.consentimentos import ConsentimentoRepoPostgres
from equilibrium.dominio import consentimentos as c
from equilibrium.dominio import tipos as t

AMBAS = list(c.FINALIDADES)
_CONTEXTOS = {
    "token-a": t.Contexto(usuario_id="u-a", diario_id="d-a", request_id="req-a"),
    "token-b": t.Contexto(usuario_id="u-b", diario_id="d-b", request_id="req-b"),
}


def _resolver(token: str) -> t.Contexto:
    if token not in _CONTEXTOS:
        raise NaoAutorizado("Sessão inválida")
    return _CONTEXTOS[token]


class AuditoriaEspia:
    def __init__(self) -> None:
        self.eventos: list[tuple] = []

    def registrar(self, usuario_id, acao, recurso_tipo, recurso_id, resultado, request_id):
        self.eventos.append((usuario_id, acao, recurso_tipo, recurso_id, resultado, request_id))


def h(conta: str = "a") -> dict:
    return {"Authorization": f"Bearer token-{conta}"}


class TestApiConsentimentos(unittest.TestCase):
    def setUp(self):
        self.repo = c.FakeConsentimentoRepo()
        self.auditoria = AuditoriaEspia()
        self.http = TestClient(criar_app(resolver=_resolver, consentimento_repo=self.repo, auditoria=self.auditoria),
                               raise_server_exceptions=False)
        self.versao = c.versao_vigente()

    def aceitar(self, finalidades=None, conta="a", versao=None):
        return self.http.post("/v1/me/consentimentos", headers=h(conta),
                              json={"versao": versao or self.versao, "finalidades": finalidades or AMBAS})

    def test_conta_nova_nao_tem_consentimento_completo(self):
        r = self.http.get("/v1/me/consentimentos", headers=h())
        self.assertEqual(r.status_code, 200, r.text)
        corpo = r.json()
        self.assertEqual(corpo["versao_vigente"], self.versao)
        self.assertEqual(corpo["finalidades_exigidas"], AMBAS)
        self.assertEqual(corpo["itens"], [])
        self.assertFalse(corpo["completo"])

    def test_aceitar_as_duas_finalidades_completa(self):
        r = self.aceitar()
        self.assertEqual(r.status_code, 200, r.text)
        corpo = r.json()
        self.assertTrue(corpo["completo"])
        self.assertEqual(sorted(i["finalidade"] for i in corpo["itens"]), sorted(AMBAS))
        self.assertTrue(all(i["versao"] == self.versao and i["aceito_em"] for i in corpo["itens"]))
        self.assertTrue(self.http.get("/v1/me/consentimentos", headers=h()).json()["completo"])

    def test_cada_finalidade_e_separada(self):
        corpo = self.aceitar([c.TERMOS_E_PRIVACIDADE]).json()
        self.assertFalse(corpo["completo"])
        self.assertEqual([i["finalidade"] for i in corpo["itens"]], [c.TERMOS_E_PRIVACIDADE])
        self.assertTrue(self.aceitar([c.DADOS_DE_SAUDE]).json()["completo"])

    def test_aceitar_de_novo_e_inofensivo_e_nao_muda_a_data(self):
        primeiro = {i["finalidade"]: i["aceito_em"] for i in self.aceitar().json()["itens"]}
        segundo = {i["finalidade"]: i["aceito_em"] for i in self.aceitar().json()["itens"]}
        self.assertEqual(primeiro, segundo)
        self.assertEqual(len(self.repo.listar("u-a")), 2)

    def test_finalidade_repetida_no_mesmo_pedido_conta_uma_vez(self):
        r = self.aceitar([c.DADOS_DE_SAUDE, c.DADOS_DE_SAUDE])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["itens"]), 1)

    def test_versao_que_nao_e_a_vigente_devolve_422(self):
        r = self.aceitar(versao="termos-antigo")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["codigo"], "versao_desatualizada")
        self.assertEqual(self.repo.listar("u-a"), [])

    def test_finalidade_desconhecida_devolve_422_e_nao_grava_nada(self):
        r = self.aceitar([c.DADOS_DE_SAUDE, "marketing"])
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["codigo"], "finalidade_invalida")
        self.assertEqual(self.repo.listar("u-a"), [])

    def test_corpo_vazio_ou_sem_finalidades_devolve_422(self):
        for corpo in ({}, {"versao": self.versao}, {"versao": self.versao, "finalidades": []}):
            with self.subTest(corpo=corpo):
                r = self.http.post("/v1/me/consentimentos", headers=h(), json=corpo)
                self.assertEqual(r.status_code, 422)

    def test_aceite_de_versao_anterior_nao_completa_a_vigente(self):
        self.repo.aceitar("u-a", "termos-v0", AMBAS, None)
        corpo = self.http.get("/v1/me/consentimentos", headers=h()).json()
        self.assertFalse(corpo["completo"])
        self.assertEqual(corpo["itens"], [])

    def test_nova_versao_exige_novo_aceite(self):
        self.assertTrue(self.aceitar().json()["completo"])
        with patch.dict(os.environ, {"TERMOS_VERSAO": "termos-v2"}):
            self.assertFalse(self.http.get("/v1/me/consentimentos", headers=h()).json()["completo"])
            self.assertEqual(self.aceitar(versao="termos-v1").status_code, 422)
            self.assertTrue(self.aceitar(versao="termos-v2").json()["completo"])

    def test_uma_conta_nao_ve_nem_altera_o_consentimento_da_outra(self):
        self.aceitar(conta="a")
        self.assertFalse(self.http.get("/v1/me/consentimentos", headers=h("b")).json()["completo"])
        r = self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}", headers=h("b"))
        self.assertEqual(r.status_code, 404)
        self.assertTrue(self.http.get("/v1/me/consentimentos", headers=h("a")).json()["completo"])

    def test_revogar_retira_o_consentimento(self):
        self.aceitar()
        r = self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}", headers=h())
        self.assertEqual(r.status_code, 200, r.text)
        corpo = r.json()
        self.assertFalse(corpo["completo"])
        self.assertEqual([i["finalidade"] for i in corpo["itens"]], [c.TERMOS_E_PRIVACIDADE])
        self.assertEqual(self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}", headers=h()).status_code, 404)

    def test_revogar_finalidade_desconhecida_devolve_404(self):
        self.assertEqual(self.http.delete("/v1/me/consentimentos/marketing", headers=h()).status_code, 404)

    def test_exige_sessao(self):
        self.assertEqual(self.http.get("/v1/me/consentimentos").status_code, 401)
        self.assertEqual(self.http.post("/v1/me/consentimentos", json={"versao": self.versao, "finalidades": AMBAS}).status_code, 401)
        self.assertEqual(self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}").status_code, 401)

    def test_auditoria_registra_aceite_e_revogacao_sem_conteudo(self):
        self.aceitar()
        self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}", headers=h())
        self.http.delete(f"/v1/me/consentimentos/{c.DADOS_DE_SAUDE}", headers=h())  # 404: também fica registrado
        acoes = [(e[1], e[2], e[4]) for e in self.auditoria.eventos]
        self.assertEqual(acoes, [("consentimento.aceitar", "consentimento", "ok"),
                                 ("consentimento.revogar", "consentimento", "ok"),
                                 ("consentimento.revogar", "consentimento", "nao_encontrado")])
        self.assertTrue(all(e[0] == "u-a" for e in self.auditoria.eventos))
        self.assertTrue(all(e[5] for e in self.auditoria.eventos))  # request_id sempre presente

    def test_rotas_aparecem_no_openapi(self):
        paths = self.http.get("/openapi.json").json()["paths"]
        self.assertIn("get", paths["/v1/me/consentimentos"])
        self.assertIn("post", paths["/v1/me/consentimentos"])
        self.assertIn("delete", paths["/v1/me/consentimentos/{finalidade}"])


class TestRepoPostgres(unittest.TestCase):
    """Exige PostgreSQL com as migrações aplicadas (rode por `backend/scripts/testar.py`)."""

    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as con:
            self.usuario = str(con.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                                           (self.externo,)).fetchone()[0])
        self.addCleanup(self._apagar)
        self.repo = ConsentimentoRepoPostgres()

    def _apagar(self):
        with conectar() as con:
            con.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def test_aceitar_listar_e_idempotencia(self):
        self.repo.aceitar(self.usuario, "termos-v1", AMBAS, "req-1")
        antes = {i.finalidade: i.aceito_em for i in self.repo.listar(self.usuario)}
        self.assertEqual(sorted(antes), sorted(AMBAS))
        self.repo.aceitar(self.usuario, "termos-v1", AMBAS, "req-2")
        depois = {i.finalidade: i.aceito_em for i in self.repo.listar(self.usuario)}
        self.assertEqual(antes, depois)  # aceite ativo repetido não muda a data
        self.assertTrue(all(isinstance(d, datetime) and d.tzinfo is not None for d in depois.values()))

    def test_revogar_e_reaceitar_reativa_com_nova_data(self):
        self.repo.aceitar(self.usuario, "termos-v1", [c.DADOS_DE_SAUDE], "req-1")
        original = self.repo.listar(self.usuario)[0].aceito_em
        self.assertTrue(self.repo.revogar(self.usuario, c.DADOS_DE_SAUDE, "termos-v1"))
        self.assertFalse(self.repo.revogar(self.usuario, c.DADOS_DE_SAUDE, "termos-v1"))
        self.assertEqual(self.repo.listar(self.usuario), [])
        self.repo.aceitar(self.usuario, "termos-v1", [c.DADOS_DE_SAUDE], "req-3")
        reativado = self.repo.listar(self.usuario)
        self.assertEqual(len(reativado), 1)
        self.assertGreaterEqual(reativado[0].aceito_em, original)

    def test_versoes_diferentes_convivem(self):
        self.repo.aceitar(self.usuario, "termos-v1", AMBAS, None)
        self.repo.aceitar(self.usuario, "termos-v2", [c.TERMOS_E_PRIVACIDADE], None)
        itens = self.repo.listar(self.usuario)
        self.assertTrue(c.completo(itens, "termos-v1"))
        self.assertFalse(c.completo(itens, "termos-v2"))

    def test_finalidade_fora_da_lista_e_recusada_pelo_banco(self):
        with self.assertRaises(Exception):
            self.repo.aceitar(self.usuario, "termos-v1", ["marketing"], None)

    def test_excluir_a_conta_apaga_o_consentimento(self):
        self.repo.aceitar(self.usuario, "termos-v1", AMBAS, None)
        self._apagar()
        with conectar() as con:
            n = con.execute("SELECT count(*) FROM consentimentos WHERE usuario_id = %s", (self.usuario,)).fetchone()[0]
        self.assertEqual(n, 0)


class TestDominio(unittest.TestCase):
    def test_completo_exige_as_duas_finalidades_da_versao(self):
        agora = datetime.now(timezone.utc)
        itens = [c.Consentimento(c.TERMOS_E_PRIVACIDADE, "termos-v1", agora)]
        self.assertFalse(c.completo(itens, "termos-v1"))
        itens.append(c.Consentimento(c.DADOS_DE_SAUDE, "termos-v1", agora))
        self.assertTrue(c.completo(itens, "termos-v1"))
        self.assertFalse(c.completo(itens, "termos-v2"))


if __name__ == "__main__":
    unittest.main()
