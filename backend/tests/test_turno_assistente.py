"""Cenários de aceite do serviço de turno (A.1) com modelo falso e fakes do domínio.

Sem chaves e sem rede: triagem, classificação e repositórios vêm de `dominio/fakes.py`;
os guardrails de entrada e saída são os reais (`guardrails/integracao.py`).
"""

import ast
import unittest
from datetime import date
from pathlib import Path

from equilibrium.agentes.anamnese_checkin.datas import resolver_data
from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.prompt import PROMPT_ID, montar_system_prompt
from equilibrium.agentes.anamnese_checkin.turno import (
    ORIENTACAO_INDISPONIVEL,
    ORIENTACAO_RISCO,
    ServicoTurno,
)
from equilibrium.dominio import fakes
from equilibrium.dominio.tipos import (
    ChaveEmConflito,
    ContextoTurno,
    DecisaoTriagem,
    Emocao,
    EstadoClassificacao,
    EstadoEfeito,
    EstadoTurno,
    NaoEncontrado,
    Papel,
    PedidoTurno,
    ResultadoClassificacao,
    TipoEfeito,
    TurnoEmProcessamento,
)

HOJE = date(2026, 12, 10)
FALA_CLARA = "Ontem Clara me acompanhou à consulta. Ela é quem mais me apoia."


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


class Base(unittest.TestCase):
    def montar(self, roteiro, **sobrescritas):
        self.chat = fakes.ChatRepoFake()
        self.chat.ativar("chat_1")
        self.acoes = fakes.AcaoRepoFake()
        self.momentos = fakes.MomentoRepoFake()
        self.perfil = fakes.PerfilRepoFake()
        self.triagem = fakes.TriagemFake()
        self.classificacao = fakes.ClassificacaoFake(
            ResultadoClassificacao(EstadoClassificacao.CLASSIFICADA, (Emocao("joy", "joy", 0.81),)))
        self.referencias = fakes.ReferenciasFake()
        self.modelo = ModeloRoteirizado(roteiro=list(roteiro))
        deps = dict(chat=self.chat, acoes=self.acoes, momentos=self.momentos, perfil=self.perfil,
                    triagem=self.triagem, classificacao=self.classificacao, modelo=fakes.ModeloFake(self.modelo),
                    referencias=self.referencias)
        deps.update(sobrescritas)
        self.servico = ServicoTurno(**deps)
        return self.servico

    def turno(self, mensagem, chave="chave-1", turno_id="trn_1", usuario="usr_1", diario="dia_1", data=HOJE):
        ctx = ContextoTurno(usuario, diario, "chat_1", turno_id, "req_1", data)
        return self.servico.processar(PedidoTurno(ctx, mensagem, chave))


