"""B3.8 (§8, decisão 4): aplicar, reverter e reaplicar as migrações num banco vazio; checksum protege o histórico."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import psycopg

RAIZ = Path(__file__).resolve().parents[2]
MIGRAR = RAIZ / "backend" / "scripts" / "migrar.py"
MIGRACOES = RAIZ / "backend" / "migrations"


def _url_do_banco(nome: str) -> str:
    base = urlsplit(os.environ["DATABASE_URL"])
    return urlunsplit(base._replace(path=f"/{nome}"))


class TestMigracoes(unittest.TestCase):
    def setUp(self):
        self.nome = f"eq_mig_{uuid4().hex[:10]}"
        self.admin = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
        self.admin.execute(f'CREATE DATABASE "{self.nome}"')
        self.url = _url_do_banco(self.nome)
        self.pasta = Path(tempfile.mkdtemp())
        for f in MIGRACOES.glob("*.sql"):
            shutil.copy(f, self.pasta / f.name)

    def tearDown(self):
        self.admin.execute(f'DROP DATABASE IF EXISTS "{self.nome}" WITH (FORCE)')
        self.admin.close()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def migrar(self, *args, esperado=0):
        ambiente = {**os.environ, "DATABASE_URL": self.url, "EQ_MIGRACOES_DIR": str(self.pasta), "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, str(MIGRAR), *args], env=ambiente, capture_output=True, text=True,
                           encoding="utf-8", cwd=RAIZ)
        self.assertEqual(r.returncode, esperado, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def tabelas(self):
        with psycopg.connect(self.url) as c:
            return {l[0] for l in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}

    def test_toda_migracao_tem_reversao(self):
        subidas = {f.name for f in MIGRACOES.glob("*.sql") if not f.name.endswith(".down.sql")}
        descidas = {f.name.replace(".down.sql", ".sql") for f in MIGRACOES.glob("*.down.sql")}
        self.assertEqual(sorted(subidas - descidas), [])

    def test_aplicar_reverter_tudo_e_reaplicar(self):
        self.migrar()
        cheio = self.tabelas()
        self.assertTrue({"usuarios", "turnos", "mensagens", "acoes_dominio", "manifestos_execucao"} <= cheio)
        self.migrar("--reverter-tudo")
        self.assertEqual(self.tabelas() - {"schema_migrations"}, set())
        self.migrar()
        self.assertEqual(self.tabelas(), cheio)

    def test_reverter_uma_a_uma_desfaz_so_a_ultima(self):
        self.migrar()
        novas = len([f for f in MIGRACOES.glob("*.sql") if not f.name.endswith(".down.sql") and f.name[:4] > "0007"])
        self.migrar("--reverter", str(novas))  # tudo depois da 0007 (hoje 0008, 0009, 0010)
        with psycopg.connect(self.url) as c:
            restricoes = {l[0] for l in c.execute("SELECT conname FROM pg_constraint")}
            colunas = {l[0] for l in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'turnos'")}
        self.assertNotIn("conversas_estado_ck", restricoes)
        self.assertIn("fuso_resolvido", colunas)  # 0007 continua aplicada
        self.migrar("--reverter", "1")  # 0007
        with psycopg.connect(self.url) as c:
            colunas = {l[0] for l in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'turnos'")}
        self.assertNotIn("fuso_resolvido", colunas)

    def test_migracao_aplicada_nao_pode_ser_editada(self):
        self.migrar()
        arquivo = self.pasta / "0001_chat.sql"
        arquivo.write_text(arquivo.read_text(encoding="utf-8") + "\n-- editada depois de aplicada\n", encoding="utf-8")
        saida = self.migrar(esperado=1)
        self.assertIn("checksum", saida)
        self.assertIn("0001_chat.sql", saida)

    def test_reaplicar_sem_mudancas_e_inofensivo(self):
        self.migrar()
        self.assertIn("[pulado] 0001_chat.sql", self.migrar())

    def test_base_antiga_sem_checksum_e_adotada(self):
        self.migrar()
        with psycopg.connect(self.url, autocommit=True) as c:
            c.execute("ALTER TABLE schema_migrations DROP COLUMN checksum")  # como era antes do B3.8
        self.migrar()
        with psycopg.connect(self.url) as c:
            nulos = c.execute("SELECT count(*) FROM schema_migrations WHERE checksum IS NULL").fetchone()[0]
        self.assertEqual(nulos, 0)


if __name__ == "__main__":
    unittest.main()
