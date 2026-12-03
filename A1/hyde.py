"""HyDE (Hypothetical Document Embeddings) para a busca na base de conhecimento.

Em vez de embutir a pergunta ("o que ajuda no estresse?"), pede-se ao LLM um trecho
hipotético que a responderia, no estilo dos documentos indexados, e embute-se esse trecho.
Pergunta e documento vivem em regiões diferentes do espaço de embeddings; a resposta
hipotética fica mais perto dos trechos reais, mesmo que os fatos nela estejam errados.

O texto hipotético serve SÓ para buscar: nunca chega ao agente nem ao usuário.
Se o LLM falhar, a busca cai para a pergunta original.
"""

import os
from typing import Callable

GeradorHipotese = Callable[[str], str]

PROMPT_HYDE = """Escreva um trecho curto (3 a 4 frases, até 400 caracteres) de um texto \
científico ou educativo em português que responderia à pergunta abaixo. Use o vocabulário \
técnico que esse tipo de texto usaria. Não cumprimente, não explique que é hipotético, \
não use listas: devolva só o trecho.

Pergunta: {pergunta}"""

_llm = None


def _obter_llm():
    """Cria o LLM no primeiro uso, para importar este módulo não exigir GROQ_API_KEY."""
    global _llm
    if _llm is None:
        from dotenv import load_dotenv
        from langchain_groq import ChatGroq

        load_dotenv()
        if not os.getenv("GROQ_API_KEY"):
            raise RuntimeError("GROQ_API_KEY não configurada.")
        # temperatura baixa: queremos o trecho mais provável, não um criativo.
        # max_tokens alto de propósito: o gpt-oss-120b raciocina antes de responder e, com 300,
        # o limite acabava no raciocínio e o trecho vinha vazio (24 de 40 nas avaliações).
        _llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0.2, max_tokens=1500, max_retries=2)
    return _llm


def gerar_hipotese(pergunta: str) -> str:
    """Pede ao LLM o documento hipotético que responderia a `pergunta`."""
    resposta = _obter_llm().invoke(PROMPT_HYDE.format(pergunta=pergunta))
    texto = resposta.content if isinstance(resposta.content, str) else ""
    return texto.strip()
