"""Roteiro do check-in: 5 etapas fixas conduzidas pelo backend (ordem e texto das perguntas não dependem do modelo)."""

import unittest
from datetime import date

from equilibrium.agentes.anamnese_checkin import roteiro as r
from equilibrium.agentes.anamnese_checkin.turno import ORIENTACAO_RISCO
from equilibrium.dominio import tipos as t

from test_turno_assistente import HOJE, Base


def mem(texto, chave=None, dia=1, tipo="contexto"):
    return t.MemoriaPerfil(id=f"m{abs(hash((texto, chave)))}", usuario_id="usr_1", tipo=tipo, texto=texto, origem="chat",
                           atualizado_em=date(2026, 12, dia), chave_semantica=chave)


def msg(papel, texto, ordem):
    return t.Mensagem(id=f"msg{ordem}", conversa_id="cv_1", ordem=ordem, papel=papel, texto=texto)


class TestPerguntas(unittest.TestCase):
    def etapa(self, id_):
        return next(e for e in r.ETAPAS if e.id == id_)

    def test_ordem_e_titulos_das_cinco_etapas(self):
        self.assertEqual([e.titulo for e in r.ETAPAS],
                         ["Ocupação", "Lazer e bem-estar", "Convívio social", "Sono", "Situações desafiadoras"])

    def test_sem_perfil_usa_as_perguntas_gerais(self):
        for e in r.ETAPAS:
            self.assertEqual(r.pergunta(e, []), r.GERAIS[e.id])

    def test_ocupacao_trabalho_faculdade_ou_os_dois(self):
        e = self.etapa("ocupacao")
        self.assertEqual(r.pergunta(e, [mem("Trabalha com design.")]), "Como anda o trabalho?")
        self.assertEqual(r.pergunta(e, [mem("Estuda pedagogia na faculdade.")]), "Como anda a faculdade?")
        self.assertEqual(r.pergunta(e, [mem("Trabalha com design."), mem("Cursa a faculdade à noite.")]),
                         "Como anda o trabalho e a faculdade?")

    def test_lazer_cita_o_que_a_pessoa_declarou(self):
        q = r.pergunta(self.etapa("lazer_bem_estar"), [mem("Gosta de caminhar no parque.")])
        self.assertIn("Gosta de caminhar no parque", q)
        self.assertTrue(q.endswith("Como foi isso hoje?"))
        self.assertEqual(q.count("?"), 1)

    def test_convivio_usa_a_rede_de_apoio_cadastrada(self):
        q = r.pergunta(self.etapa("convivio_social"), [mem("Pode contar com Clara (irmã).", "onboarding.rede_apoio.clara")])
        self.assertEqual(q, "Você teve alguma interação com Clara hoje?")

    def test_situacoes_desafiadoras_cita_a_preocupacao_declarada(self):
        q = r.pergunta(self.etapa("situacoes_desafiadoras"), [mem("Fica sob pressão com prazos apertados.")])
        self.assertIn("pressão com prazos apertados", q)
        self.assertEqual(q.count("?"), 1)

    def test_campos_do_questionario_v2_personalizam_as_perguntas(self):
        perfil = [
            mem("Rotina do dia a dia: Trabalho, Faculdade ou estudos.", "onboarding.ocupacao"),
            mem("Gosta de fazer no tempo livre: caminhar no parque.", "onboarding.lazer_bem_estar"),
            mem("Costuma ter contato no dia a dia com: colegas de trabalho ou estudo, familiares.", "onboarding.convivio_social"),
            mem("Declarou que costuma gerar preocupação, estresse ou cansaço: prazos apertados.", "onboarding.situacoes_desafiadoras"),
        ]
        q = {e.id: r.pergunta(e, perfil) for e in r.ETAPAS}
        self.assertEqual(q["ocupacao"], "Como anda o trabalho e a faculdade?")
        self.assertEqual(q["lazer_bem_estar"], "Sobre caminhar no parque, que você gosta de fazer no tempo livre: como foi isso hoje?")
        self.assertEqual(q["convivio_social"], "Você teve contato hoje com colegas de trabalho ou estudo, familiares?")
        self.assertEqual(q["situacoes_desafiadoras"], "Sobre prazos apertados: como você tem lidado com isso hoje?")
        self.assertEqual(q["sono"], r.GERAIS["sono"])
        for texto in q.values():
            self.assertEqual(texto.count("?"), 1)

    def test_item_arquivado_ou_com_outro_modelo_cai_na_pergunta_geral(self):
        perfil = [mem("Texto em outro formato.", "onboarding.lazer_bem_estar")]
        self.assertEqual(r.pergunta(self.etapa("lazer_bem_estar"), perfil), r.GERAIS["lazer_bem_estar"])

    def test_usa_o_item_mais_recente_do_perfil(self):
        antigo, novo = mem("Gosta de yoga.", dia=1), mem("Gosta de corrida.", dia=9)
        self.assertIn("corrida", r.pergunta(self.etapa("lazer_bem_estar"), [antigo, novo]))

    def test_cada_pergunta_e_uma_so(self):
        for e in r.ETAPAS:
            self.assertEqual(r.pergunta(e, []).count("?"), 1, e.id)


