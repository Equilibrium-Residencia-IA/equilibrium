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
    # E-mail falado: "bia ponto teste arroba exemplo ponto com".
    ("EMAIL", re.compile(r"(?i)\b[\wÀ-ÿ]+(?:\s+(?:ponto|traço|underline|sublinhado)\s+[\wÀ-ÿ]+)*\s+arroba\s+"
                        r"[\wÀ-ÿ]+(?:\s+ponto\s+[\wÀ-ÿ]+)+\b")),
    # Número falado por extenso (8 ou mais dígitos seguidos): telefone ou documento ditado.
    ("TELEFONE", re.compile(r"(?i)\b(?:zero|um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|meia|sete|oito|nove)"
                           r"(?:[\s,-]+(?:zero|um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|meia|sete|oito|nove)){7,}\b")),
    ("URL", re.compile(r"\b(?:https?://|www\.)\S+", re.I)),
    ("HANDLE", re.compile(r"(?<![\w@.])@[A-Za-z0-9_][A-Za-z0-9_.]{1,29}\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")),
    ("CPF", re.compile(r"\b\d{3}[. ]\d{3}[. ]\d{3}[- ]?\d{2}\b|\b\d{11}\b")),  # 11 dígitos sem DV válido viram TELEFONE
    ("PLACA", re.compile(r"\b[A-Z]{3}-?\d[A-Z0-9]\d{2}\b")),
    ("CARTAO_SUS", re.compile(r"\b[1-9]\d{2}\s?\d{4}\s?\d{4}\s?\d{4}\b")),
    ("CARTAO", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
    ("RG", re.compile(r"\b\d{1,2}\.\d{3}\.\d{3}-?[\dXx]\b")),
    ("TELEFONE", re.compile(r"(?:\+?55\s?)?(?:\(?\b\d{2}\)?\s?)?\b9?\d{4}[-\s]?\d{4}\b")),
    ("CEP", re.compile(r"\b\d{5}-\d{3}\b")),
]

