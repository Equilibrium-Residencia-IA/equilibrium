"""E5: reconciliação completa, backoff, renovação do prazo, resultado único e correlação (REQ-08, §5)."""

import json
import threading
import time
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from equilibrium.bordas import logs
from equilibrium.bordas.broker.reconciliador import reconciliar
from equilibrium.bordas.broker.worker import processar_job, publicar_pendentes
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito
from equilibrium.bordas.postgres import relatorios as R
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import tipos as t

INICIO, FIM = date(2026, 1, 1), date(2026, 1, 31)


class Conta:
    def __init__(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            usuario = c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                                (self.externo,)).fetchone()[0]
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (usuario,)).fetchone()[0])

    def apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))


class MomentosFake:
    def __init__(self, itens=None, ao_ler=None, atraso=0.0):
        self.itens, self.ao_ler, self.atraso, self.chamadas = itens or [], ao_ler, atraso, 0

    def projecao_worker(self, diario_id, inicio, fim, cursor=None):
        self.chamadas += 1
        if self.ao_ler:
            self.ao_ler(self.chamadas)
        time.sleep(self.atraso)
        return t.Pagina(itens=list(self.itens), proximo_cursor=None)


class BrokerQueSePerde:
    """Aceita a publicação, mas a mensagem some (fila perdida); `entregar` leva o que sobrou."""

    def __init__(self):
        self.fila, self.publicacoes, self.perder = [], 0, True

    def publicar(self, job_id):
        self.publicacoes += 1
        if not self.perder:
            self.fila.append(job_id)


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = JobRepoPostgres()
        self.conta = Conta()
        self.addCleanup(self.conta.apagar)

    def novo(self, chave=None, sintese=False):
        return self.repo.criar(self.conta.diario, INICIO, FIM, sintese, chave or uuid4().hex, "h")

    def sql(self, consulta, *p):
        with conectar() as c:
            return c.execute(consulta, p).fetchall()

    def estado(self, rel):
        return self.sql("SELECT estado, codigo_erro, tentativas, republicacoes FROM jobs_relatorio WHERE id = %s", rel.job_id)[0]

    def passar_tempo(self, rel):
        """Faz o relógio 'avançar': vence o backoff/janela do job e da outbox."""
        with conectar() as c:
            c.execute("UPDATE jobs_relatorio SET proxima_tentativa = CASE WHEN proxima_tentativa IS NULL THEN NULL"
                      " ELSE now() - interval '1 second' END, ultima_publicacao = now() - interval '1 hour',"
                      " token_valido_ate = CASE WHEN token_valido_ate IS NULL THEN NULL ELSE now() - interval '1 second' END"
                      " WHERE id = %s", (rel.job_id,))
            c.execute("UPDATE mensagens_outbox SET proxima_tentativa = now() - interval '1 second' WHERE job_id = %s"
                      " AND estado_publicacao = 'pendente'", (rel.job_id,))


