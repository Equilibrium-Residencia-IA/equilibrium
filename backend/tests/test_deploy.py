"""B6.1 a B6.3: a infraestrutura de deploy cumpre a spec (§7, §12) sem precisar subir Docker."""

import re
import unittest
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
COMPOSE = yaml.safe_load((RAIZ / "deploy" / "docker-compose.dokploy.yml").read_text(encoding="utf-8"))
CI = yaml.safe_load((RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
DOCKERFILE = (RAIZ / "backend" / "Dockerfile").read_text(encoding="utf-8")


class TestCompose(unittest.TestCase):
    def test_tem_os_servicos_da_spec_e_o_backup_so_sob_demanda(self):
        self.assertEqual(set(COMPOSE["services"]), {"postgres", "rabbitmq", "chroma", "migracao", "api", "worker", "backup"})
        self.assertEqual(COMPOSE["services"]["backup"]["profiles"], ["operacao"])  # nunca sobe sozinho
        self.assertIn("registro:/registro:ro", COMPOSE["services"]["backup"]["volumes"])  # o registro de exclusões não é copiado

    def test_nenhum_servico_publica_porta_no_host(self):
        for nome, servico in COMPOSE["services"].items():
            self.assertNotIn("ports", servico, f"{nome} não pode publicar porta")
        self.assertEqual(COMPOSE["services"]["api"]["expose"], ["8000"])  # só a API é alcançável (pelo Dokploy)

    def test_so_a_api_entra_na_rede_do_dokploy(self):
        for nome, servico in COMPOSE["services"].items():
            self.assertEqual("dokploy-network" in servico.get("networks", []), nome == "api", nome)

    def test_imagens_com_versao_fixada(self):
        for nome in ("postgres", "rabbitmq", "chroma"):
            tag = COMPOSE["services"][nome]["image"].split(":")[-1]
            self.assertRegex(tag, r"^\d+(\.\d+)*$", f"{nome} precisa de versão fixa, não `latest`")

    def test_volumes_nomeados_para_os_dados(self):
        self.assertEqual(set(COMPOSE["volumes"]), {"pgdata", "rabbitmqdata", "chromadata", "modelos", "dados", "registro", "backups"})
        self.assertIn("pgdata:/var/lib/postgresql/data", COMPOSE["services"]["postgres"]["volumes"])
        self.assertIn("chromadata:/data", COMPOSE["services"]["chroma"]["volumes"])

    def test_migracao_roda_antes_da_api_e_do_worker(self):
        for nome in ("api", "worker"):
            self.assertEqual(COMPOSE["services"][nome]["depends_on"]["migracao"]["condition"], "service_completed_successfully")
        self.assertEqual(COMPOSE["services"]["migracao"]["command"], ["python", "backend/scripts/migrar.py"])
        self.assertEqual(COMPOSE["services"]["migracao"]["restart"], "no")

    def test_segredos_obrigatorios_e_nenhum_valor_no_arquivo(self):
        texto = (RAIZ / "deploy" / "docker-compose.dokploy.yml").read_text(encoding="utf-8")
        for var in ("POSTGRES_PASSWORD", "RABBITMQ_PASSWORD", "JWT_SECRET", "EXCLUSOES_SEGREDO"):
            self.assertIn("${" + var + ":?", texto, f"{var} deve ser obrigatória")
        self.assertNotRegex(texto, r"(gsk_|AIza|sk-)[A-Za-z0-9_\-]{10,}")  # nenhuma chave de provedor
        self.assertIn("HABILITAR_GROQ: ${HABILITAR_GROQ:-0}", texto)  # provedores externos desligados por padrão

    def test_api_e_worker_usam_o_mesmo_ambiente_de_producao_segura(self):
        ambiente = COMPOSE["x-backend"]["environment"]
        self.assertEqual(ambiente["CHROMA_HOST"], "chroma")  # Chroma por HTTP, decisão 3
        self.assertNotIn("EQ_PROVIDERS", ambiente)  # provedores falsos nunca no deploy
        self.assertTrue(ambiente["ENVIRONMENT"].startswith("${ENVIRONMENT:-homologacao"))


class TestDockerfile(unittest.TestCase):
    def test_instala_so_com_hashes_e_sem_segredos(self):
        self.assertIn("--require-hashes", DOCKERFILE)
        self.assertNotRegex(DOCKERFILE, r"(?im)^\s*COPY\s+.*\.env")
        self.assertNotRegex(DOCKERFILE, r"(?im)^\s*(ENV|ARG)\s+\S*(KEY|SECRET|PASSWORD|TOKEN)")

    def test_uvicorn_usa_o_formatador_seguro_e_sem_access_log(self):
        self.assertIn("--log-config", DOCKERFILE)
        self.assertIn("--no-access-log", DOCKERFILE)
        import json
        config = json.loads((RAIZ / "backend" / "src" / "equilibrium" / "api" / "uvicorn_logging.json").read_text(encoding="utf-8"))
        self.assertEqual(config["formatters"]["json"]["()"], "equilibrium.bordas.logs.JSONFormatter")

    def test_roda_sem_privilegios_e_com_comando_da_api(self):
        self.assertRegex(DOCKERFILE, r"(?m)^USER eq$")
        self.assertIn("equilibrium.api.app:criar_app_producao", DOCKERFILE)

    def test_dockerignore_exclui_segredos_testes_e_legado(self):
        ignorados = (RAIZ / ".dockerignore").read_text(encoding="utf-8").splitlines()
        for item in (".env", ".venv", "backend/tests", "backend/dados", "backend/scripts/prototipo.py"):
            self.assertIn(item, ignorados)

    def test_lock_linux_tem_hash_e_nao_traz_cuda(self):
        lock = (RAIZ / "backend" / "requirements.linux.lock").read_text(encoding="utf-8")
        self.assertIn("--hash=sha256:", lock)
        self.assertNotRegex(lock, r"(?m)^nvidia-")
        self.assertNotIn("C:/Users", lock)  # nenhum caminho local vazou para o arquivo


class TestCI(unittest.TestCase):
    def passos(self):
        return " ".join(p.get("run", "") for p in CI["jobs"]["backend"]["steps"])

    def test_cobre_a_linha_de_base_da_spec(self):
        passos = self.passos()
        for comando in ("compileall", "backend/scripts/testar.py", "validar_dataset.py", "executar_avaliacao_guardrails.py",
                        "verificar_artefatos.py", "evals.run", "exportar_openapi.py", "desidentificacao/medir.py"):
            self.assertIn(comando, passos)
        self.assertIn("--require-hashes", passos)

    def test_roda_em_pull_request_e_publica_artefatos_fora_de_04_evidencias(self):
        self.assertIn("pull_request", CI[True])  # `on:` vira True no YAML 1.1
        enviar = [p for p in CI["jobs"]["backend"]["steps"] if "upload-artifact" in p.get("uses", "")][0]
        self.assertEqual(enviar["with"]["path"], "artefatos/")
        self.assertEqual(enviar["if"], "always()")

    def test_sem_segredos_nem_provedores_reais(self):
        texto = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertNotIn("secrets.", texto)
        self.assertNotRegex(texto, r"HABILITAR_|GROQ_API_KEY|PLACES")
        self.assertEqual(CI["permissions"], {"contents": "read"})

    def test_job_da_imagem_barra_porta_publicada(self):
        passos = " ".join(p.get("run", "") for p in CI["jobs"]["imagem"]["steps"])
        self.assertIn("published:", passos)
        self.assertIn("docker build -f backend/Dockerfile", passos)


if __name__ == "__main__":
    unittest.main()
