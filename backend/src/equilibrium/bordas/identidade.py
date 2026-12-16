"""Emissão e resolução da identidade autenticada (§2).

O token é um JWT HS256 de curta duração cujo `sub` é o `usuario_id`.
Resolver a identidade consulta a conta e o diário no PostgreSQL e devolve o
`Contexto` interno usado pelas rotas e pelos serviços.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from equilibrium.bordas import ambiente
from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import NaoAutorizado
from equilibrium.dominio import tipos as t

# O .env já é carregado por `equilibrium.bordas.db` (importado acima). Não recarregar aqui:
# um `reload` deste módulo não pode restaurar um JWT_SECRET removido do ambiente.

_SEGREDO_DEV = "dev-secret"
SEGREDO = os.getenv("JWT_SECRET") or _SEGREDO_DEV
# O segredo de desenvolvimento só vale fora de homologação e produção (§6, §7: segredos
# por ambiente, nunca no código). Lá, subir sem JWT_SECRET é erro de configuração.
if SEGREDO == _SEGREDO_DEV and not ambiente.e_local():
    raise RuntimeError("JWT_SECRET ausente: defina o segredo do ambiente antes de subir a API "
                       "(ou ENVIRONMENT=local para desenvolvimento).")
ALGORITMO = "HS256"
VALIDADE = timedelta(minutes=15)


def emitir_token(usuario_id: str) -> str:
    """Emite um JWT de acesso curto para o usuário informado."""
    agora = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(usuario_id), "iat": agora, "exp": agora + VALIDADE},
        SEGREDO,
        algorithm=ALGORITMO,
    )


def resolver_identidade(token: str) -> t.Contexto:
    """Valida o token e monta o `Contexto` da conta ativa.

    Levanta `NaoAutorizado` para token inválido, expirado, sem `sub` ou de
    usuário inexistente/inativo.
    """
    try:
        dados = jwt.decode(
            token, SEGREDO, algorithms=[ALGORITMO], options={"require": ["exp", "sub"]}
        )
        usuario_id = str(uuid.UUID(str(dados["sub"])))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise NaoAutorizado("Sessão inválida") from exc

    with conectar() as conexao:
        linha = conexao.execute(
            """
            SELECT u.id, d.id
            FROM usuarios u
            JOIN diarios d ON d.usuario_id = u.id
            WHERE u.id = %s AND u.estado = 'ativo'
            """,
            (usuario_id,),
        ).fetchone()

    if linha is None:
        raise NaoAutorizado("Sessão inválida")

    request_id = dados.get("request_id") or str(uuid.uuid4())
    return t.Contexto(usuario_id=str(linha[0]), diario_id=str(linha[1]), request_id=request_id)
