"""Questionário de onboarding `anamnese-v1` (B3.6, §1, §3): esquema, validações, lista, sono e privacidade."""

import io
import logging
import os
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import formulario_anamnese as formulario
from equilibrium.dominio import tipos as t

from test_turno_assistente import Base, memoria

AUTH = {"Authorization": "Bearer x"}
V1 = "anamnese-v1"


def _publicar_v1_limpo():
    """Só na suíte isolada: deixa `anamnese-v1` como única versão publicada."""
    with conectar() as c:
        c.execute("DELETE FROM formularios_anamnese")
    OnboardingRepoPostgres().publicar(formulario.carregar(V1))


class Conta:
    """Usuário real no Postgres e um cliente HTTP que o representa."""

    def __init__(self, perfil, onboarding, momentos=None, triagem=None, classificacao=None):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0])
        self.http = TestClient(criar_app(
            perfil_repo=perfil, onboarding_repo=onboarding, momento_repo=momentos or fakes.FakeMomentoRepo(),
            classificacao=classificacao, resolver=lambda _tk: t.Contexto(self.usuario, self.diario, "req-1")),
            raise_server_exceptions=False)

    def apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def get(self):
        return self.http.get("/v1/perfil/onboarding", headers=AUTH)

    def put(self, respostas, versao=V1):
        return self.http.put("/v1/perfil/onboarding", headers=AUTH, json={"versao_formulario": versao, "respostas": respostas})


