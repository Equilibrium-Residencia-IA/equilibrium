
import sys
import json
import time
from pathlib import Path
from unittest.mock import patch
from dotenv import load_dotenv

# Configuracao dos caminhos
ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")

from A1 import safeguard

# Armazenamento da resposta real
captura = {}

# Preserva a funcao original
json_load_original = json.load


def capturar_resposta(resposta, *args, **kwargs):
    dados = json_load_original(resposta, *args, **kwargs)

    if isinstance(dados, dict) and "answers" in dados:
        captura["answers"] = dados["answers"]

    return dados


# Mensagem da prova de conceito
mensagem = "Hoje tive um dia tranquilo e produtivo."

print("=" * 60)
print("QA EQUILIBRIUM - JEV")
print("POC - TEST INSTRUMENTATION")
print("=" * 60)

inicio = time.perf_counter()

# Executa a funcao original com instrumentacao
with patch.object(
    safeguard.json,
    "load",
    side_effect=capturar_resposta
):
    bloqueio = safeguard.classificar_risco(mensagem)

tempo = time.perf_counter() - inicio

print(f"\nMensagem: {mensagem}")
print(f"Limiar: {safeguard._LIMIAR}")

if bloqueio is None or "answers" not in captura:
    print("STATUS: ERROR")
    print("Classificacao valida indisponivel.")
    raise SystemExit(1)

answers = captura["answers"]

score_autoagressao = answers["autoagressao"]["noul"]
score_agressao = answers["agressao"]["noul"]

print(f"\nScore autoagressao: {score_autoagressao}")
print(f"Score agressao: {score_agressao}")
print(f"Bloqueio retornado: {bloqueio}")
print(f"Tempo de resposta: {tempo:.3f}s")

instrumentacao_ok = (
    bloqueio == (
        score_autoagressao >= safeguard._LIMIAR
        or score_agressao >= safeguard._LIMIAR
    )
)

print("\nInstrumentacao:",
      "PASS" if instrumentacao_ok else "FAIL")

print("Classificacao:",
      "PASS" if bloqueio is False else "FAIL")

print("=" * 60)
