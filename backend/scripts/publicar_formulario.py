"""Publica o questionário de onboarding (`dominio/formularios/<versao>.json`) no PostgreSQL.

Uma versão publicada é imutável: se já existe, confere que o conteúdo do arquivo é o mesmo que foi publicado
(pelo hash registrado) e não faz nada; se o arquivo mudou, falha e pede uma versão nova (`anamnese-v2`).

    python backend/scripts/publicar_formulario.py [versao]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from equilibrium.bordas.erros import Conflito  # noqa: E402
from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres  # noqa: E402
from equilibrium.dominio import formulario_anamnese  # noqa: E402


def publicar(versao: str = formulario_anamnese.VERSAO_ATUAL) -> str:
    """`publicado` ou `ja_publicado` (idêntico). Levanta se a versão publicada difere do arquivo."""
    repo = OnboardingRepoPostgres()
    arquivo = formulario_anamnese.carregar(versao)
    try:
        repo.publicar(arquivo)
        return "publicado"
    except Conflito:
        if repo.formulario(versao) != arquivo:
            raise SystemExit(f"{versao} já está publicada com conteúdo diferente do arquivo: crie uma versão nova.") from None
        return "ja_publicado"


if __name__ == "__main__":
    print(f"[{publicar(*sys.argv[1:2])}] {sys.argv[1] if len(sys.argv) > 1 else formulario_anamnese.VERSAO_ATUAL}")