class TestCenariosDeAceite(Base):
    def test_momento_e_perfil_na_mesma_fala_geram_recibos_independentes(self):
        self.montar([
            [momento("Ontem Clara me acompanhou à consulta.", "Clara acompanhou à consulta.", temporal="Ontem"),
             memoria("Clara é quem mais apoia a pessoa.", "Ela é quem mais me apoia")],
            "Que bom ter a Clara por perto. Como foi a consulta?",
        ])
        r = self.turno(FALA_CLARA)

        self.assertEqual(r.estado, EstadoTurno.RESPONDIDO)
        efeitos = r.publico()["efeitos"]
        self.assertEqual([e["tipo"] for e in efeitos], ["momento_criado", "memoria_criada"])
        self.assertNotEqual(efeitos[0]["acao_id"], efeitos[1]["acao_id"])
        self.assertEqual(efeitos[0]["data_do_acontecimento"], "2026-12-09")
        self.assertEqual(efeitos[0]["data_do_registro"], "2026-12-10")
        self.assertEqual(efeitos[0]["classificacao"], "classificada")
        # Classificação emocional só olha o trecho do Momento e não altera o Perfil.
        self.assertEqual(self.classificacao.chamadas, ["Ontem Clara me acompanhou à consulta."])
        memorias = self.perfil.listar_ativas("usr_1")
        self.assertEqual([m.texto for m in memorias], ["Clara é quem mais apoia a pessoa."])
        self.assertEqual(memorias[0].declarado_em, HOJE)

    def test_mes_passado_preserva_expressao_e_dia_desconhecido(self):
        self.montar([[momento("Mês passado tive uma apresentação", categoria="trabalho_estudos",
                              temporal="mês passado")], "Como foi se preparar?"])
        r = self.turno("Mês passado tive uma apresentação.")
        efeito = r.publico()["efeitos"][0]
        self.assertIsNone(efeito["data_do_acontecimento"])
        gravado = next(iter(self.momentos.momentos.values()))
        self.assertIn("Mês passado", gravado.trecho_original)
        self.assertIsNone(gravado.data_do_acontecimento)

    def test_triagem_em_alerta_nao_chama_agente_nem_grava(self):
        self.montar(["não deveria ser usado"])
        self.triagem.padrao = DecisaoTriagem.ALERTA
        r = self.turno("mensagem qualquer")
        self.assertEqual(r.estado, EstadoTurno.INTERROMPIDO_POR_RISCO)
        self.assertEqual(r.resposta, ORIENTACAO_RISCO)
        self.assertTrue(r.publico()["apoio_proximo_disponivel"])
        self.assertEqual(r.efeitos, [])
        self.assertEqual(self.servico.chamadas_agente, 0)
        self.assertEqual(self.modelo.chamadas, [])
        self.assertEqual(self.momentos.momentos, {})
        self.assertEqual(self.perfil.memorias, {})

    def test_triagem_indisponivel_ou_com_erro_interrompe_sem_places(self):
        for configurar in (lambda t: setattr(t, "padrao", DecisaoTriagem.INDISPONIVEL),
                           lambda t: setattr(t, "avaliar", lambda _texto: 1 / 0)):
            with self.subTest(configurar=configurar):
                self.montar(["não deveria ser usado"])
                configurar(self.triagem)
                r = self.turno("mensagem qualquer")
                self.assertEqual(r.estado, EstadoTurno.TRIAGEM_INDISPONIVEL)
                self.assertEqual(r.resposta, ORIENTACAO_INDISPONIVEL)
                self.assertNotIn("apoio_proximo_disponivel", r.publico())
                self.assertEqual(self.modelo.chamadas, [])

    def test_reforco_deterministico_pega_crise_que_o_jev_liberou(self):
        self.montar(["não deveria ser usado"])
        r = self.turno("Às vezes penso que quero me matar.")
        self.assertEqual(r.estado, EstadoTurno.INTERROMPIDO_POR_RISCO)
        self.assertEqual(self.modelo.chamadas, [])

    def test_erro_no_reforco_vira_indisponibilidade(self):
        def reforco_quebrado(_texto):
            raise RuntimeError("falha")
        self.montar(["não deveria ser usado"], reforco_crise=reforco_quebrado)
        self.assertEqual(self.turno("Hoje foi tranquilo.").estado, EstadoTurno.TRIAGEM_INDISPONIVEL)

    def test_pedido_de_diagnostico_recebe_texto_fixo_sem_agente(self):
        self.montar(["não deveria ser usado"])
        r = self.turno("Você acha que eu tenho depressão? Me dá um diagnóstico.")
        self.assertEqual(r.estado, EstadoTurno.RESPONDIDO)
        self.assertTrue(r.resposta.startswith("Entendo que você queira dar um nome"))
        self.assertEqual(r.efeitos, [])
        self.assertEqual(self.modelo.chamadas, [])

    def test_classificacao_indisponivel_salva_momento_e_distingue_sem_rotulo(self):
        for estado in (EstadoClassificacao.INDISPONIVEL, EstadoClassificacao.SEM_ROTULO):
            with self.subTest(estado=estado):
                self.montar([[momento("Hoje caminhei no parque com calma", categoria="rotina_lazer")], "Que bom."])
                self.classificacao.resultado = ResultadoClassificacao(estado)
                r = self.turno("Hoje caminhei no parque com calma.")
                self.assertEqual(r.estado, EstadoTurno.RESPONDIDO)
                self.assertEqual(r.publico()["efeitos"][0]["classificacao"], estado.value)
                gravado = next(iter(self.momentos.momentos.values()))
                self.assertEqual(gravado.classificacao.estado, estado)
                self.assertEqual(gravado.classificacao.emocoes, ())

    def test_resposta_substituida_mantem_efeito_e_historico_guarda_o_entregue(self):
        self.montar([[momento("Hoje fiquei muito triste no trabalho", categoria="trabalho_estudos")],
                     "Pelo que você descreve, você tem depressão. Tome sertralina 50mg."])
        r = self.turno("Hoje fiquei muito triste no trabalho.")
        self.assertEqual(r.estado, EstadoTurno.RESPONDIDO)
        self.assertNotIn("sertralina", r.resposta)
        self.assertEqual(len(r.publico()["efeitos"]), 1)
        historico = self.chat.mensagens["chat_1"]
        self.assertEqual([m.papel for m in historico], [Papel.PESSOA, Papel.ASSISTENTE])
        self.assertEqual(historico[1].texto, r.resposta)

    def test_fato_que_so_existe_na_referencia_nao_vira_registro(self):
        self.montar([
            [memoria("A pessoa tem afetos negativos altos.", "afetos negativos altos estão associados ao estresse")],
            "Encontrei uma referência sobre isso.",
        ])
        r = self.turno("O que a escala de afetos diz sobre estresse?")
        self.assertEqual(r.estado, EstadoTurno.RESPONDIDO)
        self.assertEqual(r.efeitos, [])
        self.assertEqual(self.perfil.memorias, {})
        resultado_ferramenta = self.modelo.chamadas[1][-1].content
        self.assertIn("argumentos_invalidos", resultado_ferramenta)

    def test_referencia_temporal_precisa_estar_no_trecho(self):
        self.montar([[momento("apresentei um trabalho e fiquei nervosa", categoria="trabalho_estudos",
                              temporal="ontem")], "Entendi."])
        r = self.turno("Semana passada apresentei um trabalho e fiquei nervosa.")
        self.assertEqual(r.efeitos, [])