class TestPasso(unittest.TestCase):
    def test_o_numero_de_respostas_do_assistente_define_a_etapa(self):
        ro = r.Roteiro()
        for n in range(5):
            hist = [m for i in range(n) for m in (msg("usuario", "x", 2 * i), msg("assistente", "y", 2 * i + 1))]
            p = ro.passo(hist, [])
            self.assertEqual((p.numero, p.etapa.id, p.concluido), (n + 1, r.ETAPAS[n].id, False))
        hist = [m for i in range(5) for m in (msg("usuario", "x", 2 * i), msg("assistente", "y", 2 * i + 1))]
        p = ro.passo(hist, [])
        self.assertTrue(p.concluido)
        self.assertEqual((p.numero, p.pergunta), (0, ""))

    def test_orientacao_de_risco_nao_avanca_o_roteiro(self):
        ro = r.Roteiro(orientacoes_fixas=(ORIENTACAO_RISCO,))
        hist = [msg("usuario", "oi", 0), msg("assistente", "Olá.\n\nComo anda o trabalho?", 1),
                msg("usuario", "x", 2), msg("assistente", ORIENTACAO_RISCO, 3)]
        self.assertEqual(ro.passo(hist, []).numero, 2)


class TestTexto(unittest.TestCase):
    def test_remove_perguntas_do_modelo_e_mantem_o_comentario(self):
        self.assertEqual(r.sem_perguntas("Entendi. Parece um dia puxado. Como foi o trabalho?"), "Entendi. Parece um dia puxado.")
        self.assertEqual(r.sem_perguntas("Quer me contar mais?"), "")

    def test_compor_acrescenta_a_pergunta_do_roteiro_ao_pe_da_letra(self):
        p = r.Passo(1, r.ETAPAS[0], "Como anda o trabalho?")
        self.assertEqual(r.compor("Oi! Que bom te ver. Tudo bem?", p), "Oi! Que bom te ver.\n\nComo anda o trabalho?")
        self.assertEqual(r.compor("Quer falar mais?", p), "Como anda o trabalho?")

    def test_sem_passo_ou_concluido_a_resposta_do_modelo_passa_intacta(self):
        self.assertEqual(r.compor("Como você está?", None), "Como você está?")
        self.assertEqual(r.compor("Como você está?", r.Passo(0, None, "", concluido=True)), "Como você está?")

    def test_pedido_para_encerrar(self):
        for fala in ("quero encerrar por hoje", "tchau!", "Chega por hoje", "não quero mais conversar"):
            self.assertTrue(r.quer_encerrar(fala), fala)
        for fala in ("hoje foi corrido", "dormi mal"):
            self.assertFalse(r.quer_encerrar(fala), fala)

    def test_instrucao_ao_modelo_nao_revela_a_pergunta_nem_o_perfil(self):
        p = r.Passo(2, r.ETAPAS[1], "Você registrou no seu perfil: “Gosta de caminhar”. Como foi isso hoje?")
        texto = r.instrucao_para_o_modelo(p)
        self.assertIn("Lazer e bem-estar", texto)
        self.assertNotIn("caminhar", texto)
        self.assertNotIn(p.pergunta, texto)


