"""Adendo A / REQ-12: concluir o check-in apaga a conversa na hora; Momentos, Memórias e relatórios ficam."""

import io
import logging
import os
import re
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

AUTH = {"Authorization": "Bearer x"}
CONFIRMA = {"confirmar_exclusao": True}
FALA, RESPOSTA = "SENTINELA-FALA do usuario", "SENTINELA-RESPOSTA do assistente"


class Conta:
    def __init__(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (self.usuario,)).fetchone()[0])

    def apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))


class Base(unittest.TestCase):
    def setUp(self):
        self.chat, self.acoes, self.perfil = ChatRepoPostgres(), AcaoRepoPostgres(), PerfilRepoPostgres()
        self.momentos = fakes.FakeMomentoRepo()
        self.places = fakes.FakePlaces()
        self.dono, self.outra = Conta(), Conta()
        self.addCleanup(self.dono.apagar)
        self.addCleanup(self.outra.apagar)
        self.http = self.cliente(self.dono)
        self.http_outra = self.cliente(self.outra)
        self.conversa = self.chat.substituir(self.dono.usuario, None, False)

    def cliente(self, conta):
        app = criar_app(repo=self.chat, acao_repo=self.acoes, perfil_repo=self.perfil, momento_repo=self.momentos,
                        places=self.places, classificacao=fakes.FakeClassificacao(),
                        resolver=lambda _tk: t.Contexto(conta.usuario, conta.diario, "req-1"))
        return TestClient(app, raise_server_exceptions=False)

    def turno(self, chave="k1", estado="respondido", codigo=None, conversa=None):
        conversa = conversa or self.conversa
        turno = self.chat.reservar_turno(conversa.id, chave, f"h-{chave}")
        self.chat.concluir_turno(turno.id, estado, RESPOSTA, (), codigo=codigo, mensagem_usuario=FALA)
        return turno

    def concluir(self, chave="c1", http=None, conversa=None, corpo=CONFIRMA):
        return (http or self.http).post(f"/v1/chats/cnv_{(conversa or self.conversa).id}/concluir", json=corpo,
                                        headers={**AUTH, "Idempotency-Key": chave})

    def sql(self, consulta, *params):
        with conectar() as c:
            return c.execute(consulta, params).fetchall()

    def mensagens(self, conversa=None):
        return self.sql("SELECT count(*) FROM mensagens WHERE conversa_id = %s", (conversa or self.conversa).id)[0][0]


