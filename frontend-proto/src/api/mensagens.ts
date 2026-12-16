// Texto humano em português para os `codigo` da API (§3). Nunca mostra o texto técnico do servidor como principal.
const POR_CODIGO: Record<string, string> = {
  turno_em_processamento: 'Ainda estou respondendo à sua última mensagem. Aguarde um instante.',
  turno_em_reconciliacao: 'Estamos confirmando o que foi salvo…',
  turno_falhou: 'Não consegui responder agora. Sua mensagem não foi perdida. Tente de novo.',
  chave_idempotencia_em_conflito: 'Essa tentativa já foi usada com outro texto. Envie de novo como uma nova mensagem.',
  mensagem_longa: 'A mensagem passou do tamanho permitido. Encurte um pouco e envie de novo.',
  limite_invalido: 'Esse tamanho de página não é aceito.',
  intervalo_excedido: 'O período escolhido é maior do que o permitido.',
  intervalo_invalido: 'A data final não pode ser anterior à inicial.',
  confirmacao_obrigatoria: 'Falta confirmar a ação.',
  cursor_invalido: 'A lista mudou. Vamos recarregar.',
  respostas_invalidas: 'Algumas respostas não puderam ser salvas. Confira e tente de novo.',
  manutencao: 'O Equilibrium está em manutenção rápida. Tente de novo em instantes.',
  nao_encontrado: 'Não encontramos isso. Pode ter sido apagado.',
  nao_autorizado: 'Sua sessão terminou. Entre de novo para continuar.',
  limite: 'Muitas tentativas em pouco tempo. Aguarde um pouco e tente de novo.',
  conflito: 'Isto mudou em outro lugar.',
  validacao: 'Confira os dados e tente de novo.',
}

const POR_STATUS: Record<number, string> = {
  401: POR_CODIGO.nao_autorizado,
  404: POR_CODIGO.nao_encontrado,
  409: POR_CODIGO.conflito,
  422: POR_CODIGO.validacao,
  429: POR_CODIGO.limite,
  // 500/502/504 sem corpo da API: quase sempre a API fora do ar ou reiniciando (o proxy do Vite responde no lugar dela).
  500: 'Não consegui falar com o servidor. Confira se a API está rodando e tente de novo.',
  502: 'Não consegui falar com o servidor. Confira se a API está rodando e tente de novo.',
  503: 'Serviço indisponível no momento. Tente de novo.',
  504: 'O servidor demorou demais para responder. Tente de novo.',
}

export function textoDoErro(status: number, codigo?: string): string {
  return (codigo && POR_CODIGO[codigo]) || POR_STATUS[status] || 'Algo deu errado. Tente de novo.'
}
