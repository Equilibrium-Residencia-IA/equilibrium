"""Implementação ChromaDB do port `MomentoRepo` (§2 "ChromaDB").

O documento indexado é o `resumo`; os metadados carregam o que a API e o worker
precisam. Datas ausentes são representadas pela omissão das chaves, nunca por
`null` (o Chroma só aceita tipos simples). Toda operação é escopada por
`diario_id`.
"""

from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterator, cast

import chromadb

from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import tipos as t
from equilibrium.integracoes import armazenamento

Embed = Callable[[list[str]], list[list[float]]]

# Nome da coleção Chroma onde os Momentos são persistidos.
COLECAO_MOMENTOS = "momentos"

# Teto de resultados da busca semântica: evita carregar a coleção inteira.
_MAX_BUSCA_SEMANTICA = 50

# Campos que uma edição pode alterar; o resto é derivado pelo repositório.
_CAMPOS_EDITAVEIS = {
    "resumo",
    "trecho_original",
    "categoria",
    "envolve_conflito",
    "data_do_acontecimento",
    "data_do_registro",
    "estado_classificacao",
    "emocoes",
}


def _metadados(momento: t.Momento) -> dict:
    """Metadados simples do Momento; omite `data_do_acontecimento`/`dia_ordinal` se ausente."""
    meta = {
        "diario_id": momento.diario_id,
        "revisao": momento.revisao,
        "trecho_original": momento.trecho_original,
        "data_do_registro": momento.data_do_registro.isoformat(),
        "categoria": momento.categoria,
        "envolve_conflito": momento.envolve_conflito,
        "estado_classificacao": momento.estado_classificacao,
        "emocoes_json": json.dumps(momento.emocoes, ensure_ascii=False),
    }
    if momento.data_do_acontecimento is not None:
        meta["data_do_acontecimento"] = momento.data_do_acontecimento.isoformat()
        meta["dia_ordinal"] = momento.data_do_acontecimento.toordinal()
    return meta


def _momento(momento_id: str, resumo: str, meta: dict) -> t.Momento:
    """Reconstrói um `Momento` a partir do documento e dos metadados do Chroma."""
    acontecimento = meta.get("data_do_acontecimento")
    return t.Momento(
        id=momento_id,
        diario_id=meta["diario_id"],
        revisao=meta["revisao"],
        resumo=resumo,
        trecho_original=meta["trecho_original"],
        categoria=meta["categoria"],
        envolve_conflito=meta["envolve_conflito"],
        data_do_acontecimento=date.fromisoformat(acontecimento) if acontecimento else None,
        data_do_registro=date.fromisoformat(meta["data_do_registro"]),
        dia_ordinal=meta.get("dia_ordinal", 0),
        estado_classificacao=meta["estado_classificacao"],
        emocoes=json.loads(meta["emocoes_json"]),
    )


def _filtro(
    diario_id: str,
    inicio: date | None = None,
    fim: date | None = None,
    categoria: str | None = None,
) -> dict:
    """Monta o `where` do Chroma: sempre pelo diário e, opcionalmente, data e categoria."""
    condicoes: list[dict] = [{"diario_id": diario_id}]
    if inicio is not None:
        condicoes.append({"dia_ordinal": {"$gte": inicio.toordinal()}})
    if fim is not None:
        condicoes.append({"dia_ordinal": {"$lte": fim.toordinal()}})
    if categoria is not None:
        condicoes.append({"categoria": categoria})
    return condicoes[0] if len(condicoes) == 1 else {"$and": condicoes}


