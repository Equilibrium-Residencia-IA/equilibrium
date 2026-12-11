"""Pendências de E1 a E5 contra a especificação.

- E5: leitura consistente do worker (revisão do diário e ações pendentes, §5);
- E2/E4: `POST /v1/apoio-proximo` (§4) e o adaptador estruturado do Places;
- E1/E3: minimização no envio ao modelo, referência de trecho e prazo do turno (§4, §6);
- E4: avaliação do RAG de referências (REQ-10);
- E3: onboarding determinístico (§1), com fakes e com o PostgreSQL real.
"""

import io
import json
import tempfile
import time
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import chromadb
from fastapi.testclient import TestClient

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.assistente import Limites
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.api.app import criar_app
from equilibrium.bordas.broker import worker
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.integracoes import avaliacao_referencias as avaliacao
from equilibrium.integracoes import referencias as R
from equilibrium.integracoes.apoio_proximo import PlacesGoogle

HOJE = date(2026, 12, 10)
RESOLVER = lambda _token: t.Contexto(usuario_id="u1", diario_id="d1", request_id="req")  # noqa: E731
AUTH = {"Authorization": "Bearer x"}


# --------------------------------------------------------------------------- E5
class MomentosMutaveis(fakes.FakeMomentoRepo):
    """Projeção que muda a revisão do diário enquanto é lida (escrita concorrente)."""

    def __init__(self, acoes, mudar_vezes):
        super().__init__()
        self.acoes, self.mudar_vezes, self.leituras = acoes, mudar_vezes, 0
        self.itens = [
            {"id": "m1", "data_do_acontecimento": HOJE, "categoria": "relacoes", "envolve_conflito": True,
             "emocoes": [{"rotulo": "anger"}], "estado_classificacao": "classificada"},
            {"id": "m-pendente", "data_do_acontecimento": HOJE, "categoria": "outro", "envolve_conflito": False,
             "emocoes": [], "estado_classificacao": "sem_rotulo"},
        ]

    def projecao_worker(self, diario_id, inicio, fim, cursor=None):
        self.leituras += 1
        if self.leituras <= self.mudar_vezes:
            self.acoes.revisoes[diario_id] = self.acoes.revisoes.get(diario_id, 0) + 1
        return t.Pagina(itens=list(self.itens))


