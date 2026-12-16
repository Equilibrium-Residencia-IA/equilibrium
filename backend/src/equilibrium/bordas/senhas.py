"""Hash e verificação de senha (scrypt da biblioteca padrão), e regras de e-mail e senha. Nunca registra a senha."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

_N, _R, _P = 2**14, 8, 1
_TAM = 32
SENHA_MIN, SENHA_MAX = 8, 128
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _derivar(senha: str, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=n, r=r, p=p, dklen=_TAM, maxmem=128 * n * r * 2)


def gerar_hash(senha: str) -> str:
    sal = os.urandom(16)
    return f"scrypt${_N}${_R}${_P}${_b64(sal)}${_b64(_derivar(senha, sal, _N, _R, _P))}"


# Hash descartável: login de e-mail inexistente gasta o mesmo tempo de um login real (não revela quem tem conta).
_FALSO = gerar_hash("senha-descartavel-nao-use")


def verificar(senha: str, guardado: str | None) -> bool:
    try:
        _, n, r, p, sal, esperado = (guardado or _FALSO).split("$")
        obtido = _derivar(senha, base64.b64decode(sal), int(n), int(r), int(p))
        return hmac.compare_digest(obtido, base64.b64decode(esperado)) and guardado is not None
    except (ValueError, TypeError):
        return False


def normalizar_email(email: str) -> str:
    return email.strip().lower()


def email_valido(email: str) -> bool:
    return len(email) <= 254 and _EMAIL.match(email) is not None


def problema_na_senha(senha: str, email: str = "") -> str | None:
    """Devolve o motivo (texto para a pessoa) ou None se a senha é aceitável."""
    if len(senha) < SENHA_MIN:
        return f"Use pelo menos {SENHA_MIN} caracteres."
    if len(senha) > SENHA_MAX:
        return f"Use no máximo {SENHA_MAX} caracteres."
    if email and senha.strip().lower() == email:
        return "A senha não pode ser igual ao e-mail."
    if senha.strip() == "" or len(set(senha)) == 1:
        return "Escolha uma senha menos óbvia."
    return None
