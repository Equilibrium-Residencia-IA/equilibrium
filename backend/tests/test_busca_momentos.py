"""B3.2 e B3.5 (§4, §5): busca semântica não vê Momento com ação incerta e não pede a coleção inteira."""

import tempfile
import unittest
from datetime import date

import chromadb

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.dominio import tipos as t

from test_momento_repo import _embed
from test_turno_assistente import Base, HOJE


def _momento(i, diario="dia_1"):
    return t.Momento(f"mom_{i:03d}", diario, 1, f"Resumo {i}", f"trecho {i}", "outro", False, None, date(2026, 12, 10),
                     0, "sem_rotulo")


class TestAcaoIncertaForaDaBusca(Base):
    def _acao(self, alvo, estado):
        self.acoes.acoes[f"a-{alvo}"] = t.Acao(id=f"a-{alvo}", usuario_id="usr_1", diario_id="dia_1", turno_id=None,
                                               dominio="momentos", operacao="atualizar", alvo_id=alvo, estado=estado)

    def _busca(self):
        self.montar([[("buscar_momentos", {"consulta": "consulta médica"})], "Achei."])
        for i in (1, 2, 3):
            self.momentos.criar(t.Momento(f"mom_{i}", "dia_1", 1, f"Consulta médica {i}", "t", "corpo_saude", False,
                                          HOJE, HOJE, HOJE.toordinal(), "sem_rotulo"))
        return self

    def test_momento_com_acao_incerta_ou_pendente_nao_aparece(self):
        self._busca()
        self._acao("mom_2", "incerto")
        self._acao("mom_3", "pendente")
        self.turno("Quando foi minha última consulta médica?")
        resultado = self.modelo.chamadas[1][-1].content
        self.assertIn("mom_1", resultado)
        self.assertNotIn("mom_2", resultado)
        self.assertNotIn("mom_3", resultado)

    def test_acao_confirmada_ou_descartada_nao_esconde(self):
        self._busca()
        self._acao("mom_2", "confirmado")
        self._acao("mom_3", "descartada")
        self.turno("Quando foi minha última consulta médica?")
        resultado = self.modelo.chamadas[1][-1].content
        self.assertTrue(all(f"mom_{i}" in resultado for i in (1, 2, 3)))


class TestBuscaLimitada(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        colecao = chromadb.PersistentClient(path=self._pasta.name).get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"})
        self.pedidos = []
        consulta = colecao.query

        def espiar(**kw):
            self.pedidos.append(kw["n_results"])
            return consulta(**kw)

        colecao.query = espiar
        self.repo = MomentoRepoChroma(colecao=colecao, embed=_embed)
        for i in range(60):
            self.repo.criar(_momento(i))

    def tearDown(self):
        self._pasta.cleanup()

    def test_nao_pede_a_colecao_inteira(self):
        achados = self.repo.buscar_semantico("dia_1", "resumo")
        self.assertEqual(self.pedidos, [20])
        self.assertEqual(len(achados), 20)

    def test_limite_configuravel_por_ambiente(self):
        import os
        os.environ["BUSCA_N_RESULTADOS"] = "7"
        try:
            self.assertEqual(len(self.repo.buscar_semantico("dia_1", "resumo")), 7)
        finally:
            del os.environ["BUSCA_N_RESULTADOS"]

    def test_colecao_menor_que_o_limite(self):
        outro = MomentoRepoChroma(colecao=chromadb.EphemeralClient().get_or_create_collection(f"m{id(self)}"),
                                  embed=_embed)
        outro.criar(_momento(1))
        self.assertEqual(len(outro.buscar_semantico("dia_1", "resumo")), 1)


if __name__ == "__main__":
    unittest.main()
