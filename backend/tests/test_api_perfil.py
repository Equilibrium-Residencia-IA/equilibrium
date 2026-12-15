"""Testes HTTP do Perfil, com `FakePerfilRepo` injetado (§3)."""

from __future__ import annotations

import unittest
from dataclasses import replace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from equilibrium.api.erros import registrar_handlers
from equilibrium.api.rotas_perfil import router
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import FakePerfilRepo


class FakePerfilRepoEstrito(FakePerfilRepo):
    """FakePerfilRepo com ID gerado e checagens de posse e revisão do contrato."""

    def criar(self, memoria):
        nova = replace(memoria, id=f"mem_{len(self.memorias) + 1}")
        self.memorias[nova.id] = nova
        return nova

    def _autorizada(self, usuario_id, memoria_id, revisao):
        atual = self.memorias.get(memoria_id)
        if atual is None or atual.usuario_id != usuario_id:
            raise NaoEncontrado("memória não encontrada")
        if atual.revisao != revisao:
            raise Conflito("revisão divergente")
        return atual

    def editar(self, usuario_id, memoria_id, revisao, campos):
        atual = self._autorizada(usuario_id, memoria_id, revisao)
        novo = replace(atual, **campos, revisao=revisao + 1)
        self.memorias[memoria_id] = novo
        return novo

    def arquivar(self, usuario_id, memoria_id, revisao):
        atual = self._autorizada(usuario_id, memoria_id, revisao)
        self.memorias[memoria_id] = replace(atual, estado="arquivado", revisao=revisao + 1)

    def excluir(self, usuario_id, memoria_id, revisao):
        self._autorizada(usuario_id, memoria_id, revisao)
        self.memorias.pop(memoria_id, None)


def _resolver(token: str) -> t.Contexto:
    return t.Contexto(usuario_id="u1", diario_id="d1", request_id="req-perfil")


