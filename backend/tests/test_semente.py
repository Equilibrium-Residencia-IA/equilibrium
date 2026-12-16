"""D.2: seed de 2 contas sintéticas, idempotente, com isolamento entre elas (base do REQ-05 no modo local)."""

import tempfile
import unittest

import chromadb

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.modo_local import semente
from equilibrium.modo_local.provedores_falsos import embed_local

from limpeza_seed import limpar_seed_se_isolado


class TestSemente(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        colecao = chromadb.PersistentClient(path=self._pasta.name).get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"})
        self.momentos = MomentoRepoChroma(colecao=colecao, embed=embed_local)

    def tearDown(self):
        self._pasta.cleanup()
        limpar_seed_se_isolado()

    def _contagens(self, conta):
        usuario = semente.usuario_da_conta(conta)
        with conectar() as c:
            diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (usuario,)).fetchone()[0])
            memorias = c.execute("SELECT count(*) FROM memorias_perfil WHERE usuario_id = %s", (usuario,)).fetchone()[0]
            mensagens = c.execute("SELECT count(*) FROM mensagens m JOIN conversas v ON v.id = m.conversa_id"
                                  " WHERE v.usuario_id = %s", (usuario,)).fetchone()[0]
            relatorios = c.execute("SELECT count(*) FROM jobs_relatorio WHERE diario_id = %s", (diario,)).fetchone()[0]
        return {"momentos": len(self.momentos.listar(diario).itens), "memorias": memorias,
                "mensagens": mensagens, "relatorios": relatorios}, usuario, diario

    def test_cria_dados_de_exemplo_e_e_idempotente(self):
        semente.semear(self.momentos)
        antes = {c: self._contagens(c)[0] for c in semente.CONTAS}
        for conta, n in antes.items():
            self.assertGreaterEqual(n["momentos"], 3, conta)
            self.assertGreaterEqual(n["memorias"], 2, conta)
            self.assertGreaterEqual(n["mensagens"], 2, conta)
            self.assertEqual(n["relatorios"], 1, conta)
        semente.semear(self.momentos)
        self.assertEqual(antes, {c: self._contagens(c)[0] for c in semente.CONTAS})

    def test_cada_conta_ve_so_os_seus_dados(self):
        semente.semear(self.momentos)
        _, u1, d1 = self._contagens("dev-1")
        _, u2, d2 = self._contagens("dev-2")
        ids1 = {m.id for m in self.momentos.listar(d1).itens}
        ids2 = {m.id for m in self.momentos.listar(d2).itens}
        self.assertFalse(ids1 & ids2)
        self.assertIsNone(self.momentos.obter(d1, next(iter(ids2))))
        textos1 = {m.texto for m in PerfilRepoPostgres().listar(u1)}
        textos2 = {m.texto for m in PerfilRepoPostgres().listar(u2)}
        self.assertFalse(textos1 & textos2)
        self.assertNotEqual(ChatRepoPostgres().obter_ativa(u1).id, ChatRepoPostgres().obter_ativa(u2).id)


if __name__ == "__main__":
    unittest.main()
