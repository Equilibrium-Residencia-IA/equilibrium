"""Contas sintéticas do modo local. A semeadura completa (dados de exemplo) entra no passo D.2."""

from __future__ import annotations

from equilibrium.bordas.db import conectar

EMISSOR = "dev"
CONTAS = ("dev-1", "dev-2")
# Login de e-mail e senha das contas de seed, SÓ no modo local (credenciais públicas e inventadas, para o protótipo).
LOGINS_LOCAIS = {"dev-1": ("voce@local.dev", "equilibrium"), "dev-2": ("voce2@local.dev", "equilibrium")}


def semear_contas() -> dict[str, str]:
    """Garante `dev-1` e `dev-2` com um diário cada (idempotente) e devolve {conta: usuario_id}."""
    ids = {}
    with conectar() as conexao:
        with conexao.cursor() as cur:
            for conta in CONTAS:
                cur.execute(
                    "INSERT INTO usuarios (emissor_identidade, id_externo) VALUES (%s, %s)"
                    " ON CONFLICT (emissor_identidade, id_externo) DO NOTHING", (EMISSOR, conta))
                usuario_id = cur.execute(
                    "SELECT id FROM usuarios WHERE emissor_identidade = %s AND id_externo = %s",
                    (EMISSOR, conta)).fetchone()[0]
                cur.execute("INSERT INTO diarios (usuario_id) VALUES (%s) ON CONFLICT (usuario_id) DO NOTHING",
                            (usuario_id,))
                ids[conta] = str(usuario_id)
    _semear_logins(ids)
    return ids


