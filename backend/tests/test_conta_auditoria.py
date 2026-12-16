"""B6.4 exportação e exclusão de conta (LGPD, item 34) e B6.5 auditoria de dados (item 37)."""

import json
import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas import identidade
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.auditoria import AuditoriaPostgres
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.conta import ContaRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

SENTINELA = "SENTINELA-TEXTO-DA-PESSOA"


class Conta:
    def __init__(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                                         (self.externo,)).fetchone()[0])
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0])
        self.token = identidade.emitir_token(self.usuario)
        self.h = {"Authorization": f"Bearer {self.token}"}

    def apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))


def momento(i, diario):
    return t.Momento(id=str(uuid4()), diario_id=diario, revisao=1, resumo=f"resumo {SENTINELA}", trecho_original="x",
                     categoria="outro", envolve_conflito=False, data_do_acontecimento=date(2026, 1, 5),
                     data_do_registro=date(2026, 1, 5), dia_ordinal=date(2026, 1, 5).toordinal(), estado_classificacao="sem_rotulo")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        ambiente = patch.dict(os.environ, {"ENVIRONMENT": "local",
                                           "EQ_REGISTRO_EXCLUSOES": os.path.join(self._tmp.name, "exclusoes.jsonl")})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.a, self.b = Conta(), Conta()
        self.addCleanup(self.a.apagar)
        self.addCleanup(self.b.apagar)
        self.chat, self.perfil = ChatRepoPostgres(), PerfilRepoPostgres()
        self.momentos = fakes.FakeMomentoRepo()
        self.conta = ContaRepoPostgres(self.momentos)
        self.auditoria = AuditoriaPostgres()
        self.app = criar_app(repo=self.chat, perfil_repo=self.perfil, momento_repo=self.momentos, acao_repo=AcaoRepoPostgres(),
                             job_repo=JobRepoPostgres(), conta_repo=self.conta, auditoria=self.auditoria)
        self.http = TestClient(self.app, raise_server_exceptions=False)
        self.momento_de = {}
        for c in (self.a, self.b):
            self.momento_de[c.usuario] = momento(1, c.diario)
            self.momentos.criar(self.momento_de[c.usuario])
            self.perfil.criar(t.MemoriaPerfil(id="", usuario_id=c.usuario, tipo="vinculo", texto=f"Texto {SENTINELA}", origem="chat"))
            conversa = self.chat.substituir(c.usuario, None, False)
            turno = self.chat.reservar_turno(conversa.id, "k", "h")
            self.chat.concluir_turno(turno.id, "respondido", "Resposta", (), mensagem_usuario=f"Fala {SENTINELA}")
            JobRepoPostgres().criar(c.diario, date(2026, 1, 1), date(2026, 1, 31), False, uuid4().hex, "h")

    def eventos(self, usuario=None):
        with conectar() as c:
            return c.execute("SELECT acao, recurso_tipo, recurso_id, resultado, request_id FROM auditoria_dados"
                             + (" WHERE usuario_id = %s" if usuario else "") + " ORDER BY id", (usuario,) if usuario else ()).fetchall()


class TestExportacao(Base):
    def test_exporta_so_os_dados_da_propria_conta(self):
        r = self.http.post("/v1/me/exportacoes", headers=self.a.h)
        self.assertEqual(r.status_code, 201, r.text)
        corpo = r.json()
        self.assertTrue(corpo["id"].startswith("exp_"))
        dados = corpo["dados"]
        self.assertEqual(len(dados["memorias"]), 1)
        self.assertEqual(len(dados["momentos"]), 1)
        self.assertEqual(len(dados["relatorios"]), 1)
        self.assertEqual(len(dados["mensagens"]), 2)
        self.assertIn(SENTINELA, json.dumps(dados))  # é o dado da própria pessoa
        self.assertEqual([m["id"] for m in dados["momentos"]], [f"mom_{self.momento_de[self.a.usuario].id}"])
        outro = self.http.post("/v1/me/exportacoes", headers=self.b.h).json()["dados"]
        self.assertEqual([m["id"] for m in outro["momentos"]], [f"mom_{self.momento_de[self.b.usuario].id}"])
        self.assertNotIn(self.a.usuario, json.dumps(outro))
        self.assertNotIn(self.momento_de[self.a.usuario].id, json.dumps(outro))

    def test_exportar_exige_sessao_e_gera_evento_sem_conteudo(self):
        self.assertEqual(self.http.post("/v1/me/exportacoes").status_code, 401)
        self.http.post("/v1/me/exportacoes", headers=self.a.h)
        eventos = self.eventos(self.a.usuario)
        self.assertEqual([e[0] for e in eventos], ["conta.exportar"])
        self.assertNotIn("SENTINELA", json.dumps(eventos, default=str))


