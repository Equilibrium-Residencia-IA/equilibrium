"""Implementação ChromaDB do port `MomentoRepo` (§2 "ChromaDB").

O documento indexado é o `resumo`; os metadados carregam o que a API e o worker
precisam. Datas ausentes são representadas pela omissão das chaves, nunca por
`null` (o Chroma só aceita tipos simples). Toda operação é escopada por
`diario_id`.
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import date
from typing import Callable

import chromadb

from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.dominio import paginacao
from equilibrium.dominio import tipos as t
from equilibrium.integracoes import armazenamento

Embed = Callable[[list[str]], list[list[float]]]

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


def _abrir_padrao() -> chromadb.Collection:
    """Coleção `momentos` de produção, com modelo, dimensão e métrica fixados (B3.4)."""
    from equilibrium.bordas.chroma.cliente import criar_cliente
    from equilibrium.bordas.chroma.colecao import abrir_colecao_fixada

    cliente = criar_cliente(armazenamento.STATE_DIR / "chroma")
    return abrir_colecao_fixada(cliente, "momentos", armazenamento.MODELO_EMBEDDING, DIMENSAO_EMBEDDING)


DIMENSAO_EMBEDDING = 384  # paraphrase-multilingual-MiniLM-L12-v2


class MomentoRepoChroma:
    """`MomentoRepo` sobre uma coleção Chroma persistente, escopado por diário."""

    def __init__(
        self, colecao: chromadb.Collection | None = None, embed: Embed | None = None
    ) -> None:
        self._colecao = colecao or _abrir_padrao()
        self._embed = embed or armazenamento.embed

    def verificar(self) -> None:
        """Sonda de prontidão: levanta se a coleção não responde."""
        self._colecao.count()

    def _por_id(self, momento_id: str) -> tuple[str, dict] | None:
        """Documento e metadados de um ID, ou None se ausente."""
        dados = self._colecao.get(ids=[momento_id], include=["documents", "metadatas"])
        if not dados["ids"]:
            return None
        return dados["documents"][0], dados["metadatas"][0]

    def criar(self, momento: t.Momento) -> t.Efeito:
        """Adiciona o Momento e devolve o efeito confirmado.

        Idempotente pelo ID estável (§2): um retry da mesma ação devolve o efeito do
        Momento já gravado, sem duplicar nem sobrescrever.
        """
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
                embeddings=self._embed([momento.resumo]),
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
        limite: int | None = None,
    ) -> t.Pagina[t.Momento]:
        """Momentos do diário por (data de registro, ID), em páginas por chave (§3).

        O Chroma não tem cursor: lê só os metadados do filtro, ordena, corta a página pela chave do
        cursor e busca os documentos só dos itens da página. Sem `limite`, devolve tudo (uso interno).
        """
        dados = self._colecao.get(where=_filtro(diario_id, inicio, fim, categoria), include=["metadatas"])
        chaves = sorted((meta["data_do_registro"], momento_id)
                        for momento_id, meta in zip(dados["ids"], dados["metadatas"]))
        if cursor:
            ultimo = tuple(paginacao.decodificar(cursor, 2))
            chaves = [k for k in chaves if k > ultimo]
        proximo = None
        if limite is not None:
            n = paginacao.normalizar_limite(limite)
            if len(chaves) > n:
                proximo = paginacao.codificar(*chaves[n - 1])
            chaves = chaves[:n]
        if not chaves:
            return t.Pagina(itens=[], proximo_cursor=None)
        pagina = self._colecao.get(ids=[k[1] for k in chaves], include=["documents", "metadatas"])
        por_id = {i: (d, m) for i, d, m in zip(pagina["ids"], pagina["documents"], pagina["metadatas"])}
        itens = [_momento(k[1], *por_id[k[1]]) for k in chaves if k[1] in por_id]
        return t.Pagina(itens=itens, proximo_cursor=proximo)

    def editar(
        self, diario_id: str, momento_id: str, revisao: int, campos: dict
    ) -> t.Momento:
        """Aplica os campos permitidos e incrementa a revisão (404/409 se divergir)."""
        atual = self.obter(diario_id, momento_id)
        if atual is None:
            raise NaoEncontrado("momento não encontrado")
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
            # O update do Chroma mescla metadados; para omitir as chaves da data, regrava.
            self._colecao.delete(ids=[momento_id])
            self._colecao.add(
                ids=[momento_id],
                documents=[novo.resumo],
                embeddings=self._embed([novo.resumo]),
                metadatas=[meta],
            )
        elif novo.resumo != atual.resumo:
            self._colecao.update(
                ids=[momento_id],
                documents=[novo.resumo],
                embeddings=self._embed([novo.resumo]),
                metadatas=[meta],
            )
        else:
            self._colecao.update(ids=[momento_id], metadatas=[meta])
        return novo

    def excluir(self, diario_id: str, momento_id: str, revisao: int) -> None:
        """Remove o Momento do diário (404/409 se ausente ou revisão divergente)."""
        atual = self.obter(diario_id, momento_id)
        if atual is None:
            raise NaoEncontrado("momento não encontrado")
        if atual.revisao != revisao:
            raise Conflito("revisão divergente")
        self._colecao.delete(ids=[momento_id])

    def tem_momentos(self, diario_id: str) -> bool:
        """Há algum item deste diário no ChromaDB? Consulta mínima, sem montar o domínio (usada ao reaplicar exclusões)."""
        return bool(self._colecao.get(where={"diario_id": diario_id}, limit=1, include=[])["ids"])

    def excluir_diario(self, diario_id: str) -> None:
        """Remove todos os Momentos do diário (exclusão de conta). Idempotente: sem itens, não faz nada."""
        self._colecao.delete(where={"diario_id": diario_id})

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
        total = self._colecao.count()
        if total == 0:
            return []
        # Nunca pede a coleção inteira: o custo da consulta não cresce com o diário (#11, D12).
        limite = int(os.environ.get("BUSCA_N_RESULTADOS", "20"))
        resultado = self._colecao.query(
            query_embeddings=self._embed([consulta]),
            n_results=max(1, min(limite, total)),
            where=_filtro(diario_id, inicio, fim, categoria),
            include=["documents", "metadatas"],
        )
        return [
            _momento(momento_id, resumo, meta)
            for momento_id, resumo, meta in zip(
                resultado["ids"][0], resultado["documents"][0], resultado["metadatas"][0]
            )
        ]

    def projecao_worker(
        self, diario_id: str, inicio: date, fim: date, cursor: str | None = None
    ) -> t.Pagina[dict]:
        """Uma página da projeção do período para o worker: sem resumo, trecho nem embedding.

        Paginação por chave `(data_do_acontecimento, id)` (B5.5): a ordem é total e estável, e o cursor guarda a
        última chave lida, não uma posição. Inserir ou apagar entre páginas não repete nem pula o que o cursor já
        passou; mudanças depois dele aparecem nas páginas seguintes. O worker ainda confere a revisão do diário
        antes e depois da leitura inteira e a refaz se mudou.
        """
        dados = self._colecao.get(where=_filtro(diario_id, inicio, fim), include=["metadatas"])
        itens = [
            {
                "id": momento_id,
                "data_do_acontecimento": (
                    date.fromisoformat(meta["data_do_acontecimento"])
                    if "data_do_acontecimento" in meta
                    else None
                ),
                "categoria": meta["categoria"],
                "envolve_conflito": meta["envolve_conflito"],
                "emocoes": json.loads(meta["emocoes_json"]),
                "estado_classificacao": meta["estado_classificacao"],
            }
            for momento_id, meta in zip(dados["ids"], dados["metadatas"])
            if "data_do_acontecimento" in meta
        ]
        itens.sort(key=lambda item: (item["data_do_acontecimento"], item["id"]))
        if cursor:
            dia, ultimo = paginacao.decodificar(cursor, 2)
            chave = (date.fromisoformat(dia), ultimo)
            itens = [i for i in itens if (i["data_do_acontecimento"], i["id"]) > chave]
        tamanho = max(1, int(os.environ.get("RELATORIO_PAGINA", "200")))
        pagina, resto = itens[:tamanho], itens[tamanho:]
        proximo = None
        if resto:
            ultimo_item = pagina[-1]
            proximo = paginacao.codificar(ultimo_item["data_do_acontecimento"].isoformat(), ultimo_item["id"])
        return t.Pagina(itens=pagina, proximo_cursor=proximo)