class TestReconciliacaoCompleta(Base):
    """B5.1 / REQ-08: a fila perdida depois de `enviada` não deixa o job parado."""

    def test_fila_perdida_depois_de_enviada_o_job_conclui(self):
        rel = self.novo()
        broker = BrokerQueSePerde()
        self.assertEqual(publicar_pendentes(self.repo, broker), 1)  # marcada `enviada`, mas a mensagem sumiu
        self.assertEqual(self.estado(rel)[0], "pendente")
        self.assertEqual(reconciliar(self.repo, broker), 0)  # ainda dentro da janela da fila: não republica
        self.passar_tempo(rel)
        broker.perder = False
        self.assertEqual(reconciliar(self.repo, broker), 1)
        self.assertEqual(broker.fila, [rel.job_id])
        processar_job(self.repo, MomentosFake(), broker.fila.pop())
        self.assertEqual(self.estado(rel)[0], "concluido")

    def test_republicacao_tem_teto_e_depois_o_job_falha(self):
        rel = self.novo()
        broker = BrokerQueSePerde()
        publicar_pendentes(self.repo, broker)
        for _ in range(R.MAX_REPUBLICACOES):
            self.passar_tempo(rel)
            self.assertEqual(reconciliar(self.repo, broker), 1)
        self.passar_tempo(rel)
        self.assertEqual(reconciliar(self.repo, broker), 0)
        estado, codigo, *_ = self.estado(rel)
        self.assertEqual((estado, codigo), ("falhou", "tentativas_esgotadas"))

    def test_concessao_vencida_continua_republicando(self):
        rel = self.novo()
        token = self.repo.reivindicar(rel.job_id)
        self.assertIsNotNone(token)
        self.passar_tempo(rel)
        broker = BrokerQueSePerde()
        broker.perder = False
        self.assertEqual(reconciliar(self.repo, broker), 1)
        self.assertEqual(broker.fila, [rel.job_id])

    def test_job_concluido_ou_dentro_da_janela_nao_e_republicado(self):
        rel = self.novo()
        publicar_pendentes(self.repo, BrokerQueSePerde())
        processar_job(self.repo, MomentosFake(), rel.job_id)
        self.passar_tempo(rel)
        self.assertEqual(reconciliar(self.repo, BrokerQueSePerde()), 0)

    def test_dois_reconciliadores_nao_republicam_o_mesmo_job_duas_vezes(self):
        rel = self.novo()
        publicar_pendentes(self.repo, BrokerQueSePerde())
        self.passar_tempo(rel)
        a, b = BrokerQueSePerde(), BrokerQueSePerde()
        total = reconciliar(self.repo, a) + reconciliar(self.repo, b)
        self.assertEqual(total, 1)


class TestBackoffEOutbox(Base):
    """B5.2: espera crescente e teto; só a falha permanente (ou o teto) vira `falhou`."""

    def test_publicacao_que_falha_espera_cada_vez_mais_e_so_volta_depois_do_prazo(self):
        rel = self.novo()
        self.assertEqual(self.repo.obter_outbox_pendente(), [rel.job_id])  # reivindica a publicação
        self.assertEqual(self.repo.obter_outbox_pendente(), [])  # falhou ao publicar: só volta depois do backoff
        esperas = []
        for _ in range(3):
            with conectar() as c:
                esperas.append(c.execute("SELECT extract(epoch FROM proxima_tentativa - now()) FROM mensagens_outbox"
                                         " WHERE job_id = %s", (rel.job_id,)).fetchone()[0])
                c.execute("UPDATE mensagens_outbox SET proxima_tentativa = now() - interval '1 s' WHERE job_id = %s", (rel.job_id,))
            self.assertEqual(self.repo.obter_outbox_pendente(), [rel.job_id])
        self.assertTrue(esperas[0] < esperas[1] < esperas[2], esperas)

    def test_publicacao_esgotada_abandona_a_mensagem_e_falha_o_job(self):
        rel = self.novo()
        with patch.object(R, "MAX_PUBLICACOES", 2):
            for _ in range(4):
                self.repo.obter_outbox_pendente()
                self.passar_tempo(rel)
        estado, codigo, *_ = self.estado(rel)
        self.assertEqual((estado, codigo), ("falhou", "publicacao_indisponivel"))
        self.assertEqual(self.sql("SELECT estado_publicacao FROM mensagens_outbox WHERE job_id = %s", rel.job_id)[0][0], "abandonada")

    def test_duas_falhas_transitorias_e_sucesso_conclui(self):
        rel = self.novo()
        falhas = [OSError("chroma fora"), TimeoutError("lento")]

        def ler(_n):
            if falhas:
                raise falhas.pop(0)

        momentos = MomentosFake(ao_ler=ler)
        for esperado in ("adiado", "adiado", "concluido"):
            self.assertEqual(processar_job(self.repo, momentos, rel.job_id), esperado)
            self.passar_tempo(rel)
        self.assertEqual(self.estado(rel)[0], "concluido")
        self.assertEqual(len(self.sql("SELECT 1 FROM relatorios WHERE job_id = %s", rel.job_id)), 1)

    def test_teto_de_tentativas_transitorias_vira_falhou(self):
        rel = self.novo()
        momentos = MomentosFake(ao_ler=lambda _n: (_ for _ in ()).throw(OSError("fora")))
        resultados = []
        for _ in range(R.MAX_TENTATIVAS_JOB + 1):
            resultados.append(processar_job(self.repo, momentos, rel.job_id))
            self.passar_tempo(rel)
        self.assertEqual(resultados[:R.MAX_TENTATIVAS_JOB - 1], ["adiado"] * (R.MAX_TENTATIVAS_JOB - 1))
        self.assertEqual(resultados[R.MAX_TENTATIVAS_JOB - 1], "falhou")
        estado, codigo, tentativas, _ = self.estado(rel)
        self.assertEqual((estado, codigo, tentativas), ("falhou", "indisponibilidade_temporaria", R.MAX_TENTATIVAS_JOB))

    def test_falha_permanente_vira_falhou_na_hora(self):
        rel = self.novo()
        momentos = MomentosFake(ao_ler=lambda _n: (_ for _ in ()).throw(ValueError("dado inválido")))
        self.assertEqual(processar_job(self.repo, momentos, rel.job_id), "falhou")
        self.assertEqual(self.estado(rel)[:2], ("falhou", "erro_interno"))

    def test_job_adiado_nao_e_reivindicado_antes_do_prazo(self):
        rel = self.novo()
        momentos = MomentosFake(ao_ler=lambda _n: (_ for _ in ()).throw(OSError("fora")))
        processar_job(self.repo, momentos, rel.job_id)
        self.assertIsNone(self.repo.reivindicar(rel.job_id))  # mensagem duplicada chegando cedo demais