class TestApiPerfil(unittest.TestCase):
    def setUp(self):
        self.repo = FakePerfilRepoEstrito()
        app = FastAPI()
        app.state.perfil_repo = self.repo
        app.state.resolver_identidade = _resolver
        registrar_handlers(app)
        app.include_router(router)
        self.client = TestClient(app)
        self.auth = {"Authorization": "Bearer token-u1"}

    def _criar(self, **campos) -> dict:
        corpo = {
            "tipo": "vinculo",
            "texto": "Clara é minha irmã.",
            "origem": "chat",
            **campos,
        }
        resposta = self.client.post("/v1/perfil/memorias", json=corpo, headers=self.auth)
        self.assertEqual(resposta.status_code, 201, resposta.text)
        return resposta.json()

    def _semear_outro_usuario(self) -> t.MemoriaPerfil:
        memoria = t.MemoriaPerfil(
            id="mem_u2", usuario_id="u2", tipo="vinculo",
            texto="Memória de outra conta", origem="edicao_direta",
        )
        self.repo.memorias[memoria.id] = memoria
        return memoria

    def test_criar_memoria(self):
        dados = self._criar(prioritario=True, chave_semantica="pessoa_clara")
        self.assertTrue(dados["id"])
        self.assertEqual(dados["usuario_id"], "u1")
        self.assertEqual(dados["estado"], "ativo")
        self.assertTrue(dados["prioritario"])
        self.assertEqual(dados["revisao"], 1)
        self.assertEqual(dados["chave_semantica"], "pessoa_clara")

        resposta = self.client.get("/v1/perfil/memorias", headers=self.auth)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual([m["id"] for m in resposta.json()["itens"]], [dados["id"]])

    def test_listar_filtra_por_estado(self):
        ativa = self._criar(texto="ativa")
        self.repo.memorias["mem_arq"] = t.MemoriaPerfil(
            id="mem_arq", usuario_id="u1", tipo="preferencia",
            texto="arquivada", origem="edicao_direta", estado="arquivado",
        )

        todas = self.client.get("/v1/perfil/memorias", headers=self.auth).json()["itens"]
        self.assertEqual({m["id"] for m in todas}, {ativa["id"], "mem_arq"})

        ativos = self.client.get(
            "/v1/perfil/memorias", params={"estado": "ativo"}, headers=self.auth
        ).json()["itens"]
        self.assertEqual([m["id"] for m in ativos], [ativa["id"]])

        arquivados = self.client.get(
            "/v1/perfil/memorias", params={"estado": "arquivado"}, headers=self.auth
        ).json()["itens"]
        self.assertEqual([m["id"] for m in arquivados], ["mem_arq"])

    def test_editar_memoria_e_conflito_de_revisao(self):
        criada = self._criar()
        resposta = self.client.patch(
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": criada["revisao"], "texto": "Texto corrigido", "prioritario": True},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        editada = resposta.json()
        self.assertEqual(editada["texto"], "Texto corrigido")
        self.assertTrue(editada["prioritario"])
        self.assertEqual(editada["revisao"], 2)

        antiga = self.client.patch(
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": 1, "texto": "revisão velha"},
            headers=self.auth,
        )
        self.assertEqual(antiga.status_code, 409)
        self.assertEqual(antiga.json()["codigo"], "conflito")
        self.assertEqual(antiga.json()["request_id"], "req-perfil")

    def test_arquivar_e_restaurar_por_patch(self):
        criada = self._criar()
        resposta = self.client.patch(
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": criada["revisao"], "estado": "arquivado"},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        self.assertEqual(resposta.json()["estado"], "arquivado")
        self.assertEqual(resposta.json()["revisao"], 2)

        ativos = self.client.get(
            "/v1/perfil/memorias", params={"estado": "ativo"}, headers=self.auth
        ).json()["itens"]
        self.assertEqual(ativos, [])

        restaurada = self.client.patch(
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": 2, "estado": "ativo"},
            headers=self.auth,
        )
        self.assertEqual(restaurada.status_code, 200, restaurada.text)
        self.assertEqual(restaurada.json()["estado"], "ativo")
        self.assertEqual(restaurada.json()["revisao"], 3)

        invalida = self.client.patch(
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": 3, "estado": "invalido"},
            headers=self.auth,
        )
        self.assertEqual(invalida.status_code, 422)
        self.assertEqual(self.repo.memorias[criada["id"]].estado, "ativo")
        self.assertEqual(self.repo.memorias[criada["id"]].revisao, 3)

    def test_excluir_memoria(self):
        criada = self._criar()
        obsoleta = self.client.request(
            "DELETE",
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": 99},
            headers=self.auth,
        )
        self.assertEqual(obsoleta.status_code, 409)
        self.assertIn(criada["id"], self.repo.memorias)

        resposta = self.client.request(
            "DELETE",
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": criada["revisao"]},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 204, resposta.text)
        self.assertEqual(self.repo.memorias, {})

        inexistente = self.client.request(
            "DELETE",
            f"/v1/perfil/memorias/{criada['id']}",
            json={"revisao": 1},
            headers=self.auth,
        )
        self.assertEqual(inexistente.status_code, 404)

    def test_memoria_de_outro_usuario_retorna_404(self):
        memoria = self._semear_outro_usuario()

        resposta = self.client.patch(
            f"/v1/perfil/memorias/{memoria.id}",
            json={"revisao": memoria.revisao, "texto": "invasão"},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json()["codigo"], "nao_encontrado")

        resposta = self.client.request(
            "DELETE",
            f"/v1/perfil/memorias/{memoria.id}",
            json={"revisao": memoria.revisao},
            headers=self.auth,
        )
        self.assertEqual(resposta.status_code, 404)
        self.assertIn(memoria.id, self.repo.memorias)

        itens = self.client.get("/v1/perfil/memorias", headers=self.auth).json()["itens"]
        self.assertEqual(itens, [])


if __name__ == "__main__":
    unittest.main()