class TestLeituraConsistente(unittest.TestCase):
    def preparar(self, mudar_vezes):
        self.jobs = fakes.FakeJobRepo()
        self.acoes = fakes.FakeAcaoRepo()
        self.acoes.registrar(t.Acao(id="a1", usuario_id="u1", diario_id="d1", turno_id="trn", dominio="momentos",
                                    operacao="criar", alvo_id="m-pendente", estado="incerto"))
        self.momentos = MomentosMutaveis(self.acoes, mudar_vezes)
        self.relatorio = self.jobs.criar("d1", HOJE, HOJE, False)

    def test_revisao_estavel_conta_so_momentos_confirmados(self):
        self.preparar(0)
        worker.processar_job(self.jobs, self.momentos, self.relatorio.job_id, acoes=self.acoes)
        final = self.jobs.relatorios[self.relatorio.job_id]  # o fake guarda o resultado pelo ID do job
        self.assertEqual(final.estado, "concluido")
        self.assertEqual(final.contagens["total"], 1)  # o Momento com ação incerta ficou fora
        self.assertEqual(final.revisao_diario, 0)

    def test_mudanca_durante_a_leitura_releitura_e_conclui(self):
        self.preparar(1)
        worker.processar_job(self.jobs, self.momentos, self.relatorio.job_id, acoes=self.acoes)
        self.assertEqual(self.momentos.leituras, 2)
        self.assertEqual(self.jobs.relatorios[self.relatorio.job_id].revisao_diario, 1)

    def test_mudancas_seguidas_falham_sem_publicar_contagem_parcial(self):
        self.preparar(99)
        worker.processar_job(self.jobs, self.momentos, self.relatorio.job_id, acoes=self.acoes)
        self.assertEqual(self.momentos.leituras, worker.TENTATIVAS_LEITURA)
        self.assertEqual(self.jobs.jobs[self.relatorio.job_id]["estado"], "falhou")
        self.assertNotIn(self.relatorio.job_id, self.jobs.relatorios)

    def test_sem_acoes_mantem_o_comportamento_anterior(self):
        self.preparar(5)
        worker.processar_job(self.jobs, self.momentos, self.relatorio.job_id)
        self.assertEqual(self.jobs.relatorios[self.relatorio.job_id].contagens["total"], 2)

    def test_edicao_pela_api_registra_acao_e_sobe_revisao(self):
        class MomentosEstritos(fakes.FakeMomentoRepo):
            def excluir(self, diario_id, momento_id, revisao):
                if (diario_id, momento_id) not in self.momentos:
                    raise NaoEncontrado(momento_id)
                super().excluir(diario_id, momento_id, revisao)

        momentos, acoes = MomentosEstritos(), fakes.FakeAcaoRepo()
        momentos.criar(t.Momento("mom-1", "d1", 1, "Resumo", "trecho", "outro", False, None, HOJE, 0, "sem_rotulo"))
        http = TestClient(criar_app(momento_repo=momentos, acao_repo=acoes, resolver=RESOLVER))
        self.assertEqual(http.patch("/v1/momentos/mom-1", headers=AUTH,
                                    json={"revisao": 2, "categoria": "relacoes"}).status_code, 200)
        self.assertEqual(acoes.estado_diario("d1").revisao, 1)
        self.assertEqual([a.operacao for a in acoes.acoes.values()], ["editar"])
        acao = next(iter(acoes.acoes.values()))
        self.assertEqual(http.post(f"/v1/acoes/{acao.id}/desfazer", headers=AUTH).status_code, 409)
        self.assertEqual(http.request("DELETE", "/v1/momentos/nao-existe", json={"revisao": 1},
                                      headers=AUTH).status_code, 404)
        self.assertIn("descartada", {a.estado for a in acoes.acoes.values()})
        self.assertEqual(acoes.estado_diario("d1").revisao, 1)  # recusa não sobe a revisão


class TestRevisaoDoDiarioNoPostgres(unittest.TestCase):
    def test_confirmar_sobe_revisao_e_pendencia_aparece(self):
        externo = f"teste-{uuid.uuid4().hex}"
        with conectar() as c, c.cursor() as cur:
            usuario = str(cur.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                      " RETURNING id", (externo,)).fetchone()[0])
            diario = str(cur.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id",
                                     (usuario,)).fetchone()[0])
        try:
            repo = AcaoRepoPostgres()
            acao = repo.registrar(t.Acao(id=str(uuid.uuid4()), usuario_id=usuario, diario_id=diario, turno_id=None,
                                         dominio="momentos", operacao="criar", alvo_id="mom-x"))
            self.assertEqual(repo.estado_diario(diario), t.EstadoDiario(0, frozenset({"mom-x"})))
            repo.marcar(acao.id, "confirmado", 1)
            repo.marcar(acao.id, "confirmado", 1)  # repetir não sobe de novo
            self.assertEqual(repo.estado_diario(diario), t.EstadoDiario(1, frozenset()))
            repo.marcar(acao.id, "desfeita")
            self.assertEqual(repo.estado_diario(diario).revisao, 2)
        finally:
            with conectar() as c:
                c.execute("DELETE FROM usuarios WHERE id_externo = %s", (externo,))


# --------------------------------------------------------------------------- apoio próximo
def _resposta(locais):
    return io.BytesIO(json.dumps({"places": locais}).encode())


def _local(id_, nome, lat=-23.551, lon=-46.631):
    return {"id": id_, "displayName": {"text": nome}, "formattedAddress": "Rua Fictícia, 1",
            "businessStatus": "OPERATIONAL", "location": {"latitude": lat, "longitude": lon}}


