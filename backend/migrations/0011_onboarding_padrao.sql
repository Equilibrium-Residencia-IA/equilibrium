-- Publica o formulário padrão de construção de perfil (`checkin-v1`) com 5 blocos do check-in rápido.

INSERT INTO formularios_anamnese (versao, estado, publicado_em)
VALUES ('checkin-v1', 'publicado', now())
ON CONFLICT (versao) DO NOTHING;

INSERT INTO campos_anamnese (versao, campo_id, chave_semantica, tipo, tipo_memoria, modelo_texto, regras, ordem)
VALUES
    (
        'checkin-v1',
        'ocupacao',
        'ocupacao',
        'opcao',
        'ocupacao',
        'Ocupação: {valor}.',
        '{"obrigatorio": false, "rotulo": "Qual é sua principal ocupação hoje?", "opcoes": ["Trabalho", "Faculdade / Estudos", "Trabalho e faculdade", "Outra atividade cotidiana"]}'::jsonb,
        1
    ),
    (
        'checkin-v1',
        'lazer_bem_estar',
        'lazer_bem_estar',
        'texto',
        'lazer',
        'Lazer e bem-estar: {valor}.',
        '{"obrigatorio": false, "max_caracteres": 200, "rotulo": "O que você gosta de fazer no tempo livre ou que costuma fazer você se sentir bem (atividade física, leitura, etc.)?"}'::jsonb,
        2
    ),
    (
        'checkin-v1',
        'convivio_social',
        'convivio_social',
        'texto',
        'relacoes',
        'Convívio social: {valor}.',
        '{"obrigatorio": false, "max_caracteres": 200, "rotulo": "Com quem você costuma interagir no dia a dia (colegas de trabalho, faculdade, familiares ou amigos) e com que frequência?"}'::jsonb,
        3
    ),
    (
        'checkin-v1',
        'sono_geral',
        'sono_geral',
        'opcao',
        'saude',
        'Qualidade habitual do sono: {valor}.',
        '{"obrigatorio": false, "rotulo": "Geralmente, como é a qualidade do seu sono?", "opcoes": ["Péssima", "Ruim", "Mediana", "Boa", "Ótima"]}'::jsonb,
        4
    ),
    (
        'checkin-v1',
        'situacoes_desafiadoras',
        'situacoes_desafiadoras',
        'texto',
        'contexto',
        'Situação desafiadora na rotina: {valor}.',
        '{"obrigatorio": false, "max_caracteres": 200, "rotulo": "Existe alguma situação da sua rotina que costuma gerar preocupação, estresse ou cansaço emocional?"}'::jsonb,
        5
    )
ON CONFLICT (versao, campo_id) DO NOTHING;