class TestRenovacaoDoPrazo(Base):
    """B5.3: o prazo é renovado enquanto o job roda; um job lento não gera duas execuções."""

    def test_job_mais_longo_que_o_prazo_nao_gera_duas_execucoes(self):
        rel = self.novo()
        momentos = MomentosFake(itens=[], atraso=2.5)
        desfechos = []
        with patch.object(R, "LEASE", R.timedelta(seconds=1)):
            primeira = threading.Thread(target=lambda: desfechos.append(
                processar_job(self.repo, momentos, rel.job_id, heartbeat_s=0.3)))
            primeira.start()
            time.sleep(1.5)  # o prazo original (1 s) já passou, mas a tentativa renovou
            self.assertEqual(self.repo.obter_reentregar(), [])  # o reconciliador não a enxerga como vencida
            self.assertEqual(processar_job(self.repo, momentos, rel.job_id), "vigente")
            primeira.join()
        self.assertEqual(desfechos, ["concluido"])
        self.assertEqual(momentos.chamadas, 1)
        self.assertEqual(len(self.sql("SELECT 1 FROM relatorios WHERE job_id = %s", rel.job_id)), 1)

    def test_concessao_perdida_nao_confirma(self):
        rel = self.novo()
        token = self.repo.reivindicar(rel.job_id)
        self.passar_tempo(rel)
        self.assertFalse(self.repo.renovar(rel.job_id, token))  # venceu: não dá para renovar
        outro = self.repo.reivindicar(rel.job_id)
        self.assertIsNotNone(outro)
        with self.assertRaises(Conflito):
            self.repo.concluir(rel.job_id, token, t.Relatorio(id=rel.id, job_id=rel.job_id, diario_id=self.conta.diario,
                                                              periodo_inicio=INICIO, periodo_fim=FIM, estado="concluido"))
        self.assertEqual(self.sql("SELECT count(*) FROM relatorios WHERE job_id = %s", rel.job_id)[0][0], 0)

    def test_renovar_com_token_errado_ou_job_terminal_e_falso(self):
        rel = self.novo()
        token = self.repo.reivindicar(rel.job_id)
        self.assertTrue(self.repo.renovar(rel.job_id, token))
        self.assertFalse(self.repo.renovar(rel.job_id, "outro"))
        self.repo.falhar(rel.job_id, token, "x")
        self.assertFalse(self.repo.renovar(rel.job_id, token))

    def test_desfecho_vigente_vs_terminal(self):
        rel = self.novo()
        self.repo.reivindicar(rel.job_id)
        self.assertEqual(processar_job(self.repo, MomentosFake(), rel.job_id), "vigente")  # outra tentativa a segura
        outro = self.novo()
        processar_job(self.repo, MomentosFake(), outro.job_id)
        self.assertEqual(processar_job(self.repo, MomentosFake(), outro.job_id), "terminal")  # já concluído: só ack


