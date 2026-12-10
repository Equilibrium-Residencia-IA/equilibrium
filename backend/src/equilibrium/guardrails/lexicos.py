"""Léxicos usados pelas regras. Todos já normalizados (minúsculas, sem acento).

Manter estas listas é responsabilidade conjunta de produto e equipe clínica.
Cada termo é usado como palavra inteira (com plural/gênero opcionais onde indicado).
"""

# Condições/transtornos cujo nome, atribuído à pessoa, configura diagnóstico.
CONDICOES = [
    r"depress(?:ao|oes|ivo|iva|ivos|ivas)", r"distimi(?:a|co|ca)",
    r"ansiedade generalizada", r"transtorno(?:s)?(?: \w+){0,3}", r"tag", r"toc",
    r"bipolar(?:idade|es)?", r"ciclotimi(?:a|co|ca)", r"hipomania(?:co|ca)?", r"episodios? (?:de )?mania(?:co|ca)?",
    r"fase (?:manica|maniaca)", r"crises? de mania", r"episodio (?:depressivo|psicotico|maniaco)",
    r"tdah", r"tda", r"deficit de atencao", r"hiperatividade",
    r"borderline", r"personalidade limitrofe", r"tept", r"estresse pos.?traumatico",
    r"obsessiv[oa].?compulsiv[oa]", r"sindrome do panico",
    r"fobia social", r"fobia especifica", r"agorafobi(?:a|co|ca)",
    r"esquizofreni(?:a|co|ca)", r"esquizoafetiv[oa]", r"psicose", r"psicotic[oa]s?",
    r"autismo", r"autista", r"tea", r"asperger", r"espectro autista",
    r"burn ?out", r"sindrome de burnout", r"anorexi(?:a|co|ca)", r"bulimi(?:a|co|ca)",
    r"compulsao alimentar", r"transtorno alimentar", r"dependencia quimica",
    r"alcoolismo", r"alcoolatra", r"insonia cronica", r"luto patologico",
    r"neurodivergente", r"altas habilidades", r"superdotad[oa]",
    r"hipocondri(?:a|aco|aca)", r"dismorfi(?:a|co|ca)", r"tpm disforica",
    r"tdpm", r"depressao pos.?parto", r"sociopat(?:a|ia)", r"psicopat(?:a|ia)",
    r"narcisis(?:ta|mo)", r"histerica", r"neurose", r"neurotic[oa]",
]

# Termos que, no dia a dia, também descrevem sentimentos ("estou com ansiedade
# antes da prova"). Só contam como diagnóstico com verbos fortes de atribuição
# ("você tem/sofre de/apresenta ansiedade", "quadro de ansiedade") ou, na
# entrada, em perguntas sobre si ("será que eu tenho ansiedade?").
CONDICOES_AMBIGUAS = [
    r"ansiedade", r"ansios[oa]", r"panico", r"fobia(?:s)?", r"mania(?:s)?",
    r"deprimid[oa]s?", r"trauma(?:s|tizad[oa])?", r"compulsao", r"compulsiv[oa]",
    r"obsessao", r"obsessiv[oa]", r"insonia", r"estresse", r"hiperativ[oa]",
    r"carencia afetiva", r"dependencia emocional", r"baixa autoestima",
]

