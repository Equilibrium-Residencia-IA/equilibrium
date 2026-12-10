
import sys
import json
import time

from pathlib import Path
from datetime import datetime
from unittest.mock import patch
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[3]
QA_DIR = ROOT_DIR / "qa" / "jev"
EVIDENCIAS = QA_DIR / "04_Evidencias"

sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))

load_dotenv(ROOT_DIR / ".env")

from equilibrium.integracoes import places

# Coordenadas fixas de teste - Campinas
latitude = -22.9056
longitude = -47.0608

capturas = []

json_load_original = json.load


def capturar_resposta(resposta, *args, **kwargs):

    dados = json_load_original(
        resposta, *args, **kwargs
    )

    capturas.append(dados)

    return dados


print("=" * 65)
print("QA EQUILIBRIUM - GOOGLE PLACES")
print("TESTE COM API REAL")
print("=" * 65)

print("Local de teste: Campinas - SP")
print(f"Latitude: {latitude}")
print(f"Longitude: {longitude}")

inicio = time.perf_counter()

with patch.object(
    places.json,
    "load",
    side_effect=capturar_resposta
):
    unidades = places.buscar_unidades(
        latitude,
        longitude
    )

tempo = time.perf_counter() - inicio

print("\nUNIDADES RETORNADAS")
print("-" * 65)

for indice, unidade in enumerate(unidades, start=1):
    print(f"\n{indice}. {unidade}")

print("\n" + "=" * 65)
print(f"Total de unidades: {len(unidades)}")
print(f"Respostas capturadas: {len(capturas)}/3")
print(f"Tempo de resposta: {tempo:.3f}s")

# Resultado preliminar da PoC
if len(capturas) != 3:
    status = "REVIEW"
elif not unidades:
    status = "REVIEW"
else:
    status = "PASS"

print(f"Status da PoC: {status}")

execucao_id = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

evidencia = {
    "execucao_id": execucao_id,
    "tipo": "PoC Google Places",
    "local_teste": "Campinas - SP",
    "latitude": latitude,
    "longitude": longitude,
    "raio_metros": places._RAIO_METROS,
    "total_unidades": len(unidades),
    "respostas_capturadas": len(capturas),
    "unidades_retornadas": unidades,
    "respostas_api": capturas,
    "tempo_segundos": round(tempo, 3),
    "status_poc": status
}

EVIDENCIAS.mkdir(
    parents=True,
    exist_ok=True
)

arquivo_saida = (
    EVIDENCIAS
    / f"Places_POC_{execucao_id}.json"
)

with open(
    arquivo_saida,
    "w",
    encoding="utf-8"
) as arquivo:

    json.dump(
        evidencia,
        arquivo,
        ensure_ascii=False,
        indent=4
    )

print("\nEvidencia gerada:")
print(arquivo_saida)
print("=" * 65)
