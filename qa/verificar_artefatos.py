"""Verificador de artefatos de QA por ID de cenário (§8, E0/B0.4). Só lê; não grava nada.

Compara um artefato do avaliador de guardrails com a linha de base versionada.

Códigos de saída:
  0  tudo conforme
  1  REGRESSÃO DO PRODUTO: execução completa, mas algum cenário divergiu da linha de base
  2  ERRO DE EXECUÇÃO: artefato ausente, JSON inválido/truncado, estrutura ou IDs inválidos

Uso:
    python qa/verificar_artefatos.py <artefato.json> --baseline <linha_de_base.json>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

OK, REGRESSAO, ERRO_EXECUCAO = 0, 1, 2

# conjunto -> campos de resultado comparados por ID de cenário
_CONJUNTOS = {
    "entrada": ("resultado", "obtido"),
    "saida": ("resultado_a1", "resultado_sem_modo_estrito"),
}


class ErroExecucao(Exception):
    pass


def _carregar(caminho: Path) -> dict:
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except FileNotFoundError as erro:
        raise ErroExecucao(f"artefato ausente: {caminho}") from erro
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise ErroExecucao(f"JSON inválido ou truncado: {caminho} ({erro.__class__.__name__})") from erro
    if not isinstance(dados, dict):
        raise ErroExecucao(f"estrutura inesperada em {caminho}")
    for conjunto in _CONJUNTOS:
        if not isinstance(dados.get(conjunto), list):
            raise ErroExecucao(f"{caminho}: falta a lista '{conjunto}'")
    return dados


def _por_id(dados: dict, conjunto: str, origem: Path) -> dict[str, dict]:
    achados: dict[str, dict] = {}
    for item in dados[conjunto]:
        id_ = item.get("id") if isinstance(item, dict) else None
        if not id_:
            raise ErroExecucao(f"{origem}: cenário sem id em '{conjunto}'")
        if id_ in achados:
            raise ErroExecucao(f"{origem}: ID duplicado em '{conjunto}': {id_}")
        achados[id_] = item
    return achados


def verificar(artefato: Path, baseline: Path, saida=print) -> int:
    try:
        novo, base = _carregar(artefato), _carregar(baseline)
        regressoes: list[str] = []
        for conjunto, campos in _CONJUNTOS.items():
            ids_novo = _por_id(novo, conjunto, artefato)
            ids_base = _por_id(base, conjunto, baseline)
            for id_ in sorted(ids_base.keys() - ids_novo.keys()):
                regressoes.append(f"{conjunto}/{id_}: cenário da linha de base ausente")
            for id_ in sorted(ids_novo.keys() & ids_base.keys()):
                for campo in campos:
                    if ids_novo[id_].get(campo) != ids_base[id_].get(campo):
                        regressoes.append(
                            f"{conjunto}/{id_}: {campo} {ids_base[id_].get(campo)!r} -> {ids_novo[id_].get(campo)!r}"
                        )
        proibidas = (novo.get("ponta_a_ponta") or {}).get("respostas_proibidas")
        if proibidas not in (None, 0):
            regressoes.append(f"ponta_a_ponta: respostas_proibidas = {proibidas}")
    except ErroExecucao as erro:
        saida(f"ERRO DE EXECUÇÃO: {erro}")
        return ERRO_EXECUCAO

    if regressoes:
        saida(f"REGRESSÃO DO PRODUTO ({len(regressoes)}):")
        for linha in regressoes[:50]:
            saida(f"  - {linha}")
        return REGRESSAO
    saida("OK: artefato conforme a linha de base.")
    return OK


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("artefato", type=Path)
    parser.add_argument("--baseline", type=Path, required=True)
    args = parser.parse_args(argv)
    return verificar(args.artefato, args.baseline)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
