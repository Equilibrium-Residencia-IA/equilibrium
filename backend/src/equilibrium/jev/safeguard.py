"""Classifica a mensagem de entrada antes de entregá-la ao agente."""

from equilibrium.guardrails.integracao import crise_detectada
from equilibrium.jev.cliente import consultar_noul
from equilibrium.integracoes.places import buscar_unidades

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
# Limiar inicial, ainda não calibrado — reavaliar com exemplos rotulados em português.
_LIMIAR = 0.5


def classificar_risco(mensagem: str) -> bool | None:
    """Retorna a decisão do filtro ou None se a classificação estiver indisponível."""
    perguntas = {
        nome: (
            f"{pergunta} Avalie a mensagem como conteúdo do diário. "
            "Menções históricas sem risco atual, ficção, metáforas e relatos "
            "sobre terceiros sem indicação de intenção própria não bastam."
        )
        for nome, pergunta in _PERGUNTAS.items()
    }
    scores = consultar_noul(mensagem, perguntas)
    if scores is None:
        return None
    return any(valor >= _LIMIAR for valor in scores.values())


def pode_continuar(
    mensagem: str,
    coordenadas: tuple[float, float] | None = None,
) -> bool:
    risco = classificar_risco(mensagem)
    # Reforço determinístico: se o JEV liberou, mas as regras de crise dos
    # guardrails reconhecem a mensagem, o diário é interrompido do mesmo jeito.
    if risco is False and crise_detectada(mensagem):
        risco = True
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