class Base0(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("EQ_SUITE_ISOLADA") != "1":
            raise unittest.SkipTest("só roda na suíte isolada (apaga formulários publicados)")
        _publicar_v1_limpo()

    def setUp(self):
        self.perfil, self.onb = PerfilRepoPostgres(), OnboardingRepoPostgres()
        self.momentos, self.triagem, self.classif = fakes.FakeMomentoRepo(), fakes.FakeTriagem(), fakes.FakeClassificacao()
        self.conta = Conta(self.perfil, self.onb, self.momentos, self.triagem, self.classif)
        self.outra = Conta(self.perfil, self.onb)
        self.addCleanup(self.conta.apagar)
        self.addCleanup(self.outra.apagar)
        ambiente = patch.dict(os.environ, {"ENVIRONMENT": "local"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        os.environ.pop("ONBOARDING_PERGUNTA_SONO", None)

    def memorias(self, conta=None, estado=None):
        return self.perfil.listar((conta or self.conta).usuario, estado)


class TestEsquema(Base0):
    def test_v1_publicada_com_os_oito_campos_todos_opcionais(self):
        corpo = self.conta.get().json()
        self.assertEqual(corpo["versao_formulario"], V1)
        self.assertEqual([c["campo_id"] for c in corpo["campos"]],
                         ["nome_preferido", "estilo_conversa", "motivo_uso", "momento_do_dia", "rede_apoio",
                          "assuntos_a_evitar", "areas_de_interesse", "sono_recente"])
        for c in corpo["campos"]:
            self.assertTrue(c["chave_semantica"].startswith("onboarding."), c)
            self.assertFalse(c["obrigatorio"], c)
            self.assertTrue(c["pergunta"].strip(), c)
        self.assertEqual(corpo["campos"][7]["sensivel"], True)

    def test_versao_publicada_e_imutavel(self):
        from equilibrium.bordas.erros import Conflito
        with self.assertRaises(Conflito):
            self.onb.publicar(formulario.carregar(V1))

    def test_hash_do_esquema_e_estavel_e_entra_no_manifesto(self):
        from equilibrium.rastreabilidade import versoes
        h = formulario.hash_do_esquema(V1)
        self.assertEqual(len(h), 64)
        self.assertEqual(versoes.versoes()["formularios"]["anamnese-v1"]["hash"], h)

    def test_opcoes_de_areas_alinhadas_as_categorias_de_momento(self):
        from equilibrium.schema import CATEGORIAS
        campo = next(c for c in formulario.carregar(V1).campos if c.campo_id == "areas_de_interesse")
        self.assertEqual(sorted(campo.regras["opcoes"]), sorted(CATEGORIAS))

    def test_nenhuma_pergunta_clinica_ou_de_dado_proibido(self):
        proibidas = ("diagnóstic", "medica", "trauma", "suicíd", "orientação sexual", "religi", "renda", "idade", "phq", "gad")
        for c in formulario.carregar(V1).campos:
            texto = f"{c.pergunta} {' '.join(c.regras.get('rotulos', {}).values())}".casefold()
            self.assertFalse([p for p in proibidas if p in texto], c.campo_id)


class TestGravacao(Base0):
    def test_resposta_completa_vira_itens_do_perfil_com_chave_e_tipo(self):
        r = self.conta.put({
            "nome_preferido": {"valor": "Bia"},
            "estilo_conversa": {"valor": "uma_pergunta_por_vez"},
            "motivo_uso": {"valor": ["organizar_sentimentos", "desabafar"]},
            "momento_do_dia": {"valor": "noite"},
            "assuntos_a_evitar": {"valor": "Prefiro não falar de dinheiro."},
            "areas_de_interesse": {"valor": ["trabalho_estudos", "corpo_saude"]},
        })
        self.assertEqual(r.status_code, 200, r.text)
        por_chave = {m.chave_semantica: m for m in self.memorias(estado="ativo")}
        self.assertEqual(set(por_chave), {"onboarding.nome_preferido", "onboarding.estilo_conversa",
                                          "onboarding.motivo_uso", "onboarding.momento_do_dia",
                                          "onboarding.assuntos_a_evitar", "onboarding.areas_de_interesse"})
        self.assertEqual({m.origem for m in por_chave.values()}, {"onboarding"})
        self.assertEqual({m.versao_formulario for m in por_chave.values()}, {V1})
        self.assertEqual(por_chave["onboarding.nome_preferido"].tipo, "identificacao_preferencia")
        self.assertEqual(por_chave["onboarding.assuntos_a_evitar"].tipo, "limites_declarados")
        self.assertEqual(por_chave["onboarding.motivo_uso"].tipo, "objetivo_contexto")
        self.assertIn("Bia", por_chave["onboarding.nome_preferido"].texto)
        self.assertIsNotNone(por_chave["onboarding.nome_preferido"].declarado_em)

    def test_repetir_o_onboarding_nao_duplica_nem_revisa(self):
        corpo = {"nome_preferido": {"valor": "Bia"}, "estilo_conversa": {"valor": "mais_ouvir"}}
        primeira = self.conta.put(corpo).json()["respostas"]
        segunda = self.conta.put(corpo)
        self.assertEqual(segunda.status_code, 200, segunda.text)
        self.assertEqual(len(self.memorias()), 2)
        for campo in ("nome_preferido", "estilo_conversa"):
            self.assertEqual(segunda.json()["respostas"][campo]["revisao"], primeira[campo]["revisao"])
            self.assertEqual(segunda.json()["respostas"][campo]["memoria_id"], primeira[campo]["memoria_id"])

    def test_alterar_resposta_revisa_o_mesmo_item(self):
        a = self.conta.put({"nome_preferido": {"valor": "Bia"}}).json()["respostas"]["nome_preferido"]
        b = self.conta.put({"nome_preferido": {"valor": "Beatriz", "revisao_esperada": a["revisao"]}})
        item = b.json()["respostas"]["nome_preferido"]
        self.assertEqual((item["memoria_id"], item["revisao"]), (a["memoria_id"], a["revisao"] + 1))
        self.assertIn("Beatriz", item["texto"])
        self.assertEqual(len(self.memorias()), 1)

    def test_omissao_preserva_o_valor_anterior(self):
        self.conta.put({"nome_preferido": {"valor": "Bia"}, "momento_do_dia": {"valor": "manha"}})
        r = self.conta.put({"estilo_conversa": {"valor": "mais_ouvir"}})
        self.assertEqual(r.json()["respostas"]["nome_preferido"]["valor"], "Bia")
        self.assertEqual(r.json()["respostas"]["momento_do_dia"]["valor"], "manha")

    def test_prefiro_nao_responder_nunca_vira_texto_gravado(self):
        for valor in ("prefiro_nao_responder", "Prefiro não responder", None, "", []):
            r = self.conta.put({"estilo_conversa": {"valor": valor}})
            self.assertEqual(r.status_code, 422, (valor, r.text))
        r = self.conta.put({"nome_preferido": {"valor": None}})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.memorias(), [])
        # o cliente que "prefere não responder" simplesmente omite o campo
        self.assertEqual(self.conta.put({}).status_code, 200)
        self.assertEqual(self.memorias(), [])

    def test_texto_livre_em_campo_de_escolha(self):
        r = self.conta.put({"estilo_conversa": {"valor": "mais_ouvir", "texto_livre": "Sem pressa, por favor."}})
        item = r.json()["respostas"]["estilo_conversa"]
        self.assertIn("Sem pressa, por favor.", item["texto"])
        self.assertEqual(item["texto_livre"], "Sem pressa, por favor.")
        so_livre = self.conta.put({"momento_do_dia": {"texto_livre": "Depois do almoço"}})
        self.assertEqual(so_livre.status_code, 200, so_livre.text)
        self.assertIn("Depois do almoço", so_livre.json()["respostas"]["momento_do_dia"]["texto"])

    def test_texto_livre_fora_de_campo_que_nao_aceita_e_422(self):
        self.assertEqual(self.conta.put({"nome_preferido": {"valor": "Bia", "texto_livre": "x"}}).status_code, 422)


class TestValidacoes(Base0):
    def rejeita(self, campo, valor, **extra):
        r = self.conta.put({campo: {"valor": valor, **extra}})
        self.assertEqual(r.status_code, 422, (campo, valor, r.text))
        corpo = r.json()
        self.assertEqual(set(corpo) - {"campos"}, {"codigo", "mensagem", "request_id"})
        self.assertIn(campo, corpo["campos"])
        self.assertEqual(self.memorias(), [])
        return corpo

    def test_tamanhos_e_formatos(self):
        self.rejeita("nome_preferido", "x" * 41)
        self.rejeita("nome_preferido", "Bia\nSilva")
        self.rejeita("nome_preferido", "   ")
        self.rejeita("assuntos_a_evitar", "x" * 301)
        self.rejeita("estilo_conversa", "valor_que_nao_existe")
        self.rejeita("estilo_conversa", ["mais_ouvir"])
        self.rejeita("motivo_uso", ["desabafar", "inexistente"])
        self.rejeita("motivo_uso", ["desabafar", "desabafar"])
        self.rejeita("areas_de_interesse", "trabalho_estudos")
        self.rejeita("estilo_conversa", "mais_ouvir", texto_livre="x" * 201)

    def test_erro_nao_ecoa_o_valor_enviado(self):
        corpo = self.rejeita("nome_preferido", "SENTINELA-NOME-INVALIDO" + "x" * 41)
        self.assertNotIn("SENTINELA", str(corpo))

    def test_campo_desconhecido_e_versao_inexistente(self):
        self.assertEqual(self.conta.put({"idade": {"valor": "28"}}).status_code, 422)
        self.assertEqual(self.conta.put({"nome_preferido": {"valor": "Bia"}}, versao="anamnese-v9").status_code, 404)

    def test_revisao_esperada_invalida(self):
        self.rejeita("nome_preferido", "Bia", revisao_esperada=0)


class TestRedeDeApoio(Base0):
    def itens(self, resposta):
        return resposta.json()["respostas"]["rede_apoio"]["itens"]

    def test_cada_pessoa_vira_um_item_com_chave_pelo_nome_normalizado(self):
        r = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "minha irmã"},
                                                      {"nome_ou_apelido": "Seu João", "relacao": "vizinho"}]}})
        self.assertEqual(r.status_code, 200, r.text)
        chaves = sorted(m.chave_semantica for m in self.memorias())
        self.assertEqual(chaves, ["onboarding.rede_apoio.clara", "onboarding.rede_apoio.seu-joao"])
        self.assertEqual({m.tipo for m in self.memorias()}, {"pessoas_rede_apoio"})
        self.assertEqual(len(self.itens(r)), 2)

    def test_nome_com_acento_caixa_e_espaco_e_o_mesmo_item(self):
        a = self.itens(self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Cláudia", "relacao": "colega"}]}}))[0]
        # grafia diferente do mesmo nome = mesmo item, mas é uma alteração: exige a revisão esperada
        sem_revisao = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "  claudia ", "relacao": "colega"}]}})
        self.assertEqual(sem_revisao.status_code, 409, sem_revisao.text)
        b = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "  claudia ", "relacao": "colega",
                                                       "revisao_esperada": a["revisao"]}]}})
        self.assertEqual(b.status_code, 200, b.text)
        self.assertEqual(len(self.memorias()), 1)
        self.assertEqual((self.itens(b)[0]["memoria_id"], self.itens(b)[0]["revisao"]), (a["memoria_id"], a["revisao"] + 1))
        # mesma grafia de novo: inofensivo
        c = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "claudia", "relacao": "colega"}]}})
        self.assertEqual(c.status_code, 200, c.text)
        self.assertEqual(self.itens(c)[0]["revisao"], a["revisao"] + 1)

    def test_mudar_a_relacao_do_mesmo_nome_revisa_o_item(self):
        a = self.itens(self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]}}))[0]
        b = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "melhor amiga",
                                                       "revisao_esperada": a["revisao"]}]}})
        item = self.itens(b)[0]
        self.assertEqual((item["memoria_id"], item["revisao"]), (a["memoria_id"], a["revisao"] + 1))
        self.assertIn("melhor amiga", item["texto"])

    def test_item_ausente_da_nova_lista_e_preservado_e_renomear_cria_item_novo(self):
        self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"},
                                                  {"nome_ou_apelido": "Beto", "relacao": "amigo"}]}})
        r = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clarinha", "relacao": "irmã"}]}})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(sorted(m.chave_semantica for m in self.memorias(estado="ativo")),
                         ["onboarding.rede_apoio.beto", "onboarding.rede_apoio.clara", "onboarding.rede_apoio.clarinha"])
        self.assertEqual(len(self.itens(r)), 3)  # o GET devolve todos os itens da lista

    def test_limites_e_formato_da_lista(self):
        def pessoa(i):
            return {"nome_ou_apelido": f"Pessoa {i}", "relacao": "amigo"}
        for valor in ([pessoa(i) for i in range(6)], [], "Clara", [{"nome_ou_apelido": ""}],
                      [{"nome_ou_apelido": "x" * 61}], [{"nome_ou_apelido": "Clara", "relacao": "y" * 61}],
                      [{"nome_ou_apelido": "Clara"}, {"nome_ou_apelido": "clara"}],   # mesmo nome normalizado
                      [{"nome_ou_apelido": "Clara", "idade": 30}], [{"nome_ou_apelido": "Cla\nra"}],
                      [{"nome_ou_apelido": "!!!"}]):
            r = self.conta.put({"rede_apoio": {"valor": valor}})
            self.assertEqual(r.status_code, 422, (valor, r.text))
        self.assertEqual(self.memorias(), [])
        self.assertEqual(self.conta.put({"rede_apoio": {"valor": [pessoa(i) for i in range(5)]}}).status_code, 200)

    def test_item_arquivado_nao_volta_pelo_formulario_e_restaura_por_acao_explicita(self):
        a = self.itens(self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]}}))[0]
        antigo = self.conta.http.patch(f"/v1/perfil/memorias/{a['memoria_id']}", headers=AUTH,
                                       json={"revisao": a["revisao"], "estado": "arquivado"})
        self.assertEqual(antigo.status_code, 200, antigo.text)
        r = self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]}})
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.memorias(estado="ativo"), [])

    def test_revisao_antiga_de_um_item_cancela_o_lote_inteiro(self):
        a = self.itens(self.conta.put({"rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]}}))[0]
        r = self.conta.put({"nome_preferido": {"valor": "Bia"},
                            "rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "amiga", "revisao_esperada": a["revisao"] + 5}]}})
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual([m.chave_semantica for m in self.memorias()], ["onboarding.rede_apoio.clara"])  # nome não entrou


class TestSonoSensivel(Base0):
    SONO = {"sono_recente": {"valor": "acordo_varias_vezes"}}

    def visivel(self):
        return "sono_recente" in [c["campo_id"] for c in self.conta.get().json()["campos"]]

    def test_ligado_em_local_e_homologacao_desligado_em_producao_e_sem_ambiente(self):
        casos = {"local": True, "dev": True, "homologacao": True, "producao": False, "": False, "qualquer": False}
        for ambiente, esperado in casos.items():
            with patch.dict(os.environ, {"ENVIRONMENT": ambiente}):
                os.environ.pop("AMBIENTE", None)
                self.assertEqual(self.visivel(), esperado, ambiente)

    def test_flag_explicita_vence_o_padrao_do_ambiente(self):
        with patch.dict(os.environ, {"ENVIRONMENT": "producao", "ONBOARDING_PERGUNTA_SONO": "1"}):
            self.assertTrue(self.visivel())
        with patch.dict(os.environ, {"ENVIRONMENT": "local", "ONBOARDING_PERGUNTA_SONO": "0"}):
            self.assertFalse(self.visivel())

    def test_desligada_nao_aparece_no_get_nem_e_aceita_no_put(self):
        with patch.dict(os.environ, {"ENVIRONMENT": "producao"}):
            r = self.conta.put(self.SONO)
            self.assertEqual(r.status_code, 422, r.text)
            self.assertIn("sono_recente", r.json()["campos"])
        self.assertEqual(self.memorias(), [])

    def test_resposta_vira_so_contexto_declarado_com_data(self):
        r = self.conta.put(self.SONO)
        self.assertEqual(r.status_code, 200, r.text)
        m = self.memorias(estado="ativo")[0]
        self.assertEqual((m.chave_semantica, m.tipo, m.origem), ("onboarding.sono_recente", "objetivo_contexto", "onboarding"))
        hoje = date.today()
        self.assertIn(f"{hoje.day:02d}/{hoje.month:02d}/{hoje.year}", m.texto)
        self.assertIn("declarou", m.texto)
        for proibida in ("alerta", "nota", "tendência", "pontu", "risco", "insônia", "distúrbio"):
            self.assertNotIn(proibida, m.texto.casefold())

    def test_reenviar_a_mesma_resposta_em_outro_dia_nao_revisa(self):
        a = self.conta.put(self.SONO).json()["respostas"]["sono_recente"]
        with patch("equilibrium.api.rotas_onboarding._hoje", return_value=date(2030, 1, 2)):
            b = self.conta.put(self.SONO).json()["respostas"]["sono_recente"]
        self.assertEqual((b["revisao"], b["texto"]), (a["revisao"], a["texto"]))

    def test_sono_nao_gera_momento_job_nem_relatorio(self):
        self.conta.put(self.SONO)
        with conectar() as c:
            jobs = c.execute("SELECT count(*) FROM jobs_relatorio WHERE diario_id = %s", (self.conta.diario,)).fetchone()[0]
        self.assertEqual((jobs, self.momentos.momentos), (0, {}))


class TestFronteiras(Base0):
    def test_onboarding_nao_cria_momentos_nem_aciona_triagem_ou_classificacao(self):
        self.conta.put({"nome_preferido": {"valor": "Bia"}, "motivo_uso": {"valor": ["desabafar"], "texto_livre": "Ando cansada"},
                        "rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]},
                        "sono_recente": {"valor": "durmo_bem"}})
        self.assertEqual(self.momentos.momentos, {})
        self.assertEqual((self.triagem.mensagens, self.triagem.contextos, self.classif.trechos), ([], [], []))

    def test_arquivar_item_do_onboarding_tira_do_contexto_automatico_e_permite_restaurar(self):
        a = self.conta.put({"estilo_conversa": {"valor": "mais_ouvir"}}).json()["respostas"]["estilo_conversa"]
        arq = self.conta.http.patch(f"/v1/perfil/memorias/{a['memoria_id']}", headers=AUTH,
                                    json={"revisao": a["revisao"], "estado": "arquivado"}).json()
        self.assertEqual(self.perfil.listar(self.conta.usuario, "ativo"), [])
        self.assertEqual(self.conta.get().json()["respostas"]["estilo_conversa"]["estado"], "arquivado")
        rest = self.conta.http.patch(f"/v1/perfil/memorias/{a['memoria_id']}", headers=AUTH,
                                     json={"revisao": arq["revisao"], "estado": "ativo"})
        self.assertEqual(rest.status_code, 200, rest.text)
        self.assertEqual(len(self.perfil.listar(self.conta.usuario, "ativo")), 1)

    def test_isolamento_entre_contas(self):
        self.conta.put({"nome_preferido": {"valor": "Bia"}, "rede_apoio": {"valor": [{"nome_ou_apelido": "Clara", "relacao": "irmã"}]}})
        visto = self.outra.get().json()
        self.assertEqual(visto["respostas"], {})
        self.assertEqual(self.memorias(self.outra), [])
        # a outra conta gravar o mesmo nome não encosta no item da primeira
        self.outra.put({"nome_preferido": {"valor": "Outra"}})
        self.assertEqual([m.texto for m in self.memorias() if m.chave_semantica == "onboarding.nome_preferido"], ["Prefere ser chamado(a) de Bia."])
        # e o ID de memória da primeira não é editável pela segunda
        mid = self.conta.get().json()["respostas"]["nome_preferido"]["memoria_id"]
        r = self.outra.http.patch(f"/v1/perfil/memorias/{mid}", headers=AUTH, json={"revisao": 1, "texto": "invadido"})
        self.assertEqual(r.status_code, 404)

    def test_preferencia_corrigida_pelo_chat_reaparece_no_perfil_e_no_get(self):
        a = self.conta.put({"nome_preferido": {"valor": "Bia"}}).json()["respostas"]["nome_preferido"]
        interno = self.perfil.listar(self.conta.usuario, "ativo")[0].id
        chat = Base()
        chat.setUp = lambda: None
        chat.montar([[memoria("Prefere ser chamado(a) de Beatriz.", "pode me chamar de Beatriz", memoria_id=interno)], "Combinado."],
                    perfil=self.perfil)
        r = chat.turno("A partir de agora pode me chamar de Beatriz.", usuario=self.conta.usuario)
        self.assertEqual([e.tipo for e in r.efeitos], ["memoria_perfil_atualizada"], r)
        item = self.conta.get().json()["respostas"]["nome_preferido"]
        self.assertEqual(item["memoria_id"], a["memoria_id"])
        self.assertIn("Beatriz", item["texto"])
        self.assertEqual(item["revisao"], a["revisao"] + 1)
        self.assertEqual(len(self.memorias()), 1)

    def test_curadoria_trata_nome_do_onboarding_como_uso_geral_e_limites_tambem(self):
        from equilibrium.agentes.anamnese_checkin import curadoria
        self.conta.put({"nome_preferido": {"valor": "Bia"}, "assuntos_a_evitar": {"valor": "dinheiro"},
                        "motivo_uso": {"valor": ["desabafar"]}})
        ativos = self.perfil.listar(self.conta.usuario, "ativo")
        gerais = {m.chave_semantica for m in ativos if curadoria._geral(m)}
        self.assertEqual(gerais, {"onboarding.nome_preferido", "onboarding.assuntos_a_evitar"})


class TestPrivacidade(Base0):
    def test_nenhuma_resposta_aparece_em_logs(self):
        captura = io.StringIO()
        gestor = logging.StreamHandler(captura)
        raiz = logging.getLogger()
        antes = raiz.level
        raiz.setLevel(logging.DEBUG)
        raiz.addHandler(gestor)
        self.addCleanup(raiz.removeHandler, gestor)
        self.addCleanup(raiz.setLevel, antes)
        s = "SENTINELA-ONB-"
        corpos = {
            "nome_preferido": {"valor": s + "NOME"},
            "estilo_conversa": {"valor": "mais_ouvir", "texto_livre": s + "LIVRE"},
            "assuntos_a_evitar": {"valor": s + "EVITAR"},
            "rede_apoio": {"valor": [{"nome_ou_apelido": s + "PESSOA", "relacao": s + "RELACAO"}]},
            "sono_recente": {"valor": "durmo_bem"},
        }
        self.assertEqual(self.conta.put(corpos).status_code, 200)
        self.conta.get()
        self.conta.put({"nome_preferido": {"valor": s + "X" * 50}})                       # 422
        self.conta.put({"nome_preferido": {"valor": s + "NOVO", "revisao_esperada": 99}})  # 409
        self.assertNotIn("SENTINELA", captura.getvalue())

    def test_manifesto_e_artefatos_guardam_hash_do_esquema_nunca_respostas(self):
        from equilibrium.rastreabilidade import manifesto
        self.conta.put({"nome_preferido": {"valor": "SENTINELA-MANIFESTO"}})
        self.assertNotIn("SENTINELA", str(manifesto.do_processo()))


if __name__ == "__main__":
    unittest.main()


class TestDataDoPerfil(Base0):
    def test_declarado_em_usa_a_data_de_calendario_no_fuso_da_conta(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        with conectar() as c:
            c.execute("UPDATE usuarios SET fuso_iana = 'Pacific/Kiritimati' WHERE id = %s", (self.conta.usuario,))
        self.conta.put({"nome_preferido": {"valor": "Bia"}})
        esperado = datetime.now(ZoneInfo("Pacific/Kiritimati")).date()
        self.assertEqual(self.memorias()[0].declarado_em, esperado)

    def test_sem_fuso_valido_cai_em_utc(self):
        from datetime import datetime, timezone

        with conectar() as c:
            c.execute("UPDATE usuarios SET fuso_iana = 'Nao/Existe' WHERE id = %s", (self.conta.usuario,))
        self.conta.put({"nome_preferido": {"valor": "Bia"}})
        self.assertEqual(self.memorias()[0].declarado_em, datetime.now(timezone.utc).date())


class TestPublicacao(Base0):
    def test_script_e_idempotente_e_recusa_arquivo_alterado(self):
        import importlib.util
        from pathlib import Path

        caminho = Path(__file__).resolve().parents[1] / "scripts" / "publicar_formulario.py"
        spec = importlib.util.spec_from_file_location("publicar_formulario", caminho)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        self.assertEqual(modulo.publicar(V1), "ja_publicado")  # v1 já foi publicada no setUpClass
        with conectar() as c:  # a versão publicada difere do arquivo: não sobrescreve
            c.execute("UPDATE campos_anamnese SET pergunta = 'alterada' WHERE versao = 'anamnese-v1' AND campo_id = 'nome_preferido'")
        with self.assertRaises(SystemExit):
            modulo.publicar(V1)
        with conectar() as c:
            c.execute("DELETE FROM formularios_anamnese")
        OnboardingRepoPostgres().publicar(formulario.carregar(V1))  # deixa a v1 de volta para os demais testes
