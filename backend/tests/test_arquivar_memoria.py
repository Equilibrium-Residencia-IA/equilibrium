"""B3.1 (§1, #14): arquivar e restaurar memória pela API; arquivada sai do contexto automático."""

import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import tipos as t

AUTH = {"Authorization": "Bearer x"}


class TestArquivarMemoria(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (self.usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (self.usuario,)).fetchone()[0])
        self.repo = PerfilRepoPostgres()
        app = criar_app(perfil_repo=self.repo,
                        resolver=lambda _tk: t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="r"))
        self.http = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def _criar(self, texto="Clara é minha irmã.", chave=None):
        return self.http.post("/v1/perfil/memorias", headers=AUTH, json={
            "tipo": "vinculo", "texto": texto, "origem": "chat", "chave_semantica": chave}).json()

    def test_arquivar_tira_do_contexto_e_restaurar_devolve(self):
        m = self._criar()
        r = self.http.patch(f"/v1/perfil/memorias/{m['id']}", headers=AUTH, json={"revisao": m["revisao"], "estado": "arquivado"})
        self.assertEqual((r.status_code, r.json()["estado"], r.json()["revisao"]), (200, "arquivado", m["revisao"] + 1), r.text)
        self.assertEqual(self.repo.listar(self.usuario, "ativo"), [])  # o contexto automático lê só ativas
        self.assertEqual(len(self.http.get("/v1/perfil/memorias?estado=arquivado", headers=AUTH).json()["itens"]), 1)
        r2 = self.http.patch(f"/v1/perfil/memorias/{m['id']}", headers=AUTH, json={"revisao": r.json()["revisao"], "estado": "ativo"})
        self.assertEqual((r2.status_code, r2.json()["estado"]), (200, "ativo"), r2.text)
        self.assertEqual(len(self.repo.listar(self.usuario, "ativo")), 1)

    def test_revisao_antiga_ao_arquivar_da_409(self):
        m = self._criar()
        r = self.http.patch(f"/v1/perfil/memorias/{m['id']}", headers=AUTH, json={"revisao": 99, "estado": "arquivado"})
        self.assertEqual(r.status_code, 409)

    def test_restaurar_com_chave_ja_ativa_da_409_sem_perder_a_arquivada(self):
        antiga = self._criar("Mora em Recife.", "cidade")
        self.http.patch(f"/v1/perfil/memorias/{antiga['id']}", headers=AUTH, json={"revisao": 1, "estado": "arquivado"})
        self._criar("Mora em Olinda.", "cidade")  # a chave ficou livre quando a antiga foi arquivada
        r = self.http.patch(f"/v1/perfil/memorias/{antiga['id']}", headers=AUTH, json={"revisao": 2, "estado": "ativo"})
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.repo.listar(self.usuario, "arquivado")[0].texto, "Mora em Recife.")

    def test_estado_invalido_e_422(self):
        m = self._criar()
        r = self.http.patch(f"/v1/perfil/memorias/{m['id']}", headers=AUTH, json={"revisao": 1, "estado": "apagado"})
        self.assertEqual(r.status_code, 422)

    def test_outra_conta_recebe_404(self):
        m = self._criar()
        outro = TestClient(criar_app(perfil_repo=self.repo, resolver=lambda _tk: t.Contexto(
            usuario_id=str(uuid4()), diario_id=str(uuid4()), request_id="r")), raise_server_exceptions=False)
        r = outro.patch(f"/v1/perfil/memorias/{m['id']}", headers=AUTH, json={"revisao": 1, "estado": "arquivado"})
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
