"""Escrita transacional de Momentos em PostgreSQL (com embeddings fora da conexão)."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date, datetime, timezone
from typing import Callable

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, NaoAutorizado, NaoEncontrado
from equilibrium.bordas.postgres.acoes import AcaoRepoPostgres
from equilibrium.bordas.postgres.momentos import MomentoRepoPostgres
from equilibrium.dominio import tipos as t
from equilibrium.rag.embeddings import embed as embed_padrao

EmbedFn = Callable[[list[str]], list[list[float]]]


class EscritaMomentosPostgres:
    """Coordena `MomentoRepoPostgres` e `AcaoRepoPostgres` na mesma transação."""

    def __init__(self, embed: EmbedFn | None = None) -> None:
        self._embed: EmbedFn = embed or embed_padrao

    def _vetor(self, texto: str) -> list[float]:
        return self._embed([texto])[0]

    @staticmethod
    def _validar_acao_existente(existente: t.Acao, acao: t.Acao) -> t.Acao:
        if (
            existente.usuario_id != acao.usuario_id
            or existente.diario_id != acao.diario_id
            or existente.dominio != acao.dominio
            or existente.operacao != acao.operacao
            or existente.alvo_id != acao.alvo_id
            or existente.revisao_esperada != acao.revisao_esperada
        ):
            raise Conflito("Ação com identidade divergente")
        if existente.estado in ("desfeita", "descartada"):
            raise Conflito(f"Ação já {existente.estado}")
        return existente

    @classmethod
    def _registrar_validada(cls, acoes: AcaoRepoPostgres, acao: t.Acao) -> t.Acao:
        return cls._validar_acao_existente(acoes.registrar(acao), acao)

    @staticmethod
    def _efeito_do_payload(acao_id: str, payload: dict) -> t.Efeito:
        dados = dict(payload.get("efeito") or {})
        for campo in ("data_do_acontecimento", "data_do_registro"):
            if isinstance(dados.get(campo), str):
                dados[campo] = date.fromisoformat(dados[campo])
        dados["acao_id"] = acao_id
        return t.Efeito(**dados)

    def criar(self, acao: t.Acao, momento: t.Momento) -> t.Efeito:
        if acao.dominio != "momentos" or acao.operacao != "criar":
            raise ValueError("Ação incompatível com criação de momento")
        if acao.diario_id != momento.diario_id or acao.alvo_id != momento.id:
            raise ValueError("Escopo da ação diverge do momento")

        with conectar() as conn:
            existente = AcaoRepoPostgres(conn).obter(acao.usuario_id, acao.id)
        if existente is not None:
            self._validar_acao_existente(existente, acao)
            if existente.estado == "confirmado":
                return self._efeito_do_payload(existente.id, existente.payload)

        vetor = self._vetor(momento.resumo)
        with conectar() as conn:
            acoes = AcaoRepoPostgres(conn)
            registrada = self._registrar_validada(acoes, acao)
            if registrada.estado == "confirmado":
                return self._efeito_do_payload(registrada.id, registrada.payload)

            repo = MomentoRepoPostgres(conexao=conn, embed=self._embed)
            efeito = repo.criar(momento, embedding=vetor)
            efeito = replace(efeito, acao_id=acao.id)
            acoes.marcar(
                acao.id,
                "confirmado",
                revisao_efetivada=momento.revisao,
                payload={"efeito": asdict(efeito)},
            )
        return efeito

    def editar(self, acao: t.Acao, campos: dict) -> t.Momento:
        if acao.dominio != "momentos" or acao.operacao != "editar":
            raise ValueError("Ação incompatível com edição de momento")
        if acao.revisao_esperada is None:
            raise ValueError("revisao_esperada obrigatória para editar")

        with conectar() as conn:
            repo = MomentoRepoPostgres(conexao=conn, embed=self._embed)
            atual = repo.obter(acao.diario_id, acao.alvo_id)
            existente = AcaoRepoPostgres(conn).obter(acao.usuario_id, acao.id)
            if existente is not None:
                self._validar_acao_existente(existente, acao)
                if existente.estado == "confirmado":
                    if (
                        atual is None
                        or existente.revisao_efetivada is None
                        or atual.revisao < existente.revisao_efetivada
                    ):
                        atual = repo.obter(acao.diario_id, acao.alvo_id)
                    if atual is None:
                        raise NaoEncontrado("Momento não encontrado")
                    if (
                        existente.revisao_efetivada is None
                        or atual.revisao != existente.revisao_efetivada
                    ):
                        raise Conflito("Revisão em conflito")
                    return atual
        if atual is None:
            raise NaoEncontrado("Momento não encontrado")
        if atual.revisao != acao.revisao_esperada:
            raise Conflito("Revisão em conflito")

        resumo_mudou = "resumo" in campos and campos["resumo"] != atual.resumo
        vetor = self._vetor(campos["resumo"]) if resumo_mudou else None
        campos_edicao = (
            campos
            if resumo_mudou
            else {k: v for k, v in campos.items() if k != "resumo"}
        )

        with conectar() as conn:
            acoes = AcaoRepoPostgres(conn)
            registrada = self._registrar_validada(acoes, acao)
            repo = MomentoRepoPostgres(conexao=conn, embed=self._embed)
            if registrada.estado == "confirmado":
                momento_existente = repo.obter(acao.diario_id, acao.alvo_id)
                if momento_existente is None:
                    raise NaoEncontrado("Momento não encontrado")
                if (
                    registrada.revisao_efetivada is None
                    or momento_existente.revisao != registrada.revisao_efetivada
                ):
                    raise Conflito("Revisão em conflito")
                return momento_existente
            atualizado = repo.editar(
                acao.diario_id,
                acao.alvo_id,
                acao.revisao_esperada,
                campos_edicao,
                embedding=vetor,
            )
            acoes.marcar(acao.id, "confirmado", revisao_efetivada=atualizado.revisao)
        return atualizado

    def excluir(self, acao: t.Acao) -> None:
        if acao.dominio != "momentos" or acao.operacao != "excluir":
            raise ValueError("Ação incompatível com exclusão de momento")
        if acao.revisao_esperada is None:
            raise ValueError("revisao_esperada obrigatória para excluir")

        with conectar() as conn:
            acoes = AcaoRepoPostgres(conn)
            registrada = self._registrar_validada(acoes, acao)
            if registrada.estado == "confirmado":
                return
            repo = MomentoRepoPostgres(conexao=conn, embed=self._embed)
            repo.excluir(acao.diario_id, acao.alvo_id, acao.revisao_esperada)
            acoes.marcar(acao.id, "confirmado", revisao_efetivada=acao.revisao_esperada)

    def desfazer(self, acao: t.Acao) -> None:
        with conectar() as conn:
            acoes = AcaoRepoPostgres(conn)
            atual = acoes.obter(acao.usuario_id, acao.id)
            if atual is None:
                raise NaoEncontrado("Ação não encontrada")
            if atual.dominio != "momentos" or atual.diario_id != acao.diario_id:
                raise NaoAutorizado("Escopo da ação inválido para desfazer")
            if atual.operacao != "criar":
                raise Conflito("Apenas criação pode ser desfeita")
            if atual.estado != "confirmado":
                raise Conflito(f"Ação em estado {atual.estado} não pode ser desfeita")
            if atual.vence_em is not None and datetime.fromisoformat(atual.vence_em) < datetime.now(
                timezone.utc
            ):
                raise Conflito("Janela de desfazer expirada")
            if atual.revisao_efetivada is None:
                raise Conflito("Ação sem revisão efetivada")

            repo = MomentoRepoPostgres(conexao=conn, embed=self._embed)
            repo.excluir(atual.diario_id, atual.alvo_id, atual.revisao_efetivada)
            acoes.marcar(atual.id, "desfeita")
