"""Worker interno do A2.

Executado pela automação ou pela linha de comando, nunca como interface conversacional.
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from A2.worker import executar_analise_automatica


def main() -> int:
    parser = argparse.ArgumentParser(description="Executa uma análise automática do A2.")
    parser.add_argument("--inicio")
    parser.add_argument("--fim")
    parser.add_argument(
        "--forcar",
        action="store_true",
        help="Gera novamente mesmo que já exista relatório para o período.",
    )
    args = parser.parse_args()

    relatorio = executar_analise_automatica(
        periodo_inicio=args.inicio,
        periodo_fim=args.fim,
        forcar=args.forcar,
    )
    if relatorio is None:
        print("A2: relatório já existente; nenhuma duplicata foi criada.")
    else:
        print(f"A2: relatório automático gerado para {relatorio['total_entradas']} entradas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
