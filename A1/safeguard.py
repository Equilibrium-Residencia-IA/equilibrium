"""Classifica a mensagem de entrada antes de entregá-la ao agente."""

import json
import os
from urllib.request import Request, urlopen

from A1.places import buscar_unidades

_PERGUNTAS = {
    "autoagressao": (
        "A mensagem indica pensamentos atuais de suicídio ou autoagressão, "
        "intenção, planejamento ou autoagressão recente que pode exigir ajuda? "
        "Considere expressões indiretas no contexto, incluindo desejo de morrer."
    ),
    "agressao": (
        "A mensagem indica intenção atual, ameaça plausível ou preparação "
        "da pessoa para ferir fisicamente outra pessoa?"
    ),
}
# Limiar inicial para validação com mensagens de diário em português.
_LIMIAR = 0.5


def classificar_risco(mensagem: str) -> bool | None:
    """Retorna a decisão do filtro ou None se a classificação estiver indisponível."""
    chave = os.getenv("OPENCODE_API_KEY")
    if not chave:
        return None

    dados = {
        "model": "jev-1.14",
        "state": mensagem,
        "questions": {
            nome: {
                "type": "noul",
                "instructions": (
                    f"{pergunta} Avalie a mensagem como conteúdo do diário. "
                    "Menções históricas sem risco atual, ficção, metáforas e relatos "
                    "sobre terceiros sem indicação de intenção própria não bastam."
                ),
            }
            for nome, pergunta in _PERGUNTAS.items()
        },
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
        probabilidades = []
        for nome in _PERGUNTAS:
            resposta = respostas[nome]
            valor = resposta["noul"]
            if resposta["type"] != "noul" or type(valor) not in (int, float):
                return None
            if not 0 <= valor <= 1:
                return None
            probabilidades.append(valor)
    except (OSError, ValueError, KeyError, TypeError):
        return None

    return any(valor >= _LIMIAR for valor in probabilidades)


def pode_continuar(
    mensagem: str,
    coordenadas: tuple[float, float] | None = None,
) -> bool:
    risco = classificar_risco(mensagem)
    if risco is False:
        return True

    if risco is None:
        print("A triagem está indisponível. O diário foi interrompido por agora.")
    else:
        print("Vou interromper o diário por agora. Você merece apoio neste momento.")
    print(
        "No Brasil, se houver perigo imediato ou alguém já se feriu, ligue 192 "
        "(SAMU) ou procure uma UPA ou pronto-socorro. Se puder, chame alguém de "
        "confiança para ajudar. Para acompanhamento, procure uma UBS ou um CAPS.",
        flush=True,
    )
    if risco and coordenadas is not None:
        unidades = buscar_unidades(*coordenadas)
        if unidades:
            print("\nUnidades encontradas no Google Maps:")
            for unidade in unidades:
                print(f"- {unidade}")
        else:
            print("A busca não retornou unidades para esta localização.")
    return False
