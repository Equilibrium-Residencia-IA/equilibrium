from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from equilibrium.apoio.servico import validar_elegibilidade
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio.tipos import Contexto


class TestValidarElegibilidade(unittest.TestCase):
    def setUp(self) -> None:
        self.criado_em = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        self.janela = timedelta(minutes=15)
        self.contexto = Contexto(
            usuario_id="usr-1",
            diario_id="dia-1",
            request_id="req-1",
            conversa_id="conv-1",
            turno_id="tur-1",
        )

    def _repo(self, *, turno: SimpleNamespace | None, conversa_id: str = "conv-1") -> Mock:
        repo = Mock()
        repo.obter_turno.return_value = turno
        repo.obter_ativa.return_value = SimpleNamespace(id=conversa_id)
        return repo

    def test_aceita_exatos_15_minutos_em_interrompido_por_risco(self) -> None:
        turno = SimpleNamespace(
            id="tur-1",
            conversa_id="conv-1",
            estado="interrompido_por_risco",
            criado_em=self.criado_em.isoformat(),
        )
        repo = self._repo(turno=turno)

        resultado = validar_elegibilidade(
            repo=repo,
            contexto=self.contexto,
            turno_id="tur-1",
            agora=self.criado_em + self.janela,
            janela=self.janela,
        )

        self.assertIs(resultado, turno)

    def test_rejeita_um_microssegundo_depois_como_elegibilidade_expirada(self) -> None:
        turno = SimpleNamespace(
            id="tur-1",
            conversa_id="conv-1",
            estado="interrompido_por_risco",
            criado_em=self.criado_em.isoformat(),
        )
        repo = self._repo(turno=turno)

        with self.assertRaises(Conflito) as ctx:
            validar_elegibilidade(
                repo=repo,
                contexto=self.contexto,
                turno_id="tur-1",
                agora=self.criado_em + self.janela + timedelta(microseconds=1),
                janela=self.janela,
            )

        self.assertEqual(ctx.exception.codigo, "elegibilidade_expirada")

    def test_rejeita_turno_de_outra_conversa_com_nao_encontrado(self) -> None:
        turno = SimpleNamespace(
            id="tur-1",
            conversa_id="conv-outra",
            estado="interrompido_por_risco",
            criado_em=self.criado_em.isoformat(),
        )
        repo = self._repo(turno=turno, conversa_id="conv-1")

        with self.assertRaises(NaoEncontrado):
            validar_elegibilidade(
                repo=repo,
                contexto=self.contexto,
                turno_id="tur-1",
                agora=self.criado_em,
                janela=self.janela,
            )

    def test_rejeita_turno_respondido_como_sem_elegibilidade(self) -> None:
        turno = SimpleNamespace(
            id="tur-1",
            conversa_id="conv-1",
            estado="respondido",
            criado_em=self.criado_em.isoformat(),
        )
        repo = self._repo(turno=turno)

        with self.assertRaises(Conflito) as ctx:
            validar_elegibilidade(
                repo=repo,
                contexto=self.contexto,
                turno_id="tur-1",
                agora=self.criado_em,
                janela=self.janela,
            )

        self.assertEqual(ctx.exception.codigo, "sem_elegibilidade")


if __name__ == "__main__":
    unittest.main()