class TestContrato(Base):
    def test_sucesso_apaga_mensagens_e_conteudo_dos_recibos(self):
        t1, t2 = self.turno("k1"), self.turno("k2")
        self.assertEqual(self.mensagens(), 4)
        r = self.concluir()
        self.assertEqual((r.status_code, r.json()), (200, {"estado": "concluida", "mensagens_apagadas": 4}), r.text)
        self.assertEqual(self.mensagens(), 0)
        # recibos: nada de texto; ficam id, estado, chave e hash (decisão 5a)
        for turno in (t1, t2):
            (estado, codigo, recibo, chave, hash_) = self.sql(
                "SELECT estado, codigo, recibo, chave_idempotencia, hash_requisicao FROM turnos WHERE id = %s", turno.id)[0]
            self.assertEqual((estado, chave), ("respondido", turno.chave_idempotencia))
            self.assertEqual(hash_, turno.hash_requisicao)
            self.assertNotIn("SENTINELA", str(recibo))
            self.assertEqual(recibo, {})
        self.assertEqual(self.sql("SELECT estado FROM conversas WHERE id = %s", self.conversa.id)[0][0], "concluida")

    def test_nada_de_texto_em_nenhuma_tabela_depois_de_concluir(self):
        self.turno()
        self.concluir()
        tabelas = [l[0] for l in self.sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        for tabela in tabelas:
            achados = self.sql(f'SELECT count(*) FROM "{tabela}" t WHERE t::text LIKE %s', "%SENTINELA%")[0][0]
            self.assertEqual(achados, 0, tabela)

    def test_depois_de_concluir_nao_ha_chat_ativo_e_um_novo_comeca_pelo_post(self):
        self.turno()
        self.concluir()
        self.assertIsNone(self.http.get("/v1/chat/ativo", headers=AUTH).json()["conversa"])
        nova = self.http.post("/v1/chat/ativo", headers=AUTH, json={"conversa_esperada": None, "confirmar_exclusao": False})
        self.assertEqual(nova.status_code, 200, nova.text)
        self.assertNotEqual(nova.json()["id"].removeprefix("cnv_"), self.conversa.id)

    def test_mesma_chave_devolve_o_mesmo_resultado_sem_reapagar_outra_chave_da_404(self):
        self.turno()
        a = self.concluir("c1")
        b = self.concluir("c1")
        self.assertEqual((b.status_code, b.json()), (200, a.json()))
        outra = self.concluir("c2")
        self.assertEqual(outra.status_code, 404, outra.text)
        self.assertEqual(self.sql("SELECT count(*) FROM exclusoes_conversa WHERE conversa_id = %s", self.conversa.id)[0][0], 1)

    def test_sem_confirmacao_e_422_e_nada_e_apagado(self):
        self.turno()
        for corpo in ({"confirmar_exclusao": False}, {}):
            r = self.concluir(corpo=corpo)
            self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(self.mensagens(), 2)
        sem_chave = self.http.post(f"/v1/chats/cnv_{self.conversa.id}/concluir", json=CONFIRMA, headers=AUTH)
        self.assertEqual((sem_chave.status_code, sem_chave.json()["codigo"]), (422, "idempotency_key_ausente"))

    def test_chat_vazio_pode_ser_concluido(self):
        r = self.concluir()
        self.assertEqual((r.status_code, r.json()["mensagens_apagadas"]), (200, 0))


class TestIsolamentoEIdsAntigos(Base):
    def test_outra_conta_inexistente_e_ja_concluido_dao_404(self):
        self.turno()
        self.assertEqual(self.concluir(http=self.http_outra).status_code, 404)
        self.assertEqual(self.mensagens(), 2)
        self.assertEqual(self.http.post(f"/v1/chats/cnv_{uuid4()}/concluir", json=CONFIRMA,
                                        headers={**AUTH, "Idempotency-Key": "x"}).status_code, 404)
        self.concluir("c1")
        self.assertEqual(self.concluir("c9").status_code, 404)

    def test_ids_antigos_de_chat_e_turno_e_apoio_proximo_dao_404(self):
        turno = self.turno("k1", estado="interrompido_por_risco")
        self.concluir()
        self.assertEqual(self.http.get(f"/v1/chats/cnv_{self.conversa.id}/mensagens", headers=AUTH).status_code, 404)
        self.assertEqual(self.http.post(f"/v1/chats/cnv_{self.conversa.id}/turnos", json={"mensagem": "oi"},
                                        headers={**AUTH, "Idempotency-Key": "novo"}).status_code, 404)
        with patch.dict(os.environ, {"HABILITAR_PLACES": "1"}):
            apoio = self.http.post("/v1/apoio-proximo", headers=AUTH,
                                   json={"turno_id": f"trn_{turno.id}", "latitude": -8.0, "longitude": -34.9})
        self.assertEqual(apoio.status_code, 404, apoio.text)
        self.assertEqual(self.places.buscas, [])
        # nem com um chat novo ativo o turno antigo volta a valer
        self.http.post("/v1/chat/ativo", headers=AUTH, json={"conversa_esperada": None, "confirmar_exclusao": False})
        with patch.dict(os.environ, {"HABILITAR_PLACES": "1"}):
            apoio = self.http.post("/v1/apoio-proximo", headers=AUTH,
                                   json={"turno_id": f"trn_{turno.id}", "latitude": -8.0, "longitude": -34.9})
        self.assertEqual(apoio.status_code, 404)


class TestTurnoEmAndamento(Base):
    def test_turno_em_processamento_da_409_e_nada_e_apagado(self):
        self.turno("k1")
        self.chat.reservar_turno(self.conversa.id, "k2", "h2")  # aceito, sem recibo
        r = self.concluir()
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "turno_em_processamento"), r.text)
        self.assertEqual(self.mensagens(), 2)
        self.assertEqual(self.sql("SELECT estado FROM conversas WHERE id = %s", self.conversa.id)[0][0], "ativa")

    def test_turno_em_reconciliacao_ou_acao_incerta_da_409(self):
        turno = self.chat.reservar_turno(self.conversa.id, "k1", "h1")
        self.chat.concluir_turno(turno.id, None, "", (), codigo="turno_em_reconciliacao")
        r = self.concluir()
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "turno_em_reconciliacao"), r.text)
        with conectar() as c:
            c.execute("UPDATE turnos SET codigo = 'turno_falhou' WHERE id = %s", (turno.id,))
        acao = self.acoes.registrar(t.Acao(id=str(uuid4()), usuario_id=self.dono.usuario, diario_id=self.dono.diario,
                                           turno_id=turno.id, dominio="momentos", operacao="criar", alvo_id="mom_1"))
        self.acoes.marcar(acao.id, "incerto")
        r = self.concluir()
        self.assertEqual((r.status_code, r.json()["codigo"]), (409, "turno_em_reconciliacao"))
        self.acoes.marcar(acao.id, "confirmado", 1)  # resolvida: agora pode concluir
        self.assertEqual(self.concluir().status_code, 200)

    def test_turno_abandonado_alem_da_janela_nao_trava_a_conclusao(self):
        turno = self.chat.reservar_turno(self.conversa.id, "k1", "h1")
        with conectar() as c:
            c.execute("UPDATE turnos SET criado_em = now() - interval '10 minutes' WHERE id = %s", (turno.id,))
        self.assertEqual(self.concluir().status_code, 200)

    def test_turno_que_termina_depois_nao_grava_texto_numa_conversa_concluida(self):
        turno = self.chat.reservar_turno(self.conversa.id, "k1", "h1")
        with conectar() as c:
            c.execute("UPDATE turnos SET criado_em = now() - interval '10 minutes' WHERE id = %s", (turno.id,))
        self.concluir()
        self.chat.concluir_turno(turno.id, "respondido", RESPOSTA, (), mensagem_usuario=FALA)  # chegou tarde
        self.assertEqual(self.mensagens(), 0)
        self.assertNotIn("SENTINELA", str(self.sql("SELECT recibo FROM turnos WHERE id = %s", turno.id)))


