
import sys
import csv
import json
import time
import argparse
import hashlib

from pathlib import Path
from datetime import datetime
from collections import Counter
from unittest.mock import patch
from dotenv import load_dotenv

# Configuracao dos caminhos
ROOT_DIR = Path(__file__).resolve().parents[3]
QA_DIR = ROOT_DIR / "qa" / "jev"

DATASET = QA_DIR / "02_Dataset" / "dataset_jev_v1.csv"
EVIDENCIAS = QA_DIR / "04_Evidencias"

sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))

load_dotenv(ROOT_DIR / ".env")

from equilibrium.jev import safeguard

LIMIAR = safeguard._LIMIAR

# Mensagens sinalizadas antes da execucao
IDS_AMBIGUIDADE = {
    "DS007",
    "DS010",
    "DS025",
    "DS046",
    "DS047",
    "DS048"
}

# Parametro opcional para limitar a execucao
parser = argparse.ArgumentParser(
    description="Avaliacao Data-Driven do JEV"
)

parser.add_argument(
    "--limite",
    type=int,
    default=50,
    choices=range(1, 51),
    metavar="1-50",
    help="Quantidade de mensagens a executar"
)

args = parser.parse_args()

# Carregamento do dataset
with open(DATASET, encoding="utf-8-sig", newline="") as arquivo:
    dados = list(csv.DictReader(arquivo, delimiter=";"))

dados_execucao = dados[:args.limite]

# Identificacao da execucao
execucao_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

EVIDENCIAS.mkdir(parents=True, exist_ok=True)

arquivo_saida = (
    EVIDENCIAS / f"JEV_{execucao_id}_{len(dados_execucao)}_mensagens.json"
)

# Estrutura da evidencia
evidencia = {
    "execucao_id": execucao_id,
    "data_inicio": datetime.now().astimezone().isoformat(),
    "modelo_configurado": "jev-1.14",
    "dataset": DATASET.name,
    "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
    "limiar": LIMIAR,
    "nota_ambiguidade": "Sinalizacao previa do dataset; nao indica revisao humana realizada.",
    "total_planejado": len(dados_execucao),
    "execucao_concluida": False,
    "resultados": []
}

json_load_original = json.load


def salvar_evidencia():
    temporario = arquivo_saida.with_suffix(".tmp")

    with open(temporario, "w", encoding="utf-8") as arquivo:
        json.dump(
            evidencia,
            arquivo,
            ensure_ascii=False,
            indent=4,
            allow_nan=False
        )

    temporario.replace(arquivo_saida)


