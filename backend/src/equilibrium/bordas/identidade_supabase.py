"""Adaptador de identidade via JWT/JWKS do Supabase Auth."""

from __future__ import annotations

import uuid
from typing import Callable
from urllib.parse import urlsplit

import jwt

from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.bordas.postgres.contas import provisionar_conta
from equilibrium.dominio import tipos as t

ALGORITMOS_SUPABASE = ("RS256", "ES256")
AUDIENCIA_SUPABASE = "authenticated"
ROLE_SUPABASE = "authenticated"
TIMEOUT_JWKS_SEGUNDOS = 5.0


def _validar_emissor_supabase(emissor_url: str) -> str:
    if not emissor_url or emissor_url != emissor_url.strip():
        raise ValueError("SUPABASE_AUTH_URL inválida")
    parsed = urlsplit(emissor_url)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not parsed.path.endswith("/auth/v1")
    ):
        raise ValueError("SUPABASE_AUTH_URL deve ser uma URL HTTPS terminando em /auth/v1")
    return emissor_url


def criar_resolvedor_supabase(
    emissor_url: str,
    *,
    timeout: float = TIMEOUT_JWKS_SEGUNDOS,
) -> Callable[[str], t.Contexto]:
    """Cria resolvedor de identidade que valida JWTs do Supabase via JWKS."""
    emissor = _validar_emissor_supabase(emissor_url)
    jwk_client = jwt.PyJWKClient(
        f"{emissor}/.well-known/jwks.json",
        timeout=timeout,
    )

    def resolver_identidade(token: str) -> t.Contexto:
        try:
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            dados = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(ALGORITMOS_SUPABASE),
                issuer=emissor,
                audience=AUDIENCIA_SUPABASE,
                options={"require": ["exp", "sub"]},
            )
            if dados.get("role") != ROLE_SUPABASE or dados.get("is_anonymous") is True:
                raise NaoAutorizado("Sessão inválida")
            id_externo = str(uuid.UUID(str(dados["sub"])))
        except NaoAutorizado:
            raise
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, OSError) as exc:
            raise NaoAutorizado("Sessão inválida") from exc

        usuario_id, diario_id = provisionar_conta(emissor, id_externo)
        return t.Contexto(
            usuario_id=usuario_id,
            diario_id=diario_id,
            request_id=str(uuid.uuid4()),
        )

    return resolver_identidade
