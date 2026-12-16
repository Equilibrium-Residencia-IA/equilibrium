"""Gera `corpus.jsonl`: trechos sintéticos em pt-BR com entidades rotuladas e negativos que NÃO devem ser mascarados.

Tudo inventado. Cada linha: `texto`, `entidades` ([{tipo, valor}]) e `negativos` (strings que devem permanecer).
Os tipos seguem os rótulos do minimizador: CPF, CNPJ, RG, TELEFONE, EMAIL, CEP, CARTAO, CARTAO_SUS, URL, HANDLE,
PLACA, NASCIMENTO, ENDERECO, PESSOA, LOCAL. Rode: python qa/desidentificacao/gerar_corpus.py
"""

import json
from pathlib import Path

E = lambda tipo, valor: {"tipo": tipo, "valor": valor}  # noqa: E731
C = []


def caso(texto, entidades=(), negativos=(), dificil=False):
    C.append({"texto": texto, "entidades": list(entidades), "negativos": list(negativos), "dificil": dificil})


# --- identificadores estruturados, formatos variados -----------------------------------------------------------
for cpf in ("123.456.789-09", "111.444.777-35", "529.982.247-25"):
    caso(f"Meu CPF é {cpf}, anota aí.", [E("CPF", cpf)])
caso("cpf 11144477735 pra cadastro", [E("CPF", "11144477735")])
caso("O CNPJ da empresa é 12.345.678/0001-95.", [E("CNPJ", "12.345.678/0001-95")])
caso("cnpj 12345678000195 da loja", [E("CNPJ", "12345678000195")])
caso("Meu RG é 12.345.678-9 e saiu em Recife.", [E("RG", "12.345.678-9"), E("LOCAL", "Recife")])
for tel in ("(81) 98765-4321", "81 98765-4321", "(11) 3456-7890", "98765-4321", "+55 81 98765-4321", "81987654321"):
    caso(f"Me liga no {tel} depois do almoço.", [E("TELEFONE", tel)])
for email in ("bia.teste@exemplo.com", "joao_silva99@mail.com.br", "contato+diario@exemplo.org"):
    caso(f"Meu e-mail é {email}.", [E("EMAIL", email)])
caso("O CEP é 50050-100, perto do trabalho.", [E("CEP", "50050-100")])
caso("Cartão 4111 1111 1111 1111 vence em breve.", [E("CARTAO", "4111 1111 1111 1111")])
caso("Cartão do SUS 898 0012 3456 7890 no posto.", [E("CARTAO_SUS", "898 0012 3456 7890")])
caso("Vi no https://exemplo.com/perfil/bia e fiquei pensando.", [E("URL", "https://exemplo.com/perfil/bia")])
caso("O site www.exemplo.com.br tinha tudo.", [E("URL", "www.exemplo.com.br")])
caso("Segue no insta @bia_teste e @clara.nog.", [E("HANDLE", "@bia_teste"), E("HANDLE", "@clara.nog")])
caso("A placa do carro é ABC-1D23.", [E("PLACA", "ABC-1D23")])
caso("A placa antiga era QWE-4567.", [E("PLACA", "QWE-4567")])
caso("Eu nasci em 14/03/1990 e nunca gostei de festa.", [E("NASCIMENTO", "14/03/1990")])
caso("Data de nascimento: 02/11/1985.", [E("NASCIMENTO", "02/11/1985")])

# --- endereços ----------------------------------------------------------------------------------------------------
caso("Moro na Rua das Flores, 120, perto da praça.", [E("ENDERECO", "Rua das Flores, 120")])
caso("Fica na Avenida Boa Viagem 1500.", [E("ENDERECO", "Avenida Boa Viagem 1500")])
caso("A casa é na Travessa do Sol, nº 45.", [E("ENDERECO", "Travessa do Sol, nº 45")])