def _semear_logins(ids: dict[str, str]) -> None:
    """Dá e-mail e senha de teste às contas de seed (só em `local`; não sobrescreve o que já existe)."""
    from equilibrium.bordas import ambiente, senhas

    if not ambiente.e_local():
        return
    with conectar() as conexao:
        for conta, (email, senha) in LOGINS_LOCAIS.items():
            conexao.execute(
                "INSERT INTO credenciais (usuario_id, email, senha_hash) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (ids[conta], email, senhas.gerar_hash(senha)))


def usuario_da_conta(conta: str) -> str | None:
    with conectar() as conexao:
        linha = conexao.execute("SELECT id FROM usuarios WHERE emissor_identidade = %s AND id_externo = %s",
                                (EMISSOR, conta)).fetchone()
    return str(linha[0]) if linha else None


# --------------------------------------------------------------------------- dados de exemplo (D.2)
# Tudo sintético. Idempotente: Momentos por ID fixo; Perfil, conversa e relatório só se a conta ainda não tem.

_DADOS = {
    "dev-1": {
        "perfil": [("preferencia", "Prefere ser chamada de Bia."), ("contexto", "Trabalha com design e tem prazos apertados."),
                   ("contexto", "A irmã Clara é uma das pessoas que mais a apoia.")],
        "momentos": [
            ("Dei uma caminhada no parque depois do almoço.", "Caminhada no parque.", "rotina_lazer", False, "joy", 1),
            ("Briguei com meu chefe por causa de um prazo.", "Discussão com o chefe sobre prazo.", "trabalho_estudos", True, "anger", 3),
            ("Clara me ligou e conversamos por uma hora.", "Conversa longa com a Clara.", "relacoes", False, "joy", 5),
            ("Dormi mal e acordei cansada.", "Noite ruim de sono.", "corpo_saude", False, "sadness", 8),
        ],
        "conversa": [("Hoje foi um dia corrido no trabalho.", "Parece um dia puxado. O que mais pesou nele?")],
    },
    "dev-2": {
        "perfil": [("preferencia", "Prefere ser chamado de Leo."), ("contexto", "Estuda à noite e treina de manhã."),
                   ("contexto", "Está se preparando para uma prova importante.")],
        "momentos": [
            ("Corri cinco quilômetros pela manhã.", "Corrida de cinco quilômetros.", "corpo_saude", False, "joy", 1),
            ("Fiquei nervoso estudando para a prova.", "Ansiedade antes da prova.", "trabalho_estudos", False, "fear", 2),
            ("Jantei com meus pais no domingo.", "Jantar em família.", "relacoes", False, "joy", 4),
            ("Não consegui terminar a lista de exercícios.", "Lista de exercícios incompleta.", "trabalho_estudos", False, "sadness", 6),
        ],
        "conversa": [("Estou ansioso com a prova de sexta.", "Faz sentido sentir isso. Como você tem se preparado?")],
    },
}


def semear(momentos=None) -> None:
    """Contas + dados de exemplo. `momentos` permite injetar o repositório (testes usam pasta temporária)."""
    from datetime import date, timedelta
    from uuid import uuid4

    from equilibrium.bordas.postgres.chat import ChatRepoPostgres
    from equilibrium.bordas.postgres.onboarding import OnboardingRepoPostgres
    from equilibrium.bordas.postgres.perfil import PerfilRepoPostgres
    from equilibrium.bordas.postgres.relatorios import JobRepoPostgres
    from equilibrium.dominio import tipos as t

    if momentos is None:
        momentos = _repo_momentos_local()
    ids = semear_contas()
    hoje = date.today()
    perfil, chat, jobs = PerfilRepoPostgres(), ChatRepoPostgres(), JobRepoPostgres()
    for conta, usuario_id in ids.items():
        dados = _DADOS[conta]
        with conectar() as c:
            diario_id = str(c.execute("SELECT id FROM diarios WHERE usuario_id = %s", (usuario_id,)).fetchone()[0])
        for i, (trecho, resumo, categoria, conflito, emocao, dias) in enumerate(dados["momentos"], 1):
            data = hoje - timedelta(days=dias)
            momentos.criar(t.Momento(
                id=f"mom_seed_{conta}_{i}", diario_id=diario_id, revisao=1, resumo=resumo, trecho_original=trecho,
                categoria=categoria, envolve_conflito=conflito, data_do_acontecimento=data, data_do_registro=data,
                dia_ordinal=data.toordinal(), estado_classificacao="classificada",
                emocoes=[{"rotulo": emocao, "grupo": emocao, "score": 0.8, "origem": "classificada"}]))
        if not perfil.listar(usuario_id):
            for tipo, texto in dados["perfil"]:
                perfil.criar(t.MemoriaPerfil(id=str(uuid4()), usuario_id=usuario_id, tipo=tipo, texto=texto,
                                             origem="edicao_direta", declarado_em=hoje))
        conversa = chat.obter_ativa(usuario_id) or chat.substituir(usuario_id, None, True)
        if not chat.ultimas_mensagens(conversa.id, 1):
            for n, (fala, resposta) in enumerate(dados["conversa"], 1):
                turno = chat.reservar_turno(conversa.id, f"seed-{n}", f"seed-hash-{n}")
                chat.concluir_turno(turno.id, "respondido", resposta, (), mensagem_usuario=fala)
        jobs.criar(diario_id, hoje - timedelta(days=30), hoje, False, chave_idempotencia="seed-relatorio",
                   hash_pedido="seed")
    # Questionário de onboarding v1 (imutável depois de publicado; já publicado = nada a fazer).
    from equilibrium.bordas.erros import Conflito
    from equilibrium.dominio import formulario_anamnese

    try:
        OnboardingRepoPostgres().publicar(formulario_anamnese.carregar())
    except Conflito:
        pass


def _repo_momentos_local():
    """Chroma local do modo de provedores falsos: embeddings determinísticos de 384 dimensões, sem rede."""
    import os
    from pathlib import Path

    import chromadb

    from equilibrium.bordas.chroma.momentos import MomentoRepoChroma
    from equilibrium.config import DADOS_DIR
    from equilibrium.modo_local.provedores_falsos import embed_local

    pasta = Path(os.getenv("EQ_CHROMA_LOCAL_DIR") or DADOS_DIR / "chroma_local")
    from equilibrium.bordas.chroma.colecao import abrir_colecao_fixada

    colecao = abrir_colecao_fixada(chromadb.PersistentClient(path=str(pasta)), "momentos", "embed-local-hash-v1", 384)
    return MomentoRepoChroma(colecao=colecao, embed=embed_local)
