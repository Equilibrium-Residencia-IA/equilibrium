"""Autenticação local por e-mail/senha e rotação de refresh tokens."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import psycopg

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito, ErroDominio, NaoAutorizado
from equilibrium.bordas.identidade import emitir_token

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_VALIDADE_REFRESH = timedelta(days=30)
_DUMMY_HASH = (
    "scrypt$16384$8$1$00000000000000000000000000000000$"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


def normalizar_email(email: str) -> str:
    """Normaliza e valida minimamente o e-mail."""
    limpo = email.strip().lower()
    parte_local, sep, dominio = limpo.partition("@")
    if not sep or not parte_local or "." not in dominio or dominio.startswith(".") or dominio.endswith("."):
        raise ErroDominio("E-mail inválido")
    return limpo


def validar_senha(senha: str) -> str:
    """Valida o tamanho mínimo e máximo da senha."""
    if len(senha) < 8:
        raise ErroDominio("Senha deve ter pelo menos 8 caracteres")
    if len(senha) > 128:
        raise ErroDominio("Senha deve ter no máximo 128 caracteres")
    return senha


def gerar_hash_senha(senha: str) -> str:
    """Gera hash scrypt com salt aleatório de 16 bytes."""
    salt = secrets.token_bytes(16)
    derivado = hashlib.scrypt(
        senha.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derivado.hex()}"


def verificar_senha(senha: str, senha_hash: str) -> bool:
    """Verifica senha contra hash scrypt em tempo constante."""
    try:
        alg, n_s, r_s, p_s, salt_hex, hash_hex = senha_hash.split("$")
        if alg != "scrypt":
            return False
        derivado = hashlib.scrypt(
            senha.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(bytes.fromhex(hash_hex)),
        )
        return hmac.compare_digest(derivado, bytes.fromhex(hash_hex))
    except (ValueError, TypeError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _emitir_sessao(conexao: psycopg.Connection, usuario_id: str) -> tuple[str, str]:
    refresh_token = secrets.token_urlsafe(32)
    expira_em = datetime.now(timezone.utc) + _VALIDADE_REFRESH
    conexao.execute(
        """
        INSERT INTO sessoes_refresh (token_hash, usuario_id, expira_em)
        VALUES (%s, %s::uuid, %s)
        """,
        (_hash_token(refresh_token), usuario_id, expira_em),
    )
    return emitir_token(usuario_id), refresh_token


def cadastrar(email: str, senha: str) -> dict[str, str]:
    """Cria usuário local, diário, credencial e sessão inicial."""
    email_norm = normalizar_email(email)
    validar_senha(senha)
    senha_hash = gerar_hash_senha(senha)

    with conectar() as conexao:
        try:
            with conexao.transaction():
                usuario = conexao.execute(
                    """
                    INSERT INTO usuarios (emissor_identidade, id_externo)
                    VALUES ('local', %s)
                    RETURNING id::text
                    """,
                    (email_norm,),
                ).fetchone()
                assert usuario is not None
                usuario_id = usuario[0]

                diario = conexao.execute(
                    """
                    INSERT INTO diarios (usuario_id)
                    VALUES (%s::uuid)
                    RETURNING id::text
                    """,
                    (usuario_id,),
                ).fetchone()
                assert diario is not None
                diario_id = diario[0]

                conexao.execute(
                    """
                    INSERT INTO credenciais_locais (usuario_id, email, senha_hash)
                    VALUES (%s::uuid, %s, %s)
                    """,
                    (usuario_id, email_norm, senha_hash),
                )
                access_token, refresh_token = _emitir_sessao(conexao, usuario_id)
        except psycopg.errors.UniqueViolation as exc:
            raise Conflito("E-mail já cadastrado") from exc

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "usuario_id": usuario_id,
        "diario_id": diario_id,
    }


def entrar(email: str, senha: str) -> dict[str, str]:
    """Autentica por e-mail/senha e emite novo par de tokens."""
    try:
        email_norm = normalizar_email(email)
    except ErroDominio as exc:
        raise NaoAutorizado("Credenciais inválidas") from exc

    with conectar() as conexao:
        linha = conexao.execute(
            """
            SELECT u.id::text, d.id::text, c.senha_hash, u.estado
            FROM credenciais_locais c
            JOIN usuarios u ON u.id = c.usuario_id
            JOIN diarios d ON d.usuario_id = u.id
            WHERE c.email = %s
            """,
            (email_norm,),
        ).fetchone()

    if linha is None:
        verificar_senha(senha, _DUMMY_HASH)
        raise NaoAutorizado("Credenciais inválidas")

    if linha[3] != "ativo" or not verificar_senha(senha, linha[2]):
        raise NaoAutorizado("Credenciais inválidas")

    usuario_id, diario_id = linha[0], linha[1]
    with conectar() as conexao:
        with conexao.transaction():
            conexao.execute(
                """
                DELETE FROM sessoes_refresh
                WHERE usuario_id = %s::uuid
                  AND (revogado_em IS NOT NULL OR expira_em <= now())
                """,
                (usuario_id,),
            )
            access_token, refresh_token = _emitir_sessao(conexao, usuario_id)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "usuario_id": usuario_id,
        "diario_id": diario_id,
    }


def renovar(refresh_token: str) -> dict[str, str]:
    """Rotaciona refresh_token de forma atômica e emite novo access_token."""
    if not refresh_token:
        raise NaoAutorizado("Sessão inválida")

    token_hash = _hash_token(refresh_token)
    with conectar() as conexao:
        with conexao.transaction():
            revogada = conexao.execute(
                """
                UPDATE sessoes_refresh
                SET revogado_em = now()
                WHERE token_hash = %s
                  AND revogado_em IS NULL
                  AND expira_em > now()
                RETURNING usuario_id::text
                """,
                (token_hash,),
            ).fetchone()
            if revogada is None:
                raise NaoAutorizado("Sessão inválida")

            usuario_id = revogada[0]
            usuario = conexao.execute(
                "SELECT estado FROM usuarios WHERE id = %s::uuid",
                (usuario_id,),
            ).fetchone()
            if usuario is None or usuario[0] != "ativo":
                raise NaoAutorizado("Sessão inválida")

            conexao.execute(
                """
                DELETE FROM sessoes_refresh
                WHERE usuario_id = %s::uuid
                  AND (revogado_em IS NOT NULL OR expira_em <= now())
                """,
                (usuario_id,),
            )
            access_token, novo_refresh = _emitir_sessao(conexao, usuario_id)

    return {
        "access_token": access_token,
        "refresh_token": novo_refresh,
    }


def sair(refresh_token: str) -> None:
    """Revoga o refresh_token de forma idempotente."""
    if not refresh_token:
        return
    with conectar() as conexao:
        conexao.execute(
            """
            UPDATE sessoes_refresh
            SET revogado_em = now()
            WHERE token_hash = %s AND revogado_em IS NULL
            """,
            (_hash_token(refresh_token),),
        )
