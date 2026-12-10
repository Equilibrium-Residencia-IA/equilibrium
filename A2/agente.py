"""Função interna do A2 para escrever observações de um relatório."""

import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()


def gerar_observacoes(prompt: str) -> str:
    """Executa uma única tarefa de síntese; não recebe mensagens livres do usuário."""
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("A variável de ambiente GROQ_API_KEY não está configurada.")

    modelo = ChatGroq(model="openai/gpt-oss-120b", temperature=0.2, max_retries=6)
    return str(modelo.invoke(prompt).content)