class TestPlacesEstruturado(unittest.TestCase):
    def test_quatro_estados(self):
        upa, longe = _local("p1", "UPA Centro"), _local("p2", "UPA Longe", lat=-23.7)
        casos = {
            "encontrado": [_resposta([upa, longe]), _resposta([]), _resposta([])],
            "sem_resultados": [_resposta([]), _resposta([]), _resposta([])],
            "parcial": [_resposta([upa]), OSError("timeout"), _resposta([])],
            "indisponivel": [OSError("a"), OSError("b"), OSError("c")],
        }
        for esperado, respostas in casos.items():
            with self.subTest(esperado=esperado):
                fila = list(respostas)

                def abrir(_req, timeout):
                    item = fila.pop(0)
                    if isinstance(item, Exception):
                        raise item
                    return item

                r = PlacesGoogle(chave="k", abrir=abrir).buscar(-23.55, -46.63)
                self.assertEqual(r.estado, esperado)
                if esperado == "encontrado":
                    self.assertEqual([u.id for u in r.unidades], ["p1"])  # fora do raio sai
                if esperado == "parcial":
                    self.assertEqual(r.categorias_indisponiveis, ["UBS"])

    def test_sem_chave_fica_indisponivel_sem_chamar_a_rede(self):
        self.assertEqual(PlacesGoogle(chave="", abrir=lambda *a, **k: 1 / 0).buscar(0, 0).estado, "indisponivel")


