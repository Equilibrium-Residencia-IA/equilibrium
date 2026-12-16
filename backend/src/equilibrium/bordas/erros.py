"""Exceções de domínio das bordas, mapeadas para HTTP na camada de API (§3)."""


class ErroDominio(Exception):
    """Base das exceções de domínio."""


class NaoEncontrado(ErroDominio):
    """Recurso pessoal ausente ou de outro usuário → 404."""


class Conflito(ErroDominio):
    """Revisão ou chave em conflito → 409."""


class EntradaInvalida(ErroDominio):
    """Entrada inválida detectada fora da validação do esquema (ex.: cursor) → 422."""

    def __init__(self, mensagem: str = "", codigo: str = "validacao") -> None:
        super().__init__(mensagem)
        self.codigo = codigo


class LimiteExcedido(ErroDominio):
    """Limite de uso excedido → 429."""

    codigo = "limite"


class NaoAutorizado(ErroDominio):
    """Sessão inválida ou acesso negado → 401/403."""
