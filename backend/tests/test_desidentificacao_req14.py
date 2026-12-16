"""REQ-14 (Adendo C): o provedor não recebe identificadores, nada vaza para banco/logs e o corpus não regride."""

import io
import json
import logging
import re
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path
from uuid import uuid4

from equilibrium.agentes.anamnese_checkin.turno import ServicoTurno
from equilibrium.bordas import logs
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t
from equilibrium.privacidade import politica
from test_pendencias_e1_e5 import ModeloRoteirizado

RAIZ = Path(__file__).resolve().parents[2]
SEGREDOS = ["123.456.789-09", "clara.sentinela@exemplo.com", "(81) 98765-4321", "50050-100", "@bia_sentinela",
            "Clara Nogueira", "Rua das Palmeiras, 120", "Olinda"]
FALA = ("Ontem a Clara Nogueira (81) 98765-4321 clara.sentinela@exemplo.com, CPF 123.456.789-09, CEP 50050-100, "
        "mora na Rua das Palmeiras, 120, em Olinda, e segue @bia_sentinela. Eu me senti sobrecarregada.")


class TestProvedorNaoRecebeIdentificadores(unittest.TestCase):
    def servico(self):
        self.modelo = ModeloRoteirizado(roteiro=["Entendi, isso parece pesado."])
        self.perfil = fakes.FakePerfilRepo()
        self.perfil.criar(t.MemoriaPerfil(id="m1", usuario_id="u1", tipo="contexto",
                                          texto="Mora na Rua das Palmeiras, 120, em Olinda.", origem="chat"))
        return ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                            perfil=self.perfil, triagem=fakes.FakeTriagem(), classificacao=fakes.FakeClassificacao("sem_rotulo"),
                            referencias=fakes.FakeReferencias(), modelo=self.modelo, minimizar=True)

    def test_payload_capturado_nao_tem_nenhum_tipo_de_identificador(self):
        s = self.servico()
        r = s(t.Contexto("u1", "d1", "req", None, "trn_1", date(2026, 12, 16)), FALA)
        self.assertEqual(r.estado, "respondido", r)
        enviado = " ".join(str(m.content) for chamada in self.modelo.chamadas for m in chamada)
        for segredo in SEGREDOS:
            self.assertNotIn(segredo, enviado, segredo)
        self.assertIn("sobrecarregada", enviado)  # o conteúdo emocional segue

    def test_marcadores_iguais_na_chamada_e_diferentes_entre_chamadas(self):
        enviados = []
        for _ in range(2):
            s = self.servico()
            s(t.Contexto("u1", "d1", "req", None, f"trn_{uuid4().hex[:4]}", date(2026, 12, 16)),
              "A Marina ligou. Depois a Marina chegou. O Rafael riu.")
            enviados.append(" ".join(str(m.content) for c in self.modelo.chamadas for m in c))
        for texto in enviados:
            self.assertGreaterEqual(texto.count("[PESSOA_1]"), 2)  # mesma pessoa, mesmo marcador na chamada
            self.assertIn("[PESSOA_2]", texto)
            self.assertNotIn("Marina", texto)

    def test_filtro_forcado_a_falhar_nenhuma_chamada_sai(self):
        from unittest.mock import patch

        s = self.servico()
        with patch("equilibrium.privacidade.identificadores._remover", side_effect=RuntimeError("filtro")):
            r = s(t.Contexto("u1", "d1", "req", None, "trn_1", date(2026, 12, 16)), FALA)
        self.assertEqual(r.codigo, "turno_falhou")
        self.assertEqual(self.modelo.chamadas, [])


class TestNadaVazaParaLogs(unittest.TestCase):
    def test_sentinelas_nao_aparecem_nos_logs_do_turno_com_filtro_ligado(self):
        captura = io.StringIO()
        gestor = logging.StreamHandler(captura)
        gestor.setFormatter(logs.JSONFormatter())
        raiz = logging.getLogger()
        antes = raiz.level
        raiz.setLevel(logging.DEBUG)
        raiz.addHandler(gestor)
        try:
            modelo = ModeloRoteirizado(roteiro=["Entendi."])
            s = ServicoTurno(chat=fakes.FakeChatRepo(), acoes=fakes.FakeAcaoRepo(), momentos=fakes.FakeMomentoRepo(),
                             perfil=fakes.FakePerfilRepo(), triagem=fakes.FakeTriagem(),
                             classificacao=fakes.FakeClassificacao("sem_rotulo"), referencias=fakes.FakeReferencias(),
                             modelo=modelo, minimizar=True)
            s(t.Contexto("u1", "d1", "req", None, "trn_1", date(2026, 12, 16)), FALA)
        finally:
            raiz.removeHandler(gestor)
            raiz.setLevel(antes)
        saida = captura.getvalue()
        for segredo in SEGREDOS:
            self.assertNotIn(segredo, saida, segredo)
        self.assertNotRegex(saida, r"\[PESSOA_\d+\]\s*[:=-]>?\s*Clara")  # nenhuma tabela marcador→original


class TestSinteseEPlaces(unittest.TestCase):
    def test_sintese_so_recebe_agregados_e_places_so_coordenadas(self):
        from equilibrium.agentes.analise import sintese

        job = {"inicio": date(2026, 1, 1), "fim": date(2026, 1, 31)}
        prompt = sintese.montar_prompt({"total": 2, "categorias": {"outro": 2}, "conflitos": 0, "rotulos": {}}, job)
        self.assertNotRegex(prompt.split("Dados agregados:")[1], r"[A-Za-z]{4,}\s+[A-Za-z]{4,}\s+[A-Za-z]{4,}.*\.")
        places = fakes.FakePlaces()
        places.buscar(-8.05, -34.9)
        self.assertEqual(places.buscas, [(-8.05, -34.9)])  # nenhuma string: só coordenadas
        pol = politica.carregar()
        for destino in ("groq_sintese", "places", "logs"):
            self.assertFalse(pol.destino(destino).texto_livre)


class TestCorpusSinteticoNaoRegride(unittest.TestCase):
    def rodar(self, *args):
        return subprocess.run([sys.executable, "-I", "-X", "utf8", str(RAIZ / "qa" / "desidentificacao" / "medir.py"), *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=RAIZ)

    def test_recall_nao_cai_em_relacao_a_linha_de_base_e_estruturados_ficam_em_100(self):
        r = self.rodar()
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-500:])
        base = json.loads((RAIZ / "qa" / "desidentificacao" / "linha_de_base.json").read_text(encoding="utf-8"))
        self.assertEqual(base["recall_estruturados"], 1.0)
        self.assertEqual(base["negativos_preservados"], 1.0)

    def test_casos_dificeis_nao_pioram(self):
        r = self.rodar("--dificeis")
        self.assertEqual(r.returncode, 0, r.stdout[-1500:])

    def test_a_regressao_da_triagem_nao_libera_sem_o_jev(self):
        # O relatório determinístico não é o arquivo que libera a triagem: ele não existe sem rodar com o JEV real.
        self.assertFalse((RAIZ / "qa" / "desidentificacao" / "regressao_triagem.json").exists())
        self.assertTrue(re.search(r"\"recall_risco_caiu\": false", (RAIZ / "qa" / "desidentificacao" /
                                                                    "regressao_triagem_deterministico.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