class TestRotaApoioProximo(unittest.TestCase):
    def setUp(self):
        self.chat = fakes.FakeChatRepo()
        self.conversa = self.chat.substituir("u1", None, True)
        self.places = fakes.FakePlaces(t.ResultadoApoioProximo(
            estado="encontrado", unidades=[t.UnidadeApoio("p1", "UPA", "UPA Centro", "Rua 1", 900)]))
        self.app = criar_app(repo=self.chat, resolver=RESOLVER, places=self.places)
        self.http = TestClient(self.app)

    def turno(self, estado, idade_minutos=0):
        turno = self.chat.reservar_turno(self.conversa.id, str(uuid.uuid4()), "h")
        criado = (datetime.now(timezone.utc) - timedelta(minutes=idade_minutos)).isoformat()
        self.chat.turnos[turno.id] = t.Turno(**{**turno.__dict__, "estado": estado, "criado_em": criado})
        return turno.id

    def post(self, turno_id, lat=-23.55, lon=-46.63):
        return self.http.post("/v1/apoio-proximo", headers=AUTH,
                              json={"turno_id": turno_id, "latitude": lat, "longitude": lon})

    def test_alerta_recente_busca_e_devolve_unidades(self):
        with patch.dict("os.environ", {"HABILITAR_PLACES": "1"}):
            r = self.post(self.turno("interrompido_por_risco"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["estado"], "encontrado")
        self.assertEqual(r.json()["unidades"][0]["distancia_metros"], 900)
        self.assertEqual(self.places.buscas, [(-23.55, -46.63)])

    def test_sem_habilitacao_responde_indisponivel_sem_consultar(self):
        with patch.dict("os.environ", {"HABILITAR_PLACES": "0"}):
            r = self.post(self.turno("interrompido_por_risco"))
        self.assertEqual(r.json()["estado"], "indisponivel")
        self.assertEqual(self.places.buscas, [])

    def test_elegibilidade(self):
        self.assertEqual(self.post(self.turno("respondido")).json()["codigo"], "sem_elegibilidade")
        self.assertEqual(self.post(self.turno("triagem_indisponivel")).status_code, 409)
        self.assertEqual(self.post(self.turno("interrompido_por_risco", 16)).json()["codigo"],
                         "elegibilidade_expirada")
        self.assertEqual(self.post("trn-inexistente").status_code, 404)

    def test_turno_de_chat_substituido_ou_de_outra_conta_responde_404(self):
        turno_id = self.turno("interrompido_por_risco")
        self.chat.substituir("u1", self.conversa.id, True)
        self.assertEqual(self.post(turno_id).status_code, 404)
        outra = self.chat.substituir("u2", None, True)
        alheio = self.chat.reservar_turno(outra.id, "k", "h")
        self.assertEqual(self.post(alheio.id).status_code, 404)

    def test_coordenadas_invalidas_e_limite(self):
        turno_id = self.turno("interrompido_por_risco")
        self.assertEqual(self.post(turno_id, lat=91).status_code, 422)
        self.assertEqual(self.post(turno_id, lon=-181).status_code, 422)
        self.app.state.limitador_apoio.limite = 2
        with patch.dict("os.environ", {"HABILITAR_PLACES": "1"}):
            codigos = [self.post(turno_id).status_code for _ in range(3)]
        self.assertEqual(codigos, [200, 200, 429])


# --------------------------------------------------------------------------- minimização e prazo
class TestMinimizacaoNoEnvio(unittest.TestCase):
    def servico(self, roteiro, **extra):
        self.modelo = ModeloRoteirizado(roteiro=roteiro)
        self.momentos, self.perfil = fakes.FakeMomentoRepo(), fakes.FakePerfilRepo()
        return ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=self.momentos,
                            perfil=self.perfil, triagem=fakes.FakeTriagem(),
                            classificacao=fakes.FakeClassificacao("sem_rotulo"), referencias=fakes.FakeReferencias(),
                            modelo=self.modelo, **extra)

    def ctx(self):
        return t.Contexto("u1", "d1", "req", None, "trn_1", HOJE)

    def test_provedor_so_ve_texto_tratado_e_registro_guarda_o_original(self):
        s = self.servico([
            [("registrar_momento", {"referencia_trecho": "T1", "resumo": "[PESSOA_1] acompanhou à consulta.",
                                    "categoria": "corpo_saude", "envolve_conflito": False,
                                    "referencia_temporal": "Ontem"})],
            "Que bom ter companhia.",
        ], minimizar=True)
        self.perfil.criar(t.MemoriaPerfil(id="m1", usuario_id="u1", tipo="contexto",
                                          texto="Clara é irmã da pessoa.", origem="chat"))
        r = s(self.ctx(), "Ontem Clara me acompanhou à consulta.")
        self.assertEqual(r.estado, "respondido", r)
        enviado = " ".join(str(m.content) for chamada in self.modelo.chamadas for m in chamada)
        self.assertNotIn("Clara", enviado)
        self.assertIn("[T1] Ontem [PESSOA_1] me acompanhou à consulta.", enviado)
        gravado = next(iter(self.momentos.momentos.values()))
        self.assertEqual(gravado.trecho_original, "Ontem Clara me acompanhou à consulta.")
        self.assertEqual(gravado.resumo, "Clara acompanhou à consulta.")
        self.assertEqual(gravado.data_do_acontecimento, date(2026, 12, 9))

    def test_com_texto_tratado_copiar_a_fala_ou_inventar_marcador_e_recusado(self):
        s = self.servico([
            [("registrar_momento", {"trecho_original": "Ontem Clara me acompanhou à consulta",
                                    "resumo": "x", "categoria": "outro", "envolve_conflito": False}),
             ("registrar_momento", {"referencia_trecho": "T1", "resumo": "[PESSOA_7] veio.",
                                    "categoria": "outro", "envolve_conflito": False})],
            "Certo.",
        ], minimizar=True)
        r = s(self.ctx(), "Ontem Clara me acompanhou à consulta.")
        self.assertEqual(r.efeitos, ())
        resultados = [m.content for m in self.modelo.chamadas[1] if m.type == "tool"]
        self.assertIn("use referencia_trecho", resultados[0])
        self.assertIn("marcadores que não vieram deste turno", resultados[1])

    def test_falha_do_filtro_nao_envia_texto_bruto(self):
        s = self.servico(["não deveria ser usado"], minimizar=True)
        with patch("equilibrium.privacidade.identificadores._remover", side_effect=RuntimeError("regex")):
            r = s(self.ctx(), "Hoje foi um dia comum.")
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual(self.modelo.chamadas, [])

    def test_prazo_do_turno_esgotado_nao_confirma_nada(self):
        lento = [("registrar_momento", {"trecho_original": "Hoje arrumei a casa inteira", "resumo": "Arrumou.",
                                        "categoria": "rotina_lazer", "envolve_conflito": False})]
        s = self.servico([lento, "Pronto."], limites=Limites(prazo_turno_segundos=0.0))
        time.sleep(0.01)
        r = s(self.ctx(), "Hoje arrumei a casa inteira.")
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual(self.momentos.momentos, {})


