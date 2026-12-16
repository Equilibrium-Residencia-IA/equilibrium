"""Auditoria de dados na borda HTTP (item 37): um evento sem conteúdo por operação sobre dados da pessoa.

`auditado(...)` envolve a operação e grava `ok` ou o desfecho do erro (`conflito`, `nao_encontrado`, `invalido`,
`indisponivel`, `erro`). Gravar a auditoria nunca derruba a operação: falha vira um log sem conteúdo.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager

from fastapi import Request

from equilibrium.bordas.erros import Conflito, EntradaInvalida, NaoEncontrado
from equilibrium.bordas.logs import evento
from equilibrium.dominio import tipos as t

_LOG = logging.getLogger(__name__)


def _resultado(erro: BaseException) -> str:
    if isinstance(erro, Conflito):
        return "conflito"
    if isinstance(erro, NaoEncontrado):
        return "nao_encontrado"
    if isinstance(erro, EntradaInvalida):
        return "invalido"
    if isinstance(erro, (ConnectionError, TimeoutError)):
        return "indisponivel"
    return "erro"


def registrar(request: Request, contexto: t.Contexto, acao: str, recurso_tipo: str, recurso_id: str | None,
              resultado: str = "ok") -> None:
    auditoria = getattr(request.app.state, "auditoria", None)
    if auditoria is None:
        return
    try:
        auditoria.registrar(contexto.usuario_id, acao, recurso_tipo, recurso_id, resultado, contexto.request_id)
    except Exception as erro:  # noqa: BLE001 - auditar não pode derrubar a operação
        evento(_LOG, "auditoria.falhou", acao=acao, erro=type(erro).__name__)


@contextmanager
def auditado(request: Request, contexto: t.Contexto, acao: str, recurso_tipo: str, recurso_id: str | None = None):
    resultado = "ok"
    try:
        yield
    except BaseException as erro:
        resultado = _resultado(erro)
        raise
    finally:
        registrar(request, contexto, acao, recurso_tipo, recurso_id, resultado)


_ACAO_DE_EFEITO = {
    "momento_criado": ("momento.criar", "momento"),
    "momento_atualizado": ("momento.editar", "momento"),
    "memoria_perfil_criada": ("perfil.criar", "memoria"),
    "memoria_perfil_atualizada": ("perfil.editar", "memoria"),
}


def registrar_efeitos(request: Request, contexto: t.Contexto, efeitos) -> None:
    """Efeitos que o agente confirmou num turno (criação e edição por conversa) viram eventos, sem texto."""
    for efeito in efeitos:
        acao = _ACAO_DE_EFEITO.get(efeito.tipo)
        if acao:
            registrar(request, contexto, acao[0], acao[1], efeito.recurso_id)
