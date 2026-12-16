"""B6.8 (§12.5): smoke pós-deploy: saúde, turno fictício, Momento, relatório até `concluido` e rastreio por request_id nos logs."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch
from datetime import date

from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.operacao import smoke
from test_api_momentos import _momento

CTX = t.Contexto("u1", "d1", "req-1")


def montar(turno=None, momentos=None):
    chat, jobs, momentos = fakes.FakeChatRepo(), fakes.FakeJobRepo(), momentos or fakes.FakeMomentoRepo()
    app = criar_app(repo=chat, perfil_repo=fakes.FakePerfilRepo(), momento_repo=momentos, job_repo=jobs,
                    turno_service=turno or (lambda ctx, mensagem: t.ResultadoTurno(estado="respondido", resposta="ok")),
                    resolver=lambda _token: CTX)
    return TestClient(app, raise_server_exceptions=False, headers={"Authorization": "Bearer x"}), jobs, momentos


def concluir_pendentes(jobs):
    """Faz o papel do worker: conclui o que estiver pendente."""
    def _esperar():
        for relatorio in list(jobs.relatorios.values()):
            if relatorio.estado == "pendente":
                jobs.relatorios[relatorio.id] = replace(relatorio, estado="concluido")
    return _esperar


class TestSmoke(unittest.TestCase):
    def setUp(self):  # a suíte não pode depender de Postgres/RabbitMQ da máquina
        self.sondas = [patch("equilibrium.api.rotas_saude._postgres_ok", return_value=True),
                       patch("equilibrium.api.rotas_saude._rabbitmq_ok", return_value=True)]
        for p in self.sondas:
            p.start()
            self.addCleanup(p.stop)

    def test_fluxo_completo_passa_e_confere_o_rastreio_nos_logs(self):
        http, jobs, _ = montar()
        relato = smoke.executar(http, esperar=concluir_pendentes(jobs), intervalo=0)
        self.assertEqual([e.nome for e in relato.etapas if not e.ok], [], relato.texto())
        nomes = [e.nome for e in relato.etapas]
        for esperado in ("saude", "prontidao", "limites", "sessao", "turno", "turno_repetido", "relatorio", "rastreio_erro", "limpeza"):
            self.assertIn(esperado, nomes)
        self.assertTrue(relato.ok)

    def test_relatorio_que_nunca_conclui_falha_no_prazo(self):
        http, _, _ = montar()
        relato = smoke.executar(http, esperar=lambda: None, tempo_limite=0.05, intervalo=0)
        falhas = {e.nome: e for e in relato.etapas if not e.ok}
        self.assertIn("relatorio", falhas)
        self.assertIn("prazo", falhas["relatorio"].detalhe)
        self.assertFalse(relato.ok)

    def test_turno_com_efeito_de_momento_recupera_o_momento(self):
        momentos = fakes.FakeMomentoRepo()

        def com_momento(_ctx, _mensagem):
            return t.ResultadoTurno(estado="respondido", resposta="ok", efeitos=[momentos.criar(_momento(id="m1", diario_id="d1"))])

        http, jobs, _ = montar(com_momento, momentos)
        relato = smoke.executar(http, esperar=concluir_pendentes(jobs), intervalo=0)
        etapa = next(e for e in relato.etapas if e.nome == "momento")
        self.assertTrue(etapa.ok, etapa.detalhe)
        self.assertIn("recuperado", etapa.detalhe)

    def test_exigir_momento_falha_quando_o_turno_nao_cria_nenhum(self):
        http, jobs, _ = montar()
        relato = smoke.executar(http, esperar=concluir_pendentes(jobs), exigir_momento=True, intervalo=0)
        self.assertIn("momento", [e.nome for e in relato.etapas if not e.ok])

    def test_api_nao_pronta_reprova_sem_criar_nenhum_dado(self):
        http, _, _ = montar()
        with patch("equilibrium.api.rotas_saude._rabbitmq_ok", return_value=False):
            relato = smoke.executar(http, intervalo=0)
        self.assertEqual([e.nome for e in relato.etapas], ["saude", "prontidao"])
        self.assertFalse(relato.ok)
        self.assertEqual(http.get("/v1/chat/ativo").json().get("conversa"), None)  # nada foi criado


class TestContaDedicada(unittest.TestCase):
    def test_conta_com_conversa_ativa_e_recusada_e_a_conversa_fica_intacta(self):
        with patch("equilibrium.api.rotas_saude._postgres_ok", return_value=True), \
             patch("equilibrium.api.rotas_saude._rabbitmq_ok", return_value=True):
            http, jobs, _ = montar()
            antes = http.post("/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False}).json()["id"]
            relato = smoke.executar(http, esperar=concluir_pendentes(jobs), intervalo=0)
        falha = next(e for e in relato.etapas if not e.ok)
        self.assertEqual(falha.nome, "conversa")
        self.assertIn("conta dedicada", falha.detalhe)
        self.assertNotIn("turno", [e.nome for e in relato.etapas])
        self.assertNotIn("limpeza", [e.nome for e in relato.etapas])  # não conclui (nem apaga) conversa alheia
        self.assertEqual(http.get("/v1/chat/ativo").json()["conversa"]["id"], antes)


class TestLogsDepoisDoFluxo(unittest.TestCase):
    def test_logs_sao_lidos_depois_de_rodar_e_com_nova_tentativa(self):
        with patch("equilibrium.api.rotas_saude._postgres_ok", return_value=True), \
             patch("equilibrium.api.rotas_saude._rabbitmq_ok", return_value=True):
            http, jobs, _ = montar()
            chamadas, enviados = [], set()
            original = http.request

            def espiar(metodo, caminho, **kw):
                enviados.add(kw["headers"]["X-Request-Id"])
                return original(metodo, caminho, **kw)

            http.request = espiar

            def ler_logs():
                chamadas.append(1)
                if len(chamadas) < 2:  # o primeiro acesso ainda não tem as linhas (atraso do coletor)
                    return []
                return [json.dumps({"event": "request.completed", "request_id": rid}) for rid in enviados]

            relato = smoke.executar(http, esperar=concluir_pendentes(jobs), intervalo=0, logs=ler_logs, atraso_logs=0)
        self.assertGreaterEqual(len(chamadas), 2)
        self.assertTrue(next(e for e in relato.etapas if e.nome == "logs").ok, relato.texto())


class TestLogs(unittest.TestCase):
    def _linha(self, **campos):
        return json.dumps({"event": "request.completed", **campos})

    def test_request_id_ausente_do_log_e_reportado(self):
        ids_vistos = {"abc", "def"}
        etapa = smoke.conferir_logs([self._linha(request_id="abc")], ids_vistos, [])
        self.assertFalse(etapa.ok)
        self.assertIn("def", etapa.detalhe)

    def test_todos_os_ids_presentes_passa(self):
        etapa = smoke.conferir_logs([self._linha(request_id="abc"), self._linha(request_id="def")], {"abc", "def"}, [])
        self.assertTrue(etapa.ok, etapa.detalhe)

    def test_texto_da_conversa_no_log_e_falha_de_privacidade(self):
        linhas = [self._linha(request_id="abc"), "mensagem solta " + smoke.SENTINELA]
        etapa = smoke.conferir_logs(linhas, {"abc"}, [smoke.SENTINELA])
        self.assertFalse(etapa.ok)
        self.assertIn("privacidade", etapa.detalhe)
        self.assertNotIn(smoke.SENTINELA, etapa.detalhe)  # o relato não repete o conteúdo

    def test_relato_nao_imprime_token_nem_mensagem(self):
        http, jobs, _ = montar()
        http.headers["Authorization"] = "Bearer segredo-do-token"
        relato = smoke.executar(http, esperar=concluir_pendentes(jobs), intervalo=0)
        texto = relato.texto()
        self.assertNotIn("segredo-do-token", texto)
        self.assertNotIn(smoke.SENTINELA, texto)


if __name__ == "__main__":
    unittest.main()
