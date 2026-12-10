"""Helpers internos do A2; não expõem tools conversacionais ao usuário."""

from equilibrium.agentes.analise.worker import executar_analise_automatica


def gerar_relatorio_emocional(periodo_inicio: str, periodo_fim: str):
    """Executa a tarefa automática para um período explícito."""
    return executar_analise_automatica(
        periodo_inicio=periodo_inicio,
        periodo_fim=periodo_fim,
    )