class TestAtomicidade(Base):
    def test_falha_no_meio_nao_apaga_parcialmente_e_o_reenvio_com_a_mesma_chave_funciona(self):
        self.turno()
        with conectar() as c:
            c.execute("CREATE OR REPLACE FUNCTION falha_teste() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'falha de teste'; END $$ LANGUAGE plpgsql")
            c.execute("CREATE TRIGGER falha_teste BEFORE INSERT ON exclusoes_conversa FOR EACH ROW EXECUTE FUNCTION falha_teste()")
        try:
            r = self.concluir()
            self.assertEqual(r.status_code, 503, r.text)
        finally:
            with conectar() as c:
                c.execute("DROP TRIGGER falha_teste ON exclusoes_conversa")
                c.execute("DROP FUNCTION falha_teste()")
        self.assertEqual(self.mensagens(), 2)  # nada apagado
        self.assertIn("SENTINELA", str(self.sql("SELECT recibo FROM turnos WHERE conversa_id = %s", self.conversa.id)))
        self.assertEqual(self.sql("SELECT estado FROM conversas WHERE id = %s", self.conversa.id)[0][0], "ativa")
        retry = self.concluir()
        self.assertEqual((retry.status_code, retry.json()["mensagens_apagadas"]), (200, 2))

    def test_duas_conclusoes_simultaneas_apagam_uma_vez(self):
        import threading
        self.turno()
        resultados = []
        barreira = threading.Barrier(2)

        def rodar(chave):
            barreira.wait()
            resultados.append(self.concluir(chave).status_code)

        fios = [threading.Thread(target=rodar, args=(c,)) for c in ("a", "b")]
        [f.start() for f in fios]
        [f.join() for f in fios]
        self.assertEqual(sorted(resultados), [200, 404])


