"""Configuração central do backend: caminhos do projeto e variáveis de ambiente.

O .env fica na raiz do repositório e é carregado aqui, uma vez. Os caminhos assumem
instalação editável (pip install -e ./backend), em que o código roda direto de src/.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PACOTE_DIR = Path(__file__).resolve().parent      # backend/src/equilibrium
BACKEND_DIR = PACOTE_DIR.parent.parent            # backend/
PROJETO_DIR = BACKEND_DIR.parent                  # raiz do repositório
DADOS_DIR = BACKEND_DIR / "dados"                 # diário, perfil, relatórios e logs (fora do git)
RAG_DOCS_DIR = PROJETO_DIR / "rag" / "docs"       # documentos da base de conhecimento

DADOS_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(PROJETO_DIR / ".env")

# Modelo padrão da Groq para os agentes; sobrescrevível por GROQ_MODELO no ambiente.
GROQ_MODELO = os.getenv("GROQ_MODELO", "openai/gpt-oss-120b")
GROQ_MODELOS_FALLBACK = os.getenv(
    "GROQ_MODELOS_FALLBACK", "llama-3.3-70b-versatile,llama-3.1-8b-instant"
)


def modelos_groq() -> tuple[str, ...]:
    """Lista ordenada de modelos Groq (principal + fallbacks) sem duplicatas."""
    vistos: list[str] = []
    for item in (GROQ_MODELO, *GROQ_MODELOS_FALLBACK.split(",")):
        nome = item.strip()
        if nome and nome not in vistos:
            vistos.append(nome)
    return tuple(vistos)
