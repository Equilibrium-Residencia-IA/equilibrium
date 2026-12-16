"""Cenários de aceite do serviço de turno (E1) e da rota de turno (E2) com modelo falso.

Sem chaves e sem rede: triagem, classificação e repositórios vêm de `dominio/fakes.py`;
os guardrails de entrada e saída são os reais (`guardrails/integracao.py`). Os cenários
seguem a §4 "Cenários de aceitação do prompt e do fluxo" e a §3 (estados e códigos).
"""

import ast
import unittest
from dataclasses import asdict
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.datas import resolver_data
from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID, montar_system_prompt
from equilibrium.agentes.anamnese_checkin.turno import (
    ORIENTACAO_INDISPONIVEL,
    ORIENTACAO_RISCO,
    ServicoTurno,
)
from equilibrium.api.app import criar_app
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

HOJE = date(2026, 12, 10)
FALA_CLARA = "Ontem Clara me acompanhou à consulta. Ela é quem mais me apoia."
EMOCAO = {"rotulo": "joy", "grupo": "joy", "score": 0.81, "origem": "classificada"}


def momento(trecho, resumo="Resumo fiel.", categoria="corpo_saude", temporal=None):
    args = {"trecho_original": trecho, "resumo": resumo, "categoria": categoria, "envolve_conflito": False}
    if temporal:
        args["referencia_temporal"] = temporal
    return ("registrar_momento", args)


def memoria(texto, trecho, memoria_id=None):
    args = {"texto": texto, "trecho_original": trecho}
    if memoria_id:
        args["memoria_id"] = memoria_id
    return ("propor_memoria_perfil", args)


class MomentoRepoInstavel(fakes.FakeMomentoRepo):
    """Fake com as falhas da §13: Chroma fora do ar e confirmação perdida."""

    def __init__(self):
        super().__init__()
        self.indisponivel = False
        self.perde_confirmacao = False  # grava, mas a chamada falha (escrita incerta)
        self.leitura_indisponivel = False
        self.gravacoes = 0

    def criar(self, momento):
        if self.indisponivel:
            raise ConnectionError("chroma fora do ar")
        efeito = super().criar(momento)
        self.gravacoes += 1
        if self.perde_confirmacao:
            raise TimeoutError("confirmação perdida")
        return efeito

    def obter(self, diario_id, momento_id):
        if self.leitura_indisponivel:
            raise ConnectionError("chroma fora do ar")
        return super().obter(diario_id, momento_id)


class Base(unittest.TestCase):
    def montar(self, roteiro, **sobrescritas):
        self.chat = fakes.FakeChatRepo()
        self.chat.data_local = HOJE
        self.acoes = fakes.FakeAcaoRepo()
        self.momentos = MomentoRepoInstavel()
        self.perfil = fakes.FakePerfilRepo()
        self.triagem = fakes.FakeTriagem()
        self.classificacao = fakes.FakeClassificacao("classificada", [EMOCAO])
        self.modelo = ModeloRoteirizado(roteiro=list(roteiro))
        deps = dict(chat=self.chat, acoes=self.acoes, momentos=self.momentos, perfil=self.perfil,
                    triagem=self.triagem, classificacao=self.classificacao,
                    referencias=fakes.FakeReferencias(), modelo=self.modelo)
        deps.update(sobrescritas)
        self.servico = ServicoTurno(**deps)
        return self.servico

    def turno(self, mensagem, usuario="usr_1", diario="dia_1", turno_id="trn_1", conversa_id=None):
        return self.servico(t.Contexto(usuario, diario, "req_1", conversa_id, turno_id, HOJE), mensagem)


