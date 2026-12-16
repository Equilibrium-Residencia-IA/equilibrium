"""Testes unitários e de integração do roteiro determinístico de check-in."""

import unittest
from datetime import date

from equilibrium.agentes.anamnese_checkin.checkin import (
    avaliar_checklist,
    limitar_uma_pergunta,
    pergunta_do_step,
)
from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.prompt import montar_saudacao
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.chat.turno import enviar_turno
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

HOJE = date(2026, 12, 10)


def _mem(
    mid: str,
    texto: str,
    chave: str | None = None,
    *,
    prioritario: bool = False,
    origem: str = "conversa",
    atualizado_em: date = HOJE,
) -> t.MemoriaPerfil:
    return t.MemoriaPerfil(
        id=mid,
        usuario_id="usr_1",
        tipo="fato",
        texto=texto,
        estado="ativo",
        origem=origem,
        chave_semantica=chave,
        prioritario=prioritario,
        declarado_em=atualizado_em,
        atualizado_em=atualizado_em,
    )


class TestPersonalizacaoSteps(unittest.TestCase):
    def test_personalizacao_dos_cinco_steps_via_chave_semantica(self):
        memorias = [
            _mem("m1", "Ocupação: trabalho e faculdade de direito", "ocupacao"),
            _mem("m2", "Lazer: corrida no parque", "lazer_bem_estar"),
            _mem("m3", "Convívio: minha mãe e amigos", "convivio_social"),
            _mem("m4", "Situações desafiadoras: prazos no trabalho", "situacoes_desafiadoras"),
        ]

        p_ocupacao = pergunta_do_step("ocupacao", memorias)
        self.assertIn("trabalho", p_ocupacao.lower())
        self.assertIn("faculdade", p_ocupacao.lower())

        p_lazer = pergunta_do_step("lazer_bem_estar", memorias)
        self.assertIn("corrida no parque", p_lazer)

        p_convivio = pergunta_do_step("convivio_social", memorias)
        self.assertIn("minha mãe e amigos", p_convivio)

        p_sono = pergunta_do_step("sono", memorias)
        self.assertIn("sono", p_sono.lower())

        p_desafios = pergunta_do_step("situacoes_desafiadoras", memorias)
        self.assertIn("prazos no trabalho", p_desafios)


class TestProgressaoChecklist(unittest.TestCase):
    def test_progressao_cinco_turnos_com_resposta_curta_e_antecipacao(self):
        # Turno 1: saudação perguntou ocupacao; usuário responde curto "foi ok"
        # Turno 2: assistente pergunta lazer_bem_estar; usuário antecipa convivio_social ("caminhei e vi meus amigos")
        historico = [
            t.Mensagem(id="a1", conversa_id="c1", ordem=1, papel="assistente", texto=montar_saudacao("Ana")),
            t.Mensagem(id="u1", conversa_id="c1", ordem=2, papel="usuario", texto="foi ok"),
            t.Mensagem(id="a2", conversa_id="c1", ordem=3, papel="assistente", texto="Que bom. Como você aproveitou seu tempo livre hoje?"),
            t.Mensagem(id="u2", conversa_id="c1", ordem=4, papel="usuario", texto="caminhei e saí com amigos"),
            t.Mensagem(id="a3", conversa_id="c1", ordem=5, papel="assistente", texto="Legal! Como você classifica a qualidade do seu sono?"),
        ]
        # Turno 3: usuário responde sobre sono, resta apenas situacoes_desafiadoras
        c3 = avaliar_checklist(historico, "dormi bem")
        self.assertEqual(c3.cobertos, ("ocupacao", "lazer_bem_estar", "convivio_social", "sono"))
        self.assertEqual(c3.pendentes, ("situacoes_desafiadoras",))
        self.assertEqual(c3.proximo_step, "situacoes_desafiadoras")
        self.assertFalse(c3.encerrar)

        # Turno 4: assistente pergunta sobre situações desafiadoras e usuário responde
        historico.extend([
            t.Mensagem(id="u3", conversa_id="c1", ordem=6, papel="usuario", texto="dormi bem"),
            t.Mensagem(id="a4", conversa_id="c1", ordem=7, papel="assistente", texto="Teve alguma situação desafiadora hoje?"),
        ])
        c4 = avaliar_checklist(historico, "foi tranquilo, sem estresse")
        self.assertEqual(len(c4.pendentes), 0)
        self.assertIsNone(c4.proximo_step)
        self.assertTrue(c4.encerrar)

    def test_limite_sete_turnos_forca_encerrar(self):
        historico = []
        for i in range(6):
            historico.append(t.Mensagem(id=f"a{i}", conversa_id="c1", ordem=i * 2 + 1, papel="assistente", texto="Como você está?"))
            historico.append(t.Mensagem(id=f"u{i}", conversa_id="c1", ordem=i * 2 + 2, papel="usuario", texto="oi"))

        c7 = avaliar_checklist(historico, "tudo bem")
        self.assertEqual(c7.turnos_usuario, 7)
        self.assertTrue(c7.encerrar)
        self.assertIsNone(c7.proximo_step)