class TestExclusao(Base):
    def excluir(self, h, corpo=None):
        return self.http.request("DELETE", "/v1/me", headers=h, json={"confirmar_exclusao": True} if corpo is None else corpo)

    def test_sem_confirmacao_e_422_e_nada_muda(self):
        self.assertEqual(self.excluir(self.a.h, {}).status_code, 422)
        self.assertEqual(self.excluir(self.a.h, {"confirmar_exclusao": False}).status_code, 422)
        self.assertEqual(self.http.get("/v1/me", headers=self.a.h).status_code, 200)

    def test_exclusao_remove_postgres_e_chroma_e_o_token_antigo_vira_401(self):
        r = self.excluir(self.a.h)
        self.assertEqual((r.status_code, r.json()["estado"]), (200, "concluida"), r.text)
        with conectar() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM usuarios WHERE id = %s", (self.a.usuario,)).fetchone()[0], 0)
            for tabela in ("diarios", "conversas", "memorias_perfil", "acoes_dominio"):
                col = "diario_id" if tabela == "acoes_dominio" else "usuario_id"
                valor = self.a.diario if tabela == "acoes_dominio" else self.a.usuario
                self.assertEqual(c.execute(f"SELECT count(*) FROM {tabela} WHERE {col} = %s", (valor,)).fetchone()[0], 0, tabela)
            self.assertEqual(c.execute("SELECT count(*) FROM jobs_relatorio WHERE diario_id = %s", (self.a.diario,)).fetchone()[0], 0)
        self.assertEqual(self.momentos.listar(self.a.diario, None, None, None, None).itens, [])  # Chroma
        self.assertEqual(self.http.get("/v1/me", headers=self.a.h).status_code, 401)  # token antigo
        self.assertEqual(self.http.post("/v1/me/exportacoes", headers=self.a.h).status_code, 401)

    def test_a_outra_conta_nao_e_tocada(self):
        self.excluir(self.a.h)
        self.assertEqual(self.http.get("/v1/me", headers=self.b.h).status_code, 200)
        self.assertEqual(len(self.momentos.listar(self.b.diario, None, None, None, None).itens), 1)
        dados = self.http.post("/v1/me/exportacoes", headers=self.b.h).json()["dados"]
        self.assertEqual((len(dados["memorias"]), len(dados["mensagens"])), (1, 2))

    def test_registro_minimo_sem_conteudo_e_evento_de_auditoria(self):
        self.excluir(self.a.h)
        with conectar() as c:
            colunas = {l[0] for l in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'exclusoes_conta'")}
            linha = c.execute("SELECT estado, identidade_hash FROM exclusoes_conta WHERE usuario_id = %s", (self.a.usuario,)).fetchone()
        self.assertEqual(colunas, {"usuario_id", "diario_id", "identidade_hash", "estado", "solicitado_em", "concluido_em"})
        self.assertEqual(linha[0], "concluida")
        self.assertNotIn(self.a.externo, linha[1])  # só o hash da identidade externa
        self.assertEqual([e[0] for e in self.eventos(self.a.usuario)], ["conta.excluir"])
        self.assertEqual(self.eventos(self.a.usuario)[0][3], "ok")

    def test_exclusao_parcial_e_retomada_com_seguranca(self):
        # Falha no Chroma: a conta já está bloqueada, nada foi apagado do Postgres, e a retomada conclui.
        original = self.momentos.excluir_diario

        def quebrado(_diario):
            raise RuntimeError("chroma fora")

        self.momentos.excluir_diario = quebrado
        r = self.excluir(self.a.h)
        self.assertEqual(r.status_code, 503, r.text)
        with conectar() as c:
            self.assertEqual(c.execute("SELECT estado FROM usuarios WHERE id = %s", (self.a.usuario,)).fetchone()[0], "bloqueado")
            self.assertEqual(c.execute("SELECT estado FROM exclusoes_conta WHERE usuario_id = %s", (self.a.usuario,)).fetchone()[0], "bloqueada")
        self.assertEqual(self.http.get("/v1/me", headers=self.a.h).status_code, 401)  # bloqueada antes da purga
        self.momentos.excluir_diario = original
        self.assertEqual(self.conta.retomar_pendentes(), 1)
        with conectar() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM usuarios WHERE id = %s", (self.a.usuario,)).fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT estado FROM exclusoes_conta WHERE usuario_id = %s", (self.a.usuario,)).fetchone()[0], "concluida")
        self.assertEqual(self.momentos.listar(self.a.diario, None, None, None, None).itens, [])
        self.assertEqual(self.conta.retomar_pendentes(), 0)  # idempotente

    def test_reaplicar_exclusoes_depois_de_restaurar_um_backup(self):
        self.excluir(self.a.h)
        # "restauração": o backup anterior devolve a conta (e seus dados) e o Chroma antigo
        with conectar() as c:
            c.execute("INSERT INTO usuarios (id, emissor_identidade, id_externo) VALUES (%s, 'teste', %s)", (self.a.usuario, self.a.externo))
            c.execute("INSERT INTO diarios (id, usuario_id) VALUES (%s, %s)", (self.a.diario, self.a.usuario))
        self.momentos.criar(momento(9, self.a.diario))
        self.assertEqual(self.conta.reaplicar_exclusoes(), 1)
        with conectar() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM usuarios WHERE id = %s", (self.a.usuario,)).fetchone()[0], 0)
        self.assertEqual(self.momentos.listar(self.a.diario, None, None, None, None).itens, [])
        self.assertEqual(self.http.get("/v1/me", headers=self.a.h).status_code, 401)


