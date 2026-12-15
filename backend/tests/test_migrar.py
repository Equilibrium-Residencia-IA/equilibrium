"""Testes unitários para `backend/scripts/migrar.py`."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "migrar.py"
_SPEC = importlib.util.spec_from_file_location("migrar_script", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
migrar_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migrar_mod)


class _ErroSqlFalso(Exception):
    pass


class _ResultadoFalso:
    def __init__(self, rows: list[tuple]) -> None:
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _CursorFalso:
    def __init__(
        self,
        *,
        instalada: bool = False,
        disponivel: bool = False,
        erro_create_extension: Exception | None = None,
    ) -> None:
        self.instalada = instalada
        self.disponivel = disponivel
        self.erro_create_extension = erro_create_extension
        self.comandos: list[tuple[str, tuple | None]] = []
        self.aplicadas: set[str] = set()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql: str, params: tuple | None = None):
        self.comandos.append((sql, params))
        if sql.startswith("SELECT arquivo FROM schema_migrations"):
            return _ResultadoFalso([(a,) for a in sorted(self.aplicadas)])
        if "FROM pg_extension" in sql:
            return _ResultadoFalso([(1,)] if self.instalada else [])
        if "FROM pg_available_extensions" in sql:
            return _ResultadoFalso([(1,)] if self.disponivel else [])
        if sql.strip() == "CREATE EXTENSION IF NOT EXISTS vector":
            if self.erro_create_extension is not None:
                raise self.erro_create_extension
            self.instalada = True
        if sql.startswith("INSERT INTO schema_migrations") and params:
            self.aplicadas.add(params[0])
        return _ResultadoFalso([])


class _ConexaoFalsa:
    def __init__(self, cursor: _CursorFalso) -> None:
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return self._cursor


def _criar_migracoes(pasta: Path) -> Path:
    (pasta / "0001_init.sql").write_text("CREATE TABLE t1 (id int);", encoding="utf-8")
    (pasta / "0008_referencias_pgvector.sql").write_text(
        "CREATE EXTENSION IF NOT EXISTS vector;\nCREATE TABLE ref_vec (id int);",
        encoding="utf-8",
    )
    (pasta / "0009_momentos_pgvector.sql").write_text(
        "CREATE TABLE mom_vec (id int);",
        encoding="utf-8",
    )
    return pasta


class TestMigrar(unittest.TestCase):
    def _rodar(self, cur: _CursorFalso, *, exigir_pgvector: bool = False, env: dict | None = None):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _criar_migracoes(Path(tmp))
            with (
                patch.object(migrar_mod, "MIGRACOES", pasta),
                patch.object(migrar_mod, "conectar", return_value=_ConexaoFalsa(cur)),
                patch.dict(os.environ, env or {}, clear=True),
            ):
                migrar_mod.migrar(exigir_pgvector=exigir_pgvector)

    def test_chroma_pgvector_indisponivel_adia_0008_e_0009(self):
        cur = _CursorFalso(instalada=False, disponivel=False)
        self._rodar(cur)

        self.assertEqual(cur.aplicadas, {"0001_init.sql"})
        sqls = [sql for sql, _ in cur.comandos]
        self.assertNotIn("CREATE TABLE ref_vec (id int)", sqls)
        self.assertNotIn("CREATE TABLE mom_vec (id int)", sqls)

    def test_chroma_pgvector_disponivel_com_permissao_aplica_tudo(self):
        cur = _CursorFalso(instalada=False, disponivel=True)
        self._rodar(cur)

        self.assertEqual(
            cur.aplicadas,
            {"0001_init.sql", "0008_referencias_pgvector.sql", "0009_momentos_pgvector.sql"},
        )

    def test_chroma_pgvector_disponivel_sem_privilegio_adia_sem_falhar(self):
        cur = _CursorFalso(
            instalada=False,
            disponivel=True,
            erro_create_extension=psycopg.errors.InsufficientPrivilege("permission denied"),
        )
        self._rodar(cur)

        self.assertEqual(cur.aplicadas, {"0001_init.sql"})
        sqls = [sql for sql, _ in cur.comandos]
        self.assertIn("ROLLBACK TO SAVEPOINT sp_pgvector", sqls)
        self.assertNotIn("CREATE TABLE ref_vec (id int)", sqls)

    def test_chroma_nao_mascara_erro_sql_inesperado(self):
        cur = _CursorFalso(
            instalada=False,
            disponivel=True,
            erro_create_extension=_ErroSqlFalso("internal error"),
        )
        with self.assertRaisesRegex(_ErroSqlFalso, "internal error"):
            self._rodar(cur)

    def test_exige_pgvector_falha_quando_indisponivel(self):
        casos = [
            (True, {}),
            (False, {"MOMENTOS_BACKEND": "postgres"}),
            (False, {"REFERENCIAS_BACKEND": "pgvector"}),
        ]
        for flag, env in casos:
            with self.subTest(flag=flag, env=env):
                cur = _CursorFalso(instalada=False, disponivel=False)
                with self.assertRaisesRegex(RuntimeError, "pgvector indisponível"):
                    self._rodar(cur, exigir_pgvector=flag, env=env)

    def test_flag_pgvector_aplica_quando_disponivel(self):
        cur = _CursorFalso(instalada=True, disponivel=True)
        self._rodar(cur, exigir_pgvector=True)

        self.assertEqual(
            cur.aplicadas,
            {"0001_init.sql", "0008_referencias_pgvector.sql", "0009_momentos_pgvector.sql"},
        )


if __name__ == "__main__":
    unittest.main()
