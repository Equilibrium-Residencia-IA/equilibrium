"""Testes unitários de `_confirmar_momento` com `escrita_momentos` injetada."""

from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import MagicMock

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import PropostaMomento, ServicoTurno
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

HOJE = date(2026, 12, 10)
EMOCAO = {"rotulo": "joy", "grupo": "joy", "score": 0.81, "origem": "classificada"}


class TurnoEscritaMomentosTestes(unittest.TestCase):
    def _montar(self, escrita_momentos):
        self.chat = fakes.FakeChatRepo()
        self.chat.data_local = HOJE
        self.acoes = fakes.FakeAcaoRepo()
        self.acoes.registrar = MagicMock(side_effect=AssertionError("não deve chamar acoes.registrar"))
        self.momentos = fakes.FakeMomentoRepo()
        self.momentos.criar = MagicMock(side_effect=AssertionError("não deve chamar momentos.criar"))
        self.servico = ServicoTurno(
            chat=self.chat,
            acoes=self.acoes,
            momentos=self.momentos,
            perfil=fakes.FakePerfilRepo(),
            triagem=fakes.FakeTriagem(),
            classificacao=fakes.FakeClassificacao("classificada", [EMOCAO]),
            referencias=fakes.FakeReferencias(),
            modelo=ModeloRoteirizado(roteiro=[]),
            escrita_momentos=escrita_momentos,
        )
        self.ctx = t.Contexto("usr_1", "dia_1", "req_1", None, "trn_1", HOJE)
        self.proposta = PropostaMomento(
            acao_id="aca_1",
            momento_id="mom_1",
            resumo="Resumo fiel.",
            trecho_original="conversei sobre o projeto",
            categoria="trabalho_estudos",
            envolve_conflito=False,
            referencia_temporal=None,
            data_do_acontecimento=HOJE,
        )

    def test_sucesso_sem_chamadas_duplicadas(self) -> None:
        efeito_esperado = t.Efeito(
            acao_id="aca_1",
            tipo="momento_criado",
            recurso_id="mom_1",
            resumo="Resumo fiel.",
            data_do_acontecimento=HOJE,
            data_do_registro=HOJE,
            classificacao="classificada",
            desfazivel=True,
        )
        escrita = MagicMock()
        escrita.criar.return_value = efeito_esperado
        self._montar(escrita)

        efeito, estado = self.servico._confirmar_momento(self.ctx, self.proposta, HOJE)

        self.assertEqual(estado, "confirmado")
        self.assertEqual(efeito, efeito_esperado)
        escrita.criar.assert_called_once()
        self.acoes.registrar.assert_not_called()
        self.momentos.criar.assert_not_called()

    def test_falha_antes_de_commit_retorna_falhou(self) -> None:
        escrita = MagicMock()
        escrita.criar.side_effect = RuntimeError("falha antes do commit")
        self._montar(escrita)
        self.acoes.obter = MagicMock(return_value=None)

        efeito, estado = self.servico._confirmar_momento(self.ctx, self.proposta, HOJE)

        self.assertEqual(estado, "falhou")
        self.assertEqual(efeito.acao_id, "aca_1")
        self.acoes.obter.assert_called_once_with("usr_1", "aca_1")
        self.acoes.registrar.assert_not_called()
        self.momentos.criar.assert_not_called()

    def test_falha_com_acao_confirmada_persistida_retorna_confirmado(self) -> None:
        escrita = MagicMock()
        escrita.criar.side_effect = TimeoutError("resposta perdida após commit")
        self._montar(escrita)
        acao_confirmada = t.Acao(
            id="aca_1",
            usuario_id="usr_1",
            diario_id="dia_1",
            turno_id="trn_1",
            dominio="momentos",
            operacao="criar",
            alvo_id="mom_1",
            payload={},
            estado="confirmado",
            revisao_efetivada=1,
        )
        self.acoes.obter = MagicMock(return_value=acao_confirmada)

        efeito, estado = self.servico._confirmar_momento(self.ctx, self.proposta, HOJE)

        self.assertEqual(estado, "confirmado")
        self.assertEqual(efeito.acao_id, "aca_1")
        self.acoes.obter.assert_called_once_with("usr_1", "aca_1")
        self.acoes.registrar.assert_not_called()
        self.momentos.criar.assert_not_called()

    def test_indisponibilidade_de_leitura_retorna_incerto(self) -> None:
        escrita = MagicMock()
        escrita.criar.side_effect = RuntimeError("falha na escrita")
        self._montar(escrita)
        self.acoes.obter = MagicMock(side_effect=ConnectionError("leitura indisponível"))

        efeito, estado = self.servico._confirmar_momento(self.ctx, self.proposta, HOJE)

        self.assertEqual(estado, "incerto")
        self.assertEqual(efeito.acao_id, "aca_1")
        self.acoes.obter.assert_called_once_with("usr_1", "aca_1")
        self.acoes.registrar.assert_not_called()
        self.momentos.criar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
