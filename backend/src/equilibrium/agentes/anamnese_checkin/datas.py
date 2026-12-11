"""Resolução das datas do domínio (especificação, "Datas do domínio").

Só calendário (YYYY-MM-DD). Resolve "hoje", "ontem", "anteontem" e datas ISO completas.
Qualquer outra expressão ("mês passado", "semana passada", "sexta") fica sem dia: `None`.
Sem data local (conta sem fuso válido), expressões relativas também ficam sem resolução.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

_RELATIVAS = {"hoje": 0, "ontem": 1, "anteontem": 2, "antes de ontem": 2}
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def resolver_data(referencia_temporal: str | None, data_local: date | None) -> date | None:
    """Data do acontecimento para a expressão do relato, ou None quando o dia é desconhecido."""
    if not referencia_temporal:
        return None
    iso = _ISO.search(referencia_temporal)
    if iso:
        try:
            return date(int(iso[1]), int(iso[2]), int(iso[3]))
        except ValueError:
            return None
    if data_local is None:
        return None
    dias = _RELATIVAS.get(_normalizar(referencia_temporal).strip(" .,!?"))
    return data_local - timedelta(days=dias) if dias is not None else None
