"""Função interna do A2 para escrever observações de um relatório."""

import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

from equilibrium.agentes.analise.agregador import sintetizar_observacoes
from equilibrium.bordas.provedores import provedor_habilitado
from equilibrium.config import GROQ_MODELO

load_dotenv()


def gerar_observacoes(
    prompt: str, *, timeout: float | None = None, max_retries: int = 6,
) -> str:
    """Executa uma única tarefa de síntese; não recebe mensagens livres do usuário."""
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("A variável de ambiente GROQ_API_KEY não está configurada.")

    modelo = ChatGroq(
        model=GROQ_MODELO,
        temperature=0.2,
        timeout=timeout,
        max_retries=max_retries,
    )
    return str(modelo.invoke(prompt).content)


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
    # Uma chamada curta deixa margem para gravar o resultado antes do fim do lease.
    return sintetizar_observacoes(
        dados, lambda prompt: gerar_observacoes(prompt, timeout=20.0, max_retries=0),
    )
