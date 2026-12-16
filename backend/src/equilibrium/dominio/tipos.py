"""Tipos de domínio do backend multiusuário do Equilibrium.

Nomes, campos e estados seguem docs/arquitetura-backend.md. Os vocabulários
fechados (categoria, emoções) permanecem em equilibrium.schema.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Generic, Literal, TypeVar

from equilibrium.schema import Categoria, EmocaoDetectada

# --- Classificação emocional ---------------------------------------------
# §4 "Classificação emocional dentro do registro de um Momento".

EstadoClassificacao = Literal["classificada", "sem_rotulo", "indisponivel"]


# --- Turno ---------------------------------------------------------------
# §3 "Exemplo de turno e transparência dos efeitos".

# Estados funcionais (HTTP 200, campo "estado").
EstadoTurno = Literal["respondido", "interrompido_por_risco", "triagem_indisponivel"]

# Códigos técnicos (HTTP 409/503, campo "codigo"). Não são "estado".
CodigoTurno = Literal[
    "turno_em_processamento",
    "turno_em_reconciliacao",
    "turno_falhou",
    "chave_idempotencia_em_conflito",
]

# Decisão da triagem (§4 "Triagem do turno e guardrails de entrada").
DecisaoTriagem = Literal["liberado", "alerta", "indisponivel"]


# --- Contexto interno ----------------------------------------------------
# §2 "Identidade, persistência e consistência".

@dataclass(frozen=True)
class Contexto:
    """Contexto interno injetado no ToolRuntime e nas chamadas autorizadas."""

    usuario_id: str
    diario_id: str
    request_id: str
    conversa_id: str | None = None
    turno_id: str | None = None
    data_local: date | None = None  # fixada no aceite do turno (§1 "Datas do domínio")


# --- Efeitos -------------------------------------------------------------
# §3: a lista de efeitos carrega criações e atualizações de Momentos e do Perfil.

TipoEfeito = Literal[
    "momento_criado",
    "momento_atualizado",
    "memoria_perfil_criada",
    "memoria_perfil_atualizada",
]


@dataclass(frozen=True)
class Efeito:
    """Gravação confirmada num turno (§3)."""

    acao_id: str
    tipo: TipoEfeito
    recurso_id: str
    resumo: str
    data_do_acontecimento: date | None = None
    data_do_registro: date | None = None
    classificacao: EstadoClassificacao | None = None
    desfazivel: bool = False


@dataclass(frozen=True)
class ResultadoTurno:
    """Decisão devolvida pelo serviço de turno à rota (§3, §4).

    `codigo` preenchido indica resposta técnica (409/503); `efeitos` lista só gravações
    confirmadas, inclusive nesses casos.
    """

    estado: EstadoTurno | None = "respondido"
    resposta: str = ""
    efeitos: tuple[Efeito, ...] = ()
    codigo: CodigoTurno | None = None
    apoio_proximo_disponivel: bool = False


# --- Ações de domínio ----------------------------------------------------
# §2 "acoes_dominio": ID estável antes da escrita, confirmação em etapas e desfazer.

# `descartada`: a operação foi recusada antes de escrever (conflito de revisão, 404...).
EstadoAcao = Literal["pendente", "incerto", "confirmado", "desfeita", "descartada"]
DominioAcao = Literal["momentos", "perfil"]
# criar/atualizar vêm do turno (desfazíveis); editar/excluir vêm das rotas de Momentos.
OperacaoAcao = Literal["criar", "atualizar", "editar", "excluir"]


@dataclass(frozen=True)
class Acao:
    id: str
    usuario_id: str
    diario_id: str
    turno_id: str | None
    dominio: DominioAcao
    operacao: OperacaoAcao
    alvo_id: str
    estado: EstadoAcao = "pendente"
    revisao_esperada: int | None = None
    revisao_efetivada: int | None = None
    payload: dict = field(default_factory=dict)  # efeito anunciado e dados para desfazer
    vence_em: str | None = None  # fim da janela de desfazer (ISO 8601, UTC)


@dataclass(frozen=True)
class EstadoDiario:
    """Retrato para a leitura consistente do worker (§5).

    `revisao` sobe a cada mutação confirmada de Momentos; `pendentes` são os Momentos
    com ação pendente ou incerta, que ficam fora da projeção até a reconciliação.
    """

    revisao: int
    pendentes: frozenset[str] = frozenset()


# --- Referências (RAG) ---------------------------------------------------
# §2 "ChromaDB" (`referencias_<versao>`) e §4 `consultar_referencias`.

StatusLeitura = Literal["ok", "sem_resultados", "indisponivel"]


@dataclass(frozen=True)
class TrechoReferencia:
    id: str
    texto: str
    fonte_id: str
    titulo: str
    secao: str
    limitacao: str
    versao_corpus: str
    score: float


# --- Momento -------------------------------------------------------------
# §2 "ChromaDB": coleção privada por diário; o resumo é o documento indexado.

@dataclass(frozen=True)
class Momento:
    id: str
    diario_id: str
    revisao: int
    resumo: str
    trecho_original: str
    categoria: Categoria
    envolve_conflito: bool
    data_do_acontecimento: date | None
    data_do_registro: date
    dia_ordinal: int  # inteiro derivado da data civil (date.toordinal())
    estado_classificacao: EstadoClassificacao
    emocoes: list[EmocaoDetectada] = field(default_factory=list)


# --- Perfil --------------------------------------------------------------
# §1 "Perfil relevante e anamnese inicial".

OrigemMemoria = Literal["onboarding", "chat", "edicao_direta"]
EstadoMemoria = Literal["ativo", "arquivado"]


@dataclass(frozen=True)
class MemoriaPerfil:
    """Item de memória pessoal editável, fonte única do contexto entre chats."""

    id: str
    usuario_id: str
    tipo: str  # aberto: novas perguntas/tipos não criam coluna
    texto: str
    origem: OrigemMemoria
    estado: EstadoMemoria = "ativo"
    prioritario: bool = False
    declarado_em: date | None = None
    atualizado_em: date | None = None
    revisao: int = 1
    chave_semantica: str | None = None
    versao_formulario: str | None = None


# --- Anamnese (onboarding) ----------------------------------------------
# §1 "Contrato proposto do onboarding". O questionário ainda está em aberto: o formulário
# é dado (versão publicada + campos), não código.

TipoCampo = Literal["texto", "opcao", "multipla", "booleano", "lista"]


@dataclass(frozen=True)
class CampoAnamnese:
    campo_id: str
    chave_semantica: str  # estável entre versões: identifica a memória no Perfil
    tipo: TipoCampo
    tipo_memoria: str  # vira `MemoriaPerfil.tipo`
    modelo_texto: str  # ex.: "Prefere ser chamada de {valor}."
    regras: dict = field(default_factory=dict)  # obrigatorio, max_caracteres, opcoes, rotulos, texto_livre...
    ordem: int = 0
    pergunta: str = ""  # texto exibido pelo cliente
    uso: str = ""  # para que o assistente usa a resposta (documentação do campo)
    sensivel: bool = False  # sujeito a flag de configuração (ex.: sono)


@dataclass(frozen=True)
class FormularioAnamnese:
    versao: str
    campos: tuple[CampoAnamnese, ...]
    estado: str = "publicado"


@dataclass(frozen=True)
class RespostaOnboarding:
    campo_id: str
    valor: object
    revisao_esperada: int | None  # None só para criação realmente nova
    texto_livre: str | None = None  # "Escrever com minhas palavras" (campos de escolha)


@dataclass(frozen=True)
class ItemOnboarding:
    """Estado registrado de um campo: a memória correspondente no Perfil."""

    campo_id: str
    memoria_id: str
    valor: object
    texto: str
    revisao: int
    estado: EstadoMemoria
    texto_livre: str | None = None


# --- Chat e turno --------------------------------------------------------
# §2 "PostgreSQL": tabelas de conversa, turno e mensagem.

PapelMensagem = Literal["usuario", "assistente"]


@dataclass(frozen=True)
class ResultadoConclusao:
    """Conversa concluída: quantas mensagens foram apagadas (nenhum conteúdo)."""

    mensagens_apagadas: int


@dataclass(frozen=True)
class Conversa:
    id: str
    usuario_id: str
    estado: str  # "ativa" | "encerrada" (substituída) | "concluida"
    inicio: str | None = None
    encerramento: str | None = None


@dataclass(frozen=True)
class Mensagem:
    id: str
    conversa_id: str
    ordem: int
    papel: PapelMensagem
    texto: str
    turno_id: str | None = None


@dataclass(frozen=True)
class Turno:
    """Registro de idempotência e recibo de um turno (§2, §3)."""

    id: str
    conversa_id: str
    chave_idempotencia: str
    hash_requisicao: str
    data_local: date
    estado: EstadoTurno | None = None  # None enquanto em processamento
    codigo: CodigoTurno | None = None
    recibo: dict = field(default_factory=dict)
    criado_em: str | None = None  # ISO 8601 UTC do aceite; usado na janela do apoio próximo
    fuso_resolvido: bool = True  # False: sem fuso IANA válido; `data_local` é a data UTC e relativas não resolvem


# --- Paginação -----------------------------------------------------------

T = TypeVar("T")


@dataclass(frozen=True)
class Pagina(Generic[T]):
    itens: list[T]
    proximo_cursor: str | None = None


# --- Apoio próximo -------------------------------------------------------
# §4 "Busca de apoio próximo com Google Places".

EstadoApoio = Literal["encontrado", "sem_resultados", "parcial", "indisponivel"]


@dataclass(frozen=True)
class UnidadeApoio:
    id: str
    categoria: str  # UPA | UBS | CAPS
    nome: str
    endereco: str
    distancia_metros: int
    link_mapa: str | None = None


@dataclass(frozen=True)
class ResultadoApoioProximo:
    estado: EstadoApoio
    categorias_indisponiveis: list[str] = field(default_factory=list)
    unidades: list[UnidadeApoio] = field(default_factory=list)


# --- Relatório -----------------------------------------------------------
# §5 "Broker e relatórios".

EstadoRelatorio = Literal["pendente", "processando", "concluido", "falhou"]


@dataclass(frozen=True)
class Relatorio:
    id: str  # ID público gerado na solicitação
    job_id: str  # ID interno que circula no broker
    diario_id: str
    periodo_inicio: date
    periodo_fim: date
    estado: EstadoRelatorio
    revisao_diario: int | None = None
    contagens: dict = field(default_factory=dict)
    cobertura: dict = field(default_factory=dict)
    estado_sintese: str | None = None
    observacoes: str | None = None
    gerado_em: str | None = None
    codigo_erro: str | None = None  # só quando `falhou`; código sanitizado, nunca mensagem
