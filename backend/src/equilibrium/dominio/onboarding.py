"""Regras do onboarding determinístico (§1), independentes de banco e de HTTP.

O app conduz o formulário; o backend valida o lote contra o esquema da versão aceita e
transforma cada resposta numa memória do Perfil com chave semântica estável. O fluxo não
chama o modelo e não cria Momentos.

- "Prefiro não responder" é omitir o campo: nenhuma resposta vazia ou com esse texto é aceita.
- Campos de escolha aceitam um texto livre opcional ("Escrever com minhas palavras").
- A lista (`tipo = lista`, ex.: rede de apoio) vira uma memória por item, com chave
  `<chave do campo>.<nome normalizado>`; item ausente numa nova lista é preservado.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from equilibrium.dominio import tipos as t

_NAO_RESPONDER = {"prefironaoresponder"}
CAMPOS_DO_ITEM = ("nome_ou_apelido", "relacao")


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def normalizar_nome(nome: str) -> str:
    """`'  Cláudia '` → `'claudia'`; `'Seu João'` → `'seu-joao'`. Vazio se não sobrar letra ou número."""
    return re.sub(r"[^a-z0-9]+", "-", _sem_acento(nome).casefold()).strip("-")


def _eh_nao_responder(valor: object) -> bool:
    """"Prefiro não responder" (em qualquer grafia) nunca é um valor: o cliente omite o campo."""
    return isinstance(valor, str) and re.sub(r"[^a-z]", "", _sem_acento(valor).casefold()) in _NAO_RESPONDER


@dataclass(frozen=True)
class ItemDaLista:
    nome: str
    relacao: str
    slug: str
    revisao_esperada: int | None


@dataclass(frozen=True)
class Unidade:
    """Uma memória a gravar: o campo inteiro (escalar) ou um item da lista."""

    campo: t.CampoAnamnese
    chave: str
    valor: object
    texto_livre: str | None
    revisao_esperada: int | None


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
        erro = _validar_resposta(campo, resposta)
        if erro:
            erros[resposta.campo_id] = erro
        elif resposta.revisao_esperada is not None and resposta.revisao_esperada < 1:
            erros[resposta.campo_id] = "revisão esperada inválida"
    return erros


def _validar_resposta(campo: t.CampoAnamnese, resposta: t.RespostaOnboarding) -> str | None:
    regras = campo.regras or {}
    valor, livre = resposta.valor, resposta.texto_livre
    vazio = valor is None or valor == "" or valor == []
    if livre is not None:
        erro = _validar_livre(campo, livre)
        if erro:
            return erro
    if vazio:
        if livre is not None and campo.tipo in ("opcao", "multipla"):
            return None  # só "com minhas palavras"
        if regras.get("obrigatorio"):
            return "resposta obrigatória"
        return "para não responder, omita o campo; para remover, use a edição do Perfil"
    return _validar_valor(campo, valor)


def _validar_livre(campo: t.CampoAnamnese, livre: object) -> str | None:
    regras = (campo.regras or {}).get("texto_livre")
    if not regras or campo.tipo not in ("opcao", "multipla"):
        return "este campo não aceita texto livre"
    if not isinstance(livre, str) or not livre.strip():
        return "texto livre vazio"
    if len(livre.strip()) > int(regras.get("max_caracteres", 200)):
        return "texto livre acima do limite"
    if _eh_nao_responder(livre):
        return "para não responder, omita o campo"
    return None


def _validar_valor(campo: t.CampoAnamnese, valor: object) -> str | None:
    regras = campo.regras or {}
    if _eh_nao_responder(valor):
        return "para não responder, omita o campo"
    if campo.tipo == "texto":
        if not isinstance(valor, str):
            return "esperava texto"
        texto = valor.strip()
        if not texto:
            return "texto vazio"
        if len(texto) < int(regras.get("min_caracteres", 1)):
            return "texto curto demais"
        if len(texto) > int(regras.get("max_caracteres", 200)):
            return "texto acima do limite"
        if regras.get("uma_linha") and re.search(r"[\r\n]", valor):
            return "use uma única linha"
    elif campo.tipo == "opcao":
        if not isinstance(valor, str) or valor not in regras.get("opcoes", []):
            return "opção inválida"
    elif campo.tipo == "multipla":
        opcoes = regras.get("opcoes", [])
        if not isinstance(valor, list) or any(not isinstance(v, str) or v not in opcoes for v in valor):
            return "opções inválidas"
        if len(set(valor)) != len(valor):
            return "opções repetidas"
    elif campo.tipo == "booleano":
        if not isinstance(valor, bool):
            return "esperava verdadeiro ou falso"
    elif campo.tipo == "lista":
        return _validar_lista(campo, valor)
    else:
        return "tipo de campo desconhecido"
    return None


def _validar_lista(campo: t.CampoAnamnese, valor: object) -> str | None:
    regras = campo.regras or {}
    if not isinstance(valor, list):
        return "esperava uma lista"
    if len(valor) > int(regras.get("max_itens", 5)):
        return "itens demais"
    limite = int(regras.get("item_max_caracteres", 60))
    slugs: set[str] = set()
    for item in valor:
        if not isinstance(item, dict) or set(item) - {*CAMPOS_DO_ITEM, "revisao_esperada"}:
            return "item inválido"
        nome, relacao = item.get("nome_ou_apelido"), item.get("relacao", "")
        if not isinstance(nome, str) or not nome.strip() or not isinstance(relacao, str):
            return "item sem nome"
        if re.search(r"[\r\n]", nome + relacao):
            return "use uma única linha em cada item"
        if len(nome.strip()) > limite or len(relacao.strip()) > limite:
            return "item acima do limite"
        slug = normalizar_nome(nome)
        if not slug:
            return "nome sem letras ou números"
        if slug in slugs:
            return "pessoa repetida na lista"
        slugs.add(slug)
        revisao = item.get("revisao_esperada")
        if revisao is not None and (isinstance(revisao, bool) or not isinstance(revisao, int) or revisao < 1):
            return "revisão esperada inválida"
        if _eh_nao_responder(nome):
            return "para não responder, omita o campo"
    return None


def itens_da_lista(valor: list) -> list[ItemDaLista]:
    """Itens já validados de um campo `lista`."""
    return [
        ItemDaLista(nome=i["nome_ou_apelido"].strip(), relacao=(i.get("relacao") or "").strip(),
                    slug=normalizar_nome(i["nome_ou_apelido"]), revisao_esperada=i.get("revisao_esperada"))
        for i in valor
    ]


def unidades(formulario: t.FormularioAnamnese, respostas: list[t.RespostaOnboarding]) -> list[Unidade]:
    """Memórias a gravar para o lote (validado): uma por campo escalar, uma por item de lista."""
    campos = {c.campo_id: c for c in formulario.campos}
    saida: list[Unidade] = []
    for r in respostas:
        campo = campos[r.campo_id]
        if campo.tipo == "lista":
            for item in itens_da_lista(r.valor):  # type: ignore[arg-type]
                saida.append(Unidade(campo, f"{campo.chave_semantica}.{item.slug}",
                                     {"nome_ou_apelido": item.nome, "relacao": item.relacao}, None,
                                     item.revisao_esperada))
        else:
            livre = r.texto_livre.strip() if r.texto_livre else None
            valor = None if r.valor in (None, "", []) else r.valor
            saida.append(Unidade(campo, campo.chave_semantica, valor, livre, r.revisao_esperada))
    return saida


def texto_da_memoria(campo: t.CampoAnamnese, valor: object, data: date | None = None,
                     texto_livre: str | None = None) -> str:
    """Texto visível da memória a partir do modelo do campo.

    Escolhas aparecem pelo rótulo; `{data}` vira DD/MM/AAAA; o texto livre acompanha ou substitui a escolha.
    """
    rotulos = (campo.regras or {}).get("rotulos", {})
    if isinstance(valor, dict):  # item de lista
        nome, relacao = valor.get("nome_ou_apelido", ""), valor.get("relacao", "")
        valor = f"{nome} ({relacao})" if relacao else nome
    elif isinstance(valor, list):
        valor = ", ".join(str(rotulos.get(v, v)) for v in valor)
    elif isinstance(valor, bool):
        valor = "sim" if valor else "não"
    elif valor is not None:
        valor = rotulos.get(valor, valor)
    quando = f"{data.day:02d}/{data.month:02d}/{data.year}" if data else ""
    livre = (campo.regras or {}).get("texto_livre", {})
    if valor is None:  # só com as palavras da pessoa
        return f'{livre.get("introducao", "Em suas palavras:")} "{texto_livre}"'.strip()
    texto = campo.modelo_texto.format(valor=str(valor).strip(), data=quando)
    return f'{texto} Nas palavras da pessoa: "{texto_livre}".' if texto_livre else texto
