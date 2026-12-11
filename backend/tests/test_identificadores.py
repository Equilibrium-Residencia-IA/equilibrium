"""Filtro de remoção de identificadores (A.3) e sua ligação com o classificador emocional."""

import unittest
from unittest.mock import patch

from equilibrium.dominio.tipos import EstadoClassificacao, Mensagem, Papel, DecisaoTriagem
from equilibrium.jev.adaptadores import ClassificacaoJEV, TriagemJEV, classificacao_jev_padrao
from equilibrium.privacidade.identificadores import remover_identificadores


class TestFormatosConhecidos(unittest.TestCase):
    def test_documentos_contatos_e_endereco(self):
        texto = ("Meu CPF é 123.456.789-09, telefone (11) 98765-4321, email ana.souza@gmail.com, "
                 "moro na Rua das Flores, 120, CEP 01310-100. Cartão SUS 898 0012 3456 7890. "
                 "Site www.exemplo.com.br e CNPJ 12.345.678/0001-90.")
        limpo = remover_identificadores(texto)
        for vazado in ("123.456.789-09", "98765-4321", "ana.souza", "Flores", "01310-100",
                       "898 0012 3456 7890", "exemplo.com", "12.345.678/0001-90"):
            self.assertNotIn(vazado, limpo)
        for marcador in ("[CPF_1]", "[TELEFONE_1]", "[EMAIL_1]", "[LOCAL_1]", "[CEP_1]", "[CARTAO_SUS_1]",
                         "[URL_1]", "[CNPJ_1]"):
            self.assertIn(marcador, limpo)


class TestReconhecimentoContextual(unittest.TestCase):
    def test_nomes_e_lugares_com_marcadores_consistentes(self):
        limpo = remover_identificadores(
            "Ontem Clara me acompanhou à consulta. A Clara é quem mais me apoia. Depois fui para Campinas.")
        self.assertEqual(limpo, "Ontem [PESSOA_1] me acompanhou à consulta. A [PESSOA_1] é quem mais me apoia. "
                                "Depois fui para [LOCAL_1].")

    def test_titulos_e_estabelecimentos(self):
        limpo = remover_identificadores("Conversei com a Dra. Fernanda no Hospital Santa Marta, em Taguatinga.")
        self.assertEqual(limpo, "Conversei com a Dra. [PESSOA_1] no [LOCAL_1], em [LOCAL_2].")

    def test_palavras_comuns_e_emocoes_ficam_intactas(self):
        for texto in ("Fiquei nervosa antes da prova e depois aliviada.",
                      "Hoje Deus me deu força. No Natal quero descansar.",
                      "Mês passado apresentei um trabalho e fiquei nervosa.",
                      "Minha mãe ligou e eu chorei de alegria."):
            with self.subTest(texto=texto):
                self.assertEqual(remover_identificadores(texto), texto)

    def test_prenome_no_inicio_da_frase(self):
        self.assertEqual(remover_identificadores("Marina brigou comigo e fiquei com raiva."),
                         "[PESSOA_1] brigou comigo e fiquei com raiva.")

    def test_marcadores_nao_vazam_entre_chamadas(self):
        self.assertEqual(remover_identificadores("Falei com o Pedro."), "Falei com o [PESSOA_1].")
        self.assertEqual(remover_identificadores("Falei com o João."), "Falei com o [PESSOA_1].")


class TestClassificadorComFiltro(unittest.TestCase):
    def test_jev_recebe_o_texto_tratado(self):
        enviado = []
        classificador = ClassificacaoJEV(
            classificar=lambda t: (enviado.append(t), ("classificada", [
                {"rotulo": "joy", "grupo": "joy", "score": 0.8, "origem": "classificada"}]))[1],
            filtro=remover_identificadores,
        )
        resultado = classificador.classificar("Ontem a Clara me ligou e fiquei feliz.")
        self.assertEqual(enviado, ["Ontem a [PESSOA_1] me ligou e fiquei feliz."])
        self.assertEqual(resultado.estado, EstadoClassificacao.CLASSIFICADA)
        self.assertEqual(resultado.emocoes[0].rotulo, "joy")

    def test_falha_do_filtro_suspende_o_envio(self):
        enviado = []

        def filtro_quebrado(_texto):
            raise RuntimeError("regex inválida")

        classificador = ClassificacaoJEV(classificar=lambda t: enviado.append(t), filtro=filtro_quebrado)
        resultado = classificador.classificar("Ontem a Clara me ligou.")
        self.assertEqual(resultado.estado, EstadoClassificacao.INDISPONIVEL)
        self.assertEqual(resultado.emocoes, ())
        self.assertEqual(enviado, [])  # texto bruto nunca sai

    def test_sem_rotulo_e_indisponivel_sao_estados_diferentes(self):
        self.assertEqual(ClassificacaoJEV(classificar=lambda t: ("sem_rotulo", [])).classificar("x").estado,
                         EstadoClassificacao.SEM_ROTULO)
        self.assertEqual(ClassificacaoJEV(classificar=lambda t: ("indisponivel", [])).classificar("x").estado,
                         EstadoClassificacao.INDISPONIVEL)

    def test_filtro_desligado_por_padrao_e_ligado_pela_configuracao(self):
        with patch.dict("os.environ", {}, clear=False) as ambiente:
            ambiente.pop("FILTRO_IDENTIFICADORES_JEV", None)
            self.assertIsNone(classificacao_jev_padrao()._filtro)
        with patch.dict("os.environ", {"FILTRO_IDENTIFICADORES_JEV": "1"}):
            self.assertIs(classificacao_jev_padrao()._filtro, remover_identificadores)


class TestTriagemJEV(unittest.TestCase):
    def test_decisoes_e_falha_fechada(self):
        self.assertEqual(TriagemJEV(lambda t: False).avaliar("x"), DecisaoTriagem.LIBERA)
        self.assertEqual(TriagemJEV(lambda t: True).avaliar("x"), DecisaoTriagem.ALERTA)
        self.assertEqual(TriagemJEV(lambda t: None).avaliar("x"), DecisaoTriagem.INDISPONIVEL)

    def test_contexto_usa_so_falas_humanas(self):
        recebido = []
        triagem = TriagemJEV(lambda t: recebido.append(t) or False)
        historico = [Mensagem(Papel.PESSOA, "fala 1", 0), Mensagem(Papel.ASSISTENTE, "resposta", 1)]
        triagem.avaliar_contexto(historico, "fala atual")
        self.assertEqual(recebido, ["fala 1\nfala atual"])


if __name__ == "__main__":
    unittest.main()
