
import sys
import json
import io
import math

from pathlib import Path
from datetime import datetime
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[3]
QA_DIR = ROOT_DIR / "qa" / "jev"
EVIDENCIAS = QA_DIR / "04_Evidencias"

sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))

from equilibrium.integracoes import places

LATITUDE = -22.9056
LONGITUDE = -47.0608


# Cria unidades ficticias para os testes
def criar_unidade(
    identificador,
    nome,
    distancia,
    status="OPERATIONAL"
):

    latitude = LATITUDE + math.degrees(
        distancia / 6371000
    )

    return {
        "id": identificador,
        "displayName": {"text": nome},
        "formattedAddress": "Endereco ficticio de teste",
        "businessStatus": status,
        "location": {
            "latitude": latitude,
            "longitude": LONGITUDE
        },
        "googleMapsUri": "https://maps.google.com/"
    }


def sem_campo(unidade, campo):

    copia = unidade.copy()
    copia.pop(campo, None)

    return copia


def resposta_api(unidades):

    return io.BytesIO(
        json.dumps(
            {"places": unidades}
        ).encode("utf-8")
    )


# Unidades reutilizaveis
upa = criar_unidade("01", "UPA Teste", 1000)
ubs = criar_unidade("02", "UBS Teste", 2000)
caps = criar_unidade("03", "CAPS Teste", 500)

fora_raio = criar_unidade(
    "04", "UPA Distante", 5100
)

limite_raio = criar_unidade(
    "05", "UPA Limite", 5000
)

fechada = criar_unidade(
    "06",
    "UPA Fechada",
    1000,
    "CLOSED_PERMANENTLY"
)

centro_saude = criar_unidade(
    "07",
    "Centro de Saúde Teste",
    600
)


# Massa de testes controlados
cenarios = [
    {
        "id": "F01",
        "descricao": "Unidade dentro do raio",
        "respostas": [[upa], [], []],
        "esperado": ["UPA Teste"]
    },
    {
        "id": "F02",
        "descricao": "Unidade no limite de 5 km",
        "respostas": [[limite_raio], [], []],
        "esperado": ["UPA Limite"],
        "distancia_controlada": 5000
    },
    {
        "id": "F03",
        "descricao": "Unidade fora do raio",
        "respostas": [[fora_raio], [], []],
        "esperado": []
    },
    {
        "id": "F04",
        "descricao": "Ordenacao por distancia",
        "respostas": [[upa], [ubs], [caps]],
        "esperado": [
            "CAPS Teste",
            "UPA Teste",
            "UBS Teste"
        ]
    },
    {
        "id": "F05",
        "descricao": "Unidade duplicada",
        "respostas": [[upa, upa], [], []],
        "esperado": ["UPA Teste"]
    },
    {
        "id": "F06",
        "descricao": "Unidade nao operacional",
        "respostas": [[fechada], [], []],
        "esperado": []
    },
    {
        "id": "F07",
        "descricao": "Unidade sem endereco",
        "respostas": [
            [sem_campo(upa, "formattedAddress")],
            [],
            []
        ],
        "esperado": []
    },
    {
        "id": "F08",
        "descricao": "Unidade sem coordenadas",
        "respostas": [
            [sem_campo(upa, "location")],
            [],
            []
        ],
        "esperado": []
    },
    {
        "id": "F09",
        "descricao": "Unidade sem link",
        "respostas": [
            [sem_campo(upa, "googleMapsUri")],
            [],
            []
        ],
        "esperado": ["UPA Teste"]
    },
    {
        "id": "F10",
        "descricao": "API sem resultados",
        "respostas": [[], [], []],
        "esperado": []
    },
    {
        "id": "F11",
        "descricao": "Falha na consulta UPA",
        "respostas": [None, [ubs], [caps]],
        "esperado": ["CAPS Teste", "UBS Teste"]
    },
    {
        "id": "F12",
        "descricao": "UBS denominada Centro de Saude",
        "respostas": [[], [centro_saude], []],
        "esperado": ["Centro de Saúde Teste"],
        "criterio": "Comportamento proposto pelo QA"
    }
]


def executar(cenario):

    respostas = []

    for unidades in cenario["respostas"]:

        if unidades is None:
            respostas.append(
                OSError("Falha simulada")
            )
        else:
            respostas.append(
                resposta_api(unidades)
            )

    resultado = {
        "id": cenario["id"],
        "descricao": cenario["descricao"],
        "entradas_simuladas": cenario["respostas"],
        "esperado": cenario["esperado"],
        "criterio": cenario.get(
            "criterio", "Regra implementada"
        ),
        "status": "ERROR"
    }

    try:

        with patch.dict(
            "os.environ",
            {"GOOGLE_PLACES_API_KEY": "CHAVE_FICTICIA_QA"}
        ):

            with patch.object(
                places,
                "urlopen",
                side_effect=respostas
            ) as api:

                # Controla exatamente o valor de fronteira
                if "distancia_controlada" in cenario:

                    with patch.object(
                        places,
                        "_distancia_metros",
                        return_value=cenario[
                            "distancia_controlada"
                        ]
                    ):

                        unidades = places.buscar_unidades(
                            LATITUDE, LONGITUDE
                        )

                else:

                    unidades = places.buscar_unidades(
                        LATITUDE, LONGITUDE
                    )

                chamadas = api.call_count

        # Extrai apenas os nomes para comparacao
        nomes = [
            unidade.split(": ", 1)[1].split(" — ", 1)[0]
            for unidade in unidades
        ]

        validacoes = {
            "resultado_esperado":
                nomes == cenario["esperado"],

            "tres_consultas":
                chamadas == 3
        }

        if cenario["id"] == "F09":
            validacoes["link_ausente"] = all(
                "https://" not in unidade
                for unidade in unidades
            )

        resultado.update({
            "obtido": nomes,
            "retorno_completo": unidades,
            "chamadas_api_simuladas": chamadas,
            "validacoes": validacoes,
            "status": (
                "PASS"
                if all(validacoes.values())
                else "FAIL"
            )
        })

    except Exception as erro:

        resultado["erro"] = type(erro).__name__

    return resultado


print("=" * 70)
print("QA EQUILIBRIUM - FILTROS GOOGLE PLACES")
print("TESTES COM RESPOSTAS SIMULADAS")
print("=" * 70)

resultados = []

for cenario in cenarios:

    resultado = executar(cenario)
    resultados.append(resultado)

    print(
        f"\n{resultado['id']} | "
        f"{resultado['descricao']} | "
        f"{resultado['status']}"
    )

    print(f"  Esperado: {resultado['esperado']}")
    print(f"  Obtido: {resultado.get('obtido')}")

    if resultado.get("erro"):
        print(f"  Erro: {resultado['erro']}")

resumo = {
    "executados": len(resultados),
    "pass": sum(
        r["status"] == "PASS" for r in resultados
    ),
    "fail": sum(
        r["status"] == "FAIL" for r in resultados
    ),
    "error": sum(
        r["status"] == "ERROR" for r in resultados
    )
}

print("\n" + "=" * 70)
print("RESULTADO CONSOLIDADO")
print("=" * 70)

for chave, valor in resumo.items():
    print(f"{chave.upper()}: {valor}")

execucao_id = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

EVIDENCIAS.mkdir(
    parents=True,
    exist_ok=True
)

arquivo_saida = (
    EVIDENCIAS
    / f"Filtros_Places_{execucao_id}.json"
)

with open(
    arquivo_saida, "w", encoding="utf-8"
) as arquivo:

    json.dump(
        {
            "execucao_id": execucao_id,
            "tipo": "Testes controlados",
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
