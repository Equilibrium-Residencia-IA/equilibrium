"""Reconciliação em segundo plano das ações `incerto` de Momentos (§5).

Uma ação fica `incerto` quando a escrita no ChromaDB pode ter acontecido, mas a confirmação se perdeu.
O reconciliador lê o estado real do Momento pelo mesmo ID e decide, sem repetir a escrita:

- editar: revisão = esperada + 1 → a escrita chegou: `confirmado`; revisão = esperada → não chegou: `descartada`;
- excluir: Momento ausente → chegou: `confirmado`; presente na revisão esperada → `descartada`;
- qualquer outra situação (outras edições no meio) não permite afirmar nada: continua `incerto`.

Ações de turno (criar/atualizar com `turno_id`) ficam com o serviço de turno. Chroma fora do ar não muda
nenhuma ação. Confirmar sobe a revisão do diário, e o Momento volta à projeção do worker (§5).
"""

from __future__ import annotations

from dataclasses import dataclass

from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import AcaoRepo, MomentoRepo


@dataclass
class ResumoReconciliacao:
    confirmadas: int = 0
    descartadas: int = 0
    inconclusivas: int = 0
    indisponiveis: int = 0

    @property
    def total(self) -> int:
        return self.confirmadas + self.descartadas + self.inconclusivas + self.indisponiveis


class ReconciliadorAcoes:
    def __init__(self, acoes: AcaoRepo, momentos: MomentoRepo) -> None:
        self._acoes, self._momentos = acoes, momentos

    def executar(self, ha_segundos: int = 60, limite: int = 100) -> ResumoReconciliacao:
        resumo = ResumoReconciliacao()
        for acao in self._acoes.incertas(ha_segundos, limite):
            # Mesma trava das edições: não decide no meio de uma escrita em andamento.
            with self._acoes.travar(f"momento:{acao.diario_id}:{acao.alvo_id}"):
                self._resolver(acao, resumo)
        return resumo

    def _resolver(self, acao: t.Acao, resumo: ResumoReconciliacao) -> None:
        try:
            atual = self._momentos.obter(acao.diario_id, acao.alvo_id)
        except Exception:  # noqa: BLE001 - sem leitura confiável, não decide
            resumo.indisponiveis += 1
            return
        esperada = acao.revisao_esperada
        if acao.operacao == "excluir":
            if atual is None:
                self._acoes.marcar(acao.id, "confirmado")
                resumo.confirmadas += 1
            elif esperada is not None and atual.revisao == esperada:
                self._acoes.marcar(acao.id, "descartada")
                resumo.descartadas += 1
            else:
                resumo.inconclusivas += 1
        elif acao.operacao == "editar" and atual is not None and esperada is not None:
            if atual.revisao == esperada + 1:
                self._acoes.marcar(acao.id, "confirmado", atual.revisao)
                resumo.confirmadas += 1
            elif atual.revisao == esperada:
                self._acoes.marcar(acao.id, "descartada")
                resumo.descartadas += 1
            else:
                resumo.inconclusivas += 1
        else:
            resumo.inconclusivas += 1
