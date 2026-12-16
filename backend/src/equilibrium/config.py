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
DADOS_DIR = Path(os.getenv("EQ_DADOS_DIR") or BACKEND_DIR / "dados")  # estado local e logs (fora do git); no contêiner, um volume
RAG_DOCS_DIR = PROJETO_DIR / "rag" / "docs"       # documentos da base de conhecimento

DADOS_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(PROJETO_DIR / ".env")
