"""Schema do Diário de Emoções: o que é uma entrada e quais valores são permitidos.

Decisões:
- uma entrada representa um MOMENTO: um acontecimento e as emoções ligadas a ele;
- quem escolhe a emoção é o classificador JEV, nunca o LLM;
- as listas são fechadas para o A2 poder contar e agregar sem ambiguidade;
- o JEV usa os grupos de Plutchik como rótulos. O diário também lê os rótulos
  GoEmotions das entradas antigas.
"""

from typing import Literal, TypedDict, get_args

# Contexto do acontecimento. Emoção NÃO entra aqui: isso é papel do classificador.
Categoria = Literal[
    "trabalho_estudos",
    "relacoes",
    "corpo_saude",  # sono, energia, alimentação, exercício
    "rotina_lazer",
    "outro",
]

# Rótulos GoEmotions usados nas entradas antigas, incluindo "neutral".
RotuloGoEmotions = Literal[
    "admiration", "amusement", "anger", "annoyance", "approval", "caring",
    "confusion", "curiosity", "desire", "disappointment", "disapproval",
    "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief",
    "joy", "love", "nervousness", "optimism", "pride", "realization",
    "relief", "remorse", "sadness", "surprise", "neutral",
]  # fmt: skip

# Grupos reduzidos (Plutchik, 8 emoções básicas) usados na agregação do A2.
GrupoEmocao = Literal[
    "joy", "trust", "fear", "surprise", "sadness", "disgust", "anger", "anticipation", "neutral"
]

# PROPOSTA, a equipe precisa revisar. Casos discutíveis estão marcados.
GRUPO_POR_ROTULO: dict[str, GrupoEmocao] = {
    "admiration": "trust",
    "amusement": "joy",
    "anger": "anger",
    "annoyance": "anger",
    "approval": "trust",
    "caring": "trust",
    "confusion": "surprise",
    "curiosity": "anticipation",
    "desire": "anticipation",
    "disappointment": "sadness",
    "disapproval": "disgust",
    "disgust": "disgust",
    "embarrassment": "fear",  # discutível: vergonha mistura medo e aversão
    "excitement": "anticipation",
    "fear": "fear",
    "gratitude": "joy",  # discutível: alegria + confiança
    "grief": "sadness",
    "joy": "joy",
    "love": "joy",  # discutível: alegria + confiança
    "nervousness": "fear",
    "optimism": "anticipation",
    "pride": "joy",
    "realization": "surprise",
    "relief": "joy",
    "remorse": "sadness",
    "sadness": "sadness",
    "surprise": "surprise",
    "neutral": "neutral",
}

CATEGORIAS: tuple[str, ...] = get_args(Categoria)
ROTULOS: tuple[str, ...] = get_args(RotuloGoEmotions)
GRUPOS: tuple[str, ...] = get_args(GrupoEmocao)

# Garante que o mapeamento cobre todos os rótulos e nenhum a mais.
assert set(GRUPO_POR_ROTULO) == set(ROTULOS), "mapeamento fora de sincronia com os rótulos"


class EmocaoDetectada(TypedDict):
    rotulo: RotuloGoEmotions | GrupoEmocao
    grupo: GrupoEmocao
    score: float  # confiança do classificador, 0..1 (não é intensidade)
    origem: Literal["classificada", "declarada"]


class Entrada(TypedDict):
    id: str
    registrado_em: str  # ISO, preenchido pelo sistema
    ocorrido_em: str  # ISO, resolvido pelo LLM ("ontem", "semana passada")
    resumo: str  # escrito pelo LLM, é o que vira embedding
    trecho_original: str  # fala do usuário enviada ao JEV para classificação
    categoria: Categoria
    envolve_conflito: bool
    emocoes: list[EmocaoDetectada]