class TestAuditoriaDeDados(Base):
    def test_cada_operacao_gera_evento_sem_conteudo_pessoal(self):
        memoria = self.perfil.listar(self.a.usuario, None)[0]
        mid = f"mem_{memoria.id}"
        r = self.http.patch(f"/v1/perfil/memorias/{mid}", headers=self.a.h, json={"texto": f"novo {SENTINELA}", "revisao": memoria.revisao})
        self.assertEqual(r.status_code, 200, r.text)
        revisao = r.json()["revisao"]
        self.http.request("DELETE", f"/v1/perfil/memorias/{mid}", headers=self.a.h, json={"revisao": revisao})
        conversa = self.chat.obter_ativa(self.a.usuario)
        self.http.post(f"/v1/chats/cnv_{conversa.id}/concluir", headers={**self.a.h, "Idempotency-Key": "c1"}, json={"confirmar_exclusao": True})
        acoes = [e[0] for e in self.eventos(self.a.usuario)]
        self.assertEqual(acoes, ["perfil.editar", "perfil.excluir", "chat.concluir"])
        for e in self.eventos(self.a.usuario):
            self.assertEqual(e[3], "ok")
            self.assertTrue(e[4])  # request_id
        self.assertNotIn("SENTINELA", json.dumps(self.eventos(), default=str))

    def test_falha_tambem_e_registrada(self):
        memoria = self.perfil.listar(self.a.usuario, None)[0]
        r = self.http.patch(f"/v1/perfil/memorias/mem_{memoria.id}", headers=self.a.h, json={"texto": "x", "revisao": 999})
        self.assertEqual(r.status_code, 409)
        self.assertEqual([(e[0], e[3]) for e in self.eventos(self.a.usuario)], [("perfil.editar", "conflito")])

    def test_tabela_nao_tem_coluna_de_texto_livre(self):
        with conectar() as c:
            cols = {l[0]: l[1] for l in c.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'auditoria_dados'")}
        self.assertEqual(set(cols), {"id", "ocorrido_em", "usuario_id", "acao", "recurso_tipo", "recurso_id", "resultado", "request_id"})

    def test_auditoria_que_falha_nao_derruba_a_operacao(self):
        with patch.object(self.auditoria, "registrar", side_effect=RuntimeError("banco de auditoria fora")):
            self.assertEqual(self.http.post("/v1/me/exportacoes", headers=self.a.h).status_code, 201)


class TestHabilitacao(unittest.TestCase):
    def test_fora_de_local_e_homologacao_as_rotas_so_abrem_com_aprovacao(self):
        app = criar_app(conta_repo=ContaRepoPostgres(fakes.FakeMomentoRepo()), auditoria=AuditoriaPostgres(),
                        resolver=lambda _t: t.Contexto("u", "d", "r"))
        http = TestClient(app, raise_server_exceptions=False)
        with patch.dict(os.environ, {"ENVIRONMENT": "producao", "EQ_CONTA_CICLO_DE_VIDA": ""}):
            self.assertEqual(http.post("/v1/me/exportacoes", headers={"Authorization": "Bearer x"}).status_code, 404)
            self.assertEqual(http.request("DELETE", "/v1/me", headers={"Authorization": "Bearer x"}, json={"confirmar_exclusao": True}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
