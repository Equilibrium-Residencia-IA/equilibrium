"""Versões e hashes de prompt, esquemas de ferramenta e políticas (B1.4).

Só metadados: nada aqui lê fala, Perfil ou Momento de ninguém. O hash cobre o texto do artefato,
então qualquer mudança de redação muda a identidade da execução, mesmo sem trocar o rótulo de versão.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sha256_texto(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def sha256_json(objeto) -> str:
    return sha256_texto(json.dumps(objeto, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def _prompt() -> dict:
    from equilibrium.agentes.anamnese_checkin import prompt

    return {"id": prompt.PROMPT_ID, "hash": sha256_texto(prompt.PROMPT_BASE)}


def _ferramentas() -> dict:
    from equilibrium.agentes.anamnese_checkin.ferramentas import Servicos, criar_ferramentas

    ferramentas = criar_ferramentas(Servicos(momentos=None, referencias=None))  # type: ignore[arg-type]
    # `tool_call_schema` é o esquema que o modelo vê (sem o `runtime` injetado pelo LangChain).
    esquemas = {f.name: {"descricao": f.description, "argumentos": f.tool_call_schema.model_json_schema()}
                for f in sorted(ferramentas, key=lambda f: f.name)}
    return {"nomes": sorted(esquemas), "hash": sha256_json(esquemas)}


def _politicas() -> dict:
    import equilibrium.guardrails as guardrails

    pasta = Path(guardrails.__file__).parent / "config"
    arquivos = {}
    for caminho in sorted(pasta.glob("*.json")):
        conteudo = caminho.read_text(encoding="utf-8")
        arquivos[caminho.stem] = {"versao": json.loads(conteudo).get("versao"), "hash": sha256_texto(conteudo)}
    return {"arquivos": arquivos, "hash": sha256_json(arquivos)}


def _formularios() -> dict:
    """Versões do questionário de onboarding e o hash do arquivo de esquema (nunca respostas)."""
    from equilibrium.dominio import formulario_anamnese

    versoes_ = {v: {"hash": formulario_anamnese.hash_do_esquema(v)} for v in formulario_anamnese.versoes_disponiveis()}
    return {**versoes_, "hash": sha256_json(versoes_)}


def _privacidade() -> dict:
    """Versão e hash da matriz de desidentificação por destino (nunca texto de ninguém)."""
    from equilibrium.privacidade import politica

    pol = politica.carregar()
    return {"politica": pol.versao, "matriz": pol.hash, "hash": sha256_json({"politica": pol.versao, "matriz": pol.hash})}


def versoes() -> dict:
    """{"prompt": {...}, "ferramentas": {...}, "politicas": {...}, "formularios": {...}, "privacidade": {...}}, cada uma com `hash`."""
    return {"prompt": _prompt(), "ferramentas": _ferramentas(), "politicas": _politicas(),
            "formularios": _formularios(), "privacidade": _privacidade()}