@contextmanager
def _lock_chroma(exclusivo: bool) -> Iterator[None]:
    """Serializa acessos concorrentes de api/worker ao volume compartilhado do Chroma."""
    caminho_lock = armazenamento.STATE_DIR / "chroma" / ".lock"
    caminho_lock.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho_lock, "a+", encoding="utf-8") as arq:
        fcntl.flock(arq.fileno(), fcntl.LOCK_EX if exclusivo else fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(arq.fileno(), fcntl.LOCK_UN)


class MomentoRepoChroma:
    """`MomentoRepo` sobre uma coleção Chroma persistente, escopado por diário."""

    def __init__(
        self, colecao: chromadb.Collection | None = None, embed: Embed | None = None
    ) -> None:
        self._colecao = colecao or armazenamento.abrir_colecao(nome=COLECAO_MOMENTOS)
        self._embed = embed or armazenamento.embed

    def _por_id(self, momento_id: str) -> tuple[str, dict] | None:
        """Documento e metadados de um ID, ou None se ausente."""
        dados = self._colecao.get(ids=[momento_id], include=["documents", "metadatas"])
        documents = dados["documents"]
        metadatas = dados["metadatas"]
        if not dados["ids"] or not documents or not metadatas:
            return None
        return documents[0], dict(metadatas[0])

    def criar(self, momento: t.Momento) -> t.Efeito:
        """Adiciona o Momento e devolve o efeito confirmado.

        Idempotente pelo ID estável (§2): um retry da mesma ação devolve o efeito do
        Momento já gravado, sem duplicar nem sobrescrever.
        """
        with _lock_chroma(exclusivo=True):
            existente = self._por_id(momento.id)
            if existente is not None:
                resumo, meta = existente
                if meta["diario_id"] != momento.diario_id:
                    raise Conflito("ID de Momento já usado")
                momento = _momento(momento.id, resumo, meta)
            else:
                self._colecao.add(
                    ids=[momento.id],
                    documents=[momento.resumo],
                    embeddings=cast(Any, self._embed([momento.resumo])),
                    metadatas=[_metadados(momento)],
                )
        return t.Efeito(
            acao_id=momento.id,
            tipo="momento_criado",
            recurso_id=momento.id,
            resumo=momento.resumo,
            data_do_acontecimento=momento.data_do_acontecimento,
            data_do_registro=momento.data_do_registro,
            classificacao=momento.estado_classificacao,
            desfazivel=True,
        )

    def obter(self, diario_id: str, momento_id: str) -> t.Momento | None:
        """Momento do diário ou None se ausente ou de outro diário."""
        with _lock_chroma(exclusivo=False):
            achado = self._por_id(momento_id)
        if achado is None:
            return None
        resumo, meta = achado
        if meta["diario_id"] != diario_id:
            return None
        return _momento(momento_id, resumo, meta)

    def listar(
        self,
        diario_id: str,
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
        cursor: str | None = None,
    ) -> t.Pagina[t.Momento]:
        """Momentos do diário, ordenados pela data de registro.

        O Chroma não tem cursor: a coleção é carregada inteira e `proximo_cursor`
        fica sempre None.
        """
        with _lock_chroma(exclusivo=False):
            dados = self._colecao.get(
                where=_filtro(diario_id, inicio, fim, categoria),
                include=["documents", "metadatas"],
            )
        documents = dados["documents"] or []
        metadatas = dados["metadatas"] or []
        itens = [
            _momento(momento_id, resumo, dict(meta))
            for momento_id, resumo, meta in zip(dados["ids"], documents, metadatas)
        ]
        itens.sort(key=lambda m: (m.data_do_registro, m.id))
        return t.Pagina(itens=itens, proximo_cursor=None)

    def editar(
        self, diario_id: str, momento_id: str, revisao: int, campos: dict
    ) -> t.Momento:
        """Aplica os campos permitidos e incrementa a revisão (404/409 se divergir)."""
        with _lock_chroma(exclusivo=True):
            achado = self._por_id(momento_id)
            if achado is None or achado[1]["diario_id"] != diario_id:
                raise NaoEncontrado("momento não encontrado")
            atual = _momento(momento_id, achado[0], achado[1])
            if atual.revisao != revisao:
                raise Conflito("revisão divergente")
            desconhecidos = set(campos) - _CAMPOS_EDITAVEIS
            if desconhecidos:
                raise ValueError(f"campos não editáveis: {sorted(desconhecidos)}")

            novo = replace(atual, **campos, revisao=revisao + 1)
            if "data_do_acontecimento" in campos:
                novo = replace(
                    novo,
                    dia_ordinal=(
                        novo.data_do_acontecimento.toordinal()
                        if novo.data_do_acontecimento
                        else 0
                    ),
                )
            meta = _metadados(novo)
            if atual.data_do_acontecimento is not None and novo.data_do_acontecimento is None:
                # None no update remove as chaves dos metadados existentes.
                meta.update(data_do_acontecimento=None, dia_ordinal=None)
            if novo.resumo != atual.resumo:
                self._colecao.update(
                    ids=[momento_id],
                    documents=[novo.resumo],
                    embeddings=cast(Any, self._embed([novo.resumo])),
                    metadatas=[meta],
                )
            else:
                self._colecao.update(ids=[momento_id], metadatas=[meta])
            return novo

    def excluir(self, diario_id: str, momento_id: str, revisao: int) -> None:
        """Remove o Momento do diário (404/409 se ausente ou revisão divergente)."""
        with _lock_chroma(exclusivo=True):
            achado = self._por_id(momento_id)
            if achado is None or achado[1]["diario_id"] != diario_id:
                raise NaoEncontrado("momento não encontrado")
            atual = _momento(momento_id, achado[0], achado[1])
            if atual.revisao != revisao:
                raise Conflito("revisão divergente")
            self._colecao.delete(ids=[momento_id])

    def buscar_semantico(
        self,
        diario_id: str,
        consulta: str,
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
    ) -> list[t.Momento]:
        """Momentos do diário ordenados por similaridade, sem limiar.

        O escopo por `diario_id` vai no próprio `where`, então nenhum Momento de
        outro diário entra no resultado.
        """
        with _lock_chroma(exclusivo=False):
            if self._colecao.count() == 0:
                return []
            resultado = self._colecao.query(
                query_embeddings=cast(Any, self._embed([consulta])),
                n_results=min(max(1, self._colecao.count()), _MAX_BUSCA_SEMANTICA),
                where=_filtro(diario_id, inicio, fim, categoria),
                include=["documents", "metadatas"],
            )
        documents_q = (resultado["documents"] or [[]])[0]
        metadatas_q = (resultado["metadatas"] or [[]])[0]
        return [
            _momento(momento_id, resumo, dict(meta))
            for momento_id, resumo, meta in zip(
                resultado["ids"][0], documents_q, metadatas_q
            )
        ]

    def projecao_worker(
        self, diario_id: str, inicio: date, fim: date, cursor: str | None = None
    ) -> t.Pagina[dict]:
        """Projeção do período para o worker: sem resumo, trecho nem embedding."""
        with _lock_chroma(exclusivo=False):
            dados = self._colecao.get(
                where=_filtro(diario_id, inicio, fim),
                include=["metadatas", "documents"],
            )
        itens = [
            {
                "id": momento_id,
                "data_do_acontecimento": (
                    date.fromisoformat(str(meta["data_do_acontecimento"]))
                    if "data_do_acontecimento" in meta
                    else None
                ),
                "data_do_registro": (
                    date.fromisoformat(str(meta["data_do_registro"]))
                    if meta.get("data_do_registro")
                    else None
                ),
                "categoria": meta["categoria"],
                "envolve_conflito": meta["envolve_conflito"],
                "emocoes": json.loads(str(meta["emocoes_json"])),
                "estado_classificacao": meta["estado_classificacao"],
                "resumo": resumo,
                "trecho_original": meta.get("trecho_original"),
            }
            for momento_id, resumo, meta in zip(
                dados["ids"], dados["documents"] or [], dados["metadatas"] or []
            )
        ]
        itens.sort(key=lambda item: (item["data_do_acontecimento"], item["id"]))
        return t.Pagina(itens=itens, proximo_cursor=None)
