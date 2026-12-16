"""Ciclo de vida da conta (item 34, §6): bloquear antes de purgar, purgar as duas bases, retomar e reaplicar.

Ordem da exclusão: (1) bloqueia a conta e grava o registro mínimo, numa transação; a partir daí a API, o worker e as
ferramentas já não a enxergam; (2) apaga os Momentos do ChromaDB; (3) apaga a conta no PostgreSQL (cascata) e marca o
registro como concluído, numa transação. Qualquer falha deixa a conta bloqueada com o registro `bloqueada`, e
`retomar_pendentes()` conclui sem repetir efeito. O registro guarda só ids e o HMAC da identidade externa.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os

from equilibrium.bordas.db import conectar
from equilibrium.bordas.erros import NaoEncontrado
from equilibrium.bordas.logs import evento
from equilibrium.operacao import registro_exclusoes

_LOG = logging.getLogger(__name__)


def _hash_identidade(emissor: str, id_externo: str) -> str:
    chave = os.getenv("EXCLUSOES_SEGREDO", "equilibrium-exclusoes-dev").encode()
    return hmac.new(chave, f"{emissor}\x1f{id_externo}".encode(), hashlib.sha256).hexdigest()


class ContaRepoPostgres:
    def __init__(self, momentos, conectar_fn=None, registro=None) -> None:
        self._momentos = momentos  # precisa de `excluir_diario(diario_id)` e `listar(...)`
        self._conectar = conectar_fn or conectar  # a restauração aponta para o banco de destino
        self._registro = registro  # arquivo do registro externo de exclusões (padrão: EQ_REGISTRO_EXCLUSOES)

    def excluir(self, usuario_id: str, diario_id: str) -> None:
        self._bloquear(usuario_id, diario_id)
        self._purgar(usuario_id, diario_id)

    def _bloquear(self, usuario_id: str, diario_id: str) -> None:
        with self._conectar() as c:
            linha = c.execute("SELECT emissor_identidade, id_externo FROM usuarios WHERE id = %s FOR UPDATE",
                              (usuario_id,)).fetchone()
            if linha is None:
                raise NaoEncontrado("conta não encontrada")
            c.execute("UPDATE usuarios SET estado = 'bloqueado' WHERE id = %s", (usuario_id,))
            c.execute("INSERT INTO exclusoes_conta (usuario_id, diario_id, identidade_hash) VALUES (%s, %s, %s)"
                      " ON CONFLICT (usuario_id) DO NOTHING", (usuario_id, diario_id, _hash_identidade(*linha)))

    def _purgar(self, usuario_id: str, diario_id: str) -> None:
        # Registro externo ANTES de apagar qualquer dado: uma conta só some depois de constar fora dos backups (§6).
        with self._conectar() as c:
            linha = c.execute("SELECT identidade_hash FROM exclusoes_conta WHERE usuario_id = %s", (usuario_id,)).fetchone()
        try:
            registro_exclusoes.registrar_conta(usuario_id, diario_id, linha[0] if linha else "desconhecida", self._registro)
        except OSError as erro:
            evento(_LOG, "conta.registro_exclusoes_falhou", erro=type(erro).__name__)
            raise ConnectionError("indisponivel") from erro
        try:
            self._momentos.excluir_diario(diario_id)
        except Exception as erro:  # noqa: BLE001 - vira 503 sem detalhe; a conta segue bloqueada
            evento(_LOG, "conta.purga_chroma_falhou", erro=type(erro).__name__)
            raise ConnectionError("indisponivel") from erro
        with self._conectar() as c:
            c.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))  # cascata: diários, conversas, memórias, jobs
            c.execute("UPDATE exclusoes_conta SET estado = 'concluida', concluido_em = now() WHERE usuario_id = %s",
                      (usuario_id,))

    def retomar_pendentes(self) -> int:
        """Conclui exclusões que pararam no meio. Devolve quantas concluiu agora."""
        with self._conectar() as c:
            pendentes = c.execute("SELECT usuario_id, diario_id FROM exclusoes_conta WHERE estado = 'bloqueada'").fetchall()
        feitas = 0
        for usuario_id, diario_id in pendentes:
            try:
                self._purgar(str(usuario_id), str(diario_id))
                feitas += 1
            except Exception as erro:  # noqa: BLE001
                evento(_LOG, "conta.retomada_falhou", erro=type(erro).__name__)
        return feitas

    def reaplicar_exclusoes(self) -> int:
        """Depois de restaurar um backup: apaga de novo toda conta do índice que reapareceu (PostgreSQL ou ChromaDB)."""
        with self._conectar() as c:
            registros = c.execute("SELECT usuario_id, diario_id FROM exclusoes_conta").fetchall()
        reaplicadas = 0
        for usuario_id, diario_id in registros:
            with self._conectar() as c:
                existe = c.execute("SELECT 1 FROM usuarios WHERE id = %s", (usuario_id,)).fetchone() is not None
            sobrou = self._momentos.tem_momentos(str(diario_id))
            if existe or sobrou:
                self._purgar(str(usuario_id), str(diario_id))
                reaplicadas += 1
        return reaplicadas
