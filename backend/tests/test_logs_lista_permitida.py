"""B6.6 (#36, #54): logs JSON só com campos da lista permitida, sem texto livre, sem traceback, sem conteúdo."""

import ast
import io
import json
import logging
import unittest
from datetime import date
from pathlib import Path

from equilibrium.agentes.anamnese_checkin.modelo_falso import ModeloRoteirizado
from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.bordas import logs
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

RAIZ = Path(__file__).resolve().parents[1]
SRC = RAIZ / "src" / "equilibrium"
SENTINELA = "SENTINELA-LOG-Clara-Nogueira-81987654321"
# Módulos do fluxo legado do A2 (CLI de referência, intacto de propósito). O handler da raiz neutraliza o texto deles.
LEGADO = {SRC / "agentes" / "analise" / "worker.py", SRC / "orquestrador" / "automacao.py"}
NIVEIS = {"debug", "info", "warning", "error", "exception", "critical", "fatal", "log"}


def _chamadas(arquivos):
    for arquivo in arquivos:
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call):
                yield arquivo, no


def _arquivos_do_produto():
    return [p for p in list(SRC.rglob("*.py")) + list((RAIZ / "scripts").glob("*.py"))
            if p != SRC / "bordas" / "logs.py" and p not in LEGADO and p.name not in {"prototipo.py", "chat_a1.py", "relatorio_a2.py"}]


class TestVarreduraDoCodigo(unittest.TestCase):
    def test_nenhuma_chamada_direta_de_logging_com_texto_livre(self):
        achados = []
        for arquivo, no in _chamadas(_arquivos_do_produto()):
            f = no.func
            if isinstance(f, ast.Attribute) and f.attr in NIVEIS and isinstance(f.value, ast.Name) \
                    and f.value.id.lower().lstrip("_") in {"log", "logger", "logging"}:
                achados.append(f"{arquivo.relative_to(RAIZ)}:{no.lineno}")
        self.assertEqual(achados, [], "use evento(logger, 'nome', campo=valor) em vez de logging com texto livre")

    def test_todo_campo_de_evento_esta_na_lista_permitida(self):
        fora = []
        for arquivo, no in _chamadas(_arquivos_do_produto()):
            if getattr(no.func, "id", getattr(no.func, "attr", None)) == "evento" and len(no.args) >= 2:
                for k in no.keywords:
                    if k.arg and k.arg != "nivel" and k.arg not in logs.CAMPOS_PERMITIDOS:
                        fora.append(f"{arquivo.relative_to(RAIZ)}:{no.lineno} {k.arg}")
        self.assertEqual(fora, [])

    def test_nome_do_evento_e_literal_sem_interpolacao(self):
        ruins = []
        for arquivo, no in _chamadas(_arquivos_do_produto()):
            if getattr(no.func, "id", getattr(no.func, "attr", None)) == "evento" and len(no.args) >= 2:
                nome = no.args[1]
                if not (isinstance(nome, ast.Constant) and isinstance(nome.value, str) and " " not in nome.value):
                    ruins.append(f"{arquivo.relative_to(RAIZ)}:{no.lineno}")
        self.assertEqual(ruins, [])

    def test_lista_nao_contem_chave_de_conteudo(self):
        for proibido in ("texto", "mensagem", "resposta", "prompt", "token", "coordenadas", "latitude", "longitude",
                         "body", "args", "resumo", "trecho_original", "email", "telefone", "nome"):
            self.assertNotIn(proibido, logs.CAMPOS_PERMITIDOS)