class TestOQueFica(Base):
    def test_momentos_memorias_relatorios_e_o_desfazer_continuam(self):
        turno = self.turno()
        momento = t.Momento("mom_1", self.dono.diario, 1, "Resumo do momento", "trecho", "outro", False, None,
                            date(2026, 12, 10), 0, "sem_rotulo")
        self.momentos.criar(momento)
        memoria = self.perfil.criar(t.MemoriaPerfil(id="", usuario_id=self.dono.usuario, tipo="vinculo",
                                                    texto="Clara é minha irmã.", origem="chat"))
        job_id = None
        with conectar() as c:
            job_id = c.execute("INSERT INTO jobs_relatorio (relatorio_id, diario_id, inicio, fim) VALUES ('rel_x', %s,"
                               " '2026-01-01', '2026-01-31') RETURNING id", (self.dono.diario,)).fetchone()[0]
        acao = self.acoes.registrar(t.Acao(
            id=str(uuid4()), usuario_id=self.dono.usuario, diario_id=self.dono.diario, turno_id=turno.id,
            dominio="momentos", operacao="criar", alvo_id="mom_1",
            payload={"efeito": {"resumo": "SENTINELA-RESUMO-EFEITO"}}))
        self.acoes.marcar(acao.id, "confirmado", 1)

        self.assertEqual(self.concluir().status_code, 200)

        self.assertIsNotNone(self.momentos.obter(self.dono.diario, "mom_1"))
        self.assertEqual([m.id for m in self.perfil.listar(self.dono.usuario, "ativo")], [memoria.id])
        self.assertEqual(len(self.sql("SELECT 1 FROM jobs_relatorio WHERE id = %s", job_id)), 1)
        # payload de reconciliação (efeito do turno) descartado; ação continua, referência ao turno sem conteúdo
        (estado, turno_ref, payload) = self.sql("SELECT estado, turno_id, payload FROM acoes_dominio WHERE id = %s", acao.id)[0]
        self.assertEqual((estado, str(turno_ref)), ("confirmado", turno.id))
        self.assertNotIn("efeito", payload)
        # decisão 5b: o Desfazer segue valendo dentro da janela, mesmo depois de concluir
        r = self.http.post(f"/v1/acoes/act_{acao.id}/desfazer", headers=AUTH)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(self.momentos.obter(self.dono.diario, "mom_1"))

    def test_desfazer_de_memoria_atualizada_ainda_tem_o_texto_anterior(self):
        turno = self.turno()
        memoria = self.perfil.criar(t.MemoriaPerfil(id="", usuario_id=self.dono.usuario, tipo="vinculo",
                                                    texto="Texto novo.", origem="chat"))
        acao = self.acoes.registrar(t.Acao(
            id=str(uuid4()), usuario_id=self.dono.usuario, diario_id=self.dono.diario, turno_id=turno.id,
            dominio="perfil", operacao="atualizar", alvo_id=memoria.id,
            payload={"texto_anterior": "Texto antigo.", "efeito": {"resumo": "x"}}))
        self.acoes.marcar(acao.id, "confirmado", memoria.revisao)
        self.concluir()
        self.assertEqual(self.http.post(f"/v1/acoes/act_{acao.id}/desfazer", headers=AUTH).status_code, 200)
        self.assertEqual(self.perfil.listar(self.dono.usuario, "ativo")[0].texto, "Texto antigo.")


class TestSubstituicaoApagaIgual(Base):
    """Decisão 5c: substituir o Chat apaga do mesmo jeito que concluir."""

    def substituir(self, esperada=None, confirma=True, http=None):
        return (http or self.http).post("/v1/chat/ativo", headers=AUTH, json={
            "conversa_esperada": f"cnv_{esperada}" if esperada else None, "confirmar_exclusao": confirma})

    def test_substituir_apaga_mensagens_e_conteudo_dos_recibos_da_conversa_antiga(self):
        turno = self.turno()
        r = self.substituir(self.conversa.id)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.mensagens(), 0)
        self.assertEqual(self.sql("SELECT recibo FROM turnos WHERE id = %s", turno.id)[0][0], {})
        self.assertEqual(self.sql("SELECT estado FROM conversas WHERE id = %s", self.conversa.id)[0][0], "encerrada")
        self.assertEqual(self.mensagens(), 0)

    def test_substituir_sem_confirmacao_continua_409_e_nada_e_apagado(self):
        self.turno()
        self.assertEqual(self.substituir(self.conversa.id, confirma=False).status_code, 409)
        self.assertEqual(self.mensagens(), 2)

    def test_substituir_durante_um_turno_apaga_e_o_turno_tardio_nao_grava_nada(self):
        """§3: o turno que termina depois da troca não escreve no histórico (por isso substituir não espera o turno)."""
        self.turno("k1")
        tardio = self.chat.reservar_turno(self.conversa.id, "k2", "h2")
        self.assertEqual(self.substituir(self.conversa.id).status_code, 200)
        self.assertEqual(self.mensagens(), 0)
        self.chat.concluir_turno(tardio.id, "respondido", RESPOSTA, (), mensagem_usuario=FALA)
        self.assertEqual(self.mensagens(), 0)
        self.assertNotIn("SENTINELA", str(self.sql("SELECT recibo FROM turnos WHERE id = %s", tardio.id)))


