"""RAG de referências (E4): índice versionado dos Markdown de `rag/docs/`.

- Cada `.md` precisa de uma entrada em `rag/fontes.json` (id, título, função, limitação).
- O texto é fatiado por seção (cabeçalhos #, ##, ###), sem marcadores de página e sem a
  lista de referências bibliográficas. Cada trecho leva fonte, seção e limitação.
- A coleção se chama `referencias_<versao>`, em que a versão é o hash do manifesto e do
  conteúdo. Construir não ativa: o ponteiro só troca depois que `validar` passa, e o
  ponteiro guarda o índice anterior para reversão.
- Leitura (`IndiceReferencias.buscar`) implementa a porta `Referencias` com os status
  `ok`, `sem_resultados` e `indisponivel`.

Esta coleção é separada da de Momentos e nunca recebe dados pessoais.
O módulo legado `conhecimento.py` (PDFs) continua como está para o CLI e o test_hyde.

Uso (a partir da raiz):
    python -m equilibrium.integracoes.referencias construir   # constrói, valida e ativa
    python -m equilibrium.integracoes.referencias status
    python -m equilibrium.integracoes.referencias reverter
    python -m equilibrium.integracoes.referencias buscar "o que é estresse?"
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import chromadb

from equilibrium.bordas.db import conectar
from equilibrium.config import DADOS_DIR, PROJETO_DIR
from equilibrium.dominio.tipos import StatusLeitura, TrechoReferencia  # contrato T0

CORPUS_DIR = PROJETO_DIR / "rag" / "docs"
MANIFESTO = PROJETO_DIR / "rag" / "fontes.json"
PONTEIRO = DADOS_DIR / "referencias_ativo.json"
CHROMA_DIR = DADOS_DIR / "chroma"
PREFIXO = "referencias_"

# O modelo de embedding trunca em ~128 tokens (~500 caracteres em português).
CHUNK_SIZE = 500
MIN_CHUNK = 80
# Mesmo limiar calibrado em conhecimento.py; recalibrar com o dataset de QA do RAG.
MIN_SCORE = 0.40
TOP_K_VALIDACAO = 4

Embedder = Callable[[list[str]], list[list[float]]]

_RE_PAGINA = re.compile(r"<!--.*?-->", re.S)  # marcadores de página e de figura da conversão
_RE_CABECALHO = re.compile(r"^(#{1,6})\s+(.*)$")
_RE_REFERENCIAS = re.compile(r"^(refer[eê]ncias( bibliogr[aá]ficas)?|references|bibliografia)$", re.I)
_RE_FRASES = re.compile(r"(?<=[.!?;])\s+")


# --------------------------------------------------------------------------- leitura do corpus
@dataclass(frozen=True)
class Trecho:
    id: str
    texto: str
    fonte_id: str
    titulo: str
    secao: str
    limitacao: str
    arquivo: str


def carregar_manifesto(caminho: Path = MANIFESTO) -> dict[str, dict]:
    return json.loads(caminho.read_text(encoding="utf-8"))["fontes"]


def _limpar_cabecalho(texto: str) -> str:
    texto = re.sub(r"[*_`]+", "", texto)
    texto = re.sub(r"(?<=[A-Za-zÀ-ú])\d+$", "", texto.strip())  # nota de rodapé colada no título
    return " ".join(texto.split())


def _quebrar(paragrafo: str) -> list[str]:
    """Parágrafos longos viram pedaços de até CHUNK_SIZE, cortando entre frases."""
    if len(paragrafo) <= CHUNK_SIZE:
        return [paragrafo]
    pedacos, atual = [], ""
    for frase in _RE_FRASES.split(paragrafo):
        while len(frase) > CHUNK_SIZE:  # frase sem pontuação (tabelas, listas coladas)
            pedacos.append(frase[:CHUNK_SIZE])
            frase = frase[CHUNK_SIZE:]
        if atual and len(atual) + 1 + len(frase) > CHUNK_SIZE:
            pedacos.append(atual)
            atual = frase
        else:
            atual = f"{atual} {frase}".strip()
    if atual:
        pedacos.append(atual)
    return pedacos


def fatiar_markdown(texto: str) -> list[tuple[str, str]]:
    """[(seção, trecho)] na ordem do documento. Para na seção de referências bibliográficas."""
    texto = _RE_PAGINA.sub("\n", texto.replace("\r\n", "\n"))
    caminho: list[tuple[int, str]] = []
    blocos: list[tuple[str, str]] = []
    paragrafo: list[str] = []

    def secao_atual() -> str:
        # O título do documento (h1) já vem no campo `titulo`; a seção usa os níveis abaixo.
        partes = [t for nivel, t in caminho if nivel > 1] or [t for _, t in caminho[:1]]
        return " › ".join(partes) or "Início"

    def fechar_paragrafo():
        if paragrafo:
            blocos.append((secao_atual(), " ".join(" ".join(paragrafo).split())))
            paragrafo.clear()

    for linha in texto.split("\n"):
        cab = _RE_CABECALHO.match(linha.strip())
        if cab:
            fechar_paragrafo()
            nivel, titulo = len(cab[1]), _limpar_cabecalho(cab[2])
            if _RE_REFERENCIAS.match(titulo):
                break
            caminho = [(n, t) for n, t in caminho if n < nivel] + [(nivel, titulo)]
        elif linha.strip():
            paragrafo.append(linha.strip())
        else:
            fechar_paragrafo()
    fechar_paragrafo()

    # Junta parágrafos curtos da mesma seção até o tamanho do chunk.
    trechos: list[tuple[str, str]] = []
    for secao, bloco in blocos:
        for pedaco in _quebrar(bloco):
            if trechos and trechos[-1][0] == secao and len(trechos[-1][1]) + 1 + len(pedaco) <= CHUNK_SIZE:
                trechos[-1] = (secao, f"{trechos[-1][1]} {pedaco}")
            else:
                trechos.append((secao, pedaco))
    return [(s, t) for s, t in trechos if len(t) >= MIN_CHUNK]


def ler_corpus(corpus_dir: Path = CORPUS_DIR, manifesto: Path = MANIFESTO) -> tuple[str, list[Trecho]]:
    """(versão, trechos). Falha se houver Markdown sem entrada no manifesto ou fonte sem limitação."""
    fontes = carregar_manifesto(manifesto)
    arquivos = sorted(corpus_dir.glob("*.md"))
    sem_manifesto = [a.name for a in arquivos if a.name not in fontes]
    if sem_manifesto:
        raise ValueError(f"Markdown sem entrada em fontes.json: {', '.join(sem_manifesto)}")
    ausentes = sorted(set(fontes) - {a.name for a in arquivos})
    if ausentes:
        raise ValueError(f"fontes.json cita arquivos que não existem: {', '.join(ausentes)}")

    resumo = hashlib.sha256(manifesto.read_bytes())
    trechos: list[Trecho] = []
    for arquivo in arquivos:
        fonte = fontes[arquivo.name]
        if not fonte.get("limitacao", "").strip():
            raise ValueError(f"{arquivo.name}: fonte sem limitação de uso")
        conteudo = arquivo.read_bytes()
        resumo.update(arquivo.name.encode() + conteudo)
        for i, (secao, texto) in enumerate(fatiar_markdown(conteudo.decode("utf-8"))):
            trechos.append(Trecho(f"{fonte['id']}:{i:04d}", texto, fonte["id"], fonte["titulo"], secao,
                                  fonte["limitacao"], arquivo.name))
    return resumo.hexdigest()[:12], trechos


# --------------------------------------------------------------------------- ponteiro do índice ativo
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

    def ativar(self, colecao: str) -> None:
        atual = self.ler()
        novo = {"ativa": colecao, "anterior": atual.get("ativa"), "ativado_em": datetime.now(UTC).isoformat()}
        if atual.get("ativa") == colecao:
            novo["anterior"] = atual.get("anterior")
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_suffix(".tmp")
        temporario.write_text(json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8")
        temporario.replace(self.caminho)  # troca atômica

    def reverter(self) -> str:
        atual = self.ler()
        if not atual.get("anterior"):
            raise ValueError("não há índice anterior para reverter")
        self.caminho.write_text(json.dumps({
            "ativa": atual["anterior"], "anterior": atual.get("ativa"),
            "ativado_em": datetime.now(UTC).isoformat(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return atual["anterior"]


@dataclass
class PonteiroPostgres:
    """Ponteiro do índice ativo na tabela `indices_referencia` (§2, D11): sem arquivo local, igual em todas as instâncias.

    Mesma interface do `Ponteiro` em arquivo. As trocas rodam numa transação sob trava consultiva; o banco garante
    no máximo uma coleção `ativa` e uma `anterior`.
    """

    def _consultar(self, conexao) -> dict:
        linhas = {estado: (colecao, ativado) for colecao, estado, ativado in conexao.execute(
            "SELECT colecao, estado, ativado_em FROM indices_referencia WHERE estado IN ('ativa', 'anterior')")}
        if "ativa" not in linhas:
            return {}
        return {"ativa": linhas["ativa"][0], "anterior": linhas.get("anterior", (None,))[0],
                "ativado_em": linhas["ativa"][1].isoformat()}

    def ler(self) -> dict:
        with conectar() as c:
            return self._consultar(c)

    def ativa(self) -> str | None:
        return self.ler().get("ativa")

    def ativar(self, colecao: str) -> None:
        with conectar() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtext('indices_referencia'))")
            atual = self._consultar(c)
            if atual.get("ativa") == colecao:
                return
            c.execute("UPDATE indices_referencia SET estado = 'inativa' WHERE estado = 'anterior'")
            c.execute("UPDATE indices_referencia SET estado = 'anterior' WHERE estado = 'ativa'")
            c.execute(
                "INSERT INTO indices_referencia (colecao, estado) VALUES (%s, 'ativa')"
                " ON CONFLICT (colecao) DO UPDATE SET estado = 'ativa', ativado_em = now()", (colecao,))

    def reverter(self) -> str:
        with conectar() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtext('indices_referencia'))")
            atual = self._consultar(c)
            if not atual.get("anterior"):
                raise ValueError("não há índice anterior para reverter")
            c.execute("UPDATE indices_referencia SET estado = 'inativa' WHERE estado = 'ativa'")
            c.execute("UPDATE indices_referencia SET estado = 'ativa', ativado_em = now() WHERE colecao = %s",
                      (atual["anterior"],))
            c.execute("UPDATE indices_referencia SET estado = 'anterior' WHERE colecao = %s", (atual["ativa"],))
            return atual["anterior"]


def ponteiro_padrao() -> "Ponteiro | PonteiroPostgres":
    """PostgreSQL por padrão; `EQ_PONTEIRO_INDICE=arquivo` mantém o arquivo local (só desenvolvimento sem banco)."""
    if os.getenv("EQ_PONTEIRO_INDICE") == "arquivo":
        return Ponteiro()
    return PonteiroPostgres()


# --------------------------------------------------------------------------- construção e validação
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
        try:
            self.cliente.delete_collection(nome)
        except Exception:  # noqa: BLE001 - não existia
            pass
        colecao = self.cliente.create_collection(nome, metadata={"hnsw:space": "cosine", "versao": versao})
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
            colecao = self.cliente.get_collection(nome)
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


# --------------------------------------------------------------------------- leitura (porta Referencias)
class IndiceReferencias:
    """Implementação da porta `Referencias` sobre o índice ativo."""

    def __init__(self, cliente: chromadb.ClientAPI, embed: Embedder, ponteiro: Ponteiro | None = None,
                 min_score: float = MIN_SCORE):
        self.cliente, self.embed = cliente, embed
        self.ponteiro = ponteiro or ponteiro_padrao()
        self.min_score = min_score

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[StatusLeitura, list[TrechoReferencia]]:
        nome = self.ponteiro.ativa()
        if not nome or not pergunta.strip():
            return ("indisponivel" if not nome else "sem_resultados"), []
        try:
            colecao = self.cliente.get_collection(nome)
            r = colecao.query(query_embeddings=self.embed([pergunta]), n_results=limite,
                              include=["documents", "metadatas", "distances"])
        except Exception:  # noqa: BLE001
            return "indisponivel", []
        trechos = [
            TrechoReferencia(id=id_, texto=doc, fonte_id=meta["fonte_id"], titulo=meta["titulo"],
                             secao=meta["secao"], limitacao=meta["limitacao"],
                             versao_corpus=meta["versao"], score=round(1 - dist, 3))
            for id_, doc, meta, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
            if 1 - dist >= self.min_score
        ]
        return ("ok" if trechos else "sem_resultados"), trechos


def cliente_padrao() -> chromadb.ClientAPI:
    from equilibrium.bordas.chroma.cliente import criar_cliente

    return criar_cliente(CHROMA_DIR)


def _main(argv: list[str]) -> int:
    comando = argv[0] if argv else "status"
    ponteiro = ponteiro_padrao()
    if comando == "status":
        print(json.dumps(ponteiro.ler() or {"ativa": None}, ensure_ascii=False, indent=2))
        return 0
    if comando == "reverter":
        print(f"Índice ativo agora: {ponteiro.reverter()}")
        return 0

    from equilibrium.integracoes.armazenamento import embed

    cliente = cliente_padrao()
    if comando == "construir":
        nome, problemas = Indexador(cliente, embed, ponteiro).construir_validar_ativar()
        if problemas:
            print(f"{nome} construído, mas NÃO ativado:")
            for p in problemas:
                print(f"- {p}")
            return 1
        print(f"{nome} validado e ativo (anterior: {ponteiro.ler().get('anterior')}).")
        return 0
    if comando == "buscar" and len(argv) > 1:
        status, trechos = IndiceReferencias(cliente, embed, ponteiro).buscar(" ".join(argv[1:]))
        print(f"status: {status}")
        for t in trechos:
            print(f"\n[{t.score:.2f}] {t.titulo} · {t.secao}\n{t.texto}\nLimitação: {t.limitacao}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