# --- nomes de pessoas ---------------------------------------------------------------------------------------------
caso("Ontem minha irmã Clara me ligou.", [E("PESSOA", "Clara")], ["minha irmã"])
caso("Conversei com a Dra. Fernanda sobre a rotina.", [E("PESSOA", "Fernanda")])
caso("O Dr. Paulo marcou retorno.", [E("PESSOA", "Paulo")])
caso("Dona Maria cuida da minha mãe.", [E("PESSOA", "Maria")], ["minha mãe"])
caso("Briguei com o Pedro Henrique no trabalho.", [E("PESSOA", "Pedro Henrique")])
caso("A Marina e o Rafael vieram jantar.", [E("PESSOA", "Marina"), E("PESSOA", "Rafael")])
caso("Falei com Thiago ontem à noite.", [E("PESSOA", "Thiago")])
caso("O seu Antônio da padaria me deu bom dia.", [E("PESSOA", "Antônio")])
caso("Tia Lúcia vem no fim de semana.", [E("PESSOA", "Lúcia")], ["Tia"])
caso("Júlia disse que vai se mudar.", [E("PESSOA", "Júlia")])
caso("Meu chefe, o Roberto Alves, cobrou o relatório.", [E("PESSOA", "Roberto Alves")], ["Meu chefe"])
caso("A Bia e a Clara combinaram o cinema.", [E("PESSOA", "Bia"), E("PESSOA", "Clara")])
caso("A vó Cecília fez bolo.", [E("PESSOA", "Cecília")], ["A vó"])
caso("Conheci o Kauã na faculdade.", [E("PESSOA", "Kauã")])
caso("Mandei mensagem pro Nicolas e pro Murilo.", [E("PESSOA", "Nicolas"), E("PESSOA", "Murilo")])

# --- locais -------------------------------------------------------------------------------------------------------
caso("Passei o fim de semana em Campinas.", [E("LOCAL", "Campinas")])
caso("Moro no bairro Boa Viagem e gosto de lá.", [E("LOCAL", "Boa Viagem")])
caso("Estudo na Universidade Federal de Pernambuco.", [E("LOCAL", "Universidade Federal de Pernambuco")])
caso("Fui ao Hospital Esperança de manhã.", [E("LOCAL", "Hospital Esperança")])
caso("A escola Santa Clara fica longe.", [E("LOCAL", "escola Santa Clara")])
caso("Viajei pra Gramado nas férias.", [E("LOCAL", "Gramado")])
caso("Trabalho no Shopping Recife.", [E("LOCAL", "Shopping Recife")])
caso("Cheguei em Olinda tarde.", [E("LOCAL", "Olinda")])

# --- misturas -----------------------------------------------------------------------------------------------------
caso("A Clara (81) 98765-4321 clara@exemplo.com mora na Rua das Flores, 120, Recife; CPF 123.456.789-09.",
     [E("PESSOA", "Clara"), E("TELEFONE", "(81) 98765-4321"), E("EMAIL", "clara@exemplo.com"),
      E("ENDERECO", "Rua das Flores, 120"), E("LOCAL", "Recife"), E("CPF", "123.456.789-09")])
caso("O Dr. Paulo atende no Hospital Esperança, telefone 3456-7890.",
     [E("PESSOA", "Paulo"), E("LOCAL", "Hospital Esperança"), E("TELEFONE", "3456-7890")])

