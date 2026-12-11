"""Testes de integração do `PerfilRepoPostgres` contra o PostgreSQL real."""

import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import tipos as t


class TestPerfilRepoPostgres(unittest.TestCase):
    """Cada teste usa usuários novos (id_externo com uuid) e limpa no tearDown."""

    def setUp(self):
        self.id_externos: list[str] = []
        self.usuario_id = self._novo_usuario()
        self.outro_usuario_id = self._novo_usuario()
        self.repo = PerfilRepoPostgres()

    def _novo_usuario(self) -> str:
        id_externo = f"teste-{uuid4().hex}"
        self.id_externos.append(id_externo)
        with conectar() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo)"
                    " VALUES ('teste', %s) RETURNING id",
                    (id_externo,),
                ).fetchone()
        return str(linha[0])

    def tearDown(self):
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "DELETE FROM usuarios WHERE id_externo = ANY(%s)", (self.id_externos,)
                )

    def _memoria(self, usuario_id: str | None = None, **campos) -> t.MemoriaPerfil:
        dados = {
            "tipo": "vinculo",
            "texto": "Clara é minha irmã e é importante para mim.",
            "origem": "chat",
            "declarado_em": date(2026, 12, 10),
        }
        dados.update(campos)
        return t.MemoriaPerfil(id="", usuario_id=usuario_id or self.usuario_id, **dados)

    def test_criar_persiste_com_id_revisao_e_data(self):
        criada = self.repo.criar(self._memoria(prioritario=True))
        self.assertTrue(criada.id)
        self.assertEqual(criada.usuario_id, self.usuario_id)
        self.assertEqual(criada.estado, "ativo")
        self.assertTrue(criada.prioritario)
        self.assertEqual(criada.revisao, 1)
        self.assertEqual(criada.atualizado_em, date.today())
        self.assertEqual(criada.declarado_em, date(2026, 12, 10))

        lidas = self.repo.listar(self.usuario_id, None)
        self.assertEqual([m.id for m in lidas], [criada.id])
        self.assertEqual(lidas[0], criada)

    def test_listar_filtra_por_estado_e_por_usuario(self):
        ativa = self.repo.criar(self._memoria(texto="primeira"))
        arquivada = self.repo.criar(self._memoria(texto="segunda", estado="arquivado"))
        self.repo.criar(self._memoria(usuario_id=self.outro_usuario_id, texto="de outro"))

        todas = self.repo.listar(self.usuario_id, None)
        self.assertEqual({m.id for m in todas}, {ativa.id, arquivada.id})
        self.assertEqual([m.id for m in self.repo.listar(self.usuario_id, "ativo")], [ativa.id])
        self.assertEqual(
            [m.id for m in self.repo.listar(self.usuario_id, "arquivado")], [arquivada.id]
        )
        self.assertEqual(
            [m.usuario_id for m in self.repo.listar(self.outro_usuario_id, None)],
            [self.outro_usuario_id],
        )

    def test_editar_atualiza_campos_e_incrementa_revisao(self):
        criada = self.repo.criar(self._memoria())
        editada = self.repo.editar(
            self.usuario_id,
            criada.id,
            criada.revisao,
            {"texto": "Clara é minha irmã.", "prioritario": True},
        )
        self.assertEqual(editada.texto, "Clara é minha irmã.")
        self.assertTrue(editada.prioritario)
        self.assertEqual(editada.revisao, 2)
        self.assertEqual(editada.atualizado_em, date.today())
        self.assertEqual(editada.tipo, criada.tipo)
        self.assertEqual(self.repo.listar(self.usuario_id, None)[0], editada)

        with self.assertRaises(Conflito):
            self.repo.editar(self.usuario_id, criada.id, 1, {"texto": "antiga"})

    def test_editar_de_outro_usuario_nao_encontra(self):
        criada = self.repo.criar(self._memoria())
        with self.assertRaises(NaoEncontrado):
            self.repo.editar(self.outro_usuario_id, criada.id, criada.revisao, {"texto": "x"})
        with self.assertRaises(NaoEncontrado):
            self.repo.editar(self.usuario_id, str(uuid4()), 1, {"texto": "x"})

    def test_chave_semantica_ativa_unica(self):
        self.repo.criar(self._memoria(chave_semantica="pessoa_clara"))
        with self.assertRaises(Conflito):
            self.repo.criar(self._memoria(chave_semantica="pessoa_clara"))

        outra = self.repo.criar(self._memoria(texto="Outra memória", chave_semantica="outra"))
        with self.assertRaises(Conflito):
            self.repo.editar(
                self.usuario_id, outra.id, outra.revisao, {"chave_semantica": "pessoa_clara"}
            )

    def test_arquivar_e_conflito_de_revisao(self):
        criada = self.repo.criar(self._memoria())
        self.assertIsNone(self.repo.arquivar(self.usuario_id, criada.id, criada.revisao))

        arquivadas = self.repo.listar(self.usuario_id, "arquivado")
        self.assertEqual(len(arquivadas), 1)
        self.assertEqual(arquivadas[0].id, criada.id)
        self.assertEqual(arquivadas[0].revisao, 2)
        self.assertEqual(self.repo.listar(self.usuario_id, "ativo"), [])

        with self.assertRaises(Conflito):
            self.repo.arquivar(self.usuario_id, criada.id, 1)
        with self.assertRaises(NaoEncontrado):
            self.repo.arquivar(self.outro_usuario_id, criada.id, 2)

    def test_excluir_remove_item(self):
        criada = self.repo.criar(self._memoria())
        self.assertIsNone(self.repo.excluir(self.usuario_id, criada.id, criada.revisao))
        self.assertEqual(self.repo.listar(self.usuario_id, None), [])

        with self.assertRaises(NaoEncontrado):
            self.repo.excluir(self.usuario_id, criada.id, 1)
        with self.assertRaises(NaoEncontrado):
            self.repo.excluir(self.usuario_id, str(uuid4()), 1)

        outra = self.repo.criar(self._memoria())
        with self.assertRaises(Conflito):
            self.repo.excluir(self.usuario_id, outra.id, outra.revisao + 1)
        with self.assertRaises(NaoEncontrado):
            self.repo.excluir(self.outro_usuario_id, outra.id, outra.revisao)


if __name__ == "__main__":
    unittest.main()
