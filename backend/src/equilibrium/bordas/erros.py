"""Exceções de domínio das bordas, mapeadas para HTTP na camada de API (§3)."""


class ErroDominio(Exception):
    """Base das exceções de domínio."""


class NaoEncontrado(ErroDominio):
    """Recurso pessoal ausente ou de outro usuário → 404."""


class Conflito(ErroDominio):
    """Revisão ou chave em conflito → 409."""


class NaoAutorizado(ErroDominio):
    """Sessão inválida ou acesso negado → 401/403."""
