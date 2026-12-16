"""Restauração coordenada em banco isolado (B6.7). NUNCA aponte para o banco de produção em uso.

    python backend/scripts/restaurar.py --origem PASTA --destino-url postgresql://... [--chroma-pasta DIR] [--registro ARQ]
    python backend/scripts/restaurar.py --reabrir --destino-url postgresql://...

Confere o backup, carrega, reaplica as exclusões do registro externo, verifica e deixa o tráfego FECHADO.
`--reabrir` só funciona se a verificação passou. Saída: 0 ok, 1 verificação reprovada, 2 backup inválido ou destino com dados.
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import chromadb  # noqa: E402

from equilibrium.bordas.chroma.cliente import criar_cliente  # noqa: E402
from equilibrium.bordas.chroma.colecao import abrir_colecao_fixada  # noqa: E402
from equilibrium.bordas.chroma.momentos import DIMENSAO_EMBEDDING  # noqa: E402
from equilibrium.config import DADOS_DIR  # noqa: E402
from equilibrium.integracoes import armazenamento  # noqa: E402
from equilibrium.operacao import restauracao  # noqa: E402

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--origem", type=Path)
    a.add_argument("--destino-url", required=True)
    a.add_argument("--chroma-pasta", type=Path, help="Chroma local de destino (ensaio); sem isto usa CHROMA_HOST ou o padrão")
    a.add_argument("--registro", type=Path, default=None, help="registro de exclusões (padrão: EQ_REGISTRO_EXCLUSOES)")
    a.add_argument("--reabrir", action="store_true")
    args = a.parse_args()
    try:
        if args.reabrir:
            restauracao.reabrir(args.destino_url)
            print("[restaurar] tráfego reaberto")
            sys.exit(0)
        if args.origem is None:
            a.error("--origem é obrigatório")
        cliente = chromadb.PersistentClient(path=str(args.chroma_pasta)) if args.chroma_pasta else criar_cliente(DADOS_DIR / "chroma")
        colecao = abrir_colecao_fixada(cliente, "momentos", armazenamento.MODELO_EMBEDDING, DIMENSAO_EMBEDDING)
        relatorio = restauracao.restaurar(args.origem, args.destino_url, colecao, registro=args.registro)
    except (restauracao.BackupInvalido, restauracao.DestinoNaoVazio, restauracao.ReaberturaRecusada) as erro:
        print(f"[restaurar] RECUSADO: {erro}")
        sys.exit(2)
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    print("[restaurar] verificação " + ("OK; o tráfego continua fechado até --reabrir" if relatorio["ok"] else "REPROVADA; NÃO reabra"))
    sys.exit(0 if relatorio["ok"] else 1)
