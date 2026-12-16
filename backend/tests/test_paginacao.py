"""B2.3 (§3): paginação por cursor opaco em Momentos, memórias e relatórios; páginas estáveis, sem repetição nem omissão."""

import tempfile
import unittest
from datetime import date, timedelta
from uuid import uuid4

import chromadb
from fastapi.testclient import TestClient

from equilibrium.api.app import criar_app
from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import EntradaInvalida
from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
from equilibrium.dominio import fakes
from equilibrium.dominio import paginacao
from equilibrium.dominio import tipos as t

from test_momento_repo import _embed

AUTH = {"Authorization": "Bearer x"}


def percorrer(buscar, limite):
    """Segue os cursores até o fim e devolve (itens, páginas)."""
    itens, paginas, cursor = [], 0, None
    while True:
        pagina = buscar(cursor, limite)
        itens += pagina.itens
        paginas += 1
        cursor = pagina.proximo_cursor
        if cursor is None:
            return itens, paginas
        assert paginas < 50, "cursor não termina"


class TestCursor(unittest.TestCase):
    def test_ida_e_volta_e_opacidade(self):
        c = paginacao.codificar("2026-12-10", "mom_1")
        self.assertEqual(paginacao.decodificar(c), ["2026-12-10", "mom_1"])
        self.assertNotIn("mom_1", c)

    def test_cursor_invalido_vira_erro_de_entrada(self):
        for ruim in ("%%%", "abc", paginacao.codificar() + "x"):
            with self.subTest(cursor=ruim), self.assertRaises(EntradaInvalida):
                paginacao.decodificar(ruim, partes=2)

    def test_limite_padrao_maximo_e_minimo(self):
        self.assertEqual(paginacao.normalizar_limite(None), 20)
        self.assertEqual(paginacao.normalizar_limite(5), 5)
        self.assertEqual(paginacao.normalizar_limite(10_000), 100)
        self.assertEqual(paginacao.normalizar_limite(0), 1)


class TestMomentosChroma(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        colecao = chromadb.PersistentClient(path=self._pasta.name).get_or_create_collection(
            "momentos", metadata={"hnsw:space": "cosine"})
        self.repo = MomentoRepoChroma(colecao=colecao, embed=_embed)

    def tearDown(self):
        self._pasta.cleanup()

    def _criar(self, n, diario="d1", prefixo="m", dia0=date(2026, 1, 1)):
        for i in range(n):
            data = dia0 + timedelta(days=i % 40)
            self.repo.criar(t.Momento(f"{prefixo}{i:04d}", diario, 1, f"Resumo {i}", f"trecho {i}", "outro", False, data,
                                      data, data.toordinal(), "sem_rotulo"))

    def test_250_itens_em_paginas_sem_repeticao_nem_omissao(self):
        self._criar(250)
        self._criar(30, diario="d2", prefixo="x")
        itens, paginas = percorrer(lambda c, n: self.repo.listar("d1", None, None, None, c, n), 100)
        ids = [m.id for m in itens]
        self.assertEqual((paginas, len(ids), len(set(ids))), (3, 250, 250))
        self.assertEqual(ids, sorted(ids, key=lambda i: next(m for m in itens if m.id == i).data_do_registro.isoformat() + i))
        self.assertTrue(all(m.diario_id == "d1" for m in itens))

    def test_insercao_entre_paginas_nao_repete_nem_perde_os_originais(self):
        self._criar(250)
        primeira = self.repo.listar("d1", None, None, None, None, 100)
        self._criar(20, prefixo="n", dia0=date(2027, 6, 1))  # chega depois da leitura da primeira página
        restante, cursor = [], primeira.proximo_cursor
        while cursor:
            pagina = self.repo.listar("d1", None, None, None, cursor, 100)
            restante += pagina.itens
            cursor = pagina.proximo_cursor
        ids = [m.id for m in primeira.itens + restante]
        originais = [i for i in ids if i.startswith("m")]
        self.assertEqual((len(originais), len(set(ids)) == len(ids)), (250, True))

    def test_filtros_continuam_valendo_com_cursor(self):
        self._criar(250)
        itens, _ = percorrer(lambda c, n: self.repo.listar("d1", date(2026, 1, 1), date(2026, 1, 10), None, c, n), 7)
        self.assertTrue(itens)
        self.assertTrue(all(date(2026, 1, 1) <= (m.data_do_acontecimento or m.data_do_registro) <= date(2026, 1, 10)
                            for m in itens))


class TestPostgres(unittest.TestCase):
    def setUp(self):
        self.externo = f"teste-{uuid4().hex}"
        with conectar() as c:
            self.usuario = str(c.execute("INSERT INTO usuarios (emissor_identidade, id_externo) VALUES ('teste', %s)"
                                         " RETURNING id", (self.externo,)).fetchone()[0])
            c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (self.usuario,))
            self.diario = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (self.usuario,)).fetchone()[0])

    def tearDown(self):
        with conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id_externo = %s", (self.externo,))

    def test_memorias_250_em_paginas_estaveis(self):
        repo = PerfilRepoPostgres()
        for i in range(250):
            repo.criar(t.MemoriaPerfil(id="x", usuario_id=self.usuario, tipo="contexto", texto=f"Item {i}", origem="chat"))
        itens, paginas = percorrer(lambda c, n: repo.listar_pagina(self.usuario, None, c, n), 100)
        ids = [m.id for m in itens]
        self.assertEqual((paginas, len(ids), len(set(ids))), (3, 250, 250))
        self.assertEqual({m.texto for m in itens}, {f"Item {i}" for i in range(250)})

    def test_memorias_nova_insercao_nao_repete_item_ja_lido(self):
        repo = PerfilRepoPostgres()
        for i in range(30):
            repo.criar(t.MemoriaPerfil(id="x", usuario_id=self.usuario, tipo="contexto", texto=f"Item {i}", origem="chat"))
        primeira = repo.listar_pagina(self.usuario, None, None, 10)
        for i in range(30, 35):
            repo.criar(t.MemoriaPerfil(id="x", usuario_id=self.usuario, tipo="contexto", texto=f"Item {i}", origem="chat"))
        resto, cursor = [], primeira.proximo_cursor
        while cursor:
            p = repo.listar_pagina(self.usuario, None, cursor, 10)
            resto += p.itens
            cursor = p.proximo_cursor
        ids = [m.id for m in primeira.itens + resto]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 30)

    def test_relatorios_250_em_paginas_estaveis(self):
        repo = JobRepoPostgres()
        for i in range(250):
            repo.criar(self.diario, date(2026, 1, 1), date(2026, 1, 2), False, chave_idempotencia=f"k{i}", hash_pedido="h")
        itens, paginas = percorrer(lambda c, n: repo.listar_pagina(self.diario, c, n), 100)
        ids = [r.id for r in itens]
        self.assertEqual((paginas, len(ids), len(set(ids))), (3, 250, 250))