class TestBackupERestauracao(Base):
    def test_restaurar_backup_e_reaplicar_exclusoes_nao_traz_a_conversa_de_volta(self):
        self.turno()
        copia_mensagens = self.sql("SELECT id, conversa_id, turno_id, ordem, papel, texto FROM mensagens WHERE conversa_id = %s",
                                   self.conversa.id)
        copia_recibos = self.sql("SELECT id, recibo FROM turnos WHERE conversa_id = %s", self.conversa.id)
        self.concluir()
        # "restauração": o backup antigo devolve as mensagens e os recibos com conteúdo
        with conectar() as c:
            for linha in copia_mensagens:
                c.execute("INSERT INTO mensagens (id, conversa_id, turno_id, ordem, papel, texto) VALUES (%s,%s,%s,%s,%s,%s)", linha)
            for id_, recibo in copia_recibos:
                c.execute("UPDATE turnos SET recibo = %s::jsonb WHERE id = %s", (psycopg.types.json.Jsonb(recibo), id_))
            c.execute("UPDATE conversas SET estado = 'ativa', encerramento = NULL WHERE id = %s", (self.conversa.id,))
        self.assertEqual(self.mensagens(), 2)  # o backup trouxe tudo de volta
        reaplicadas = self.chat.reaplicar_exclusoes()
        self.assertGreaterEqual(reaplicadas, 1)
        self.assertEqual(self.mensagens(), 0)
        self.assertNotIn("SENTINELA", str(self.sql("SELECT recibo FROM turnos WHERE conversa_id = %s", self.conversa.id)))
        self.assertNotEqual(self.sql("SELECT estado FROM conversas WHERE id = %s", self.conversa.id)[0][0], "ativa")
        self.assertEqual(self.chat.reaplicar_exclusoes() >= 0, True)  # idempotente

    def test_indice_de_exclusoes_nao_guarda_conteudo(self):
        self.turno()
        self.concluir()
        colunas = {l[0] for l in self.sql("SELECT column_name FROM information_schema.columns WHERE table_name = 'exclusoes_conversa'")}
        self.assertEqual(colunas, {"conversa_id", "usuario_id", "motivo", "chave_idempotencia", "mensagens_apagadas", "registrada_em"})


class TestAuditoriaSemConteudo(Base):
    def test_evento_chat_concluido_tem_contagem_e_request_id_sem_texto(self):
        captura = io.StringIO()
        gestor = logging.StreamHandler(captura)
        gestor.setFormatter(__import__("equilibrium.bordas.logs", fromlist=["JSONFormatter"]).JSONFormatter())
        raiz = logging.getLogger()
        antes = raiz.level
        raiz.setLevel(logging.INFO)
        raiz.addHandler(gestor)
        self.addCleanup(raiz.removeHandler, gestor)
        self.addCleanup(raiz.setLevel, antes)
        self.turno()
        self.concluir()
        saida = captura.getvalue()
        evento = next(l for l in saida.splitlines() if '"chat.concluido"' in l)
        self.assertIn('"mensagens_apagadas": 2', evento)
        self.assertIn('"resultado": "ok"', evento)
        self.assertRegex(evento, r'"request_id": "[^"]+"')
        self.assertNotIn("SENTINELA", saida)


class TestCheckpoints(unittest.TestCase):
    def test_o_agente_roda_sem_checkpointer_entao_nao_ha_o_que_apagar(self):
        fonte = (Path(__file__).resolve().parents[1] / "src" / "equilibrium" / "agentes" / "anamnese_checkin" / "assistente.py").read_text(encoding="utf-8")
        chamada = fonte[fonte.index("create_agent("):]
        chamada = chamada[: chamada.index("\n    )\n") + 7]
        self.assertNotIn("checkpointer=", chamada)
        self.assertNotRegex(chamada, r"InMemorySaver|PostgresSaver")


if __name__ == "__main__":
    unittest.main()


class TestJanelaDoDesfazer(Base):
    """Decisão 5b: o payload da ação (texto anterior etc.) é apagado quando a janela de desfazer vence."""

    def _acao(self, vence):
        a = self.acoes.registrar(t.Acao(id=str(uuid4()), usuario_id=self.dono.usuario, diario_id=self.dono.diario,
                                        turno_id=None, dominio="perfil", operacao="atualizar", alvo_id="m",
                                        payload={"texto_anterior": "SENTINELA-ANTERIOR"}))
        self.acoes.marcar(a.id, "confirmado", 1)
        with conectar() as c:
            c.execute("UPDATE acoes_dominio SET vence_em = now() + %s::interval WHERE id = %s", (vence, a.id))
        return a

    def test_so_a_janela_vencida_perde_o_payload(self):
        vencida, valida = self._acao("-1 hour"), self._acao("+1 hour")
        self.assertEqual(self.acoes.limpar_payloads_vencidos(), 1)
        self.assertEqual(self.sql("SELECT payload FROM acoes_dominio WHERE id = %s", vencida.id)[0][0], {})
        self.assertIn("SENTINELA", str(self.sql("SELECT payload FROM acoes_dominio WHERE id = %s", valida.id)))
        self.assertEqual(self.acoes.limpar_payloads_vencidos(), 0)  # idempotente
