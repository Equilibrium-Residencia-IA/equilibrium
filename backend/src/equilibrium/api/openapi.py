"""Documentação do contrato de erro no OpenAPI (§3): o esquema `Erro`, com exemplo, em cada operação de `/v1`."""

from __future__ import annotations

from fastapi import FastAPI

_ERRO = {
    "type": "object",
    "required": ["codigo", "mensagem", "request_id"],
    "properties": {
        "codigo": {"type": "string", "description": "Código estável, para o cliente decidir o que fazer."},
        "mensagem": {"type": "string", "description": "Texto curto para a pessoa, sem dados internos."},
        "request_id": {"type": "string", "description": "Igual ao cabeçalho `X-Request-Id`."},
    },
    "example": {"codigo": "nao_encontrado", "mensagem": "Recurso não encontrado.",
                "request_id": "0b9f6c1e-6c1a-4b43-9a58-7f3a3f1d2c11"},
}
_DESCRICOES = {
    "401": "Token ausente, inválido ou expirado.",
    "404": "Recurso inexistente ou de outra conta (sem revelar o dono).",
    "409": "Conflito: revisão esperada diferente, chave de idempotência reutilizada ou turno em andamento.",
    "422": "Corpo, parâmetro ou cabeçalho inválido (o valor enviado não é devolvido).",
    "429": "Limite de uso excedido.",
    "503": "Dependência indisponível; nada foi parcialmente aplicado sem aviso.",
}
_ESCRITA = {"post", "put", "patch", "delete"}


def instalar(app: FastAPI) -> None:
    original = app.openapi

    def openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        doc = original()
        doc.setdefault("components", {}).setdefault("schemas", {})["Erro"] = _ERRO
        ref = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Erro"}}}}
        for caminho, operacoes in doc["paths"].items():
            if not caminho.startswith("/v1"):
                continue
            for metodo, operacao in operacoes.items():
                status = ["401", "422", "503"]
                if "{" in caminho or caminho in ("/v1/apoio-proximo",) or "chats" in caminho:
                    status.append("404")
                if metodo in _ESCRITA and caminho not in ("/v1/apoio-proximo",):
                    status.append("409")
                if caminho == "/v1/apoio-proximo":
                    status += ["409", "429"]
                for codigo in status:
                    operacao["responses"][codigo] = {"description": _DESCRICOES[codigo], **ref}
        app.openapi_schema = doc
        return doc

    app.openapi = openapi  # type: ignore[method-assign]
