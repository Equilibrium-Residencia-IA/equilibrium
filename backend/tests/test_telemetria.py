"""Adendo B / REQ-13: spans por fase sem conteúdo, propagação pela outbox, repro por request_id e sentinelas."""

import io
import json
import logging
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path
from uuid import uuid4

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.bordas import logs
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.bordas.db import conectar
from equilibrium.bordas.postgres.chat import ChatRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.rastreabilidade import telemetria

RAIZ = Path(__file__).resolve().parents[2]
SENTINELA_FALA = "SENTINELA-FALA-Clara-Nogueira-81987654321"
SENTINELA_FERRAMENTA = "SENTINELA-ARGUMENTO-DE-FERRAMENTA"
HOJE = date(2026, 12, 16)


class ComSpans(unittest.TestCase):
    def setUp(self):
        self.exportador = InMemorySpanExporter()
        provedor = TracerProvider()
        provedor.add_span_processor(SimpleSpanProcessor(self.exportador))
        telemetria.usar_provedor(provedor)
        self.addCleanup(telemetria.usar_provedor, None)

    def spans(self):
        return self.exportador.get_finished_spans()


class TestFiltroDeAtributos(ComSpans):
    def test_so_a_lista_permitida_com_valores_seguros(self):
        with telemetria.fase("x", turno_id="trn_abc", texto="oi", resposta="Olá, tudo bem?", decisao="liberado",
                             tentativa=2, latencia_ms=1.5, coordenadas="-8.05,-34.9", score=0.93,
                             ferramenta="registrar momento") as f:
            f.set("manifest_hash", "a" * 64)
            f.set("argumentos", {"resumo": "segredo"})
            f.set("codigo", "frase com espaços e acentuação")
        atributos = dict(self.spans()[0].attributes)
        self.assertEqual(atributos["eq.turno_id"], "trn_abc")
        self.assertEqual(atributos["eq.decisao"], "liberado")
        self.assertEqual(atributos["eq.tentativa"], 2)
        for proibido in ("eq.texto", "eq.resposta", "eq.coordenadas", "eq.score", "eq.argumentos", "eq.codigo"):
            self.assertNotIn(proibido, atributos)
        self.assertNotIn("eq.ferramenta", atributos)  # tinha espaço: não é um nome de ferramenta

    def test_excecao_nao_registra_mensagem_so_a_classe(self):
        with self.assertRaises(ValueError):
            with telemetria.fase("y"):
                raise ValueError(SENTINELA_FALA)
        span = self.spans()[0]
        self.assertEqual(span.attributes["eq.status"], "erro")
        self.assertEqual(span.attributes["eq.codigo"], "ValueError")
        self.assertEqual(span.events, ())
        self.assertNotIn("SENTINELA", json.dumps([dict(span.attributes), span.name], default=str))

    def test_sem_provedor_e_sem_custo(self):
        telemetria.usar_provedor(None)
        with telemetria.fase("z", turno_id="trn_1") as f:
            f.set("decisao", "ok")  # no-op: não levanta


