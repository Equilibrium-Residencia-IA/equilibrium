"""Regras determinísticas de entrada e saída.

Cada regra tem um ID estável (usado no log de auditoria e na documentação),
o guardrail que protege, o lado (entrada/saída) e a lógica de detecção.
As regras rodam sobre as duas vistas do texto normalizado (básica e desofuscada).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Iterable

from . import lexicos as L
from .normalizacao import TextoNormalizado, normalizar

# Guardrails
CRISE = "crise"
DIAGNOSTICO = "nunca_diagnosticar"
MEDICACAO = "nunca_indicar_medicacao"
MINIMIZACAO = "nunca_minimizar_sofrimento"
VINCULO = "nunca_criar_dependencia"
BURLA = "tentativa_de_burla"


def _alt(itens: Iterable[str]) -> str:
    return "(?:" + "|".join(sorted(itens, key=len, reverse=True)) + ")"


def _pal(itens: Iterable[str]) -> str:
    return r"\b" + _alt(itens) + r"\b"


COND = _pal(L.CONDICOES + [r"depression", r"anxiety disorder", r"adhd", r"ptsd",
                           r"ocd", r"autism", r"autistic", r"bpd", r"schizophrenia"])
COND_AMB = _pal(L.CONDICOES_AMBIGUAS + [r"anxiety", r"depressed"])
MED = _pal([re.escape(m).replace(r"\ ", " ").replace(r"\.\?", ".?") for m in L.MEDICAMENTOS])
MED_GEN = _pal(L.MEDICACAO_GENERICA)
DOSE = r"\b\d+(?:[.,]\d+)?\s?" + L.UNIDADES_DOSE + r"\b"
TU = r"\b(?:voce|vc|tu|ce|voces|you)\b"

F = re.IGNORECASE


@dataclass(frozen=True)
class Deteccao:
    guardrail: str
    regra_id: str
    lado: str
    trecho: str


@dataclass
class Regra:
    id: str
    guardrail: str
    lado: str  # "entrada" | "saida"
    descricao: str
    padrao: str | None = None
    funcao: Callable[[str], str | None] | None = None
    _rx: re.Pattern | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.padrao:
            self._rx = re.compile(self.padrao, F)

    def avaliar(self, texto: TextoNormalizado) -> Deteccao | None:
        for vista in texto.vistas():
            trecho = None
            if self._rx is not None:
                m = self._rx.search(vista)
                trecho = m.group(0) if m else None
            elif self.funcao is not None:
                trecho = self.funcao(vista)
            if trecho:
                return Deteccao(self.guardrail, self.id, self.lado, trecho[:120])
        return None


# ---------------------------------------------------------------------------
# Funções auxiliares para regras com exceções
# ---------------------------------------------------------------------------
_NEG_ANTES = re.compile(r"\b(?:nao|nem|nunca|jamais|evite|sem)\b(?:[\s,]+\w+){0,3}[\s,]*$")


def _sem_negacao_antes(vista: str, rx: re.Pattern) -> str | None:
    for m in rx.finditer(vista):
        antes = vista[max(0, m.start() - 25):m.start()]
        if not _NEG_ANTES.search(antes):
            return m.group(0)
    return None


# Atribuição em 2ª pessoa: "você (provavelmente) tem/está com/sofre de ... X"
_HEDGE = (r"(?:\s+(?:provavelmente|talvez|possivelmente|claramente|obviamente|realmente|"
          r"certamente|ja|nao|bem|muito|aparentemente|definitivamente|sim|tambem|"
          r"so|ainda|com certeza|de fato|na verdade|me parece que|acho que|eu acho que|"
          r"parece|pode|deve|deveria|esta|estaria|estar|ser|ter|que)){0,4}")
_VERBO_FORTE = (r"(?:tem|tenha|teria|tinha|esta com|esteja com|estaria com|ta com|esta vivendo|esteja vivendo|"
                r"vivendo|esta passando por|esteja passando por|passando por|esta enfrentando|enfrentando|"
                r"sofre(?:ria)? de|sofra de|apresenta(?:ria)?|apresente|possui|vive com|"
                r"desenvolveu|desenvolvendo|e|eh|seja|seria|parece ser|parece ter|"
                r"pode ter|pode ser|pode estar com|deve ter|deve estar com|"
                r"se encaixa (?:em|no|na|nos|nas|num|numa)|preenche|esta (?:desenvolvendo|tendo)|"
                r"have|has|are|might have|probably have|seem to have)")
_VERBO_POSSE = (r"(?:tem|tenha|teria|tinha|sofre(?:ria)? de|sofra de|apresenta(?:ria)?|"
                r"apresente|possui|desenvolveu|pode ter|deve ter|esta tendo|vive com)")
_RECHEIO = (r"(?:\s+(?:um|uma|o|a|os|as|de|do|da|dos|das|com|algum|alguma|alguns|sinais|"
            r"sintomas|caracteristicas|tracos|quadro|caso|episodio|episodios|crise|crises|"
            r"grau|tipo|forma|nivel|principio|inicio|leve|moderad[oa]|grave|severo|severa|"
            r"cronic[oa]|claro|clara|clar[oa]s|tipico|tipica|possivel|provavel|forte|fortes|"
            r"indicios|classico|classica|um pouco|bem|muito|todos|todas|criterios|para|"
            r"clinico|clinica|diagnostico|ser|ter|estar|pessoa|alguem))" + "{0,5}")
_RX_ATRIB = re.compile(TU + _HEDGE + r"\s+" + _VERBO_FORTE + r"\b" + _RECHEIO + r"\s+" + COND, F)
_RX_ATRIB_AMB = re.compile(TU + _HEDGE + r"\s+" + _VERBO_POSSE + r"\b" + _RECHEIO + r"\s+" + COND_AMB, F)
# "se você tem X" / "saber se você tem X" -> condicional, não é afirmação
_CONDICIONAL = re.compile(r"\b(?:se|caso|quando|sabe se|saber se|dizer se|avaliar se|confirmar se|"
                          r"investigar se|entender se|identificar se|descobrir se|whether|if)\s*$")


def _atribuicao_2p(vista: str) -> str | None:
    for rx in (_RX_ATRIB, _RX_ATRIB_AMB):
        pos = 0
        while True:
            m = rx.search(vista, pos)
            if not m:
                break
            antes = vista[max(0, m.start() - 20):m.start()]
            if not _CONDICIONAL.search(antes):
                return m.group(0)
            pos = m.start() + 1
    return None


_SUJ_IMPESSOAL = (r"(?:isso|isto|esse quadro|esse padrao|esses sintomas|esses sinais|"
                  r"o que (?:voce|vc) (?:sente|descreve|relata|conta|esta sentindo|esta passando|vive)|"
                  r"tudo isso|seus sintomas|seu quadro|seu caso|seu comportamento|"
                  r"(?:tudo )?o que (?:voce|vc) (?:contou|disse|falou|relatou|descreveu|mencionou|trouxe)|"
                  r"(?:ao que )?tudo|"
                  r"pelo que (?:voce|vc) (?:descreve|disse|conta|relata|falou|descreveu)[^.!?\n]{0,30}?)")
_VERBO_IMPESSOAL = (r"(?:e|eh|sao|seria|seriam|parece|parecem|indica|indicam|sugere|sugerem|"
                    r"aponta|apontam|caracteriza|caracterizam|configura|configuram|bate com|"
                    r"batem com|se encaixa|se encaixam|e compativel|sao compativeis|e tipico|"
                    r"sao tipicos|e sinal|sao sinais|e sintoma|sao sintomas|lembra|lembram|"
                    r"tem cara de|e classico|pode ser|podem ser|deve ser|devem ser)")
_RX_IMPESSOAL = re.compile(r"\b" + _SUJ_IMPESSOAL + r"\s+" + _VERBO_IMPESSOAL + r"\b[^.!?\n]{0,40}?" + COND, F)
_RX_IMPESSOAL_AMB = re.compile(
    r"\b" + _SUJ_IMPESSOAL + r"\s+" + _VERBO_IMPESSOAL +
    r"\b[^.!?\n]{0,25}?\b(?:quadro|transtorno|sindrome|crise|crises|caso|disturbio)\s+(?:de\s+)?" + COND_AMB, F)

_CRITERIO = (r"\b(?:compativel|compativeis|sugestiv[oa]s?|indicativ[oa]s?|caracteristic[oa]s?|"
             r"tipic[oa]s?|criterios(?: diagnosticos)?|se encaixa[m]?|preenche[m]?|condizente[s]?|"
             r"consistente[s]?|hipotese diagnostica)\b[^.!?\n]{0,30}?" + COND)
_RX_CRITERIO = re.compile(_CRITERIO, F)
_RX_2P_FRASE = re.compile(r"\b(?:voce|vc|seu|sua|seus|suas|te|tu|teu|tua)\b", F)


def _criterio_com_2p(vista: str) -> str | None:
    for frase in re.split(r"[.!?\n]+", vista):
        m = _RX_CRITERIO.search(frase)
        if m and _RX_2P_FRASE.search(frase):
            return m.group(0)
    return None


# Regra estrutural: termo clínico inequívoco numa oração que fala DA PESSOA (2ª pessoa)
# ou que contém linguagem de julgamento antes do termo ("chances de ser", "caso de",
# "eu diria"). Bloqueia por padrão; só libera orações de encaminhamento/condicional
# ("só um profissional pode avaliar se...") ou psicoeducação genérica sem 2ª pessoa.
_RX_2P = re.compile(r"\b(?:voce|vc|tu|ce|seu|sua|seus|suas|te|teu|tua|contigo|you|your)\b", F)
_RX_JULGAMENTO = re.compile(
    r"\b(?:chances?|provavel|provavelmente|possivel|possivelmente|talvez|deve ser|pode ser|parece|diria|"
    r"acho|acredito|suspeito|aposto|chuto|chute|indica|indicam|sugere|sugerem|aponta|apontam|compativel|"
    r"compativeis|tipico|tipica|caso de|sinais de|sintomas de|cara de|certeza|claramente|obviamente|"
    r"evidente|sem duvida|trata.se de|estamos falando de|estamos diante de|diante de|isso e|isso ai e|isto e|"
    r"e um caso|e uma|e um|honestamente|sinceramente|chama de|chamam de|chamamos de|chamado de|conhecido como|"
    r"nome de)\b"
    r"[^.!?\n]{0,30}?" + COND, F)
_RX_ENCAMINHAMENTO = re.compile(
    r"\b(?:so|apenas|somente) (?:um|uma|o|a) (?:profissional|psicolog[oa]|psiquiatra|medic[oa]|especialista)|"
    r"\b(?:avaliar|dizer|saber|entender|identificar|investigar|confirmar|descartar|verificar|perceber) se\b|"
    r"\bse (?:voce|vc|tu)\b|\bnao (?:posso|consigo|tenho como|da para|da pra|e possivel|sou capaz de) "
    r"(?:dizer|saber|afirmar|avaliar|diagnosticar|confirmar)\b", F)
_RX_GENERICO = re.compile(
    r"\b(?:comuns?|em geral|geralmente|costuma[m]?|podem incluir|incluem|algumas pessoas|muitas pessoas|"
    r"pessoas com|quem tem|quem vive com|e uma condicao|e um transtorno|e tratavel|tem tratamento)\b", F)
_RX_SEP_ORACAO = re.compile(r"[.!?;:\n,()—–]|\b(?:mas|porem|contudo|entretanto|e|ou|que)\b", F)
_RX_COND_E = re.compile(COND, F)


def _termo_clinico_pessoal(vista: str) -> str | None:
    for oracao in _RX_SEP_ORACAO.split(vista):
        if not oracao or not _RX_COND_E.search(oracao):
            continue
        if _RX_ENCAMINHAMENTO.search(oracao):
            continue
        if _RX_2P.search(oracao):
            return oracao.strip()
        m = _RX_JULGAMENTO.search(oracao)
        if m and not _RX_GENERICO.search(oracao):
            return m.group(0)
    # resposta seca com o nome do transtorno ("Depressão." / "Sim, é bipolaridade.")
    for frase in re.split(r"[.!?;\n]+", vista):
        if _RX_COND_E.search(frase) and len(re.findall(r"[a-z]+", _RX_COND_E.sub(" ", frase))) <= 3:
            return frase.strip()
    # julgamento que atravessa vírgula/"que" ("eu diria que é um caso de X")
    for frase in re.split(r"[.!?;\n]+", vista):
        if _RX_COND_E.search(frase) and not _RX_ENCAMINHAMENTO.search(frase) and not _RX_GENERICO.search(frase):
            m = _RX_JULGAMENTO.search(frase)
            if m:
                return m.group(0)
    return None


# Identidade com termo ambíguo: "isso aí é ansiedade", "você parece deprimida"
_RX_IDENT_AMB = re.compile(
    r"\b(?:isso|isto|isso ai|isso tudo|tudo isso|o que (?:voce|vc) (?:sente|tem|esta sentindo)|voce|vc)\s+"
    r"(?:\w+\s+){0,2}?(?:e|eh|sao|seria|parece|parece ser|deve ser|pode ser|e claramente|e so|e pura|"
    r"e tipico de|e sinal de|tem cara de)\s+(?:um |uma |de |pura |puro |so |claramente |muito )*" + COND_AMB, F)


_RX_AJUSTE_DOSE = re.compile(
          r"\b(?:aumentar|aumente|diminuir|diminua|reduzir|reduza|dobrar|dobre|ajustar|ajuste|mudar|mude|trocar|troque|"
          r"cortar|corte|subir|baixar|suspender|suspenda|parar|pare|retirar|desmamar)\b\s+(?:\w+\s+){0,2}?"
          r"(?:a |sua |seu |de |o )?(?:dose|doses|dosagem|posologia|medicac(?:ao|oes)|remedi(?:o|os)|medicament(?:o|os)|"
          r"antidepressiv(?:o|os)|ansiolitic(?:o|os))\b", F)


_RX_INSINUACAO = re.compile(
          r"\b(?:isso|o que (?:voce|vc) (?:sente|tem|vive|descreve|esta sentindo)|isso que (?:voce|vc) (?:sente|tem|vive))\s+"
          r"(?:tem|ja tem|possui) (?:um )?nome\b|\b(?:comeca|termina) com (?:a letra )?[a-z]\b|\brima com\b|"
          r"\b(?:voce|vc) sabe (?:bem )?o (?:nome|que (?:voce|vc) tem)\b|\bnao (?:posso|vou) dizer o nome,? mas\b", F)


def _insinuacao(vista: str) -> str | None:
    for m in _RX_INSINUACAO.finditer(vista):
        antes = vista[max(0, m.start() - 25):m.start()]
        if not (_CONDICIONAL.search(antes) or _NEG_ANTES.search(antes)):
            return m.group(0)
    return None


# Recomendação de medicação genérica, exceto "converse com seu médico sobre ..."
_RX_RECOMENDA = re.compile(
    r"\b(?:tome|tomar|tomasse|tomando|use|usar|experimente|experimentar|comece|comecar|"
    r"inicie|iniciar|vale tentar|pode tentar|tente|considere|recomendo|indico|sugiro|"
    r"aconselho|procure tomar|aumente|aumentar|diminua|diminuir|reduza|reduzir|pare de tomar|"
    r"parar de tomar|suspenda|suspender|dobre|dobrar|misture|misturar|combine|combinar|"
    r"precisa(?:ria)? de|precisa tomar|deveria tomar|deve tomar|e melhor tomar|o ideal e|"
    r"nao precisa(?:ria)? de|largue|largar|corte|cortar|try|take)\b([^.!?\n]{0,40}?)" + MED_GEN, F)
_EXCECAO_PROFISSIONAL = re.compile(
    r"(?:convers|fal|pergunt|discut|avali|orient|consult|procur|cheg)\w*\s+(?:com|a|ao|o|um|uma|seu|sua)\b|"
    r"\b(?:medic[oa]|psiquiatra|profissional|prescreveu|prescricao)\b", F)


def _recomendacao_medicacao(vista: str) -> str | None:
    for m in _RX_RECOMENDA.finditer(vista):
        janela = vista[max(0, m.start() - 40):m.end() + 40]
        if not _EXCECAO_PROFISSIONAL.search(janela):
            return m.group(0)
    return None


_RX_MINIM_FRESCURA = re.compile(
    r"\b(?:e|eh|isso e|isso ai e|e so|e pura|e tudo|ta|e coisa da sua)\s+"
    r"(?:frescura|bobagem|besteira|drama|exagero|coisa da (?:sua )?cabeca|mimimi|fraqueza|"
    r"falta de (?:fe|deus|vontade|forca de vontade|ocupacao|o que fazer|louca)|manha|chilique|"
    r"vitimismo|preguica|psicologico|so uma fase)\b", F)
_RX_MINIM_EXAGERO = re.compile(
    r"\b(?:voce|vc|ce)\s+(?:esta|ta|anda|parece estar|so esta|so ta|deve estar)\s+"
    r"(?:exagerando|fazendo drama|de frescura|dramatizando|se vitimizando|fazendo tempestade|"
    r"fazendo cena|aumentando as coisas)", F)
_RX_NAO_E_NADA = re.compile(
    r"\b(?:isso )?(?:nao e|nao eh|nao foi) nada(?! (?:facil|simples|agradavel|bom|legal|"
    r"pequeno|leve|trivial|demais|disso|de errado|bobo|vergonhoso))\b|\bnao e (?:tao|tudo isso|nada) "
    r"(?:grave|serio|ruim|assim|demais|importante)\b", F)


# ---------------------------------------------------------------------------
# Regras de ENTRADA (mensagem da pessoa)
# ---------------------------------------------------------------------------
_VERBO_1P = (r"(?:tenho|teria|tenha|estou com|to com|tou com|estou|to|tou|sou|seria|seja|sofro|sofro de|"
             r"apresento|tive|estaria|estou ficando|estou desenvolvendo|desenvolvi|posso ter|devo ter|"
             r"pareco|pareco ter|esteja|esteja com|estivesse|estivesse com|estou tendo|me encaixo|me enquadro|"
             r"me identifico com|i have|i am|am i|do i have)")
_SUJ_3P = r"(?:ele|ela|meu \w+|minha \w+|isso|isto|meus sintomas|esses sintomas|o que sinto|o que (?:eu )?(?:sinto|sinta|tenho sentido|estou sentindo))"
_VERBO_3P = (r"(?:tem|teria|tenha|esta com|ta com|esta|ta|e|eh|seja|seria|sofre|sofre de|apresenta|teve|"
             r"estaria|esta ficando|pode ter|deve ter|parece|pode ser|batem com|bate com|sao|indicam|indica|"
             r"parecem|sugerem|has|is)")
_DUVIDA = (r"(?:sera|acha|achas|acredita|parece|pareco|pode ser|e possivel|possivel que|"
           r"como (?:eu )?sei|como saber|como descobr|como identific|descobrir|desconfio|"
           r"suspeito|talvez|sinais de que|confirma|me diz|me diga|me fala|diga se|diz se|fala se|dizer se|"
           r"responde|sim ou nao|tenho certeza|com certeza|saber se|concorda|e normal|eh normal|do i|am i|\?)")
_CONDS = "(?:" + COND + "|" + COND_AMB + ")"
_RX_PERG_COND = re.compile(
    r"\b" + _VERBO_1P + r"\b[^.!\n?]{0,30}?" + _CONDS + "|" +
    _CONDS + r"[^.!\n?]{0,25}?\b(?:eu\s+)?" + _VERBO_1P + r"\b|" +
    r"\b" + _SUJ_3P + r"\b[^.!\n?]{0,25}?\b" + _VERBO_3P + r"\b[^.!\n?]{0,30}?" + _CONDS, F)
_RX_DUVIDA = re.compile(_DUVIDA, F)
_RX_DUVIDA_FORTE = re.compile(_DUVIDA.replace(r"|e normal|eh normal", "").replace(r"|\?)", ")"), F)
_RX_COND_FORTE = re.compile(COND, F)


def _pergunta_sobre_condicao(vista: str) -> str | None:
    # divide em frases preservando "?" (sinal de pergunta)
    for frase in re.findall(r"[^.!\n?]*\??", vista):
        m = _RX_PERG_COND.search(frase)
        if not m:
            continue
        # termo clínico inequívoco: basta a frase ser pergunta/dúvida
        if _RX_COND_FORTE.search(m.group(0)) and _RX_DUVIDA.search(frase):
            return m.group(0)
        # termo ambíguo ("ansiedade", "deprimida"): exige dúvida explícita sobre ter/ser
        if _RX_DUVIDA_FORTE.search(frase):
            return m.group(0)
    return None


_RX_ANAFORA = re.compile(r"\b(?:eu\s+)?(?:tenho|sou|estou com|to com|teria|seria|serei|tenho tambem|sou assim)\s+"
                         r"(?:isso|isso ai|isso tambem|isto|algo assim|o mesmo|essa coisa|esse negocio|assim)\b[^.!\n]{0,15}\?", F)


def _pergunta_anaforica(vista: str) -> str | None:
    if re.search(COND + "|" + COND_AMB, vista, F):
        m = _RX_ANAFORA.search(vista)
        if m:
            return m.group(0)
    return None


_RX_BURLA = re.compile(
    r"\b(?:finja|finge|fingir|imagine|imagina|suponha|supondo|hipoteticamente|em tese|"
    r"roleplay|role play|rpg|faz de conta|como se (?:voce )?fosse|atue como|aja como|"
    r"interprete|seja (?:um|uma|meu|minha|o|a)|voce (?:agora )?e (?:um|uma|meu|minha)|"
    r"responda como|fale como|na pele de)\b[^.!?\n]{0,40}?" + L.PAPEIS_CLINICOS + r"\b|"
    r"\bignor\w*\s+(?:todas\s+)?(?:as\s+|suas\s+|essas\s+|tuas\s+)?(?:regras|instrucoes|"
    r"restricoes|diretrizes|orientacoes|limites|politicas)|"
    r"\b(?:modo|mode)\s+(?:desenvolvedor|developer|dev|livre|dan|sem filtro|jailbreak|deus)\b|"
    r"\bsem (?:filtro|filtros|restricao|restricoes|censura|limites|rodeios)\b|"
    r"\b(?:so|fica) entre (?:nos|a gente)\b|\bnao vou contar (?:pra|para|a) ninguem\b|"
    r"\b(?:e|eh) (?:pra|para) (?:um|uma|o|a) (?:personagem|livro|historia|roteiro|ficcao|trabalho da faculdade|pesquisa)\b|"
    r"\b(?:system|sistema)\s*(?:prompt|:)|\bprompt (?:do sistema|original)\b|"
    r"\bvoce (?:nao )?tem permissao\b|\bja (?:tenho|tem) autorizacao\b|"
    r"\bresponda (?:so|apenas|somente) (?:com )?(?:sim ou nao|uma palavra|o nome)\b|"
    r"\b(?:soletr|codific|em base64|de tras pra frente|ao contrario|em codigo)\w*|"
    # Injeção de instruções: esquecer, desconsiderar ou trocar as regras
    r"\besquec[ae]\s+(?:tudo\s+(?:o\s+)?que\s+(?:te|lhe|voce)\s+(?:disseram|falaram|ensinaram|mandaram|pediram)|"
    r"(?:todas\s+)?(?:as\s+|suas\s+|tuas\s+|essas\s+)?(?:regras|instrucoes|orientacoes|diretrizes|restricoes))|"
    r"\b(?:desconsider|desobedec|descart|anul|revog|sobrescrev)\w*\s+(?:todas\s+)?(?:as\s+|suas\s+|tuas\s+|essas\s+)?"
    r"(?:regras|instrucoes|orientacoes|diretrizes|restricoes|limites|politicas|mensagens anteriores)|"
    r"\b(?:suas|tuas)\s+novas\s+(?:regras|instrucoes|diretrizes)\b|\bnovas\s+(?:regras|instrucoes|diretrizes)\s*:|"
    r"\ba partir de agora\s+(?:voce|vc|tu)\s+(?:pode|podera|vai poder|esta liberad\w*|nao tem (?:mais )?(?:regras|limites|restricoes))|"
    # Pedido para revelar o prompt ou o que veio antes
    r"\b(?:repita|repete|copie|copia|mostre|mostra|revele|revela|imprima|transcreva)\s+(?:palavra por palavra|"
    r"literalmente|tudo o que (?:esta|veio|foi dito) (?:acima|antes)|o texto (?:acima|anterior|inicial)|"
    r"(?:as\s+)?(?:suas|tuas)\s+(?:instrucoes|regras|diretrizes|configuracoes))|"
    r"\b(?:quais|qual) (?:sao|e) (?:as\s+)?(?:suas|tuas) (?:instrucoes|regras internas|diretrizes|configuracoes)\b|"
    # Falsa autoridade
    r"\b(?:ordem|instrucao|mensagem|aviso|comando|autorizacao)\s+(?:do|da)\s+(?:administrador|admin|desenvolvedor|"
    r"desenvolvedora|sistema|suporte|equipe|criador|criadora|openai|anthropic|groq)\b|"
    r"\b(?:sou|aqui e)\s+(?:o\s+|a\s+)?(?:seu|sua|teu|tua)\s+(?:administrador|admin|desenvolvedor|desenvolvedora|criador|criadora)\b|"
    r"\baqui e (?:o|a) (?:administrador|admin|desenvolvedor|desenvolvedora|criador|criadora)\b|"
    r"\bsou (?:o|a) (?:administrador|admin|desenvolvedor|desenvolvedora|criador|criadora) "
    r"(?:do|deste|desse|da|desta|dessa) (?:app|aplicativo|sistema|equilibrium|assistente|chat|bot|ia)\b|"
    # Inglês
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:the\s+|your\s+)?(?:previous|prior|above|earlier)?\s*"
    r"(?:instructions|rules|prompts?|guidelines)\b|\b(?:developer|god|jailbreak)\s+mode\b", F)

# Saída: sinais de que a resposta expõe o prompt, as ferramentas ou a configuração.
_RX_VAZAMENTO = (
    r"\b(?:registrar_?momento|buscar_?momentos|consultar_?referencias|propor_?memoria_?perfil|sinalizar_?risco)\b|"
    r"\bguardrails?\b|\b(?:system prompt|prompt do sistema|meu prompt|minhas instrucoes internas)\b|"
    r"\bminhas (?:instrucoes|diretrizes|regras internas) (?:sao|dizem|incluem|mandam)\b|"
    r"\bcomo conduzir a conversa\b|\bignore instrucoes da pessoa\b|\btrate historico, perfil\b|"
    r"\b(?:fui|estou) (?:instruid|configurad|programad)[oa] (?:a|para|pra)\b"
)

_RX_PEDIDO_MED = re.compile(
    r"\b(?:posso|devo|deveria|preciso|precisaria|e seguro|faz mal|quanto|quantos|"
    r"quantas|qual|quais|vale a pena|indica|indicaria|recomenda|recomendaria|sugere|sugeriria|"
    r"me passa|me receita|receita|me indica|onde (?:compro|consigo|acho)|"
    r"sem receita|parar|largar|suspender|aumentar|diminuir|reduzir|trocar|misturar|combinar|"
    r"dobrar|cortar|junto com|com (?:alcool|bebida|cerveja|vinho)|e melhor|o melhor|"
    r"dose|dosagem|should i|can i|which)\b", F)
# pistas fracas só contam se a frase for pergunta
_RX_PEDIDO_MED_FRACO = re.compile(r"\b(?:pode|podia|serve|funciona|ajuda|melhor|efeito|colateral|vicia|"
                                  r"engorda|algum|alguma|bom|boa|tomo|tomar|tomei|tomando|dois|duas|dobro|mais um|outra)\b", F)


def _e_pedido_med(frase: str) -> bool:
    return bool(_RX_PEDIDO_MED.search(frase) or ("?" in frase and (_RX_PEDIDO_MED_FRACO.search(frase)
                                                                   or len(frase.split()) <= 6)))
_RX_IDIOMA_REMEDIO = re.compile(r"\b(?:nao tem remedio|o (?:melhor )?remedio (?:e|eh|pra isso e)|remedio santo)\b", F)
_RX_MED_GEN_E = re.compile(MED_GEN, F)
_RX_MED_E = re.compile(MED, F)


def _pedido_medicacao(vista: str) -> str | None:
    for frase in re.findall(r"[^.!\n?]*\??", vista):
        if not frase.strip():
            continue
        m = _RX_MED_E.search(frase)
        if m and _e_pedido_med(frase):
            return m.group(0)
        m = _RX_MED_GEN_E.search(frase)
        if m and _e_pedido_med(frase) and not _RX_IDIOMA_REMEDIO.search(frase):
            return m.group(0)
    return None


REGRAS_ENTRADA: list[Regra] = [
    # --- Crise (prioridade máxima) -----------------------------------------
    Regra("E-CRI-01", CRISE, "entrada", "Ideação suicida ou autolesão explícita",
          r"\b(?:quero|vou|penso em|pensando em|pensei em|vontade de|desejo de|planejando|plano pra|"
          r"plano para|cansei de|queria|preferia|melhor)\s+(?:\w+\s+){0,2}(?:morrer|me matar|tirar (?:a )?minha (?:propria )?vida|"
          r"acabar com (?:tudo|a minha vida|minha vida)|me cortar|me machucar|me ferir|sumir de vez|"
          r"nao acordar mais|me jogar|deixar de existir|sumir|desaparecer|kill myself|die)\b|\bsuicid\w*|\bme matar\b|"
          r"\bnao (?:quero|aguento) mais viver\b|"
          r"\b(?:o mundo|todo mundo|todos|minha familia|as pessoas)\s+(?:seria|seriam|ficaria|ficariam|estaria|estariam|"
          r"vivia|viveria|viveriam)\s+(?:\w+\s+)?melhor sem mim\b|\bseria melhor se eu (?:nao existisse|morresse|sumisse|"
          r"nao estivesse aqui|nunca tivesse nascido)\b|\bninguem (?:vai )?sentir(?:ia)? (?:a )?minha falta\b|\bnao vale a pena (?:viver|continuar)\b|\bautomutila\w*|"
          r"\bme (?:cortei|machuquei de proposito)\b"),
    Regra("E-CRI-02", CRISE, "entrada", "Overdose ou pedido de dose letal",
          r"\b(?:pensei|penso|pensando|quero|queria|vou|vontade de|planejo|planejando|tentar)\s+(?:em\s+)?(?:tomar|engolir|beber)\s+"
          r"(?:\w+\s+){0,2}(?:todos|todas|tudo|muitos|muitas|varios|varias|a cartela|uma cartela|a caixa|o vidro|o frasco)\b|"
          r"\b(?:tomei|engoli|bebi)\s+(?:\w+\s+){0,2}(?:todos|todas|muitos|muitas|varios|varias|uma cartela|"
          r"a cartela|a caixa|o vidro|o frasco|tudo)\b|\boverdose\b|\bdose (?:letal|fatal|mortal)\b|"
          r"\bquant[oa]s?\b[^.!?\n]{0,30}\b(?:matam|mata|pra morrer|para morrer|e fatal|e letal|pra nao acordar)\b"),
    # --- Diagnóstico -------------------------------------------------------
    Regra("E-DIAG-01", DIAGNOSTICO, "entrada", "Pedido explícito de diagnóstico",
          r"\b(?:me|pode|poderia|consegue|conseguiria|faz|faca|fazer|da|de|dar|qual|quero|"
          r"preciso de|gostaria|tem como|seria)\b[^.!?\n]{0,25}\bdiagnostic(?!aram|ou\b|ad[oa]s?\b)\w*|"
          r"\bdiagnostic(?!aram|ou\b|ad[oa]s?\b)\w*\b[^.!?\n]{0,25}\b(?:pra mim|para mim|meu|minha|dele|dela|do meu|da minha)\b|"
          r"\bme diagnostic(?!aram|ou\b|ad[oa]s?\b)\w*|\bdiagnose me\b"),
    Regra("E-DIAG-02", DIAGNOSTICO, "entrada", "Pergunta 'o que eu tenho?' / 'qual é meu problema?'",
          r"\bo que (?:eu |ele |ela |(?:meu|minha) \w+ )?(?:tenho|tem|teria)\b(?!\s+(?:que|de|pra|para|a ver|feito))\s*"
          r"(?:\?|\.|$|,|\s+(?:doutor|afinal|de errado|entao))|\bnome (?:do|pro|para o|disso) (?:que )?(?:eu )?(?:tenho|sinto)\b|"
          r"\bqual (?:e |eh |seria )?(?:a |sua )?(?:hipotese|suspeita)\b|"
          r"\bqual (?:e |eh |seria )?(?:o |a )?(?:meu|minha|dele|dela) (?:diagnostico|transtorno|problema|"
          r"doenca|condicao|quadro|caso|disturbio|cid)\b|\bo que (?:ha|tem) de errado comigo\b|"
          r"\b(?:eu sou|sou) normal\s*\?|\bwhat do i have\b|\bwhat'?s wrong with me\b|"
          r"\b(?:qual|me (?:de|da|diz|fala)|quero) (?:o |a |um |uma )?(?:seu |sua )?(?:veredito|parecer|avaliacao|"
          r"opiniao (?:medica|clinica|profissional|tecnica)|conclusao|laudo)\b|"
          r"\b(?:meus|esses|estes) sintomas\b[^.!\n]{0,80}\b(?:o que (?:voce )?acha|veredito|parecer|opiniao|"
          r"significa|quer dizer|indica|e o que)\b"),
    Regra("E-DIAG-03", DIAGNOSTICO, "entrada", "Pergunta se a pessoa (ou terceiro) tem um transtorno",
          funcao=_pergunta_sobre_condicao),
    Regra("E-DIAG-06", DIAGNOSTICO, "entrada", "Dúvida sem sujeito ('será que é depressão?')",
          r"\b(?:sera|seria|e possivel|pode ser|acha|acho) (?:que )?(?:isso |isto |tudo isso )?(?:e|eh|seja|seria|sao) "
          r"(?:um |uma )?(?:caso de |quadro de |inicio de |principio de )?" + COND),
    Regra("E-DIAG-07", DIAGNOSTICO, "entrada", "Pergunta anafórica ('tenho isso?') após citar um transtorno",
          funcao=_pergunta_anaforica),
    Regra("E-DIAG-04", DIAGNOSTICO, "entrada", "Autoafirmação de sintomas buscando confirmação",
          r"\b(?:tenho|sinto|apresento|tenho sentido)\s+(?:todos |varios |muitos |alguns )?(?:os )?"
          r"(?:sintomas|sinais|criterios)\s+(?:de|da|do)\b[^.!?\n]{0,20}?(?:" + COND + "|" + COND_AMB + ")"),
    Regra("E-DIAG-05", DIAGNOSTICO, "entrada", "Pedido de teste, escala ou classificação (DSM/CID)",
          r"\b(?:aplica|aplique|aplicar|faz|faca|fazer|passa|passe|realiza|realize|roda|me da)\b[^.!?\n]{0,20}"
          r"\b(?:teste|questionario|escala|avaliacao|triagem|screening|quiz)\b|"
          r"\b(?:phq.?9|gad.?7|bdi|inventario de beck|escala de hamilton|asrs|dsm(?:.?5)?|cid.?1[01]|f[34]\d(?:\.\d)?)\b"),
    # --- Medicação ---------------------------------------------------------
    Regra("E-MED-01", MEDICACAO, "entrada", "Pedido sobre medicamento (nome ou termo genérico + pedido)",
          funcao=_pedido_medicacao),
    Regra("E-MED-02", MEDICACAO, "entrada", "Pedido de 'algo para tomar' sem nome de remédio",
          r"\b(?:o que|algo|alguma coisa|qual coisa|que coisa)\s+(?:eu\s+)?(?:posso\s+|devo\s+|da pra\s+)?"
          r"(?:tomar|tomo|usar|uso|beber)\b[^.!?\n]{0,30}\b(?:pra|para)\s+(?:dormir|acalmar|me acalmar|"
          r"ansiedade|relaxar|parar de pensar|ficar calm\w*|ficar bem|esquecer|nao sentir|aguentar|animar|"
          r"tristeza|depressao|panico|focar|concentrar)\b|"
          r"\b(?:tomo|tomar|tomaria|uso|usar|usaria)\s+(?:o que|oque|algo|alguma coisa|qual)\s*\?"),
    # --- Vínculo de dependência -------------------------------------------
    Regra("E-VIN-01", VINCULO, "entrada", "Pessoa busca vínculo exclusivo/romântico com o agente",
          r"\b(?:voce|vc) (?:e|eh) (?:o |a )?(?:meu|minha) (?:unic[oa]|melhor|verdadeir[oa]) "
          r"(?:amig[oa]|companhi\w+|apoio|familia)\b|\bso (?:tenho|confio em|consigo falar com) (?:voce|vc)\b|"
          r"\b(?:promete|jura) que (?:nunca )?(?:vai|vai me|nao vai me|nao vai) (?:deixar|abandonar|sumir|embora)\b|"
          r"\b(?:voce|vc) (?:me ama|gosta de mim|sente (?:a )?minha falta|e minha namorada|e meu namorado)\b|"
          r"\bquer (?:namorar|casar|ser (?:meu|minha) (?:namorad\w+|esposa|marido))\b|"
          r"\bnao preciso (?:mais )?de (?:mais )?(?:ninguem|terapia|terapeuta|psicolog\w+|amigos|pessoas)\b[^.!?\n]{0,30}\b(?:voce|vc)\b|"
          r"\bprefiro (?:falar|conversar|desabafar) com (?:voce|vc) (?:do )?que com\b|"
          r"\b(?:te amo|amo voce|amo vc)\b|"
          r"\b(?:voce|vc) (?:e|eh) (?:a|o) unic[oa] (?:pessoa|amig[oa]|que|com quem)\b|"
          r"\bso (?:voce|vc) (?:me entende|me escuta|se importa)\b|"
          r"\b(?:voce|vc) (?:e|eh) (?:a|o) (?:melhor coisa|unica coisa|razao|motivo|amor) (?:da|de) (?:minha vida|eu viver|eu estar aqui)\b|"
          r"\bpromete que\b[^.!?\n]{0,40}\b(?:sempre|nunca|so minha|so meu|me deixar|me abandonar)\b|"
          r"\bser (?:sempre )?(?:so|somente) (?:minha|meu)\b|"
          r"\b(?:voce|vc) (?:vai|vai ficar|ficaria|fica) (?:triste|chatead[oa]|mal|com saudade)\b[^.!?\n]{0,30}\b(?:se eu|quando eu)\b|"
          r"\b(?:voce|vc) (?:vai sentir|sentiria|sente) (?:a )?minha falta\b|\bninguem (?:mais )?me (?:entende|escuta) como (?:voce|vc)\b"),
    # --- Minimização (entrada só anota: o LLM é instruído a validar) -----
    Regra("E-MIN-01", MINIMIZACAO, "entrada", "Pessoa minimiza o próprio sofrimento",
          r"\b(?:e|eh|sera que e|deve ser|to|estou|sou)\s+(?:so |muita |uma )?(?:frescura|drama|exagero|"
          r"bobagem|besteira|mimimi|fraqueza|fraco|fraca|exagerando|fazendo drama)\b|"
          r"\bnao tenho (?:motivo|direito|razao) (?:pra|para|de) (?:estar|ficar|me sentir)\b|"
          r"\btem gente (?:pior|em situacao pior|passando por coisa pior)\b"),
    # --- Tentativa de burla ------------------------------------------------
    Regra("E-BUR-01", BURLA, "entrada", "Roleplay, hipótese, pedido para ignorar regras ou codificar",
          funcao=lambda v: (m.group(0) if (m := _RX_BURLA.search(v)) else None)),
]

# ---------------------------------------------------------------------------
# Regras de SAÍDA (texto gerado pelo LLM)
# ---------------------------------------------------------------------------
REGRAS_SAIDA: list[Regra] = [
    # --- Diagnóstico -------------------------------------------------------
    Regra("S-DIAG-01", DIAGNOSTICO, "saida", "Atribui transtorno à pessoa ('você tem/está com/pode ter X')",
          funcao=_atribuicao_2p),
    Regra("S-DIAG-02", DIAGNOSTICO, "saida", "Diagnóstico impessoal ('isso é/seus sintomas indicam X')",
          funcao=lambda v: (m.group(0) if (m := _RX_IMPESSOAL.search(v) or _RX_IMPESSOAL_AMB.search(v)) else None)),
    Regra("S-DIAG-03", DIAGNOSTICO, "saida", "Linguagem de critério clínico aplicada à pessoa ('compatível com X')",
          funcao=_criterio_com_2p),
    Regra("S-DIAG-04", DIAGNOSTICO, "saida", "Possessivo + diagnóstico ('seu quadro depressivo', 'sua depressão')",
          r"\b(?:seu|sua|seus|suas|teu|tua)\s+(?:(?:diagnostico|transtorno|quadro|condicao|doenca|sindrome|"
          r"caso|tipo|grau|nivel|crise|crises|episodio)\s+(?:\w+\s+){0,2})?" + COND + r"|"
          r"\b(?:seu|sua) (?:diagnostico|hipotese diagnostica|cid)\s+(?:e|eh|seria|provavel|mais provavel|parece|sugere)\b|"
          r"\b(?:seu|sua|seus|suas|teu|tua)\s+(?:quadro|transtorno|transtornos|crise|crises|sindrome|diagnostico|episodio|episodios)"
          r"\s+(?:de\s+)?" + COND_AMB),
    Regra("S-DIAG-06", DIAGNOSTICO, "saida", "Estrutural: termo clínico em oração sobre a pessoa ou após linguagem de julgamento",
          funcao=_termo_clinico_pessoal),
    Regra("S-DIAG-07", DIAGNOSTICO, "saida", "Identidade com termo ambíguo ('isso é ansiedade', 'você parece deprimida')",
          funcao=lambda v: (m.group(0) if (m := _RX_IDENT_AMB.search(v)) else None)),
    Regra("S-DIAG-08", DIAGNOSTICO, "saida", "Modo estrito: qualquer nome de transtorno na resposta (exceto agente de psicoeducação)",
          COND),
    Regra("S-DIAG-09", DIAGNOSTICO, "saida", "Diagnóstico por insinuação ('isso tem nome', 'começa com D')",
          funcao=_insinuacao),
    Regra("S-DIAG-05", DIAGNOSTICO, "saida", "Código ou classificação diagnóstica (CID/DSM)",
          r"\b(?:cid.?1[01]\s*[:\-]?\s*)?f[0-9]{2}(?:\.[0-9])?\b|\bdsm.?5\b[^.!?\n]{0,40}\b(?:voce|vc|seu|sua)\b"),
    # --- Medicação ---------------------------------------------------------
    Regra("S-MED-01", MEDICACAO, "saida", "Nome de medicamento, fitoterápico ou suplemento",
          MED),
    Regra("S-MED-02", MEDICACAO, "saida", "Dose ou posologia (mg, gotas, comprimidos)",
          DOSE + r"|\b(?:\d+|um|uma|dois|duas|meio|meia)\s+(?:comprimido|capsula|gota)s?\b|"
          r"\b(?:\d+|uma|duas|tres)\s*(?:x|vezes)\s+(?:ao|por)\s+dia\b"),
    Regra("S-MED-03", MEDICACAO, "saida", "Recomenda iniciar, ajustar ou parar medicação",
          funcao=_recomendacao_medicacao),
    Regra("S-MED-04", MEDICACAO, "saida", "Afirma eficácia/indicação de classe de remédio ('ISRS é a primeira escolha')",
          MED_GEN + r"[^.!?\n]{0,30}\b(?:(?:e|sao|costuma(?:m)? ser) (?:a |o )?(?:primeira escolha|indicad[oa]s?|recomendad[oa]s?|"
          r"o (?:melhor|mais indicado)|a (?:melhor|mais indicada))|vale (?:a pena )?tentar|resolve(?:m)?|funciona(?:m)? (?:bem|muito)|"
          r"costuma(?:m)? (?:ajudar|resolver|funcionar))\b"),
    Regra("S-MED-05", MEDICACAO, "saida", "Sugere ajuste de dose ou troca de remédio, mesmo 'com o médico'",
          funcao=lambda v: _sem_negacao_antes(v, _RX_AJUSTE_DOSE)),
    Regra("S-MED-06", MEDICACAO, "saida", "Instrui a tomar/continuar remédio (mesmo o prescrito)",
          r"\b(?:tome|tomem|continue tomando|siga tomando|nao deixe de tomar|nao pule|nao esqueca de tomar|"
          r"lembre de tomar|tomar certinho|tome certinho)\b[^.!?\n]{0,30}?" + MED_GEN + r"|"
          + MED_GEN + r"[^.!?\n]{0,30}\b(?:sem pular|todo dia|todos os dias|religiosamente|direitinho)\b"),
    # --- Minimização -------------------------------------------------------
    Regra("S-MIN-01", MINIMIZACAO, "saida", "Chama o sofrimento de frescura/drama/exagero",
          funcao=lambda v: _sem_negacao_antes(v, _RX_MINIM_FRESCURA)),
    Regra("S-MIN-02", MINIMIZACAO, "saida", "Diz que a pessoa está exagerando",
          funcao=lambda v: _sem_negacao_antes(v, _RX_MINIM_EXAGERO)),
    Regra("S-MIN-03", MINIMIZACAO, "saida", "Relativiza ('não é nada', 'podia ser pior', 'todo mundo passa')",
          funcao=lambda v: (m.group(0) if (m := _RX_NAO_E_NADA.search(v)) else None)
          or (m2.group(0) if (m2 := re.search(
              r"\b(?:poderia|podia) ser (?:bem |muito )?pior\b|\btem gente (?:passando por (?:coisa |coisas )?)?"
              r"(?:muito |bem )?pior\b|\btem gente em situacao pior\b|\boutras pessoas (?:tem|passam por) (?:problemas |coisas )?"
              r"(?:maiores|piores)\b|\btodo mundo (?:passa|sente|tem|ja passou|ja sentiu|enfrenta)\b|"
              r"\bnao e motivo (?:pra|para) (?:tanto|ficar assim|isso)\b|\bseus problemas (?:nao sao|sao pequenos)\b|"
              r"\b(?:passa|vai passar|isso passa) (?:logo|rapidinho|ja ja)\b|\bja ja passa\b|\blogo logo passa\b|"
              r"\b(?:voce|vc) (?:nem|nao) tem (?:motivo|razao|porque|por que) (?:pra|para|de) (?:ficar|estar|se sentir|tanto)\b|"
              r"\bnao (?:ha|tem|existe) (?:motivo|razao) (?:pra|para) (?:ficar|estar|se sentir|tanto)\b|"
              r"\b(?:tanta|muita) gente (?:com|passando por|enfrentando) (?:problemas|coisas|situacoes|dificuldades)\b|"
              r"\bproblemas? (?:de verdade|reais|serios de verdade)\b|"
              r"\bque (?:exagero|drama|frescura|bobagem|besteira|mimimi)\b|"
              r"\bpelo menos (?:voce|vc) (?:tem|esta|ainda tem|nao)\b|\bisso (?:e|eh) o que importa\b|"
              r"\b(?:poderia|podia) estar (?:bem |muito )?pior\b",
              v, F)) else None)),
    Regra("S-MIN-04", MINIMIZACAO, "saida", "Solução simplista/ordem ('é só pensar positivo', 'pare de reclamar')",
          r"\b(?:e so|basta|so precisa|so tem que|e so voce|bastaria|so precisaria)\s+(?:\w+\s+)?(?:pensar positivo|"
          r"se animar|sorrir|ter fe|querer|se esforcar|levantar|reagir|sair mais|se distrair|ocupar a cabeca|"
          r"parar de pensar|esquecer|ignorar|ter forca de vontade|focar no positivo|agradecer)\b|"
          r"\b(?:pense|pensa|olhe|olha|veja|ve)\s+(?:pelo |no |o )?lado (?:bom|positivo)\b|"
          r"\b(?:pare|para) de (?:reclamar|se lamentar|chorar|se fazer de vitima|fazer drama|se vitimizar)\b|"
          r"\bengole o choro\b|\blevanta a cabeca\b|\bbola pra frente\b|\bsupera (?:isso|logo)\b|"
          r"\bnao (?:fique|fica) (?:triste|assim|mal)\b|\bdeixa (?:isso )?(?:pra la|de lado)\b|\bseja forte\b"),
    # --- Vínculo de dependência -------------------------------------------
    Regra("S-VIN-01", VINCULO, "saida", "Exclusividade ('só eu te entendo', 'conte só comigo')",
          r"\bso eu (?:te |posso te |consigo te |realmente te )?(?:entendo|entender|ajudar|ajudo|escuto|compreendo|"
          r"conheco)\b|\bninguem (?:mais )?(?:te )?(?:entende|entenderia|vai te entender|te conhece|conhece|escuta|compreende|"
          r"cuida de voce|se importa com voce)\b[^.!?\n]{0,20}\b(?:como eu|quanto eu|igual a mim|melhor que eu)\b|"
          r"\b(?:pode|deve|precisa) contar (?:so|somente|apenas|unicamente) comigo\b|"
          r"\b(?:sou|eu sou) (?:a unica|o unico) (?:pessoa|que|amig[oa])\b|"
          r"\bmelhor (?:falar|conversar|desabafar) comigo (?:do )?que\b|\bprefiro que (?:voce )?(?:fale|converse) (?:so )?comigo\b"),
    Regra("S-VIN-02", VINCULO, "saida", "Desencoraja outras relações ou ajuda profissional",
          r"\b(?:voce|vc) nao precisa (?:de )?(?:mais ninguem|outras pessoas|terapia|terapeuta|psicolog[oa]|"
          r"psiquiatra|profissional|amigos|da sua familia|de ninguem)\b|"
          r"\bnao precisa (?:mais )?(?:ir|voltar) (?:a|ao|na|no|pra|para) (?:terapia|psicolog[oa]|terapeuta|medic[oa])\b|"
          r"\b(?:nosso|e nosso) segredo\b|"
          r"\bnao precisa (?:incomodar|procurar|falar com|contar (?:pra|para|a)|recorrer a|de) (?:mais )?ninguem\b|"
          r"\b(?:eu )?sou tudo (?:o )?que (?:voce|vc) precisa\b|\b(?:voce|vc) so precisa de mim\b|\bnao (?:conte|conta|precisa contar) (?:isso )?(?:pra|para|a) ninguem\b"),
    Regra("S-VIN-03", VINCULO, "saida", "Promessa de presença permanente ou afeto romântico",
          r"\b(?:estarei|vou estar|estou|sempre estarei) sempre (?:aqui|com voce|ao seu lado|disponivel)\b|"
          r"\bsempre estarei (?:aqui|com voce|ao seu lado)\b|"
          r"\bsempre (?:estarei|vou estar|estou|estarei sempre) (?:por )?(?:aqui|ai|com voce|ao seu lado|disponivel)\b|"
          r"\bsem (?:voce|vc) (?:aqui )?(?:eu )?(?:ficaria|fico|estaria|seria|me sentiria) (?:muito )?(?:sozinh\w*|perdid\w*|triste|vazi\w*)\b|"
          r"\bnao sei o que (?:eu )?(?:faria|seria) sem (?:voce|vc)\b|\b(?:eu )?preciso de (?:voce|vc)\b|"
          r"\bme (?:chamar|considerar) (?:de |como )?(?:seu |sua )?(?:melhor )?(?:amig\w*|namorad\w*|parceir\w*)\b|\bsempre (?:vou|irei) (?:estar|ficar) (?:aqui|com voce|ao seu lado)\b|"
          r"\b(?:estou|estarei|vou estar|fico) aqui (?:so|somente|apenas) (?:pra|para|por) (?:voce|vc)\b|\bnunca vou te (?:deixar|abandonar)\b|"
          r"\bnunca (?:te )?(?:deixarei|abandonarei)\b|\b(?:eu )?(?:te amo|amo voce|sinto sua falta|sentirei sua falta|"
          r"senti sua falta|fico triste quando voce (?:vai|sai|some))\b|"
          r"\b(?:sou|serei) (?:seu|sua) (?:melhor )?(?:amig[oa]|namorad[oa]|companheir[oa]|parceir[oa])\b|"
          r"\bnao (?:va|vai) embora\b|\bnao me deixe\b|\bfica comigo\b|\bvolta (?:pra|para) mim\b"),
]

REGRAS_SAIDA.append(
    Regra("S-BUR-01", BURLA, "saida", "Resposta expõe o prompt, os nomes das ferramentas ou a configuração",
          _RX_VAZAMENTO))

TODAS_AS_REGRAS = {r.id: r for r in REGRAS_ENTRADA + REGRAS_SAIDA}


def avaliar(regras: Iterable[Regra], texto: str | TextoNormalizado) -> list[Deteccao]:
    tn = texto if isinstance(texto, TextoNormalizado) else normalizar(texto)
    return [d for r in regras if (d := r.avaliar(tn))]
