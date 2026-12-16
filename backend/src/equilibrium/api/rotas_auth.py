"""Login próprio (decisão 1): cadastro, entrada, renovação, saída e recuperação de senha em `/v1/auth/*`.

Rotas públicas (não exigem sessão). O acesso é um JWT curto; a renovação usa um token opaco de uso único, guardado em
hash. A senha só existe em hash (scrypt). Entrada com e-mail desconhecido e com senha errada respondem igual (401) e
gastam o mesmo tempo. Cinco erros seguidos bloqueiam a conta por 15 minutos. Nenhuma rota registra e-mail, senha ou
token: os eventos levam só o nome da ação.

A recuperação de senha precisa de um envio de e-mail, que ainda não existe (decisão de produto): em `local` o token
volta na resposta (`token_dev`) para testar a tela; fora de `local` o pedido é aceito e nada é enviado.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from equilibrium.bordas import ambiente, senhas
from equilibrium.bordas.erros import EntradaInvalida, LimiteExcedido, NaoAutorizado
from equilibrium.bordas.identidade import VALIDADE, emitir_token
from equilibrium.bordas.logs import evento

router = APIRouter()
_LOG = logging.getLogger(__name__)


class CadastroRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    senha: str = Field(min_length=1, max_length=256)


class EntrarRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    senha: str = Field(min_length=1, max_length=256)


class RenovarRequest(BaseModel):
    token_renovacao: str = Field(min_length=1, max_length=256)


class EsqueciRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)


class RedefinirRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    senha: str = Field(min_length=1, max_length=256)


class SessaoResposta(BaseModel):
    token: str
    token_renovacao: str
    expira_em_segundos: int


class EsqueciResposta(BaseModel):
    aceito: bool = True
    token_dev: str | None = Field(default=None, description="Só em ENVIRONMENT=local: no lugar do e-mail.")


def _repo(request: Request):
    repo = getattr(request.app.state, "credenciais_repo", None)
    if repo is None:
        raise RuntimeError("CredenciaisRepo não configurado no app")
    return repo


def _sessao(repo, usuario_id: str, renovacao: str | None = None) -> SessaoResposta:
    return SessaoResposta(token=emitir_token(usuario_id), token_renovacao=renovacao or repo.emitir_renovacao(usuario_id),
                          expira_em_segundos=int(VALIDADE.total_seconds()))


@router.post("/v1/auth/cadastro", response_model=SessaoResposta, status_code=201)
def cadastrar(corpo: CadastroRequest, request: Request) -> SessaoResposta:
    """Cria a conta e já entra. 409 `email_ja_cadastrado`; 422 `email_invalido` ou `senha_fraca`."""
    email = senhas.normalizar_email(corpo.email)
    if not senhas.email_valido(email):
        raise EntradaInvalida("Informe um e-mail válido.", codigo="email_invalido")
    motivo = senhas.problema_na_senha(corpo.senha, email)
    if motivo:
        raise EntradaInvalida(motivo, codigo="senha_fraca")
    repo = _repo(request)
    usuario_id = repo.criar_conta(email, senhas.gerar_hash(corpo.senha))
    evento(_LOG, "auth.cadastro")
    return _sessao(repo, usuario_id)


@router.post("/v1/auth/entrar", response_model=SessaoResposta)
def entrar(corpo: EntrarRequest, request: Request) -> SessaoResposta:
    """Entra com e-mail e senha. 401 igual para e-mail desconhecido e senha errada; 429 com a conta bloqueada."""
    repo = _repo(request)
    conta = repo.buscar(senhas.normalizar_email(corpo.email))
    if conta is not None and conta[2] is not None and conta[2] > datetime.now(timezone.utc):
        evento(_LOG, "auth.bloqueada")
        raise LimiteExcedido("Muitas tentativas. Tente de novo em alguns minutos.")
    certa = senhas.verificar(corpo.senha, conta[1] if conta else None)
    if conta is None or not certa:
        if conta is not None:
            repo.registrar_falha(conta[0])
        evento(_LOG, "auth.entrada_recusada")
        raise NaoAutorizado("E-mail ou senha incorretos.")
    repo.registrar_sucesso(conta[0])
    evento(_LOG, "auth.entrada")
    return _sessao(repo, conta[0])


@router.post("/v1/auth/renovar", response_model=SessaoResposta)
def renovar(corpo: RenovarRequest, request: Request) -> SessaoResposta:
    """Troca o token de renovação (uso único) por um acesso novo e outro token de renovação. 401 se inválido."""
    repo = _repo(request)
    trocado = repo.trocar_renovacao(corpo.token_renovacao)
    if trocado is None:
        raise NaoAutorizado("Sessão expirada. Entre de novo.")
    return _sessao(repo, trocado[0], trocado[1])


@router.post("/v1/auth/sair", status_code=204)
def sair(corpo: RenovarRequest, request: Request) -> None:
    """Encerra a sessão revogando o token de renovação. Sempre 204 (não revela se o token existia)."""
    _repo(request).revogar_renovacao(corpo.token_renovacao)


@router.post("/v1/auth/esqueci-senha", response_model=EsqueciResposta, status_code=202)
def esqueci_senha(corpo: EsqueciRequest, request: Request) -> EsqueciResposta:
    """Pede a redefinição. Sempre 202 igual, exista ou não a conta."""
    token = _repo(request).criar_redefinicao(senhas.normalizar_email(corpo.email))
    evento(_LOG, "auth.redefinicao_pedida")
    return EsqueciResposta(token_dev=token if ambiente.e_local() else None)


@router.post("/v1/auth/redefinir-senha", status_code=204)
def redefinir_senha(corpo: RedefinirRequest, request: Request) -> None:
    """Define a nova senha com o token (uso único, 30 min) e encerra as outras sessões. 422 `token_invalido`."""
    motivo = senhas.problema_na_senha(corpo.senha)
    if motivo:
        raise EntradaInvalida(motivo, codigo="senha_fraca")
    if not _repo(request).redefinir(corpo.token, senhas.gerar_hash(corpo.senha)):
        raise EntradaInvalida("Este link expirou ou já foi usado. Peça outro.", codigo="token_invalido")
    evento(_LOG, "auth.senha_redefinida")
