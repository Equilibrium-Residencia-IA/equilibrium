"""Questionário `anamnese-v2`: os 8 campos da v1 (intactos) + as 4 áreas do roteiro do check-in."""

import os
import unittest

from equilibrium.agentes.anamnese_checkin import roteiro
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
from equilibrium.dominio import formulario_anamnese as formulario

from test_onboarding_v1 import V1, Base0

V2 = "anamnese-v2"
NOVOS = ["ocupacao", "lazer_bem_estar", "convivio_social", "situacoes_desafiadoras"]


class TestArquivo(unittest.TestCase):
    def test_v2_e_a_versao_atual_e_a_v1_continua_publicavel(self):
        self.assertEqual(formulario.VERSAO_ATUAL, V2)
        self.assertEqual(formulario.versoes_disponiveis(), [V1, V2])

    def test_campos_da_v1_ficam_identicos_e_so_a_ordem_pode_mudar(self):
        v1 = {c.campo_id: c for c in formulario.carregar(V1).campos}
        v2 = {c.campo_id: c for c in formulario.carregar(V2).campos}
        for id_, antigo in v1.items():
            novo = v2[id_]
            self.assertEqual((novo.chave_semantica, novo.tipo, novo.tipo_memoria, novo.modelo_texto, novo.regras,
                              novo.pergunta, novo.sensivel),
                             (antigo.chave_semantica, antigo.tipo, antigo.tipo_memoria, antigo.modelo_texto, antigo.regras,
                              antigo.pergunta, antigo.sensivel), id_)

    def test_novos_campos_opcionais_nao_sensiveis_e_na_ordem_do_checkin(self):
        campos = formulario.carregar(V2).campos
        self.assertEqual([c.campo_id for c in campos][7:], ["ocupacao", "lazer_bem_estar", "convivio_social", "sono_recente",
                                                             "situacoes_desafiadoras"])
        self.assertEqual([c.ordem for c in campos], list(range(1, 13)))
        for c in campos:
            if c.campo_id in NOVOS:
                self.assertFalse(c.sensivel)
                self.assertFalse(c.regras["obrigatorio"])
                self.assertEqual(c.chave_semantica, f"onboarding.{c.campo_id}")
                self.assertTrue(c.pergunta.strip() and c.uso.strip())
        self.assertEqual(len({c.chave_semantica for c in campos}), 12)

    def test_os_prefixos_do_roteiro_acompanham_o_modelo_de_texto_do_formulario(self):
        for c in formulario.carregar(V2).campos:
            if c.chave_semantica in roteiro._PREFIXOS:
                self.assertTrue(c.modelo_texto.startswith(roteiro._PREFIXOS[c.chave_semantica]), c.campo_id)
                self.assertTrue(c.modelo_texto.endswith("{valor}."), c.campo_id)


class TestComPostgres(Base0):
    """Publica v1 e depois v2 (a v2 vira a versão em uso). Roda na suíte isolada."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()  # v1 limpa
        OnboardingRepoPostgres().publicar(formulario.carregar(V2))

    @classmethod
    def tearDownClass(cls):
        with conectar() as c:
            c.execute("DELETE FROM formularios_anamnese")
        OnboardingRepoPostgres().publicar(formulario.carregar(V1))  # deixa a v1, como os demais testes esperam

    def test_get_serve_a_v2_com_os_doze_campos(self):
        corpo = self.conta.get().json()
        self.assertEqual(corpo["versao_formulario"], V2)
        self.assertEqual([c["campo_id"] for c in corpo["campos"]][-5:],
                         ["ocupacao", "lazer_bem_estar", "convivio_social", "sono_recente", "situacoes_desafiadoras"])

    def test_resposta_dada_na_v1_continua_na_v2(self):
        self.assertEqual(self.conta.put({"nome_preferido": {"valor": "Bia"}}, versao=V1).status_code, 200)
        respostas = self.conta.get().json()["respostas"]
        self.assertEqual(respostas["nome_preferido"]["valor"], "Bia")

    def test_respostas_novas_viram_perfil_e_personalizam_o_roteiro(self):
        r = self.conta.put({
            "ocupacao": {"valor": ["trabalho", "estudo"]},
            "lazer_bem_estar": {"valor": "caminhar no parque"},
            "convivio_social": {"valor": ["colegas", "familiares"]},
            "situacoes_desafiadoras": {"valor": "prazos apertados"},
        }, versao=V2)
        self.assertEqual(r.status_code, 200, r.text)
        ativos = self.memorias(estado="ativo")
        textos = {m.chave_semantica: m.texto for m in ativos}
        self.assertEqual(textos["onboarding.lazer_bem_estar"], "Gosta de fazer no tempo livre: caminhar no parque.")
        perguntas = {e.id: roteiro.pergunta(e, ativos) for e in roteiro.ETAPAS}
        self.assertEqual(perguntas["ocupacao"], "Como anda o trabalho e a faculdade?")
        self.assertEqual(perguntas["lazer_bem_estar"],
                         "Sobre caminhar no parque, que você gosta de fazer no tempo livre: como foi isso hoje?")
        self.assertEqual(perguntas["convivio_social"],
                         "Você teve contato hoje com colegas de trabalho ou estudo, familiares?")
        self.assertEqual(perguntas["situacoes_desafiadoras"], "Sobre prazos apertados: como você tem lidado com isso hoje?")

    def test_omitir_preserva_e_prefiro_nao_responder_nunca_vira_texto(self):
        self.conta.put({"lazer_bem_estar": {"valor": "ler"}}, versao=V2)
        self.assertEqual(self.conta.put({"ocupacao": {"valor": ["trabalho"]}}, versao=V2).status_code, 200)
        self.assertEqual(self.conta.put({"lazer_bem_estar": {"valor": "Prefiro não responder"}}, versao=V2).status_code, 422)
        textos = [m.texto for m in self.memorias(estado="ativo")]
        self.assertIn("Gosta de fazer no tempo livre: ler.", textos)
        self.assertFalse(any("refiro não" in x for x in textos))

    def test_validacoes_dos_campos_novos(self):
        casos = {
            "ocupacao": {"valor": ["voo"]},
            "lazer_bem_estar": {"valor": "linha 1\nlinha 2"},
            "convivio_social": {"valor": ["colegas", "colegas"]},
            "situacoes_desafiadoras": {"valor": "x" * 201},
        }
        for campo, resposta in casos.items():
            with self.subTest(campo=campo):
                self.assertEqual(self.conta.put({campo: resposta}, versao=V2).status_code, 422)

    def test_nao_cria_momentos_nem_aciona_triagem(self):
        self.conta.put({"situacoes_desafiadoras": {"valor": "prazos apertados"}}, versao=V2)
        self.assertEqual(self.triagem.mensagens, [])
        self.assertEqual(self.classif.trechos if hasattr(self.classif, "trechos") else [], [])


if __name__ == "__main__":
    unittest.main()
