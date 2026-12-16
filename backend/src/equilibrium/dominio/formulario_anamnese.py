"""Esquema versionado do questionário de onboarding (`dominio/formularios/*.json`).

Uma versão publicada é imutável: mudar o questionário cria outro arquivo (`anamnese-v2`). O hash do
conteúdo entra no manifesto de execução. Campos `sensivel` dependem de uma flag de configuração.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from equilibrium.bordas import ambiente
from equilibrium.dominio import tipos as t

PASTA = Path(__file__).parent / "formularios"
VERSAO_ATUAL = "anamnese-v2"


def _arquivo(versao: str) -> Path:
    return PASTA / f"{versao}.json"


def versoes_disponiveis() -> list[str]:
    return sorted(p.stem for p in PASTA.glob("*.json"))


def hash_do_esquema(versao: str = VERSAO_ATUAL) -> str:
    return hashlib.sha256(_arquivo(versao).read_bytes()).hexdigest()


def carregar(versao: str = VERSAO_ATUAL) -> t.FormularioAnamnese:
    bruto = json.loads(_arquivo(versao).read_text(encoding="utf-8"))
    campos = tuple(
        t.CampoAnamnese(
            campo_id=c["id_campo"], chave_semantica=c["chave_semantica"], tipo=c["tipo"],
            tipo_memoria=c["tipo_memoria"], modelo_texto=c["modelo_texto"],
            regras={**c.get("regras", {}), "obrigatorio": bool(c.get("obrigatorio", False))},
            ordem=c.get("ordem", 0), pergunta=c.get("pergunta", ""), uso=c.get("uso", ""),
            sensivel=bool(c.get("sensivel", False)),
        )
        for c in bruto["campos"]
    )
    return t.FormularioAnamnese(versao=bruto["versao"], campos=campos)


def campo_ligado(campo: t.CampoAnamnese) -> bool:
    """Campo sensível só existe com a flag ligada. Valor explícito (`1`/`0`) vence o padrão do ambiente:
    ligado em `local` e `homologacao`, desligado em produção e em ambiente desconhecido."""
    if not campo.sensivel:
        return True
    nome = campo.regras.get("flag")
    if not nome:
        return False
    explicito = os.getenv(nome, "").strip().casefold()
    if explicito in ("1", "true", "sim", "on"):
        return True
    if explicito in ("0", "false", "nao", "não", "off"):
        return False
    return ambiente.resolvido() in (ambiente.LOCAL, ambiente.HOMOLOGACAO)


def visivel(formulario: t.FormularioAnamnese) -> t.FormularioAnamnese:
    """O formulário sem os campos desligados por configuração."""
    return t.FormularioAnamnese(
        versao=formulario.versao, estado=formulario.estado,
        campos=tuple(c for c in formulario.campos if campo_ligado(c)),
    )
