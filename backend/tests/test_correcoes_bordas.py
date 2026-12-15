"""Correções das bordas contra a especificação (§1, §2, §3), no PostgreSQL e ChromaDB reais.

- histórico visível gravado na conclusão do turno, só se a conversa seguir ativa;
- turnos da mesma conversa serializados;
- data local do aceite no fuso da conta (UTC sem fuso válido);
- recibo técnico (`turno_falhou`/`turno_em_reconciliacao`) preservado para o reenvio;
- `acoes_dominio`: registro idempotente, confirmação com janela de desfazer, isolamento;
- criação de Momento idempotente pelo ID estável.
"""

import hashlib
import importlib
import os
import runpy
import tempfile
import unittest
import uuid
from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import uuid4

import chromadb

from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.chat import ChatRepoPostgres, data_local
from equilibrium.dominio import tipos as t


class BasePostgres(unittest.TestCase):
    def setUp(self):
        self.id_externo = f"teste-{uuid4().hex}"
        with conectar() as conexao, conexao.cursor() as cur:
            self.usuario_id = str(cur.execute(
                "INSERT INTO usuarios (emissor_identidade, id_externo, fuso_iana)"
                " VALUES ('teste', %s, 'America/Sao_Paulo') RETURNING id", (self.id_externo,),
            ).fetchone()[0])
            self.diario_id = str(cur.execute(
                "INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario_id,),
            ).fetchone()[0])
        self.chat = ChatRepoPostgres()

    def tearDown(self):
        with conectar() as conexao, conexao.cursor() as cur:
            cur.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.id_externo,))


