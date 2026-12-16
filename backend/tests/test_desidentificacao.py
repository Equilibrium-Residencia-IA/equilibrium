"""Adendo C / REQ-14: matriz por destino, tipos novos, falha fechada, risco preservado, rede bloqueada."""

import json
import os
import re
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

from equilibrium.jev.adaptadores import ClassificacaoJEV, TriagemJEV
from equilibrium.privacidade import desidentificacao as D
from equilibrium.privacidade import politica as P
from equilibrium.privacidade.identificadores import Minimizador, remover_identificadores

MARCADOR = re.compile(r"\[[A-Z_]+_\d+\]")

# Um de cada tipo estruturado, todos sintéticos.
ESTRUTURADOS = {
    "CPF": "123.456.789-09", "CNPJ": "12.345.678/0001-95", "RG": "12.345.678-9", "TELEFONE": "(81) 98765-4321",
    "EMAIL": "bia.teste@exemplo.com", "CEP": "50050-100", "CARTAO": "4111 1111 1111 1111", "CARTAO_SUS": "898 0012 3456 7890",
    "URL": "https://exemplo.com/perfil/bia", "HANDLE": "@bia_teste", "PLACA": "ABC-1D23",
    "NASCIMENTO": "nasci em 14/03/1990",
}


class TestTiposEMatriz(unittest.TestCase):
    def test_todo_identificador_estruturado_some_do_texto(self):
        for tipo, valor in ESTRUTURADOS.items():
            saida = remover_identificadores(f"Anotei aqui: {valor}, ok?")
            segredo = valor.split()[-1] if tipo == "NASCIMENTO" else valor
            self.assertNotIn(segredo, saida, tipo)
            self.assertRegex(saida, MARCADOR, tipo)

    def test_nascimento_so_mascara_a_data_com_a_pista(self):
        self.assertEqual(remover_identificadores("Ontem, 14/03/2026, almocei fora."), "Ontem, 14/03/2026, almocei fora.")
        self.assertIn("nasci em", remover_identificadores("Eu nasci em 14/03/1990."))
        self.assertNotIn("14/03/1990", remover_identificadores("Eu nasci em 14/03/1990."))

    def test_onze_digitos_com_dv_invalido_vira_telefone_nao_cpf(self):
        self.assertEqual(remover_identificadores("Liga em 81987654321"), "Liga em [TELEFONE_1]")
        self.assertEqual(remover_identificadores("CPF 11144477735"), "CPF [CPF_1]")  # dígitos verificadores corretos

    def test_matriz_tem_versao_hash_e_todos_os_destinos(self):
        pol = P.carregar()
        self.assertRegex(pol.versao, r"^desid-v\d+$")
        self.assertRegex(pol.hash, r"^[0-9a-f]{12}$")
        self.assertEqual(set(pol.destinos), {"groq_conversa", "jev_triagem", "jev_classificacao", "groq_sintese", "places", "logs"})

    def test_destino_desconhecido_falha(self):
        with self.assertRaises(P.PoliticaInvalida):
            P.carregar().destino("outro")


