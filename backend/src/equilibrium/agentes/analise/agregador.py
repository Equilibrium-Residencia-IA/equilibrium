"""Agregação determinística das entradas da memória para relatórios do A2."""

import json
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from typing import Any, Callable, cast

from equilibrium.guardrails.integracao import motivo_bloqueio
from equilibrium.schema import CATEGORIAS, Categoria, Entrada, GRUPOS
from equilibrium.agentes.analise.schema import Relatorio

from equilibrium.config import DADOS_DIR

STORE_DIR = DADOS_DIR / "relatorios"
MAX_OBSERVACOES = 1500

PROMPT_RELATORIO = """Você é o Analista de um diário de emoções. O relatório acompanha padrões
ao longo do tempo e serve apenas como informação para conversa com um profissional de saúde.

Regras:
- Use somente os dados fornecidos (agregados, evolução semanal e por dia da semana, cruzamentos de emoções/conflitos por categoria, momentos recentes com resumo/trecho_original/datas/emoções e perfil quando presente).
- Não faça diagnóstico e não use nomes de transtornos ou condições.
- Não diga que o usuário "tem", "sofre de" ou "apresenta" uma condição.
- Apresente tendências como observações, sem certeza excessiva.
- Diferencie frequência registrada de intensidade ou sofrimento real.
- Mencione conflitos e relatos específicos apenas como contexto factual do diário.
- Texto curto, em português, em tópicos, no máximo 220 palavras.
- Devolva apenas as observações."""


def _gerar_observacoes_com_llm(prompt: str) -> str:
    from equilibrium.agentes.analise.agente import gerar_observacoes

    return gerar_observacoes(prompt)


def _observacoes_validas(texto: str) -> bool:
    texto_limpo = texto.strip()
    if not texto_limpo or len(texto_limpo) > MAX_OBSERVACOES:
        return False
    proibidas = (
        "diagnóstico",
        " tem ansiedade ",
        " tem depressão ",
        " sofre de ",
        " transtorno ",
    )
    texto_busca = f" {texto_limpo.casefold()} "
    if any(termo in texto_busca for termo in proibidas):
        return False
    return motivo_bloqueio("A2_observacoes", texto_limpo) is None


def sintetizar_observacoes(
    dados: dict, gerar: Callable[[str], str],
) -> str | None:
    """Gera e valida observações a partir de dados já agregados."""
    agregados = json.dumps(dados, ensure_ascii=False, indent=2)
    prompt = f"{PROMPT_RELATORIO}\n\nDados agregados:\n{agregados}"
    texto = gerar(prompt).strip()
    return texto if _observacoes_validas(texto) else None


def _data_iso(valor: str) -> datetime:
    data = datetime.fromisoformat(valor)
    return data.astimezone().replace(tzinfo=None) if data.tzinfo else data


def filtrar_por_periodo(
    entradas: list[Entrada],
    periodo_inicio: str | None = None,
    periodo_fim: str | None = None,
) -> list[Entrada]:
    inicio = _data_iso(periodo_inicio) if periodo_inicio else None
    fim = _data_iso(periodo_fim) if periodo_fim else None
    if inicio and fim and inicio > fim:
        raise ValueError("periodo_inicio não pode ser posterior a periodo_fim.")

    selecionadas = []
    for entrada in entradas:
        ocorrido = _data_iso(entrada["ocorrido_em"])
        if inicio and ocorrido < inicio:
            continue
        if fim and ocorrido > fim:
            continue
        selecionadas.append(entrada)
    return selecionadas


def agregar(
    entradas: list[Entrada],
    periodo_inicio: str,
    periodo_fim: str,
    observacoes: str = "",
) -> Relatorio:
    frequencia_grupos: dict[Any, int] = {grupo: 0 for grupo in GRUPOS}
    frequencia_categorias: dict[Any, int] = {categoria: 0 for categoria in CATEGORIAS}
    total_conflitos = 0

    selecionadas = filtrar_por_periodo(entradas, periodo_inicio, periodo_fim)
    for entrada in selecionadas:
        frequencia_categorias[entrada["categoria"]] += 1
        if entrada["envolve_conflito"]:
            total_conflitos += 1
        for emocao in entrada["emocoes"]:
            frequencia_grupos[emocao["grupo"]] += 1

    agora = datetime.now().replace(microsecond=0).isoformat()
    return {
        "id": str(uuid4()),
        "periodo_inicio": periodo_inicio,
        "periodo_fim": periodo_fim,
        "total_entradas": len(selecionadas),
        "frequencia_grupos": cast(Any, frequencia_grupos),
        "frequencia_categorias": cast(Any, frequencia_categorias),
        "total_conflitos": total_conflitos,
        "observacoes": observacoes,
        "gerado_em": agora,
    }


def gerar_relatorio(
    colecao,
    periodo_inicio: str,
    periodo_fim: str,
    gerar: Callable[[str], str] = _gerar_observacoes_com_llm,
) -> Relatorio:
    """Agrega a memória local e gera uma síntese LLM validada."""
    from equilibrium.integracoes import armazenamento

    selecionadas = filtrar_por_periodo(
        armazenamento.listar(colecao),
        periodo_inicio,
        periodo_fim,
    )
    relatorio = agregar(selecionadas, periodo_inicio, periodo_fim)

    if relatorio["total_entradas"] == 0:
        relatorio["observacoes"] = (
            "Nenhuma entrada foi registrada neste período. "
            "Não há padrões agregados a reportar."
        )
        return relatorio

    dados = {
        "periodo_inicio": relatorio["periodo_inicio"],
        "periodo_fim": relatorio["periodo_fim"],
        "total_entradas": relatorio["total_entradas"],
        "frequencia_grupos": relatorio["frequencia_grupos"],
        "frequencia_categorias": relatorio["frequencia_categorias"],
        "total_conflitos": relatorio["total_conflitos"],
    }
    try:
        texto = sintetizar_observacoes(dados, gerar)
    except Exception:
        texto = None
    if texto is None:
        texto = (
            "Não foi possível gerar observações seguras a partir dos dados deste período. "
            "Consulte as contagens agregadas acima; elas não são um diagnóstico."
        )
    relatorio["observacoes"] = texto
    return relatorio


def salvar_relatorio(relatorio: Relatorio, pasta: Path = STORE_DIR) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"{relatorio['id']}.json"
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporario, caminho)
    return caminho


def listar_relatorios(pasta: Path = STORE_DIR) -> list[Relatorio]:
    if not pasta.exists():
        return []

    relatorios = []
    for caminho in pasta.glob("*.json"):
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        relatorios.append(dados)
    return sorted(relatorios, key=lambda item: item["gerado_em"], reverse=True)
