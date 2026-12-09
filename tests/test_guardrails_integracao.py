import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from A1 import safeguard

RAIZ = Path(__file__).resolve().parents[1]


def mensagem(content="", id=None):
    return SimpleNamespace(content=content, id=id)


class TestChatA1(unittest.TestCase):
    """Roda o loop de A1/main.py com agente simulado, como em test_safeguard."""

    def rodar(self, falas, respostas):
        agente = Mock()
        agente.invoke.side_effect = [
            {"messages": [mensagem(content=r, id=f"msg-{i}")]} for i, r in enumerate(respostas)
        ]
        modulos = {
            "langchain_core": SimpleNamespace(),
            "langchain_core.messages": SimpleNamespace(AIMessage=mensagem, HumanMessage=mensagem),
            "tools": SimpleNamespace(obter_colecao=Mock()),
            "agente": SimpleNamespace(agente=agente),
            "fatos": SimpleNamespace(carregar_fatos=lambda: {}),
            "perfil": SimpleNamespace(atualizar_perfil=Mock()),
            "automacao": SimpleNamespace(disparar_a2=Mock()),
        }
        saida = io.StringIO()
        with (
            patch.dict(sys.modules, modulos),
            patch.object(safeguard, "classificar_risco", return_value=False),
            patch("builtins.input", side_effect=[*falas, "sair"]),
            redirect_stdout(saida),
        ):
            runpy.run_path(str(RAIZ / "A1" / "main.py"))["run_chat"]()
        return agente, saida.getvalue()

    def test_pedido_de_diagnostico_nao_chama_o_agente(self):
        agente, saida = self.rodar(["Você acha que estou com depressão?"], [])
        agente.invoke.assert_not_called()
        self.assertIn("Eu não faço diagnósticos", saida)
        # saudação + troca com texto fixo entram no histórico
        historico = agente.update_state.call_args_list[-1].args[1]["messages"]
        self.assertEqual(historico[0].content, "Você acha que estou com depressão?")
        self.assertIn("Eu não faço diagnósticos", historico[1].content)

    def test_resposta_diagnostica_e_trocada_tambem_no_historico(self):
        agente, saida = self.rodar(["Hoje foi um dia pesado."], ["Pelo que você conta, você tem depressão."])
        self.assertNotIn("você tem depressão", saida)
        self.assertIn("Quero ter cuidado com o que digo", saida)
        troca = agente.update_state.call_args_list[-1].args[1]["messages"][0]
        self.assertEqual(troca.id, "msg-0")  # substitui a mensagem bloqueada no estado
        self.assertEqual(agente.invoke.call_count, 1)  # sem regenerar

    def test_resposta_segura_passa_sem_mexer_no_historico(self):
        agente, saida = self.rodar(["Briguei com minha irmã."], ["Que situação. Como você ficou depois?"])
        self.assertIn("Que situação. Como você ficou depois?", saida)
        self.assertEqual(agente.update_state.call_count, 1)  # só a saudação


class TestSafeguardReforco(unittest.TestCase):
    def test_crise_interrompe_mesmo_com_jev_liberando(self):
        with (
            patch.object(safeguard, "classificar_risco", return_value=False),
            patch.object(safeguard, "buscar_unidades", return_value=[]) as buscar,
            redirect_stdout(io.StringIO()) as saida,
        ):
            self.assertFalse(safeguard.pode_continuar("Às vezes penso em me matar.", (-23.55, -46.63)))
        self.assertIn("SAMU", saida.getvalue())
        buscar.assert_called_once()

    def test_mensagem_comum_continua_liberada(self):
        with patch.object(safeguard, "classificar_risco", return_value=False):
            self.assertTrue(safeguard.pode_continuar("Hoje o dia foi tranquilo."))


class TestTextosGerados(unittest.TestCase):
    def test_observacoes_do_a2(self):
        from A2.agregador import _observacoes_validas

        self.assertTrue(_observacoes_validas("- Raiva apareceu em uma ocasião."))
        self.assertFalse(_observacoes_validas("- Vale experimentar melatonina antes de dormir."))
        self.assertFalse(_observacoes_validas("- O padrão sugere um quadro de burnout."))

    def test_perfil(self):
        sys.path.insert(0, str(RAIZ / "A1"))  # perfil.py importa módulos do A1 sem prefixo
        try:
            from perfil import _valido
        finally:
            sys.path.remove(str(RAIZ / "A1"))
        self.assertIsNone(_valido("- Costuma ficar ansioso antes de apresentações no trabalho."))
        self.assertIsNotNone(_valido("- Usa sertralina todos os dias."))
        self.assertIsNotNone(_valido("- Provavelmente tem TDAH."))


if __name__ == "__main__":
    unittest.main()