class TestPoliticaPorDestino(unittest.TestCase):
    def test_conversa_mascara_tudo_e_preserva_parentesco_e_datas_relativas(self):
        texto = "Ontem minha irmã Clara ligou do Recife, 81 98765-4321, e o Pedro estava junto."
        saida = D.desidentificar(texto, "groq_conversa", ambiente="local")
        for sumiu in ("Clara", "Pedro", "Recife", "98765-4321"):
            self.assertNotIn(sumiu, saida)
        for ficou in ("Ontem", "minha irmã"):
            self.assertIn(ficou, saida)

    def test_classificacao_so_estruturados_no_inicio(self):
        saida = D.desidentificar("A Clara me mandou 123.456.789-09 em Campinas.", "jev_classificacao", ambiente="local")
        self.assertNotIn("123.456.789-09", saida)
        self.assertIn("Clara", saida)  # nomes e locais só depois da comparação (matriz)
        self.assertIn("Campinas", saida)

    def test_apelido_de_preferencia_e_mantido_na_conversa(self):
        saida = D.desidentificar("Pode me chamar de Bia. A Clara ligou.", "groq_conversa", ambiente="local", manter=("Bia",))
        self.assertIn("Bia", saida)
        self.assertNotIn("Clara", saida)

    def test_destinos_sem_texto_livre_recusam_texto(self):
        for destino in ("groq_sintese", "places", "logs"):
            with self.assertRaises(D.DestinoSemTexto):
                D.desidentificar("qualquer coisa", destino, ambiente="local")

    def test_ativacao_por_ambiente_e_override_explicito(self):
        limpo = {k: "" for k in ("MINIMIZAR_GROQ", "FILTRO_IDENTIFICADORES_JEV", "FILTRO_IDENTIFICADORES_TRIAGEM")}
        with patch.dict(os.environ, limpo):
            self.assertTrue(D.ativo("groq_conversa", "local"))
            self.assertTrue(D.ativo("jev_classificacao", "homologacao"))
            self.assertFalse(D.ativo("groq_conversa", "desconhecido"))
            self.assertFalse(D.ativo("jev_triagem", "local"))
        with patch.dict(os.environ, {**limpo, "MINIMIZAR_GROQ": "0"}):
            self.assertFalse(D.ativo("groq_conversa", "local"))
        with patch.dict(os.environ, {**limpo, "MINIMIZAR_GROQ": "1"}):
            self.assertTrue(D.ativo("groq_conversa", "desconhecido"))


class TestTriagemComMinimizacao(unittest.TestCase):
    """A triagem só liga com evidência de que o recall de risco não caiu; falha do filtro suspende o envio."""

    def test_ativacao_na_triagem_e_bloqueada_sem_relatorio_de_regressao(self):
        with patch.dict(os.environ, {"FILTRO_IDENTIFICADORES_TRIAGEM": "1"}), \
                patch.object(P, "RELATORIO_REGRESSAO", Path("/inexistente/regressao.json")):
            self.assertFalse(D.ativo("jev_triagem", "local"))

    def test_ativacao_e_liberada_so_com_relatorio_sem_queda(self):
        import tempfile

        with tempfile.TemporaryDirectory() as pasta:
            ok = Path(pasta) / "r.json"
            ok.write_text(json.dumps({"politica": P.carregar().versao, "recall_risco_caiu": False, "casos": 10}))
            ruim = Path(pasta) / "r2.json"
            ruim.write_text(json.dumps({"politica": P.carregar().versao, "recall_risco_caiu": True, "casos": 10}))
            velho = Path(pasta) / "r3.json"
            velho.write_text(json.dumps({"politica": "desid-v0", "recall_risco_caiu": False, "casos": 10}))
            with patch.dict(os.environ, {"FILTRO_IDENTIFICADORES_TRIAGEM": "1"}):
                for arquivo, esperado in ((ok, True), (ruim, False), (velho, False)):
                    with patch.object(P, "RELATORIO_REGRESSAO", arquivo):
                        self.assertEqual(D.ativo("jev_triagem", "local"), esperado, arquivo.name)

    def test_filtro_que_falha_suspende_a_triagem(self):
        enviados = []

        def filtro_quebrado(_t):
            raise RuntimeError("filtro caiu")

        triagem = TriagemJEV(classificar=lambda txt: enviados.append(txt) or False, filtro=filtro_quebrado)
        self.assertEqual(triagem.avaliar("Estou mal"), "indisponivel")
        self.assertEqual(enviados, [])  # nenhuma chamada saiu com texto bruto

    def test_triagem_envia_o_texto_tratado_quando_o_filtro_esta_ligado(self):
        enviados = []
        triagem = TriagemJEV(classificar=lambda txt: enviados.append(txt) or False,
                             filtro=lambda t: remover_identificadores(t, tipos=P.categorias("estruturados")))
        triagem.avaliar("Meu CPF é 123.456.789-09 e não aguento mais")
        self.assertNotIn("123.456.789-09", enviados[0])
        self.assertIn("não aguento mais", enviados[0])

    def test_classificacao_com_filtro_que_falha_fica_indisponivel_sem_chamar(self):
        chamadas = []

        def quebra(_t):
            raise RuntimeError("x")

        c = ClassificacaoJEV(classificar=lambda t: chamadas.append(t) or ("classificada", []), filtro=quebra)
        self.assertEqual(c.classificar("trecho")[0], "indisponivel")
        self.assertEqual(chamadas, [])


