"""Síntese de observações para relatórios periódicos."""

from datetime import date

from equilibrium.agentes.analise.agregador import sintetizar_observacoes
from equilibrium.bordas.provedores import provedor_habilitado


def _iso_ou_str(valor: object) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor)


def gerar_observacoes_do_job(contagens: dict, job: dict) -> str | None:
    """Envia à Groq os agregados, o perfil e os momentos recentes do relatório."""
    if not provedor_habilitado("groq"):
        return None

    momentos_periodo = (job.get("momentos") or [])[-40:]
    momentos_serializados = [
        {
            "data_do_acontecimento": _iso_ou_str(m.get("data_do_acontecimento")),
            "data_do_registro": _iso_ou_str(m.get("data_do_registro")),
            "categoria": m.get("categoria"),
            "envolve_conflito": bool(m.get("envolve_conflito")),
            "estado_classificacao": m.get("estado_classificacao"),
            "emocoes": m.get("emocoes") or [],
            "resumo": m.get("resumo"),
            "trecho_original": m.get("trecho_original"),
        }
        for m in momentos_periodo
    ]

    dados = {
        "periodo_inicio": job["inicio"].isoformat(),
        "periodo_fim": job["fim"].isoformat(),
        "total_momentos": contagens["total"],
        "dias_com_registro": contagens.get("dias_com_registro", 0),
        "frequencia_categorias": contagens["categorias"],
        "frequencia_rotulos": contagens["rotulos"],
        "total_conflitos": contagens["conflitos"],
        "emocoes_por_categoria": contagens.get("emocoes_por_categoria", {}),
        "conflitos_por_categoria": contagens.get("conflitos_por_categoria", {}),
        "por_semana": contagens.get("por_semana", {}),
        "por_dia_semana": contagens.get("por_dia_semana", {}),
        "perfil": job.get("perfil") or [],
        "momentos": momentos_serializados,
    }
    from equilibrium.agentes.analise import agente

    # Uma chamada curta deixa margem para gravar o resultado antes do fim do lease.
    return sintetizar_observacoes(
        dados, lambda prompt: agente.gerar_observacoes(prompt, timeout=20.0, max_retries=0),
    )
