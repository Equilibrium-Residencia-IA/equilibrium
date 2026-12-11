"""Tipos do domínio compartilhados entre Pessoa A (conversa) e Pessoa B (dados e API).

Contrato T0: depois de fechado em PR conjunto, nenhuma mudança aqui sem avisar o outro lado.
Os tipos não dependem de LangChain, PostgreSQL nem ChromaDB. Datas de domínio são sempre
de calendário (`datetime.date`), conforme a seção "Datas do domínio" da especificação.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any

from equilibrium.schema import Categoria


# --------------------------------------------------------------------------- estados
class EstadoTurno(StrEnum):
    """Estados públicos do turno devolvidos pela API (seção 3)."""

    RESPONDIDO = "respondido"
    INTERROMPIDO_POR_RISCO = "interrompido_por_risco"
    TRIAGEM_INDISPONIVEL = "triagem_indisponivel"
    TURNO_EM_RECONCILIACAO = "turno_em_reconciliacao"  # HTTP 409
    TURNO_FALHOU = "turno_falhou"  # HTTP 503


class EstadoEfeito(StrEnum):
    """Ciclo de vida de uma gravação proposta pelo agente."""

    PENDENTE = "pendente"  # admitida e registrada antes da escrita
    INCERTO = "incerto"  # a escrita pode ter acontecido: reconciliar pelo mesmo ID
    CONFIRMADO = "confirmado"  # visível no domínio e anunciável ao cliente


class DecisaoTriagem(StrEnum):
    LIBERA = "libera"
    ALERTA = "alerta"
    INDISPONIVEL = "indisponivel"


class EstadoClassificacao(StrEnum):
    """Resultado da classificação emocional de um Momento (REQ-06)."""

    CLASSIFICADA = "classificada"  # ao menos um rótulo passou do limiar
    SEM_ROTULO = "sem_rotulo"  # execução válida, nenhum rótulo passou
    INDISPONIVEL = "indisponivel"  # falha, resposta inválida ou envio suspenso


class StatusLeitura(StrEnum):
    OK = "ok"
    SEM_RESULTADOS = "sem_resultados"
    INDISPONIVEL = "indisponivel"


class StatusProposta(StrEnum):
    PROPOSTA_PENDENTE = "proposta_pendente"
    SEM_ALTERACAO = "sem_alteracao"
    REQUER_ESCLARECIMENTO = "requer_esclarecimento"
    ARGUMENTOS_INVALIDOS = "argumentos_invalidos"
    INDISPONIVEL = "indisponivel"


class TipoEfeito(StrEnum):
    MOMENTO_CRIADO = "momento_criado"
    MEMORIA_CRIADA = "memoria_criada"
    MEMORIA_ATUALIZADA = "memoria_atualizada"


class OrigemMemoria(StrEnum):
    ONBOARDING = "onboarding"
    CHAT = "chat"
    EDICAO_DIRETA = "edicao_direta"


class EstadoMemoria(StrEnum):
    ATIVO = "ativo"
    ARQUIVADO = "arquivado"


class Papel(StrEnum):
    PESSOA = "pessoa"
    ASSISTENTE = "assistente"


class EstadoJob(StrEnum):
    PENDENTE = "pendente"
    PROCESSANDO = "processando"
    CONCLUIDO = "concluido"
    FALHOU = "falhou"


class EstadoApoioProximo(StrEnum):
    ENCONTRADO = "encontrado"
    SEM_RESULTADOS = "sem_resultados"
    PARCIAL = "parcial"
    INDISPONIVEL = "indisponivel"


# --------------------------------------------------------------------------- erros
class ErroDominio(Exception):
    """Base dos erros que as portas podem levantar."""


class Indisponivel(ErroDominio):
    """Provedor ou banco fora do ar. A operação não aconteceu ou não pôde ser verificada."""


class EscritaIncerta(ErroDominio):
    """A escrita foi enviada mas a confirmação não voltou. Reconciliar pelo mesmo ID."""


class ConflitoRevisao(ErroDominio):
    """A revisão esperada não corresponde à atual (HTTP 409)."""


class TurnoEmProcessamento(ErroDominio):
    """Mesma chave, turno ainda em execução: HTTP 409 `turno_em_processamento`."""


class ChaveEmConflito(ErroDominio):
    """Mesma chave com outro corpo: HTTP 409 `chave_idempotencia_em_conflito`."""


class NaoEncontrado(ErroDominio):
    """Recurso ausente ou de outra conta. Nunca revelar a diferença (HTTP 404)."""


# --------------------------------------------------------------------------- contexto
@dataclass(frozen=True)
class ContextoTurno:
    """Identidade e correlação resolvidas pela API. Nunca vêm do modelo."""

    user_id: str
    diario_id: str
    conversa_id: str
    turno_id: str
    request_id: str
    data_local: date | None  # fixada no aceite do turno; None quando a conta não tem fuso válido


@dataclass(frozen=True)
class PedidoTurno:
    contexto: ContextoTurno
    mensagem: str
    chave_idempotencia: str


@dataclass(frozen=True)
class Mensagem:
    papel: Papel
    texto: str
    ordem: int


# --------------------------------------------------------------------------- Momentos
@dataclass(frozen=True)
class Emocao:
    rotulo: str
    grupo: str
    score: float  # confiança do classificador, não intensidade sentida
    origem: str = "classificada"


@dataclass(frozen=True)
class ResultadoClassificacao:
    estado: EstadoClassificacao
    emocoes: tuple[Emocao, ...] = ()


@dataclass(frozen=True)
class Momento:
    id: str
    diario_id: str
    revisao: int
    trecho_original: str
    resumo: str
    categoria: Categoria
    envolve_conflito: bool
    data_do_registro: date
    data_do_acontecimento: date | None
    classificacao: ResultadoClassificacao


@dataclass(frozen=True)
class MomentoResumo:
    """Projeção devolvida a `buscar_momentos`: sem trecho original nem embedding."""

    id: str
    resumo: str
    data_do_acontecimento: date | None
    categoria: Categoria
    rotulos: tuple[str, ...]


# --------------------------------------------------------------------------- Perfil
@dataclass(frozen=True)
class MemoriaPerfil:
    id: str
    usuario_id: str
    tipo: str
    texto: str
    origem: OrigemMemoria
    estado: EstadoMemoria
    prioritario: bool
    declarado_em: date | None
    atualizado_em: date
    revisao: int
    chave_semantica: str | None = None


# --------------------------------------------------------------------------- referências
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


# --------------------------------------------------------------------------- propostas e efeitos
@dataclass(frozen=True)
class PropostaMomento:
    """Gravação proposta por `registrar_momento`. Ainda não escrita."""

    acao_id: str  # ID estável do efeito, emitido antes da escrita
    momento_id: str  # ID estável do Momento, reutilizado em retries e reconciliação
    trecho_original: str  # já validado contra a fala humana do turno
    resumo: str
    categoria: Categoria
    envolve_conflito: bool
    referencia_temporal: str | None
    data_do_acontecimento: date | None


@dataclass(frozen=True)
class PropostaMemoria:
    """Alteração do Perfil proposta por `propor_memoria_perfil`."""

    acao_id: str
    texto: str
    trecho_original: str
    memoria_id: str | None  # None = criação nova
    revisao_esperada: int | None  # None para criação; obrigatória para atualização
    declarado_em: date | None


@dataclass
class Efeito:
    """Uma gravação do turno. Só os confirmados aparecem para o cliente."""

    acao_id: str
    tipo: TipoEfeito
    recurso_id: str
    estado: EstadoEfeito
    resumo: str | None = None  # Momento: resumo; Perfil: texto da memória
    data_do_acontecimento: date | None = None
    data_do_registro: date | None = None
    classificacao: EstadoClassificacao | None = None
    revisao: int | None = None
    desfazivel: bool = True

    def publico(self) -> dict[str, Any]:
        """Formato do campo `efeitos` da API (datas em YYYY-MM-DD)."""
        dados: dict[str, Any] = {
            "acao_id": self.acao_id,
            "tipo": self.tipo.value,
            "recurso_id": self.recurso_id,
            "resumo": self.resumo,
            "desfazivel": self.desfazivel,
        }
        if self.tipo is TipoEfeito.MOMENTO_CRIADO:
            dados["data_do_acontecimento"] = _iso(self.data_do_acontecimento)
            dados["data_do_registro"] = _iso(self.data_do_registro)
            dados["classificacao"] = self.classificacao.value if self.classificacao else None
        else:
            dados["revisao"] = self.revisao
        return dados


@dataclass
class ResultadoTurno:
    """Recibo do turno. `efeitos` contém apenas gravações confirmadas."""

    turno_id: str
    estado: EstadoTurno
    resposta: str | None
    efeitos: list[Efeito] = field(default_factory=list)
    apoio_proximo_disponivel: bool = False
    codigo: str | None = None  # código de erro sanitizado nos estados técnicos

    def publico(self) -> dict[str, Any]:
        dados: dict[str, Any] = {
            "turno_id": self.turno_id,
            "estado": self.estado.value,
            "resposta": self.resposta,
            "efeitos": [e.publico() for e in self.efeitos if e.estado is EstadoEfeito.CONFIRMADO],
        }
        if self.estado is EstadoTurno.INTERROMPIDO_POR_RISCO:
            dados["apoio_proximo_disponivel"] = self.apoio_proximo_disponivel
        if self.codigo:
            dados["codigo"] = self.codigo
        return dados


# --------------------------------------------------------------------------- reserva de turno
class SituacaoReserva(StrEnum):
    NOVO = "novo"  # turno reservado, pode processar
    EM_ANDAMENTO = "em_andamento"  # 409 turno_em_processamento
    CONCLUIDO = "concluido"  # devolver o recibo persistido
    CONFLITO = "conflito"  # mesma chave, outro corpo: 409 chave_idempotencia_em_conflito
    CONVERSA_INATIVA = "conversa_inativa"  # Chat substituído: 404


@dataclass(frozen=True)
class ReservaTurno:
    situacao: SituacaoReserva
    turno_id: str | None = None
    recibo: ResultadoTurno | None = None


# --------------------------------------------------------------------------- relatórios (Pessoa B)
@dataclass(frozen=True)
class JobRelatorio:
    id: str
    relatorio_id: str
    diario_id: str
    inicio: date
    fim: date
    com_sintese: bool
    estado: EstadoJob
    tentativas: int = 0


@dataclass(frozen=True)
class Relatorio:
    id: str
    job_id: str
    revisao_diario: int
    contagens: dict[str, Any]
    cobertura: dict[str, Any]
    estado_sintese: str
    observacoes: str | None
    gerado_em: date


# --------------------------------------------------------------------------- apoio próximo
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
    estado: EstadoApoioProximo
    unidades: tuple[UnidadeApoio, ...] = ()
    categorias_indisponiveis: tuple[str, ...] = ()


def _iso(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None