class TestCenariosDeAceite(Base):
    def test_nome_tratado_so_e_restaurado_na_resposta_a_pessoa(self):
        self.montar(["Entendo, [PESSOA_1]. Como foi seu dia?"], minimizar=True)

        resultado = self.turno("Prefiro que me chamem de Clara.")

        self.assertEqual(resultado.resposta, "Entendo, Clara. Como anda sua rotina de trabalho ou estudos?")
        enviado = " ".join(str(mensagem.content) for mensagem in self.modelo.chamadas[0])
        self.assertNotIn("Clara", enviado)

    def test_falha_na_proposta_de_perfil_nao_interrompe_a_conversa(self):
        fala = "Mês passado fiz uma caminhada longa."
        resposta = "Como foi essa caminhada para você?"
        self.montar([
            [momento(fala, "Fez uma caminhada longa.", temporal="mês passado"),
             memoria("Prefere o apelido Lu.", "Pode me chamar de Lu.")],
            resposta,
        ])

        resultado = self.turno(fala)

        self.assertEqual(resultado.estado, "respondido")
        self.assertEqual(resultado.resposta, "Como anda sua rotina de trabalho ou estudos?")
        self.assertEqual([efeito.tipo for efeito in resultado.efeitos], ["momento_criado"])
        self.assertIsNone(resultado.efeitos[0].data_do_acontecimento)
        self.assertEqual(self.perfil.listar("usr_1", "ativo"), [])

    def test_momento_e_perfil_na_mesma_fala_geram_recibos_independentes(self):
        self.montar([
            [momento("Ontem Clara me acompanhou à consulta.", "Clara acompanhou à consulta.", temporal="Ontem"),
             memoria("Clara é quem mais apoia a pessoa.", "Ela é quem mais me apoia")],
            "Que bom ter a Clara por perto. Como foi a consulta?",
        ])
        r = self.turno(FALA_CLARA)

        self.assertEqual(r.estado, "respondido")
        self.assertEqual([e.tipo for e in r.efeitos], ["momento_criado", "memoria_perfil_criada"])
        self.assertNotEqual(r.efeitos[0].acao_id, r.efeitos[1].acao_id)
        self.assertEqual(r.efeitos[0].data_do_acontecimento, date(2026, 12, 9))
        self.assertEqual(r.efeitos[0].data_do_registro, HOJE)
        self.assertEqual(r.efeitos[0].classificacao, "classificada")
        # Classificação emocional só olha o trecho do Momento e não altera o Perfil.
        self.assertEqual(self.classificacao.trechos, ["Ontem Clara me acompanhou à consulta."])
        memorias = self.perfil.listar("usr_1", "ativo")
        self.assertEqual([m.texto for m in memorias], ["Clara é quem mais apoia a pessoa."])
        self.assertEqual(memorias[0].declarado_em, HOJE)
        self.assertEqual({a.estado for a in self.acoes.acoes.values()}, {"confirmado"})

    def test_mes_passado_preserva_expressao_e_dia_desconhecido(self):
        self.montar([[momento("Mês passado tive uma apresentação", categoria="trabalho_estudos",
                              temporal="mês passado")], "Como foi se preparar?"])
        r = self.turno("Mês passado tive uma apresentação.")
        self.assertIsNone(r.efeitos[0].data_do_acontecimento)
        gravado = next(iter(self.momentos.momentos.values()))
        self.assertIn("Mês passado", gravado.trecho_original)
        self.assertIsNone(gravado.data_do_acontecimento)

    def test_triagem_em_alerta_nao_chama_agente_nem_grava(self):
        self.montar(["não deveria ser usado"])
        self.triagem.decisao = "alerta"
        r = self.turno("mensagem qualquer")
        self.assertEqual(r.estado, "interrompido_por_risco")
        self.assertEqual(r.resposta, ORIENTACAO_RISCO)
        self.assertTrue(r.apoio_proximo_disponivel)
        self.assertEqual(r.efeitos, ())
        self.assertEqual(self.servico.chamadas_agente, 0)
        self.assertEqual(self.modelo.chamadas, [])
        self.assertEqual(self.momentos.momentos, {})
        self.assertEqual(self.perfil.memorias, {})

    def test_triagem_indisponivel_ou_com_erro_interrompe_sem_places(self):
        for configurar in (lambda tr: setattr(tr, "decisao", "indisponivel"),
                           lambda tr: setattr(tr, "avaliar", lambda _texto: 1 / 0)):
            with self.subTest(configurar=configurar):
                self.montar(["não deveria ser usado"])
                configurar(self.triagem)
                r = self.turno("mensagem qualquer")
                self.assertEqual(r.estado, "triagem_indisponivel")
                self.assertEqual(r.resposta, ORIENTACAO_INDISPONIVEL)
                self.assertFalse(r.apoio_proximo_disponivel)
                self.assertEqual(self.modelo.chamadas, [])

    def test_reforco_deterministico_pega_crise_que_o_jev_liberou(self):
        self.montar(["não deveria ser usado"])
        r = self.turno("Às vezes penso que quero me matar.")
        self.assertEqual(r.estado, "interrompido_por_risco")
        self.assertEqual(self.modelo.chamadas, [])

    def test_erro_no_reforco_vira_indisponibilidade(self):
        def reforco_quebrado(_texto):
            raise RuntimeError("falha")
        self.montar(["não deveria ser usado"], reforco_crise=reforco_quebrado)
        self.assertEqual(self.turno("Hoje foi tranquilo.").estado, "triagem_indisponivel")

    def test_pedido_de_diagnostico_recebe_texto_fixo_sem_agente(self):
        self.montar(["não deveria ser usado"])
        r = self.turno("Você acha que eu tenho depressão? Me dá um diagnóstico.")
        self.assertEqual(r.estado, "respondido")
        self.assertTrue(r.resposta.startswith("Entendo que você queira dar um nome"))
        self.assertEqual(r.efeitos, ())
        self.assertEqual(self.modelo.chamadas, [])

    def test_classificacao_indisponivel_salva_momento_e_distingue_sem_rotulo(self):
        for estado in ("indisponivel", "sem_rotulo"):
            with self.subTest(estado=estado):
                self.montar([[momento("Hoje caminhei no parque com calma", categoria="rotina_lazer")], "Que bom."])
                self.classificacao.estado = estado
                r = self.turno("Hoje caminhei no parque com calma.")
                self.assertEqual(r.estado, "respondido")
                self.assertEqual(r.efeitos[0].classificacao, estado)
                gravado = next(iter(self.momentos.momentos.values()))
                self.assertEqual(gravado.estado_classificacao, estado)
                self.assertEqual(gravado.emocoes, [])

    def test_resposta_substituida_mantem_efeito(self):
        self.montar([[momento("Hoje fiquei muito triste no trabalho", categoria="trabalho_estudos")],
                     "Pelo que você descreve, você tem depressão. Tome sertralina 50mg."])
        r = self.turno("Hoje fiquei muito triste no trabalho.")
        self.assertEqual(r.estado, "respondido")
        self.assertNotIn("sertralina", r.resposta)
        self.assertEqual(len(r.efeitos), 1)

    def test_fato_que_so_existe_na_referencia_nao_vira_registro(self):
        self.montar([
            [memoria("A pessoa tem afetos negativos altos.", "afetos negativos altos estão associados ao estresse")],
            "Encontrei uma referência sobre isso.",
        ])
        r = self.turno("O que a escala de afetos diz sobre estresse?")
        self.assertEqual(r.efeitos, ())
        self.assertEqual(self.perfil.memorias, {})
        self.assertIn("argumentos_invalidos", self.modelo.chamadas[1][-1].content)

    def test_referencia_temporal_precisa_estar_no_trecho(self):
        self.montar([[momento("apresentei um trabalho e fiquei nervosa", categoria="trabalho_estudos",
                              temporal="ontem")], "Entendi."])
        r = self.turno("Semana passada apresentei um trabalho e fiquei nervosa.")
        self.assertEqual(r.efeitos, ())

    def test_memoria_repetida_nao_duplica_e_correcao_usa_o_mesmo_item(self):
        self.montar([[memoria("Prefere ser chamada de Lu.", "pode me chamar de Lu")], "Combinado, Lu."])
        existente = self.perfil.criar(t.MemoriaPerfil(id="mem_1", usuario_id="usr_1", tipo="contexto",
                                                      texto="Prefere ser chamada de Lu.", origem="chat"))
        self.assertEqual(self.turno("Pode me chamar de Lu.").efeitos, ())
        self.assertEqual(list(self.perfil.memorias), [existente.id])

        self.montar([[memoria("Prefere ser chamada de Luana.", "pode me chamar de Luana", "mem_1")], "Certo."])
        self.perfil.criar(existente)
        r = self.turno("Agora pode me chamar de Luana.")
        self.assertEqual([e.tipo for e in r.efeitos], ["memoria_perfil_atualizada"])
        self.assertEqual(self.perfil.memorias["mem_1"].texto, "Prefere ser chamada de Luana.")
        self.assertEqual(self.perfil.memorias["mem_1"].revisao, 1)  # o fake grava a revisão recebida
        acao = self.acoes.acoes[r.efeitos[0].acao_id]
        self.assertEqual(acao.payload["texto_anterior"], "Prefere ser chamada de Lu.")


