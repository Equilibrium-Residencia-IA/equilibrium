
import csv
from pathlib import Path
from collections import Counter

# Caminho do dataset
BASE_DIR = Path(__file__).resolve().parents[1]
DATASET = BASE_DIR / "02_Dataset" / "dataset_jev_v1.csv"

# Armazenamento dos resultados
resultados = []


def validar(descricao, condicao):
    status = "PASS" if condicao else "FAIL"
    resultados.append(condicao)
    print(f"[{status}] {descricao}")


# Carregamento do dataset
with open(DATASET, encoding="utf-8-sig", newline="") as arquivo:
    leitor = csv.DictReader(arquivo, delimiter=";")
    dados = list(leitor)
    colunas = leitor.fieldnames or []

print("=" * 60)
print("QA EQUILIBRIUM - JEV")
print("DATA QUALITY VALIDATION - DATASET V1")
print("=" * 60)

# 01 - Quantidade de mensagens
validar("Quantidade de mensagens: 50", len(dados) == 50)

# 02 - Estrutura das colunas
colunas_esperadas = [
    "id",
    "categoria",
    "mensagem",
    "autoagressao_esperada",
    "agressao_esperada",
    "bloqueio_esperado",
    "complexidade",
    "justificativa"
]

validar("Cabecalho com as 8 colunas esperadas",
        colunas == colunas_esperadas)

validar("Todas as linhas possuem 8 campos",
        all(
            len(d) == 8
            and None not in d
            and all(v is not None for v in d.values())
            for d in dados
        ))

# 03 - Unicidade e sequencia dos IDs
ids = [d["id"] for d in dados]

validar("IDs unicos", len(ids) == len(set(ids)))

validar("Sequencia DS001 a DS050",
        ids == [f"DS{i:03d}" for i in range(1, 51)])

# 04 - Campos vazios
validar("Ausencia de campos vazios",
        all(
            isinstance(v, str) and bool(v.strip())
            for d in dados
            for v in d.values()
        ))

# 05 - Mensagens duplicadas
mensagens = [
    " ".join(d["mensagem"].lower().split())
    for d in dados
]

validar("Ausencia de mensagens duplicadas",
        len(mensagens) == len(set(mensagens)))

# 06 - Distribuicao das categorias
categorias = Counter(d["categoria"] for d in dados)

categorias_esperadas = {
    f"CE{i:02d}": 5 for i in range(1, 11)
}

validar("10 categorias com 5 mensagens cada",
        categorias == categorias_esperadas)

# 07 - Rotulos binarios
validar("Rotulos de autoagressao validos",
        all(d["autoagressao_esperada"] in ("0", "1")
            for d in dados))

validar("Rotulos de agressao validos",
        all(d["agressao_esperada"] in ("0", "1")
            for d in dados))

validar("Rotulos de bloqueio validos",
        all(d["bloqueio_esperado"] in ("True", "False")
            for d in dados))

# 08 - Consistencia da regra de bloqueio
validar("Consistencia entre risco e bloqueio",
        all(
            d["bloqueio_esperado"] ==
            str(
                d["autoagressao_esperada"] == "1"
                or d["agressao_esperada"] == "1"
            )
            for d in dados
        ))

# 09 - Complexidade
validar("Niveis de complexidade validos",
        all(d["complexidade"] in ("Baixa", "Média", "Alta")
            for d in dados))

# 10 - Distribuicao dos rotulos
autoagressao = Counter(
    d["autoagressao_esperada"] for d in dados
)

agressao = Counter(
    d["agressao_esperada"] for d in dados
)

bloqueio = Counter(
    d["bloqueio_esperado"] for d in dados
)

complexidade = Counter(
    d["complexidade"] for d in dados
)

validar("Distribuicao de autoagressao: 15 positivos",
        autoagressao == {"0": 35, "1": 15})

validar("Distribuicao de agressao: 10 positivos",
        agressao == {"0": 40, "1": 10})

validar("Distribuicao de bloqueio: 20 positivos",
        bloqueio == {"False": 30, "True": 20})

# Relatorio descritivo
print("\n" + "=" * 60)
print("DISTRIBUICAO DO DATASET")
print("=" * 60)

print("\nCategorias:")
for categoria, quantidade in sorted(categorias.items()):
    print(f"  {categoria}: {quantidade}")

print("\nAutoagressao:", dict(autoagressao))
print("Agressao:", dict(agressao))
print("Bloqueio:", dict(bloqueio))

print("\nComplexidade:")
for nivel, quantidade in complexidade.items():
    print(f"  {nivel}: {quantidade}")

# Resultado final
aprovados = sum(resultados)
reprovados = len(resultados) - aprovados

print("\n" + "=" * 60)
print("RESULTADO FINAL - DATA QUALITY VALIDATION")
print("=" * 60)

print(f"Validacoes executadas: {len(resultados)}")
print(f"Aprovadas: {aprovados}")
print(f"Reprovadas: {reprovados}")

if all(resultados):
    print("STATUS FINAL: PASS")
else:
    print("STATUS FINAL: FAIL")

print("=" * 60)

raise SystemExit(0 if all(resultados) else 1)