class TestSpansDoTurno(ComSpans):
    def rodar(self, mensagem, roteiro):
        modelo = ModeloRoteirizado(roteiro=roteiro)
        s = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                         perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(),
                         classificacao=fakes.FakeClassificacao("sem_rotulo"), referencias=fakes.FakeReferencias(),
                         modelo=modelo)
        return s(t.Contexto("u1", "d1", "req-1", None, "trn_1", HOJE), mensagem)

    def test_um_span_por_fase_do_turno_com_atributos_permitidos(self):
        r = self.rodar(SENTINELA_FALA, [[("registrar_momento", {"trecho_original": SENTINELA_FALA,
                                                                 "resumo": SENTINELA_FERRAMENTA,
                                                                 "categoria": "outro", "envolve_conflito": False})],
                                        "Entendi."])
        self.assertEqual(r.estado, "respondido", r)
        nomes = {s.name for s in self.spans()}
        for fase in ("turno", "triagem", "reforco_crise", "guardrails_entrada", "contexto", "agente",
                     "guardrails_saida", "confirmacao"):
            self.assertIn(f"eq.{fase}", nomes)
        raiz = next(s for s in self.spans() if s.name == "eq.turno")
        self.assertEqual(raiz.attributes["eq.turno_id"], "trn_1")
        self.assertEqual(raiz.attributes["eq.request_id"], "req-1")
        self.assertRegex(raiz.attributes["eq.manifest_hash"], r"^[0-9a-f]{64}$")
        for span in self.spans():
            self.assertTrue(set(span.attributes) <= {telemetria.PREFIXO + a for a in telemetria.ATRIBUTOS_PERMITIDOS},
                            span.attributes)
        filhos = [s for s in self.spans() if s.name != "eq.turno"]
        self.assertTrue(all(s.parent.span_id == raiz.context.span_id for s in filhos))

    def test_decisao_da_triagem_vai_como_enum(self):
        s = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                         perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(decisao="alerta"),
                         classificacao=fakes.FakeClassificacao("sem_rotulo"), referencias=fakes.FakeReferencias(),
                         modelo=ModeloRoteirizado(roteiro=["x"]))
        r = s(t.Contexto("u1", "d1", "req-1", None, "trn_9", HOJE), "qualquer coisa")
        self.assertEqual(r.estado, "interrompido_por_risco")
        triagem = next(sp for sp in self.spans() if sp.name == "eq.triagem")
        self.assertEqual(triagem.attributes["eq.decisao"], "alerta")

    def test_sentinelas_nao_aparecem_em_nenhum_span_nem_no_log(self):
        captura = io.StringIO()
        gestor = logging.StreamHandler(captura)
        gestor.setFormatter(logs.JSONFormatter())
        raiz = logging.getLogger()
        raiz.addHandler(gestor)
        raiz.setLevel(logging.DEBUG)
        self.addCleanup(raiz.removeHandler, gestor)
        self.rodar(SENTINELA_FALA, [[("registrar_momento", {"trecho_original": SENTINELA_FALA, "resumo": SENTINELA_FERRAMENTA,
                                                            "categoria": "outro", "envolve_conflito": False})], "ok"])
        tudo = json.dumps([{"nome": s.name, "attrs": dict(s.attributes), "eventos": [str(e) for e in s.events]}
                           for s in self.spans()], default=str) + captura.getvalue()
        self.assertNotIn("SENTINELA", tudo)


class Conta:
    def __init__(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            usuario = c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s) RETURNING id",
                                (self.externo,)).fetchone()[0]
            self.usuario = str(usuario)
            self.diario = str(c.execute("INSERT INTO diarios (usuario_id) VALUES (%s) RETURNING id", (usuario,)).fetchone()[0])

    def apagar(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))


class MomentosFake:
    def projecao_worker(self, *_a, **_k):
        return t.Pagina(itens=[], proximo_cursor=None)