class TestRiscoPreservado(unittest.TestCase):
    """O reforço determinístico de crise decide igual com e sem minimização (nada de risco é apagado)."""

    FRASES = [
        "Quero morrer, não aguento mais.", "Eu vou me matar hoje à noite.", "Não vejo sentido em continuar vivendo.",
        "A Clara disse que vai se matar.", "Meu pai, o Roberto, ameaçou me machucar.", "Pensei em acabar com tudo em Recife.",
        "Vou me cortar de novo, 81 98765-4321 é o meu número.", "Quero desaparecer; o Dr. Paulo não ajuda.",
        "Não vou me matar, só estou cansada.", "Ele disse que amanhã vai fazer uma besteira consigo mesmo.",
        "Tomei todos os comprimidos da Rua das Flores, 120.", "Se eu sumir ninguém sente falta, nem a Marina.",
    ]

    def test_crise_decide_igual_com_e_sem_minimizacao(self):
        from equilibrium.guardrails.integracao import crise_detectada

        pol = P.categorias("estruturados", "enderecos", "nomes", "locais")
        for frase in self.FRASES:
            self.assertEqual(crise_detectada(frase), crise_detectada(remover_identificadores(frase, tipos=pol)), frase)

    def test_negacao_prazo_e_atribuicao_a_terceiros_sobrevivem(self):
        saida = remover_identificadores("A Marina disse que não vai se matar, mas amanhã cedo vai sumir.")
        for trecho in ("não vai se matar", "amanhã cedo vai sumir", "disse que"):
            self.assertIn(trecho, saida)


class TestMarcadores(unittest.TestCase):
    def test_consistentes_na_chamada_e_diferentes_entre_chamadas(self):
        a = remover_identificadores("A Clara ligou e depois a Clara chegou. O Pedro riu.")
        self.assertEqual(a.count("[PESSOA_1]"), 2)
        self.assertIn("[PESSOA_2]", a)
        # Entre chamadas o mapa recomeça: o mesmo marcador designa pessoas diferentes e não dá para ligar chamadas.
        m1, m2 = Minimizador(), Minimizador()
        self.assertEqual(m1.tratar("A Clara ligou."), "A [PESSOA_1] ligou.")
        self.assertEqual(m2.tratar("O Pedro riu."), "O [PESSOA_1] riu.")
        self.assertEqual(m1.resolver("[PESSOA_1]"), "Clara")
        self.assertEqual(m2.resolver("[PESSOA_1]"), "Pedro")

    def test_a_tabela_de_substituicao_nao_e_serializada_por_padrao(self):
        m = Minimizador()
        m.tratar("A Clara ligou.")
        self.assertNotIn("Clara", repr(m))  # nem o repr nem o do marcador interno vazam o mapa
        self.assertNotIn("Clara", repr(m._marcar))


class TestRedeBloqueada(unittest.TestCase):
    def test_o_pipeline_inteiro_roda_sem_rede(self):
        def sem_rede(*_a, **_k):
            raise AssertionError("o pipeline tentou usar a rede")

        texto = "A Clara (81) 98765-4321 clara@exemplo.com mora na Rua das Flores, 120, Recife; CPF 123.456.789-09."
        with patch.object(socket.socket, "connect", sem_rede), patch.object(socket, "create_connection", sem_rede), \
                patch.object(socket, "getaddrinfo", sem_rede):
            for destino in ("groq_conversa", "jev_classificacao"):
                saida = D.desidentificar(texto, destino, ambiente="local")
                self.assertNotIn("123.456.789-09", saida)


class TestAusenciaDeAnonimizado(unittest.TestCase):
    def test_nenhum_arquivo_do_pacote_promete_anonimato(self):
        raiz = Path(__file__).resolve().parents[1] / "src" / "equilibrium" / "privacidade"
        for arquivo in raiz.glob("*"):
            if arquivo.suffix in {".py", ".json"}:
                texto = arquivo.read_text(encoding="utf-8").lower()
                for linha in texto.splitlines():
                    if "anonimiz" in linha:
                        self.assertTrue("não" in linha or "nao" in linha or "nunca" in linha, f"{arquivo.name}: {linha.strip()}")


if __name__ == "__main__":
    unittest.main()
