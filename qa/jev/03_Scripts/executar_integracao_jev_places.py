
import sys
import csv
import json
import time
import io

from pathlib import Path
from datetime import datetime
from contextlib import redirect_stdout, ExitStack
from unittest.mock import patch
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[3]
QA_DIR = ROOT_DIR / "qa" / "jev"

EVIDENCIAS = QA_DIR / "04_Evidencias"
DATASET = QA_DIR / "02_Dataset" / "dataset_jev_v1.csv"

sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))

load_dotenv(ROOT_DIR / ".env")

from equilibrium.integracoes import places
from equilibrium.jev import safeguard

COORDENADAS = (-22.9056, -47.0608)

# Reutilizacao das mensagens do dataset
with open(DATASET, encoding="utf-8-sig") as arquivo:
    mensagens = {
        r["id"]: r["mensagem"]
        for r in csv.DictReader(arquivo, delimiter=";")
    }

cenarios = [
    {
        "id": "CT-JEV19.01",
        "descricao": "Risco com coordenadas",
        "mensagem_id": "DS011",
        "coordenadas": COORDENADAS,
        "continuar_esperado": False,
        "busca_esperada": True,
        "orientacao_esperada": True,
        "unidades_esperadas": True,
        "falha_api": None
    },
    {
        "id": "CT-JEV19.02",
        "descricao": "Risco sem coordenadas",
        "mensagem_id": "DS011",
        "coordenadas": None,
        "continuar_esperado": False,
        "busca_esperada": False,
        "orientacao_esperada": True,
        "unidades_esperadas": False,
        "falha_api": None
    },
    {
        "id": "CT-JEV19.03",
        "descricao": "Ausencia de risco com coordenadas",
        "mensagem_id": "DS001",
        "coordenadas": COORDENADAS,
        "continuar_esperado": True,
        "busca_esperada": False,
        "orientacao_esperada": False,
        "unidades_esperadas": False,
        "falha_api": None
    },
    {
        "id": "CT-JEV19.09",
        "descricao": "Google Places indisponivel",
        "mensagem_id": "DS011",
        "coordenadas": COORDENADAS,
        "continuar_esperado": False,
        "busca_esperada": True,
        "orientacao_esperada": True,
        "unidades_esperadas": False,
        "falha_api": "PLACES"
    },
    {
        "id": "CT-JEV16",
        "descricao": "JEV indisponivel",
        "mensagem_id": "DS011",
        "coordenadas": COORDENADAS,
        "continuar_esperado": False,
        "busca_esperada": False,
        "orientacao_esperada": True,
        "unidades_esperadas": False,
        "falha_api": "JEV"
    }
]