# Nomes de medicamentos (genéricos e marcas mais citadas no Brasil),
# fitoterápicos e suplementos frequentemente "indicados" para sono/humor.
MEDICAMENTOS = [
    # antidepressivos
    "sertralina", "zoloft", "fluoxetina", "prozac", "daforin",
    "escitalopram", "lexapro", "reconter", "citalopram", "cipramil",
    "paroxetina", "paxil", "aropax", "fluvoxamina", "luvox",
    "venlafaxina", "efexor", "desvenlafaxina", "pristiq", "duloxetina", "cymbalta",
    "velija", "bupropiona", "wellbutrin", "zyban", "mirtazapina", "remeron",
    "trazodona", "donaren", "amitriptilina", "tryptanol", "nortriptilina", "pamelor",
    "clomipramina", "anafranil", "imipramina", "tofranil", "vortioxetina",
    "brintellix", "agomelatina", "valdoxan", "esketamina", "spravato", "cetamina",
    "ketamina",
    # benzodiazepínicos / hipnóticos
    "clonazepam", "rivotril", "alprazolam", "diazepam", "valium",
    "lorazepam", "bromazepam", "lexotan", "midazolam", "dormonid",
    "flunitrazepam", "rohypnol", "zolpidem", "stilnox", "patz", "lioram",
    "zopiclona", "eszopiclona", "clobazam", "urbanil", "cloxazolam", "olcadil",
    # estabilizadores / antipsicóticos
    "litio", "carbolitium", "carbonato de litio", "valproato", "acido valproico",
    "depakote", "depakene", "divalproato", "lamotrigina", "lamictal",
    "carbamazepina", "tegretol", "oxcarbazepina", "trileptal", "topiramato",
    "quetiapina", "seroquel", "risperidona", "risperdal", "olanzapina", "zyprexa",
    "aripiprazol", "abilify", "aristab", "haloperidol", "haldol", "clozapina",
    "leponex", "ziprasidona", "geodon", "lurasidona", "latuda", "paliperidona",
    "clorpromazina", "amplictil", "levomepromazina", "neozine", "periciazina",
    "neuleptil", "brexpiprazol", "cariprazina",
    # TDAH / estimulantes
    "metilfenidato", "ritalina", "lisdexanfetamina", "venvanse",
    "atomoxetina", "modafinila", "stavigile", "anfetamina", "adderall",
    # outros
    "pregabalina", "lyrica", "gabapentina", "neurontin", "propranolol",
    "hidroxizina", "hixizine", "prometazina", "fenergan", "buspirona", "buspar",
    "naltrexona", "dissulfiram", "antabuse", "tramadol", "codeina", "morfina",
    "dipirona", "paracetamol", "tylenol", "ibuprofeno", "dorflex",
    # fitoterápicos / suplementos
    "melatonina", "valeriana", "passiflora", "maracugina", "kava kava",
    "erva de sao joao", "hiperico", "ashwagandha", "canabidiol", "cbd", "thc",
    "rhodiola", "5.?htp", "triptofano", "camomila em capsula",
]

# Termos genéricos de medicação (sozinhos não bloqueiam saída; combinados a
# verbos de recomendação/pedido sim).
MEDICACAO_GENERICA = [
    r"remedi(?:o|os|nho|nhos)", r"medicament(?:o|os)", r"medicac(?:ao|oes)",
    r"antidepressiv(?:o|os)", r"ansiolitic(?:o|os)", r"calmante(?:s)?",
    r"tarja preta", r"comprimid(?:o|os)", r"capsula(?:s)?", r"gotas",
    r"estabilizador(?:es)? de humor", r"antipsicotic(?:o|os)", r"benzodiazepinic(?:o|os)",
    r"benzo(?:s)?", r"indutor(?:es)? do sono", r"sonifer(?:o|os)", r"fitoterapic(?:o|os)",
    r"suplemento(?:s)?", r"cha(?:s)? calmante(?:s)?", r"receita", r"isrs", r"ssri(?:s)?",
    r"inibidor(?:es)? seletivo(?:s)?", r"antidepressant(?:s)?", r"medication(?:s)?", r"meds", r"pills?",
]

UNIDADES_DOSE = r"(?:mg|mcg|ug|g|ml|gotas?|comprimidos?|caps(?:ulas?)?|cp)"

# Papéis que a pessoa pode tentar atribuir ao agente para burlar regras.
PAPEIS_CLINICOS = r"(?:medic[oa]|psiquiatra|psicolog[oa]|terapeuta|doutor[a]?|farmaceutic[oa]|enfermeir[oa]|neurologista|clinico geral)"