class TestChatRepoCorrecoes(BasePostgres):
    def test_conclusao_grava_fala_e_resposta_no_historico(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        turno = self.chat.reservar_turno(conversa.id, "k1", "h1")
        self.chat.concluir_turno(turno.id, "respondido", "Que legal.", (), mensagem_usuario="Hoje cozinhei.")
        turno2 = self.chat.reservar_turno(conversa.id, "k2", "h2")
        self.chat.concluir_turno(turno2.id, "respondido", "Entendi.", (), mensagem_usuario="Foi bom.")

        itens = self.chat.listar_mensagens(conversa.id, None).itens
        self.assertEqual([(m.ordem, m.papel, m.texto) for m in itens], [
            (1, "usuario", "Hoje cozinhei."), (2, "assistente", "Que legal."),
            (3, "usuario", "Foi bom."), (4, "assistente", "Entendi."),
        ])
        self.assertEqual({m.turno_id for m in itens[:2]}, {turno.id})

    def test_turno_de_conversa_substituida_nao_entra_no_historico(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        turno = self.chat.reservar_turno(conversa.id, "k1", "h1")
        self.chat.substituir(self.usuario_id, conversa.id, True)
        self.chat.concluir_turno(turno.id, "respondido", "Oi.", (), mensagem_usuario="Olá.")
        self.assertEqual(self.chat.listar_mensagens(conversa.id, None).itens, [])
        self.assertEqual(self.chat.turno_por_chave(conversa.id, "k1").estado, "respondido")

    def test_turnos_da_mesma_conversa_sao_serializados(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        primeiro = self.chat.reservar_turno(conversa.id, "k1", "h1")
        self.assertEqual(self.chat.reservar_turno(conversa.id, "k2", "h2"), "turno_em_processamento")
        self.chat.concluir_turno(primeiro.id, "respondido", "ok", ())
        self.assertIsInstance(self.chat.reservar_turno(conversa.id, "k2", "h2"), t.Turno)

    def test_turno_abandonado_nao_bloqueia_para_sempre(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        preso = self.chat.reservar_turno(conversa.id, "k1", "h1")
        with conectar() as conexao:
            conexao.execute("UPDATE turnos SET criado_em = now() - interval '1 hour' WHERE id = %s", (preso.id,))
        self.assertIsInstance(self.chat.reservar_turno(conversa.id, "k2", "h2"), t.Turno)

    def test_recibo_tecnico_fica_disponivel_para_o_reenvio(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        turno = self.chat.reservar_turno(conversa.id, "k1", "h1")
        self.chat.concluir_turno(turno.id, None, "rascunho", (), codigo="turno_em_reconciliacao",
                                 mensagem_usuario="Oi.")
        relido = self.chat.reservar_turno(conversa.id, "k1", "h1")
        self.assertIsInstance(relido, t.Turno)
        self.assertEqual(relido.codigo, "turno_em_reconciliacao")
        self.assertEqual(relido.recibo["resposta"], "rascunho")
        self.assertEqual(self.chat.listar_mensagens(conversa.id, None).itens, [])
        # Um turno em reconciliação não bloqueia a conversa.
        self.assertIsInstance(self.chat.reservar_turno(conversa.id, "k2", "h2"), t.Turno)

    def test_data_local_usa_o_fuso_da_conta(self):
        # 01:30 UTC de 11/12 ainda é 10/12 em São Paulo.
        agora = datetime(2026, 12, 11, 1, 30, tzinfo=timezone.utc)
        self.assertEqual(data_local("America/Sao_Paulo", agora), date(2026, 12, 10))
        self.assertEqual(data_local(None, agora), date(2026, 12, 11))
        self.assertEqual(data_local("Fuso/Invalido", agora), date(2026, 12, 11))


class TestAcaoRepoPostgres(BasePostgres):
    def _acao(self, **campos):
        dados = dict(id=str(uuid.uuid4()), usuario_id=self.usuario_id, diario_id=self.diario_id, turno_id=None,
                     dominio="momentos", operacao="criar", alvo_id="mom-1", payload={"efeito": {"resumo": "x"}})
        dados.update(campos)
        return t.Acao(**dados)

    def test_registro_idempotente_confirmacao_e_janela(self):
        repo = AcaoRepoPostgres()
        acao = self._acao()
        self.assertEqual(repo.registrar(acao).estado, "pendente")
        self.assertEqual(repo.registrar(acao).id, acao.id)  # retry não duplica
        confirmada = repo.marcar(acao.id, "confirmado", 1, {"extra": True})
        self.assertEqual((confirmada.estado, confirmada.revisao_efetivada), ("confirmado", 1))
        self.assertEqual(confirmada.payload, {"efeito": {"resumo": "x"}, "extra": True})
        self.assertGreater(datetime.fromisoformat(confirmada.vence_em), datetime.now(timezone.utc))

    def test_acao_de_outra_conta_ou_id_invalido_nao_aparece(self):
        repo = AcaoRepoPostgres()
        acao = repo.registrar(self._acao())
        self.assertIsNone(repo.obter(str(uuid.uuid4()), acao.id))
        self.assertIsNone(repo.obter(self.usuario_id, "nao-e-uuid"))
        self.assertEqual(repo.obter(self.usuario_id, acao.id).id, acao.id)

    def test_acoes_do_turno(self):
        conversa = self.chat.substituir(self.usuario_id, None, False)
        turno = self.chat.reservar_turno(conversa.id, "k1", "h1")
        repo = AcaoRepoPostgres()
        repo.registrar(self._acao(turno_id=turno.id))
        repo.registrar(self._acao(turno_id=turno.id, alvo_id="mom-2"))
        self.assertEqual(len(repo.do_turno(turno.id)), 2)


class TestMomentoIdempotente(unittest.TestCase):
    def test_criar_duas_vezes_devolve_o_mesmo_momento(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            cliente = chromadb.PersistentClient(path=pasta)
            colecao = cliente.get_or_create_collection("momentos", metadata={"hnsw:space": "cosine"})
            embed = lambda textos: [[b / 255 for b in hashlib.sha256(x.encode()).digest()[:8]] for x in textos]  # noqa: E731
            repo = MomentoRepoChroma(colecao=colecao, embed=embed)
            momento = t.Momento("mom-1", "d1", 1, "Resumo", "trecho", "outro", False, None, date(2026, 12, 10),
                                0, "sem_rotulo")
            repo.criar(momento)
            efeito = repo.criar(t.Momento(**{**momento.__dict__, "resumo": "Outro resumo"}))
            self.assertEqual(colecao.count(), 1)
            self.assertEqual(efeito.resumo, "Resumo")  # não sobrescreve o já gravado
            del cliente


class TestFluxoCompletoComBancosReais(BasePostgres):
    """Ciclo da §8 com PostgreSQL e ChromaDB reais (modelo e JEV falsos): registrar um
    Momento, ver o efeito, retomar o histórico, desfazer, e outra conta sem acesso."""

    def test_turno_desfazer_e_isolamento(self):
        from fastapi.testclient import TestClient

        from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
        from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
        from equilibrium.api.app import criar_app
        from equilibrium.bordas.identidade import emitir_token, resolver_identidade
        from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
        from equilibrium.dominio import fakes

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            cliente_chroma = chromadb.PersistentClient(path=pasta)
            colecao = cliente_chroma.get_or_create_collection("momentos", metadata={"hnsw:space": "cosine"})
            embed = lambda textos: [[b / 255 for b in hashlib.sha256(x.encode()).digest()[:8]] for x in textos]  # noqa: E731
            momentos, acoes, perfil = MomentoRepoChroma(colecao, embed), AcaoRepoPostgres(), PerfilRepoPostgres()
            modelo = ModeloRoteirizado(roteiro=[
                [("registrar_momento", {"trecho_original": "Ontem cozinhei para a família", "resumo": "Cozinhou.",
                                        "categoria": "rotina_lazer", "envolve_conflito": False,
                                        "referencia_temporal": "Ontem"}),
                 ("propor_memoria_perfil", {"texto": "Gosta de cozinhar para a família.",
                                            "trecho_original": "Adoro cozinhar para eles"})],
                "Que bom!",
            ])
            servico = ServicoTurno(chat=self.chat, acoes=acoes, momentos=momentos, perfil=perfil,
                                   triagem=fakes.FakeTriagem(), classificacao=fakes.FakeClassificacao("sem_rotulo"),
                                   referencias=fakes.FakeReferencias(), modelo=modelo)
            app = criar_app(repo=self.chat, perfil_repo=perfil, momento_repo=momentos, turno_service=servico,
                            resolver=resolver_identidade, acao_repo=acoes)
            http = TestClient(app)
            auth = {"Authorization": f"Bearer {emitir_token(self.usuario_id)}"}
            conversa = http.post("/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False},
                                 headers=auth).json()

            r = http.post(f"/v1/chats/{conversa['id']}/turnos", headers={**auth, "Idempotency-Key": "k1"},
                          json={"mensagem": "Ontem cozinhei para a família. Adoro cozinhar para eles."})
            self.assertEqual(r.status_code, 200, r.text)
            mom, mem = r.json()["efeitos"]
            self.assertEqual((mom["tipo"], mem["tipo"]), ("momento_criado", "memoria_perfil_criada"))
            hoje_sp = data_local("America/Sao_Paulo")
            self.assertEqual(mom["data_do_registro"], hoje_sp.isoformat())
            self.assertEqual(mom["data_do_acontecimento"], date.fromordinal(hoje_sp.toordinal() - 1).isoformat())

            historico = http.get("/v1/chat/ativo", headers=auth).json()["mensagens"]
            self.assertEqual([m["papel"] for m in historico], ["usuario", "assistente"])
            self.assertEqual(http.get(f"/v1/momentos/{mom['recurso_id']}", headers=auth).status_code, 200)

            # Outra conta não vê nem desfaz.
            outro = f"teste-{uuid4().hex}"
            with conectar() as conexao, conexao.cursor() as cur:
                outro_id = str(cur.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES"
                                           " ('teste', %s) RETURNING id", (outro,)).fetchone()[0])
                cur.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (outro_id,))
            try:
                auth2 = {"Authorization": f"Bearer {emitir_token(outro_id)}"}
                self.assertEqual(http.get(f"/v1/momentos/{mom['recurso_id']}", headers=auth2).status_code, 404)
                self.assertEqual(http.post(f"/v1/acoes/{mom['acao_id']}/desfazer", headers=auth2).status_code, 404)
            finally:
                with conectar() as conexao:
                    conexao.execute("DELETE FROM usuarios WHERE id_externo = %s", (outro,))

            for efeito in (mom, mem):
                d = http.post(f"/v1/acoes/{efeito['acao_id']}/desfazer", headers=auth)
                self.assertEqual(d.status_code, 200, d.text)
            self.assertEqual(http.get(f"/v1/momentos/{mom['recurso_id']}", headers=auth).status_code, 404)
            self.assertEqual(http.get("/v1/perfil/memorias", headers=auth).json()["itens"], [])
            del cliente_chroma


class TestApiCorrecoes(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from equilibrium.api.app import criar_app
        from equilibrium.dominio import fakes

        self.momentos = fakes.FakeMomentoRepo()
        self.classificacao = fakes.FakeClassificacao("classificada", [{"rotulo": "joy", "grupo": "joy",
                                                                        "score": 0.9, "origem": "classificada"}])
        app = criar_app(momento_repo=self.momentos, classificacao=self.classificacao,
                        resolver=lambda _tk: t.Contexto(usuario_id="u1", diario_id="d1", request_id="r"))
        self.client = TestClient(app)
        self.auth = {"Authorization": "Bearer x"}
        self.momentos.criar(t.Momento("mom-1", "d1", 1, "Resumo", "trecho antigo", "outro", False, None,
                                      date(2026, 12, 10), 0, "sem_rotulo"))

    def test_editar_trecho_reclassifica_e_cliente_nao_define_rotulos(self):
        r = self.client.patch("/v1/momentos/mom-1", headers=self.auth,
                              json={"revisao": 1, "trecho_original": "trecho novo", "estado_classificacao": "sem_rotulo"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["estado_classificacao"], "classificada")
        self.assertEqual(self.classificacao.trechos, ["trecho novo"])

    def test_reclassificacao_com_falha_salva_lista_vazia_indisponivel(self):
        self.classificacao.classificar = lambda _t: 1 / 0
        r = self.client.patch("/v1/momentos/mom-1", headers=self.auth,
                              json={"revisao": 1, "trecho_original": "trecho novo"})
        self.assertEqual((r.json()["estado_classificacao"], r.json()["emocoes"]), ("indisponivel", []))

    def test_editar_categoria_preserva_rotulos(self):
        r = self.client.patch("/v1/momentos/mom-1", headers=self.auth, json={"revisao": 1, "categoria": "relacoes"})
        self.assertEqual(r.json()["estado_classificacao"], "sem_rotulo")
        self.assertEqual(self.classificacao.trechos, [])


class TestSegredoJwt(unittest.TestCase):
    def test_segredo_de_desenvolvimento_exige_modo_dev_explicito(self):
        import equilibrium.bordas.identidade as identidade

        self.addCleanup(importlib.reload, identidade)
        with patch("dotenv.load_dotenv"):
            for ambiente in ({}, {"AMBIENTE": "producao"}, {"AMBIENTE": "homologacao"},
                             {"AMBIENTE": "desconhecido"}):
                for segredo in ({}, {"JWT_SECRET": " "}, {"JWT_SECRET": "dev-secret"}):
                    with self.subTest(ambiente=ambiente, segredo=segredo), patch.dict(
                        os.environ, ambiente | segredo, clear=True
                    ):
                        with self.assertRaisesRegex(RuntimeError, "JWT_SECRET"):
                            importlib.reload(identidade)
            with patch.dict(os.environ, {"AMBIENTE": "dev"}, clear=True):
                self.assertEqual(importlib.reload(identidade).SEGREDO, "dev-secret")


class TestEntradaASGI(unittest.TestCase):
    def test_rascunhos_bloqueiam_startup_fora_do_dev(self):
        from equilibrium.guardrails import ConfigInvalida

        with patch("equilibrium.api.app.criar_app_producao") as criar:
            for ambiente in ({}, {"AMBIENTE": "producao"}):
                with self.subTest(ambiente=ambiente), patch.dict(os.environ, ambiente, clear=True):
                    with self.assertRaisesRegex(ConfigInvalida, "aprovação clínica"):
                        runpy.run_module("equilibrium.api.principal")
            criar.assert_not_called()
            with patch.dict(os.environ, {"AMBIENTE": "dev"}, clear=True):
                self.assertIs(runpy.run_module("equilibrium.api.principal")["app"], criar.return_value)


if __name__ == "__main__":
    unittest.main()