class TestRotas(unittest.TestCase):
    def setUp(self):
        self.momentos, self.perfil, self.jobs = fakes.FakeMomentoRepo(), fakes.FakePerfilRepo(), fakes.FakeJobRepo()
        app = criar_app(repo=fakes.FakeChatRepo(), perfil_repo=self.perfil, momento_repo=self.momentos,
                        job_repo=self.jobs, resolver=lambda _tk: t.Contexto(usuario_id="u1", diario_id="d1", request_id="r"))
        self.http = TestClient(app, raise_server_exceptions=False)
        for i in range(45):
            self.momentos.criar(t.Momento(f"m{i:03d}", "d1", 1, "R", "T", "outro", False, None,
                                          date(2026, 1, 1) + timedelta(days=i), 0, "sem_rotulo"))
            self.perfil.criar(t.MemoriaPerfil(id=f"p{i:03d}", usuario_id="u1", tipo="contexto", texto=f"t{i}", origem="chat"))

    def _todos(self, rota, limite):
        itens, cursor = [], None
        for _ in range(30):
            r = self.http.get(rota, params={"limite": limite, **({"cursor": cursor} if cursor else {})}, headers=AUTH)
            self.assertEqual(r.status_code, 200, r.text)
            itens += r.json()["itens"]
            cursor = r.json()["proximo_cursor"]
            if cursor is None:
                return itens
        self.fail("cursor não termina")

    def test_momentos_e_memorias_paginam_pela_api(self):
        self.assertEqual(len({m["id"] for m in self._todos("/v1/momentos", 10)}), 45)
        self.assertEqual(len({m["id"] for m in self._todos("/v1/perfil/memorias", 10)}), 45)

    def test_padrao_20_maximo_100_e_cursor_invalido(self):
        r = self.http.get("/v1/momentos", headers=AUTH).json()
        self.assertEqual((len(r["itens"]), bool(r["proximo_cursor"])), (20, True))
        for rota in ("/v1/momentos", "/v1/perfil/memorias", "/v1/relatorios"):
            self.assertEqual(self.http.get(rota, params={"limite": 101}, headers=AUTH).status_code, 422, rota)
            ruim = self.http.get(rota, params={"cursor": "lixo"}, headers=AUTH)
            self.assertEqual((ruim.status_code, ruim.json()["codigo"]), (422, "cursor_invalido"), rota)


if __name__ == "__main__":
    unittest.main()
