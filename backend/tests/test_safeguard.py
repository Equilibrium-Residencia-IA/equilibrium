import io
import json
import os
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from equilibrium.integracoes import places
from equilibrium.jev import cliente as jev
from equilibrium.jev import safeguard


def resposta_json(dados):
    return io.BytesIO(json.dumps(dados).encode())


class TestSafeguard(unittest.TestCase):
    def test_chat_encaminha_so_a_mensagem_liberada(self):
        agente = Mock()
        agente.invoke.return_value = {"messages": [SimpleNamespace(content="Resposta")]}
        modulos = {
            "langchain_core": SimpleNamespace(),
            "langchain_core.messages": SimpleNamespace(
                AIMessage=SimpleNamespace, HumanMessage=SimpleNamespace
            ),
            "equilibrium.agentes.anamnese_checkin.tools": SimpleNamespace(obter_colecao=Mock()),
            "equilibrium.agentes.anamnese_checkin.agente": SimpleNamespace(agente=agente),
            "equilibrium.agentes.anamnese_checkin.fatos": SimpleNamespace(carregar_fatos=lambda: {}),
            "equilibrium.agentes.anamnese_checkin.perfil": SimpleNamespace(atualizar_perfil=Mock()),
            "equilibrium.orquestrador.automacao": SimpleNamespace(disparar_a2=Mock()),
        }
        caminho = Path(__file__).resolve().parents[1] / "scripts" / "chat_a1.py"
        with (
            patch.dict(sys.modules, modulos),
            patch.object(safeguard, "classificar_risco", side_effect=[False, True]) as classificar,
            patch("builtins.input", side_effect=["Mensagem liberada", "Mensagem de risco"]),
            redirect_stdout(io.StringIO()),
        ):
            runpy.run_path(str(caminho))["run_chat"]()
        self.assertEqual(classificar.call_count, 2)
        agente.invoke.assert_called_once()
        self.assertEqual(
            agente.invoke.call_args.args[0]["messages"][0].content,
            "Mensagem liberada",
        )

    def classificar(self, autoagressao, agressao):
        dados = {
            "answers": {
                "autoagressao": {"type": "noul", "noul": autoagressao},
                "agressao": {"type": "noul", "noul": agressao},
            }
        }
        with (
            patch.dict(os.environ, {"OPENCODE_API_KEY": "chave-teste"}),
            patch.object(jev, "urlopen", return_value=resposta_json(dados)) as abrir,
        ):
            resultado = safeguard.classificar_risco("Mensagem do diário")
        requisicao = abrir.call_args.args[0]
        corpo = json.loads(requisicao.data)
        self.assertEqual(corpo["state"], "Mensagem do diário")
        self.assertEqual(set(corpo["questions"]), {"autoagressao", "agressao"})
        for pergunta in corpo["questions"].values():
            self.assertEqual(set(pergunta), {"type", "instructions"})
        return resultado

    def test_classifica_as_duas_perguntas_na_mesma_requisicao(self):
        self.assertIs(self.classificar(0.1, 0.1), False)
        self.assertIs(self.classificar(0.5, 0.1), True)
        self.assertIs(self.classificar(0.1, 0.9), True)

    def test_resposta_invalida_nao_libera_mensagem(self):
        self.assertIsNone(self.classificar(True, 0.1))
        self.assertIsNone(self.classificar(1.1, 0.1))

    def test_libera_mensagem_sem_buscar_unidades(self):
        with (
            patch.object(safeguard, "classificar_risco", return_value=False),
            patch.object(safeguard, "buscar_unidades") as buscar,
        ):
            self.assertTrue(safeguard.pode_continuar("Mensagem", (-23.55, -46.63)))
        buscar.assert_not_called()

    def test_mostra_orientacao_antes_da_busca(self):
        saida = io.StringIO()

        def buscar(latitude, longitude):
            self.assertEqual((latitude, longitude), (-23.55, -46.63))
            self.assertIn("SAMU", saida.getvalue())
            return ["UPA de exemplo"]

        with (
            patch.object(safeguard, "classificar_risco", return_value=True),
            patch.object(safeguard, "buscar_unidades", side_effect=buscar),
            redirect_stdout(saida),
        ):
            self.assertFalse(safeguard.pode_continuar("Mensagem", (-23.55, -46.63)))
        self.assertIn("UPA de exemplo", saida.getvalue())

    def test_interrompe_sem_localizacao_ou_com_jev_indisponivel(self):
        for risco, coordenadas in ((True, None), (None, (-23.55, -46.63))):
            with (
                patch.object(safeguard, "classificar_risco", return_value=risco),
                patch.object(safeguard, "buscar_unidades") as buscar,
                redirect_stdout(io.StringIO()) as saida,
            ):
                self.assertFalse(safeguard.pode_continuar("Mensagem", coordenadas))
            self.assertIn("SAMU", saida.getvalue())
            buscar.assert_not_called()

    def test_places_preserva_resultados_quando_uma_consulta_falha(self):
        local = {
            "id": "teste",
            "displayName": {"text": "UBS de exemplo"},
            "formattedAddress": "Rua de exemplo",
            "businessStatus": "OPERATIONAL",
            "location": {"latitude": -23.55, "longitude": -46.63},
        }
        distante = {
            **local,
            "id": "distante",
            "location": {"latitude": -23.504, "longitude": -46.63},
        }
        caps = {**local, "id": "caps", "displayName": {"text": "CAPS de exemplo"}}
        local["location"] = {"latitude": -23.506, "longitude": -46.63}
        with (
            patch.dict(os.environ, {"GOOGLE_PLACES_API_KEY": "chave-teste"}),
            patch.object(places, "urlopen", side_effect=[
                TimeoutError(),
                resposta_json({"places": [distante, local]}),
                resposta_json({"places": [caps]}),
            ]) as abrir,
        ):
            unidades = places.buscar_unidades(-23.55, -46.63)
        self.assertEqual(unidades, [
            "CAPS: CAPS de exemplo — Rua de exemplo",
            "UBS: UBS de exemplo — Rua de exemplo",
        ])
        self.assertEqual(abrir.call_count, 3)
        corpo = json.loads(abrir.call_args.args[0].data)
        self.assertIn("Centro de Atenção Psicossocial", corpo["textQuery"])
        self.assertEqual(corpo["locationBias"]["circle"]["radius"], 5000)
        self.assertEqual(
            corpo["locationBias"]["circle"]["center"],
            {"latitude": -23.55, "longitude": -46.63},
        )
