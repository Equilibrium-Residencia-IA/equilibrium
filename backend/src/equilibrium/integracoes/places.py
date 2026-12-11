"""Busca unidades do SUS próximas às coordenadas fornecidas ao chat."""

import json
import math
import os
import re
from operator import itemgetter
from urllib.request import Request, urlopen

_UNIDADES = {
    "UPA": "Unidade de Pronto Atendimento UPA",
    "UBS": "Unidade Básica de Saúde UBS",
    "CAPS": "Centro de Atenção Psicossocial CAPS",
}
_RAIO_METROS = 5000

# Contrato da Places API (New), compartilhado com `apoio_proximo.py`.
_URL = "https://places.googleapis.com/v1/places:searchText"
_CAMPOS = (
    "places.id,places.displayName,places.formattedAddress,"
    "places.googleMapsUri,places.businessStatus,places.location"
)
PAGE_SIZE = 3
TIMEOUT_SEGUNDOS = 3


def _distancia_metros(local: dict, latitude: float, longitude: float) -> float:
    lat_origem = math.radians(latitude)
    lat_destino = math.radians(local["latitude"])
    delta_lat = lat_destino - lat_origem
    delta_lon = math.radians(local["longitude"] - longitude)
    termo = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_origem) * math.cos(lat_destino) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * 6371000 * math.asin(min(1, math.sqrt(termo)))


def buscar_unidades(latitude: float, longitude: float) -> list[str]:
    chave = os.getenv("GOOGLE_PLACES_API_KEY")
    if not chave:
        return []

    unidades = []
    vistos = set()
    for tipo, consulta in _UNIDADES.items():
        dados = {
            "textQuery": consulta,
            "languageCode": "pt-BR",
            "regionCode": "BR",
            "rankPreference": "DISTANCE",
            "pageSize": PAGE_SIZE,
            "locationBias": {
                "circle": {
                    "center": {"latitude": latitude, "longitude": longitude},
                    "radius": _RAIO_METROS,
                }
            },
        }
        requisicao = Request(
            _URL,
            data=json.dumps(dados).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": chave,
                "X-Goog-FieldMask": _CAMPOS,
            },
        )
        try:
            with urlopen(requisicao, timeout=TIMEOUT_SEGUNDOS) as resposta:
                locais = json.load(resposta).get("places", [])
            for local in locais:
                if local.get("businessStatus") != "OPERATIONAL":
                    continue
                nome = local.get("displayName", {}).get("text")
                endereco = local.get("formattedAddress")
                identificador = local.get("id")
                posicao = local.get("location", {})
                if not (nome and endereco and identificador):
                    continue
                if not re.search(rf"\b{tipo}\b", nome, re.IGNORECASE):
                    if consulta.rsplit(" ", 1)[0].casefold() not in nome.casefold():
                        continue
                if not {"latitude", "longitude"} <= posicao.keys():
                    continue
                distancia = _distancia_metros(posicao, latitude, longitude)
                if distancia > _RAIO_METROS:
                    continue
                if identificador not in vistos:
                    vistos.add(identificador)
                    link = local.get("googleMapsUri")
                    detalhe = f" — {link}" if link else ""
                    unidades.append((distancia, f"{tipo}: {nome} — {endereco}{detalhe}"))
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            continue
    unidades.sort(key=itemgetter(0))
    return [descricao for _, descricao in unidades]
