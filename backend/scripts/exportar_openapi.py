"""Exporta o esquema OpenAPI da API para um arquivo (artefato do CI, §12.1). Sem banco, sem provedores, sem rede.

    python backend/scripts/exportar_openapi.py artefatos/openapi.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.api.app import criar_app  # noqa: E402

if __name__ == "__main__":
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
    destino.parent.mkdir(parents=True, exist_ok=True)
    esquema = criar_app().openapi()
    destino.write_text(json.dumps(esquema, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(f"[openapi] {len(esquema['paths'])} caminhos em {destino}")
