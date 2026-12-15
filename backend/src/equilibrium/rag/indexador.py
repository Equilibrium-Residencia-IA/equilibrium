from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import chromadb

from equilibrium.config import DADOS_DIR
from equilibrium.rag.corpus import CORPUS_DIR, MANIFESTO, Trecho, carregar_manifesto, ler_corpus
from equilibrium.rag.repositorio import obter_colecao, recriar_colecao

PONTEIRO = DADOS_DIR / "referencias_ativo.json"
PREFIXO = "referencias_"
TOP_K_VALIDACAO = 4

Embedder = Callable[[list[str]], list[list[float]]]


@dataclass
class Ponteiro:
    caminho: Path = PONTEIRO

    def ler(self) -> dict:
        try:
            return json.loads(self.caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def ativa(self) -> str | None:
        return self.ler().get("ativa")

    def _gravar(self, dados: dict) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        conteudo = json.dumps(dados, ensure_ascii=False, indent=2)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.caminho.parent,
            delete=False,
        ) as arq:
            arq.write(conteudo)
            tmp_path = arq.name
        try:
            Path(tmp_path).replace(self.caminho)  # troca atômica
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def ativar(self, colecao: str) -> None:
        atual = self.ler()
        novo = {"ativa": colecao, "anterior": atual.get("ativa"), "ativado_em": datetime.now(UTC).isoformat()}
        if atual.get("ativa") == colecao:
            novo["anterior"] = atual.get("anterior")
        self._gravar(novo)

    def reverter(self) -> str:
        atual = self.ler()
        if not atual.get("anterior"):
            raise ValueError("não há índice anterior para reverter")
        self._gravar({
            "ativa": atual["anterior"], "anterior": atual.get("ativa"),
            "ativado_em": datetime.now(UTC).isoformat(),
        })
        return atual["anterior"]


@dataclass
class Indexador:
    cliente: chromadb.ClientAPI
    embed: Embedder
    ponteiro: Ponteiro = field(default_factory=Ponteiro)
    corpus_dir: Path = CORPUS_DIR
    manifesto: Path = MANIFESTO

    def construir(self) -> tuple[str, list[Trecho]]:
        """Cria (ou recria) `referencias_<versao>`. Não mexe no ponteiro."""
        versao, trechos = ler_corpus(self.corpus_dir, self.manifesto)
        nome = PREFIXO + versao
        if nome == self.ponteiro.ativa():
            return nome, trechos  # já é o índice ativo: nunca recriar por baixo dos leitores
        colecao = recriar_colecao(self.cliente, nome, versao)
        for inicio in range(0, len(trechos), 128):
            lote = trechos[inicio:inicio + 128]
            colecao.add(
                ids=[t.id for t in lote],
                documents=[t.texto for t in lote],
                embeddings=self.embed([f"{t.titulo} — {t.secao}: {t.texto}" for t in lote]),
                metadatas=[{"fonte_id": t.fonte_id, "titulo": t.titulo, "secao": t.secao, "limitacao": t.limitacao,
                            "arquivo": t.arquivo, "versao": versao} for t in lote],
            )
        return nome, trechos

    def validar(self, nome: str, trechos: list[Trecho]) -> list[str]:
        """Problemas encontrados (lista vazia = índice pronto para ativar)."""
        problemas: list[str] = []
        try:
            colecao = obter_colecao(self.cliente, nome)
        except Exception:  # noqa: BLE001
            return [f"coleção {nome} não existe"]
        if colecao.count() != len(trechos):
            problemas.append(f"esperava {len(trechos)} trechos, índice tem {colecao.count()}")
        metas = colecao.get(include=["metadatas"])["metadatas"]
        for meta in metas:
            faltando = [c for c in ("fonte_id", "titulo", "secao", "limitacao") if not meta.get(c)]
            if faltando:
                problemas.append(f"trecho sem {', '.join(faltando)}")
                break
        fontes = carregar_manifesto(self.manifesto)
        indexadas = {m["fonte_id"] for m in metas}
        for arquivo, fonte in fontes.items():
            if fonte["id"] not in indexadas:
                problemas.append(f"{arquivo}: nenhum trecho indexado")
                continue
            pergunta = fonte.get("pergunta_teste")
            if not pergunta:
                continue
            achados = colecao.query(query_embeddings=self.embed([pergunta]), n_results=TOP_K_VALIDACAO,
                                    include=["metadatas"])["metadatas"][0]
            if fonte["id"] not in {m["fonte_id"] for m in achados}:
                problemas.append(f"{fonte['id']}: pergunta de teste não recupera a própria fonte")
        return problemas

    def construir_validar_ativar(self) -> tuple[str, list[str]]:
        nome, trechos = self.construir()
        problemas = self.validar(nome, trechos)
        if not problemas:
            self.ponteiro.ativar(nome)
        return nome, problemas
