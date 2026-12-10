"""Cliente JEV para perguntas com resposta do tipo noul."""

import json
import os
from urllib.request import Request, urlopen


def consultar_noul(
    texto: str,
    perguntas: dict[str, str],
    *,
    criterios: dict[str, dict[str, str]] | None = None,
) -> dict[str, float] | None:
    chave = os.getenv("OPENCODE_API_KEY")
    if not chave:
        return None

    questoes: dict[str, dict[str, str | dict[str, str]]] = {
        nome: {"type": "noul", "instructions": instrucao}
        for nome, instrucao in perguntas.items()
    }
    if criterios is not None:
        for nome, criterio in criterios.items():
            questoes[nome]["criteria"] = criterio

    dados = {
        "model": "jev-1.14",
        "state": texto,
        "questions": questoes,
    }
    requisicao = Request(
        "https://opencode.ai/inference/systemone/v1/systemone",
        data=json.dumps(dados).encode(),
        headers={
            "Authorization": f"Bearer {chave}",
            "Content-Type": "application/json",
            "User-Agent": "Equilibrium/1.0",
        },
    )
    try:
        with urlopen(requisicao, timeout=5) as resposta:
            respostas = json.load(resposta)["answers"]
        scores = {}
        for nome in perguntas:
            resposta = respostas[nome]
            valor = resposta["noul"]
            if resposta["type"] != "noul" or type(valor) not in (int, float):
                return None
            if not 0 <= valor <= 1:
                return None
            scores[nome] = valor
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return scores
