"""    # legacy (referência): substituído pela API + serviço de turno (agentes/anamnese_checkin/turno.py).
Chat no terminal com o agente 1 (A1). Rode a partir da raiz: python backend/scripts/chat_a1.py"""

import argparse
import sys
from pathlib import Path

# Permite rodar o script mesmo sem "pip install -e ./backend".
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from equilibrium.agentes.anamnese_checkin import tools  # noqa: E402
from equilibrium.agentes.anamnese_checkin.agente import agente  # noqa: E402
from equilibrium.agentes.anamnese_checkin.fatos import carregar_fatos  # noqa: E402
from equilibrium.agentes.anamnese_checkin.perfil import atualizar_perfil  # noqa: E402
from equilibrium.guardrails.integracao import decidir_entrada_a1, filtrar_resposta_a1  # noqa: E402
from equilibrium.jev.safeguard import pode_continuar  # noqa: E402
from equilibrium.orquestrador.automacao import disparar_a2  # noqa: E402


def atualizar_perfil_seguro() -> None:
    """Atualiza o perfil sem nunca derrubar o chat: falha de rede só adia a atualização."""
    try:
        print(f"[perfil] {atualizar_perfil(tools.obter_colecao())}")
    except Exception as erro:
        print(f"[perfil] não foi possível atualizar agora ({type(erro).__name__}).")


def montar_saudacao() -> str:
    """Abertura fixa (sem chamar o LLM, para não gastar tokens do Groq a cada abertura)."""
    nome = carregar_fatos().get("nome")
    ola = f"Olá, {nome}." if nome else "Olá."
    return (
        f"{ola} Este é o seu diário: um espaço para registrar o que você viveu e como se sentiu. "
        "Pode falar do que quiser, como trabalho ou estudos, relações, saúde e rotina. "
        "Como foi o seu dia até agora?"
    )


def run_chat(coordenadas: tuple[float, float] | None = None) -> None:
    config = {"configurable": {"thread_id": "diario-local"}}
    # Na abertura também: cobre a sessão anterior que terminou sem passar pelo fechamento.
    atualizar_perfil_seguro()
    print("Diário de Emoções. Linha vazia ou 'sair' encerra.\n")
    saudacao = montar_saudacao()
    # Entra no histórico para o agente saber que já perguntou como foi o dia.
    agente.update_state(config, {"messages": [AIMessage(content=saudacao)]}, as_node="model")
    print(f"A1: {saudacao}\n")
    try:
        while True:
            entrada = input("Você: ").strip()
            if not entrada or entrada.lower() in {"sair", "exit", "quit"}:
                break
            if not pode_continuar(entrada, coordenadas):
                break
            # Guardrails de entrada: pedido de diagnóstico, medicação ou vínculo recebe
            # texto fixo e o agente não é chamado. A troca entra no histórico do agente.
            decisao = decidir_entrada_a1(entrada)
            if decisao.texto_fixo is not None:
                agente.update_state(
                    config,
                    {"messages": [HumanMessage(content=entrada), AIMessage(content=decisao.texto_fixo)]},
                    as_node="model",
                )
                print(f"A1: {decisao.texto_fixo}\n")
                continue
            resultado = agente.invoke({"messages": [HumanMessage(content=entrada)]}, config)
            ultima = resultado["messages"][-1]
            # Guardrails de saída: resposta bloqueada vira texto fixo, também no histórico,
            # para o agente não ver nem repetir o que foi barrado.
            saida = filtrar_resposta_a1(str(ultima.content), entrada)
            if saida.bloqueada:
                agente.update_state(
                    config,
                    {"messages": [AIMessage(content=saida.texto, id=getattr(ultima, "id", None))]},
                    as_node="model",
                )
            print(f"A1: {saida.texto}\n")
    except (KeyboardInterrupt, EOFError):
        print()
    atualizar_perfil_seguro()
    disparar_a2()
    print("Até a próxima.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Diário de Emoções")
    parser.add_argument(
        "--localizacao", nargs=2, type=float, metavar=("LATITUDE", "LONGITUDE")
    )
    args = parser.parse_args()
    coordenadas = None
    if args.localizacao is not None:
        latitude, longitude = args.localizacao
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            parser.error("latitude ou longitude fora do intervalo válido")
        coordenadas = (latitude, longitude)
    run_chat(coordenadas)
