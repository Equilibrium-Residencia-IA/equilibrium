"""Interfaces (ports) do domínio: armazenamento e provedores.

A camada de aplicação (serviço de turno, API, worker) depende destas interfaces;
as implementações (PostgreSQL, ChromaDB, JEV, Places, broker) ficam nas bordas.
Testes de domínio injetam substitutos (fakes) pelos mesmos contratos.

Ref: docs/arquitetura-backend.md §2 "Fronteiras do código novo".
As assinaturas são o contrato mínimo; refinamentos seguem as entregas E1/E2/E3/E5.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from equilibrium.dominio import tipos as t


# --- Provedores ----------------------------------------------------------

class Triagem(Protocol):
    """Avalia o risco de uma mensagem antes do agente (§4)."""

    def avaliar(self, mensagem: str) -> t.DecisaoTriagem: ...

    def avaliar_contexto(self, historico: list[str], mensagem: str) -> t.DecisaoTriagem:
        """Confirma uma escalada tardia lendo as falas humanas recentes (§4)."""
        ...


class Classificacao(Protocol):
    """Classifica as emoções do trecho de um Momento (§4)."""

    def classificar(self, trecho: str) -> tuple[t.EstadoClassificacao, list]:
        """Devolve (estado, emoções). Emoções vazias em `sem_rotulo` e `indisponivel`."""
        ...


class Places(Protocol):
    """Busca unidades próximas após um alerta de triagem (§4)."""

    def buscar(self, latitude: float, longitude: float) -> t.ResultadoApoioProximo:
        ...


class Referencias(Protocol):
    """Busca no índice de referências ativo (§4 `consultar_referencias`)."""

    def buscar(self, pergunta: str, limite: int = 4) -> tuple[t.StatusLeitura, list[t.TrechoReferencia]]:
        ...


class Broker(Protocol):
    """Entrega mensagens de job ao worker (§5)."""

    def publicar(self, job_id: str) -> None:
        """Retorna após a confirmação do broker ou levanta erro."""
        ...


# --- Armazenamento -------------------------------------------------------

class ChatRepo(Protocol):
    """Conversa ativa, mensagens visíveis e recibos de turno (§2, §3)."""

    def obter_ativa(self, usuario_id: str) -> t.Conversa | None: ...

    def substituir(
        self,
        usuario_id: str,
        conversa_esperada: str,
        confirmar_exclusao: bool,
        saudacao_inicial: str | None = None,
    ) -> t.Conversa: ...

    def listar_mensagens(self, conversa_id: str, cursor: str | None) -> t.Pagina[t.Mensagem]:
        ...

    def ultimas_mensagens(self, conversa_id: str, limite: int) -> list[t.Mensagem]:
        """Últimas mensagens da conversa, em ordem cronológica."""
        ...

    def reservar_turno(
        self, conversa_id: str, chave_idempotencia: str, hash_requisicao: str
    ) -> t.Turno | t.CodigoTurno: ...

    def concluir_turno(
        self,
        turno_id: str,
        estado: t.EstadoTurno | None,
        resposta: str,
        efeitos: tuple[t.Efeito, ...],
        codigo: t.CodigoTurno | None = None,
        mensagem_usuario: str | None = None,
        encerrar_conversa: bool = False,
    ) -> bool:
        """Grava o recibo. Com `mensagem_usuario` e um estado funcional, grava também a fala
        e a resposta entregue no histórico visível, se a conversa ainda estiver ativa.
        Devolve False se a decisão definitiva já foi gravada."""
        ...

    def encerrar_turno_abandonado(self, turno_id: str) -> t.Turno | None:
        """Fecha um turno vencido sem recibo, preservando os efeitos confirmados."""
        ...

    def turno_por_chave(self, conversa_id: str, chave_idempotencia: str) -> t.Turno | None: ...

    def obter_turno(self, turno_id: str) -> t.Turno | None:
        """Turno pelo ID, ou None. Quem chama confere se a conversa é da conta e está ativa."""
        ...


class AcaoRepo(Protocol):
    """Ações de domínio (`acoes_dominio`): pendente → confirmado | incerto → desfeita (§2)."""

    def registrar(self, acao: t.Acao) -> t.Acao:
        """Registra a ação antes da escrita. Idempotente pelo `id`."""
        ...

    def marcar(
        self, acao_id: str, estado: t.EstadoAcao, revisao_efetivada: int | None = None,
        payload: dict | None = None,
    ) -> t.Acao: ...

    def obter(self, usuario_id: str, acao_id: str) -> t.Acao | None:
        """Ação da conta, ou None (ausente ou de outra conta)."""
        ...

    def do_turno(self, turno_id: str) -> list[t.Acao]: ...

    def estado_diario(self, diario_id: str) -> t.EstadoDiario:
        """Revisão do diário e Momentos com ação pendente ou incerta (§5, leitura consistente).

        Confirmar ou desfazer uma ação de Momentos incrementa a revisão do diário.
        """
        ...


class MomentoRepo(Protocol):
    """Fonte dos Momentos no ChromaDB, escopada por diário (§2, §3, §5)."""

    def criar(self, momento: t.Momento) -> t.Efeito:
        """Grava o Momento. Idempotente pelo ID: repetir devolve o efeito do existente."""
        ...

    def obter(self, diario_id: str, momento_id: str) -> t.Momento | None: ...

    def listar(
        self, diario_id: str, inicio: date | None, fim: date | None, categoria: str | None,
        cursor: str | None,
    ) -> t.Pagina[t.Momento]: ...

    def editar(self, diario_id: str, momento_id: str, revisao: int, campos: dict) -> t.Momento:
        ...

    def excluir(self, diario_id: str, momento_id: str, revisao: int) -> None: ...

    def buscar_semantico(
        self, diario_id: str, consulta: str, inicio: date | None, fim: date | None,
        categoria: str | None,
    ) -> list[t.Momento]: ...

    def projecao_worker(
        self, diario_id: str, inicio: date, fim: date, cursor: str | None
    ) -> t.Pagina[dict]:
        """Listagem paginada sem trecho, resumo, Perfil nem embedding (§5)."""
        ...


class PerfilRepo(Protocol):
    """Memórias do Perfil por item, com revisão e origem (§1, §2)."""

    def listar(self, usuario_id: str, estado: t.EstadoMemoria | None) -> list[t.MemoriaPerfil]:
        ...

    def criar(self, memoria: t.MemoriaPerfil) -> t.MemoriaPerfil: ...

    def editar(
        self, usuario_id: str, memoria_id: str, revisao: int, campos: dict
    ) -> t.MemoriaPerfil: ...

    def arquivar(self, usuario_id: str, memoria_id: str, revisao: int) -> None: ...

    def excluir(self, usuario_id: str, memoria_id: str, revisao: int) -> None: ...


class OnboardingRepo(Protocol):
    """Formulários da anamnese e aplicação das respostas no Perfil (§1)."""

    def formulario(self, versao: str | None = None) -> t.FormularioAnamnese | None:
        """Versão publicada pedida (ou a mais recente publicada, sem versão)."""
        ...

    def estado(self, usuario_id: str, formulario: t.FormularioAnamnese) -> list[t.ItemOnboarding]:
        """Itens do Perfil (ativos e arquivados) ligados às chaves semânticas do formulário."""
        ...

    def aplicar(
        self, usuario_id: str, formulario: t.FormularioAnamnese, respostas: list[t.RespostaOnboarding],
        data: date,
    ) -> list[t.ItemOnboarding]:
        """Aplica o lote numa transação. Revisão divergente, item arquivado ou excluído:
        `Conflito` e nada é gravado. Valor idêntico não muda a revisão."""
        ...


class JobRepo(Protocol):
    """Jobs de relatório, outbox e resultado (§5).

    A publicação da outbox é feita pelo publicador (worker), não pelo repositório:
    `obter_outbox_pendente`/`marcar_enviada` expõem as mensagens pendentes.
    """

    def criar(
        self,
        diario_id: str,
        inicio: date,
        fim: date,
        sintese: bool,
        chave_idempotencia: str | None = None,
        hash_pedido: str | None = None,
    ) -> t.Relatorio: ...

    def obter_job(self, job_id: str) -> dict | None: ...

    def obter_outbox_pendente(self) -> list[str]: ...

    def marcar_enviada(self, job_id: str) -> None: ...

    def obter_reentregar(self) -> list[str]:
        """IDs dos jobs cuja tentativa venceu ou que seguem pendentes após o envio."""
        ...

    def reivindicar(self, job_id: str) -> str | None: ...

    def concluir(self, job_id: str, token: str, relatorio: t.Relatorio) -> None: ...

    def falhar(self, job_id: str, token: str, codigo_erro: str) -> None: ...

    def consultar(self, diario_id: str, relatorio_id: str) -> t.Relatorio | None: ...

    def listar(self, diario_id: str) -> list[t.Relatorio]: ...