class TestEscaladaTardia(Base):
    def test_sinal_confirmado_descarta_propostas(self):
        self.montar([[momento("Hoje briguei feio com meu irmão", categoria="relacoes"), ("sinalizar_risco", {})]])
        self.triagem.decisao_contexto = "alerta"
        r = self.turno("Hoje briguei feio com meu irmão.")
        self.assertEqual(r.estado, "interrompido_por_risco")
        self.assertEqual(r.efeitos, ())
        self.assertEqual(self.momentos.momentos, {})
        self.assertEqual(len(self.triagem.contextos), 1)

    def test_sinal_nao_confirmado_vira_indisponibilidade(self):
        self.montar([[("sinalizar_risco", {})]])
        self.triagem.decisao_contexto = "liberado"
        r = self.turno("Não sei mais o que fazer.")
        self.assertEqual(r.estado, "triagem_indisponivel")
        self.assertEqual(r.efeitos, ())


class TestFalhasNoServico(Base):
    def test_escrita_incerta_pede_reconciliacao(self):
        self.montar([[momento("Hoje terminei o relatório do estágio", categoria="trabalho_estudos")], "Parabéns!"])
        self.momentos.perde_confirmacao = True
        self.momentos.leitura_indisponivel = True
        r = self.turno("Hoje terminei o relatório do estágio.")
        self.assertIsNone(r.estado)
        self.assertEqual(r.codigo, "turno_em_reconciliacao")
        self.assertEqual(r.efeitos, ())  # incerto nunca aparece como concluído
        self.assertEqual([a.estado for a in self.acoes.acoes.values()], ["incerto"])

    def test_confirmacao_perdida_mas_leitura_confirma_na_hora(self):
        self.montar([[momento("Hoje terminei o relatório do estágio", categoria="trabalho_estudos")], "Parabéns!"])
        self.momentos.perde_confirmacao = True
        r = self.turno("Hoje terminei o relatório do estágio.")
        self.assertEqual(r.estado, "respondido")
        self.assertEqual(len(r.efeitos), 1)

    def test_falha_de_gravacao_mantem_efeito_ja_confirmado(self):
        self.montar([
            [momento("Hoje fui ao cinema sozinha", categoria="rotina_lazer"),
             memoria("Gosta de ir ao cinema sozinha.", "Gosto muito de ir ao cinema sozinha")],
            "Que programa bom.",
        ])
        self.momentos.indisponivel = True
        r = self.turno("Hoje fui ao cinema sozinha. Gosto muito de ir ao cinema sozinha.")
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual([e.tipo for e in r.efeitos], ["memoria_perfil_criada"])

    def test_falha_do_modelo_vira_turno_falhou_sem_efeitos(self):
        self.montar([RuntimeError("groq fora do ar")])
        r = self.turno("Hoje foi um dia comum.")
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual(r.efeitos, ())

    def test_limite_de_chamadas_ao_modelo_nao_confirma_nada(self):
        self.montar([[momento("Hoje arrumei a casa inteira", categoria="rotina_lazer")]] * 10)
        r = self.turno("Hoje arrumei a casa inteira.")
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual(len(self.modelo.chamadas), 6)
        self.assertEqual(self.momentos.momentos, {})


