"""Portas (interfaces) do domínio. Contrato T0 entre Pessoa A e Pessoa B.

- A Pessoa A **consome** estas portas no serviço de turno e nas ferramentas do assistente.
- A Pessoa B **implementa** as portas reais (PostgreSQL, ChromaDB, broker, Places, identidade).
- `fakes.py` traz uma implementação em memória de cada porta para os testes dos dois lados.

Regras comuns a todas as implementações:
1. Toda operação recebe a identidade já resolvida (`usuario_id`/`diario_id`) e a aplica
   antes de qualquer leitura ou ranking. Recurso de outra conta = `NaoEncontrado`.
2. Provedor ou banco fora do ar = `Indisponivel`. Escrita enviada sem confirmação = `EscritaIncerta`.
3. Escritas são idempotentes pelo ID estável recebido: repetir com o mesmo ID não duplica.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol, runtime_checkable

from equilibrium.dominio.tipos import (
    ContextoTurno,
    DecisaoTriagem,
    EstadoEfeito,
    JobRelatorio,
    MemoriaPerfil,
    Mensagem,
    Momento,
    MomentoResumo,
    PedidoTurno,
    PropostaMemoria,
    Relatorio,
    ReservaTurno,
    ResultadoApoioProximo,
    ResultadoClassificacao,
    ResultadoTurno,
    StatusLeitura,
    StatusProposta,
    TrechoReferencia,
)


# --------------------------------------------------------------------------- serviço (Pessoa A)
@runtime_checkable
class TurnoService(Protocol):
    """Entrada de aplicação do turno. Implementado pela Pessoa A; chamado pela rota da API."""

    def processar(self, pedido: PedidoTurno) -> ResultadoTurno: ...


# --------------------------------------------------------------------------- dados (Pessoa B)
@runtime_checkable
class ChatRepo(Protocol):
    """Conversa ativa, turnos (idempotência) e mensagens visíveis. PostgreSQL."""

    def reservar_turno(self, contexto: ContextoTurno, chave: str, hash_pedido: str) -> ReservaTurno:
        """Reserva o turno pela chave de idempotência, no escopo da conversa.

        Também verifica se a conversa segue ativa e serializa turnos da mesma conversa.
        """
        ...

    def conversa_ativa(self, contexto: ContextoTurno) -> bool: ...

    def mensagens_recentes(self, contexto: ContextoTurno, limite: int) -> list[Mensagem]:
        """Últimas mensagens visíveis já validadas, em ordem cronológica."""
        ...

    def concluir_turno(self, contexto: ContextoTurno, mensagem_pessoa: str, recibo: ResultadoTurno) -> None:
        """Grava a fala da pessoa, a resposta efetivamente entregue e o recibo, numa transação."""
        ...

    def recibo(self, contexto: ContextoTurno) -> ResultadoTurno | None: ...

    def guardar_rascunho(self, contexto: ContextoTurno, mensagem_pessoa: str, parcial: ResultadoTurno) -> None:
        """Guarda o recibo parcial de um turno com escrita incerta (fora do histórico visível).

        `parcial` leva a resposta já validada e os efeitos (confirmados e incertos). A
        reconciliação usa esse rascunho para concluir o turno com o mesmo texto e IDs.
        """
        ...

    def rascunho(self, contexto: ContextoTurno) -> tuple[str, ResultadoTurno] | None:
        """(mensagem_pessoa, recibo parcial) guardados para o turno, ou None."""
        ...


@runtime_checkable
class AcaoRepo(Protocol):
    """Ações de domínio (`acoes_dominio`): confirmação em etapas entre PostgreSQL e ChromaDB."""

    def registrar(self, contexto: ContextoTurno, acao_id: str, dominio: str, operacao: str, alvo_id: str) -> None:
        """Registra a ação como `pendente` antes da escrita. Idempotente por `acao_id`."""
        ...

    def marcar(self, acao_id: str, estado: EstadoEfeito, revisao: int | None = None) -> None: ...

    def pendentes(self, contexto: ContextoTurno) -> list[tuple[str, str, str]]:
        """Ações `pendente`/`incerto` do turno: (acao_id, dominio, alvo_id)."""
        ...


@runtime_checkable
class MomentoRepo(Protocol):
    """Momentos no ChromaDB, sempre filtrados por `diario_id`."""

    def gravar(self, momento: Momento) -> Momento:
        """Cria o Momento com o ID recebido. Repetir o mesmo ID devolve o já gravado."""
        ...

    def obter(self, diario_id: str, momento_id: str) -> Momento: ...

    def existe(self, diario_id: str, momento_id: str) -> bool:
        """Usado pela reconciliação de escritas incertas."""
        ...

    def buscar(
        self,
        diario_id: str,
        consulta: str,
        *,
        inicio: date | None = None,
        fim: date | None = None,
        categoria: str | None = None,
        limite: int = 5,
    ) -> list[MomentoResumo]:
        """Busca semântica no diário autorizado (filtro de dono antes do ranking)."""
        ...

    def listar_periodo(
        self, diario_id: str, inicio: date, fim: date, *, cursor: str | None = None, limite: int = 200
    ) -> tuple[list[Momento], str | None]:
        """Listagem estável por (data, id) para o worker de relatórios."""
        ...


@runtime_checkable
class PerfilRepo(Protocol):
    """Memórias do Perfil no PostgreSQL."""

    def listar_ativas(self, usuario_id: str) -> list[MemoriaPerfil]: ...

    def obter(self, usuario_id: str, memoria_id: str) -> MemoriaPerfil: ...

    # Perfil vive só no PostgreSQL: `aplicar` grava a memória e o registro da ação na mesma
    # transação, idempotente pelo `acao_id`. Por isso não passa pelo AcaoRepo.
    def aplicar(self, usuario_id: str, proposta: PropostaMemoria) -> tuple[StatusProposta, MemoriaPerfil | None]:
        """Cria, atualiza (verificando a revisão) ou mantém. Aplica a curadoria (repetição)."""
        ...


@runtime_checkable
class JobRepo(Protocol):
    """Jobs de relatório e outbox (Pessoa B)."""

    def criar(self, diario_id: str, inicio: date, fim: date, com_sintese: bool, chave: str) -> JobRelatorio: ...

    def reivindicar(self, job_id: str) -> tuple[JobRelatorio, str] | None:
        """Devolve o job e o token da tentativa, ou None se outra tentativa está vigente."""
        ...

    def concluir(self, job_id: str, token: str, relatorio: Relatorio) -> bool: ...

    def falhar(self, job_id: str, token: str, codigo: str) -> None: ...


# --------------------------------------------------------------------------- provedores
@runtime_checkable
class Triagem(Protocol):
    """Triagem de risco (JEV). Implementação real em `equilibrium.jev.adaptadores`."""

    def avaliar(self, texto: str) -> DecisaoTriagem: ...

    def avaliar_contexto(self, historico: list[Mensagem], texto: str) -> DecisaoTriagem:
        """Confirma uma escalada tardia lendo a mensagem junto com o histórico humano autorizado."""
        ...


@runtime_checkable
class Classificacao(Protocol):
    """Classificação emocional do trecho de um Momento (JEV)."""

    def classificar(self, trecho: str) -> ResultadoClassificacao: ...


@runtime_checkable
class Modelo(Protocol):
    """Fornece o modelo conversacional. Em teste, um modelo falso; em produção, Groq."""

    def chat_model(self) -> Any:
        """Devolve um `BaseChatModel` do LangChain (tipado como Any para o domínio não depender dele)."""
        ...


@runtime_checkable
class Referencias(Protocol):
    """Base de conhecimento de referência (coleção ativa `referencias_<versao>`)."""

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[StatusLeitura, list[TrechoReferencia]]: ...


@runtime_checkable
class Places(Protocol):
    def buscar(self, latitude: float, longitude: float) -> ResultadoApoioProximo: ...


@runtime_checkable
class Broker(Protocol):
    def publicar(self, tipo: str, versao: int, job_id: str) -> None: ...


@runtime_checkable
class Relogio(Protocol):
    """Data local do usuário, para testes determinísticos de datas."""

    def hoje(self, fuso_iana: str | None) -> date | None: ...