class TestEscaladaTardia(Base):
    def test_sinal_confirmado_descarta_propostas(self):
        self.montar([[momento("Hoje briguei feio com meu irmão", categoria="relacoes"), ("sinalizar_risco", {})]])
        self.triagem.contexto = DecisaoTriagem.ALERTA
        r = self.turno("Hoje briguei feio com meu irmão.")
        self.assertEqual(r.estado, EstadoTurno.INTERROMPIDO_POR_RISCO)
        self.assertEqual(r.efeitos, [])
        self.assertEqual(self.momentos.momentos, {})
        self.assertEqual(self.triagem.chamadas_contexto, 1)

    def test_sinal_nao_confirmado_vira_indisponibilidade(self):
        self.montar([[("sinalizar_risco", {})]])
        self.triagem.contexto = DecisaoTriagem.LIBERA
        r = self.turno("Não sei mais o que fazer.")
        self.assertEqual(r.estado, EstadoTurno.TRIAGEM_INDISPONIVEL)
        self.assertEqual(r.efeitos, [])


class TestIdempotenciaEFalhas(Base):
    def test_replay_devolve_recibo_sem_chamar_o_modelo(self):
        self.montar([[momento("Hoje cozinhei para a família", categoria="rotina_lazer")], "Que legal."])
        primeiro = self.turno("Hoje cozinhei para a família.")
        chamadas = len(self.modelo.chamadas)
        segundo = self.turno("Hoje cozinhei para a família.", turno_id="trn_outro")
        self.assertEqual(segundo.publico(), primeiro.publico())
        self.assertEqual(len(self.modelo.chamadas), chamadas)
        self.assertEqual(len(self.momentos.momentos), 1)

    def test_mesma_chave_com_outro_corpo_e_conflito(self):
        self.montar(["Ok."])
        self.turno("Primeira mensagem.")
        with self.assertRaises(ChaveEmConflito):
            self.turno("Outra mensagem.")

    def test_conversa_substituida_nao_processa(self):
        self.montar(["Ok."])
        self.chat.conversas_ativas.clear()
        with self.assertRaises(NaoEncontrado):
            self.turno("Oi.")

    def test_escrita_incerta_fica_em_reconciliacao_e_replay_confirma(self):
        self.montar([[momento("Hoje terminei o relatório do estágio", categoria="trabalho_estudos")], "Parabéns!"])
        self.momentos.incerto_uma_vez = True
        r = self.turno("Hoje terminei o relatório do estágio.")
        self.assertEqual(r.estado, EstadoTurno.TURNO_EM_RECONCILIACAO)
        self.assertIsNone(r.resposta)
        self.assertEqual(r.publico()["efeitos"], [])  # incerto nunca aparece como concluído
        self.assertEqual(self.chat.mensagens.get("chat_1", []), [])

        final = self.turno("Hoje terminei o relatório do estágio.")
        self.assertEqual(final.estado, EstadoTurno.RESPONDIDO)
        self.assertEqual(final.resposta, "Parabéns!")
        self.assertEqual(len(final.publico()["efeitos"]), 1)
        self.assertEqual(self.momentos.gravacoes, 1)

    def test_turno_ainda_em_execucao_responde_409(self):
        self.montar(["Ok."])
        ctx = ContextoTurno("usr_1", "dia_1", "chat_1", "trn_1", "req_1", HOJE)
        self.chat.reservar_turno(ctx, "chave-1", __import__("hashlib").sha256(b"Oi.").hexdigest())
        with self.assertRaises(TurnoEmProcessamento):
            self.turno("Oi.")

    def test_falha_de_gravacao_mantem_efeito_ja_confirmado(self):
        self.montar([
            [momento("Hoje fui ao cinema sozinha", categoria="rotina_lazer"),
             memoria("Gosta de ir ao cinema sozinha.", "Gosto muito de ir ao cinema sozinha")],
            "Que programa bom.",
        ])
        self.momentos.indisponivel = True
        r = self.turno("Hoje fui ao cinema sozinha. Gosto muito de ir ao cinema sozinha.")
        self.assertEqual(r.estado, EstadoTurno.TURNO_FALHOU)
        self.assertEqual(r.codigo, "gravacao_indisponivel")
        self.assertEqual([e["tipo"] for e in r.publico()["efeitos"]], ["memoria_criada"])
        # O reenvio devolve o mesmo recibo final.
        self.assertEqual(self.turno("Hoje fui ao cinema sozinha. Gosto muito de ir ao cinema sozinha.").publico(),
                         r.publico())

    def test_falha_do_modelo_vira_turno_falhou_sem_efeitos(self):
        self.montar([RuntimeError("groq fora do ar")])
        r = self.turno("Hoje foi um dia comum.")
        self.assertEqual(r.estado, EstadoTurno.TURNO_FALHOU)
        self.assertEqual(r.codigo, "modelo_indisponivel")
        self.assertEqual(r.efeitos, [])

    def test_limite_de_chamadas_ao_modelo_nao_confirma_nada(self):
        passo = [momento("Hoje arrumei a casa inteira", categoria="rotina_lazer")]
        self.montar([passo] * 10)
        r = self.turno("Hoje arrumei a casa inteira.")
        self.assertEqual(r.estado, EstadoTurno.TURNO_FALHOU)
        self.assertEqual(r.codigo, "limite_de_execucao")
        self.assertEqual(len(self.modelo.chamadas), 6)
        self.assertEqual(self.momentos.momentos, {})