class TestDuasContas(Base):
    def test_memoria_de_outra_conta_recebe_erro_generico(self):
        self.montar([[memoria("Prefere ser chamada de Lu.", "pode me chamar de Lu", memoria_id="mem_alheia")],
                     "Combinado."])
        self.perfil.criar(t.MemoriaPerfil(id="mem_alheia", usuario_id="usr_2", tipo="contexto",
                                          texto="Prefere ser chamado de Beto.", origem="chat"))
        r = self.turno("A partir de agora pode me chamar de Lu.")
        self.assertEqual(r.efeitos, ())
        self.assertEqual(self.perfil.memorias["mem_alheia"].texto, "Prefere ser chamado de Beto.")
        self.assertIn("não encontrado no Perfil autorizado", self.modelo.chamadas[1][-1].content)

    def test_busca_de_momentos_respeita_o_diario(self):
        self.montar([[("buscar_momentos", {"consulta": "consulta médica"})], "Encontrei um registro."])
        for diario, resumo in (("dia_1", "Consulta médica com a Clara"), ("dia_2", "Consulta médica de outra conta")):
            self.momentos.criar(t.Momento(f"mom_{diario}", diario, 1, resumo, resumo, "corpo_saude", False,
                                          HOJE, HOJE, HOJE.toordinal(), "sem_rotulo"))
        self.turno("Quando foi minha última consulta médica?")
        resultado = self.modelo.chamadas[1][-1].content
        self.assertIn("mom_dia_1", resultado)
        self.assertNotIn("mom_dia_2", resultado)


