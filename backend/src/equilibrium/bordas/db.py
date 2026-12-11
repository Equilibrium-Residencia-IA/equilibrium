"""Conexão com o PostgreSQL (borda). Lê DATABASE_URL do ambiente, com default local."""

import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://equilibrium:equilibrium@localhost:5432/equilibrium",
)


def conectar() -> psycopg.Connection:
    """Abre uma conexão; o chamador gerencia commit e fechamento."""
    return psycopg.connect(DATABASE_URL)
