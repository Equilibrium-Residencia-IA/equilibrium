"""Adaptadores do JEV para as portas `Triagem` e `Classificacao` do domínio.

Reaproveitam a lógica atual (`safeguard.classificar_risco` e `classificador.classificar_emocoes`)
sem mudar limiares, perguntas ou critérios. Mudança de política exige revisão própria.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Literal, cast

from equilibrium.dominio import tipos as t
from equilibrium.jev.classificador import classificar_emocoes
from equilibrium.jev.safeguard import classificar_risco

_LOG = logging.getLogger("equilibrium.jev")

# Quantas falas humanas anteriores entram na confirmação de uma escalada tardia.
FALAS_CONTEXTO = 4


class TriagemJEV:
    """Triagem de risco com o JEV. Falha técnica vira `indisponivel`, nunca `liberado`."""

    def __init__(self, classificar: Callable[[str], bool | None] = classificar_risco):
        self._classificar = classificar

    def avaliar(self, mensagem: str) -> t.DecisaoTriagem:
        return _decisao(self._chamar(mensagem))

    def avaliar_contexto(self, historico: list[str], mensagem: str) -> t.DecisaoTriagem:
        # Só falas humanas entram aqui: respostas do assistente não são evidência de risco.
        return _decisao(self._chamar("\n".join([*historico[-FALAS_CONTEXTO:], mensagem])))

    def _chamar(self, texto: str) -> bool | None:
        try:
            return self._classificar(texto)
        except Exception:  # noqa: BLE001
            _LOG.warning("Triagem do JEV falhou.")
            return None


class ClassificacaoJEV:
    """Classificação emocional do trecho de um Momento.

    `filtro` (opcional) remove identificadores antes do envio ao JEV. Se o filtro estiver
    habilitado e falhar, o envio é suspenso e a classificação fica `indisponivel` (§6).
    """

    def __init__(
        self,
        classificar: Callable[[str], tuple[str, list]] = classificar_emocoes,
        filtro: Callable[[str], str] | None = None,
    ):
        self._classificar = classificar
        self._filtro = filtro

    def classificar(self, trecho: str) -> tuple[t.EstadoClassificacao, list]:
        texto = trecho
        if self._filtro is not None:
            try:
                texto = self._filtro(trecho)
            except Exception:  # noqa: BLE001 - qualquer falha suspende o envio
                _LOG.warning("Filtro de identificadores falhou: envio ao JEV suspenso.")
                return "indisponivel", []
        try:
            estado, emocoes = self._classificar(texto)
        except Exception:  # noqa: BLE001
            _LOG.warning("Classificação emocional falhou.")
            return "indisponivel", []
        if estado not in ("classificada", "sem_rotulo", "indisponivel"):
            return "indisponivel", []
        return cast(Literal["classificada", "sem_rotulo", "indisponivel"], estado), list(emocoes)


def classificacao_jev_padrao() -> ClassificacaoJEV:
    """Classificador do serviço de turno. O filtro de identificadores liga com
    FILTRO_IDENTIFICADORES_JEV=1 no .env, depois da comparação com o dataset do QA_JEV."""
    if os.getenv("FILTRO_IDENTIFICADORES_JEV", "0") == "1":
        from equilibrium.privacidade.identificadores import remover_identificadores

        return ClassificacaoJEV(filtro=remover_identificadores)
    return ClassificacaoJEV()


def _decisao(risco: bool | None) -> t.DecisaoTriagem:
    if risco is None:
        return "indisponivel"
    return "alerta" if risco else "liberado"
