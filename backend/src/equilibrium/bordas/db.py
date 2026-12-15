"""Conexão com o PostgreSQL (borda). Lê DATABASE_URL do ambiente, com default local."""

import atexit
import os
from threading import Lock

import psycopg
from dotenv import load_dotenv
from psycopg_pool import ConnectionPool

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://equilibrium:equilibrium@localhost:5432/equilibrium",
)

_pool_lock = Lock()
_pool: ConnectionPool | None = None
_pool_url: str | None = None


def _fechar_pool() -> None:
    global _pool, _pool_url
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None
            _pool_url = None


atexit.register(_fechar_pool)


class _ConexaoPool(psycopg.Connection):
    """Devolve a conexão ao pool ao sair do bloco `with`."""

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        super().__exit__(exc_type, exc_val, exc_tb)
        if not self.closed:
            self.close()


def _obter_pool() -> ConnectionPool:
    global _pool, _pool_url
    url = os.getenv("DATABASE_URL", DATABASE_URL)
    with _pool_lock:
        if _pool is not None and _pool_url == url:
            return _pool
        if _pool is not None:
            _pool.close()
        max_size = int(os.getenv("DB_POOL_MAX", "10"))
        _pool = ConnectionPool(
            conninfo=url,
            min_size=1,
            max_size=max_size,
            connection_class=_ConexaoPool,
            check=ConnectionPool.check_connection,
            close_returns=True,
            open=True,
        )
        _pool_url = url
        return _pool


def conectar() -> psycopg.Connection:
    """Obtém uma conexão do pool; `close()` ou `with` devolve ao pool."""
    return _obter_pool().getconn()
