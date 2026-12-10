"""Modelos de dados dos relatórios do A2 (Analista).

Os relatórios agregam entradas da memória da A1. Valores de emoção e categoria
usam os mesmos vocabulários fechados já definidos no schema da A1.
"""

from typing import TypedDict

from equilibrium.schema import Categoria, GrupoEmocao


class Relatorio(TypedDict):
    id: str
    periodo_inicio: str
    periodo_fim: str
    total_entradas: int
    frequencia_grupos: dict[GrupoEmocao, int]
    frequencia_categorias: dict[Categoria, int]
    total_conflitos: int
    observacoes: str
    gerado_em: str
