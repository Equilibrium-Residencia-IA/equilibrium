"""Smoke test dos contratos de domínio (T0): importa e exercita os fakes."""

import unittest
from datetime import date

from equilibrium.dominio import tipos as t
from equilibrium.dominio.fakes import (
    FakeChatRepo,
    FakeClassificacao,
    FakeMomentoRepo,
    FakeTriagem,
)


class TestDominio(unittest.TestCase):
    def test_triagem_e_classificacao_fakes(self):
        triagem = FakeTriagem(decisao="alerta")
        self.assertEqual(triagem.avaliar("mensagem"), "alerta")
        self.assertEqual(triagem.mensagens, ["mensagem"])

        classificacao = FakeClassificacao(estado="sem_rotulo")
        self.assertEqual(classificacao.classificar("trecho"), ("sem_rotulo", []))

    def test_momento_repo_gera_efeito(self):
        repo = FakeMomentoRepo()
        momento = t.Momento(
            id="mom_1",
            diario_id="d1",
            revisao=1,
            resumo="Resumo",
            trecho_original="trecho",
            categoria="trabalho_estudos",
            envolve_conflito=False,
            data_do_acontecimento=None,
            data_do_registro=date(2026, 12, 10),
            dia_ordinal=date(2026, 12, 10).toordinal(),
            estado_classificacao="classificada",
        )
        efeito = repo.criar(momento)
        self.assertEqual(efeito.tipo, "momento_criado")
        self.assertTrue(efeito.desfazivel)
        self.assertEqual(repo.obter("d1", "mom_1"), momento)

    def test_chat_repo_reserva_e_conclui_turno(self):
        repo = FakeChatRepo()
        conversa = repo.substituir("u1", None, True)
        turno = repo.reservar_turno(conversa.id, "chave", "hash")
        repo.concluir_turno(turno.id, "respondido", "resposta", ())
        self.assertEqual(repo.turnos[turno.id].estado, "respondido")
        self.assertEqual(repo.turnos[turno.id].recibo["resposta"], "resposta")


if __name__ == "__main__":
    unittest.main()
