"""Classifica emoções expressas pelo autor em um trecho do diário."""

import logging
from typing import cast

from equilibrium.jev.cliente import consultar_noul
from equilibrium.schema import EmocaoDetectada, GrupoEmocao

# Limiar inicial, ainda não calibrado — reavaliar com exemplos rotulados em português.
SCORE_MINIMO = 0.50
MAX_EMOCOES = 3

_LOG = logging.getLogger(__name__)
_EMOCOES: dict[GrupoEmocao, str] = {
    "joy": "alegria",
    "trust": "confiança",
    "fear": "medo",
    "surprise": "surpresa",
    "sadness": "tristeza",
    "disgust": "repulsa",
    "anger": "raiva",
    "anticipation": "expectativa em relação ao que pode acontecer",
}
_PERGUNTAS = {
    rotulo: (
        f"O autor expressa {descricao} neste trecho de diário? "
        "Considere emoções implícitas, negação e contexto. "
        "Citações e emoções atribuídas apenas a terceiros não contam."
    )
    for rotulo, descricao in _EMOCOES.items()
}
_PERGUNTAS["neutral"] = "O trecho do diário tem conteúdo neutro, sem emoção expressa pelo autor?"

_CRITERIOS = {
    "joy": {
        "true": "O autor demonstra alegria, prazer ou felicidade.",
        "false": "Há um resultado positivo sem alegria expressa, ou apenas outra emoção.",
    },
    "trust": {
        "true": "O autor demonstra confiança em alguém ou algo, indicando que pode contar com essa pessoa ou coisa.",
        "false": "Há convivência, fatos, horários, ou um resultado positivo sem evidência de confiança.",
    },
    "fear": {
        "true": "O autor demonstra medo, receio ou apreensão diante de ameaça ou incerteza.",
        "false": "Há apenas uma situação de risco descrita, uma expectativa sem medo ou medo de outra pessoa.",
    },
    "surprise": {
        "true": "O autor demonstra espanto ou reação explícita a algo inesperado.",
        "false": "Existe um acontecimento ou novidade sem evidência de surpresa do autor.",
    },
    "sadness": {
        "true": "O autor demonstra tristeza, abatimento ou dor emocional por perda ou decepção.",
        "false": "Há uma situação difícil sem tristeza expressa, ou tristeza atribuída a terceiros.",
    },
    "disgust": {
        "true": "O autor demonstra nojo, repulsa ou aversão evidente.",
        "false": "Há algo desagradável, crítica ou raiva sem sinais de nojo ou repulsa.",
    },
    "anger": {
        "true": "O autor demonstra raiva, indignação ou irritação.",
        "false": "Há conflito, crítica ou negação de raiva sem sinais de que o autor sente raiva.",
    },
    "anticipation": {
        "true": "O autor demonstra expectativa ativa, curiosidade ou vontade de descobrir ou viver algo futuro.",
        "false": "Há somente menção ao futuro, um horário planejado ou medo do futuro sem expectativa distinta.",
    },
    "neutral": {
        "true": (
            "O autor relata fatos sem expressar emoção própria, mesmo quando cita emoções alheias "
            "ou nega uma emoção."
        ),
        "false": "Há evidência textual de uma emoção do autor.",
    },
}


def classificar_emocoes(texto: str) -> tuple[str, list[EmocaoDetectada]]:
    """Classifica o trecho e diz o estado do resultado (REQ-06).

    Estados: "classificada" (ao menos um rótulo), "sem_rotulo" (resposta válida,
    nenhum rótulo passou do limiar) ou "indisponivel" (falha ou resposta inválida).
    """
    texto = texto.strip()
    if not texto:
        raise ValueError("Texto vazio: não há o que classificar.")

    scores = consultar_noul(texto, cast(dict[str, str], _PERGUNTAS), criterios=_CRITERIOS)
    if scores is None:
        _LOG.warning("Classificação de emoções pelo JEV indisponível.")
        return "indisponivel", []

    previsoes = [
        (rotulo, score)
        for rotulo, score in scores.items()
        if rotulo != "neutral" and score >= SCORE_MINIMO
    ]
    previsoes.sort(key=lambda par: par[1], reverse=True)
    if not previsoes and scores["neutral"] >= SCORE_MINIMO:
        previsoes = [("neutral", scores["neutral"])]

    emocoes: list[EmocaoDetectada] = [
        {
            "rotulo": rotulo,  # type: ignore[typeddict-item]
            "grupo": rotulo,  # type: ignore[typeddict-item]
            "score": round(score, 3),
            "origem": "classificada",
        }
        for rotulo, score in previsoes[:MAX_EMOCOES]
    ]
    return ("classificada" if emocoes else "sem_rotulo"), emocoes


def detectar_emocoes(texto: str) -> list[EmocaoDetectada]:
    """Devolve até três emoções acima do limiar, em ordem decrescente de score.

    Mantida para o CLI legado: falha e ausência de rótulo continuam como lista vazia.
    """
    return classificar_emocoes(texto)[1]
