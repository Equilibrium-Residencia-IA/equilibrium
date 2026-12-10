#!/usr/bin/env python3
"""
rag_md_pipeline.py — Pipeline genérico de RAG para arquivos Markdown.

Técnicas aplicadas (as de maior ganho por esforço):
  1. Limpeza + parsing estrutural do Markdown (front matter, títulos, código, tabelas, listas)
  2. Chunking pela estrutura: seção → blocos; nunca corta código, tabela ou lista no meio
  3. Ajuste de tamanho: junta seções minúsculas, subdivide as grandes, overlap só em cortes "artificiais"
  4. Enriquecimento: metadados + caminho da seção (breadcrumb) no texto indexado
  5. Contextual retrieval opcional (Claude + prompt caching), com cache em disco
  6. Busca híbrida: embeddings densos + BM25, fundidos com Reciprocal Rank Fusion (RRF)
  7. Reranking opcional com cross-encoder (busca em duas etapas)
  8. Small-to-big: busca no chunk, devolve a seção inteira (parent) se pedido
  9. Avaliação: recall@k e MRR a partir de um golden set em JSONL

Instalação (mínima → completa):
  pip install numpy                         # obrigatório
  pip install sentence-transformers         # embeddings e reranker reais
  pip install anthropic                     # contextual retrieval com Claude (requer ANTHROPIC_API_KEY)
  pip install transformers torch accelerate # ou: contextual retrieval grátis com modelo do Hugging Face
  (ou instale o Ollama)                     # ou: contextual retrieval grátis via Ollama
  pip install tiktoken pyyaml               # opcionais: contagem de tokens e front matter completos

Uso:
  python rag_md_pipeline.py build  --docs ./docs --index ./rag_index [--contextual]
  python rag_md_pipeline.py build  --docs ./docs --index ./rag_index --contextual --context-backend hf
  python rag_md_pipeline.py build  --docs ./docs --index ./rag_index --contextual --context-backend ollama
  python rag_md_pipeline.py search --index ./rag_index "minha pergunta" [--k 5] [--rerank] [--parent]
  python rag_md_pipeline.py eval   --index ./rag_index --golden golden.jsonl [--rerank]
  python rag_md_pipeline.py inspect --docs ./docs --file guia.md     # mostra os chunks de um arquivo
  python rag_md_pipeline.py inspect --docs ./docs --file guia.md --semantic   # idem, com corte semântico
  python rag_md_pipeline.py export --index ./rag_index --out chunks.json [--no-parent] [--vectors]
  python rag_md_pipeline.py build  --docs ./docs --index ./rag_index --export chunks.json   # indexa e exporta
  python rag_md_pipeline.py build  --docs ./docs --index ./rag_index --store chroma   # vetores no ChromaDB

  Use --embedder hash para testar tudo offline, sem baixar modelos.

Formato do golden set (uma pergunta por linha):
  {"question": "Qual o prazo de reembolso?", "expected": ["reembolso.md", "Prazo"]}
  Um resultado conta como acerto se TODAS as strings de "expected" aparecerem
  (sem diferenciar maiúsculas) em: caminho do arquivo + caminho da seção + texto do chunk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np


# =============================================================================
# Configuração
# =============================================================================

@dataclass
class Config:
    # Chunking
    min_tokens: int = 80            # seções menores que isso são unidas à vizinha
    max_tokens: int = 450           # tamanho máximo de um chunk (sem contar o cabeçalho)
    overlap_ratio: float = 0.15     # overlap aplicado só quando um corte cai no meio de uma seção
    semantic: bool = False          # chunking semântico dentro de seções maiores que max_tokens
    semantic_percentile: float = 85 # corta nas maiores mudanças de assunto (top 15% das distâncias)
    semantic_window: int = 1        # frases extras de cada lado da fronteira na comparação (1 = 2 frases por lado)
    # Embeddings
    embedder: str = "st"            # "st" (sentence-transformers) ou "hash" (offline, para testes)
    embed_model: str = "intfloat/multilingual-e5-base"
    query_prefix: str = "query: "   # prefixos exigidos pela família E5; deixe vazio para outros modelos
    passage_prefix: str = "passage: "
    embed_dims: int | None = None   # truncamento Matryoshka: só use se o modelo for treinado com MRL
    model_max_tokens: int | None = None  # limite do modelo de embedding; None = lido do próprio modelo
    context_reserve: int = 72       # tokens reservados para o contexto gerado (--contextual)
    tokenizer: str = ""             # preenchido no build: tokenizer usado para medir os chunks
    # Busca
    candidates: int = 100           # quantos candidatos cada busca da etapa 1 devolve
    vector_store: str = "numpy"     # onde guardar os vetores: "numpy" (vectors.npy) ou "chroma" (ChromaDB)
    chroma_collection: str = "rag_md"  # nome da coleção no ChromaDB (só com vector_store="chroma")
    rrf_k: int = 60
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_candidates: int = 50     # quantos candidatos fundidos vão para o cross-encoder
    # Contextual retrieval
    context_backend: str = "anthropic"   # "anthropic" (pago), "hf" ou "ollama" (grátis, locais)
    context_model: str | None = None     # None = padrão do backend (ver DEFAULT_CONTEXT_MODELS)
    context_max_doc_chars: int = 120_000  # Claude: quanto do documento enviar
    local_max_doc_chars: int = 12_000     # hf/ollama: quanto do documento enviar (processado 1x por arquivo)
    context_max_new_tokens: int = 80      # tamanho máximo da frase de contexto gerada
    context_min_tokens: int = 25          # chunks menores que isso não recebem contexto gerado
    context_int8: bool = False            # DESATIVADO: a quantização int8 do torch degradava o modelo
    cpu_threads: int | None = None        # hf na CPU: nº de threads (None = padrão do torch)
    ollama_url: str = "http://localhost:11434"
    # Arquivos
    glob: str = "**/*.md"
    ignore_dirs: tuple = (".git", "node_modules", ".venv", "venv", "__pycache__", "site-packages")


# =============================================================================
# Utilidades de texto
# =============================================================================

# Contagem de tokens. O ideal é contar com o tokenizer DO MODELO DE EMBEDDING, porque é ele que
# tem o limite (ex.: 512 no multilingual-e5-base). configure_tokenizer() troca o contador no build.
# Sem modelo (embedder "hash"), usa tiktoken se der, senão a estimativa por palavras.
_WORD = re.compile(r"\S+")
TOKENIZER_NAME = "estimativa por palavras (×1,3)"


def _estimate_tokens(text: str) -> int:
    return int(len(_WORD.findall(text)) * 1.3) + 1


_count = _estimate_tokens
try:
    import tiktoken

    _ENC = tiktoken.get_encoding("cl100k_base")
    _count = lambda text: len(_ENC.encode(text, disallowed_special=()))  # noqa: E731
    TOKENIZER_NAME = "tiktoken cl100k_base"
except Exception:
    pass


def n_tokens(text: str) -> int:
    return _count(text)


def set_token_counter(fn, name: str):
    global _count, TOKENIZER_NAME
    _count, TOKENIZER_NAME = fn, name


_SENT_SPLIT = re.compile(r"(?<=[.!?…:;])\s+(?=[\"“'(\[]?[A-ZÁÉÍÓÚÂÊÔÃÕÀÇ0-9])")


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(text.strip())]
    return [p for p in parts if p]


def short_hash(*parts: str, n: int = 12) -> str:
    h = hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()
    return h[:n]


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


# =============================================================================
# 1. Limpeza e parsing do Markdown
# =============================================================================

_FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n", re.S)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^(\s*)(```+|~~~+)")
_LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")  # aceita |-|-| e |---|---|
_CAPTION = re.compile(r"^\s*[*_]*\s*(tabela|table|quadro|tab\.)\s*\d+", re.I)
_BR = re.compile(r"<br\s*/?>", re.I)
_IMAGE_ONLY = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")


def parse_front_matter(text: str) -> tuple[dict, str]:
    m = _FRONT_MATTER.match(text)
    if not m:
        return {}, text
    raw, body = m.group(1), text[m.end():]
    try:
        import yaml

        meta = yaml.safe_load(raw) or {}
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
        for line in raw.splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip("\"'")
    return {str(k): v for k, v in meta.items()}, body


def clean_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    text = _HTML_COMMENT.sub("", text)
    text = _BR.sub(" ", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


@dataclass
class Block:
    kind: str  # "paragraph" | "code" | "table" | "list"
    text: str
    caption: str = ""  # tabelas: legenda ("Tabela 1. …"), repetida em cada parte


@dataclass
class Section:
    path: list[str]  # títulos do H1 até este nível
    level: int       # 0 = conteúdo antes do primeiro título
    blocks: list[Block] = field(default_factory=list)

    def heading_line(self) -> str:
        return f"{'#' * self.level} {self.path[-1]}" if self.level and self.path else ""

    def full_text(self) -> str:
        parts = [self.heading_line()] if self.level else []
        parts += [b.text for b in self.blocks]
        return "\n\n".join(p for p in parts if p).strip()

    def tokens(self) -> int:
        return sum(n_tokens(b.text) for b in self.blocks)


def parse_sections(body: str) -> list[Section]:
    """Máquina de estados simples: separa títulos, código, tabelas, listas e parágrafos."""
    lines = body.split("\n")
    sections = [Section(path=[], level=0)]
    stack: list[tuple[int, str]] = []
    para: list[str] = []
    i = 0

    def flush_para():
        if para:
            text = "\n".join(para).strip()
            if text and not _IMAGE_ONLY.match(text):
                sections[-1].blocks.append(Block("paragraph", text))
            para.clear()

    while i < len(lines):
        line = lines[i]

        # Código cercado: tudo até a cerca de fechamento é um bloco só (títulos dentro dele são ignorados)
        fence = _FENCE.match(line)
        if fence:
            flush_para()
            marker = fence.group(2)
            buf = [line]
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(marker[:3]):
                buf.append(lines[i])
                i += 1
            if i < len(lines):
                buf.append(lines[i])
            sections[-1].blocks.append(Block("code", "\n".join(buf)))
            i += 1
            continue

        # Título: abre uma nova seção com o caminho hierárquico
        h = _HEADING.match(line)
        if h:
            flush_para()
            level = len(h.group(1))
            title = re.sub(r"\*\*|__|\*|`", "", h.group(2))  # "# **Resumo**" → "Resumo"
            title = re.sub(r"\\([\\`*_{}\[\]()#+\-.!&|])", r"\1", title).strip()  # "\&" → "&"
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            sections.append(Section(path=[t for _, t in stack], level=level))
            i += 1
            continue

        # Tabela: linha com | seguida de linha separadora
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush_para()
            buf = [line, lines[i + 1]]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                buf.append(lines[i])
                i += 1
            # Legenda logo antes da tabela ("Tabela 2. Cargas fatoriais…"): fica presa à tabela
            caption = ""
            blocks = sections[-1].blocks
            if blocks and blocks[-1].kind == "paragraph" and _CAPTION.match(blocks[-1].text) \
                    and len(blocks[-1].text) < 400:
                caption = blocks.pop().text
            table = "\n".join(buf)
            blocks.append(Block("table", f"{caption}\n\n{table}" if caption else table, caption))
            continue

        # Lista: itens + linhas indentadas/continuações; a frase de introdução (parágrafo anterior) fica junto
        if _LIST_ITEM.match(line):
            intro = para[:] if para else []
            para.clear()
            buf = intro + [line]
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if _LIST_ITEM.match(nxt) or (nxt.startswith(("  ", "    ")) and nxt.strip()):
                    buf.append(nxt)
                    i += 1
                elif not nxt.strip() and i + 1 < len(lines) and (
                    _LIST_ITEM.match(lines[i + 1]) or lines[i + 1].startswith("  ")
                ):
                    buf.append("")
                    i += 1
                else:
                    break
            sections[-1].blocks.append(Block("list", "\n".join(buf).strip()))
            continue

        if not line.strip():
            flush_para()
        else:
            para.append(line)
        i += 1

    flush_para()
    return [s for s in sections if s.blocks or s.level]


# =============================================================================
# 2–3. Chunking estrutural com ajuste de tamanho e overlap
# =============================================================================

@dataclass
class Chunk:
    id: str
    doc_path: str
    doc_title: str
    section_path: list[str]
    text: str              # texto original, usado para citação
    parent_id: str         # seção de origem (small-to-big)
    position: int          # ordem do chunk no documento
    context: str = ""      # contexto gerado por LLM (contextual retrieval)
    metadata: dict = field(default_factory=dict)

    def breadcrumb(self) -> str:
        return " › ".join([self.doc_title, *self.section_path])

    def index_text(self) -> str:
        """Texto que vai para o embedding e para o BM25: cabeçalho + contexto + chunk."""
        head = self.breadcrumb()
        ctx = f"\n{self.context}" if self.context else ""
        return f"{head}{ctx}\n\n{self.text}"

    def match_text(self) -> str:
        return f"{self.doc_path}\n{self.breadcrumb()}\n{self.text}".lower()


def _split_words(text: str, max_tokens: int) -> list[str]:
    out, cur, cur_t = [], [], 0
    for w in text.split():
        t = n_tokens(w)
        if cur and cur_t + t > max_tokens:
            out.append(" ".join(cur))
            cur, cur_t = [], 0
        cur.append(w)
        cur_t += t
    if cur:
        out.append(" ".join(cur))
    return out


def _pack(units: list[str], max_tokens: int, joiner: str) -> list[str]:
    out, cur, cur_t = [], [], 0
    for u in units:
        t = n_tokens(u)
        if cur and cur_t + t > max_tokens:
            out.append(joiner.join(cur))
            cur, cur_t = [], 0
        cur.append(u)
        cur_t += t
    if cur:
        out.append(joiner.join(cur))
    return out


def split_block(block: Block, max_tokens: int) -> list[Block]:
    """Subdivide um bloco grande demais respeitando o tipo dele."""
    if n_tokens(block.text) <= max_tokens:
        return [block]

    if block.kind == "code":
        lines = block.text.split("\n")
        opener, body = lines[0], lines[1:]
        closer = body.pop() if body and _FENCE.match(body[-1]) else opener.strip()[:3]
        groups = _pack(body, max_tokens - 4, "\n")
        return [Block("code", f"{opener}\n{g}\n{closer}") for g in groups]

    if block.kind == "table":
        body = block.text[len(block.caption):].strip() if block.caption else block.text
        lines = body.split("\n")
        header, rows = lines[:2], lines[2:]
        head = (block.caption + "\n\n" if block.caption else "") + "\n".join(header)
        budget = max_tokens - n_tokens(head)
        groups = _pack(rows, max(budget, 20), "\n")
        return [Block("table", f"{head}\n{g}", block.caption) for g in groups]

    if block.kind == "list":
        items, cur = [], []
        for line in block.text.split("\n"):
            if _LIST_ITEM.match(line) and not line.startswith(" ") and cur:
                items.append("\n".join(cur))
                cur = []
            cur.append(line)
        if cur:
            items.append("\n".join(cur))
        pieces = []
        for g in _pack(items, max_tokens, "\n"):
            if n_tokens(g) > max_tokens:
                pieces += [Block("list", p) for p in _split_words(g, max_tokens)]
            else:
                pieces.append(Block("list", g))
        return pieces

    # parágrafo: por frases; frase gigante → por palavras
    units = []
    for s in split_sentences(block.text):
        units += _split_words(s, max_tokens) if n_tokens(s) > max_tokens else [s]
    return [Block("paragraph", g) for g in _pack(units, max_tokens, " ")]


def _overlap_tail(prev: list[Block], budget: int) -> str:
    """Fim do chunk anterior para repetir no próximo (só texto corrido)."""
    if not prev or prev[-1].kind not in ("paragraph", "list") or budget <= 0:
        return ""
    sents = split_sentences(prev[-1].text)
    out, t = [], 0
    for s in reversed(sents):
        st = n_tokens(s)
        if out and t + st > budget:
            break
        out.insert(0, s)
        t += st
    if not out or t > budget * 2:
        return ""
    return " ".join(out)


def _common_prefix(paths: list[list[str]]) -> list[str]:
    out = []
    for parts in zip(*paths):
        if all(p == parts[0] for p in parts):
            out.append(parts[0])
        else:
            break
    return out


def merge_small_sections(sections: list[Section], min_tokens: int, max_tokens: int) -> list[Section]:
    """Agrupa seções vizinhas pequenas (ex.: um título com uma linha) num único chunk.
    O grupo recebe como caminho o prefixo comum dos títulos, e cada título vira texto no corpo."""
    groups: list[list[Section]] = []
    for s in sections:
        if groups:
            g = groups[-1]
            g_tokens = sum(x.tokens() for x in g)
            if g_tokens + s.tokens() <= max_tokens and (g_tokens < min_tokens or s.tokens() < min_tokens):
                g.append(s)
                continue
        groups.append([s])

    merged: list[Section] = []
    for g in groups:
        if len(g) == 1:
            merged.append(g[0])
            continue
        path = _common_prefix([x.path for x in g])
        blocks: list[Block] = []
        for x in g:
            if x.level and x.path != path:
                blocks.append(Block("paragraph", x.heading_line()))
            blocks += x.blocks
        merged.append(Section(path=path, level=len(path), blocks=blocks))
    return [s for s in merged if s.blocks]


def size_groups(blocks: list[Block], cfg: Config) -> tuple[list[list[Block]], list[bool]]:
    """Agrupa blocos em sequência até o limite de tokens. Todo corte aqui é 'por tamanho'."""
    pieces = [p for b in blocks for p in split_block(b, cfg.max_tokens)]
    groups: list[list[Block]] = []
    cur, cur_t = [], 0
    for p in pieces:
        t = n_tokens(p.text)
        if cur and cur_t + t > cfg.max_tokens:
            groups.append(cur)
            cur, cur_t = [], 0
        cur.append(p)
        cur_t += t
    if cur:
        groups.append(cur)
    return groups, [True] * len(groups)


def semantic_groups(blocks: list[Block], cfg: Config, embedder) -> tuple[list[list[Block]], list[bool]]:
    """Chunking semântico dentro de uma seção grande.

    1. Quebra os parágrafos em frases (tabelas, listas e código continuam inteiros).
    2. Em cada fronteira entre frases, gera um embedding das frases antes e outro das frases depois.
    3. Mede a distância (1 - cosseno) entre os dois lados.
    4. Corta onde a distância é das maiores da seção (acima do percentil configurado),
       respeitando min_tokens e max_tokens.
    """
    units: list[tuple[Block, int]] = []  # (bloco, id do parágrafo de origem)
    for pid, b in enumerate(blocks):
        if b.kind == "paragraph":
            for s in split_sentences(b.text):
                for piece in (_split_words(s, cfg.max_tokens) if n_tokens(s) > cfg.max_tokens else [s]):
                    units.append((Block("paragraph", piece), pid))
        else:
            units += [(p, pid) for p in split_block(b, cfg.max_tokens)]
    if len(units) < 3:
        return size_groups(blocks, cfg)

    # Para cada fronteira i (entre a frase i e a i+1): compara o bloco de frases ANTES
    # (i-w … i) com o bloco DEPOIS (i+1 … i+1+w). Pico de distância = mudança de assunto.
    w = cfg.semantic_window
    texts = [u.text for u, _ in units]
    left = [" ".join(texts[max(0, i - w): i + 1]) for i in range(len(units) - 1)]
    right = [" ".join(texts[i + 1: i + 2 + w]) for i in range(len(units) - 1)]
    vecs = embedder.encode(left + right, is_query=False)
    lv, rv = vecs[: len(left)], vecs[len(left):]
    dist = 1.0 - np.sum(lv * rv, axis=1)
    threshold = float(np.percentile(dist, cfg.semantic_percentile))
    breaks = {i for i, d in enumerate(dist) if d >= threshold and d > 0}

    raw_groups: list[list[tuple[Block, int]]] = []
    by_size: list[bool] = []
    cur: list[tuple[Block, int]] = []
    cur_t, next_by_size = 0, False
    for i, (u, pid) in enumerate(units):
        t = n_tokens(u.text)
        if cur and cur_t + t > cfg.max_tokens:           # corte forçado pelo tamanho
            raw_groups.append(cur); by_size.append(next_by_size)
            cur, cur_t, next_by_size = [], 0, True
        cur.append((u, pid))
        cur_t += t
        if i in breaks and cur_t >= cfg.min_tokens:      # corte semântico: o assunto mudou
            raw_groups.append(cur); by_size.append(next_by_size)
            cur, cur_t, next_by_size = [], 0, False
    if cur:
        tail_t = sum(n_tokens(u.text) for u, _ in cur)
        prev_t = sum(n_tokens(u.text) for u, _ in raw_groups[-1]) if raw_groups else 0
        if raw_groups and tail_t < cfg.min_tokens and prev_t + tail_t <= cfg.max_tokens:
            raw_groups[-1] += cur  # sobra pequena no fim da seção: junta com o anterior
        else:
            raw_groups.append(cur); by_size.append(next_by_size)

    # Junta de volta as frases que vieram do mesmo parágrafo
    groups: list[list[Block]] = []
    for g in raw_groups:
        merged: list[Block] = []
        last_pid = None
        for u, pid in g:
            if merged and u.kind == "paragraph" and merged[-1].kind == "paragraph" and pid == last_pid:
                merged[-1] = Block("paragraph", merged[-1].text + " " + u.text)
            else:
                merged.append(u)
            last_pid = pid
        groups.append(merged)
    return groups, by_size


def chunk_document(path: Path, root: Path, cfg: Config, embedder=None, limit: int | None = None,
                   reserve_context: bool = False) -> tuple[list[Chunk], dict[str, dict]]:
    """limit: limite de tokens do modelo de embedding (ex.: 512). Se dado, cada chunk é dimensionado
    para que prefixo + caminho de títulos (+ reserva para o contexto gerado) + texto caibam nele."""
    from dataclasses import replace

    raw = path.read_text(encoding="utf-8", errors="replace")
    meta, body = parse_front_matter(raw)
    body = clean_markdown(body)
    sections = parse_sections(body)

    rel = str(path.relative_to(root)).replace("\\", "/")
    h1 = next((s.path[0] for s in sections if s.level == 1 and s.path), None)
    title = str(meta.get("title") or h1 or path.stem.replace("-", " ").replace("_", " ").strip())

    sections = merge_small_sections(sections, cfg.min_tokens, cfg.max_tokens)
    chunks: list[Chunk] = []
    parents: dict[str, dict] = {}
    doc_meta = {k: v for k, v in meta.items() if isinstance(v, (str, int, float, bool, list))}

    for sec in sections:
        sec_path = sec.path[1:] if sec.path and sec.path[0] == title else sec.path
        parent_id = short_hash(rel, "/".join(sec.path), str(len(parents)))
        parents[parent_id] = {"doc_path": rel, "section_path": sec_path, "text": sec.full_text()}

        budget = cfg.max_tokens
        if limit:  # desconta o que vai junto com o texto no embedding
            head = " › ".join([title, *sec_path]) + "\n\n"
            overhead = 2 + n_tokens(cfg.passage_prefix) + n_tokens(head) + 4  # especiais + folga
            if reserve_context:
                overhead += cfg.context_reserve
            budget = max(48, min(cfg.max_tokens, limit - overhead))
        scfg = replace(cfg, max_tokens=budget, min_tokens=min(cfg.min_tokens, budget // 2))

        if embedder is not None and sec.tokens() > budget:
            groups, by_size = semantic_groups(sec.blocks, scfg, embedder)
        else:
            groups, by_size = size_groups(sec.blocks, scfg)

        for gi, group in enumerate(groups):
            text = "\n\n".join(b.text for b in group)
            if gi > 0 and by_size[gi]:  # corte por tamanho no meio da seção → overlap
                tail = _overlap_tail(groups[gi - 1], int(budget * cfg.overlap_ratio))
                if tail and not text.startswith(tail) and n_tokens(f"{tail}\n\n{text}") <= budget:
                    text = f"{tail}\n\n{text}"
            pos = len(chunks)
            chunks.append(Chunk(
                id=short_hash(rel, str(pos), text[:200]),
                doc_path=rel, doc_title=title, section_path=sec_path,
                text=text.strip(), parent_id=parent_id, position=pos,
                metadata={**doc_meta, "kinds": sorted({b.kind for b in group})},
            ))
    return chunks, parents


def iter_markdown_files(root: Path, cfg: Config):
    for p in sorted(root.glob(cfg.glob)):
        if p.is_file() and not any(part in cfg.ignore_dirs for part in p.relative_to(root).parts):
            yield p


def _norm_name(s: str) -> str:
    """Normaliza um nome de arquivo para comparação: acentos (NFC), maiúsculas, espaços, barras, .md."""
    s = unicodedata.normalize("NFC", s).casefold().replace("\\", "/").strip().strip("\"'")
    s = re.sub(r"\s+", " ", s)
    return s[:-3] if s.endswith(".md") else s


def resolve_doc(root: Path, name: str, cfg: Config) -> Path:
    """Acha um .md pelo nome, tolerando subpastas, maiúsculas, acentos em NFD e o prefixo da pasta."""
    direct = root / name
    if direct.is_file():
        return direct
    target = _norm_name(name)
    root_prefix = _norm_name(root.name) + "/"
    if target.startswith(root_prefix):  # usuário passou "docs_teste/arquivo.md"
        target = target[len(root_prefix):]
    files = list(iter_markdown_files(root, cfg))
    rel = {p: _norm_name(str(p.relative_to(root))) for p in files}
    exact = [p for p, r in rel.items() if r == target or r.rsplit("/", 1)[-1] == target]
    if len(exact) == 1:
        return exact[0]
    import difflib

    names = {r: p for p, r in rel.items()}
    close = difflib.get_close_matches(target, list(names), n=8, cutoff=0.4) if not exact else [rel[p] for p in exact]
    msg = [f"Arquivo não encontrado em '{root}': {name}"]
    if len(exact) > 1:
        msg.append("Há mais de um arquivo com esse nome; passe o caminho com a subpasta:")
    elif close:
        msg.append("Você quis dizer um destes? (use o texto entre aspas no --file)")
    else:
        msg.append(f"Nenhum nome parecido. A pasta tem {len(files)} arquivo(s) .md, por exemplo:")
        close = [rel[p] for p in files[:8]]
    for r in close:
        msg.append(f'  "{names[r].relative_to(root)}"')
    sys.exit("\n".join(msg))


# =============================================================================
# 5. Contextual retrieval (opcional)
# =============================================================================

CONTEXT_INSTRUCTIONS = (
    "Você vai receber um documento e um trecho desse documento. Escreva UMA frase curta dizendo "
    "de qual documento e de qual parte o trecho faz parte e qual é o assunto do trecho. "
    "A frase serve para ajudar a encontrar o trecho numa busca. Escreva no idioma do documento, "
    "em texto corrido, sem títulos, sem listas e sem introdução.\n"
    "Exemplo: Trecho da seção de Método do artigo sobre a validação da Escala X, que descreve a "
    "amostra de 300 estudantes universitários."
)
CONTEXT_CACHE_VERSION = "v2"  # mude para invalidar contextos gerados por versões anteriores

_PREAMBLE = re.compile(
    r"^\s*(aqui (está|estão)|segue[m]?|claro|certamente|com certeza|resposta|contexto|"
    r"here (is|are)|sure|certainly|context)\b[^:\n]*:\s*", re.I)
_GARBAGE = re.compile(r"<trecho>|<documento>|\[insert|```|<\w+[^>]*>"
                      r"|escala x\b|300 estudantes", re.I)  # tags, código, ou cópia do exemplo do prompt


def clean_context(text: str) -> str:
    """Normaliza a resposta do modelo: tira markdown e preâmbulo, fica com até 2 frases.
    Respostas que parecem lixo (tags, código, prompt ecoado) viram vazio."""
    if not text or _GARBAGE.search(text):
        return ""
    t = re.sub(r"[*_#`>|]+", " ", text)                    # markdown
    t = re.sub(r"(?m)^\s*(?:[-•]|\d+[.)])\s+", " ", t)      # marcadores de lista
    t = _PREAMBLE.sub("", t.strip())
    t = re.sub(r"(?<=[.!?])\s+\d+[.)]\s+", " ", t)           # numeração no meio do texto ("… 2. …")
    t = " ".join(t.split())
    sents = [x for x in re.split(r"(?<=[.!?])\s+", t) if x]   # só . ! ? (não corta em ":")
    t = " ".join(sents[:2]) if sents else t
    if len(t) > 400:
        t = t[:400].rsplit(" ", 1)[0] + "…"
    return t if len(t) >= 15 else ""


def doc_digest(doc_text: str, max_chars: int) -> str:
    """Versão do documento enviada ao LLM. É IGUAL para todos os chunks do mesmo documento,
    o que permite reaproveitar o cache do prefixo (Claude, transformers e Ollama).
    Documento curto: vai inteiro. Longo: estrutura de títulos + começo do documento."""
    if len(doc_text) <= max_chars:
        return doc_text
    heads = [ln.strip() for ln in doc_text.splitlines() if _HEADING.match(ln)]
    outline = "\n".join(heads)[: max_chars // 4]
    budget = max(1000, max_chars - len(outline) - 80)
    return f"[Estrutura do documento]\n{outline}\n\n[Início do documento]\n{doc_text[:budget]}\n[…]"


class ContextGenerator:
    """Base: cache em disco + interface comum. Cada backend implementa _generate()."""

    max_doc_chars = 120_000

    def __init__(self, cfg: Config, cache_path: Path):
        self.cfg = cfg
        self.cache_path = cache_path
        self.cache = self._load_cache(cache_path)

    @staticmethod
    def _load_cache(path: Path) -> dict:
        """Lê o cache; se estiver corrompido (ex.: o PC desligou durante a gravação), tenta o backup."""
        for p in (path, path.with_suffix(".json.bak")):
            if p.exists():
                try:
                    data = json.loads(p.read_text("utf-8"))
                    if p != path:
                        print(f"Cache principal ilegível; recuperado do backup ({len(data)} contextos).", file=sys.stderr)
                    else:
                        print(f"Retomando: {len(data)} contextos já gerados no cache.", file=sys.stderr)
                    return data
                except (json.JSONDecodeError, UnicodeDecodeError):
                    bad = p.with_name(p.name + ".corrompido")
                    p.replace(bad)
                    print(f"Aviso: {p.name} estava corrompido e foi renomeado para {bad.name}.", file=sys.stderr)
        return {}

    def __call__(self, doc_text: str, chunk: Chunk) -> str:
        key = short_hash(CONTEXT_CACHE_VERSION, self.cfg.context_backend, self.cfg.context_model,
                         chunk.doc_path, chunk.text, n=20)
        if key not in self.cache:
            if n_tokens(chunk.text) < self.cfg.context_min_tokens:
                self.cache[key] = ""  # chunk minúsculo: o caminho de títulos já basta
            else:
                doc = doc_digest(doc_text, self.max_doc_chars)
                self.cache[key] = clean_context(self._generate(doc, chunk.text))
        return self.cache[key]

    def _messages(self, doc: str, chunk_text: str) -> list[dict]:
        # O documento vem ANTES do trecho: assim o começo do prompt é igual para todo o documento.
        return [
            {"role": "system", "content": CONTEXT_INSTRUCTIONS},
            {"role": "user", "content": f"<documento>\n{doc}\n</documento>\n\n<trecho>\n{chunk_text}\n</trecho>"},
        ]

    def _generate(self, doc: str, chunk_text: str) -> str:
        raise NotImplementedError

    def save(self):
        """Gravação atômica: escreve num arquivo temporário e só então troca. Se o PC desligar
        no meio, o arquivo anterior continua intacto; o anterior também fica como .bak."""
        import os

        tmp = self.cache_path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=0)
            f.flush()
            os.fsync(f.fileno())
        if self.cache_path.exists():
            self.cache_path.replace(self.cache_path.with_suffix(".json.bak"))
        tmp.replace(self.cache_path)


class AnthropicContext(ContextGenerator):
    """Claude via API (pago). O documento vai num bloco com cache: só o primeiro chunk
    de cada documento paga o documento inteiro."""

    def __init__(self, cfg: Config, cache_path: Path):
        super().__init__(cfg, cache_path)
        import anthropic  # pip install anthropic; requer ANTHROPIC_API_KEY

        self.client = anthropic.Anthropic()
        self.max_doc_chars = cfg.context_max_doc_chars

    def _generate(self, doc: str, chunk_text: str) -> str:
        resp = self.client.messages.create(
            model=self.cfg.context_model,
            max_tokens=160,
            system=CONTEXT_INSTRUCTIONS,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": f"<documento>\n{doc}\n</documento>", "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": f"<trecho>\n{chunk_text}\n</trecho>"},
            ]}],
        )
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


class HFContext(ContextGenerator):
    """Modelo aberto do Hugging Face rodando local com transformers (grátis).
    pip install transformers torch accelerate

    Otimizações para CPU:
      - Cache do prefixo: o documento é processado UMA vez por arquivo; para cada chunk
        o modelo só lê o trecho novo e escreve a resposta (o maior ganho).
      - Resposta curta (context_max_new_tokens), decodificação gulosa, sem gradiente.
      - Opcional: int8 dinâmico nas camadas lineares (--context-int8) e número de threads.
    """

    def __init__(self, cfg: Config, cache_path: Path):
        super().__init__(cfg, cache_path)
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.max_doc_chars = cfg.local_max_doc_chars
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
        else:
            device = "cpu"
        if device == "cpu" and cfg.cpu_threads:
            torch.set_num_threads(cfg.cpu_threads)
        print(f"Carregando {cfg.context_model} em {device} ({torch.get_num_threads()} threads)…", file=sys.stderr)

        self.tok = AutoTokenizer.from_pretrained(cfg.context_model)
        dtype = torch.float32 if device == "cpu" else torch.float16
        try:
            model = AutoModelForCausalLM.from_pretrained(cfg.context_model, dtype=dtype)
        except TypeError:  # transformers mais antigo
            model = AutoModelForCausalLM.from_pretrained(cfg.context_model, torch_dtype=dtype)
        model = model.to(device).eval()
        if cfg.context_int8:
            # Desativado: nos testes com o Qwen real, a quantização dinâmica int8 do torch fez o
            # modelo gerar texto sem sentido e AUMENTOU o uso de memória (cópia dos pesos).
            print("Aviso: --context-int8 foi desativado (degradava o modelo); seguindo em float32.",
                  file=sys.stderr)
        self.model = model
        self.device = device
        self.pad_id = self.tok.pad_token_id if self.tok.pad_token_id is not None else self.tok.eos_token_id
        import transformers  # o transformers 5 renomeou past_key_values → cache

        self._cache_kw = "cache" if int(transformers.__version__.split(".")[0]) >= 5 else "past_key_values"
        self._prefix_text: str | None = None
        self._prefix_ids = None
        self._prefix_cache = None

    def _split_prompt(self, doc: str, chunk_text: str) -> tuple[str, str]:
        full = self.tok.apply_chat_template(self._messages(doc, chunk_text), tokenize=False,
                                            add_generation_prompt=True)
        cut = full.rfind("<trecho>")
        return full[:cut], full[cut:]

    def _generate(self, doc: str, chunk_text: str) -> str:
        import copy

        torch = self.torch
        prefix, suffix = self._split_prompt(doc, chunk_text)
        with torch.no_grad():
            if prefix != self._prefix_text:  # documento novo: processa o prefixo uma vez
                self._prefix_ids = self.tok(prefix, add_special_tokens=False,
                                            return_tensors="pt").input_ids.to(self.device)
                out = self.model(input_ids=self._prefix_ids, use_cache=True)
                cache = getattr(out, "cache", None)
                self._prefix_cache = cache if cache is not None else out.past_key_values
                self._prefix_text = prefix
            suf_ids = self.tok(suffix, add_special_tokens=False, return_tensors="pt").input_ids.to(self.device)
            input_ids = torch.cat([self._prefix_ids, suf_ids], dim=1)
            out = self.model.generate(
                input_ids=input_ids,
                attention_mask=torch.ones_like(input_ids),
                max_new_tokens=self.cfg.context_max_new_tokens,
                do_sample=False,
                pad_token_id=self.pad_id,
                **{self._cache_kw: copy.deepcopy(self._prefix_cache)},  # cópia: generate altera o cache
            )
        return self.tok.decode(out[0][input_ids.shape[1]:], skip_special_tokens=True).strip()


class OllamaContext(ContextGenerator):
    """Modelo local servido pelo Ollama (grátis). Instale o Ollama e rode: ollama pull <modelo>
    O Ollama reaproveita sozinho o cache quando o começo do prompt se repete, o que acontece
    aqui porque o documento é o mesmo para todos os chunks de um arquivo."""

    def __init__(self, cfg: Config, cache_path: Path):
        super().__init__(cfg, cache_path)
        self.max_doc_chars = cfg.local_max_doc_chars

    def _generate(self, doc: str, chunk_text: str) -> str:
        import urllib.request

        body = json.dumps({
            "model": self.cfg.context_model,
            "stream": False,
            "keep_alive": "15m",
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": self.cfg.context_max_new_tokens},
            "messages": self._messages(doc, chunk_text),
        }).encode("utf-8")
        req = urllib.request.Request(f"{self.cfg.ollama_url.rstrip('/')}/api/chat", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read().decode("utf-8"))["message"]["content"].strip()


CONTEXT_BACKENDS = {"anthropic": AnthropicContext, "hf": HFContext, "ollama": OllamaContext}
DEFAULT_CONTEXT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "hf": "Qwen/Qwen2.5-1.5B-Instruct",
    "ollama": "qwen2.5:3b",
}


def make_context_generator(cfg: Config, cache_path: Path) -> ContextGenerator:
    if not cfg.context_model:
        cfg.context_model = DEFAULT_CONTEXT_MODELS[cfg.context_backend]
    return CONTEXT_BACKENDS[cfg.context_backend](cfg, cache_path)


# =============================================================================
# 6. Embeddings + BM25 + RRF
# =============================================================================

class HashEmbedder:
    """Embedder offline (hashing de palavras e bigramas). Só para testar o pipeline."""

    def __init__(self, dims: int = 1024):
        self.dims = dims

    def encode(self, texts: list[str], is_query: bool = False) -> np.ndarray:
        out = np.zeros((len(texts), self.dims), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = bm25_tokenize(t)
            for tok in toks + [a + "_" + b for a, b in zip(toks, toks[1:])]:
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                out[i, h % self.dims] += 1.0 if (h >> 64) & 1 else -1.0
        return _l2norm(out)


class STEmbedder:
    def __init__(self, cfg: Config):
        from sentence_transformers import SentenceTransformer

        self.cfg = cfg
        self.model = SentenceTransformer(cfg.embed_model)

    def encode(self, texts: list[str], is_query: bool = False) -> np.ndarray:
        prefix = self.cfg.query_prefix if is_query else self.cfg.passage_prefix
        vecs = self.model.encode([prefix + t for t in texts], batch_size=32,
                                 show_progress_bar=len(texts) > 64, convert_to_numpy=True)
        vecs = vecs.astype(np.float32)
        if self.cfg.embed_dims:  # Matryoshka: corta e renormaliza
            vecs = vecs[:, : self.cfg.embed_dims]
        return _l2norm(vecs)


def _l2norm(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def configure_tokenizer(cfg: Config, embedder=None) -> int | None:
    """Passa a medir os chunks com o tokenizer do modelo de embedding e devolve o limite dele.
    Com o embedder "hash" (testes offline) não há limite real: devolve None."""
    if cfg.embedder == "hash":
        cfg.tokenizer = TOKENIZER_NAME
        return cfg.model_max_tokens
    if embedder is not None and hasattr(embedder, "model"):
        tok = embedder.model.tokenizer
        model_limit = int(getattr(embedder.model, "max_seq_length", 0) or tok.model_max_length)
    else:
        from transformers import AutoTokenizer

        tok = AutoTokenizer.from_pretrained(cfg.embed_model)
        model_limit = int(tok.model_max_length) if tok.model_max_length < 100_000 else 512
    name = f"{type(tok).__name__} ({cfg.embed_model})"
    set_token_counter(lambda text: len(tok(text, add_special_tokens=False)["input_ids"]), name)
    cfg.tokenizer = name
    return cfg.model_max_tokens or model_limit


def embed_tokens(c: "Chunk", cfg: Config) -> int:
    """Tokens que o modelo de embedding vai ver para este chunk (prefixo + cabeçalho + texto + especiais)."""
    return n_tokens(cfg.passage_prefix + c.index_text()) + 2


def make_embedder(cfg: Config):
    return HashEmbedder() if cfg.embedder == "hash" else STEmbedder(cfg)


_STOP = set("""
a o os as um uma uns umas de do da dos das em no na nos nas por para com sem que se e ou mas como
ao aos à às é ser são foi era isso este esta esse essa the a an of to in on for and or is are be with
""".split())
_TOKEN = re.compile(r"\w+", re.UNICODE)


def bm25_tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(strip_accents(text.lower())) if t not in _STOP and len(t) > 1]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=np.float32)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf), dtype=np.float32)
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(t)
                if f:
                    s[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return s


def rrf(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for ranking in rankings:
        for pos, idx in enumerate(ranking, start=1):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + pos)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


# =============================================================================
# Índice híbrido (build / save / load / search)
# =============================================================================

@dataclass
class Hit:
    chunk: Chunk
    score: float
    parent_text: str | None = None


class ChromaStore:
    """Armazenamento opcional dos vetores no ChromaDB (pip install chromadb).
    Os embeddings são os do próprio pipeline (com o prefixo "passage: "); o Chroma guarda e busca.
    Cada registro leva o texto original do chunk e metadados (arquivo, caminho de títulos, etc.),
    então outras partes do projeto (ex.: LangChain) podem ler a mesma coleção."""

    def __init__(self, path: Path, name: str, create: bool = False):
        import chromadb

        self.client = chromadb.PersistentClient(path=str(path))
        if create:
            try:
                self.client.delete_collection(name)  # rebuild: começa do zero
            except Exception:
                pass
            self.col = self.client.create_collection(name, metadata={"hnsw:space": "cosine"})
        else:
            self.col = self.client.get_collection(name)

    @staticmethod
    def _meta(c: "Chunk") -> dict:
        meta = {"doc_path": c.doc_path, "doc_title": c.doc_title, "breadcrumb": c.breadcrumb(),
                "parent_id": c.parent_id, "position": c.position, "context": c.context,
                "kinds": ",".join(c.metadata.get("kinds", []))}
        for k, v in c.metadata.items():  # front matter: só tipos que o Chroma aceita
            if k != "kinds" and isinstance(v, (str, int, float, bool)) and k not in meta:
                meta[k] = v
        return meta

    def add(self, chunks: list["Chunk"], vectors: np.ndarray, batch: int = 1000):
        for i in range(0, len(chunks), batch):
            part = chunks[i:i + batch]
            self.col.add(ids=[c.id for c in part], embeddings=vectors[i:i + batch].tolist(),
                         documents=[c.text for c in part], metadatas=[self._meta(c) for c in part])

    def query(self, q: np.ndarray, n: int) -> list[tuple[str, float]]:
        n = min(n, self.col.count())
        if n <= 0:
            return []
        r = self.col.query(query_embeddings=[q.tolist()], n_results=n, include=["distances"])
        return [(i, 1.0 - d) for i, d in zip(r["ids"][0], r["distances"][0])]  # distância → similaridade

    def vectors(self, ids: list[str]) -> np.ndarray:
        r = self.col.get(ids=ids, include=["embeddings"])
        by_id = dict(zip(r["ids"], r["embeddings"]))
        return np.array([by_id[i] for i in ids], dtype=np.float32)


class HybridIndex:
    def __init__(self, cfg: Config, chunks: list[Chunk], parents: dict, vectors: np.ndarray | None, bm25: BM25,
                 store: ChromaStore | None = None):
        self.cfg, self.chunks, self.parents, self.vectors, self.bm25 = cfg, chunks, parents, vectors, bm25
        self.store = store
        self._id2idx = {c.id: i for i, c in enumerate(chunks)}
        self._embedder = None
        self._reranker = None

    # ---------- build ----------
    @classmethod
    def build(cls, docs_dir: Path, cfg: Config, index_dir: Path, contextual: bool = False) -> "HybridIndex":
        index_dir.mkdir(parents=True, exist_ok=True)
        chunks: list[Chunk] = []
        parents: dict = {}
        files = list(iter_markdown_files(docs_dir, cfg))
        if not files:
            sys.exit(f"Nenhum arquivo encontrado em {docs_dir} com o padrão {cfg.glob}")

        embedder = make_embedder(cfg)  # carregado antes: mede os chunks e corta no modo semântico
        limit = configure_tokenizer(cfg, embedder)
        print(f"Tokenizer: {cfg.tokenizer} | limite do modelo: {limit or 'sem limite'} tokens", file=sys.stderr)
        gen = make_context_generator(cfg, index_dir / "contexts.json") if contextual else None
        for n, path in enumerate(files, 1):
            doc_chunks, doc_parents = chunk_document(path, docs_dir, cfg, embedder if cfg.semantic else None,
                                                     limit=limit, reserve_context=contextual)
            if gen:
                doc_text = clean_markdown(parse_front_matter(path.read_text("utf-8", errors="replace"))[1])
                import time

                t0 = time.time()
                for ci, c in enumerate(doc_chunks, 1):
                    c.context = gen(doc_text, c)
                    while limit and c.context and embed_tokens(c, cfg) > limit:  # contexto longo: encurta
                        c.context = c.context.rsplit(" ", 1)[0] if " " in c.context else ""
                    el = time.time() - t0
                    eta = el / ci * (len(doc_chunks) - ci)
                    print(f"\r  [{path.name[:40]}] contexto {ci}/{len(doc_chunks)} · "
                          f"{el:.0f}s decorridos · ~{eta:.0f}s restantes   ", end="", file=sys.stderr, flush=True)
                    if ci % 5 == 0:
                        gen.save()  # salva o progresso a cada 5 chunks
                print(file=sys.stderr)
                gen.save()
            chunks += doc_chunks
            parents.update(doc_parents)
            print(f"[{n}/{len(files)}] {path.relative_to(docs_dir)}: {len(doc_chunks)} chunks", file=sys.stderr)

        texts = [c.index_text() for c in chunks]
        vectors = embedder.encode(texts, is_query=False)
        bm25 = BM25([bm25_tokenize(t) for t in texts])
        store = None
        if cfg.vector_store == "chroma":
            store = ChromaStore(index_dir / "chroma", cfg.chroma_collection, create=True)
            store.add(chunks, vectors)
            print(f"ChromaDB: {store.col.count()} vetores na coleção '{cfg.chroma_collection}' "
                  f"({index_dir / 'chroma'})", file=sys.stderr)
        idx = cls(cfg, chunks, parents, vectors, bm25, store)
        idx._embedder = embedder
        idx.save(index_dir)

        toks = [embed_tokens(c, cfg) for c in chunks]
        print(f"\n{len(files)} arquivos → {len(chunks)} chunks | tokens vistos pelo embedding "
              f"({cfg.tokenizer}): média {np.mean(toks):.0f}, mín {min(toks)}, máx {max(toks)}", file=sys.stderr)
        if limit:
            over = [(t, c) for t, c in zip(toks, chunks) if t > limit]
            if over:
                print(f"AVISO: {len(over)} chunk(s) passam do limite de {limit} tokens e serão truncados "
                      f"no embedding:", file=sys.stderr)
                for t, c in sorted(over, key=lambda x: -x[0])[:5]:
                    print(f"  {t} tokens · {c.breadcrumb()[:90]}", file=sys.stderr)
            else:
                print(f"OK: todos os chunks cabem no limite de {limit} tokens do modelo.", file=sys.stderr)
        return idx

    # ---------- persistência ----------
    def save(self, d: Path):
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(asdict(self.cfg), ensure_ascii=False, indent=2), "utf-8")
        with (d / "chunks.jsonl").open("w", encoding="utf-8") as f:
            for c in self.chunks:
                f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
        (d / "parents.json").write_text(json.dumps(self.parents, ensure_ascii=False), "utf-8")
        if self.cfg.vector_store != "chroma":  # com Chroma, os vetores ficam na coleção
            np.save(d / "vectors.npy", self.vectors)
        # O BM25 não é salvo: é reconstruído no load a partir dos chunks (rápido e sem pickle,
        # que quebrava ao carregar o índice importando o módulo em vez de rodar pela linha de comando).

    @classmethod
    def load(cls, d: Path) -> "HybridIndex":
        raw = json.loads((d / "config.json").read_text("utf-8"))
        raw["ignore_dirs"] = tuple(raw.get("ignore_dirs", ()))
        cfg = Config(**raw)
        chunks = [Chunk(**json.loads(line)) for line in (d / "chunks.jsonl").open(encoding="utf-8")]
        parents = json.loads((d / "parents.json").read_text("utf-8"))
        bm25 = BM25([bm25_tokenize(c.index_text()) for c in chunks])
        if cfg.vector_store == "chroma":
            return cls(cfg, chunks, parents, None, bm25, ChromaStore(d / "chroma", cfg.chroma_collection))
        return cls(cfg, chunks, parents, np.load(d / "vectors.npy"), bm25)

    # ---------- exportação ----------
    def export_json(self, out: Path, include_parent: bool = True, include_vectors: bool = False) -> Path:
        """Gera um JSON com todos os chunks e tudo o que o índice sabe sobre eles."""
        limit = configure_tokenizer(self.cfg, self._embedder)
        from datetime import datetime, timezone

        vecs = self.vectors
        if include_vectors and vecs is None and self.store is not None:
            vecs = self.store.vectors([c.id for c in self.chunks])
        records = []
        for i, c in enumerate(self.chunks):
            rec = {
                "id": c.id,
                "doc_path": c.doc_path,
                "doc_title": c.doc_title,
                "section_path": c.section_path,
                "breadcrumb": c.breadcrumb(),
                "position": c.position,
                "parent_id": c.parent_id,
                "text": c.text,                    # texto original (para citação)
                "context": c.context,              # frase do contextual retrieval ("" se não usado)
                "index_text": c.index_text(),      # o que foi para o embedding e para o BM25
                "tokens": n_tokens(c.text),               # tokens do texto, no tokenizer do embedding
                "embed_tokens": embed_tokens(c, self.cfg),  # o que o modelo vê (prefixo + cabeçalho + texto)
                "kinds": c.metadata.get("kinds", []),
                "metadata": {k: v for k, v in c.metadata.items() if k != "kinds"},
            }
            if include_parent:
                rec["parent_text"] = self.parents.get(c.parent_id, {}).get("text", "")
            if include_vectors:
                rec["vector"] = [round(float(x), 6) for x in vecs[i]]
            records.append(rec)

        toks = [r["tokens"] for r in records] or [0]
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "config": asdict(self.cfg),
            "stats": {
                "n_documents": len({c.doc_path for c in self.chunks}),
                "n_chunks": len(records),
                "n_with_context": sum(1 for c in self.chunks if c.context),
                "tokens_avg": round(float(np.mean(toks)), 1),
                "tokens_min": int(min(toks)),
                "tokens_max": int(max(toks)),
                "vector_dims": (int(self.vectors.shape[1]) if self.vectors is not None and self.vectors.size
                                else len(self.store.vectors([self.chunks[0].id])[0]) if self.store and self.chunks
                                else 0),
                "vector_store": self.cfg.vector_store,
                "tokenizer": self.cfg.tokenizer,
                "model_max_tokens": limit,
                "embed_tokens_max": max((r["embed_tokens"] for r in records), default=0),
                "chunks_over_limit": sum(1 for r in records if limit and r["embed_tokens"] > limit),
            },
            "chunks": records,
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
        print(f"Exportado: {out} ({len(records)} chunks)", file=sys.stderr)
        return out

    # ---------- busca ----------
    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = make_embedder(self.cfg)
        return self._embedder

    @property
    def reranker(self):
        if self._reranker is None:
            from sentence_transformers import CrossEncoder

            self._reranker = CrossEncoder(self.cfg.rerank_model)
        return self._reranker

    def search(self, query: str, k: int = 5, rerank: bool = False, parent: bool = False,
               where: dict | None = None) -> list[Hit]:
        allowed = np.ones(len(self.chunks), dtype=bool)
        if where:  # filtro por metadados, ex.: {"doc_path": "api/"} ou {"lang": "pt"}
            for i, c in enumerate(self.chunks):
                for key, val in where.items():
                    have = c.doc_path if key == "doc_path" else c.metadata.get(key)
                    if have is None or str(val) not in str(have):
                        allowed[i] = False

        n = self.cfg.candidates
        # Etapa 1a: busca densa
        q = self.embedder.encode([query], is_query=True)[0]
        if self.store is not None:  # ChromaDB: pede mais quando há filtro, e filtra aqui
            want = n if allowed.all() else min(len(self.chunks), n * 5)
            dense_rank = [self._id2idx[i] for i, _ in self.store.query(q, want)
                          if i in self._id2idx and allowed[self._id2idx[i]]][:n]
        else:
            dense = self.vectors @ q
            dense[~allowed] = -np.inf
            dense_rank = [int(i) for i in np.argsort(-dense)[:n] if np.isfinite(dense[i])]
        # Etapa 1b: BM25
        sparse = self.bm25.scores(bm25_tokenize(query))
        sparse[~allowed] = -1
        sparse_rank = [int(i) for i in np.argsort(-sparse)[:n] if sparse[i] > 0]
        # Fusão
        fused = rrf([dense_rank, sparse_rank], k=self.cfg.rrf_k)

        # Etapa 2: reranking com cross-encoder
        if rerank and fused:
            cand = [i for i, _ in fused[: self.cfg.rerank_candidates]]
            scores = self.reranker.predict([(query, self.chunks[i].index_text()) for i in cand])
            fused = sorted(zip(cand, map(float, scores)), key=lambda x: x[1], reverse=True)

        hits: list[Hit] = []
        seen_parents: set[str] = set()
        for i, score in fused:
            c = self.chunks[i]
            if parent:
                if c.parent_id in seen_parents:
                    continue
                seen_parents.add(c.parent_id)
            hits.append(Hit(c, score, self.parents[c.parent_id]["text"] if parent else None))
            if len(hits) == k:
                break
        return hits


# =============================================================================
# 9. Avaliação
# =============================================================================

def evaluate(index: HybridIndex, golden_path: Path, rerank: bool = False, ks=(1, 3, 5, 10, 20)) -> dict:
    items = [json.loads(l) for l in golden_path.read_text("utf-8").splitlines() if l.strip()]
    max_k = max(ks)
    hits_at = {k: 0 for k in ks}
    rr_sum = 0.0
    misses = []
    for it in items:
        expected = [e.lower() for e in it["expected"]]
        results = index.search(it["question"], k=max_k, rerank=rerank)
        rank = next((r for r, h in enumerate(results, 1)
                     if all(e in h.chunk.match_text() for e in expected)), None)
        if rank:
            rr_sum += 1.0 / rank
            for k in ks:
                hits_at[k] += rank <= k
        if not rank or rank > 5:
            misses.append({"question": it["question"], "rank": rank,
                           "top1": results[0].chunk.breadcrumb() if results else None})
    n = len(items)
    report = {f"recall@{k}": round(hits_at[k] / n, 3) for k in ks}
    report["MRR@%d" % max_k] = round(rr_sum / n, 3)
    report["n"] = n
    report["fora_do_top5"] = misses
    return report


# =============================================================================
# CLI
# =============================================================================

def _cfg_from_args(a) -> Config:
    cfg = Config()
    for name in ("min_tokens", "max_tokens", "overlap_ratio", "semantic", "semantic_percentile", "embedder", "embed_model", "embed_dims",
                 "rerank_model", "context_backend", "context_model", "local_max_doc_chars", "ollama_url", "glob",
                 "context_int8", "context_max_new_tokens", "cpu_threads", "vector_store", "chroma_collection"):
        val = getattr(a, name, None)
        if val is not None:
            setattr(cfg, name, val)
    if getattr(a, "no_prefix", False):
        cfg.query_prefix = cfg.passage_prefix = ""
    return cfg


def load_env_file():
    """Carrega variáveis (ex.: ANTHROPIC_API_KEY) de um arquivo .env na pasta atual ou na do script."""
    try:
        from dotenv import load_dotenv  # pip install python-dotenv

        load_dotenv(Path.cwd() / ".env") or load_dotenv(Path(__file__).with_name(".env"))
        return
    except ImportError:
        pass
    import os

    for env_path in (Path.cwd() / ".env", Path(__file__).with_name(".env")):
        if env_path.is_file():
            for line in env_path.read_text("utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
            return


def main(argv=None):
    load_env_file()
    p = argparse.ArgumentParser(description="Pipeline de RAG para Markdown")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_chunk_opts(sp):
        sp.add_argument("--docs", type=Path, required=True)
        sp.add_argument("--glob")
        sp.add_argument("--min-tokens", dest="min_tokens", type=int)
        sp.add_argument("--max-tokens", dest="max_tokens", type=int)
        sp.add_argument("--overlap", dest="overlap_ratio", type=float)
        sp.add_argument("--semantic", action="store_true", default=None,
                        help="corta seções grandes onde o assunto muda (chunking semântico)")
        sp.add_argument("--semantic-percentile", dest="semantic_percentile", type=float,
                        help="padrão 85: corta nas 15%% maiores mudanças; menor = mais cortes")
        sp.add_argument("--embedder", choices=["st", "hash"])
        sp.add_argument("--embed-model", dest="embed_model")
        sp.add_argument("--no-prefix", action="store_true", help="desliga prefixos query:/passage: (modelos não-E5)")

    b = sub.add_parser("build", help="indexa uma pasta de .md")
    add_chunk_opts(b)
    b.add_argument("--index", type=Path, required=True)
    b.add_argument("--embed-dims", dest="embed_dims", type=int, help="truncamento Matryoshka")
    b.add_argument("--store", dest="vector_store", choices=["numpy", "chroma"],
                   help="onde guardar os vetores: numpy (padrão, vectors.npy) ou chroma (ChromaDB)")
    b.add_argument("--chroma-collection", dest="chroma_collection", help="nome da coleção (padrão rag_md)")
    b.add_argument("--rerank-model", dest="rerank_model")
    b.add_argument("--contextual", action="store_true", help="contextual retrieval com um LLM")
    b.add_argument("--context-backend", dest="context_backend", choices=list(CONTEXT_BACKENDS),
                   help="anthropic (padrão, pago) | hf (Hugging Face local) | ollama (local)")
    b.add_argument("--context-model", dest="context_model", help="nome do modelo no backend escolhido")
    b.add_argument("--context-window", dest="local_max_doc_chars", type=int,
                   help="hf/ollama: caracteres do documento enviados ao modelo (padrão 12000)")
    b.add_argument("--context-int8", dest="context_int8", action="store_true", default=None,
                   help="desativado (degradava o modelo); mantido só por compatibilidade")
    b.add_argument("--context-max-new-tokens", dest="context_max_new_tokens", type=int)
    b.add_argument("--cpu-threads", dest="cpu_threads", type=int)
    b.add_argument("--ollama-url", dest="ollama_url")
    b.add_argument("--export", type=Path, help="também gera o JSON dos chunks neste caminho")

    x = sub.add_parser("export", help="exporta os chunks do índice para JSON")
    x.add_argument("--index", type=Path, required=True)
    x.add_argument("--out", type=Path, default=Path("chunks.json"))
    x.add_argument("--no-parent", action="store_true", help="não inclui o texto da seção pai")
    x.add_argument("--vectors", action="store_true", help="inclui os embeddings (arquivo fica grande)")

    s = sub.add_parser("search", help="busca no índice")
    s.add_argument("query")
    s.add_argument("--index", type=Path, required=True)
    s.add_argument("--k", type=int, default=5)
    s.add_argument("--rerank", action="store_true")
    s.add_argument("--parent", action="store_true", help="devolve a seção inteira (small-to-big)")
    s.add_argument("--where", type=json.loads, help='filtro JSON, ex.: \'{"doc_path": "api/"}\'')
    s.add_argument("--json", action="store_true")

    e = sub.add_parser("eval", help="mede recall@k e MRR com um golden set")
    e.add_argument("--index", type=Path, required=True)
    e.add_argument("--golden", type=Path, required=True)
    e.add_argument("--rerank", action="store_true")

    ins = sub.add_parser("inspect", help="mostra os chunks gerados para um arquivo")
    add_chunk_opts(ins)
    ins.add_argument("--file", required=True)

    a = p.parse_args(argv)

    if a.cmd == "build":
        idx = HybridIndex.build(a.docs, _cfg_from_args(a), a.index, contextual=a.contextual)
        if a.export:
            idx.export_json(a.export)

    elif a.cmd == "export":
        HybridIndex.load(a.index).export_json(a.out, include_parent=not a.no_parent,
                                              include_vectors=a.vectors)

    elif a.cmd == "search":
        idx = HybridIndex.load(a.index)
        hits = idx.search(a.query, k=a.k, rerank=a.rerank, parent=a.parent, where=a.where)
        if a.json:
            print(json.dumps([{"score": h.score, "doc_path": h.chunk.doc_path, "section": h.chunk.breadcrumb(),
                               "text": h.parent_text or h.chunk.text} for h in hits], ensure_ascii=False, indent=2))
        else:
            for r, h in enumerate(hits, 1):
                body = h.parent_text or h.chunk.text
                print(f"\n#{r}  score={h.score:.4f}  {h.chunk.doc_path}\n    {h.chunk.breadcrumb()}")
                print("    " + body[:400].replace("\n", "\n    ") + ("…" if len(body) > 400 else ""))

    elif a.cmd == "eval":
        idx = HybridIndex.load(a.index)
        print(json.dumps(evaluate(idx, a.golden, rerank=a.rerank), ensure_ascii=False, indent=2))

    elif a.cmd == "inspect":
        cfg = _cfg_from_args(a)
        path = resolve_doc(a.docs, a.file, cfg)
        emb = make_embedder(cfg) if cfg.semantic else None
        limit = configure_tokenizer(cfg, emb)
        chunks, _ = chunk_document(path, a.docs, cfg, emb, limit=limit)
        print(f"Tokenizer: {cfg.tokenizer} | limite do modelo: {limit or 'sem limite'} tokens")
        for c in chunks:
            t = embed_tokens(c, cfg)
            flag = "  ← PASSA DO LIMITE" if limit and t > limit else ""
            print(f"\n=== chunk {c.position} · {t}/{limit or '∞'} tokens no embedding · {c.breadcrumb()} · "
                  f"{c.metadata['kinds']}{flag}")
            print(c.text)


if __name__ == "__main__":
    main()