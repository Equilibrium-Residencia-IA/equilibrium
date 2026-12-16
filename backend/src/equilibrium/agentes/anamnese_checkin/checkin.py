"""Motor determinístico do roteiro de check-in rápido em 5 steps."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from equilibrium.dominio import tipos as t

STEPS_CHECKIN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "ocupacao",
        "Ocupação",
        (
            "trabalho", "trabalhar", "faculdade", "estudo", "estudos", "estudar",
            "aula", "aulas", "prova", "chefe", "emprego", "curso", "estágio",
            "estagio", "serviço", "servico", "tarefa", "cliente", "reunião",
            "reuniao", "projeto", "ocupação", "ocupacao",
        ),
    ),
    (
        "lazer_bem_estar",
        "Lazer e bem-estar",
        (
            "lazer", "tempo livre", "descanso", "descansar", "leitura", "ler",
            "filme", "série", "serie", "jogo", "jogar", "música", "musica",
            "academia", "caminhada", "corrida", "correr", "exercício", "exercicio",
            "treino", "treinar", "hobby", "passeio", "esporte", "bem-estar",
        ),
    ),
    (
        "convivio_social",
        "Convívio social",
        (
            "amigo", "amigos", "amiga", "amigas", "família", "familia", "familiar",
            "mãe", "mae", "pai", "irmão", "irmao", "irmã", "irma", "parceiro",
            "parceira", "namorad", "esposa", "marido", "colega", "colegas",
            "conversa", "conversar", "social", "interação", "interacao",
            "encontrar", "sair com", "sozinho", "sozinha",
        ),
    ),
    (
        "sono",
        "Sono e energia",
        (
            "sono", "dormir", "dormi", "dormindo", "insônia", "insonia", "acordei",
            "cansado", "cansada", "energia", "disposição", "disposicao", "fadiga",
            "descansado", "descansada", "cochilo", "noite passada",
        ),
    ),
    (
        "situacoes_desafiadoras",
        "Situações desafiadoras",
        (
            "estresse", "estressado", "estressada", "preocupação", "preocupacao",
            "preocupado", "preocupada", "desafio", "desafiador", "desafiadora",
            "difícil", "dificil", "pressão", "pressao", "cansaço emocional",
            "cansaco emocional", "ansiedade", "ansioso", "ansiosa", "sobrecarga",
            "problema", "lidando", "lidar",
        ),
    ),
)

_MAX_TURNOS_CHECKIN = 7


@dataclass(frozen=True)
class ChecklistCheckin:
    cobertos: tuple[str, ...]
    pendentes: tuple[str, ...]
    proximo_step: str | None
    pergunta_sugerida: str | None
    turnos_usuario: int
    encerrar: bool


def _valor_chave(memorias: Sequence[t.MemoriaPerfil], chave: str) -> str | None:
    for mem in memorias:
        if mem.estado != "ativo" or mem.chave_semantica != chave:
            continue
        texto = mem.texto.strip()
        if ": " in texto:
            texto = texto.split(": ", 1)[1].strip()
        texto = texto.rstrip(".")
        if texto:
            return texto
    return None


def pergunta_do_step(step_id: str, memorias: Sequence[t.MemoriaPerfil] = ()) -> str:
    """Retorna a pergunta-guia do step, personalizada pelo Perfil quando disponível."""
    if step_id == "ocupacao":
        val = (_valor_chave(memorias, "ocupacao") or "").lower()
        tem_trabalho = "trabalho" in val
        tem_estudo = "faculdade" in val or "estudo" in val
        if tem_trabalho and tem_estudo:
            return "Como anda o trabalho e a faculdade?"
        if tem_estudo:
            return "Como anda a faculdade?"
        if tem_trabalho:
            return "Como anda o trabalho?"
        return "Como anda sua rotina de trabalho ou estudos?"
    if step_id == "lazer_bem_estar":
        if val_lazer := _valor_chave(memorias, "lazer_bem_estar"):
            return f"Você praticou {val_lazer} hoje, ou como aproveitou seu tempo livre?"
        return "Como você aproveitou seu tempo livre hoje?"
    if step_id == "convivio_social":
        if val_convivio := _valor_chave(memorias, "convivio_social"):
            return f"Você teve interação social com {val_convivio} hoje?"
        return "Você teve alguma interação social hoje (amigos, família ou colegas)?"
    if step_id == "sono":
        return "Como você classifica a qualidade do seu sono na noite passada e seu nível de energia hoje?"
    return (
        f"Sobre {_valor_chave(memorias, 'situacoes_desafiadoras')}, como você tem lidado com isso no dia a dia?"
        if _valor_chave(memorias, "situacoes_desafiadoras")
        else "Teve alguma situação desafiadora ou estressante hoje, e como você lidou com isso?"
    )


def _steps_no_texto(texto: str) -> set[str]:
    baixo = texto.lower()
    encontrados: set[str] = set()
    for step_id, _, palavras in STEPS_CHECKIN:
        if any(p in baixo for p in palavras):
            encontrados.add(step_id)
    return encontrados


def avaliar_checklist(
    historico: Sequence[t.Mensagem],
    mensagem_atual: str,
    memorias: Sequence[t.MemoriaPerfil] = (),
) -> ChecklistCheckin:
    """Calcula quais steps já foram cobertos e qual é o próximo passo obrigatório."""
    cobertos_set: set[str] = set()

    # 1. Palavras-chave nas falas do usuário (histórico + atual).
    for msg in historico:
        if msg.papel == "usuario":
            cobertos_set.update(_steps_no_texto(msg.texto))
    cobertos_set.update(_steps_no_texto(mensagem_atual))

    # 2. Se o assistente perguntou sobre um step e o usuário respondeu logo em seguida,
    #    marca esse step como coberto mesmo que a resposta tenha sido curta ("foi ok").
    pares = list(historico)
    for i, msg in enumerate(pares):
        if msg.papel == "assistente" and i + 1 < len(pares) and pares[i + 1].papel == "usuario":
            perguntados = _steps_no_texto(msg.texto)
            if i == 0 and not perguntados:
                perguntados = {"ocupacao"}
            cobertos_set.update(perguntados)

    if pares and pares[-1].papel == "assistente":
        perguntados = _steps_no_texto(pares[-1].texto)
        if len(pares) == 1 and not perguntados:
            perguntados = {"ocupacao"}
        cobertos_set.update(perguntados)

    cobertos = tuple(sid for sid, _, _ in STEPS_CHECKIN if sid in cobertos_set)
    pendentes = tuple(sid for sid, _, _ in STEPS_CHECKIN if sid not in cobertos_set)
    turnos_usuario = sum(1 for m in historico if m.papel == "usuario") + 1
    encerrar = (len(pendentes) == 0) or (turnos_usuario >= _MAX_TURNOS_CHECKIN)
    proximo = None if encerrar else pendentes[0]
    pergunta = None if proximo is None else pergunta_do_step(proximo, memorias)
    return ChecklistCheckin(
        cobertos=cobertos,
        pendentes=pendentes,
        proximo_step=proximo,
        pergunta_sugerida=pergunta,
        turnos_usuario=turnos_usuario,
        encerrar=encerrar,
    )


def montar_diretriz_checkin(checklist: ChecklistCheckin) -> str:
    """Gera a diretriz curta e obrigatória do turno para o system prompt."""
    cobertos_set = set(checklist.cobertos)
    linhas = ["", "## Checklist do check-in rápido (OBRIGATÓRIO)"]
    for sid, rotulo, _ in STEPS_CHECKIN:
        marca = "x" if sid in cobertos_set else " "
        linhas.append(f"- [{marca}] {rotulo}")

    linhas.append("")
    if checklist.encerrar:
        linhas.extend([
            "Ação obrigatória neste turno (ENCERRAMENTO):",
            "1. Acolha em 1 frase curta o que a pessoa acabou de dizer e agradeça pelo check-in de hoje.",
            "2. Registre `registrar_momento` se houver relato de rotina/dia e `propor_memoria_perfil` se houver novidade de perfil.",
            "3. NÃO faça nenhuma pergunta (0 pontos de interrogação). Encerre a conversa.",
        ])
    else:
        assert checklist.pergunta_sugerida is not None
        linhas.extend([
            "Ação obrigatória neste turno:",
            "1. Acolha em 1 frase curta o que a pessoa acabou de dizer (se desviou do assunto, responda em 1 frase breve e volte ao check-in).",
            "2. Chame `registrar_momento` se a fala trouxer experiência/relato do dia (mesmo curto) e `propor_memoria_perfil` se revelar novidade ou mudança no Perfil.",
            f"3. Faça APENAS 1 pergunta, sobre o próximo item pendente: \"{checklist.pergunta_sugerida}\"",
        ])
    return "\n".join(linhas)


def limitar_uma_pergunta(
    texto: str,
    encerrar: bool = False,
    proximo_step: str | None = None,
    pergunta_sugerida: str | None = None,
) -> str:
    """Garante no máximo 1 '?' por resposta (ou 0 '?' no encerramento) alinhada ao próximo step."""
    limpo = texto.strip()
    if not limpo:
        return limpo
    if encerrar:
        if "?" not in limpo:
            return limpo
        # Remove a frase interrogativa final mantendo o acolhimento.
        partes = limpo.split("?")[0]
        if "." in partes:
            mantido = partes.rsplit(".", 1)[0].strip()
            if mantido:
                return mantido + "."
        return "Obrigado por fazer seu check-in de hoje. Até a próxima."
    if limpo.count("?") > 1:
        idx = limpo.find("?")
        limpo = limpo[: idx + 1].strip()
    if proximo_step and pergunta_sugerida:
        pergunta_parte = limpo.rsplit(".", 1)[-1] if "?" in limpo else ""
        if "?" in limpo and proximo_step in _steps_no_texto(pergunta_parte):
            return limpo
        base = limpo.split("?")[0]
        if "?" in limpo and "." in base:
            acolhimento = base.rsplit(".", 1)[0].strip() + "."
        elif "?" not in limpo:
            acolhimento = limpo if limpo.endswith((".", "!")) else limpo + "."
        else:
            acolhimento = ""
        return f"{acolhimento} {pergunta_sugerida}".strip()
    return limpo
