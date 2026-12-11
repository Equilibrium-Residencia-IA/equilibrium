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


class Classificacao(Protocol):
    """Classifica as emoções do trecho de um Momento (§4)."""

    def classificar(self, trecho: str) -> tuple[t.EstadoClassificacao, list]:
        """Devolve (estado, emoções). Emoções vazias em `sem_rotulo` e `indisponivel`."""
        ...


class Places(Protocol):
    """Busca unidades próximas após um alerta de triagem (§4)."""

    def buscar(self, latitude: float, longitude: float) -> t.ResultadoApoioProximo:
        ...


class Broker(Protocol):
    """Entrega mensagens de job ao worker (§5)."""

    def publicar(self, job_id: str) -> None: ...


# --- Armazenamento -------------------------------------------------------

class ChatRepo(Protocol):
    """Conversa ativa, mensagens visíveis e recibos de turno (§2, §3)."""

    def obter_ativa(self, usuario_id: str) -> t.Conversa | None: ...

    def substituir(
        self, usuario_id: str, conversa_esperada: str, confirmar_exclusao: bool
    ) -> t.Conversa: ...

    def listar_mensagens(self, conversa_id: str, cursor: str | None) -> t.Pagina[t.Mensagem]:
        ...

    def reservar_turno(
        self, conversa_id: str, chave_idempotencia: str, hash_requisicao: str
    ) -> t.Turno | t.CodigoTurno: ...

    def concluir_turno(
        self, turno_id: str, estado: t.EstadoTurno, resposta: str, efeitos: tuple[t.Efeito, ...]
    ) -> None: ...

    def turno_por_chave(self, conversa_id: str, chave_idempotencia: str) -> t.Turno | None: ...


class MomentoRepo(Protocol):
    """Fonte dos Momentos no ChromaDB, escopada por diário (§2, §3, §5)."""

    def criar(self, momento: t.Momento) -> t.Efeito: ...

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
        """IDs dos jobs em processamento cuja concessão de tentativa venceu."""
        ...

    def reivindicar(self, job_id: str) -> str | None: ...

    def concluir(self, job_id: str, token: str, relatorio: t.Relatorio) -> None: ...

    def falhar(self, job_id: str, token: str, codigo_erro: str) -> None: ...

    def consultar(self, diario_id: str, relatorio_id: str) -> t.Relatorio | None: ...

    def listar(self, diario_id: str) -> list[t.Relatorio]: ...
