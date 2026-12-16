"""IDs públicos opacos com prefixo de tipo (§3, decisão 8). Só na borda HTTP: o banco continua com UUID.

Saída: um UUID cru vira `<prefixo>_<uuid>`. Entrada: `<prefixo>_<uuid>` do tipo certo vira o UUID; o UUID
cru ainda é aceito; um prefixo de outro tipo vira um UUID que nunca existe (o recurso responde 404, sem
revelar que o ID é de outro tipo). IDs que não são UUID (ex.: `rel_...`, IDs de teste) passam sem mudança.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated

from pydantic import AfterValidator, PlainSerializer

PREFIXOS = {"conversa": "cnv", "turno": "trn", "acao": "act", "momento": "mom", "memoria": "mem",
            "mensagem": "msg", "usuario": "usr", "diario": "dia", "job": "job"}
_TODOS = "|".join(PREFIXOS.values())
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_PUBLICO = re.compile(rf"^({_TODOS})_({_UUID})$")
INEXISTENTE = "00000000-0000-0000-0000-000000000000"


def _eh_uuid(valor: str) -> bool:
    try:
        uuid.UUID(valor)
        return len(valor) == 36
    except ValueError:
        return False


def publico(prefixo: str, interno):
    """ID para a API. Valores vazios, já prefixados ou que não são UUID ficam como estão."""
    if isinstance(interno, str) and _eh_uuid(interno):
        return f"{prefixo}_{interno}"
    return interno


def interno(prefixo: str, valor):
    """ID para o domínio (ver a regra no cabeçalho do módulo)."""
    if not isinstance(valor, str):
        return valor
    achado = _PUBLICO.match(valor)
    if achado is None:
        return valor
    return achado.group(2) if achado.group(1) == prefixo else INEXISTENTE


def _saida(prefixo: str):
    return PlainSerializer(lambda v: publico(prefixo, v), return_type=str | None, when_used="json-unless-none")


def _entrada(prefixo: str):
    return AfterValidator(lambda v: interno(prefixo, v))


# Tipos para os esquemas: `IdTurno` serializa com prefixo; `EntradaTurno` converte o ID recebido.
IdConversa = Annotated[str, _saida("cnv")]
IdTurno = Annotated[str, _saida("trn")]
IdAcao = Annotated[str, _saida("act")]
IdMomento = Annotated[str, _saida("mom")]
IdMemoria = Annotated[str, _saida("mem")]
IdMensagem = Annotated[str, _saida("msg")]
IdUsuario = Annotated[str, _saida("usr")]
IdDiario = Annotated[str, _saida("dia")]
IdJob = Annotated[str, _saida("job")]
EntradaConversa = Annotated[str, _entrada("cnv")]
EntradaTurno = Annotated[str, _entrada("trn")]
EntradaMemoria = Annotated[str, _entrada("mem")]
EntradaMomento = Annotated[str, _entrada("mom")]
EntradaAcao = Annotated[str, _entrada("act")]

DESCRICAO = (
    "IDs públicos são opacos e levam o prefixo do tipo: `cnv_` (conversa), `trn_` (turno), `act_` (ação), "
    "`mom_` (Momento), `mem_` (memória do Perfil), `msg_` (mensagem), `usr_` (conta), `dia_` (diário), `job_` "
    "(job) e `rel_` (relatório). O prefixo não é validado como sentido: use o ID exatamente como a API o devolve. "
    "Um ID de outro tipo em uma rota responde 404."
)
