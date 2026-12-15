"""Carrega e valida a tabela de guardrails por agente e os textos fixos."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .regras import REGRAS_SAIDA, TODAS_AS_REGRAS, avaliar

PACOTE = Path(__file__).resolve().parent
CONFIG_PADRAO = PACOTE / "config" / "guardrails_por_agente.json"
TEXTOS_PADRAO = PACOTE / "config" / "textos_fixos.json"


class ConfigInvalida(ValueError):
    pass


@dataclass(frozen=True)
class PoliticaLado:
    acao: str
    regras: tuple[str, ...]
    texto: str | None = None
    instrucao: str | None = None
    escalar_se_termo_clinico: bool = False


@dataclass(frozen=True)
class PoliticaAgente:
    agente: str
    descricao: str
    entrada: dict[str, PoliticaLado]  # guardrail -> política
    saida: dict[str, PoliticaLado]


def _mesclar(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _mesclar(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def carregar_textos(caminho: Path | str = TEXTOS_PADRAO, exigir_aprovacao: bool = False) -> dict[str, str]:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))["textos"]
    textos: dict[str, str] = {}
    pendentes = []
    for tid, t in dados.items():
        if t.get("status") != "APROVADO" or not t.get("aprovado_por"):
            pendentes.append(tid)
        # Nenhum texto fixo pode violar os próprios filtros de saída.
        violacoes = avaliar(REGRAS_SAIDA, t["texto"])
        if violacoes:
            raise ConfigInvalida(f"Texto fixo '{tid}' viola regras de saída: "
                                 f"{[(v.regra_id, v.trecho) for v in violacoes]}")
        textos[tid] = t["texto"]
    if exigir_aprovacao and pendentes:
        raise ConfigInvalida(f"Textos sem aprovação clínica: {pendentes}")
    return textos


def carregar_politicas(caminho: Path | str = CONFIG_PADRAO,
                       textos: dict[str, str] | None = None) -> dict[str, PoliticaAgente]:
    cfg = json.loads(Path(caminho).read_text(encoding="utf-8"))
    obrig = cfg["obrigatorios"]
    padrao = cfg["padrao"]
    agentes: dict[str, dict[str, Any]] = {"padrao": {"descricao": "Política base (herdada por todos)", "sobrescrever": {}}}
    agentes.update(cfg.get("agentes", {}))

    politicas: dict[str, PoliticaAgente] = {}
    for nome, spec in agentes.items():
        efetiva = _mesclar(padrao, spec.get("sobrescrever", {}))
        entrada: dict[str, PoliticaLado] = {}
        saida: dict[str, PoliticaLado] = {}
        for guardrail, lados in efetiva.items():
            for lado, destino in (("entrada", entrada), ("saida", saida)):
                p = lados.get(lado)
                if p is None:
                    continue
                for rid in p.get("regras", []):
                    if rid not in TODAS_AS_REGRAS:
                        raise ConfigInvalida(f"[{nome}] regra desconhecida: {rid}")
                if p.get("texto") and textos is not None and p["texto"] not in textos:
                    raise ConfigInvalida(f"[{nome}] texto fixo inexistente: {p['texto']}")
                destino[guardrail] = PoliticaLado(
                    acao=p["acao"], regras=tuple(p.get("regras", [])), texto=p.get("texto"),
                    instrucao=p.get("instrucao"),
                    escalar_se_termo_clinico=bool(p.get("escalar_se_termo_clinico")))
        _validar_obrigatorios(nome, obrig, padrao, entrada, saida)
        politicas[nome] = PoliticaAgente(nome, spec.get("descricao", ""), entrada, saida)
    return politicas


def _validar_obrigatorios(nome, obrig, padrao, entrada, saida) -> None:
    for guardrail, permitido in obrig.items():
        for lado, atual in (("entrada", entrada), ("saida", saida)):
            acoes_ok = permitido.get(lado, [])
            if not acoes_ok:
                continue
            p = atual.get(guardrail)
            if p is None:
                raise ConfigInvalida(f"[{nome}] guardrail obrigatório '{guardrail}' desligado na {lado}")
            if p.acao not in acoes_ok:
                raise ConfigInvalida(f"[{nome}] '{guardrail}' na {lado} usa ação '{p.acao}'; "
                                     f"permitidas: {acoes_ok}")
            base = set(permitido.get("regras_minimas", {}).get(lado) or padrao[guardrail][lado]["regras"])
            if not base.issubset(p.regras):
                raise ConfigInvalida(f"[{nome}] '{guardrail}' na {lado} removeu regras obrigatórias: "
                                     f"{sorted(base - set(p.regras))}")
            if p.acao in ("resposta_fixa", "bloquear", "bloquear_sem_regenerar") and not p.texto:
                raise ConfigInvalida(f"[{nome}] '{guardrail}' na {lado} precisa de texto fixo")
