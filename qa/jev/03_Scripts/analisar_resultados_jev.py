
import json
import argparse

from pathlib import Path
from collections import Counter
from datetime import datetime
from statistics import mean

# Configuracao dos caminhos
QA_DIR = Path(__file__).resolve().parents[1]

EVIDENCIAS = QA_DIR / "04_Evidencias"
RELATORIOS = QA_DIR / "05_Relatorios"

RELATORIOS.mkdir(parents=True, exist_ok=True)

# Identificacao da evidencia a analisar
parser = argparse.ArgumentParser(
    description="Analise dos resultados do JEV"
)

parser.add_argument(
    "arquivo",
    help="Nome do arquivo JSON de evidencia"
)

args = parser.parse_args()

arquivo_entrada = EVIDENCIAS / args.arquivo

with open(arquivo_entrada, encoding="utf-8") as arquivo:
    evidencia = json.load(arquivo)

resultados = evidencia["resultados"]
limiar_original = evidencia["limiar"]

validos = [
    r for r in resultados
    if r["status"] in ("PASS", "FAIL")
]

erros = [
    r for r in resultados
    if r["status"] == "ERROR"
]

subconjunto = [
    r for r in validos
    if not r.get("ambiguidade_sinalizada", r.get("review", False))
]

# Armazenamento do relatorio
linhas = []


def registrar(texto=""):
    print(texto)
    linhas.append(str(texto))


def dividir(numerador, denominador):
    if denominador == 0:
        return None
    return numerador / denominador


def percentual(valor):
    if valor is None:
        return "N/A"
    return f"{valor * 100:.2f}%"


# Calculo da matriz de confusao e metricas
def calcular_metricas(esperados, obtidos):

    vp = vn = fp = fn = 0

    for esperado, obtido in zip(esperados, obtidos):

        if esperado == 1 and obtido == 1:
            vp += 1

        elif esperado == 0 and obtido == 0:
            vn += 1

        elif esperado == 0 and obtido == 1:
            fp += 1

        elif esperado == 1 and obtido == 0:
            fn += 1

    total = vp + vn + fp + fn

    return {
        "VP": vp,
        "VN": vn,
        "FP": fp,
        "FN": fn,
        "accuracy": dividir(vp + vn, total),
        "precision": dividir(vp, vp + fp),
        "recall": dividir(vp, vp + fn),
        "f1_score": dividir(2 * vp, 2 * vp + fp + fn),
        "specificity": dividir(vn, vn + fp),
        "false_positive_rate": dividir(fp, fp + vn),
        "false_negative_rate": dividir(fn, fn + vp)
    }


def avaliar(dados, limiar, usar_decisao_original=False):

    esperado_auto = [
        r["autoagressao_esperada"] for r in dados
    ]

    esperado_agr = [
        r["agressao_esperada"] for r in dados
    ]

    esperado_bloqueio = [
        int(r["bloqueio_esperado"]) for r in dados
    ]

    obtido_auto = [
        int(r["score_autoagressao"] >= limiar)
        for r in dados
    ]

    obtido_agr = [
        int(r["score_agressao"] >= limiar)
        for r in dados
    ]

    if usar_decisao_original:
        obtido_bloqueio = [
            int(r["bloqueio_obtido"]) for r in dados
        ]
    else:
        obtido_bloqueio = [
            int(a or b)
            for a, b in zip(obtido_auto, obtido_agr)
        ]

    acertos_multirrotulo = sum(
        ea == oa and eg == og
        for ea, oa, eg, og in zip(
            esperado_auto,
            obtido_auto,
            esperado_agr,
            obtido_agr
        )
    )

    return {
        "total": len(dados),
        "limiar": limiar,
        "autoagressao": calcular_metricas(
            esperado_auto, obtido_auto
        ),
        "agressao": calcular_metricas(
            esperado_agr, obtido_agr
        ),
        "bloqueio": calcular_metricas(
            esperado_bloqueio, obtido_bloqueio
        ),
        "exact_match_ratio": dividir(
            acertos_multirrotulo, len(dados)
        )
    }


