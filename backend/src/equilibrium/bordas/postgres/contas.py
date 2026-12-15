"""Provisionamento idempotente de contas e diários no PostgreSQL."""

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import NaoAutorizado


def provisionar_conta(emissor: str, id_externo: str) -> tuple[str, str]:
    """Garante usuário ativo e diário único para `(emissor, id_externo)`.

    Os valores devem vir de uma identidade já verificada pelo adaptador, e não diretamente do cliente.
    """
    if not emissor or not emissor.strip():
        raise ValueError("emissor inválido")
    if emissor == "dev":
        raise ValueError("emissor reservado")
    if not id_externo or not id_externo.strip():
        raise ValueError("id_externo inválido")

    with conectar() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO usuarios (emissor_identidade, id_externo)
            VALUES (%s, %s)
            ON CONFLICT (emissor_identidade, id_externo) DO NOTHING
            """,
            (emissor, id_externo),
        )
        cur.execute(
            """
            SELECT id, estado
            FROM usuarios
            WHERE emissor_identidade = %s AND id_externo = %s
            FOR UPDATE
            """,
            (emissor, id_externo),
        )
        linha_usuario = cur.fetchone()
        assert linha_usuario is not None
        usuario_id, estado = linha_usuario
        if estado != "ativo":
            raise NaoAutorizado("Não autorizado")

        cur.execute(
            """
            INSERT INTO diarios (usuario_id)
            VALUES (%s)
            ON CONFLICT (usuario_id) DO NOTHING
            """,
            (usuario_id,),
        )
        cur.execute(
            """
            SELECT id
            FROM diarios
            WHERE usuario_id = %s
            """,
            (usuario_id,),
        )
        linha_diario = cur.fetchone()
        assert linha_diario is not None
        (diario_id,) = linha_diario

    return (str(usuario_id), str(diario_id))
