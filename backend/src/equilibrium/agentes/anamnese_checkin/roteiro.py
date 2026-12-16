"""Roteiro do check-in: as perguntas e a ORDEM vêm do backend, não do modelo.

O check-in percorre cinco etapas fixas, uma pergunta por resposta do assistente:

    1. Ocupação  2. Lazer e bem-estar  3. Convívio social  4. Sono  5. Situações desafiadoras

O modelo só reconhece brevemente o que a pessoa disse (e usa as ferramentas de sempre). A pergunta da próxima
etapa é acrescentada pelo backend, palavra por palavra, depois dos guardrails de saída: assim a ordem e o texto
não dependem do que o modelo decide. Perguntas que o modelo faça por conta própria são removidas da resposta.

O estado é o próprio histórico: a resposta N do assistente (sem contar as orientações de risco) pergunta a etapa N.
Nada é gravado à parte, então a conversa e o roteiro nunca divergem. Concluídas as cinco etapas, o roteiro termina
e o assistente volta a conversar livremente (e pode oferecer encerrar o check-in).

As perguntas se personalizam com o que a pessoa já declarou no Perfil (cada item citado nas palavras dela); sem
isso, usam a forma geral. O backend não classifica nem interpreta emoções: só escolhe o texto da pergunta.
Roteiro e frases são rascunho sujeito a revisão profissional (psicologia) antes do lançamento.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from equilibrium.dominio import tipos as t


def _plano(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c))


def _tem(texto: str, padrao: str) -> bool:
    return re.search(padrao, _plano(texto)) is not None


def _citar(texto: str) -> str:
    return texto.strip().rstrip(".!? ")


@dataclass(frozen=True)
class Etapa:
    id: str
    titulo: str


ETAPAS: tuple[Etapa, ...] = (
    Etapa("ocupacao", "Ocupação"),
    Etapa("lazer_bem_estar", "Lazer e bem-estar"),
    Etapa("convivio_social", "Convívio social"),
    Etapa("sono", "Sono"),
    Etapa("situacoes_desafiadoras", "Situações desafiadoras"),
)

# Perguntas gerais (sem dado no Perfil).
GERAIS = {
    "ocupacao": "Como anda o seu dia a dia, no trabalho ou nos estudos?",
    "lazer_bem_estar": "Como você aproveitou o seu tempo livre hoje?",
    "convivio_social": "Você teve alguma interação social hoje, com colegas, familiares ou amigos?",
    "sono": "Como você classifica a qualidade do seu sono na noite passada, e como está o seu nível de energia hoje?",
    "situacoes_desafiadoras": "Existe alguma situação que está gerando preocupação, estresse ou cansaço emocional hoje?",
}

_TRABALHO = r"\b(trabalh|emprego|profiss|servico|escritorio|carreira)"
_FACULDADE = r"\b(faculdade|estud|universidade|curso|graduac|escola|vestibular|prova)"
_LAZER = r"(lazer|hobby|gosta de|exerc|caminhad|corrid|academia|treino|leitura|\bler\b|yoga|danca|musica|jogar|meditac|pintar)"
_DESAFIO = r"(preocup|estress|ansios|pressao|prazo|cansac|conflito|brig|sobrecarg|dificuldade)"
_CONVIVIO = r"(familia|amig|colega|irma|irmao|\bmae\b|\bpai\b|namorad|marid|espos|vizinh)"
_ENCERRAR = re.compile(
    r"\b(encerrar|encerra|terminar|termina|parar por (hoje|aqui)|chega por hoje|tchau|ate (mais|amanha|logo)|"
    r"nao quero (mais )?(conversar|continuar)|quero parar)\b")


# Itens do Perfil criados pelo questionário (anamnese-v2): o texto segue o `modelo_texto` do campo, então o valor
# declarado é o que vem depois do prefixo. Se o formulário mudar o modelo, a pergunta cai na forma geral.
_PREFIXOS = {
    "onboarding.lazer_bem_estar": "Gosta de fazer no tempo livre: ",
    "onboarding.convivio_social": "Costuma ter contato no dia a dia com: ",
    "onboarding.situacoes_desafiadoras": "Declarou que costuma gerar preocupação, estresse ou cansaço: ",
}


def _declarado(ativos: Sequence[t.MemoriaPerfil], chave: str) -> str | None:
    """Valor declarado no campo `chave` do questionário (o item ativo mais recente), ou None."""
    prefixo = _PREFIXOS[chave]
    itens = [m for m in ativos if m.chave_semantica == chave and m.texto.startswith(prefixo)]
    if not itens:
        return None
    m = max(itens, key=lambda x: (x.atualizado_em or x.declarado_em or _MIN, x.revisao))
    valor = _citar(m.texto[len(prefixo):])
    return valor or None


def _nome_da_rede(m: t.MemoriaPerfil) -> str | None:
    """`onboarding.rede_apoio.clara` → `Clara` (pessoa cadastrada na rede de apoio)."""
    chave = m.chave_semantica or ""
    if chave.startswith("onboarding.rede_apoio."):
        return chave.rsplit(".", 1)[1].replace("-", " ").title()
    return None


def _ocupacao(ativos: Sequence[t.MemoriaPerfil]) -> str:
    textos = [m.texto for m in ativos]
    trabalho = any(_tem(x, _TRABALHO) for x in textos)
    faculdade = any(_tem(x, _FACULDADE) for x in textos)
    if trabalho and faculdade:
        return "Como anda o trabalho e a faculdade?"
    if trabalho:
        return "Como anda o trabalho?"
    if faculdade:
        return "Como anda a faculdade?"
    return GERAIS["ocupacao"]


def _com_perfil(ativos: Sequence[t.MemoriaPerfil], padrao: str, modelo: str, geral: str) -> str:
    """Cita, nas palavras da pessoa, o item mais recente do Perfil que combina com o tema."""
    candidatos = [m for m in ativos if _tem(m.texto, padrao) and not _nome_da_rede(m)]
    if not candidatos:
        return geral
    escolhido = max(candidatos, key=lambda m: (m.atualizado_em or m.declarado_em or _MIN, m.revisao))
    return modelo.format(item=_citar(escolhido.texto))


def _convivio(ativos: Sequence[t.MemoriaPerfil]) -> str:
    declarado = _declarado(ativos, "onboarding.convivio_social")
    if declarado:
        return f"Você teve contato hoje com {declarado}?"
    for m in ativos:
        nome = _nome_da_rede(m)
        if nome:
            return f"Você teve alguma interação com {nome} hoje?"
    return _com_perfil(ativos, _CONVIVIO, "Você registrou no seu perfil: “{item}”. Você teve algum contato assim hoje?",
                       GERAIS["convivio_social"])


_MIN = date.min


def pergunta(etapa: Etapa, ativos: Sequence[t.MemoriaPerfil]) -> str:
    """Texto exato da pergunta da etapa, personalizado pelo Perfil quando houver o dado."""
    if etapa.id == "ocupacao":
        return _ocupacao(ativos)
    if etapa.id == "lazer_bem_estar":
        declarado = _declarado(ativos, "onboarding.lazer_bem_estar")
        if declarado:
            return f"Sobre {declarado}, que você gosta de fazer no tempo livre: como foi isso hoje?"
        return _com_perfil(ativos, _LAZER, "Você registrou no seu perfil: “{item}”. Como foi isso hoje?",
                           GERAIS["lazer_bem_estar"])
    if etapa.id == "convivio_social":
        return _convivio(ativos)
    if etapa.id == "situacoes_desafiadoras":
        declarado = _declarado(ativos, "onboarding.situacoes_desafiadoras")
        if declarado:
            return f"Sobre {declarado}: como você tem lidado com isso hoje?"
        return _com_perfil(ativos, _DESAFIO, "Sobre o que você contou (“{item}”): como você tem lidado com isso hoje?",
                           GERAIS["situacoes_desafiadoras"])
    return GERAIS[etapa.id]


@dataclass(frozen=True)
class Passo:
    """Onde o roteiro está neste turno."""

    numero: int  # 1 a 5 = etapa a perguntar; 0 = roteiro concluído (ou pausado)
    etapa: Etapa | None
    pergunta: str
    concluido: bool = False


def instrucao_para_o_modelo(passo: Passo, encerrar: bool = False) -> str:
    """Texto da seção `Roteiro` do prompt de contexto. Não revela a pergunta: o backend a acrescenta."""
    if encerrar:
        return ("A pessoa quer encerrar ou pausar. Respeite: reconheça em uma frase, sem fazer pergunta. "
                "O backend não acrescentará pergunta neste turno.")
    if passo.concluido:
        return ("O roteiro do check-in (ocupação, lazer e bem-estar, convívio social, sono e situações desafiadoras) "
                "já foi percorrido. Reconheça o que a pessoa disse e, se fizer sentido, ofereça encerrar o check-in ou "
                "seguir conversando. No máximo uma pergunta.")
    return (f"Estamos na etapa {passo.numero} de {len(ETAPAS)} do check-in. A pessoa acabou de responder a etapa anterior "
            f"(ou de começar a conversa). O backend vai acrescentar, depois da sua resposta, a próxima pergunta do roteiro "
            f"(tema: {passo.etapa.titulo}). Por isso, NÃO faça pergunta nesta resposta: reconheça em uma ou duas frases "
            "curtas o que ela disse (e use as ferramentas se couber) e pare. Se ela pedir algo (ex.: uma informação), "
            "responda primeiro; a pergunta do roteiro vem em seguida, sem você anunciá-la.")


def quer_encerrar(mensagem: str) -> bool:
    return _ENCERRAR.search(_plano(mensagem)) is not None


_FRASES = re.compile(r"(?<=[.!?…])\s+")


def sem_perguntas(texto: str) -> str:
    """Remove da resposta do modelo as frases que são perguntas (a pergunta é do roteiro)."""
    frases = [f for f in _FRASES.split(texto.strip()) if f and not f.rstrip().endswith("?")]
    return " ".join(frases).strip()


def compor(resposta_do_modelo: str, passo: Passo | None) -> str:
    """Resposta final: o comentário do modelo (sem perguntas) e a pergunta do roteiro, ao pé da letra."""
    if passo is None or passo.concluido or not passo.pergunta:
        return resposta_do_modelo
    comentario = sem_perguntas(resposta_do_modelo)
    return f"{comentario}\n\n{passo.pergunta}" if comentario else passo.pergunta


# Orientações fixas de segurança não contam como pergunta do roteiro (ficam registradas no histórico).
def _eh_orientacao(texto: str, fixos: Sequence[str]) -> bool:
    return any(texto.strip() == f.strip() for f in fixos)


class Roteiro:
    """Decide a etapa do turno a partir do histórico e monta a pergunta a partir do Perfil."""

    def __init__(self, orientacoes_fixas: Sequence[str] = ()) -> None:
        self._fixas = tuple(orientacoes_fixas)

    def passo(self, historico: Sequence[t.Mensagem], ativos: Sequence[t.MemoriaPerfil]) -> Passo:
        perguntadas = sum(1 for m in historico if m.papel == "assistente" and not _eh_orientacao(m.texto, self._fixas))
        numero = perguntadas + 1
        if numero > len(ETAPAS):
            return Passo(0, None, "", concluido=True)
        etapa = ETAPAS[numero - 1]
        return Passo(numero, etapa, pergunta(etapa, ativos))
