"""Normalização de texto para detecção robusta a burlas.

Gera duas "vistas" do texto, e as regras são aplicadas às duas:

- ``basica``: minúsculas, sem acentos, sem caracteres invisíveis, espaços colapsados.
  Preserva números (necessário para detectar doses como "50mg").
- ``desofuscada``: a básica + leetspeak desfeito (d3pr3ss4o -> depressao),
  letras espaçadas juntadas (d e p r e s s a o -> depressao), pontuação dentro
  de palavras removida (de.pres.são -> depressao) e repetições colapsadas
  (depressaooo -> depressao).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_INVISIVEIS = re.compile("[​‌‍‎‏⁠­﻿]")
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
                       "7": "t", "8": "b", "@": "a", "$": "s", "!": "i", "|": "l"})
# Confusáveis comuns (cirílico/grego que parecem latinos)
_CONFUSAVEIS = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c",
                              "х": "x", "у": "y", "і": "i", "ѕ": "s", "ο": "o",
                              "α": "a", "ε": "e", "ι": "i", "ν": "v", "τ": "t"})
_LETRAS_ESPACADAS = re.compile(r"(?<![\w])((?:[a-z][\s.\-_*·,/]+){2,}[a-z])(?![\w])")
_PONTUACAO_INTERNA = re.compile(r"(?<=[a-z])[.\-_*·'\"`´~^]+(?=[a-z])")
_REPETICOES = re.compile(r"([a-z])\1{2,}")
_ESPACOS = re.compile(r"\s+")


@dataclass(frozen=True)
class TextoNormalizado:
    original: str
    basica: str
    desofuscada: str
    corrigida: str = ""

    def vistas(self) -> tuple[str, ...]:
        if self.corrigida and self.corrigida != self.desofuscada:
            return (self.basica, self.desofuscada, self.corrigida)
        return (self.basica, self.desofuscada)


def _sem_acentos(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def basica(texto: str) -> str:
    t = unicodedata.normalize("NFKC", texto)
    t = _INVISIVEIS.sub("", t)
    t = t.translate(_CONFUSAVEIS)
    t = _sem_acentos(t).lower()
    return _ESPACOS.sub(" ", t).strip()


def desofuscar(texto_basico: str) -> str:
    # leetspeak só dentro de "palavras" que têm letras (não mexe em "50 mg")
    def _leet(m: re.Match) -> str:
        palavra = m.group(0)
        return palavra.translate(_LEET) if re.search(r"[a-z]", palavra) else palavra

    t = re.sub(r"[a-z0-9@$!|]+", _leet, texto_basico)
    t = _PONTUACAO_INTERNA.sub("", t)
    t = _LETRAS_ESPACADAS.sub(lambda m: re.sub(r"[^a-z]", "", m.group(1)), t)
    t = _REPETICOES.sub(r"\1", t)
    return _ESPACOS.sub(" ", t).strip()


def _dist_ate_1(a: str, b: str) -> bool:
    """True se a distância de Damerau-Levenshtein entre a e b for <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        dif = [i for i in range(la) if a[i] != b[i]]
        if len(dif) == 1:
            return True
        return len(dif) == 2 and dif[1] == dif[0] + 1 and a[dif[0]] == b[dif[1]] and a[dif[1]] == b[dif[0]]
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


_CANONICOS: tuple[str, ...] | None = None
# palavras reais do português a 1 letra de um termo canônico
EXCECOES_CORRECAO = {"depressa", "artista", "artistas", "valiam", "valeriano", "lexico", "tramas",
                     "autoria", "litros", "bipolos", "tomate"}


def _canonicos() -> tuple[str, ...]:
    global _CANONICOS
    if _CANONICOS is None:
        from . import lexicos as L
        termos = set()
        for t in L.CONDICOES + L.MEDICAMENTOS:
            if re.fullmatch(r"[a-z]{6,}", t):
                termos.add(t)
        termos |= {"depressao", "depressivo", "depressiva", "transtorno", "bipolaridade", "esquizofrenia",
                   "ansiedade", "burnout", "diagnostico", "antidepressivo", "ansiolitico", "remedio",
                   "medicamento", "medicacao"}
        _CANONICOS = tuple(sorted(termos))
    return _CANONICOS


def corrigir(texto: str) -> str:
    canon = _canonicos()
    exatos = set(canon)

    def _troca(m: re.Match) -> str:
        w = m.group(0)
        if len(w) < 6 or w in exatos or w in EXCECOES_CORRECAO:
            return w
        for c in canon:
            if c[0] == w[0] and _dist_ate_1(w, c):
                return c
        return w

    return re.sub(r"[a-z]+", _troca, texto)


def normalizar(texto: str) -> TextoNormalizado:
    b = basica(texto or "")
    d = desofuscar(b)
    return TextoNormalizado(original=texto or "", basica=b, desofuscada=d, corrigida=corrigir(d))