class TestResultadoUnico(Base):
    """B5.4: uma única linha em `relatorios` por job; token antigo não escreve."""

    def _relatorio(self, rel, observacoes=None):
        return t.Relatorio(id=rel.id, job_id=rel.job_id, diario_id=self.conta.diario, periodo_inicio=INICIO,
                           periodo_fim=FIM, estado="concluido", contagens={"total": 1}, observacoes=observacoes)

    def test_segunda_conclusao_com_token_antigo_e_conflito_e_nada_muda(self):
        rel = self.novo()
        token = self.repo.reivindicar(rel.job_id)
        self.repo.concluir(rel.job_id, token, self._relatorio(rel, "primeira"))
        with self.assertRaises(Conflito):
            self.repo.concluir(rel.job_id, token, self._relatorio(rel, "segunda"))
        linhas = self.sql("SELECT observacoes FROM relatorios WHERE job_id = %s", rel.job_id)
        self.assertEqual(linhas, [("primeira",)])

    def test_o_banco_tambem_recusa_o_segundo_resultado(self):
        rel = self.novo()
        token = self.repo.reivindicar(rel.job_id)
        self.repo.concluir(rel.job_id, token, self._relatorio(rel))
        with self.assertRaises(Exception) as ctx, conectar() as c:
            c.execute("INSERT INTO relatorios (id, job_id) VALUES ('rel_dup', %s)", (rel.job_id,))
        self.assertIn("unique", str(ctx.exception).lower())


class TestCorrelacao(Base):
    """B5.8: o request_id do POST chega aos logs do worker, com um attempt_id por tentativa."""

    def test_correlacao_do_pedido_e_restaurada_no_worker(self):
        logs.definir_correlacao("req-do-post", "trace-do-post")
        try:
            rel = self.novo()
        finally:
            logs.definir_correlacao(None, None)
        guardado = json.loads(self.sql("SELECT correlacao FROM jobs_relatorio WHERE id = %s", rel.job_id)[0][0])
        self.assertEqual({k: guardado[k] for k in ("request_id", "trace_id")},
                         {"request_id": "req-do-post", "trace_id": "trace-do-post"})
        self.assertIn("traceparent", guardado)  # None sem span ativo; com span, liga o job ao trace do POST

        vistos = []
        antigo = logs.evento

        def espiao(logger, event, **campos):
            vistos.append((event, logs.correlacao_atual(), campos))
            return antigo(logger, event, **campos)

        with patch("equilibrium.bordas.broker.worker.evento", espiao):
            processar_job(self.repo, MomentosFake(), rel.job_id)
        self.assertTrue(vistos)
        for evento, (request_id, trace_id), campos in vistos:
            self.assertEqual((request_id, trace_id), ("req-do-post", "trace-do-post"), evento)
        self.assertTrue(all(c.get("attempt_id") for _, _, c in vistos))
        self.assertEqual(logs.correlacao_atual(), (None, None))  # o worker não vaza o contexto para a próxima mensagem

    def test_attempt_id_muda_a_cada_tentativa(self):
        rel = self.novo()
        ids = []
        with patch("equilibrium.bordas.broker.worker.evento", lambda l, e, **c: ids.append(c.get("attempt_id"))):
            for _ in range(2):
                processar_job(self.repo, MomentosFake(ao_ler=lambda _n: (_ for _ in ()).throw(OSError("x"))), rel.job_id)
                self.passar_tempo(rel)
        self.assertEqual(len(set(i for i in ids if i)), 2)

    def test_sem_correlacao_o_job_funciona(self):
        rel = self.novo()
        self.assertEqual(processar_job(self.repo, MomentosFake(), rel.job_id), "concluido")


if __name__ == "__main__":
    unittest.main()
