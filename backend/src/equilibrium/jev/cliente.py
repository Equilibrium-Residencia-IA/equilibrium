"""Cliente JEV para perguntas com resposta do tipo noul."""

import json
import os
from urllib.request import Request, urlopen

# Endpoint e parâmetros da API JEV; sobrescrevíveis por ambiente.
JEV_URL = os.getenv("JEV_URL", "https://opencode.ai/inference/systemone/v1/systemone")
JEV_MODELO = os.getenv("JEV_MODELO", "jev-1.14")
JEV_USER_AGENT = os.getenv("JEV_USER_AGENT", "Equilibrium/1.0")
JEV_TIMEOUT_SEGUNDOS = float(os.getenv("JEV_TIMEOUT_SEGUNDOS", "5"))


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
        "model": JEV_MODELO,
        "state": texto,
        "questions": questoes,
    }
    requisicao = Request(
        JEV_URL,
        data=json.dumps(dados).encode(),
        headers={
            "Authorization": f"Bearer {chave}",
            "Content-Type": "application/json",
            "User-Agent": JEV_USER_AGENT,
        },
    )
    try:
        with urlopen(requisicao, timeout=JEV_TIMEOUT_SEGUNDOS) as resposta:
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
