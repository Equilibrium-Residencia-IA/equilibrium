"""Testes de contrato offline e determinísticos do RAG de referências e da ferramenta."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from equilibrium.agentes.anamnese_checkin.ferramentas import Servicos, criar_ferramentas
from equilibrium.dominio.tipos import TrechoReferencia
from equilibrium.integracoes import referencias as R


def _cliente_com(resultado=None, erro_query=None):
    colecao = Mock()
    colecao.query.side_effect = erro_query if erro_query is not None else (lambda **_: resultado)
    cliente = Mock()
    cliente.create_collection.return_value = colecao
    cliente.get_collection.return_value = colecao
    return cliente, colecao


def _embed_fixo(textos):
    return [[0.1] for _ in textos]


class TestContratoIndiceReferencias(unittest.TestCase):
    def test_limiar_sem_arredondar_antes_de_filtrar(self):
        resultado = {
            "ids": [["id_fora", "id_dentro"]],
            "documents": [["texto fora", "texto dentro"]],
            "metadatas": [
                [
                    {"fonte_id": "f1", "titulo": "T1", "secao": "S1", "limitacao": "L1", "versao": "v1"},
                    {"fonte_id": "f2", "titulo": "T2", "secao": "S2", "limitacao": "L2", "versao": "v1"},
                ]
            ],
            "distances": [[0.6004, 0.6000]],  # 1 - 0.6004 = 0.3996 (< 0.40); 1 - 0.6000 = 0.4000 (>= 0.40)
        }
        cliente, _ = _cliente_com(resultado=resultado)
        ponteiro = Mock(ativa=Mock(return_value="referencias_v1"))
        indice = R.IndiceReferencias(cliente, _embed_fixo, ponteiro)
        status, trechos = indice.buscar("estresse")
        self.assertEqual(status, "ok")
        self.assertEqual([t.id for t in trechos], ["id_dentro"])
        self.assertEqual(trechos[0].score, 0.4)

    def test_ordem_preservada_e_limite_quatro(self):
        ids = ["a", "b", "c", "d"]
        resultado = {
            "ids": [ids],
            "documents": [[f"doc {i}" for i in ids]],
            "metadatas": [[{"fonte_id": "f", "titulo": "T", "secao": "S", "limitacao": "L", "versao": "v1"} for _ in ids]],
            "distances": [[0.1, 0.2, 0.3, 0.4]],
        }
        cliente, colecao = _cliente_com(resultado=resultado)
        ponteiro = Mock(ativa=Mock(return_value="referencias_v1"))
        indice = R.IndiceReferencias(cliente, _embed_fixo, ponteiro)
        status, trechos = indice.buscar("sono")
        self.assertEqual(status, "ok")
        self.assertEqual(colecao.query.call_args.kwargs["n_results"], 4)
        self.assertEqual([t.id for t in trechos], ids)
        self.assertEqual([t.score for t in trechos], [0.9, 0.8, 0.7, 0.6])

    def test_ausencia_indice_vazio_e_falha_consulta_distintos(self):
        cliente_vazio, _ = _cliente_com(resultado={"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]})
        sem_indice = R.IndiceReferencias(cliente_vazio, _embed_fixo, Mock(ativa=Mock(return_value=None)))
        self.assertEqual(sem_indice.buscar("estresse"), ("indisponivel", []))

        vazio = R.IndiceReferencias(cliente_vazio, _embed_fixo, Mock(ativa=Mock(return_value="referencias_v1")))
        self.assertEqual(vazio.buscar("estresse"), ("sem_resultados", []))

        cliente_erro, _ = _cliente_com(erro_query=RuntimeError("falha chroma"))
        falha_query = R.IndiceReferencias(cliente_erro, _embed_fixo, Mock(ativa=Mock(return_value="referencias_v1")))
        self.assertEqual(falha_query.buscar("estresse"), ("indisponivel", []))


class TestContratoBuildEFerramenta(unittest.TestCase):
    def test_composicao_exata_textos_embedding_no_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            corpus = pasta / "docs"
            corpus.mkdir()
            texto_md = (
                "Este parágrafo tem tamanho suficiente para passar do mínimo de oitenta caracteres exigido pelo fatiador."
            )
            (corpus / "guia.md").write_text(f"# Título Guia\n\n## Seção Um\n\n{texto_md}\n", encoding="utf-8")
            manifesto = pasta / "fontes.json"
            manifesto.write_text(
                json.dumps({"fontes": {"guia.md": {"id": "guia", "titulo": "Título Guia", "limitacao": "Uso educativo."}}}),
                encoding="utf-8",
            )
            textos_recebidos: list[list[str]] = []

            def embed_gravador(textos: list[str]) -> list[list[float]]:
                textos_recebidos.append(list(textos))
                return [[0.1, 0.2] for _ in textos]

            cliente, _ = _cliente_com()
            indexador = R.Indexador(
                cliente, embed_gravador, Mock(ativa=Mock(return_value=None)), corpus_dir=corpus, manifesto=manifesto
            )
            _, trechos = indexador.construir()
            self.assertEqual(len(trechos), 1)
            self.assertEqual(textos_recebidos, [[f"Título Guia — Seção Um: {texto_md}"]])

    def test_ferramenta_consultar_referencias_limite_e_status(self):
        refs = Mock()
        refs.buscar.return_value = ("ok", [TrechoReferencia("id-1", "txt", "f1", "Tit", "Sec", "Lim", "v1", 0.8)])
        ferramenta = next(f for f in criar_ferramentas(Servicos(None, refs)) if f.name == "consultar_referencias")
        resp_ok = json.loads(ferramenta.func("ansiedade"))
        refs.buscar.assert_called_once_with("ansiedade", 4)
        self.assertEqual(
            resp_ok,
            {
                "status": "ok",
                "trechos": [{"texto": "txt", "titulo": "Tit", "fonte": "f1", "secao": "Sec", "limitacao": "Lim"}],
            },
        )

        refs_vazio = Mock()
        refs_vazio.buscar.return_value = ("sem_resultados", [])
        f_vazio = next(f for f in criar_ferramentas(Servicos(None, refs_vazio)) if f.name == "consultar_referencias")
        self.assertEqual(json.loads(f_vazio.func("ansiedade")), {"status": "sem_resultados"})

        refs_erro = Mock()
        refs_erro.buscar.side_effect = RuntimeError("boom")
        f_erro = next(f for f in criar_ferramentas(Servicos(None, refs_erro)) if f.name == "consultar_referencias")
        self.assertEqual(json.loads(f_erro.func("ansiedade")), {"status": "indisponivel"})


if __name__ == "__main__":
    unittest.main()
