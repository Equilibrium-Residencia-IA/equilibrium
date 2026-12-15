"""Testes de integração do `MomentoRepoPostgres` contra PostgreSQL com pgvector."""

from __future__ import annotations

import hashlib
import os
import threading
import unittest
from datetime import date
from uuid import uuid4

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.dominio import tipos as t

DIMENSOES_EMBED = 384


def _embed_384(textos: list[str]) -> list[list[float]]:
    """Vetor determinístico de 384 floats derivado do hash do texto."""
    vetores: list[list[float]] = []
    for texto in textos:
        digest = hashlib.sha256(texto.encode("utf-8")).digest()
        base = [byte / 255.0 for byte in digest]
        vetor = (base * (DIMENSOES_EMBED // len(base) + 1))[:DIMENSOES_EMBED]
        vetores.append(vetor)
    return vetores


@unittest.skipUnless(
    os.getenv("TESTAR_PGVECTOR") == "1",
    "TESTAR_PGVECTOR=1 requerido para testes PostgreSQL",
)
class TestMomentoRepoPostgres(unittest.TestCase):
    """Cobre CRUD, posse, revisões, filtros, projeção e concorrência no Postgres."""

    def setUp(self):
        self._cm = conectar()
        self._conn = self._cm.__enter__()
        self.addCleanup(self._fechar_conexao_principal)

        self.chamadas_embed: list[list[str]] = []
        self.repo = MomentoRepoPostgres(conexao=self._conn, embed=self._embed_espiao)
        self.diario_id = self._criar_usuario_e_diario()

    def _fechar_conexao_principal(self):
        self._cm.__exit__(None, None, None)

    def _embed_espiao(self, textos: list[str]) -> list[list[float]]:
        self.chamadas_embed.append(list(textos))
        return _embed_384(textos)

    def _criar_usuario_e_diario(self) -> str:
        usuario_id = str(uuid4())
        diario_id = str(uuid4())
        id_externo = f"teste-{uuid4().hex}"
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios (id, emissor_identidade, id_externo)
                VALUES (%s, %s, %s)
                """,
                (usuario_id, "teste_integracao", id_externo),
            )
            cur.execute(
                """
                INSERT INTO diarios (id, usuario_id)
                VALUES (%s, %s)
                """,
                (diario_id, usuario_id),
            )
        self._conn.commit()
        self.addCleanup(self._limpar_usuario, usuario_id)
        return diario_id

    def _limpar_usuario(self, usuario_id: str):
        self._conn.rollback()
        with conectar() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))
            conn.commit()

    def _momento(self, **campos) -> t.Momento:
        dados = {
            "id": f"mom_{uuid4().hex[:12]}",
            "diario_id": self.diario_id,
            "revisao": 1,
            "resumo": "Reunião difícil no trabalho",
            "trecho_original": "discuti com o chefe",
            "categoria": "trabalho_estudos",
            "envolve_conflito": True,
            "data_do_acontecimento": None,
            "data_do_registro": date(2026, 1, 1),
            "dia_ordinal": 0,
            "estado_classificacao": "classificada",
            "emocoes": [
                {"rotulo": "anger", "grupo": "anger", "score": 0.9, "origem": "classificada"}
            ],
        }
        dados.update(campos)
        acontecimento = dados["data_do_acontecimento"]
        if acontecimento is not None and "dia_ordinal" not in campos:
            dados["dia_ordinal"] = acontecimento.toordinal()
        return t.Momento(**dados)

    def test_criacao_idempotente_e_conflito_id_cruzado(self):
        momento = self._momento()
        efeito1 = self.repo.criar(momento)
        efeito2 = self.repo.criar(momento)

        self.assertEqual(efeito1.tipo, "momento_criado")
        self.assertEqual(efeito1.recurso_id, momento.id)
        self.assertEqual(efeito2.recurso_id, momento.id)
        self.assertEqual(self.repo.obter(self.diario_id, momento.id), momento)

        outro_diario = self._criar_usuario_e_diario()
        cruzado = self._momento(id=momento.id, diario_id=outro_diario)
        with self.assertRaises(Conflito):
            self.repo.criar(cruzado)

    def test_atualizacao_revisao_vetor_so_quando_resumo_muda_e_data_nula(self):
        momento = self._momento(data_do_acontecimento=None)
        self.repo.criar(momento)
        obtido = self.repo.obter(self.diario_id, momento.id)
        self.assertIsNotNone(obtido)
        self.assertIsNone(obtido.data_do_acontecimento)

        self.chamadas_embed.clear()
        sem_resumo = self.repo.editar(
            self.diario_id,
            momento.id,
            revisao=1,
            campos={"categoria": "relacoes", "data_do_acontecimento": date(2026, 2, 10)},
        )
        self.assertEqual(sem_resumo.revisao, 2)
        self.assertEqual(sem_resumo.categoria, "relacoes")
        self.assertEqual(sem_resumo.data_do_acontecimento, date(2026, 2, 10))
        self.assertEqual(self.chamadas_embed, [])

        com_resumo = self.repo.editar(
            self.diario_id,
            momento.id,
            revisao=2,
            campos={"resumo": "Conversa tranquila após a reunião", "data_do_acontecimento": None},
        )
        self.assertEqual(com_resumo.revisao, 3)
        self.assertEqual(com_resumo.resumo, "Conversa tranquila após a reunião")
        self.assertIsNone(com_resumo.data_do_acontecimento)
        self.assertEqual(self.chamadas_embed, [["Conversa tranquila após a reunião"]])

    def test_posse_e_conflito_em_edicao_e_exclusao(self):
        momento = self._momento()
        self.repo.criar(momento)
        outro_diario = self._criar_usuario_e_diario()

        self.assertIsNone(self.repo.obter(outro_diario, momento.id))

        with self.assertRaises(NaoEncontrado):
            self.repo.editar(outro_diario, momento.id, revisao=1, campos={"categoria": "relacoes"})

        with self.assertRaises(Conflito):
            self.repo.editar(self.diario_id, momento.id, revisao=99, campos={"categoria": "relacoes"})

        with self.assertRaises(NaoEncontrado):
            self.repo.excluir(outro_diario, momento.id, revisao=1)

        with self.assertRaises(Conflito):
            self.repo.excluir(self.diario_id, momento.id, revisao=99)

        self.repo.excluir(self.diario_id, momento.id, revisao=1)
        self.assertIsNone(self.repo.obter(self.diario_id, momento.id))

    def test_busca_ordenada_e_filtros_por_data_categoria_e_diario(self):
        outro_diario = self._criar_usuario_e_diario()
        m_jan = self._momento(
            id=f"jan_{uuid4().hex[:8]}",
            resumo="Caminhada no parque",
            categoria="saude_habitos",
            data_do_acontecimento=date(2026, 1, 10),
            data_do_registro=date(2026, 1, 10),
        )
        m_fev_alvo = self._momento(
            id=f"fev_alvo_{uuid4().hex[:8]}",
            resumo="Entrega do projeto no trabalho",
            categoria="trabalho_estudos",
            data_do_acontecimento=date(2026, 2, 5),
            data_do_registro=date(2026, 2, 5),
        )
        m_fev_outra_cat = self._momento(
            id=f"fev_cat_{uuid4().hex[:8]}",
            resumo="Jantar em família",
            categoria="relacoes",
            data_do_acontecimento=date(2026, 2, 12),
            data_do_registro=date(2026, 2, 12),
        )
        m_outro_diario = self._momento(
            id=f"outro_{uuid4().hex[:8]}",
            diario_id=outro_diario,
            resumo="Entrega do projeto no trabalho",
            categoria="trabalho_estudos",
            data_do_acontecimento=date(2026, 2, 5),
            data_do_registro=date(2026, 2, 5),
        )
        for m in (m_jan, m_fev_alvo, m_fev_outra_cat, m_outro_diario):
            self.repo.criar(m)

        encontrados = self.repo.buscar_semantico(
            self.diario_id,
            consulta="Entrega do projeto no trabalho",
            inicio=date(2026, 2, 1),
            fim=date(2026, 2, 28),
            categoria="trabalho_estudos",
        )
        self.assertEqual([m.id for m in encontrados], [m_fev_alvo.id])

        ordenados = self.repo.buscar_semantico(
            self.diario_id,
            consulta="Entrega do projeto no trabalho",
            inicio=None,
            fim=None,
            categoria=None,
        )
        self.assertEqual(ordenados[0].id, m_fev_alvo.id)
        self.assertNotIn(m_outro_diario.id, [m.id for m in ordenados])

        pagina = self.repo.listar(
            self.diario_id,
            inicio=date(2026, 2, 1),
            fim=date(2026, 2, 28),
            categoria="relacoes",
            cursor=None,
        )
        self.assertEqual([m.id for m in pagina.itens], [m_fev_outra_cat.id])

    def test_projecao_sem_texto(self):
        momento = self._momento(
            data_do_acontecimento=date(2026, 3, 15),
            data_do_registro=date(2026, 3, 15),
        )
        self.repo.criar(momento)

        pagina = self.repo.projecao_worker(
            self.diario_id,
            inicio=date(2026, 3, 1),
            fim=date(2026, 3, 31),
            cursor=None,
        )
        self.assertEqual(len(pagina.itens), 1)
        item = pagina.itens[0]
        self.assertEqual(item["id"], momento.id)
        self.assertNotIn("trecho_original", item)
        self.assertNotIn("resumo", item)

    def test_concorrencia_duas_conexoes_mesma_revisao_so_uma_ganha(self):
        momento = self._momento()
        self.repo.criar(momento)
        self._conn.commit()

        barreira = threading.Barrier(2)
        resultados: list[str] = []
        trava = threading.Lock()

        def _atualizar(nova_categoria: str):
            with conectar() as conn:
                repo = MomentoRepoPostgres(conexao=conn, embed=_embed_384)
                barreira.wait(timeout=5)
                try:
                    atualizado = repo.editar(
                        self.diario_id,
                        momento.id,
                        revisao=1,
                        campos={"categoria": nova_categoria},
                    )
                    with trava:
                        resultados.append(f"ok:{atualizado.revisao}")
                except Conflito:
                    with trava:
                        resultados.append("conflito")

        t1 = threading.Thread(target=_atualizar, args=("relacoes",))
        t2 = threading.Thread(target=_atualizar, args=("saude_habitos",))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertEqual(sorted(resultados), ["conflito", "ok:2"])