# --------------------------------------------------------------------------- avaliação do RAG
class TestAvaliacaoReferencias(unittest.TestCase):
    def test_metricas_no_formato_do_modo_conhecimento(self):
        resultados = {"p1": [("A", 0.9), ("B", 0.5)], "p2": [("B", 0.6), ("A", 0.4)], "fora": [("A", 0.2)]}
        r = avaliacao.avaliar(lambda p: resultados[p], [("p1", {"A"}, "tecnica"), ("p2", {"A"}, "coloquial")],
                              ["fora"])
        self.assertEqual(r["todas"], {"n": 2, "hit@1": 0.5, "hit@4": 1.0, "mrr": 0.75})
        self.assertEqual(r["nao_ficaram_em_primeiro"][0]["pergunta"], "p2")
        limiar_040 = next(x for x in r["limiares"] if x["limiar"] == 0.40)
        self.assertEqual((limiar_040["no_escopo_mantidas"], limiar_040["fora_rejeitadas"]), (2, 1))

    def test_dataset_existente_roda_no_indice_markdown(self):
        from test_referencias import embed_falso

        no_escopo, fora = avaliacao._perguntas()
        self.assertEqual(len(no_escopo), 40)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            cliente = chromadb.PersistentClient(path=pasta)
            ponteiro = R.Ponteiro(Path(pasta) / "p.json")
            R.Indexador(cliente, embed_falso, ponteiro).construir_validar_ativar()
            indice = R.IndiceReferencias(cliente, embed_falso, ponteiro, min_score=-1)
            r = avaliacao.avaliar(avaliacao.busca_indice_novo(indice), no_escopo, fora)
            self.assertEqual(r["total_no_escopo"], 40)
            self.assertGreater(r["todas"]["hit@4"], 0.5)
            del cliente


# --------------------------------------------------------------------------- onboarding
FORMULARIO = t.FormularioAnamnese(versao="teste-v1", campos=(
    t.CampoAnamnese("nome", "nome_preferido", "texto", "preferencia", "Prefere ser chamada de {valor}.",
                    {"obrigatorio": True, "max_caracteres": 40}, 1),
    t.CampoAnamnese("ritmo", "ritmo_conversa", "opcao", "preferencia", "Prefere {valor} por vez.",
                    {"opcoes": ["uma pergunta", "várias perguntas"]}, 2),
))


class TestOnboardingApi(unittest.TestCase):
    def setUp(self):
        self.perfil = fakes.FakePerfilRepo()
        self.repo = fakes.FakeOnboardingRepo(self.perfil)
        self.http = TestClient(criar_app(perfil_repo=self.perfil, onboarding_repo=self.repo, resolver=RESOLVER))

    def put(self, respostas, versao="teste-v1"):
        return self.http.put("/v1/perfil/onboarding", headers=AUTH,
                             json={"versao_formulario": versao, "respostas": respostas})

    def test_sem_formulario_publicado(self):
        self.assertEqual(self.http.get("/v1/perfil/onboarding", headers=AUTH).json()["versao_formulario"], None)
        self.assertEqual(self.put({"nome": {"valor": "Bia"}}).status_code, 404)

    def test_ciclo_criar_repetir_corrigir_e_conflito(self):
        self.repo.publicar(FORMULARIO)
        r = self.put({"nome": {"valor": "Bia"}, "ritmo": {"valor": "uma pergunta"}})
        self.assertEqual(r.status_code, 200, r.text)
        nome = r.json()["respostas"]["nome"]
        self.assertEqual((nome["texto"], nome["revisao"]), ("Prefere ser chamada de Bia.", 1))

        repetido = self.put({"nome": {"valor": "Bia", "revisao_esperada": None}})
        self.assertEqual(repetido.json()["respostas"]["nome"]["revisao"], 1)  # sem duplicar nem revisar
        self.assertEqual(len(self.perfil.memorias), 2)

        corrigido = self.put({"nome": {"valor": "Beatriz", "revisao_esperada": 1}})
        self.assertEqual(corrigido.json()["respostas"]["nome"]["revisao"], 2)
        self.assertEqual(corrigido.json()["respostas"]["ritmo"]["valor"], "uma pergunta")  # omissão preserva

        antigo = self.put({"nome": {"valor": "Bia", "revisao_esperada": 1},
                           "ritmo": {"valor": "várias perguntas", "revisao_esperada": 1}})
        self.assertEqual(antigo.status_code, 409)
        estado = self.http.get("/v1/perfil/onboarding", headers=AUTH).json()["respostas"]
        self.assertEqual(estado["ritmo"]["valor"], "uma pergunta")  # lote inteiro cancelado
        self.assertEqual(estado["nome"]["texto"], "Prefere ser chamada de Beatriz.")

    def test_validacao_por_campo(self):
        self.repo.publicar(FORMULARIO)
        r = self.put({"nome": {"valor": "x" * 41}, "ritmo": {"valor": "nenhuma"}, "idade": {"valor": "28"}})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(set(r.json()["campos"]), {"nome", "ritmo", "idade"})
        self.assertEqual(self.perfil.memorias, {})

    def test_arquivada_nao_reativa(self):
        self.repo.publicar(FORMULARIO)
        memoria_id = self.put({"nome": {"valor": "Bia"}}).json()["respostas"]["nome"]["memoria_id"]
        self.perfil.arquivar("u1", memoria_id, 1)
        self.assertEqual(self.put({"nome": {"valor": "Bia de novo"}}).status_code, 409)
        self.assertEqual(self.perfil.memorias[memoria_id].estado, "arquivado")

    def test_onboarding_nao_cria_momentos_nem_chama_modelo(self):
        momentos = fakes.FakeMomentoRepo()
        http = TestClient(criar_app(perfil_repo=self.perfil, onboarding_repo=self.repo, momento_repo=momentos,
                                    resolver=RESOLVER))
        self.repo.publicar(FORMULARIO)
        http.put("/v1/perfil/onboarding", headers=AUTH,
                 json={"versao_formulario": "teste-v1", "respostas": {"nome": {"valor": "Bia"}}})
        self.assertEqual(momentos.momentos, {})


