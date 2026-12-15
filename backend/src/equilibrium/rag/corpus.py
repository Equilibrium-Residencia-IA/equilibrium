from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from equilibrium.config import PROJETO_DIR

CORPUS_DIR = PROJETO_DIR / "rag" / "docs"
MANIFESTO = PROJETO_DIR / "rag" / "fontes.json"

# O modelo de embedding trunca em ~128 tokens (~500 caracteres em português).
CHUNK_SIZE = 500
MIN_CHUNK = 80

_RE_PAGINA = re.compile(r"<!--.*?-->", re.S)  # marcadores de página e de figura da conversão
_RE_CABECALHO = re.compile(r"^(#{1,6})\s+(.*)$")
_RE_REFERENCIAS = re.compile(r"^(refer[eê]ncias( bibliogr[aá]ficas)?|references|bibliografia)$", re.I)
_RE_FRASES = re.compile(r"(?<=[.!?;])\s+")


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
