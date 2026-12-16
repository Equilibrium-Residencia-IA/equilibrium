"""B1.4 / REQ-13 (parte): versões de prompt, esquemas de ferramenta e políticas; manifesto de execução."""

import json
import os
import unittest
from unittest import mock

from equilibrium.rastreabilidade import manifesto, versoes


class TestVersoes(unittest.TestCase):
    def test_devolve_as_tres_versoes_com_identificador_e_hash(self):
        v = versoes.versoes()
        self.assertEqual(v["prompt"]["id"], "assistente-diario-v1")
        for chave in ("prompt", "ferramentas", "politicas"):
            self.assertRegex(v[chave]["hash"], r"^[0-9a-f]{64}$")
        self.assertEqual(set(v["ferramentas"]["nomes"]), {
            "registrar_momento", "buscar_momentos", "consultar_referencias",
            "propor_memoria_perfil", "sinalizar_risco"})
        self.assertIn("guardrails_por_agente", v["politicas"]["arquivos"])

    def test_e_deterministica(self):
        self.assertEqual(versoes.versoes(), versoes.versoes())

    def test_mudar_o_texto_do_prompt_muda_o_hash_do_prompt(self):
        antes = versoes.versoes()["prompt"]["hash"]
        from equilibrium.agentes.anamnese_checkin import prompt
        with mock.patch.object(prompt, "PROMPT_BASE", prompt.PROMPT_BASE + " "):
            self.assertNotEqual(versoes.versoes()["prompt"]["hash"], antes)


class TestManifesto(unittest.TestCase):
    def test_hash_estavel_e_muda_quando_o_prompt_muda(self):
        a = manifesto.construir()
        self.assertEqual(a["manifest_hash"], manifesto.construir()["manifest_hash"])
        from equilibrium.agentes.anamnese_checkin import prompt
        with mock.patch.object(prompt, "PROMPT_BASE", prompt.PROMPT_BASE + " "):
            self.assertNotEqual(manifesto.construir()["manifest_hash"], a["manifest_hash"])

    def test_muda_com_flag_limite_e_modelo(self):
        base = manifesto.construir()["manifest_hash"]
        with mock.patch.dict(os.environ, {"MINIMIZAR_GROQ": "1"}):
            self.assertNotEqual(manifesto.construir()["manifest_hash"], base)
        with mock.patch.dict(os.environ, {"GROQ_MODELO": "outro/modelo"}):
            self.assertNotEqual(manifesto.construir()["manifest_hash"], base)

    def test_traz_todas_as_secoes_exigidas_pela_2b(self):
        m = manifesto.construir()["conteudo"]
        for secao in ("commit", "pacote", "lock_sha256", "prompt", "ferramentas", "politicas", "modelo",
                      "embedding", "limites", "flags", "classificador"):
            self.assertIn(secao, m)
        self.assertEqual(m["limites"], {"mensagens_recentes": 12, "memorias_perfil": 8,
                                        "chamadas_modelo": 6, "chamadas_ferramenta": 8})
        self.assertEqual(m["embedding"]["metrica"], "cosine")

    def test_nao_carrega_segredos_nem_conteudo(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "SEGREDO-SENTINELA", "JWT_SECRET": "SEGREDO-SENTINELA",
                                          "DATABASE_URL": "postgresql://u:SEGREDO-SENTINELA@h/db"}):
            texto = json.dumps(manifesto.construir(), ensure_ascii=False)
        self.assertNotIn("SEGREDO-SENTINELA", texto)

    def test_flags_so_registra_nomes_permitidos(self):
        with mock.patch.dict(os.environ, {"HABILITAR_GROQ": "true", "QUALQUER_OUTRA": "x"}):
            flags = manifesto.construir()["conteudo"]["flags"]
        self.assertEqual(flags["HABILITAR_GROQ"], "true")
        self.assertNotIn("QUALQUER_OUTRA", flags)


if __name__ == "__main__":
    unittest.main()
