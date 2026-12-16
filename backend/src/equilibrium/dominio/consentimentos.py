"""Consentimento dos Termos (decisão 10a, §6): duas finalidades separadas, por versão do termo.

O aceite vale só para a versão vigente: ao publicar um termo novo (`TERMOS_VERSAO`), o aceite anterior deixa de
completar o consentimento e a pessoa precisa aceitar de novo. O registro guarda finalidade, versão e data; nada de
conteúdo pessoal. O texto dos termos depende de revisão jurídica (§6).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

VERSAO_PADRAO = "termos-v1"
TERMOS_E_PRIVACIDADE = "termos_e_privacidade"
DADOS_DE_SAUDE = "dados_de_saude"
FINALIDADES = (TERMOS_E_PRIVACIDADE, DADOS_DE_SAUDE)


def versao_vigente() -> str:
    return os.getenv("TERMOS_VERSAO", "").strip() or VERSAO_PADRAO


@dataclass(frozen=True)
class Consentimento:
    finalidade: str
    versao: str
    aceito_em: datetime


class ConsentimentoRepo(Protocol):
    def listar(self, usuario_id: str) -> list[Consentimento]:
        """Consentimentos ativos (não revogados) da conta, de qualquer versão."""
        ...

    def aceitar(self, usuario_id: str, versao: str, finalidades: list[str], request_id: str | None) -> None:
        """Registra o aceite. Repetir um aceite ativo não muda a data; reaceitar um revogado o reativa."""
        ...

    def revogar(self, usuario_id: str, finalidade: str, versao: str) -> bool:
        """Retira o consentimento. `False` quando não havia um ativo."""
        ...


def vigentes(itens: list[Consentimento], versao: str | None = None) -> list[Consentimento]:
    versao = versao or versao_vigente()
    return [i for i in itens if i.versao == versao]


def completo(itens: list[Consentimento], versao: str | None = None) -> bool:
    aceitas = {i.finalidade for i in vigentes(itens, versao)}
    return all(f in aceitas for f in FINALIDADES)


class FakeConsentimentoRepo:
    """Em memória, para os testes da API sem banco."""

    def __init__(self) -> None:
        self._itens: dict[tuple[str, str, str], Consentimento] = {}
        self.request_ids: dict[tuple[str, str, str], str | None] = {}

    def listar(self, usuario_id: str) -> list[Consentimento]:
        return sorted((c for (u, _, _), c in self._itens.items() if u == usuario_id), key=lambda c: c.aceito_em)

    def aceitar(self, usuario_id: str, versao: str, finalidades: list[str], request_id: str | None) -> None:
        for f in finalidades:
            chave = (usuario_id, f, versao)
            if chave not in self._itens:  # aceite ativo repetido não muda a data
                self._itens[chave] = Consentimento(f, versao, datetime.now(timezone.utc))
                self.request_ids[chave] = request_id

    def revogar(self, usuario_id: str, finalidade: str, versao: str) -> bool:
        return self._itens.pop((usuario_id, finalidade, versao), None) is not None
