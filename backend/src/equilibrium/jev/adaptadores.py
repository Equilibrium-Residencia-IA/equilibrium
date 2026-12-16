"""Adaptadores do JEV para as portas `Triagem` e `Classificacao` do domínio.

Reaproveitam a lógica atual (`safeguard.classificar_risco` e `classificador.classificar_emocoes`)
sem mudar limiares, perguntas ou critérios. Mudança de política exige revisão própria.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable

from equilibrium.dominio import tipos as t
from equilibrium.jev.classificador import classificar_emocoes
from equilibrium.jev.safeguard import classificar_risco

from equilibrium.bordas.logs import evento  # noqa: E402

_LOG = logging.getLogger("equilibrium.jev")

# Quantas falas humanas anteriores entram na confirmação de uma escalada tardia.
FALAS_CONTEXTO = 4


class TriagemJEV:
    """Triagem de risco com o JEV. Falha técnica vira `indisponivel`, nunca `liberado`."""

    def __init__(
        self,
        classificar: Callable[[str], bool | None] = classificar_risco,
        filtro: Callable[[str], str] | None = None,
    ):
        self._classificar = classificar
        self._filtro = filtro  # desidentificação por destino; falha suspende o envio (triagem_indisponivel)

    def avaliar(self, mensagem: str) -> t.DecisaoTriagem:
        return _decisao(self._chamar(mensagem))

    def avaliar_contexto(self, historico: list[str], mensagem: str) -> t.DecisaoTriagem:
        # Só falas humanas entram aqui: respostas do assistente não são evidência de risco.
        return _decisao(self._chamar("\n".join([*historico[-FALAS_CONTEXTO:], mensagem])))

    def _chamar(self, texto: str) -> bool | None:
        try:
            if self._filtro is not None:
                texto = self._filtro(texto)
            return self._classificar(texto)
        except Exception:  # noqa: BLE001 - inclui falha do filtro: nada sai com texto bruto
            evento(_LOG, "jev.triagem_falhou", nivel=logging.WARNING)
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
                evento(_LOG, "jev.filtro_falhou_envio_suspenso", nivel=logging.WARNING)
                return "indisponivel", []
        try:
            estado, emocoes = self._classificar(texto)
        except Exception:  # noqa: BLE001
            evento(_LOG, "jev.classificacao_falhou", nivel=logging.WARNING)
            return "indisponivel", []
        if estado not in ("classificada", "sem_rotulo", "indisponivel"):
            return "indisponivel", []
        return estado, list(emocoes)


def classificacao_jev_padrao() -> ClassificacaoJEV:
    """Classificador do serviço de turno. O filtro segue a matriz por destino (`privacidade/politica.json`);
    `FILTRO_IDENTIFICADORES_JEV=0|1` sobrescreve."""
    from equilibrium.privacidade.desidentificacao import filtro_para

    return ClassificacaoJEV(filtro=filtro_para("jev_classificacao"))


def triagem_jev_padrao() -> TriagemJEV:
    """Triagem do serviço de turno. O filtro só liga com o relatório de regressão da matriz (decisão 6)."""
    from equilibrium.privacidade.desidentificacao import filtro_para

    return TriagemJEV(filtro=filtro_para("jev_triagem"))


def _decisao(risco: bool | None) -> t.DecisaoTriagem:
    if risco is None:
        return "indisponivel"
    return "alerta" if risco else "liberado"