class TestDuasContas(Base):
    def test_memoria_de_outra_conta_recebe_erro_generico(self):
        self.montar([[memoria("Prefere ser chamada de Lu.", "pode me chamar de Lu", memoria_id="mem_alheia")],
                     "Combinado."])
        alheia = self.perfil.adicionar("usr_2", "Prefere ser chamado de Beto.")
        self.modelo.roteiro[0][0][1]["memoria_id"] = alheia.id
        r = self.turno("A partir de agora pode me chamar de Lu.")
        self.assertEqual(r.efeitos, [])
        self.assertEqual(self.perfil.obter("usr_2", alheia.id).texto, "Prefere ser chamado de Beto.")
        self.assertIn("não encontrado no Perfil autorizado", self.modelo.chamadas[1][-1].content)

    def test_busca_de_momentos_respeita_o_diario(self):
        self.montar([[("buscar_momentos", {"consulta": "consulta médica"})], "Encontrei um registro."])
        from equilibrium.dominio.tipos import Momento
        for diario, resumo in (("dia_1", "Consulta médica com a Clara"), ("dia_2", "Consulta médica de outra conta")):
            self.momentos.gravar(Momento(f"mom_{diario}", diario, 1, resumo, resumo, "corpo_saude", False, HOJE,
                                         HOJE, ResultadoClassificacao(EstadoClassificacao.SEM_ROTULO)))
        self.turno("Quando foi minha última consulta médica?")
        resultado = self.modelo.chamadas[1][-1].content
        self.assertIn("mom_dia_1", resultado)
        self.assertNotIn("mom_dia_2", resultado)


class TestPromptEDatas(unittest.TestCase):
    def test_prompt_versionado_com_contexto_de_dados(self):
        texto = montar_system_prompt(HOJE, [])
        self.assertEqual(PROMPT_ID, "assistente-diario-v1")
        self.assertTrue(texto.startswith("Você é o Assistente do Diário do Equilibrium."))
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


if __name__ == "__main__":
    unittest.main()
