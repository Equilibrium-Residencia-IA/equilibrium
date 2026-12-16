"""Sobe a API real e o protótipo web (pasta `web/`) no mesmo endereço.

Uso local, só em desenvolvimento:

    python backend/scripts/prototipo.py

Abre em http://127.0.0.1:8000/app/ (outra porta: PORTA_PROTOTIPO=8001). O protótipo chama
a API /v1 real. Três coisas existem só neste processo, porque o produto ainda não as tem:

- `/dev/token`: entra com as contas de desenvolvimento de `semear.py` (não há login);
- `/dev/apoio-proximo`: busca UPA, UBS e CAPS a partir do botão "Preciso de ajuda agora",
  sem turno de risco (a rota /v1 exige um), e diz por que a busca falhou;
- formulário de anamnese provisório `prototipo-v1`, publicado só se nenhum estiver publicado.

O script se recusa a subir fora de `AMBIENTE=dev`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "backend" / "src"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")
load_dotenv(RAIZ / "backend" / ".env")

if os.getenv("AMBIENTE", "dev") != "dev":
    raise SystemExit("O protótipo só roda com AMBIENTE=dev.")

import uvicorn  # noqa: E402
from fastapi import HTTPException, Request  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from equilibrium.api.app import criar_app_producao  # noqa: E402
from equilibrium.api.deps import obter_contexto  # noqa: E402
from equilibrium.bordas.db import conectar  # noqa: E402
from equilibrium.bordas.identidade import emitir_token  # noqa: E402
from equilibrium.bordas.provedores import provedor_habilitado  # noqa: E402
from equilibrium.dominio import tipos as t  # noqa: E402

CONTAS_DEV = ("dev-1", "dev-2")

# Questionário provisório, só para o protótipo: o oficial ainda está em aberto no time.
FORMULARIO_PROTOTIPO = t.FormularioAnamnese(versao="prototipo-v1", campos=(
    t.CampoAnamnese("nome", "nome_preferido", "texto", "preferencia",
                    "Prefere ser chamado(a) de {valor}.", {"obrigatorio": True, "max_caracteres": 40}, 1),
    t.CampoAnamnese("sono", "sono_recente", "opcao", "rotina", "Sobre o sono nas últimas semanas: {valor}.",
                    {"opcoes": ["Durmo bem", "Acordo várias vezes", "Tenho dificuldade para dormir"]}, 2),
    t.CampoAnamnese("energia", "energia_recente", "opcao", "rotina", "Sobre a energia durante o dia: {valor}.",
                    {"opcoes": ["Tenho energia", "Oscila bastante", "Ando cansado(a)"]}, 3),
    t.CampoAnamnese("peso", "temas_que_pesam", "multipla", "contexto", "O que tem pesado ultimamente: {valor}.",
                    {"opcoes": ["Trabalho ou estudos", "Relações", "Saúde", "Dinheiro", "Nada em especial"]}, 4),
    t.CampoAnamnese("objetivo", "objetivo_no_app", "multipla", "objetivo", "Espera do Equilibrium: {valor}.",
                    {"opcoes": ["Entender minhas emoções", "Lidar com ansiedade e estresse", "Dormir melhor",
                                "Ter um registro do meu dia"]}, 5),
    t.CampoAnamnese("tempo", "tempo_de_checkin", "opcao", "preferencia", "Prefere check-ins de {valor}.",
                    {"opcoes": ["até 3 minutos", "uns 5 minutos", "sem pressa"]}, 6),
))


class TokenDevRequest(BaseModel):
    conta: str


class CoordenadasDev(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


def _publicar_formulario_provisorio(repo) -> None:
    """Publica `prototipo-v1` só quando não há nenhum formulário publicado."""
    if repo is None or repo.formulario() is not None:
        return
    repo.publicar(FORMULARIO_PROTOTIPO)
    print("Formulário de anamnese provisório 'prototipo-v1' publicado.")


def _motivo_falha_places(latitude: float, longitude: float) -> str:
    """Repete uma consulta só para dizer por que o Google recusou (nunca mostra a chave)."""
    from equilibrium.integracoes.apoio_proximo import PlacesGoogle

    try:
        PlacesGoogle()._consultar("UPA", latitude, longitude)
        return "O Google respondeu agora; tente de novo."
    except HTTPError as erro:
        try:
            detalhe = json.loads(erro.read().decode("utf-8", "replace")).get("error", {})
            return f"O Google recusou a busca (HTTP {erro.code}, {detalhe.get('status', '')}): {detalhe.get('message', '')[:220]}"
        except ValueError:
            return f"O Google recusou a busca (HTTP {erro.code})."
    except (URLError, OSError) as erro:
        return f"Sem conexão com o Google Places ({type(erro).__name__})."


def criar_app_prototipo():
    """API de produção + rotas de protótipo + arquivos estáticos em /app."""
    app = criar_app_producao()
    _publicar_formulario_provisorio(app.state.onboarding_repo)

    @app.post("/dev/token", include_in_schema=False)
    def token_dev(corpo: TokenDevRequest) -> dict:
        if corpo.conta not in CONTAS_DEV:
            raise HTTPException(status_code=404, detail="Conta de desenvolvimento não encontrada")
        with conectar() as conexao:
            linha = conexao.execute(
                "SELECT id FROM usuarios WHERE emissor_identidade = 'dev' AND id_externo = %s",
                (corpo.conta,),
            ).fetchone()
        if linha is None:
            raise HTTPException(
                status_code=404, detail="Conta não semeada: rode python backend/scripts/semear.py"
            )
        return {"token": emitir_token(str(linha[0]))}

    @app.post("/dev/apoio-proximo", include_in_schema=False)
    def apoio_dev(corpo: CoordenadasDev, request: Request) -> dict:
        contexto = obter_contexto(request, request.headers.get("authorization"))
        limitador = app.state.limitador_apoio
        if not limitador.permitir(contexto.usuario_id):
            raise HTTPException(status_code=429, detail="Muitas buscas em pouco tempo. Espere um minuto.")
        if not provedor_habilitado("places"):
            return {"estado": "indisponivel", "unidades": [], "categorias_indisponiveis": [],
                    "motivo": "A busca está desligada neste ambiente: defina HABILITAR_PLACES=1 no .env."}
        if not os.getenv("GOOGLE_PLACES_API_KEY"):
            return {"estado": "indisponivel", "unidades": [], "categorias_indisponiveis": [],
                    "motivo": "Falta GOOGLE_PLACES_API_KEY no .env."}
        resultado = app.state.places.buscar(corpo.latitude, corpo.longitude)
        resposta = {
            "estado": resultado.estado,
            "categorias_indisponiveis": list(resultado.categorias_indisponiveis),
            "unidades": [u.__dict__ for u in resultado.unidades],
        }
        if resultado.estado in ("indisponivel", "parcial"):
            resposta["motivo"] = _motivo_falha_places(corpo.latitude, corpo.longitude)
        return resposta

    @app.get("/", include_in_schema=False)
    def raiz() -> RedirectResponse:
        return RedirectResponse("/app/")

    app.mount("/app", StaticFiles(directory=RAIZ / "web", html=True), name="app")
    return app


if __name__ == "__main__":
    porta = int(os.getenv("PORTA_PROTOTIPO", "8000"))
    print(f"Protótipo em http://127.0.0.1:{porta}/app/")
    uvicorn.run(criar_app_prototipo(), host="127.0.0.1", port=porta)
