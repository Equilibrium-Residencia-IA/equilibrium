"""`POST /v1/apoio-proximo` (§3, §4): busca de UPA, UBS e CAPS depois de um alerta.

Regras:
- o turno precisa ser da conta, estar no Chat ativo e ter terminado em
  `interrompido_por_risco` (alerta confirmado). Turno ausente, de outra conta ou de um Chat
  substituído → 404; turno próprio sem alerta ou fora da janela de 15 minutos → 409;
- coordenadas finitas e nos intervalos válidos (senão 422);
- limite de buscas por usuário (429), para controlar abuso e custo;
- a consulta roda aqui, fora do agente e do broker. As coordenadas não são gravadas nem
  vão para logs; o log registra só estado, duração e categorias indisponíveis.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from equilibrium.api.deps import obter_contexto, obter_repo
from equilibrium.bordas.erros import Conflito, NaoEncontrado
from equilibrium.bordas.provedores import provedor_habilitado
from equilibrium.dominio import tipos as t
from equilibrium.dominio.portas import ChatRepo

router = APIRouter()
_LOG = logging.getLogger("equilibrium.apoio")

ContextoDep = Annotated[t.Contexto, Depends(obter_contexto)]
RepoDep = Annotated[ChatRepo, Depends(obter_repo)]

# Configuração (§4): validade proposta de 15 minutos e um limite simples por usuário.
JANELA = timedelta(minutes=int(os.getenv("APOIO_JANELA_MINUTOS", "15")))
LIMITE_BUSCAS = int(os.getenv("APOIO_LIMITE_BUSCAS", "5"))
LIMITE_JANELA_SEGUNDOS = int(os.getenv("APOIO_LIMITE_JANELA_SEGUNDOS", "600"))


class ApoioRequest(BaseModel):
    turno_id: str
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


class UnidadeResposta(BaseModel):
    id: str
    categoria: str
    nome: str
    endereco: str
    distancia_metros: int
    link_mapa: str | None = None


class ApoioResposta(BaseModel):
    estado: t.EstadoApoio
    categorias_indisponiveis: list[str] = Field(default_factory=list)
    unidades: list[UnidadeResposta] = Field(default_factory=list)


class LimitadorPorUsuario:
    """Janela deslizante em memória. Basta para o servidor único da primeira versão (§7)."""

    def __init__(self, limite: int = LIMITE_BUSCAS, janela_segundos: int = LIMITE_JANELA_SEGUNDOS):
        self.limite, self.janela = limite, janela_segundos
        self._chamadas: dict[str, deque] = defaultdict(deque)
        self._trava = threading.Lock()

    def permitir(self, usuario_id: str) -> bool:
        agora = time.monotonic()
        with self._trava:
            if len(self._chamadas) > 1024:
                expirados = [k for k, v in self._chamadas.items() if not v or agora - v[-1] > self.janela]
                for k in expirados:
                    del self._chamadas[k]
            fila = self._chamadas[usuario_id]
            while fila and agora - fila[0] > self.janela:
                fila.popleft()
            if len(fila) >= self.limite:
                return False
            fila.append(agora)
            return True


def _conflito(mensagem: str, codigo: str) -> Conflito:
    erro = Conflito(mensagem)
    erro.codigo = codigo
    return erro


@router.post("/v1/apoio-proximo", response_model=ApoioResposta)
def apoio_proximo(corpo: ApoioRequest, request: Request, contexto: ContextoDep, repo: RepoDep):
    turno = repo.obter_turno(corpo.turno_id)
    conversa = repo.obter_ativa(contexto.usuario_id)
    if turno is None or conversa is None or turno.conversa_id != conversa.id:
        raise NaoEncontrado("turno não encontrado")
    if turno.estado != "interrompido_por_risco":
        raise _conflito("o turno não tem alerta de triagem", "sem_elegibilidade")
    criado = datetime.fromisoformat(turno.criado_em) if turno.criado_em else None
    if criado is None or datetime.now(timezone.utc) - criado > JANELA:
        raise _conflito("a busca de apoio próximo expirou para este turno", "elegibilidade_expirada")

    limitador = getattr(request.app.state, "limitador_apoio", None)
    if limitador is not None and not limitador.permitir(contexto.usuario_id):
        return JSONResponse(status_code=429, content={
            "codigo": "limite", "mensagem": "Muitas buscas em pouco tempo.", "request_id": contexto.request_id,
        })

    places = getattr(request.app.state, "places", None)
    inicio = time.perf_counter()
    if places is None or not provedor_habilitado("places"):
        resultado = t.ResultadoApoioProximo(estado="indisponivel")
    else:
        try:
            resultado = places.buscar(corpo.latitude, corpo.longitude)
        except Exception:  # noqa: BLE001 - a orientação do alerta continua valendo
            resultado = t.ResultadoApoioProximo(estado="indisponivel")
    _LOG.info("apoio_proximo turno=%s estado=%s indisponiveis=%s duracao_ms=%.0f", turno.id, resultado.estado,
              ",".join(resultado.categorias_indisponiveis), (time.perf_counter() - inicio) * 1000)
    return ApoioResposta(
        estado=resultado.estado,
        categorias_indisponiveis=list(resultado.categorias_indisponiveis),
        unidades=[UnidadeResposta(**u.__dict__) for u in resultado.unidades],
    )