class TestOnboardingPostgres(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid.uuid4().hex}"
        self.versao = f"teste-{uuid.uuid4().hex[:8]}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
        self.repo = OnboardingRepoPostgres()
        self.form = t.FormularioAnamnese(versao=self.versao, campos=FORMULARIO.campos)
        self.repo.publicar(self.form)

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))
            c.execute("DELETE FROM formularios_anamnese WHERE versao = %s", (self.versao,))

    def test_versao_publicada_e_imutavel_e_lote_e_atomico(self):
        with self.assertRaises(Conflito):
            self.repo.publicar(self.form)
        self.assertEqual(self.repo.formulario(self.versao).campos[0].chave_semantica, "nome_preferido")

        R1 = t.RespostaOnboarding
        criados = self.repo.aplicar(self.usuario, self.form, [R1("nome", "Bia", None), R1("ritmo", "uma pergunta", None)], HOJE)
        self.assertEqual([i.revisao for i in criados], [1, 1])
        self.repo.aplicar(self.usuario, self.form, [R1("nome", "Bia", 7)], HOJE)  # idêntico: inofensivo
        with self.assertRaises(Conflito):
            self.repo.aplicar(self.usuario, self.form,
                              [R1("ritmo", "várias perguntas", 1), R1("nome", "Beatriz", 5)], HOJE)
        estado = {i.campo_id: i for i in self.repo.estado(self.usuario, self.form)}
        self.assertEqual(estado["ritmo"].valor, "uma pergunta")
        self.assertEqual(estado["nome"].revisao, 1)

        memorias = PerfilRepoPostgres().listar(self.usuario, "ativo")
        self.assertEqual({m.origem for m in memorias}, {"onboarding"})
        self.assertEqual({m.chave_semantica for m in memorias}, {"nome_preferido", "ritmo_conversa"})

    def test_item_excluido_nao_volta_por_formulario_antigo(self):
        R1 = t.RespostaOnboarding
        item = self.repo.aplicar(self.usuario, self.form, [R1("nome", "Bia", None)], HOJE)[0]
        PerfilRepoPostgres().excluir(self.usuario, item.memoria_id, 1)
        with self.assertRaises(Conflito):
            self.repo.aplicar(self.usuario, self.form, [R1("nome", "Bia 2", 1)], HOJE)


if __name__ == "__main__":
    unittest.main()
