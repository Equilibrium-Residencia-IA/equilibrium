"""Smoke pós-deploy (§12.5): confere uma API recém-publicada de ponta a ponta, só com dados sintéticos.

Passos: saúde e prontidão, limites, sessão, turno fictício (repetido com a mesma chave), recuperação do Momento,
relatório até `concluido`, rastreio por `request_id` e limpeza da conversa. Com os logs do deploy (`logs=`), confere
que cada `request_id` apareceu em um evento `request.completed` e que o texto do turno não está em nenhuma linha.

Nada aqui lê credenciais: o cliente HTTP chega pronto (com a sessão da conta de smoke). O relato nunca repete token,
mensagem ou resposta do modelo; só nomes de etapa, códigos e `request_id`.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

SENTINELA = "FUMACA-8F3A1C"
MENSAGEM = f"Teste de fumaça {SENTINELA}: hoje a reunião correu bem e me senti tranquilo."
_ID_INEXISTENTE = "mom_00000000-0000-4000-8000-000000000000"


@dataclass
class Etapa:
    nome: str
    ok: bool
    detalhe: str = ""


@dataclass
class Relato:
    etapas: list[Etapa] = field(default_factory=list)
    request_ids: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return bool(self.etapas) and all(e.ok for e in self.etapas)

    def texto(self) -> str:
        linhas = [f"{'OK   ' if e.ok else 'FALHA'} {e.nome}" + (f" - {e.detalhe}" if e.detalhe else "") for e in self.etapas]
        linhas.append("SMOKE " + ("APROVADO" if self.ok else "REPROVADO"))
        return "\n".join(linhas)


class _Interrompe(Exception):
    """Falha que torna os passos seguintes sem sentido (API fora do ar, sessão inválida)."""


def conferir_logs(linhas: list[str], request_ids: set[str], proibidos: list[str]) -> Etapa:
    """Cada `request_id` do smoke aparece em `request.completed` e nenhum texto proibido aparece em linha alguma."""
    presentes: set[str] = set()
    for linha in linhas:
        try:
            evento = json.loads(linha)
        except (ValueError, TypeError):
            continue  # linha de outro serviço (Postgres, RabbitMQ...)
        if isinstance(evento, dict) and evento.get("event") == "request.completed" and evento.get("request_id"):
            presentes.add(str(evento["request_id"]))
    vazadas = sum(1 for linha in linhas if any(p in linha for p in proibidos))
    if vazadas:
        return Etapa("logs", False, f"privacidade: texto sintético da conversa apareceu em {vazadas} linha(s) de log")
    ausentes = sorted(request_ids - presentes)
    if ausentes:
        return Etapa("logs", False, f"request_id sem evento request.completed: {', '.join(ausentes)}")
    return Etapa("logs", True, f"{len(request_ids)} request_id(s) rastreados, nenhum texto de conversa")


def executar(
    http,
    *,
    exigir_momento: bool = False,
    tempo_limite: float = 120.0,
    intervalo: float = 2.0,
    esperar: Callable[[], None] | None = None,
    logs: list[str] | Callable[[], list[str]] | None = None,
    atraso_logs: float = 1.0,
) -> Relato:
    """Roda o smoke com um cliente `httpx`-compatível já autenticado. `exigir_momento`: o turno DEVE criar um Momento
    (modelos falsos); com provedor real o modelo decide, então a ausência de Momento não reprova."""
    relato = Relato()
    esperar = esperar or (lambda: time.sleep(intervalo))

    def chamar(metodo: str, caminho: str, **kw):
        rid = str(uuid.uuid4())
        kw["headers"] = {**kw.get("headers", {}), "X-Request-Id": rid}
        resposta = http.request(metodo, caminho, **kw)
        relato.request_ids.add(rid)
        return resposta, rid

    def etapa(nome: str, ok: bool, detalhe: str = "", critica: bool = False) -> bool:
        relato.etapas.append(Etapa(nome, ok, detalhe))
        if critica and not ok:
            raise _Interrompe
        return ok

    conversa_id = None
    try:
        r, _ = chamar("GET", "/health")
        etapa("saude", r.status_code == 200, f"HTTP {r.status_code}", critica=True)
        r, _ = chamar("GET", "/ready")
        etapa("prontidao", r.status_code == 200, f"/ready HTTP {r.status_code}", critica=True)
        r, _ = chamar("GET", "/v1/limites")
        etapa("limites", r.status_code == 200 and "mensagem_max_caracteres" in r.json(), f"HTTP {r.status_code}")
        r, _ = chamar("GET", "/v1/me")
        etapa("sessao", r.status_code == 200, f"HTTP {r.status_code}", critica=True)

        r, _ = chamar("GET", "/v1/chat/ativo")
        if r.status_code == 200 and r.json().get("conversa"):
            # Nunca conclui (apaga) a conversa de quem já a usa: o smoke exige conta própria.
            etapa("conversa", False, "a conta já tem conversa ativa e ela foi preservada: use uma conta dedicada ao smoke", critica=True)
        r, _ = chamar("POST", "/v1/chat/ativo", json={"conversa_esperada": None, "confirmar_exclusao": False})
        etapa("conversa", r.status_code == 200, f"HTTP {r.status_code}", critica=True)
        conversa_id = r.json()["id"]

        chave = str(uuid.uuid4())
        cab = {"Idempotency-Key": chave}
        r, rid = chamar("POST", f"/v1/chats/{conversa_id}/turnos", json={"mensagem": MENSAGEM}, headers=cab)
        turno_ok = etapa("turno", r.status_code == 200 and "estado" in r.json(), f"HTTP {r.status_code}, request_id {rid}")
        corpo = r.json() if r.status_code == 200 else {}
        if turno_ok:
            r2, _ = chamar("POST", f"/v1/chats/{conversa_id}/turnos", json={"mensagem": MENSAGEM}, headers=cab)
            etapa("turno_repetido", r2.status_code == 200 and r2.json() == corpo, "mesma chave devolve o mesmo recibo")

        momentos = [e for e in corpo.get("efeitos", []) if e.get("tipo") == "momento_criado"]
        if momentos:
            r, _ = chamar("GET", f"/v1/momentos/{momentos[0]['recurso_id']}")
            etapa("momento", r.status_code == 200, f"Momento do turno recuperado (HTTP {r.status_code})")
        elif exigir_momento:
            etapa("momento", False, "o turno não criou Momento e exigir_momento está ligado")
        else:
            r, _ = chamar("GET", "/v1/momentos")
            etapa("momento", r.status_code == 200, "turno sem Momento (modelo decidiu); listagem de Momentos respondeu")

        hoje = date.today().isoformat()
        r, _ = chamar("POST", "/v1/relatorios", json={"inicio": hoje, "fim": hoje, "sintese": False},
                      headers={"Idempotency-Key": str(uuid.uuid4())})
        if not etapa("relatorio_pedido", r.status_code == 202, f"HTTP {r.status_code}"):
            raise _Interrompe
        relatorio_id = r.json()["relatorio_id"]
        limite = time.monotonic() + tempo_limite
        estado = "pendente"
        while time.monotonic() < limite:
            r, _ = chamar("GET", f"/v1/relatorios/{relatorio_id}")
            estado = r.json().get("estado") if r.status_code == 200 else f"HTTP {r.status_code}"
            if estado in ("concluido", "falhou"):
                break
            esperar()
        if estado == "concluido":
            etapa("relatorio", True, "concluido")
        elif estado == "falhou":
            etapa("relatorio", False, "o job terminou em falhou")
        else:
            etapa("relatorio", False, f"prazo de {tempo_limite:g}s esgotado com o relatório em {estado}")

        r, rid = chamar("GET", f"/v1/momentos/{_ID_INEXISTENTE}")
        corpo_erro = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        etapa("rastreio_erro", r.status_code == 404 and corpo_erro.get("request_id") == rid == r.headers.get("X-Request-Id"),
              "404 devolve o mesmo request_id enviado, no corpo e no cabeçalho")
    except _Interrompe:
        pass
    except Exception as erro:  # rede, JSON inesperado: reprova sem derrubar o relato
        relato.etapas.append(Etapa("execucao", False, f"{type(erro).__name__} (detalhe omitido por privacidade)"))
    finally:
        if conversa_id:
            try:
                r, _ = chamar("POST", f"/v1/chats/{conversa_id}/concluir", json={"confirmar_exclusao": True},
                              headers={"Idempotency-Key": str(uuid.uuid4())})
                relato.etapas.append(Etapa("limpeza", r.status_code == 200, f"conversa de smoke concluída (HTTP {r.status_code})"))
            except Exception:
                relato.etapas.append(Etapa("limpeza", False, "conversa de smoke não foi concluída"))
    if logs is not None:
        # Os logs são lidos DEPOIS do fluxo (só então os request_id existem). Coletores atrasam: tenta algumas vezes.
        for tentativa in range(5):
            linhas = logs() if callable(logs) else logs
            resultado = conferir_logs(linhas, relato.request_ids, [SENTINELA])
            if resultado.ok or not callable(logs) or "privacidade" in resultado.detalhe:
                break
            time.sleep(atraso_logs)
        relato.etapas.append(resultado)
    return relato