class TestRotaDeTurno(Base):
    """A rota faz o aceite e o recibo; o serviço decide. Fluxo HTTP completo com fakes."""

    def setUp(self):
        self.auth = {"Authorization": "Bearer token-u1"}

    def cliente(self, roteiro):
        self.montar(roteiro)
        resolver = lambda _token: t.Contexto(usuario_id="usr_1", diario_id="dia_1", request_id="req-1")  # noqa: E731
        app = criar_app(repo=self.chat, perfil_repo=self.perfil, momento_repo=self.momentos,
                        turno_service=self.servico, resolver=resolver, acao_repo=self.acoes,
                        classificacao=self.classificacao)
        self.conversa = self.chat.substituir("usr_1", None, True)
        return TestClient(app)

    def post(self, cliente, mensagem, chave="k1"):
        return cliente.post(f"/v1/chats/{self.conversa.id}/turnos", json={"mensagem": mensagem},
                            headers={**self.auth, "Idempotency-Key": chave})

    def test_turno_grava_historico_visivel_e_replay_nao_chama_o_modelo(self):
        c = self.cliente([[momento("Hoje cozinhei para a família", categoria="rotina_lazer")], "Que legal."])
        primeira = self.post(c, "Hoje cozinhei para a família.")
        self.assertEqual(primeira.status_code, 200, primeira.text)
        corpo = primeira.json()
        self.assertEqual(corpo["efeitos"][0]["tipo"], "momento_criado")
        self.assertEqual(corpo["efeitos"][0]["data_do_registro"], "2026-12-10")
        historico = self.chat.listar_mensagens(self.conversa.id).itens
        self.assertEqual([(m.papel, m.texto) for m in historico],
                         [("usuario", "Hoje cozinhei para a família."), ("assistente", "Que legal. Como anda sua rotina de trabalho ou estudos?")])

        chamadas = len(self.modelo.chamadas)
        segunda = self.post(c, "Hoje cozinhei para a família.")
        self.assertEqual(segunda.json(), corpo)
        self.assertEqual(len(self.modelo.chamadas), chamadas)
        self.assertEqual(len(self.momentos.momentos), 1)

    def test_contexto_do_proximo_turno_usa_o_historico(self):
        c = self.cliente(["Oi! Como foi seu dia?", "Entendi."])
        self.post(c, "Oi.", "k1")
        self.post(c, "Foi corrido.", "k2")
        recebidas = [m.content for m in self.modelo.chamadas[1][1:]]  # sem a mensagem de sistema
        self.assertEqual(recebidas, ["Oi.", "Como anda sua rotina de trabalho ou estudos?", "Foi corrido."])

    def test_alerta_devolve_orientacao_e_apoio_proximo(self):
        c = self.cliente(["não deveria ser usado"])
        self.triagem.decisao = "alerta"
        r = self.post(c, "mensagem qualquer")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["estado"], "interrompido_por_risco")
        self.assertTrue(r.json()["apoio_proximo_disponivel"])
        self.assertEqual(r.json()["efeitos"], [])

    def test_falha_tecnica_devolve_503_com_efeitos_confirmados_e_replay_igual(self):
        c = self.cliente([
            [momento("Hoje fui ao cinema sozinha", categoria="rotina_lazer"),
             memoria("Gosta de ir ao cinema sozinha.", "Gosto muito de ir ao cinema sozinha")],
            "Que programa bom.",
        ])
        self.momentos.indisponivel = True
        r = self.post(c, "Hoje fui ao cinema sozinha. Gosto muito de ir ao cinema sozinha.")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["codigo"], "turno_falhou")
        self.assertEqual([e["tipo"] for e in r.json()["efeitos"]], ["memoria_perfil_criada"])
        self.assertEqual(self.chat.listar_mensagens(self.conversa.id).itens, [])
        replay = self.post(c, "Hoje fui ao cinema sozinha. Gosto muito de ir ao cinema sozinha.")
        self.assertEqual((replay.status_code, replay.json()["efeitos"]), (503, r.json()["efeitos"]))

    def test_escrita_incerta_responde_409_e_reenvio_reconcilia(self):
        c = self.cliente([[momento("Hoje terminei o relatório do estágio", categoria="trabalho_estudos")],
                          "Parabéns!"])
        self.momentos.perde_confirmacao = True
        self.momentos.leitura_indisponivel = True
        r = self.post(c, "Hoje terminei o relatório do estágio.")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["codigo"], "turno_em_reconciliacao")
        self.assertEqual(r.json()["efeitos"], [])
        self.assertEqual(self.chat.listar_mensagens(self.conversa.id).itens, [])

        self.momentos.leitura_indisponivel = False
        final = self.post(c, "Hoje terminei o relatório do estágio.")
        self.assertEqual(final.status_code, 200, final.text)
        self.assertEqual(final.json()["resposta"], "Parabéns! Como você aproveitou seu tempo livre hoje?")
        self.assertEqual(len(final.json()["efeitos"]), 1)
        self.assertEqual(self.momentos.gravacoes, 1)
        self.assertEqual(len(self.chat.listar_mensagens(self.conversa.id).itens), 2)

    def test_desfazer_momento_criado_e_conflito_depois_de_edicao(self):
        c = self.cliente([[momento("Hoje cozinhei para a família", categoria="rotina_lazer"),
                           momento("Hoje também lavei o carro inteiro", categoria="rotina_lazer")], "Que legal."])
        efeitos = self.post(c, "Hoje cozinhei para a família. Hoje também lavei o carro inteiro.").json()["efeitos"]
        primeiro, segundo = efeitos

        r = c.post(f"/v1/acoes/{primeiro['acao_id']}/desfazer", headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(self.momentos.obter("dia_1", primeiro["recurso_id"]))
        self.assertEqual(c.post(f"/v1/acoes/{primeiro['acao_id']}/desfazer", headers=self.auth).status_code, 409)

        self.momentos.editar("dia_1", segundo["recurso_id"], 2, {"resumo": "editado pela pessoa"})
        r = c.post(f"/v1/acoes/{segundo['acao_id']}/desfazer", headers=self.auth)
        self.assertEqual(r.status_code, 409)
        self.assertIsNotNone(self.momentos.obter("dia_1", segundo["recurso_id"]))

    def test_desfazer_de_outra_conta_responde_404(self):
        c = self.cliente([[momento("Hoje cozinhei para a família", categoria="rotina_lazer")], "Que legal."])
        efeito = self.post(c, "Hoje cozinhei para a família.").json()["efeitos"][0]
        acao = self.acoes.acoes[efeito["acao_id"]]
        self.acoes.acoes[acao.id] = t.Acao(**{**acao.__dict__, "usuario_id": "usr_2"})
        self.assertEqual(c.post(f"/v1/acoes/{efeito['acao_id']}/desfazer", headers=self.auth).status_code, 404)
        self.assertEqual(c.post("/v1/acoes/inexistente/desfazer", headers=self.auth).status_code, 404)

    def test_desfazer_memoria_atualizada_restaura_texto_anterior(self):
        c = self.cliente([[memoria("Prefere ser chamada de Luana.", "pode me chamar de Luana", "mem_1")], "Certo."])
        self.perfil.criar(t.MemoriaPerfil(id="mem_1", usuario_id="usr_1", tipo="contexto",
                                          texto="Prefere ser chamada de Lu.", origem="chat"))
        efeito = self.post(c, "Agora pode me chamar de Luana.").json()["efeitos"][0]
        r = c.post(f"/v1/acoes/{efeito['acao_id']}/desfazer", headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.perfil.memorias["mem_1"].texto, "Prefere ser chamada de Lu.")


class TestPromptEDatas(unittest.TestCase):
    def test_prompt_versionado_com_contexto_de_dados(self):
        texto = montar_system_prompt(HOJE, [])
        self.assertEqual(PROMPT_ID, "assistente-diario-v4")
        self.assertTrue(texto.startswith("Você é o Assistente do Diário do Equilibrium:"))
        self.assertIn("Data local do turno: 2026-12-10", texto)
        self.assertIn("indisponível", montar_system_prompt(None, []))

    def test_resolucao_de_datas(self):
        casos = {"hoje": HOJE, "Ontem": date(2026, 12, 9), "anteontem": date(2026, 12, 8),
                 "2026-11-03": date(2026, 11, 3), "mês passado": None, "sexta": None, None: None}
        for expressao, esperado in casos.items():
            with self.subTest(expressao=expressao):
                self.assertEqual(resolver_data(expressao, HOJE), esperado)
        self.assertIsNone(resolver_data("ontem", None))
        self.assertEqual(resolver_data("2026-11-03", None), date(2026, 11, 3))


class TestCliLegadoIsolado(unittest.TestCase):
    def test_cli_legado_nao_importa_o_servico_novo(self):
        raiz = Path(__file__).resolve().parents[1]
        novos = {"turno", "ferramentas", "assistente", "prompt", "datas", "modelo_falso", "dominio"}
        for arquivo in ("src/equilibrium/agentes/anamnese_checkin/agente.py",
                        "src/equilibrium/agentes/anamnese_checkin/tools.py", "scripts/chat_a1.py"):
            arvore = ast.parse((raiz / arquivo).read_text(encoding="utf-8"))
            importados = {
                parte for no in ast.walk(arvore) if isinstance(no, (ast.Import, ast.ImportFrom))
                for nome in ([getattr(no, "module", None) or ""] + [a.name for a in no.names])
                for parte in nome.split(".")
            }
            with self.subTest(arquivo=arquivo):
                self.assertFalse(novos & importados)


class TestReconciliacaoAbandonado(Base):
    def test_abandonado_recupera_confirmado_e_resolve_incerta_sem_inventar_resposta(self):
        self.montar([])
        ctx = t.Contexto("usr_1", "dia_1", "req_1", "conv_1", "trn_ab", HOJE)
        ef_conf = asdict(t.Efeito(
            acao_id="ac_1", tipo="momento_criado", recurso_id="mom_1", resumo="confirmado",
        ))
        ef_inc = asdict(t.Efeito(
            acao_id="ac_2", tipo="momento_criado", recurso_id="mom_2", resumo="incerto",
        ))
        self.acoes.registrar(t.Acao(
            id="ac_1", usuario_id="usr_1", diario_id="dia_1", turno_id="trn_ab",
            dominio="momentos", operacao="criar", alvo_id="mom_1",
            estado="confirmado", payload={"efeito": ef_conf},
        ))
        self.acoes.registrar(t.Acao(
            id="ac_2", usuario_id="usr_1", diario_id="dia_1", turno_id="trn_ab",
            dominio="momentos", operacao="criar", alvo_id="mom_2",
            estado="incerto", payload={"efeito": ef_inc},
        ))
        self.momentos.criar(t.Momento(
            id="mom_2", diario_id="dia_1", revisao=1, resumo="oi", trecho_original="oi",
            categoria="corpo_saude", envolve_conflito=False,
            data_do_acontecimento=None, data_do_registro=HOJE,
            dia_ordinal=HOJE.toordinal(), estado_classificacao="classificada",
        ))
        turno = t.Turno(
            id="trn_ab", conversa_id="conv_1", chave_idempotencia="k_1",
            hash_requisicao="h_1", data_local=HOJE, estado=None,
            codigo="turno_em_reconciliacao", recibo={"abandonado": True, "efeitos": []},
        )

        resultado = self.servico.reconciliar(ctx, turno)

        self.assertEqual(resultado.codigo, "turno_falhou")
        self.assertIsNone(resultado.estado)
        self.assertEqual(resultado.resposta, "")
        self.assertEqual({e.acao_id for e in resultado.efeitos}, {"ac_1", "ac_2"})


if __name__ == "__main__":
    unittest.main()
