"""RAG de referências (A.2): fatiamento Markdown, índice versionado, validação e ponteiro.

Usa o corpus real de rag/docs e um embedder determinístico (saco de palavras), sem baixar
o modelo de embedding. Chroma roda numa pasta temporária.
"""

import hashlib
import json
import math
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

import chromadb

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.dominio import fakes
from equilibrium.dominio.tipos import Contexto
from equilibrium.integracoes import referencias as R

DIMENSOES = 4096


def embed_falso(textos):
    vetores = []
    for texto in textos:
        v = [0.0] * DIMENSOES
        v[0] = 0.1  # viés: textos sem palavras em comum ficam com similaridade baixa, não indefinida
        for palavra in re.findall(r"\w{3,}", texto.casefold()):
            v[1 + int(hashlib.md5(palavra.encode()).hexdigest(), 16) % (DIMENSOES - 1)] += 1.0
        norma = math.sqrt(sum(x * x for x in v))
        vetores.append([x / norma for x in v])
    return vetores


class TestFatiamento(unittest.TestCase):
    def test_secoes_sem_marcadores_e_sem_bibliografia(self):
        md = (
            "<!-- page: 1 -->\n# **Título do Artigo**1\n\n## **Método**\n\n### Participantes\n\n"
            + "Participaram cem pessoas adultas de três cidades diferentes do estado. " * 3
            + "\n\n<!-- page: 2 -->\n\n## Resultados\n\n"
            + "Os resultados indicaram consistência interna adequada para os fatores avaliados. " * 2
            + "\n\n## **Referências**\n\nSilva, A. (2010). Um artigo qualquer que não deve ser indexado.\n"
        )
        trechos = R.fatiar_markdown(md)
        self.assertEqual([s for s, _ in trechos], ["Método › Participantes", "Resultados"])
        self.assertFalse(any("<!--" in t or "Silva, A." in t for _, t in trechos))

    def test_paragrafo_longo_respeita_o_tamanho_do_chunk(self):
        md = "# T\n\n## Seção\n\n" + "Uma frase razoavelmente comprida sobre emoções e estresse. " * 40
        trechos = R.fatiar_markdown(md)
        self.assertGreater(len(trechos), 1)
        self.assertTrue(all(len(t) <= R.CHUNK_SIZE for _, t in trechos))

    def test_corpus_real_inteiro_entra_com_fonte_secao_e_limitacao(self):
        versao, trechos = R.ler_corpus()
        fontes = R.carregar_manifesto()
        self.assertEqual({t.arquivo for t in trechos}, {p.name for p in R.CORPUS_DIR.glob("*.md")})
        self.assertEqual({t.fonte_id for t in trechos}, {f["id"] for f in fontes.values()})
        self.assertTrue(all(t.secao and t.limitacao and t.titulo for t in trechos))
        self.assertRegex(versao, r"^[0-9a-f]{12}$")

    def test_markdown_sem_manifesto_bloqueia_a_construcao(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            pasta = Path(pasta)
            (pasta / "novo.md").write_text("# Novo\n\ntexto", encoding="utf-8")
            manifesto = pasta / "fontes.json"
            manifesto.write_text(json.dumps({"fontes": {}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sem entrada"):
                R.ler_corpus(pasta, manifesto)


class TestIndiceVersionado(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        pasta = Path(self._tmp.name)
        self.cliente = chromadb.PersistentClient(path=str(pasta / "chroma"))
        self.ponteiro = R.Ponteiro(pasta / "referencias_ativo.json")
        self.indexador = R.Indexador(self.cliente, embed_falso, self.ponteiro)
        self.indice = R.IndiceReferencias(self.cliente, embed_falso, self.ponteiro, min_score=0.2)

    def tearDown(self):
        del self.cliente
        self._tmp.cleanup()

    def test_sem_indice_ativo_a_leitura_fica_indisponivel(self):
        self.assertEqual(self.indice.buscar("estresse"), ("indisponivel", []))

    def test_construir_nao_ativa_e_ativacao_so_depois_da_validacao(self):
        nome, trechos = self.indexador.construir()
        self.assertTrue(nome.startswith("referencias_"))
        self.assertIsNone(self.ponteiro.ativa())
        self.assertEqual(self.indexador.validar(nome, trechos), [])

        nome, problemas = self.indexador.construir_validar_ativar()
        self.assertEqual(problemas, [])
        self.assertEqual(self.ponteiro.ativa(), nome)

    def test_busca_cita_fonte_secao_e_limitacao(self):
        self.indexador.construir_validar_ativar()
        status, trechos = self.indice.buscar("como lidar com o estresse e pensamentos difíceis")
        self.assertEqual(status, "ok")
        self.assertIn("OPAS_ESTRESSE", {t.fonte_id for t in trechos})
        primeiro = trechos[0]
        self.assertTrue(primeiro.titulo and primeiro.secao and primeiro.limitacao and primeiro.versao_corpus)

    def test_pergunta_sem_relacao_nao_traz_trecho(self):
        self.indexador.construir_validar_ativar()
        self.assertEqual(self.indice.buscar("xyzzy plugh quux"), ("sem_resultados", []))

    def test_indice_invalido_nao_troca_o_ponteiro_e_reversao_volta_ao_anterior(self):
        self.ponteiro.ativar("referencias_antigo")
        nome, trechos = self.indexador.construir()
        colecao = self.cliente.get_collection(nome)
        colecao.delete(where={"fonte_id": "ZANON_2013"})  # simula indexação incompleta

        problemas = self.indexador.validar(nome, trechos)
        self.assertTrue(any("ZANON_2013" in p or "trechos" in p for p in problemas))
        self.assertEqual(self.ponteiro.ativa(), "referencias_antigo")

        self.indexador.ponteiro.ativar(nome)
        self.assertEqual(self.ponteiro.reverter(), "referencias_antigo")
        self.assertEqual(self.ponteiro.ler()["anterior"], nome)

    def test_reverter_atomico_preserva_ponteiro_em_falha_no_replace(self):
        from pathlib import Path
        from unittest.mock import patch

        self.ponteiro.ativar("referencias_antigo")
        self.ponteiro.ativar("referencias_novo")
        conteudo_antes = self.ponteiro.caminho.read_text(encoding="utf-8")

        with patch.object(Path, "replace", side_effect=OSError("falha simulada")):
            with self.assertRaises(OSError):
                self.ponteiro.reverter()

        self.assertEqual(self.ponteiro.caminho.read_text(encoding="utf-8"), conteudo_antes)
        self.assertEqual(self.ponteiro.ativa(), "referencias_novo")

    def test_resposta_do_agente_recebe_a_fonte_pela_ferramenta(self):
        self.indexador.construir_validar_ativar()
        modelo = ModeloRoteirizado(roteiro=[
            [("consultar_referencias", {"pergunta": "o que fazer com o estresse no dia a dia"})],
            "Segundo o guia da OPAS/OMS, ...",
        ])
        servico = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(),
                               momentos=fakes.FakeMomentoRepo(), perfil=fakes.FakePerfilRepo(),
                               triagem=fakes.FakeTriagem(), classificacao=fakes.FakeClassificacao(),
                               referencias=self.indice, modelo=modelo)
        ctx = Contexto("usr_1", "dia_1", "req_1", None, "trn_1", date(2026, 12, 10))
        servico(ctx, "O que fazer com o estresse no dia a dia?")
        resultado = json.loads(modelo.chamadas[1][-1].content)
        self.assertEqual(resultado["status"], "ok")
        citado = resultado["trechos"][0]
        self.assertTrue(citado["titulo"] and citado["fonte"] and citado["secao"] and citado["limitacao"])


if __name__ == "__main__":
    unittest.main()