_NASCIMENTO = re.compile(
    r"(?i)\b(nasci(?:\s+(?:em|no\s+dia))?|nascid[oa]\s+em|(?:data\s+de\s+)?nascimento(?:\s*(?:é|:|em))?)\s+"
    r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\b")

_TIPOS_ENDERECO = r"(?:Rua|R\.|Avenida|Av\.|Travessa|Alameda|Praça|Rodovia|Estrada|Largo|Viela)"
_ENDERECO = re.compile(
    rf"\b{_TIPOS_ENDERECO}\s+(?:(?:d[aeo]s?|[A-ZÀ-Ý][\wÀ-ÿ'.-]*)\s*)+(?:,?\s*(?:n[ºo°.]?\s*)?\d+)?",
)

# --------------------------------------------------------------------------- nomes e lugares
_CAP = r"[A-ZÀ-Ý][a-zà-ÿ'-]+(?![A-Za-zÀ-ÿ])"  # "WhatsApp" não vira "Whats"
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

# Cidades e capitais comuns: LOCAL mesmo sem preposição ("..., 120, Recife"). Lista curta e sintética de apoio.
_CIDADES = {c.strip() for c in """
recife|olinda|campinas|salvador|fortaleza|natal|maceió|maceio|aracaju|teresina|são luís|belém|belem|manaus|macapá|
macapa|boa vista|porto velho|rio branco|palmas|goiânia|goiania|cuiabá|cuiaba|campo grande|curitiba|florianópolis|
florianopolis|porto alegre|belo horizonte|vitória|vitoria|brasília|brasilia|santos|niterói|niteroi|gramado|caruaru|
petrolina|joão pessoa|campina grande|ribeirão preto|sorocaba|londrina|maringá|maringa|jaboatão|jaboatao|paulista
""".replace("\n", "").split("|") if c.strip()}

# Prenomes que também são palavras comuns (cores, flores): só viram pessoa fora de contexto de objeto/cor.
_AMBIGUOS = {"rosa", "violeta", "jasmim", "margarida", "aurora", "estrela", "vera", "bento"}
_CONTEXTO_COMUM = {"blusa", "camisa", "cor", "vestido", "flor", "calça", "calca", "tinta", "uma", "de", "saia", "tom", "bolsa"}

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


def _regex_minusculo() -> re.Pattern:
    nomes = "|".join(sorted((n for n in _PRENOMES if n not in _AMBIGUOS), key=len, reverse=True))
    return re.compile(rf"(?P<pre>\b(?:a|o|com|c/|pro|pra|pela|pelo|do|da|de|e)\s+)(?P<nome>{nomes})\b", re.IGNORECASE)


def _normalizar(texto: str) -> str:
    return unicodedata.normalize("NFC", texto).casefold()


def _cpf_valido(valor: str) -> bool:
    d = [int(c) for c in valor if c.isdigit()]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for n in (9, 10):
        soma = sum(d[i] * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != d[n]:
            return False
    return True


class _Marcadores:
    """Marcadores estáveis por valor dentro de uma única chamada.

    `permitidos` limita os tipos mascarados (matriz por destino); `manter` preserva valores declarados pela
    própria pessoa para uso do assistente (apelido de preferência).
    """

    def __init__(self, permitidos: frozenset[str] | None = None, manter: tuple[str, ...] = ()):
        self._vistos: dict[tuple[str, str], str] = {}
        self._contagem: dict[str, int] = {}
        self.originais: dict[str, str] = {}  # marcador -> primeiro valor visto (só em memória)
        self._permitidos = permitidos
        self._manter = {_normalizar(v) for v in manter}

    def __repr__(self) -> str:  # nunca expõe a tabela de substituição
        return f"<_Marcadores n={len(self.originais)}>"

    def __call__(self, tipo: str, valor: str, rotulo: str | None = None) -> str:
        if (self._permitidos is not None and tipo not in self._permitidos) or _normalizar(valor) in self._manter:
            return valor
        rotulo = rotulo or tipo
        chave = (rotulo, _normalizar(valor))
        if chave not in self._vistos:
            self._contagem[rotulo] = self._contagem.get(rotulo, 0) + 1
            self._vistos[chave] = f"[{rotulo}_{self._contagem[rotulo]}]"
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
_MINUSCULO = _regex_minusculo()


class Minimizador:
    """Minimização de um turno inteiro (§4, §6): os mesmos marcadores em todas as chamadas ao
    provedor do turno, e a tabela marcador → original só em memória, pelo tempo do turno.

    `resolver` devolve o texto original para salvar conteúdo autorizado; quem envia esse
    texto de novo a um provedor passa por `tratar` outra vez.
    """

    def __init__(self, tipos: frozenset[str] | None = None, manter: tuple[str, ...] = ()):
        self._marcar = _Marcadores(tipos, manter)

    def __repr__(self) -> str:
        return "<Minimizador>"

    def tratar(self, texto: str) -> str:
        return _remover(texto, self._marcar)

    def marcadores_validos(self, texto: str) -> bool:
        """Todo marcador do texto foi emitido neste turno (campos derivados não inventam)."""
        return all(m in self._marcar.originais for m in _MARCADOR.findall(texto))

    def resolver(self, texto: str) -> str:
        return _MARCADOR.sub(lambda m: self._marcar.originais.get(m[0], m[0]), texto)


def remover_identificadores(texto: str, tipos: frozenset[str] | None = None, manter: tuple[str, ...] = ()) -> str:
    """Cópia do texto com identificadores trocados por marcadores. Nunca grava o mapeamento.

    `tipos` restringe o que é mascarado (matriz por destino); sem ele, tudo. `manter` preserva valores declarados.
    """
    return _remover(texto, _Marcadores(tipos, manter))


def _remover(texto: str, marcar: _Marcadores) -> str:
    if not isinstance(texto, str):
        raise TypeError("texto precisa ser str")

    texto = _ENDERECO.sub(lambda m: marcar("ENDERECO", m[0], "LOCAL"), texto)
    texto = _NASCIMENTO.sub(lambda m: m[0][: m.start(2) - m.start()] + marcar("NASCIMENTO", m[2]), texto)
    for tipo, padrao in _FORMATOS:
        if tipo == "CPF":
            texto = padrao.sub(lambda m: marcar("CPF" if "." in m[0] or _cpf_valido(m[0]) else "TELEFONE", m[0]), texto)
        else:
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
        if primeira in _AMBIGUOS and _palavra_anterior(texto, inicio) in _CONTEXTO_COMUM:
            return valor  # "blusa Rosa": cor, não pessoa
        if _normalizar(valor) in _CIDADES:
            return marcar("LOCAL", valor)
        if primeira in _CUES_LUGAR:
            return marcar("LOCAL", valor)
        anterior = _palavra_anterior(texto, inicio) if inicio < len(texto) else ""
        lugar = anterior in _PREP_LUGAR or anterior in _CUES_LUGAR
        return marcar("LOCAL" if lugar else "PESSOA", valor)

    def contextual(m: re.Match) -> str:
        return classificar(m[0], m.start())

    texto = _SEQUENCIA.sub(contextual, texto)

    def minusculo(m: re.Match) -> str:  # escrita informal: "a clara me ligou", "falei c/ o rafael"
        return m["pre"] + marcar("PESSOA", m["nome"])

    return _MINUSCULO.sub(minusculo, texto)
