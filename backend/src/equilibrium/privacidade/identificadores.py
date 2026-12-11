"""Remoção de identificadores antes de enviar texto a provedores (especificação, seção 6).

Duas camadas, ambas locais (nada sai da máquina):
1. Formatos conhecidos: e-mail, URL, CPF, CNPJ, RG, cartão SUS, cartão de pagamento,
   telefone, CEP e endereço ("Rua X, 123").
2. Reconhecimento contextual em português para nomes de pessoas e lugares: palavras
   capitalizadas fora do início da frase, títulos ("Dr. Paulo"), preposições de lugar
   ("em Campinas") e uma lista curta de prenomes comuns para o início da frase.

Os marcadores são consistentes dentro de uma chamada ([PESSOA_1] sempre para o mesmo nome)
e a tabela de substituição não é devolvida nem gravada. É remoção de identificadores,
não anonimização: o texto continua sendo dado pessoal.

Uso previsto: primeiro no classificador emocional (`jev/adaptadores.ClassificacaoJEV`).
Ativar na triagem só depois de comparar com os cenários de QA (seção 6).
"""

from __future__ import annotations

import re
import unicodedata

# --------------------------------------------------------------------------- formatos conhecidos
# Ordem importa: padrões mais específicos primeiro.
_FORMATOS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("URL", re.compile(r"\b(?:https?://|www\.)\S+", re.I)),
    ("CNPJ", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")),
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{11}\b")),
    ("CARTAO_SUS", re.compile(r"\b[1-9]\d{2}\s?\d{4}\s?\d{4}\s?\d{4}\b")),
    ("CARTAO", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
    ("RG", re.compile(r"\b\d{1,2}\.\d{3}\.\d{3}-?[\dXx]\b")),
    ("TELEFONE", re.compile(r"(?:\+?55\s?)?(?:\(?\b\d{2}\)?\s?)?\b9?\d{4}[-\s]?\d{4}\b")),
    ("CEP", re.compile(r"\b\d{5}-\d{3}\b")),
]

_TIPOS_ENDERECO = r"(?:Rua|R\.|Avenida|Av\.|Travessa|Alameda|Praça|Rodovia|Estrada|Largo|Viela)"
_ENDERECO = re.compile(
    rf"\b{_TIPOS_ENDERECO}\s+(?:(?:d[aeo]s?|[A-ZÀ-Ý][\wÀ-ÿ'.-]*)\s*)+(?:,?\s*(?:n[ºo°.]?\s*)?\d+)?",
)

# --------------------------------------------------------------------------- nomes e lugares
_CAP = r"[A-ZÀ-Ý][a-zà-ÿ'-]+"
_CONECTOR = r"(?:d[aeo]s?|e)"
_SEQUENCIA = re.compile(rf"\b{_CAP}(?:\s+(?:{_CONECTOR}\s+)?{_CAP})*")
_TITULOS = {"dr", "dra", "sr", "sra", "srta", "prof", "profa", "doutor", "doutora", "seu", "dona", "tia", "tio"}
_PREP_LUGAR = {"em", "no", "na", "nos", "nas", "pra", "para", "até", "ate", "perto", "bairro", "cidade"}
_CUES_LUGAR = {"hotel", "restaurante", "bairro", "cidade", "hospital", "escola", "faculdade", "universidade", "shopping", "parque",
               "clínica", "clinica", "colégio", "colegio", "praia", "igreja"}

# Palavras capitalizadas que não identificam ninguém (datas comemorativas, marcas, Deus...).
_NAO_IDENTIFICA = {
    "deus", "jesus", "natal", "páscoa", "pascoa", "carnaval", "réveillon", "reveillon", "ano", "novo",
    "equilibrium", "internet", "whatsapp", "instagram", "facebook", "tiktok", "youtube", "google", "netflix",
    "uber", "ifood", "spotify", "covid", "eu", "você", "voce", "ele", "ela", "nós", "eles", "elas",
}

# Início de frase só conta como nome se for um prenome comum (ou aparecer capitalizado no meio).
_PRENOMES = set("""
ana maria joão joao josé jose antônio antonio francisco carlos paulo pedro lucas luiz luis marcos
gabriel rafael daniel marcelo bruno eduardo felipe rodrigo gustavo fernando fábio fabio leonardo
mateus matheus thiago tiago diego vinícius vinicius andré andre ricardo sérgio sergio márcio marcio
juliana mariana fernanda patrícia patricia aline camila amanda bruna jéssica jessica letícia leticia
júlia julia beatriz larissa vanessa adriana sandra luciana carla gabriela rafaela isabela isabella
laura sofia sophia alice helena valentina manuela clara cecília cecilia lívia livia heloísa heloisa
luana lara bianca natália natalia carolina débora debora renata tatiana priscila raquel rita
simone sônia sonia vera regina rosa lúcia lucia márcia marcia cláudia claudia joana luísa luisa
enzo miguel arthur davi heitor bernardo samuel benjamin henrique murilo caio otávio otavio igor
marina paula roberto renato alexandre leandro vitor victor jorge sebastião sebastiao raimundo
manoel manuel geraldo luana yasmin kauã kaua nicolas guilherme alessandra elaine silvia sílvia
""".split())


def _normalizar(texto: str) -> str:
    return unicodedata.normalize("NFC", texto).casefold()


class _Marcadores:
    """Marcadores estáveis por valor dentro de uma única chamada."""

    def __init__(self):
        self._vistos: dict[tuple[str, str], str] = {}
        self._contagem: dict[str, int] = {}
        self.originais: dict[str, str] = {}  # marcador -> primeiro valor visto (só em memória)

    def __call__(self, tipo: str, valor: str) -> str:
        chave = (tipo, _normalizar(valor))
        if chave not in self._vistos:
            self._contagem[tipo] = self._contagem.get(tipo, 0) + 1
            self._vistos[chave] = f"[{tipo}_{self._contagem[tipo]}]"
            self.originais[self._vistos[chave]] = valor
        return self._vistos[chave]


def _inicio_de_frase(texto: str, posicao: int) -> bool:
    antes = texto[:posicao].rstrip()
    if antes.endswith(".") and _palavra_anterior(texto, posicao) in _TITULOS:
        return False  # "Dra. Fernanda": o ponto é da abreviação, não fim de frase
    return not antes or antes[-1] in ".!?:\n\"“(" or antes.endswith("...")


def _palavra_anterior(texto: str, posicao: int) -> str:
    m = re.search(r"([\wÀ-ÿ]+)\.?\s*$", texto[:posicao])
    return _normalizar(m[1]) if m else ""


_MARCADOR = re.compile(r"\[[A-Z_]+_\d+\]")


class Minimizador:
    """Minimização de um turno inteiro (§4, §6): os mesmos marcadores em todas as chamadas ao
    provedor do turno, e a tabela marcador → original só em memória, pelo tempo do turno.

    `resolver` devolve o texto original para salvar conteúdo autorizado; quem envia esse
    texto de novo a um provedor passa por `tratar` outra vez.
    """

    def __init__(self):
        self._marcar = _Marcadores()

    def tratar(self, texto: str) -> str:
        return _remover(texto, self._marcar)

    def marcadores_validos(self, texto: str) -> bool:
        """Todo marcador do texto foi emitido neste turno (campos derivados não inventam)."""
        return all(m in self._marcar.originais for m in _MARCADOR.findall(texto))

    def resolver(self, texto: str) -> str:
        return _MARCADOR.sub(lambda m: self._marcar.originais.get(m[0], m[0]), texto)


def remover_identificadores(texto: str) -> str:
    """Cópia do texto com identificadores trocados por marcadores. Nunca grava o mapeamento."""
    return _remover(texto, _Marcadores())


def _remover(texto: str, marcar: _Marcadores) -> str:
    if not isinstance(texto, str):
        raise TypeError("texto precisa ser str")

    texto = _ENDERECO.sub(lambda m: marcar("LOCAL", m[0]), texto)
    for tipo, padrao in _FORMATOS:
        texto = padrao.sub(lambda m, t=tipo: marcar(t, m[0]), texto)

    # Capitalizadas no meio da frase entram como nomes conhecidos: valem também no início.
    conhecidos = {
        _normalizar(m[0].split()[0]) for m in _SEQUENCIA.finditer(texto)
        if not _inicio_de_frase(texto, m.start())
    }

    def classificar(valor: str, inicio: int) -> str:
        palavras = valor.split()
        primeira = _normalizar(palavras[0])
        resto = valor[len(palavras[0]):].lstrip()
        if primeira in _TITULOS:
            # Título fica visível; o nome depois dele é pessoa.
            return palavras[0] + (" " + marcar("PESSOA", resto) if resto else "")
        if _inicio_de_frase(texto, inicio) and primeira not in _PRENOMES and primeira not in conhecidos:
            # "Hoje", "Ontem", "Fiquei": palavra comum no início; o que vem depois é avaliado sozinho.
            if not resto or re.fullmatch(rf"{_CONECTOR}\b.*", resto):
                return valor
            return palavras[0] + " " + classificar(resto, len(texto))  # posição fora do início
        if primeira in _NAO_IDENTIFICA and len(palavras) == 1:
            return valor
        if primeira in _CUES_LUGAR:
            return marcar("LOCAL", valor)
        anterior = _palavra_anterior(texto, inicio) if inicio < len(texto) else ""
        lugar = anterior in _PREP_LUGAR or anterior in _CUES_LUGAR
        return marcar("LOCAL" if lugar else "PESSOA", valor)

    def contextual(m: re.Match) -> str:
        return classificar(m[0], m.start())

    return _SEQUENCIA.sub(contextual, texto)