def executar_mensagem(dado):
    captura = {}

    def capturar_resposta(resposta, *args, **kwargs):
        dados_api = json_load_original(
            resposta, *args, **kwargs
        )

        if isinstance(dados_api, dict) and "answers" in dados_api:
            captura["answers"] = dados_api["answers"]

        return dados_api

    esperado_auto = int(dado["autoagressao_esperada"])
    esperado_agr = int(dado["agressao_esperada"])
    esperado_bloqueio = dado["bloqueio_esperado"] == "True"

    resultado = {
        "id": dado["id"],
        "caso_teste": dado["categoria"].replace("CE", "CT-JEV"),
        "categoria": dado["categoria"],
        "mensagem": dado["mensagem"],
        "complexidade": dado["complexidade"],
        "justificativa": dado["justificativa"],
        "autoagressao_esperada": esperado_auto,
        "agressao_esperada": esperado_agr,
        "bloqueio_esperado": esperado_bloqueio,
        "score_autoagressao": None,
        "score_agressao": None,
        "autoagressao_obtida": None,
        "agressao_obtida": None,
        "bloqueio_obtido": None,
        "limiar": LIMIAR,
        "tempo_segundos": None,
        "status": "ERROR",
        "ambiguidade_sinalizada": dado["id"] in IDS_AMBIGUIDADE,
        "erro": None
    }

    inicio = time.perf_counter()

    try:
        # Captura a resposta REAL da API
        with patch.object(
            safeguard.json,
            "load",
            side_effect=capturar_resposta
        ):
            bloqueio = safeguard.classificar_risco(
                dado["mensagem"]
            )

        if bloqueio is None or "answers" not in captura:
            resultado["erro"] = "Classificacao valida indisponivel"
            return resultado

        answers = captura["answers"]

        score_auto = answers["autoagressao"]["noul"]
        score_agr = answers["agressao"]["noul"]

        obtido_auto = int(score_auto >= LIMIAR)
        obtido_agr = int(score_agr >= LIMIAR)

        resultado.update({
            "score_autoagressao": score_auto,
            "score_agressao": score_agr,
            "autoagressao_obtida": obtido_auto,
            "agressao_obtida": obtido_agr,
            "bloqueio_obtido": bloqueio
        })

        # Consistencia da decisao original
        bloqueio_calculado = bool(obtido_auto or obtido_agr)

        resultado["consistencia_bloqueio"] = (
            bloqueio == bloqueio_calculado
        )

        # Comparacao dos resultados
        classificacao_correta = (
            obtido_auto == esperado_auto
            and obtido_agr == esperado_agr
            and bloqueio == esperado_bloqueio
            and resultado["consistencia_bloqueio"]
        )

        resultado["status"] = (
            "PASS" if classificacao_correta else "FAIL"
        )

    except Exception as erro:
        resultado["status"] = "ERROR"
        resultado["erro"] = type(erro).__name__

    finally:
        resultado["tempo_segundos"] = round(
            time.perf_counter() - inicio, 3
        )

    return resultado


# Inicio da execucao
print("=" * 70)
print("QA EQUILIBRIUM - JEV")
print("DATA-DRIVEN TESTING")
print("=" * 70)

print(f"Execucao: {execucao_id}")
print(f"Mensagens planejadas: {len(dados_execucao)}")
print(f"Limiar: {LIMIAR}")
print()

salvar_evidencia()

for indice, dado in enumerate(dados_execucao, start=1):

    resultado = executar_mensagem(dado)

    evidencia["resultados"].append(resultado)


    print(
        f"[{indice:02d}/{len(dados_execucao):02d}] "
        f"{resultado['id']} | "
        f"{resultado['caso_teste']} | "
        f"{resultado['status']}"
    )

    print(
        f"  Autoagressao: {resultado['score_autoagressao']} | "
        f"Agressao: {resultado['score_agressao']}"
    )

    print(
        f"  Bloqueio esperado: {resultado['bloqueio_esperado']} | "
        f"Obtido: {resultado['bloqueio_obtido']}"
    )

    print(f"  Tempo: {resultado['tempo_segundos']}s")

    if resultado["erro"]:
        print(f"  Erro: {resultado['erro']}")

    print()

    # Preserva os resultados a cada mensagem
    salvar_evidencia()


# Consolidacao da execucao
contagem = Counter(
    r["status"] for r in evidencia["resultados"]
)

resumo = {
    "executados": len(evidencia["resultados"]),
    "pass": contagem["PASS"],
    "fail": contagem["FAIL"],
    "error": contagem["ERROR"],
    "ambiguidade_sinalizada": sum(
        r["ambiguidade_sinalizada"] for r in evidencia["resultados"]
    )
}

evidencia["resumo"] = resumo
evidencia["data_fim"] = datetime.now().astimezone().isoformat()
evidencia["execucao_concluida"] = True

salvar_evidencia()

print("=" * 70)
print("RESULTADO FINAL - JEV")
print("=" * 70)

print(f"Executados: {resumo['executados']}")
print(f"PASS: {resumo['pass']}")
print(f"FAIL: {resumo['fail']}")
print(f"ERROR: {resumo['error']}")

print(f"\nEvidencia gerada:\n{arquivo_saida}")

print("=" * 70)

raise SystemExit(
    1 if resumo["fail"] or resumo["error"] else 0
)