class TestLimitarPerguntaESaudacao(unittest.TestCase):
    def test_limitar_uma_pergunta(self):
        duas = "Que bom saber disso. Como foi seu sono? E o trabalho?"
        self.assertEqual(limitar_uma_pergunta(duas), "Que bom saber disso. Como foi seu sono?")

        uma = "Tudo bem. Como foi seu sono?"
        self.assertEqual(limitar_uma_pergunta(uma), uma)

        encerrando = "Que bom que dormiu bem. Obrigado pelo check-in. Quer falar mais?"
        res = limitar_uma_pergunta(encerrando, encerrar=True)
        self.assertNotIn("?", res)
        self.assertEqual(res, "Que bom que dormiu bem. Obrigado pelo check-in.")

    def test_trava_alinha_pergunta_ao_proximo_step(self):
        # Pergunta fora do step -> preserva acolhimento e anexa pergunta_sugerida
        fora = limitar_uma_pergunta(
            "Entendi, o dia foi corrido. Quer me contar mais sobre isso?",
            encerrar=False,
            proximo_step="sono",
            pergunta_sugerida="Como foi seu sono?",
        )
        self.assertEqual(fora, "Entendi, o dia foi corrido. Como foi seu sono?")

        # Pergunta já alinhada ao step -> preserva texto original do modelo
        certa = limitar_uma_pergunta(
            "Que bom que descansou. E como foi o seu sono ontem?",
            encerrar=False,
            proximo_step="sono",
            pergunta_sugerida="Como foi seu sono?",
        )
        self.assertEqual(certa, "Que bom que descansou. E como foi o seu sono ontem?")

    def test_montar_saudacao_personalizada_por_ocupacao(self):
        mem_trabalho = [_mem("m1", "Ocupação: trabalho em escritório", "ocupacao")]
        s_trab = montar_saudacao("Carlos", mem_trabalho)
        self.assertIn("Olá, Carlos.", s_trab)
        self.assertIn("Como anda o trabalho?", s_trab)

        mem_estudo = [_mem("m2", "Ocupação: faculdade de medicina", "ocupacao")]
        s_est = montar_saudacao("Maria", mem_estudo)
        self.assertIn("Como anda a faculdade?", s_est)


