"""Credenciais, sessões de renovação e redefinição de senha (migração 0017). Tokens só existem em hash (SHA-256)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import Conflito

EMISSOR = "senha"
MAX_FALHAS = 5
BLOQUEIO = timedelta(minutes=15)
VALIDADE_RENOVACAO = timedelta(days=30)
VALIDADE_REDEFINICAO = timedelta(minutes=30)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class CredenciaisRepoPostgres:
    def __init__(self, conectar_fn=None) -> None:
        self._conectar = conectar_fn or conectar

    def criar_conta(self, email: str, senha_hash: str) -> str:
        """Cria usuário, diário e credencial numa transação. E-mail repetido → Conflito."""
        try:
            with self._conectar() as c:
                usuario_id = c.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo) VALUES (%s, %s) RETURNING id",
                    (EMISSOR, str(uuid.uuid4()))).fetchone()[0]
                c.execute("INSERT INTO diarios (usuario_id) VALUES (%s)", (usuario_id,))
                c.execute("INSERT INTO credenciais (usuario_id, email, senha_hash) VALUES (%s, %s, %s)",
                          (usuario_id, email, senha_hash))
        except psycopg.errors.UniqueViolation as erro:
            conflito = Conflito("Já existe uma conta com este e-mail.")
            conflito.codigo = "email_ja_cadastrado"  # lido pelo handler de Conflito
            raise conflito from erro
        return str(usuario_id)

    def definir_credencial(self, usuario_id: str, email: str, senha_hash: str) -> None:
        """Cria ou troca a credencial de uma conta existente (semente local)."""
        with self._conectar() as c:
            c.execute(
                "INSERT INTO credenciais (usuario_id, email, senha_hash) VALUES (%s, %s, %s)"
                " ON CONFLICT (usuario_id) DO UPDATE SET email = EXCLUDED.email, senha_hash = EXCLUDED.senha_hash,"
                " falhas = 0, bloqueado_ate = NULL, atualizado_em = now()", (usuario_id, email, senha_hash))

    def buscar(self, email: str) -> tuple[str, str, datetime | None] | None:
        """(usuario_id, senha_hash, bloqueado_ate) de uma conta ativa, ou None."""
        with self._conectar() as c:
            linha = c.execute(
                "SELECT k.usuario_id, k.senha_hash, k.bloqueado_ate FROM credenciais k"
                " JOIN usuarios u ON u.id = k.usuario_id WHERE k.email = %s AND u.estado = 'ativo'",
                (email,)).fetchone()
        return (str(linha[0]), linha[1], linha[2]) if linha else None

    def registrar_falha(self, usuario_id: str) -> None:
        with self._conectar() as c:
            c.execute(
                "UPDATE credenciais SET falhas = CASE WHEN falhas + 1 >= %s THEN 0 ELSE falhas + 1 END,"
                " bloqueado_ate = CASE WHEN falhas + 1 >= %s THEN now() + %s ELSE bloqueado_ate END"
                " WHERE usuario_id = %s", (MAX_FALHAS, MAX_FALHAS, BLOQUEIO, usuario_id))

    def registrar_sucesso(self, usuario_id: str) -> None:
        with self._conectar() as c:
            c.execute("UPDATE credenciais SET falhas = 0, bloqueado_ate = NULL WHERE usuario_id = %s", (usuario_id,))

    # ---------------------------------------------------------------- renovação de sessão
    def emitir_renovacao(self, usuario_id: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._conectar() as c:
            c.execute("INSERT INTO sessoes_renovacao (token_hash, usuario_id, expira_em) VALUES (%s, %s, %s)",
                      (_h(token), usuario_id, datetime.now(timezone.utc) + VALIDADE_RENOVACAO))
        return token

    def trocar_renovacao(self, token: str) -> tuple[str, str] | None:
        """Gasta o token (uso único) e emite outro. None se inválido, expirado, já usado ou conta inativa."""
        novo = secrets.token_urlsafe(32)
        with self._conectar() as c:
            linha = c.execute(
                "UPDATE sessoes_renovacao s SET revogado_em = now() FROM usuarios u"
                " WHERE s.token_hash = %s AND s.revogado_em IS NULL AND s.expira_em > now()"
                " AND u.id = s.usuario_id AND u.estado = 'ativo' RETURNING s.usuario_id", (_h(token),)).fetchone()
            if linha is None:
                return None
            c.execute("INSERT INTO sessoes_renovacao (token_hash, usuario_id, expira_em) VALUES (%s, %s, %s)",
                      (_h(novo), linha[0], datetime.now(timezone.utc) + VALIDADE_RENOVACAO))
        return str(linha[0]), novo

    def revogar_renovacao(self, token: str) -> None:
        with self._conectar() as c:
            c.execute("UPDATE sessoes_renovacao SET revogado_em = now() WHERE token_hash = %s AND revogado_em IS NULL",
                      (_h(token),))

    # ---------------------------------------------------------------- redefinição de senha
    def criar_redefinicao(self, email: str) -> str | None:
        """Token de uso único (30 min) para o e-mail, ou None se não há conta. Invalida os anteriores."""
        token = secrets.token_urlsafe(32)
        with self._conectar() as c:
            linha = c.execute(
                "SELECT k.usuario_id FROM credenciais k JOIN usuarios u ON u.id = k.usuario_id"
                " WHERE k.email = %s AND u.estado = 'ativo'", (email,)).fetchone()
            if linha is None:
                return None
            c.execute("UPDATE redefinicoes_senha SET usado_em = now() WHERE usuario_id = %s AND usado_em IS NULL",
                      (linha[0],))
            c.execute("INSERT INTO redefinicoes_senha (token_hash, usuario_id, expira_em) VALUES (%s, %s, %s)",
                      (_h(token), linha[0], datetime.now(timezone.utc) + VALIDADE_REDEFINICAO))
        return token

    def redefinir(self, token: str, senha_hash: str) -> bool:
        """Troca a senha com o token (uso único), zera o bloqueio e encerra todas as sessões da conta."""
        with self._conectar() as c:
            linha = c.execute(
                "UPDATE redefinicoes_senha SET usado_em = now()"
                " WHERE token_hash = %s AND usado_em IS NULL AND expira_em > now() RETURNING usuario_id",
                (_h(token),)).fetchone()
            if linha is None:
                return False
            c.execute("UPDATE credenciais SET senha_hash = %s, falhas = 0, bloqueado_ate = NULL, atualizado_em = now()"
                      " WHERE usuario_id = %s", (senha_hash, linha[0]))
            c.execute("UPDATE sessoes_renovacao SET revogado_em = now() WHERE usuario_id = %s AND revogado_em IS NULL",
                      (linha[0],))
        return True
