"""Regressão de integração real do Postgres para sincronização de onboarding."""

import unittest
import uuid
from datetime import date, datetime, timezone

from equilibrium.acoes.servico import desfazer_acao
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres, transacao_perfil
from equilibrium.dominio import tipos as t

HOJE = date(2026, 12, 10)
CAMPOS = (
    t.CampoAnamnese(
        "nome",
        "nome_preferido",
        "texto",
        "preferencia",
        "Prefere ser chamada de {valor}.",
        {"obrigatorio": True, "max_caracteres": 40},
        1,
    ),
)


class TestSincronizacaoOnboardingPostgres(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid.uuid4().hex}"
        self.versao = f"teste-{uuid.uuid4().hex[:8]}"
        with conectar() as c:
            self.usuario = str(
                c.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                    (self.externo,),
                ).fetchone()[0]
            )
            self.diario = str(
                c.execute(
                    "INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id",
                    (self.usuario,),
                ).fetchone()[0]
            )
        self.repo = OnboardingRepoPostgres()
        self.perfil = PerfilRepoPostgres()
        self.form = t.FormularioAnamnese(versao=self.versao, campos=CAMPOS)
        self.repo.publicar(self.form)

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))
            c.execute("DELETE FROM formularios_anamnese WHERE versao = %s", (self.versao,))

    def test_sequencia_sincronizacao_e_conflito(self):
        R = t.RespostaOnboarding
        criado = self.repo.aplicar(self.usuario, self.form, [R("nome", "Bia", None)], HOJE)[0]
        self.assertEqual(criado.revisao, 1)

        mem = self.perfil.listar(self.usuario, "ativo")[0]
        self.assertEqual(mem.revisao, 1)
        self.assertEqual(mem.revisao_sincronizacao, 1)

        # Edição só de prioridade preserva revisao_sincronizacao == 1.
        mem_prio = self.perfil.editar(self.usuario, mem.id, mem.revisao, {"prioritario": True})
        self.assertEqual(mem_prio.revisao_sincronizacao, 1)

        # Edição livre do texto invalida marcador (None), mantendo valor histórico no formulário.
        mem_texto = self.perfil.editar(
            self.usuario, mem_prio.id, mem_prio.revisao, {"texto": "Prefere Beatriz."}
        )
        self.assertIsNone(mem_texto.revisao_sincronizacao)
        estado = {i.campo_id: i for i in self.repo.estado(self.usuario, self.form)}
        self.assertEqual(estado["nome"].valor, "Bia")

        # Reenvio com revisão anterior gera Conflito.
        with self.assertRaises(Conflito):
            self.repo.aplicar(self.usuario, self.form, [R("nome", "Bia 2", 1)], HOJE)

    def test_restauracao_via_desfazer_acao(self):
        R = t.RespostaOnboarding
        self.repo.aplicar(self.usuario, self.form, [R("nome", "Bia", None)], HOJE)
        mem = self.perfil.listar(self.usuario, "ativo")[0]
        texto_original = mem.texto

        mem_editada = self.perfil.editar(
            self.usuario, mem.id, mem.revisao, {"texto": "Prefere Beatriz."}
        )
        self.assertIsNone(mem_editada.revisao_sincronizacao)

        acoes = AcaoRepoPostgres()
        acao = acoes.registrar(
            t.Acao(
                id=str(uuid.uuid4()),
                usuario_id=self.usuario,
                diario_id=self.diario,
                turno_id=None,
                dominio="perfil",
                operacao="atualizar",
                alvo_id=mem.id,
                estado="confirmado",
                revisao_esperada=mem.revisao,
                revisao_efetivada=mem_editada.revisao,
                payload={
                    "texto_anterior": texto_original,
                    "revisao_sincronizacao_anterior": 1,
                },
            )
        )
        acoes.marcar(acao.id, "confirmado", mem_editada.revisao)
        desfazer_acao(
            contexto=t.Contexto(usuario_id=self.usuario, diario_id=self.diario, request_id="req-teste"),
            acao_id=acao.id,
            acoes=acoes,
            perfil_repo=self.perfil,
            transacao_perfil=transacao_perfil,
            agora=datetime.now(timezone.utc),
        )

        restaurada = next(m for m in self.perfil.listar(self.usuario, "ativo") if m.id == mem.id)
        self.assertEqual(restaurada.texto, texto_original)
        self.assertEqual(restaurada.revisao_sincronizacao, 1)


if __name__ == "__main__":
    unittest.main()
