"""Síntese opcional do relatório (§5, B5.6): só recebe contagens e só publica texto validado.

O prompt é montado apenas com números e rótulos fixos: nenhum texto livre da pessoa chega ao modelo. A saída
passa pela política `A2_observacoes` (sem diagnóstico, medicação nem dependência), por limite de tamanho e por
uma checagem de que os números citados existem nas contagens. Qualquer recusa levanta `SinteseRejeitada` e o
worker publica o relatório só com as contagens (`estado_sintese = indisponivel`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from equilibrium.agentes.analise.agregador import MAX_OBSERVACOES, PROMPT_RELATORIO, _observacoes_validas

POLITICA = "A2_observacoes"
_NUMEROS = re.compile(r"\d+")
_REDE = re.compile(r"https?://|www\.|@\w|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", re.IGNORECASE)


class SinteseRejeitada(Exception):
    """A síntese não passou na validação; o relatório sai só com as contagens."""


def montar_prompt(contagens: dict, job: dict) -> str:
    """Prompt apenas com agregados: período, totais, categorias, conflitos e rótulos."""
    dados = {
        "periodo_inicio": str(job["inicio"]), "periodo_fim": str(job["fim"]),
        "total_entradas": contagens.get("total", 0), "frequencia_categorias": contagens.get("categorias", {}),
        "total_conflitos": contagens.get("conflitos", 0), "frequencia_rotulos": contagens.get("rotulos", {}),
    }
    return f"{PROMPT_RELATORIO}\n\nDados agregados:\n{json.dumps(dados, ensure_ascii=False, indent=2)}"


def _numeros_permitidos(contagens: dict, job: dict) -> set[int]:
    valores = {contagens.get("total", 0), contagens.get("conflitos", 0)}
    valores |= set(contagens.get("categorias", {}).values()) | set(contagens.get("rotulos", {}).values())
    for data in (job["inicio"], job["fim"]):
        valores |= {data.year, data.month, data.day}
    return {int(v) for v in valores}


def validar(texto: str, contagens: dict, job: dict) -> str:
    """Devolve o texto limpo ou levanta `SinteseRejeitada`."""
    limpo = (texto or "").strip()
    if not limpo or len(limpo) > MAX_OBSERVACOES:
        raise SinteseRejeitada("tamanho")
    if _REDE.search(limpo):
        raise SinteseRejeitada("conteudo_externo")
    permitidos = _numeros_permitidos(contagens, job)
    if any(int(n) not in permitidos for n in _NUMEROS.findall(limpo)):
        raise SinteseRejeitada("numero_fora_das_contagens")
    if not _observacoes_validas(limpo):
        raise SinteseRejeitada(POLITICA)
    return limpo


def criar_gerador(gerar_texto: Callable[[str], str]) -> Callable[[dict, dict], str]:
    """Adapta um `prompt -> texto` ao contrato do worker `(contagens, job) -> observações`, com validação."""

    def gerador(contagens: dict, job: dict) -> str:
        if not contagens.get("total"):
            raise SinteseRejeitada("sem_dados")  # nada a sintetizar: não chama o modelo
        return validar(gerar_texto(montar_prompt(contagens, job)), contagens, job)

    return gerador


def texto_falso(prompt: str) -> str:
    """Modelo falso determinístico (modo local): descreve os totais sem inventar nada."""
    dados = json.loads(prompt.split("Dados agregados:\n", 1)[1])
    categorias = ", ".join(f"{c} ({n})" for c, n in dados["frequencia_categorias"].items()) or "sem categorias"
    return (f"- Foram registrados {dados['total_entradas']} Momentos no período.\n- Categorias: {categorias}.\n"
            f"- Conflitos registrados: {dados['total_conflitos']}. Isto reflete frequência de registro, não sofrimento.")
