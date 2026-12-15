"""Síntese de observações para relatórios periódicos."""

from equilibrium.agentes.analise.agregador import sintetizar_observacoes
from equilibrium.bordas.provedores import provedor_habilitado


def gerar_observacoes_do_job(contagens: dict, job: dict) -> str | None:
    """Envia à Groq apenas o período e as contagens agregadas do relatório."""
    if not provedor_habilitado("groq"):
        return None

    dados = {
        "periodo_inicio": job["inicio"].isoformat(),
        "periodo_fim": job["fim"].isoformat(),
        "total_momentos": contagens["total"],
        "frequencia_categorias": contagens["categorias"],
        "frequencia_rotulos": contagens["rotulos"],
        "total_conflitos": contagens["conflitos"],
    }
    from equilibrium.agentes.analise import agente

    # Uma chamada curta deixa margem para gravar o resultado antes do fim do lease.
    return sintetizar_observacoes(
        dados, lambda prompt: agente.gerar_observacoes(prompt, timeout=20.0, max_retries=0),
    )