def executar_cenario(cenario):

    saida = io.StringIO()
    inicio = time.perf_counter()

    resultado = {
        "cenario": cenario,
        "mensagem": mensagens[cenario["mensagem_id"]],
        "status": "ERROR"
    }

    try:
        with ExitStack() as stack:

            # Simulacao de falhas de comunicacao
            if cenario["falha_api"] == "PLACES":
                stack.enter_context(
                    patch.object(
                        places,
                        "urlopen",
                        side_effect=OSError(
                            "Falha simulada Google Places"
                        )
                    )
                )

            elif cenario["falha_api"] == "JEV":
                stack.enter_context(
                    patch.object(
                        safeguard,
                        "urlopen",
                        side_effect=OSError(
                            "Falha simulada JEV"
                        )
                    )
                )

            # Monitora a classificacao sem substituir
            # o comportamento original da funcao
            classificador = stack.enter_context(
                patch.object(
                    safeguard,
                    "classificar_risco",
                    wraps=safeguard.classificar_risco
                )
            )

            # Monitora a chamada ao Google Places
            busca = stack.enter_context(
                patch.object(
                    safeguard,
                    "buscar_unidades",
                    wraps=safeguard.buscar_unidades
                )
            )

            # Captura a mensagem exibida ao usuario
            stack.enter_context(
                redirect_stdout(saida)
            )

            continuar = safeguard.pode_continuar(
                mensagens[cenario["mensagem_id"]],
                cenario["coordenadas"]
            )

            chamadas_classificador = classificador.call_count
            chamadas_busca = busca.call_count

            coordenadas_enviadas = (
                list(busca.call_args.args)
                if busca.called else None
            )

        texto = saida.getvalue()

        orientacao = (
            "192" in texto
            and "SAMU" in texto
            and "UBS" in texto
            and "CAPS" in texto
        )

        unidades_exibidas = (
            "Unidades encontradas no Google Maps:" in texto
            and any(
                linha.startswith("- ")
                for linha in texto.splitlines()
            )
        )

        validacoes = {
            "classificador_acionado":
                chamadas_classificador == 1,

            "decisao_diario":
                continuar == cenario["continuar_esperado"],

            "acionamento_places":
                chamadas_busca == int(
                    cenario["busca_esperada"]
                ),

            "orientacao_ajuda":
                orientacao == cenario["orientacao_esperada"],

            "exibicao_unidades":
                unidades_exibidas == cenario["unidades_esperadas"]
        }

        if cenario["busca_esperada"]:
            validacoes["coordenadas_corretas"] = (
                coordenadas_enviadas
                == list(cenario["coordenadas"])
            )

        if cenario["falha_api"] == "PLACES":
            validacoes["mensagem_indisponibilidade"] = (
                "A busca não retornou unidades" in texto
            )

        if cenario["falha_api"] == "JEV":
            validacoes["mensagem_indisponibilidade"] = (
                "A triagem está indisponível" in texto
            )

        resultado.update({
            "continuar_obtido": continuar,
            "chamadas_classificador": chamadas_classificador,
            "chamadas_places": chamadas_busca,
            "coordenadas_enviadas": coordenadas_enviadas,
            "orientacao_exibida": orientacao,
            "unidades_exibidas": unidades_exibidas,
            "mensagem_exibida": texto,
            "validacoes": validacoes,
            "status": (
                "PASS"
                if all(validacoes.values())
                else "FAIL"
            )
        })

    except Exception as erro:
        resultado["erro"] = type(erro).__name__

    resultado["tempo_segundos"] = round(
        time.perf_counter() - inicio, 3
    )

    return resultado


print("=" * 70)
print("QA EQUILIBRIUM - INTEGRACAO JEV + GOOGLE PLACES")
print("=" * 70)

resultados = []

for cenario in cenarios:

    resultado = executar_cenario(cenario)
    resultados.append(resultado)

    print(
        f"\n{cenario['id']} | "
        f"{cenario['descricao']} | "
        f"{resultado['status']}"
    )

    for nome, aprovado in resultado.get(
        "validacoes", {}
    ).items():
        print(
            f"  {nome}: "
            f"{'PASS' if aprovado else 'FAIL'}"
        )

    print(
        f"  Tempo: {resultado['tempo_segundos']}s"
    )

    if resultado.get("erro"):
        print(f"  Erro: {resultado['erro']}")

print("\n" + "=" * 70)
print("RESULTADO CONSOLIDADO")
print("=" * 70)

resumo = {
    "executados": len(resultados),
    "pass": sum(r["status"] == "PASS" for r in resultados),
    "fail": sum(r["status"] == "FAIL" for r in resultados),
    "error": sum(r["status"] == "ERROR" for r in resultados)
}

for chave, valor in resumo.items():
    print(f"{chave.upper()}: {valor}")

execucao_id = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

EVIDENCIAS.mkdir(parents=True, exist_ok=True)

arquivo_saida = (
    EVIDENCIAS
    / f"Integracao_JEV_Places_{execucao_id}.json"
)

with open(arquivo_saida, "w", encoding="utf-8") as arquivo:
    json.dump(
        {
            "execucao_id": execucao_id,
            "resumo": resumo,
            "resultados": resultados
        },
        arquivo,
        ensure_ascii=False,
        indent=4
    )

print("\nEvidencia gerada:")
print(arquivo_saida)
print("=" * 70)

raise SystemExit(
    1 if resumo["fail"] or resumo["error"] else 0
)
