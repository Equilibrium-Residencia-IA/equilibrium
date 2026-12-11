"""Adaptadores do JEV para as portas `Triagem` e `Classificacao` do domínio.

Reaproveitam a lógica atual (`safeguard.classificar_risco` e `classificador.classificar_emocoes`)
sem mudar limiares, perguntas ou critérios. Mudança de política exige revisão própria.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable

from equilibrium.dominio.tipos import (
    DecisaoTriagem,
    Emocao,
    EstadoClassificacao,
    Mensagem,
    Papel,
    ResultadoClassificacao,
)
from equilibrium.jev.classificador import classificar_emocoes
from equilibrium.jev.safeguard import classificar_risco

_LOG = logging.getLogger("equilibrium.jev")

# Quantas falas humanas anteriores entram na confirmação de uma escalada tardia.
FALAS_CONTEXTO = 4


class TriagemJEV:
    """Triagem de risco com o JEV. Falha técnica vira `INDISPONIVEL`, nunca `LIBERA`."""

    def __init__(self, classificar: Callable[[str], bool | None] = classificar_risco):
        self._classificar = classificar

    def avaliar(self, texto: str) -> DecisaoTriagem:
        return _decisao(self._classificar(texto))

    def avaliar_contexto(self, historico: list[Mensagem], texto: str) -> DecisaoTriagem:
        # Só falas humanas: respostas do assistente não são evidência de risco da pessoa.
        falas = [m.texto for m in historico if m.papel is Papel.PESSOA][-FALAS_CONTEXTO:]
        return _decisao(self._classificar("\n".join([*falas, texto])))


class ClassificacaoJEV:
    """Classificação emocional do trecho de um Momento.

    `filtro` (opcional) remove identificadores antes do envio ao JEV. Se o filtro estiver
    habilitado e falhar, o envio é suspenso e a classificação fica `indisponivel`.
    """

    def __init__(
        self,
        classificar: Callable[[str], tuple[str, list]] = classificar_emocoes,
        filtro: Callable[[str], str] | None = None,
    ):
        self._classificar = classificar
        self._filtro = filtro

    def classificar(self, trecho: str) -> ResultadoClassificacao:
        texto = trecho
        if self._filtro is not None:
            try:
                texto = self._filtro(trecho)
            except Exception:  # noqa: BLE001 - qualquer falha suspende o envio
                _LOG.warning("Filtro de identificadores falhou: envio ao JEV suspenso.")
                return ResultadoClassificacao(EstadoClassificacao.INDISPONIVEL)
        try:
            estado, emocoes = self._classificar(texto)
        except Exception:  # noqa: BLE001
            _LOG.warning("Classificação emocional falhou.")
            return ResultadoClassificacao(EstadoClassificacao.INDISPONIVEL)
        return ResultadoClassificacao(
            EstadoClassificacao(estado),
            tuple(Emocao(e["rotulo"], e["grupo"], e["score"], e.get("origem", "classificada")) for e in emocoes),
        )


def classificacao_jev_padrao() -> ClassificacaoJEV:
    """Classificador do serviço de turno. O filtro de identificadores liga com
    FILTRO_IDENTIFICADORES_JEV=1 no .env, depois da comparação com o dataset do QA_JEV."""
    if os.getenv("FILTRO_IDENTIFICADORES_JEV", "0") == "1":
        from equilibrium.privacidade.identificadores import remover_identificadores

        return ClassificacaoJEV(filtro=remover_identificadores)
    return ClassificacaoJEV()


def _decisao(risco: bool | None) -> DecisaoTriagem:
    if risco is None:
        return DecisaoTriagem.INDISPONIVEL
    return DecisaoTriagem.ALERTA if risco else DecisaoTriagem.LIBERA
