"""Função interna do A2 para escrever observações de um relatório."""

import logging
import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

from equilibrium.config import modelos_groq

load_dotenv()

_LOG = logging.getLogger(__name__)


def gerar_observacoes(
    prompt: str, *, timeout: float | None = None, max_retries: int = 6,
) -> str:
    """Executa uma única tarefa de síntese; não recebe mensagens livres do usuário."""
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("A variável de ambiente GROQ_API_KEY não está configurada.")

    ultimo_erro: Exception | None = None
    for nome_modelo in modelos_groq():
        modelo = ChatGroq(
            model=nome_modelo,
            temperature=0.2,
            timeout=timeout,
            max_retries=max_retries,
        )
        try:
            return str(modelo.invoke(prompt).content)
        except Exception as erro:  # noqa: BLE001
            if type(erro).__name__ not in ("RateLimitError", "NotFoundError"):
                raise
            _LOG.warning("relatorio.fallback_modelo modelo=%s", nome_modelo)
            ultimo_erro = erro
    assert ultimo_erro is not None
    raise ultimo_erro


from equilibrium.relatorios.sintese import gerar_observacoes_do_job  # noqa: E402, F401
