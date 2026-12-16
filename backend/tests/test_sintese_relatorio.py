"""B5.6: a síntese só recebe contagens e só vira texto publicado se passar na validação."""

import unittest
from datetime import date

from equilibrium.agentes.analise import sintese as S
from equilibrium.bordas.broker.worker import processar_job
from equilibrium.dominio import fakes
from equilibrium.dominio import tipos as t

JOB = {"inicio": date(2026, 1, 1), "fim": date(2026, 1, 31), "sintese": True, "diario_id": "d1",
       "relatorio_id": "rel_1", "estado": "pendente"}
CONTAGENS = {"total": 3, "categorias": {"rotina_lazer": 2, "outro": 1}, "conflitos": 1, "rotulos": {"joy": 2}}


def momento(i, dia=5):
    return {"id": f"m{i}", "data_do_acontecimento": date(2026, 1, dia), "categoria": "outro", "envolve_conflito": i == 1,
            "emocoes": [{"rotulo": "joy"}], "estado_classificacao": "classificada"}


class Momentos:
    def __init__(self, itens):
        self.itens = itens

    def projecao_worker(self, *_a, **_k):
        return t.Pagina(itens=self.itens, proximo_cursor=None)


class Jobs:
    def __init__(self):
        self.job = dict(JOB)
        self.resultado = None
        self.falhas = []

    def obter_job(self, _id):
        return self.job

    def reivindicar(self, _id):
        return "tk"

    def concluir(self, _id, _tk, relatorio):
        self.resultado = relatorio

    def falhar(self, *a):
        self.falhas.append(a)


class TestPrompt(unittest.TestCase):
    def test_o_prompt_so_tem_agregados(self):
        prompt = S.montar_prompt(CONTAGENS, JOB)
        self.assertIn('"total_entradas": 3', prompt)
        self.assertIn("rotina_lazer", prompt)
        self.assertNotIn("resumo", prompt.lower().split("dados agregados")[1])

    def test_sem_dados_nao_chama_o_modelo(self):
        chamadas = []
        gerador = S.criar_gerador(lambda p: chamadas.append(p) or "x")
        with self.assertRaises(S.SinteseRejeitada):
            gerador({"total": 0}, JOB)
        self.assertEqual(chamadas, [])


class TestValidacao(unittest.TestCase):
    def rejeita(self, texto):
        with self.assertRaises(S.SinteseRejeitada):
            S.validar(texto, CONTAGENS, JOB)

    def test_aceita_texto_com_numeros_das_contagens(self):
        self.assertIn("3 Momentos", S.validar("- Foram 3 Momentos, 1 com conflito.", CONTAGENS, JOB))

    def test_rejeita_vazio_longo_diagnostico_numero_inventado_e_link(self):
        self.rejeita("   ")
        self.rejeita("x" * (S.MAX_OBSERVACOES + 1))
        self.rejeita("Isso indica um transtorno de ansiedade.")
        self.rejeita("Foram 17 Momentos.")
        self.rejeita("Veja https://exemplo.com para saber mais.")
        self.rejeita("Fale com a Clara em clara@exemplo.com.")

    def test_o_gerador_falso_passa_na_propria_validacao(self):
        gerador = S.criar_gerador(S.texto_falso)
        self.assertIn("3 Momentos", gerador(CONTAGENS, JOB))


class TestNoWorker(unittest.TestCase):
    def executar(self, gerador, itens=None):
        jobs = Jobs()
        processar_job(jobs, Momentos(itens if itens is not None else [momento(1), momento(2), momento(3)]), "j",
                      gerar_observacoes=gerador)
        return jobs

    def test_sintese_valida_vira_concluida(self):
        jobs = self.executar(S.criar_gerador(S.texto_falso))
        self.assertEqual(jobs.resultado.estado_sintese, "concluida")
        self.assertIn("3 Momentos", jobs.resultado.observacoes)

    def test_sintese_rejeitada_publica_so_as_contagens(self):
        jobs = self.executar(S.criar_gerador(lambda p: "A pessoa tem depressão e precisa de remédio."))
        self.assertEqual((jobs.resultado.estado_sintese, jobs.resultado.observacoes), ("indisponivel", None))
        self.assertEqual(jobs.resultado.contagens["total"], 3)  # as contagens continuam
        self.assertEqual(jobs.falhas, [])

    def test_modelo_que_falha_publica_so_as_contagens(self):
        def quebra(_p):
            raise RuntimeError("provedor fora")

        jobs = self.executar(S.criar_gerador(quebra))
        self.assertEqual(jobs.resultado.estado_sintese, "indisponivel")

    def test_sem_gerador_configurado_fica_indisponivel(self):
        self.assertEqual(self.executar(None).resultado.estado_sintese, "indisponivel")

    def test_sintese_nao_pedida_nao_chama_nada(self):
        jobs = Jobs()
        jobs.job["sintese"] = False
        chamadas = []
        processar_job(jobs, Momentos([momento(1)]), "j", gerar_observacoes=lambda c, j: chamadas.append(1) or "x")
        self.assertEqual((chamadas, jobs.resultado.estado_sintese), ([], None))


if __name__ == "__main__":
    unittest.main()