class TestFormatador(unittest.TestCase):
    def linha(self, registro: logging.LogRecord) -> dict:
        return json.loads(logs.JSONFormatter().format(registro))

    def novo(self, msg="x", extra=None, exc=None):
        r = logging.LogRecord("equilibrium.teste", logging.INFO, __file__, 1, msg, (), exc)
        for k, v in (extra or {}).items():
            setattr(r, k, v)
        return r

    def test_campo_fora_da_lista_e_descartado_e_so_o_nome_aparece(self):
        saida = self.linha(self.novo(extra={"event": "x.y", "turno_id": "trn_1", "resposta": SENTINELA, "valor_x": 3}))
        self.assertEqual(saida["turno_id"], "trn_1")
        self.assertNotIn("resposta", saida)
        self.assertNotIn(SENTINELA, json.dumps(saida))
        self.assertEqual(sorted(saida["campos_descartados"].split(",")), ["resposta", "valor_x"])

    def test_mensagem_livre_nunca_sai(self):
        saida = self.linha(self.novo(msg=f"falhou para {SENTINELA}"))
        self.assertEqual(saida["event"], "log.nao_estruturado")
        self.assertEqual(saida["logger"], "equilibrium.teste")
        self.assertNotIn(SENTINELA, json.dumps(saida))

    def test_traceback_e_mensagem_da_excecao_nunca_saem(self):
        try:
            raise ValueError(SENTINELA)
        except ValueError:
            import sys
            registro = self.novo(msg="falha", exc=sys.exc_info())
        texto = logs.JSONFormatter().format(registro)
        self.assertNotIn(SENTINELA, texto)
        self.assertNotIn("Traceback", texto)
        self.assertNotIn("exc_info", texto)

    def test_valor_comprido_e_truncado_e_composto_descartado(self):
        saida = self.linha(self.novo(extra={"event": "x.y", "erro": "E" * 500, "estado": {"a": 1}}))
        self.assertLessEqual(len(saida["erro"]), 200)
        self.assertNotIn("estado", saida)

    def test_correlacao_continua_nos_campos_fixos(self):
        logs.definir_correlacao("req-9", "trace-9")
        try:
            saida = self.linha(self.novo(extra={"event": "x.y"}))
        finally:
            logs.definir_correlacao(None, None)
        self.assertEqual((saida["request_id"], saida["trace_id"]), ("req-9", "trace-9"))


class TestRaiz(unittest.TestCase):
    def test_log_de_biblioteca_externa_sai_sem_mensagem(self):
        captura = io.StringIO()
        raiz = logging.getLogger()
        antigos, nivel = list(raiz.handlers), raiz.level
        try:
            logs.instalar_na_raiz(fluxo=captura)
            logging.getLogger("httpx").warning("GET https://places?location=-8.05,-34.88 %s", SENTINELA)
            logging.getLogger("qualquer.lib").error("boom %s", SENTINELA)
        finally:
            for h in list(raiz.handlers):
                if getattr(h, "_equilibrium_json", False):
                    raiz.removeHandler(h)
            for h in antigos:
                if h not in raiz.handlers:
                    raiz.addHandler(h)
            raiz.setLevel(nivel)
        saida = captura.getvalue()
        self.assertIn("log.nao_estruturado", saida)
        self.assertNotIn(SENTINELA, saida)
        self.assertNotIn("-8.05", saida)

    def test_instalar_na_raiz_e_idempotente(self):
        raiz = logging.getLogger()
        for h in list(raiz.handlers):  # outro teste pode ter instalado antes
            if getattr(h, "_equilibrium_json", False):
                raiz.removeHandler(h)
        antes = len(raiz.handlers)
        try:
            logs.instalar_na_raiz(fluxo=io.StringIO())
            logs.instalar_na_raiz(fluxo=io.StringIO())
            self.assertEqual(len(raiz.handlers), antes + 1)
        finally:
            for h in list(raiz.handlers):
                if getattr(h, "_equilibrium_json", False):
                    raiz.removeHandler(h)


class TestTurnoSemConteudoNoLog(unittest.TestCase):
    def test_excecao_com_conteudo_no_turno_nao_vaza_para_o_log(self):
        captura = io.StringIO()
        raiz = logging.getLogger()
        antigos = list(raiz.handlers)
        logs.instalar_na_raiz(fluxo=captura)
        try:
            class ModeloQueQuebra:
                def invoke(self, *_a, **_k):
                    raise RuntimeError(f"erro com {SENTINELA}")

            servico = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                                   perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(),
                                   classificacao=fakes.FakeClassificacao("sem_rotulo"), referencias=fakes.FakeReferencias(),
                                   modelo=ModeloQueQuebra())
            resultado = servico(t.Contexto("u1", "d1", "req-1", None, "trn_1", date(2026, 12, 16)), f"minha fala {SENTINELA}")
            self.assertEqual(resultado.codigo, "turno_falhou")
        finally:
            for h in list(raiz.handlers):
                if getattr(h, "_equilibrium_json", False):
                    raiz.removeHandler(h)
            for h in antigos:
                if h not in raiz.handlers:
                    raiz.addHandler(h)
        saida = captura.getvalue()
        self.assertIn("turno.concluido", saida)  # o evento estruturado do turno existe
        self.assertNotIn("SENTINELA", saida)
        for linha in filter(None, saida.splitlines()):
            self.assertTrue(set(json.loads(linha)) <= logs.CAMPOS_PERMITIDOS | logs.CAMPOS_FIXOS | {"campos_descartados"})


if __name__ == "__main__":
    unittest.main()
