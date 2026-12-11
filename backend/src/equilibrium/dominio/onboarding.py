"""Regras do onboarding determinístico (§1), independentes de banco e de HTTP.

O app conduz o formulário; o backend valida o lote contra o esquema da versão aceita e
transforma cada resposta numa memória do Perfil com chave semântica estável. O fluxo não
chama o modelo e não cria Momentos.
"""

from __future__ import annotations

from equilibrium.dominio import tipos as t


def validar(formulario: t.FormularioAnamnese, respostas: list[t.RespostaOnboarding]) -> dict[str, str]:
    """Erros por campo (vazio = lote válido). Omitir um campo preserva o valor anterior."""
    campos = {c.campo_id: c for c in formulario.campos}
    erros: dict[str, str] = {}
    vistos: set[str] = set()
    for resposta in respostas:
        campo = campos.get(resposta.campo_id)
        if campo is None:
            erros[resposta.campo_id] = "campo desconhecido nesta versão do formulário"
            continue
        if resposta.campo_id in vistos:
            erros[resposta.campo_id] = "campo repetido no lote"
            continue
        vistos.add(resposta.campo_id)
        erro = _validar_valor(campo, resposta.valor)
        if erro:
            erros[resposta.campo_id] = erro
        elif resposta.revisao_esperada is not None and resposta.revisao_esperada < 1:
            erros[resposta.campo_id] = "revisão esperada inválida"
    return erros


def _validar_valor(campo: t.CampoAnamnese, valor: object) -> str | None:
    regras = campo.regras or {}
    vazio = valor is None or valor == "" or valor == []
    if vazio:
        return "resposta obrigatória" if regras.get("obrigatorio") else "use a edição do Perfil para remover"
    if campo.tipo == "texto":
        if not isinstance(valor, str):
            return "esperava texto"
        if len(valor.strip()) > int(regras.get("max_caracteres", 200)):
            return "texto acima do limite"
    elif campo.tipo == "opcao":
        if valor not in regras.get("opcoes", []):
            return "opção inválida"
    elif campo.tipo == "multipla":
        opcoes = regras.get("opcoes", [])
        if not isinstance(valor, list) or any(v not in opcoes for v in valor):
            return "opções inválidas"
    elif campo.tipo == "booleano":
        if not isinstance(valor, bool):
            return "esperava verdadeiro ou falso"
    else:
        return "tipo de campo desconhecido"
    return None


def texto_da_memoria(campo: t.CampoAnamnese, valor: object) -> str:
    """Texto visível da memória a partir do modelo do campo."""
    if isinstance(valor, list):
        valor = ", ".join(str(v) for v in valor)
    elif isinstance(valor, bool):
        valor = "sim" if valor else "não"
    return campo.modelo_texto.format(valor=str(valor).strip())