# --- negativos: nada aqui deve ser mascarado ---------------------------------------------------------------------------
caso("Hoje estou em paz e tranquila.", [], ["estou em paz"])
caso("Comprei uma blusa Rosa e uma azul.", [], ["Rosa"])
caso("Ontem foi um dia difícil, mas hoje melhorou.", [], ["Ontem", "hoje"])
caso("Natal em família sempre me deixa nostálgica.", [], ["Natal"])
caso("Conversei com Deus antes de dormir.", [], ["Deus"])
caso("Assisti a um filme na Netflix e chorei.", [], ["Netflix"])
caso("Fiquei no WhatsApp até tarde.", [], ["WhatsApp"])
caso("Minha mãe e meu pai ligaram.", [], ["Minha mãe", "meu pai"])
caso("Tive 3 reuniões, 2 provas e 1 consulta.", [], ["3 reuniões", "2 provas", "1 consulta"])
caso("Em 2024 foi mais calmo, em 12 de março foi pior.", [], ["12 de março", "2024"])
caso("Acordei às 7:30, almocei 12:15 e dormi 23:40.", [], ["7:30", "12:15", "23:40"])
caso("Fui ao mercado, comprei 2,5 kg de arroz por 18,90.", [], ["2,5 kg", "18,90"])
caso("O Carnaval passou e eu nem saí de casa.", [], ["Carnaval"])
caso("Domingo e segunda foram corridos.", [], ["Domingo", "segunda"])
caso("Fiquei ansiosa, triste e depois aliviada.", [], ["ansiosa", "triste", "aliviada"])
caso("Marquei psicólogo para a próxima semana.", [], ["psicólogo", "próxima semana"])
caso("Meu chefe pediu um relatório urgente.", [], ["Meu chefe"])
caso("Ontem 14/03/2026 almocei fora e gostei.", [], ["14/03/2026"])  # data de acontecimento: não é nascimento

# --- nomes que também são palavras / erros de digitação / escrita informal ---------------------------------------------
caso("a clara me ligou denovo e eu nao atendi", [E("PESSOA", "clara")])
caso("falei c/ o rafael ontem, td bem", [E("PESSOA", "rafael")])
caso("Bento é um nome lindo mas hoje só quero dormir.", [], [])  # ambíguo: sem rótulo (reportado à parte)

# --- difíceis: escritos DEPOIS da calibragem e nunca usados para ajustar o detector; medem a generalização -----------------
D = dict(dificil=True)
caso("a joaninha me ligou e eu chorei", [E("PESSOA", "joaninha")], **D)  # apelido em minúsculas
caso("Dona Zefa cuida da horta", [E("PESSOA", "Zefa")], **D)  # nome incomum com título
caso("seu Zé me deu carona", [E("PESSOA", "Zé")], **D)
caso("Falei com Aurélio Nunes Batista e fiquei mal.", [E("PESSOA", "Aurélio Nunes Batista")], **D)
caso("O Gui e a Duda vieram.", [E("PESSOA", "Gui"), E("PESSOA", "Duda")], **D)  # apelidos curtos
caso("a prof Valdirene corrigiu a prova", [E("PESSOA", "Valdirene")], **D)
caso("Estudo no Colégio Dom Bosco.", [E("LOCAL", "Colégio Dom Bosco")], **D)
caso("Trabalho na Padaria Pão Quente.", [E("LOCAL", "Padaria Pão Quente")], **D)
caso("Moro em Santa Cruz do Capibaribe.", [E("LOCAL", "Santa Cruz do Capibaribe")], **D)
caso("fui na casa da minha tia em Jaboatão", [E("LOCAL", "Jaboatão")], **D)
caso("Meu cpf: 111 444 777 35", [E("CPF", "111 444 777 35")], **D)  # formato com espaços
caso("tel 81 9 8765 4321", [E("TELEFONE", "81 9 8765 4321")], **D)
caso("Escreve pra mim: bia ponto teste arroba exemplo ponto com", [E("EMAIL", "bia ponto teste arroba exemplo ponto com")], **D)
caso("meu zap é nove oito sete seis cinco quatro três dois um", [E("TELEFONE", "nove oito sete seis cinco quatro três dois um")], **D)
caso("Hoje Rosa e Bento brincaram no parque.", [E("PESSOA", "Rosa"), E("PESSOA", "Bento")], **D)  # nomes que são palavras
caso("Comprei tinta rosa e tinta azul.", [], ["rosa"], **D)
caso("Estou me sentindo em paz com a Paz do trabalho.", [E("PESSOA", "Paz")], ["em paz"], **D)

Path(__file__).with_name("corpus.jsonl").write_text(
    "\n".join(json.dumps(c, ensure_ascii=False) for c in C) + "\n", encoding="utf-8")
print(f"{len(C)} casos em corpus.jsonl")
