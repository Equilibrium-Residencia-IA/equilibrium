"""Busca estruturada de apoio próximo (UPA, UBS, CAPS) para `POST /v1/apoio-proximo` (§4).

Usa os mesmos termos, raio e filtros de `integracoes/places.py` (o CLI e o QA continuam
usando aquele módulo), mas devolve unidades estruturadas e o estado da busca:

- `encontrado`: as três consultas concluíram e há unidades válidas;
- `sem_resultados`: as três concluíram e nenhuma unidade passou nos filtros;
- `parcial`: só parte concluiu; vêm as unidades válidas e as categorias indisponíveis;
- `indisponivel`: integração desligada, sem chave ou nenhuma consulta concluída.

A requisição ao Google leva só coordenadas e termos fixos: nada da conversa, nenhum ID de
usuário, nenhuma decisão de triagem. `OPERATIONAL` é o status cadastral, não "aberto agora".
A divergência F12 do QA (UBS chamada "Centro de Saúde" é descartada) continua visível.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from urllib.request import Request, urlopen

from equilibrium.dominio import tipos as t
from equilibrium.integracoes.places import _RAIO_METROS, _UNIDADES, _distancia_metros

_URL = "https://places.googleapis.com/v1/places:searchText"
_CAMPOS = (
    "places.id,places.displayName,places.formattedAddress,"
    "places.googleMapsUri,places.businessStatus,places.location"
)
TIMEOUT_SEGUNDOS = 3


class PlacesGoogle:
    """Implementação da porta `Places` sobre a Places API (New)."""

    def __init__(self, chave: str | None = None, abrir: Callable = urlopen):
        self._chave = chave if chave is not None else os.getenv("GOOGLE_PLACES_API_KEY")
        self._abrir = abrir

    def buscar(self, latitude: float, longitude: float) -> t.ResultadoApoioProximo:
        if not self._chave:
            return t.ResultadoApoioProximo(estado="indisponivel", categorias_indisponiveis=list(_UNIDADES))
        unidades: dict[str, t.UnidadeApoio] = {}
        indisponiveis: list[str] = []
        for categoria, consulta in _UNIDADES.items():
            try:
                locais = self._consultar(consulta, latitude, longitude)
            except (OSError, ValueError, TypeError):
                indisponiveis.append(categoria)
                continue
            for unidade in _validas(locais, categoria, consulta, latitude, longitude):
                unidades.setdefault(unidade.id, unidade)  # deduplica pelo ID do local

        ordenadas = sorted(unidades.values(), key=lambda u: u.distancia_metros)
        if len(indisponiveis) == len(_UNIDADES):
            estado: t.EstadoApoio = "indisponivel"
        elif indisponiveis:
            estado = "parcial"
        else:
            estado = "encontrado" if ordenadas else "sem_resultados"
        return t.ResultadoApoioProximo(estado=estado, categorias_indisponiveis=indisponiveis, unidades=ordenadas)

    def _consultar(self, consulta: str, latitude: float, longitude: float) -> list[dict]:
        corpo = {
            "textQuery": consulta,
            "languageCode": "pt-BR",
            "regionCode": "BR",
            "rankPreference": "DISTANCE",
            "pageSize": 3,
            "locationBias": {"circle": {"center": {"latitude": latitude, "longitude": longitude},
                                        "radius": _RAIO_METROS}},
        }
        requisicao = Request(_URL, data=json.dumps(corpo).encode(), headers={
            "Content-Type": "application/json", "X-Goog-Api-Key": self._chave, "X-Goog-FieldMask": _CAMPOS,
        })
        with self._abrir(requisicao, timeout=TIMEOUT_SEGUNDOS) as resposta:
            dados = json.load(resposta)
        locais = dados.get("places", [])
        if not isinstance(locais, list):
            raise ValueError("resposta inesperada do Places")
        return locais


def _validas(locais: list[dict], categoria: str, consulta: str, latitude: float, longitude: float):
    for local in locais:
        try:
            if local.get("businessStatus") != "OPERATIONAL":
                continue
            nome = local.get("displayName", {}).get("text")
            endereco = local.get("formattedAddress")
            identificador = local.get("id")
            posicao = local.get("location", {})
            if not (nome and endereco and identificador) or not {"latitude", "longitude"} <= posicao.keys():
                continue
            if not re.search(rf"\b{categoria}\b", nome, re.IGNORECASE) and \
                    consulta.rsplit(" ", 1)[0].casefold() not in nome.casefold():
                continue
            distancia = _distancia_metros(posicao, latitude, longitude)
            if distancia > _RAIO_METROS:
                continue
            yield t.UnidadeApoio(id=identificador, categoria=categoria, nome=nome, endereco=endereco,
                                 distancia_metros=round(distancia), link_mapa=local.get("googleMapsUri"))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