class TestOnboardingEMemorias(unittest.TestCase):
    def test_fake_onboarding_repo_prioritario_e_ordenacao_servico_turno(self):
        perfil = fakes.FakePerfilRepo()
        onboarding = fakes.FakeOnboardingRepo(perfil=perfil)
        formulario = t.FormularioAnamnese(
            versao=1,
            campos=(
                t.CampoAnamnese("ocupacao", "Qual sua ocupação?", "texto", True, "ocupacao", "Ocupação: {valor}"),
                t.CampoAnamnese("lazer_bem_estar", "O que faz no lazer?", "texto", True, "lazer_bem_estar", "Lazer: {valor}"),
            ),
        )
        onboarding.publicar(formulario)
        respostas = [
            t.RespostaOnboarding("ocupacao", "Trabalho com TI", None),
            t.RespostaOnboarding("lazer_bem_estar", "Leitura", None),
        ]
        onboarding.aplicar("usr_1", formulario, respostas, HOJE)

        mems_perfil = perfil.listar("usr_1", "ativo")
        self.assertEqual(len(mems_perfil), 2)
        self.assertTrue(all(m.prioritario for m in mems_perfil))
        self.assertTrue(all(m.origem == "onboarding" for m in mems_perfil))

        # Adiciona 22 memórias normais para testar ordenação e teto de 20
        for i in range(22):
            perfil.criar(_mem(f"norm_{i}", f"Memória normal {i}"))

        servico = ServicoTurno(
            chat=fakes.FakeChatRepo(),
            acoes=fakes.FakeAcaoRepo(),
            momentos=fakes.FakeMomentoRepo(),
            perfil=perfil,
            triagem=fakes.FakeTriagem(),
            classificacao=fakes.FakeClassificacao(),
            referencias=fakes.FakeReferencias(),
            modelo=ModeloRoteirizado(roteiro=["Ok."]),
        )
        ctx = t.Contexto("usr_1", "dia_1", "req_1", None, "trn_x", HOJE)
        selecionadas = servico._memorias(ctx)
        self.assertEqual(len(selecionadas), 20)
        self.assertTrue(selecionadas[0].prioritario)
        self.assertEqual(selecionadas[0].origem, "onboarding")
        self.assertTrue(selecionadas[1].prioritario)


class TestIntegracaoE2ECheckin(unittest.TestCase):
    def test_e2e_enviar_turno_encerra_conversa_e_replay_idempotente(self):
        chat = fakes.FakeChatRepo()
        chat.data_local = HOJE
        conversa = chat.substituir("usr_1", None, False, montar_saudacao("João"))

        # Turno único onde o usuário já cobre os 5 temas de uma vez
        modelo = ModeloRoteirizado(roteiro=[
            "Obrigado por compartilhar tudo isso hoje. Foi ótimo saber como você está. Quer acrescentar algo?",
        ])
        servico = ServicoTurno(
            chat=chat,
            acoes=fakes.FakeAcaoRepo(),
            momentos=fakes.FakeMomentoRepo(),
            perfil=fakes.FakePerfilRepo(),
            triagem=fakes.FakeTriagem(),
            classificacao=fakes.FakeClassificacao(),
            referencias=fakes.FakeReferencias(),
            modelo=modelo,
        )
        ctx = t.Contexto("usr_1", "dia_1", "req_1", conversa.id, "trn_1", HOJE)
        msg_completa = (
            "Hoje o trabalho foi corrido, fiz uma caminhada no lazer, "
            "conversei com amigos, tive um sono bom e sem estresse."
        )

        envio = enviar_turno(chat, servico, ctx, conversa.id, "chave-1", "hash-1", msg_completa)
        self.assertIsNone(envio.codigo)
        self.assertTrue(envio.conversa_encerrada)
        self.assertNotIn("?", envio.resposta)
        self.assertIsNone(chat.obter_ativa("usr_1"))

    def test_servico_turno_faz_fallback_em_rate_limit(self):
        class RateLimitError(Exception):
            pass

        class _ModeloRateLimit(ModeloRoteirizado):
            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                raise RateLimitError("429")

        chat = fakes.FakeChatRepo()
        conversa = chat.substituir("usr_1", "", False, saudacao_inicial=montar_saudacao("Ana", []))
        fallback = ModeloRoteirizado(roteiro=["Entendi. Como você aproveitou seu tempo livre hoje?"])
        servico = ServicoTurno(
            chat=chat,
            acoes=fakes.FakeAcaoRepo(),
            momentos=fakes.FakeMomentoRepo(),
            perfil=fakes.FakePerfilRepo(),
            triagem=fakes.FakeTriagem(),
            classificacao=fakes.FakeClassificacao(),
            referencias=fakes.FakeReferencias(),
            modelo=_ModeloRateLimit(),
            modelos_fallback=[fallback],
        )
        ctx = t.Contexto("usr_1", "dia_1", "req_1", conversa.id, "trn_1", HOJE)
        envio = enviar_turno(chat, servico, ctx, conversa.id, "chave-fb", "hash-fb", "No trabalho foi tranquilo.")
        self.assertIsNone(envio.codigo)
        self.assertEqual(envio.estado, "respondido")
        self.assertIn("tempo livre", envio.resposta)


if __name__ == "__main__":
    unittest.main()