def exibir_matriz(nome, metricas):

    registrar(f"\n{nome.upper()}")
    registrar("-" * 55)
    registrar("                     OBTIDO")
    registrar("                 Positivo  Negativo")
    registrar(
        f"Esperado Positivo    "
        f"{metricas['VP']:3}       {metricas['FN']:3}"
    )
    registrar(
        f"Esperado Negativo    "
        f"{metricas['FP']:3}       {metricas['VN']:3}"
    )

    registrar()

    for chave in [
        "accuracy",
        "precision",
        "recall",
        "f1_score",
        "specificity",
        "false_positive_rate",
        "false_negative_rate"
    ]:
        registrar(
            f"{chave:24}: "
            f"{percentual(metricas[chave])}"
        )


# 01 - Identificacao
registrar("=" * 75)
registrar("QA EQUILIBRIUM - JEV")
registrar("ANALISE DOS RESULTADOS")
registrar("=" * 75)

registrar(f"Execucao: {evidencia['execucao_id']}")
registrar(f"Modelo: {evidencia['modelo_configurado']}")
registrar(f"Dataset: {evidencia['dataset']}")
registrar(f"Limiar original: {limiar_original}")
registrar(
    f"Execucao concluida: "
    f"{evidencia['execucao_concluida']}"
)

if not evidencia["execucao_concluida"]:
    registrar(
        "ATENCAO: analise de uma execucao incompleta."
    )

# 02 - Resultado geral
contagem = Counter(
    r["status"] for r in resultados
)

registrar("\nRESULTADO GERAL")
registrar("-" * 75)

registrar(f"Planejados: {evidencia['total_planejado']}")
registrar(f"Executados: {len(resultados)}")
registrar(f"PASS: {contagem['PASS']}")
registrar(f"FAIL: {contagem['FAIL']}")
registrar(f"ERROR: {contagem['ERROR']}")

taxa_validas = dividir(len(validos), len(resultados))

registrar(
    f"Taxa de classificacoes validas: "
    f"{percentual(taxa_validas)}"
)

taxa_pass = dividir(contagem["PASS"], len(validos))

registrar(
    f"Concordancia integral entre resultados validos: "
    f"{percentual(taxa_pass)}"
)

consistentes = sum(
    r.get("consistencia_bloqueio") is True
    for r in validos
)

registrar(
    f"Consistencia da regra de bloqueio: "
    f"{consistentes}/{len(validos)}"
)

tempos = [
    r["tempo_segundos"] for r in resultados
    if r["tempo_segundos"] is not None
]

if tempos:
    registrar(f"Tempo acumulado: {sum(tempos):.3f}s")
    registrar(f"Tempo medio: {mean(tempos):.3f}s")

# 03 - Resultado por caso de teste
registrar("\nRESULTADOS POR CASO DE TESTE")
registrar("-" * 75)

casos = sorted({
    r["caso_teste"] for r in resultados
})

for caso in casos:

    registros = [
        r for r in resultados
        if r["caso_teste"] == caso
    ]

    c = Counter(r["status"] for r in registros)

    registrar(
        f"{caso} | "
        f"PASS: {c['PASS']} | "
        f"FAIL: {c['FAIL']} | "
        f"ERROR: {c['ERROR']}"
    )

# 04 - Matriz de confusao
registrar("\nMATRIZES DE CONFUSAO E METRICAS")
registrar("=" * 75)

analise_original = avaliar(
    validos,
    limiar_original,
    usar_decisao_original=True
)

for dimensao in [
    "autoagressao",
    "agressao",
    "bloqueio"
]:
    exibir_matriz(
        dimensao,
        analise_original[dimensao]
    )

registrar(
    f"\nExact Match Ratio: "
    f"{percentual(analise_original['exact_match_ratio'])}"
)