class TestNoTurno(Base):
    """O serviço de turno completo, com modelo roteirizado e o histórico real da conversa."""

    def montar_com_roteiro(self, respostas_do_modelo, roteiro=None):
        # `montar(roteiro, ...)` chama o script do modelo de `roteiro`; o Roteiro do check-in entra depois.
        self.montar(respostas_do_modelo)
        self.servico.roteiro = roteiro or r.Roteiro(orientacoes_fixas=(ORIENTACAO_RISCO,))

    def conversar(self, falas, respostas_do_modelo, perfil=()):
        self.montar_com_roteiro(list(respostas_do_modelo))
        for m in perfil:
            self.perfil.criar(m)
        saidas = []
        for i, fala in enumerate(falas):
            res = self.turno(fala, turno_id=f"trn_{i}", conversa_id="cv_1")
            saidas.append(res)
            self.chat.mensagens.append(msg("usuario", fala, 2 * i))
            self.chat.mensagens.append(msg("assistente", res.resposta, 2 * i + 1))
        return saidas

    def test_as_cinco_perguntas_saem_na_ordem_e_depois_o_roteiro_termina(self):
        modelo = ["Entendi. Como você se sente?"] * 6  # o modelo tenta perguntar por conta própria: é removido
        saidas = self.conversar(["oi", "tudo certo", "corri", "vi amigos", "dormi mal", "só o prazo"], modelo)
        perguntas = [s.resposta.split("\n\n")[-1] for s in saidas[:5]]
        self.assertEqual(perguntas, [r.GERAIS[e.id] for e in r.ETAPAS])
        for s in saidas[:5]:
            self.assertEqual(s.resposta.count("?"), 1)
            self.assertTrue(s.resposta.startswith("Entendi."))
        self.assertEqual(saidas[5].resposta, "Entendi. Como você se sente?")  # roteiro concluído: conversa livre

    def test_o_modelo_nao_recebe_a_pergunta_so_o_tema_da_etapa(self):
        self.conversar(["oi"], ["Olá."], perfil=[mem("Trabalha com design.")])
        sistema = self.modelo.chamadas[0][0].content
        self.assertIn("Roteiro do check-in", sistema)
        self.assertIn("Ocupação", sistema)
        self.assertNotIn("Como anda o trabalho?", sistema)

    def test_pergunta_usa_o_perfil_da_pessoa(self):
        saidas = self.conversar(["oi"], ["Olá."], perfil=[mem("Trabalha com design.")])
        self.assertTrue(saidas[0].resposta.endswith("Como anda o trabalho?"))

    def test_pedido_para_encerrar_nao_recebe_pergunta(self):
        saidas = self.conversar(["oi", "quero encerrar por hoje"], ["Olá.", "Combinado, até a próxima."])
        self.assertTrue(saidas[0].resposta.endswith("?"))
        self.assertEqual(saidas[1].resposta, "Combinado, até a próxima.")

    def test_alerta_de_risco_interrompe_sem_pergunta_e_sem_chamar_o_modelo(self):
        self.montar_com_roteiro(["nunca usado"])
        self.triagem.decisao = "alerta"
        res = self.turno("oi", conversa_id="cv_1")
        self.assertEqual(res.estado, "interrompido_por_risco")
        self.assertNotIn("?", res.resposta)
        self.assertEqual(self.servico.chamadas_agente, 0)

    def test_marcador_de_nome_na_resposta_volta_a_ser_o_nome_da_pessoa(self):
        self.montar_com_roteiro(["Oi, [PESSOA_1]! Que bom te ver."], )
        self.servico.minimizar = True
        res = self.turno("Oi, aqui é a Rafaela Souza", conversa_id="cv_1")
        self.assertNotIn("PESSOA_", res.resposta)
        self.assertTrue(res.resposta.startswith("Oi, Rafaela Souza!") or res.resposta.startswith("Oi, Rafaela!"), res.resposta)

    def test_modelo_sem_texto_so_com_ferramenta_ainda_recebe_a_pergunta_do_roteiro(self):
        self.montar_com_roteiro([""])
        res = self.turno("oi", conversa_id="cv_1")
        self.assertEqual((res.estado, res.resposta), ("respondido", r.GERAIS["ocupacao"]))

    def test_sem_roteiro_o_comportamento_e_o_de_antes(self):
        self.montar(["Como foi o seu dia?"])
        res = self.turno("oi", conversa_id="cv_1")
        self.assertEqual(res.resposta, "Como foi o seu dia?")

    def test_falha_ao_ler_o_historico_cai_na_conversa_livre(self):
        self.montar_com_roteiro(["Como foi o seu dia?"])
        original = self.chat.ultimas_mensagens

        def so_a_janela_do_roteiro_falha(conversa_id, limite):
            if limite > 12:  # a janela do roteiro; o histórico do agente (12) segue funcionando
                raise ConnectionError("fora")
            return original(conversa_id, limite)

        self.chat.ultimas_mensagens = so_a_janela_do_roteiro_falha
        res = self.turno("oi", conversa_id="cv_1")
        self.assertEqual((res.estado, res.resposta), ("respondido", "Como foi o seu dia?"))


if __name__ == "__main__":
    unittest.main()
