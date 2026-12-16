"""Ciclo de vida da conta (B6.4): `POST /v1/me/exportacoes` e `DELETE /v1/me`.

Só abrem em `local` e `homologacao`, ou com `EQ_CONTA_CICLO_DE_VIDA=1`: a spec exige aprovar prazos e forma de
entrega antes de abrir estes endpoints ao público (§6). Fora disso respondem 404, como se não existissem.
A exportação é síncrona e devolve os dados da própria conta; a exclusão bloqueia a conta antes de purgar.
"""

from __future__ import annotations

import os
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from equilibrium.api import auditoria
from equilibrium.api.deps import ContextoDep
from equilibrium.bordas import ambiente
from equilibrium.bordas.erros import EntradaInvalida, NaoEncontrado
from equilibrium.dominio import tipos as t

router = APIRouter()
_PAGINA = 100


def _habilitado() -> None:
    if ambiente.resolvido() in (ambiente.LOCAL, ambiente.HOMOLOGACAO) or os.getenv("EQ_CONTA_CICLO_DE_VIDA") == "1":
        return
    raise NaoEncontrado("recurso não encontrado")


Habilitado = Annotated[None, Depends(_habilitado)]


class ExportacaoResposta(BaseModel):
    id: str
    estado: str = "concluida"
    dados: dict[str, Any]


class ExclusaoRequest(BaseModel):
    confirmar_exclusao: bool = False


class ExclusaoResposta(BaseModel):
    estado: str = "concluida"


def _paginas(buscar):
    cursor = None
    while True:
        pagina = buscar(cursor)
        yield from pagina.itens
        cursor = pagina.proximo_cursor
        if not cursor:
            return


def _coletar(request: Request, contexto: t.Contexto) -> dict:
    from equilibrium.api.rotas import MensagemResposta
    from equilibrium.api.rotas_momentos import MomentoResposta
    from equilibrium.api.rotas_perfil import MemoriaResposta
    from equilibrium.api.rotas_relatorios import RelatorioResposta

    estado = request.app.state
    saida: dict[str, list] = {"memorias": [], "momentos": [], "relatorios": [], "mensagens": []}
    if estado.perfil_repo is not None:
        saida["memorias"] = [MemoriaResposta.model_validate(m).model_dump(mode="json")
                             for m in estado.perfil_repo.listar(contexto.usuario_id, None)]
    if estado.momento_repo is not None:
        saida["momentos"] = [MomentoResposta.model_validate(m).model_dump(mode="json")
                             for m in _paginas(lambda c: estado.momento_repo.listar(
                                 contexto.diario_id, None, None, None, c, _PAGINA))]
    if estado.job_repo is not None:
        saida["relatorios"] = [RelatorioResposta.model_validate(r).model_dump(mode="json")
                               for r in estado.job_repo.listar(contexto.diario_id)]
    if estado.repo is not None:
        conversa = estado.repo.obter_ativa(contexto.usuario_id)
        if conversa is not None:
            saida["mensagens"] = [MensagemResposta.model_validate(m).model_dump(mode="json")
                                  for m in _paginas(lambda c: estado.repo.listar_mensagens(conversa.id, c))]
    return saida


@router.post("/v1/me/exportacoes", response_model=ExportacaoResposta, status_code=201)
def exportar(_: Habilitado, request: Request, contexto: ContextoDep) -> ExportacaoResposta:
    """Exporta os dados da própria conta (memórias, Momentos, relatórios e a conversa ativa)."""
    exportacao_id = f"exp_{uuid.uuid4()}"
    with auditoria.auditado(request, contexto, "conta.exportar", "conta", exportacao_id):
        dados = _coletar(request, contexto)
    return ExportacaoResposta(id=exportacao_id, dados=dados)


@router.delete("/v1/me", response_model=ExclusaoResposta)
def excluir_conta(_: Habilitado, corpo: ExclusaoRequest, request: Request, contexto: ContextoDep) -> ExclusaoResposta:
    """Bloqueia a conta e depois apaga PostgreSQL e ChromaDB. Falha no meio: a conta segue bloqueada e a purga é retomável."""
    if not corpo.confirmar_exclusao:
        raise EntradaInvalida("Confirme a exclusão da conta.", codigo="confirmacao_obrigatoria")
    conta = getattr(request.app.state, "conta_repo", None)
    if conta is None:
        raise RuntimeError("ContaRepo não configurado no app")
    with auditoria.auditado(request, contexto, "conta.excluir", "conta", None):
        conta.excluir(contexto.usuario_id, contexto.diario_id)
    return ExclusaoResposta()