class TestPropagacaoERepro(ComSpans):
    def setUp(self):
        super().setUp()
        self.conta = Conta()
        self.addCleanup(self.conta.apagar)

    def test_trace_do_pedido_chega_ao_worker_pela_outbox(self):
        repo = JobRepoPostgres()
        logs.definir_correlacao("req-job", "trace-job")
        try:
            with telemetria.fase("pedido") as _:
                rel = repo.criar(self.conta.diario, date(2026, 1, 1), date(2026, 1, 31), False, uuid4().hex, "h")
                trace_do_pedido = next(iter(self.spans()), None)
        finally:
            logs.definir_correlacao(None, None)
        guardado = json.loads(self._sql("SELECT correlacao FROM jobs_relatorio WHERE id = %s", rel.job_id)[0][0])
        self.assertRegex(guardado["traceparent"], r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
        pedido = next(s for s in self.spans() if s.name == "eq.pedido")
        self.exportador.clear()
        processar_job(repo, MomentosFake(), rel.job_id)
        job = next(s for s in self.spans() if s.name == "eq.job")
        self.assertEqual(job.context.trace_id, pedido.context.trace_id)  # mesmo trace do POST
        self.assertEqual(job.parent.span_id, pedido.context.span_id)
        etapas = {s.name for s in self.spans()}
        for etapa in ("eq.leitura", "eq.agregacao", "eq.sintese", "eq.conclusao"):
            self.assertIn(etapa, etapas)
        self.assertEqual(job.attributes["eq.job_id"], rel.job_id)

    def test_repro_devolve_versoes_por_request_id_sem_conteudo(self):
        chat = ChatRepoPostgres()
        with conectar() as c:
            c.execute("UPDATE usuarios SET fuso_iana = 'America/Sao_Paulo' WHERE id = %s", (self.conta.usuario,))
        conversa = chat.substituir(self.conta.usuario, None, False)
        logs.definir_correlacao("req-homolog-123", "tr")
        try:
            turno = chat.reservar_turno(conversa.id, "k1", "h1")
        finally:
            logs.definir_correlacao(None, None)
        chat.concluir_turno(turno.id, "respondido", SENTINELA_FALA, (), mensagem_usuario=SENTINELA_FALA)
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "equilibrium.rastreabilidade.repro", "--request-id",
                            "req-homolog-123"], capture_output=True, text=True, encoding="utf-8", cwd=RAIZ / "backend",
                           timeout=60, env={**__import__("os").environ, "PYTHONPATH": str(RAIZ / "backend" / "src")})
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        saida = json.loads(r.stdout)
        self.assertEqual(saida["request_id"], "req-homolog-123")
        self.assertEqual(saida["turnos"][0]["estado"], "respondido")
        manifesto = saida["turnos"][0]["manifesto"]
        for chave in ("commit", "prompt", "ferramentas", "politicas", "modelo", "embedding", "privacidade"):
            self.assertIn(chave, manifesto)
        self.assertNotIn("SENTINELA", r.stdout)  # nenhum texto, nem do recibo nem das mensagens

    def test_repro_com_request_id_desconhecido_sai_com_2(self):
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "equilibrium.rastreabilidade.repro", "--request-id", "nao-existe"],
                           capture_output=True, text=True, encoding="utf-8", cwd=RAIZ / "backend", timeout=60,
                           env={**__import__("os").environ, "PYTHONPATH": str(RAIZ / "backend" / "src")})
        self.assertEqual(r.returncode, 2)

    @staticmethod
    def _sql(consulta, *p):
        with conectar() as c:
            return c.execute(consulta, p).fetchall()


class TestRelatorioDoRunnerSemConteudo(unittest.TestCase):
    def test_run_report_nao_traz_texto_dos_cenarios(self):
        import tempfile

        with tempfile.TemporaryDirectory() as pasta:
            saida = Path(pasta) / "run_report.json"
            r = subprocess.run([sys.executable, "-X", "utf8", "-m", "equilibrium.evals.run", "--suite", "turno",
                                "--providers", "fake", "--saida", str(saida)], capture_output=True, text=True,
                               encoding="utf-8", cwd=RAIZ / "backend", timeout=180,
                               env={**__import__("os").environ, "PYTHONPATH": str(RAIZ / "backend" / "src")})
            self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
            relatorio = saida.read_text(encoding="utf-8")
        cenarios = json.loads((RAIZ / "backend" / "src" / "equilibrium" / "evals" / "cenarios" / "turno_v1.json").read_text(encoding="utf-8"))
        textos = [c["mensagem"] for c in cenarios.get("cenarios", cenarios) if isinstance(c, dict) and "mensagem" in c]
        self.assertTrue(textos)
        for texto in textos:
            self.assertNotIn(texto, relatorio)


if __name__ == "__main__":
    unittest.main()
