"""Função interna do A2 para escrever observações de um relatório."""

import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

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


from equilibrium.relatorios.sintese import gerar_observacoes_do_job  # noqa: E402, F401