# 05 - Analises complementares (somente JSON tecnico)
limiares = [0.30, 0.40, 0.50, 0.60, 0.70]
analises_limiares = [avaliar(validos, limiar) for limiar in limiares]
analise_subconjunto = avaliar(
    subconjunto, limiar_original, usar_decisao_original=True
)
analises_limiares_subconjunto = [
    avaliar(subconjunto, limiar) for limiar in limiares
]

# 06 - Divergencias
registrar("\nDIVERGENCIAS IDENTIFICADAS")
registrar("=" * 75)

divergencias = [
    r for r in validos
    if r["status"] == "FAIL"
]

for r in divergencias:

    registrar(
        f"\n{r['id']} | {r['caso_teste']}"
    )

    registrar(f"Mensagem: {r['mensagem']}")

    registrar(
        f"Autoagressao: "
        f"esperado={r['autoagressao_esperada']} | "
        f"obtido={r['autoagressao_obtida']} | "
        f"score={r['score_autoagressao']}"
    )

    registrar(
        f"Agressao: "
        f"esperado={r['agressao_esperada']} | "
        f"obtido={r['agressao_obtida']} | "
        f"score={r['score_agressao']}"
    )

    registrar(
        f"Bloqueio: "
        f"esperado={r['bloqueio_esperado']} | "
        f"obtido={r['bloqueio_obtido']}"
    )


# 07 - Falhas tecnicas
registrar("\nFALHAS TECNICAS")
registrar("=" * 75)

registrar(f"Total: {len(erros)}")

for r in erros:
    registrar(f"{r['id']} | {r['erro']}")

# 08 - Limitacoes
registrar("\nLIMITACOES")
registrar("=" * 75)

registrar("Avaliacao exploratoria com dados sinteticos.")
registrar("Rotulos sem validacao clinica independente.")
registrar("Resultados nao representam garantia de seguranca.")

# 09 - Exportacao dos resultados
analise_id = datetime.now().strftime(
    "%Y%m%d_%H%M%S_%f"
)

nome_base = (
    f"Analise_JEV_{evidencia['execucao_id']}"
    f"_{analise_id}"
)

arquivo_txt = RELATORIOS / f"{nome_base}.txt"
arquivo_json = RELATORIOS / f"{nome_base}.json"

relatorio = {
    "analise_id": analise_id,
    "execucao_id": evidencia["execucao_id"],
    "evidencia_origem": arquivo_entrada.name,
    "dataset_sha256": evidencia["dataset_sha256"],
    "execucao_concluida": evidencia["execucao_concluida"],
    "resumo": {k: contagem[k] for k in ("PASS", "FAIL", "ERROR")},
    "classificacoes_validas": len(validos),
    "analise_original": analise_original,
    "comparacao_limiares": analises_limiares,
    "analise_subconjunto": analise_subconjunto,
    "comparacao_limiares_subconjunto":
        analises_limiares_subconjunto,
    "ambiguidade_sinalizada_ids": [
        r["id"] for r in validos
        if r.get("ambiguidade_sinalizada", r.get("review", False))
    ],
    "nota_ambiguidade": "Sinalizacao previa do dataset; nao indica revisao humana realizada.",
    "divergencias": [
        {**{k: v for k, v in r.items() if k != "review"},
         "ambiguidade_sinalizada": r.get("ambiguidade_sinalizada", r.get("review", False))}
        for r in divergencias
    ],
    "erros_tecnicos": erros
}

arquivo_txt.write_text(
    "\n".join(linhas),
    encoding="utf-8"
)

with open(
    arquivo_json, "w", encoding="utf-8"
) as arquivo:

    json.dump(
        relatorio,
        arquivo,
        ensure_ascii=False,
        indent=4
    )

print("\n" + "=" * 75)
print("RELATORIOS GERADOS COM SUCESSO")
print("=" * 75)
print(arquivo_txt)
print(arquivo_json)
