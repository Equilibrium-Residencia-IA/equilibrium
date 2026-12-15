"""Testes de integração de `provisionar_conta` contra o PostgreSQL real."""

from contextlib import contextmanager
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.bordas.postgres import contas


class _CursorComFalhaEmDiarios:
    def __init__(self, cursor_real):
        self._cursor = cursor_real

    def execute(self, sql, params=None):
        sql_upper = str(sql).upper()
        if "INSERT" in sql_upper and "DIARIOS" in sql_upper:
            raise RuntimeError("falha simulada antes de inserir em diarios")
        if params is None:
            return self._cursor.execute(sql)
        return self._cursor.execute(sql, params)

    def __getattr__(self, nome):
        return getattr(self._cursor, nome)

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return self._cursor.__exit__(exc_type, exc_val, exc_tb)


class _ConexaoComFalhaEmDiarios:
    def __init__(self, conexao_real):
        self._conexao = conexao_real

    def cursor(self, *args, **kwargs):
        return _CursorComFalhaEmDiarios(self._conexao.cursor(*args, **kwargs))

    def __getattr__(self, nome):
        return getattr(self._conexao, nome)


class TestContasRepoPostgres(unittest.TestCase):
    """Cada teste usa prefixo UUID em `id_externo` e limpa no tearDown."""

    def setUp(self):
        self.prefixo = f"teste-{uuid4().hex}"

    def tearDown(self):
        with conectar() as conexao:
            with conexao.cursor() as cur:
                cur.execute(
                    "DELETE FROM usuarios WHERE id_externo LIKE %s",
                    (f"{self.prefixo}%",),
                )

    def _id(self, sufixo: str = "1") -> str:
        return f"{self.prefixo}-{sufixo}"

    def test_mesmo_par_apos_repeticao(self):
        id_externo = self._id("repetido")
        usuario_1, diario_1 = contas.provisionar_conta("google", id_externo)
        usuario_2, diario_2 = contas.provisionar_conta("google", id_externo)

        self.assertTrue(usuario_1)
        self.assertTrue(diario_1)
        self.assertEqual(usuario_1, usuario_2)
        self.assertEqual(diario_1, diario_2)

    def test_concorrencia_inicial_com_barreira(self):
        id_externo = self._id("concorrente")
        barreira = threading.Barrier(2, timeout=5)
        resultados = []
        erros = []
        trava = threading.Lock()

        def worker():
            try:
                barreira.wait(timeout=5)
                par = contas.provisionar_conta("google", id_externo)
                with trava:
                    resultados.append(par)
            except BaseException as exc:  # noqa: BLE001
                with trava:
                    erros.append(exc)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertFalse(t1.is_alive())
        self.assertFalse(t2.is_alive())
        self.assertEqual(erros, [])
        self.assertEqual(len(resultados), 2)
        self.assertEqual(resultados[0], resultados[1])

        with conectar() as conexao:
            with conexao.cursor() as cur:
                qtd_usuarios = cur.execute(
                    "SELECT COUNT(*) FROM usuarios WHERE id_externo = %s",
                    (id_externo,),
                ).fetchone()[0]
                qtd_diarios = cur.execute(
                    "SELECT COUNT(*) FROM diarios WHERE usuario_id = %s",
                    (resultados[0][0],),
                ).fetchone()[0]

        self.assertEqual(qtd_usuarios, 1)
        self.assertEqual(qtd_diarios, 1)

    def test_emissores_distintos_para_mesmo_id(self):
        id_externo = self._id("emissores")
        usuario_google, diario_google = contas.provisionar_conta("google", id_externo)
        usuario_apple, diario_apple = contas.provisionar_conta("apple", id_externo)

        self.assertNotEqual(usuario_google, usuario_apple)
        self.assertNotEqual(diario_google, diario_apple)

    def test_conta_inativa_mantem_estado_e_nao_cria_diario(self):
        id_externo = self._id("inativa")
        with conectar() as conexao:
            with conexao.cursor() as cur:
                linha = cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo, estado)"
                    " VALUES ('google', %s, 'inativo') RETURNING id",
                    (id_externo,),
                ).fetchone()
                usuario_esperado = str(linha[0])

        with self.assertRaises(NaoAutorizado):
            contas.provisionar_conta("google", id_externo)

        with conectar() as conexao:
            with conexao.cursor() as cur:
                estado = cur.execute(
                    "SELECT estado FROM usuarios WHERE id = %s",
                    (usuario_esperado,),
                ).fetchone()[0]
                qtd_diarios = cur.execute(
                    "SELECT COUNT(*) FROM diarios WHERE usuario_id = %s",
                    (usuario_esperado,),
                ).fetchone()[0]

        self.assertEqual(estado, "inativo")
        self.assertEqual(qtd_diarios, 0)

    def test_rollback_ao_falhar_insercao_em_diarios(self):
        id_externo = self._id("rollback")

        @contextmanager
        def conectar_com_falha():
            with conectar() as conexao_real:
                yield _ConexaoComFalhaEmDiarios(conexao_real)

        with patch.object(contas, "conectar", side_effect=conectar_com_falha):
            with self.assertRaises(RuntimeError):
                contas.provisionar_conta("google", id_externo)

        with conectar() as conexao:
            with conexao.cursor() as cur:
                qtd_usuarios = cur.execute(
                    "SELECT COUNT(*) FROM usuarios WHERE id_externo = %s",
                    (id_externo,),
                ).fetchone()[0]

        self.assertEqual(qtd_usuarios, 0)

    def test_entradas_vazias_ou_emissor_dev_levantam_value_error(self):
        casos = [
            ("", "id-valido"),
            ("   ", "id-valido"),
            ("google", ""),
            ("google", "   "),
            ("dev", "id-valido"),
        ]
        for emissor, id_externo in casos:
            with self.subTest(emissor=emissor, id_externo=id_externo):
                with self.assertRaises(ValueError):
                    contas.provisionar_conta(emissor, id_externo)
