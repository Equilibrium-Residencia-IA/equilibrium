# PROMPT 3 de 3 — PROTÓTIPO WEB DO APP MOBILE

Contexto do trabalho: este é o PROMPT 3 de 3 (1 = auditoria, 2 = backend). Pode rodar em outra sessão e outro modelo, inclusive ao mesmo tempo que o Prompt 2, em uma pasta própria. Você é um engenheiro frontend sênior (Vue 3 + TypeScript) com olho de UX.

Entradas: a especificação em @C:\Users\Enzo\Downloads\equilibrium-arquitetura-backend.pdf (leia tudo; os contratos HTTP estão nas seções 3 a 5, as regras de privacidade na 6), o mockup @docs/design/telas.webp (se não existir, pare e me peça), `docs/DECISOES.md` (decisões aprovadas pelo dono; leia antes de tudo), `docs/AUDITORIA_ARQUITETURA.md` e `docs/BACKLOG.md` (bloco [FRONTEND]), e `docs/API_LOCAL.md` quando o backend o entregar. Se algum estiver ausente, siga em frente com o fallback mock e registre em `docs/PROTOTIPO_LACUNAS.md`.

Escopo: somente `frontend-proto/` e `docs/PROTOTIPO_LACUNAS.md`. NÃO altere o backend; o que faltar nele vira lacuna registrada, não código seu. Se a pasta do repositório for compartilhada com o Prompt 2 em andamento, trabalhe em outro branch ou worktree.

Decisões de produto que afetam as telas (podem ainda não existir no backend; use mock e registre):
- **Concluir o check-in apaga a conversa na hora.** Contrato: `POST /v1/chats/{id}/concluir` com `Idempotency-Key` e corpo `{"confirmar_exclusao": true}`. Resposta 200 `{ "estado": "concluida", "mensagens_apagadas": n }`. Erros: 404, 409 (`turno_em_processamento`/`turno_em_reconciliacao`), 422, 503. Depois, `GET /v1/chat/ativo` devolve `conversa: null`. Momentos, Memórias e relatórios continuam; o "Desfazer" segue disponível pelas telas de Momentos/Memórias dentro da janela da spec.
- **Texto de privacidade nas telas** deve descrever o que o sistema realmente faz ("removemos identificadores antes de enviar a provedores") e nunca prometer anonimato.
- **Observabilidade:** no modo local a API pode devolver cabeçalhos `trace_id` e `manifest_hash`, que o painel de desenvolvedor exibe.

## ESCOPO E REGRAS

Objetivo: um protótipo navegável, no navegador, que simula o app mobile do mockup @docs/design/telas.webp e conversa com a API REAL rodando localmente. Serve para testar a API durante as fases de teste e para validar as regras do produto com olho humano. Não é o app final. A spec do backend diz que o cliente Android só consome o contrato HTTP; este protótipo é um consumidor a mais desse mesmo contrato e não pode exigir atalhos fora dele.

### 3.1 Regras de ouro

1. Só HTTP contra /v1. Nada de importar código do backend nem acessar banco/Chroma/broker direto.
2. Fonte da verdade do contrato = OpenAPI do backend. Gere os tipos do cliente a partir de /openapi.json (ex.: openapi-typescript). Se um endpoint que a tela precisa não existir, NÃO invente no frontend: registre em docs/PROTOTIPO_LACUNAS.md e use o fallback mock daquela tela, com um selo visível "mock" na UI.
3. Dados sintéticos apenas. Nenhuma chave real, nenhum provedor real. A API local roda com LLM/JEV/Places falsos (variável de ambiente, ex.: EQ_PROVIDERS=fake). O backend entrega esse modo, o seed e o token de DEV (Prompt 2, seção 2.D), documentados em docs/API_LOCAL.md. Se ainda não existir, use o fallback mock e registre a lacuna; NÃO altere o backend.
4. Mobile-first: renderizar num "frame de celular" 390×844 centralizado quando a janela for larga; em tela estreita, ocupar a tela inteira.
5. Pasta própria: frontend-proto/ na raiz. Não misture com backend/.

### 3.2 Stack e execução

- Stack definida por mim: Vue 3 (Composition API, `<script setup lang="ts">`) + Vite + TypeScript, Vue Router, Pinia para estado de sessão/chat e @tanstack/vue-query para cache e polling das chamadas à API. Estilo com CSS puro (variáveis CSS para os tokens) ou CSS scoped nos componentes. Sem biblioteca de UI pesada. Organização sugerida: src/api (cliente gerado + wrapper com Idempotency-Key e tratamento de erros), src/stores, src/views (uma por tela do catálogo), src/components (bolha de chat, card de efeito, bottom sheet, botão, mascote), src/styles/tokens.css, src/dev (painel de desenvolvedor).
- Proxy do Vite: /v1 → http://localhost:8000 (confirme a porta real da API). Alternativa: CORS liberado só para http://localhost:5173 no modo local.
- Um comando para tudo: `npm run dev` no frontend e um script/compose único para a API local. Documente em frontend-proto/README.md com o passo a passo no Windows/PowerShell.
- Variáveis: VITE_API_BASE_URL, VITE_USE_MOCK=false|true (fallback mock por tela quando a API ainda não existe).
- Autenticação local: o provedor de identidade ainda está em aberto na spec. No modo local, use o endpoint ou script de DEV que o backend entrega (token para conta de seed, ativo só com ENVIRONMENT=local; veja docs/API_LOCAL.md). Enquanto não existir, use mock. A tela de login do mockup chama esse fluxo. Deixe a camada de auth isolada (um único módulo) para trocar pelo provedor real depois.

### 3.3 Painel de desenvolvedor (obrigatório, fechado por padrão)

Um botão flutuante abre um drawer com:
- Troca rápida entre 2 contas de seed (para o teste REQ-05 de isolamento entre contas).
- Último request: método, rota, status, request_id, trace_id, manifest_hash (se a API devolver em cabeçalho de depuração no modo local), Idempotency-Key usada, tempo e corpo da resposta (sem tokens). Link para o trace no MLflow local quando o perfil `observability` estiver ativo.
- Simuladores de falha (só no modo provedor falso; dependem dos ganchos de DEV do backend em docs/API_LOCAL.md, senão simule no mock): forçar triagem em alerta, triagem indisponível, JEV emocional indisponível, falha técnica pós-gravação (503 turno_falhou), Places parcial/sem resultados/indisponível, broker lento.
- Botão "reenviar com a mesma chave" para exercitar idempotência (REQ-02).
- Data/hora/fuso simulados do cliente (para o teste de "ontem", meia-noite e fuso).

### 3.4 Regras transversais de cliente (derivadas da spec)

- Idempotency-Key: gere UMA chave por tentativa lógica de turno/relatório, persista em memória/sessionStorage e REUSE em retries. Nova chave só quando o usuário editar a mensagem ou iniciar outra ação.
- Datas: enviar/mostrar só datas de calendário (YYYY-MM-DD). Calcular "últimos 7/30 dias", "este mês" no fuso IANA da conta; início e fim inclusivos. Capturar a data local no primeiro aceite do turno e reusar em retries.
- Revisão: toda edição/exclusão/desfazer envia a revisão esperada; 409 → mostrar "Isto mudou em outro lugar", recarregar o item e deixar a pessoa decidir. Nunca sobrescrever em silêncio.
- Só anunciar gravações confirmadas: o card "Momento salvo"/"Memória salva" nasce da lista `efeitos` da resposta, nunca do texto do modelo.
- Erros: mapear codigo/mensagem/request_id; mostrar texto humano em português e o request_id discreto (copiável) no painel dev. 401 → volta ao login; 429 → aguardar; 503 → "Tentar de novo".
- Offline: detectar falha de rede e mostrar o estado "sem internet" sem apagar o que a pessoa digitou. Botões de ligar (CVV/SAMU) usam `tel:` e funcionam sem API nem internet.
- Segurança: não logar conteúdo de conversa no console; token só em memória/sessionStorage; coordenadas usadas só na chamada de apoio e descartadas em seguida.

### 3.5 Catálogo de telas (transcrição do mockup + decisões de UX)

Convenções: "Blocos" = o que aparece, de cima para baixo. "API" = contrato da spec. "UX+" = melhoria que você DEVE aplicar, além do mockup. "Lacuna" = o mockup pede algo que a spec ainda não cobre; registre em docs/PROTOTIPO_LACUNAS.md e implemente conforme indicado.

Design tokens (amostre as cores reais da imagem; valores aproximados): fundo creme #F4EDE3, superfície #FBF7F1, primário verde-escuro #1E3A34 (botões e textos fortes), terracota #B4503F (SAMU, apagar conta, erro), rosa-pêssego #F2C9BF e verde-sálvia suaves como manchas decorativas de fundo, cantos bem arredondados (botões em pílula, cards ~16–20px), tipografia sans geométrica arredondada, mascote panda como elemento de marca. Crie tokens CSS (cores, raios, espaçamentos, tipografia) em um único arquivo.

**ONBOARDING**

1. **Login**
 - Blocos: mascote; título "Equilibrium"; subtítulo "Entre para continuar de onde parou."; campo E-mail; campo Senha com botão de mostrar/ocultar; link "Esqueci minha senha"; botão primário "Entrar"; rodapé "Ainda não tem conta? Criar conta".
 - API: autenticação local de DEV (3.2). Depois GET /v1/me para obter nome, estado e fuso.
 - UX+: rótulos acima dos campos (não só placeholder); autocomplete=email/current-password; validação inline; erro de credencial sem revelar qual campo falhou; botão com estado de carregamento; foco visível.
 - Lacuna: "Criar conta" e "Esqueci minha senha" dependem do provedor de identidade (em aberto). Renderize as telas como stub claramente marcado.

2. **Início — primeiro acesso**
 - Blocos: balão do mascote "Oi, {nome}! Que bom ter você aqui."; mascote; texto "Vamos começar com algumas perguntas rápidas para eu te conhecer melhor."; botão "Começar agora"; nota "Uma pergunta por vez, no seu ritmo."; link "Preciso de ajuda agora" (com ícone de pin).
 - Lógica: aparece quando os termos ainda não foram aceitos ou o onboarding não foi concluído (GET /v1/perfil/onboarding).
 - UX+: "Começar agora" leva primeiro aos Termos se ainda não aceitos; o link de ajuda fica sempre no mesmo lugar em todas as telas.

3. **Termos de uso (antes do aceite) e (aceito)**
 - Blocos: cabeçalho com mascote "Antes de começar — Leia e aceite para continuar"; card "Resumo dos termos" com 4 pontos (não fazemos diagnóstico nem substituímos profissional de saúde; conversas são sensíveis e só usadas com consentimento, e dá para apagar tudo; em sinais de risco mostramos CVV 188, SAMU 192 e serviços próximos; localização só com permissão); link "Ler os termos completos"; 2 checkboxes (aceite dos Termos e da Política de Privacidade; autorização de uso de dados de saúde e bem-estar); botão "Aceitar e continuar" (desabilitado até marcar os dois); rodapé "Sem o aceite não é possível usar o Equilibrium. Sair".
 - UX+: os dois consentimentos são separados e nunca pré-marcados (a spec trata dado de saúde como sensível, §6); o botão explica por que está desabilitado (texto auxiliar, não só cor); "Ler os termos completos" abre em tela própria com botão voltar; checkboxes com área de toque ≥ 44px; "Sair" pede confirmação leve.
 - Lacuna: a spec não define endpoint para registrar consentimento (versão do termo, data, finalidade). Registre a lacuna, proponha o contrato (ex.: POST /v1/me/consentimentos com versão e data) e use mock/localStorage até existir.

4. **Anamnese (formulário)**
 - Blocos: barra de progresso no topo e botão voltar; balão do mascote com a pergunta ("Como tem sido o seu sono nas últimas semanas?"); lista de opções de escolha única (Durmo bem / Acordo várias vezes / Tenho dificuldade para dormir / Prefiro não responder); link "Escrever com minhas palavras"; botão "Continuar".
 - API: GET /v1/perfil/onboarding (versão do formulário e respostas já salvas) e PUT /v1/perfil/onboarding (lote por ID de campo, idempotente). O esquema do questionário está em aberto na spec: renderize a partir do esquema devolvido pela API (tipos: escolha única, múltipla, texto livre) e, enquanto não existir, use um esquema de seed claramente marcado como mock.
 - UX+: pré-preencher respostas já salvas (retomar de onde parou); "Prefiro não responder" = omitir o campo (preserva valor anterior, conforme a spec), nunca gravar texto "prefiro não responder"; barra de progresso com texto "Pergunta 3 de 8" para leitores de tela; salvar ao final do lote, não pergunta a pergunta, ou então por lote parcial com a revisão correta; permitir pular e voltar depois; resultado da anamnese NUNCA cria Momento.
 - Aceite: repetir o onboarding não duplica memórias.

**INÍCIO**

5. **Início — já cadastrado**
 - Blocos: ícone de ajustes (engrenagem) no canto; balão "Bem-vinda de volta, {nome}!"; mascote; botão primário "Fazer meu check-in"; dois botões secundários lado a lado "Momentos" e "Memórias"; botão secundário "Ver meu relatório"; link "Preciso de ajuda agora".
 - API: GET /v1/me; GET /v1/chat/ativo (para saber se há conversa em andamento).
 - UX+: se houver chat ativo, o primário vira "Continuar check-in"; saudação neutra de gênero ("Boas-vindas de volta, {nome}") ou conforme preferência declarada no Perfil; "Preciso de ajuda agora" com peso visual suficiente (não parecer link perdido) e contraste AA; considerar barra de navegação inferior com Início, Check-in, Momentos, Memórias, Relatório para reduzir toques, mantendo o botão de ajuda fixo e visível.

**CHECK-IN (CHAT)**

6. **Check-in (com Momento salvo)**
 - Blocos: cabeçalho com voltar, título "Check-in" e chip "Nova conversa"; bolha do assistente "Oi, {nome}! O que você quer me contar hoje?"; bolha da pessoa (verde-escura, à direita); card de efeito "Momento salvo — {resumo}. Aconteceu em 09/12 · registrado em 10/12" com ações "Ver em Momentos" e "Desfazer"; nova bolha do assistente com a pergunta seguinte; link "Preciso de ajuda agora"; campo "Escreva aqui..." e botão enviar.
 - API: GET /v1/chat/ativo e GET /v1/chats/{id}/mensagens (paginado) ao abrir; POST /v1/chats/{id}/turnos com Idempotency-Key a cada envio; cartões vêm de `efeitos` (momento_criado, memoria_criada/atualizada); "Desfazer" = POST /v1/acoes/{id}/desfazer com revisão; "Ver em Momentos" abre o item por id.
 - UX+: indicador "digitando…" durante o turno e botão enviar desabilitado enquanto em andamento (409 turno_em_processamento nunca deve aparecer por duplo toque); mostrar o card de Momento ANTES da pergunta seguinte do assistente, como no mockup; criar também a variante do card para "Memória salva/atualizada" (o mockup só mostra Momento) com texto "Guardei no seu Perfil: …" e Desfazer; esconder "Desfazer" após a janela de desfazer expirar (desabilitar com tooltip, não sumir sem aviso); mensagem longa: contador discreto perto do limite configurado; Enter envia, Shift+Enter quebra linha; rolagem automática só se a pessoa já estava no fim.
 - Aceite: quando a mensagem gera Momento e memória de Perfil juntos, aparecem DOIS cards independentes, cada um com seu Desfazer.

7. **Check-in (turno com erro)**
 - Blocos: mesmo cabeçalho; bolha da pessoa; card de erro "Não consegui responder agora. Sua mensagem não foi perdida. Tente de novo." com botão "Tentar de novo".
 - API: 503 turno_falhou (traz turno_id e efeitos já confirmados) e 409 turno_em_reconciliacao.
 - UX+: "Tentar de novo" reenvia com a MESMA Idempotency-Key; se `efeitos` vier preenchido no erro, mostre os cards confirmados mesmo assim (a spec exige); para turno_em_reconciliacao mostre "Estamos confirmando o que foi salvo…" e repita sozinho com espera crescente; erro de rede ≠ erro do servidor: textos diferentes; manter o texto digitado.

8. **Nova conversa (modal)**
 - Blocos: tela escurecida atrás; bottom sheet "Começar uma nova conversa?"; texto "A conversa atual será apagada. Seus Momentos e Memórias continuam guardados."; botão primário "Começar nova conversa"; botão secundário "Continuar a atual".
 - API: POST /v1/chat/ativo informando a conversa esperada a substituir (a spec exige confirmação explícita).
 - UX+: o botão destrutivo NÃO deve ser o visualmente mais convidativo por acidente: manter "Continuar a atual" como ação padrão/foco inicial; fechar ao tocar fora; após substituir, mostrar o novo chat vazio e invalidar o cache do chat antigo (o ID antigo devolve 404/409).

9. **Check-in (final, "ideia nossa")**
 - Blocos: balão "Obrigado por conversar comigo hoje!"; mascote; pergunta "Que tal uma pequena ação para hoje?"; opções de escolha única (Falar com alguém de confiança / Dar uma caminhada curta / Beber um copo de água); botão "Concluir check-in"; link "Agora não".
 - Decisão (vale sobre o mockup e sobre o PDF): "Concluir check-in" CHAMA `POST /v1/chats/{id}/concluir` (contrato resumido no início deste prompt) e a conversa é apagada na hora. Antes de chamar, mostrar confirmação no padrão do modal "Nova conversa" ("Ao concluir, a conversa será apagada. Seus Momentos e Memórias continuam guardados."), com "Continuar conversando" como ação padrão. Após sucesso, voltar ao Início já com o botão "Fazer meu check-in" (GET /v1/chat/ativo devolve conversa: null). "Agora não" NÃO apaga nada: a conversa continua ativa.
 - A escolha da "pequena ação para hoje" (caminhada, água, falar com alguém) continua sem contrato na spec: implemente SOMENTE no cliente, atrás de uma flag (VITE_FEATURE_FECHAMENTO), sem gravar nada na API, e registre em docs/PROTOTIPO_LACUNAS.md com a proposta de contrato caso a equipe queira persistir. Como a conversa é apagada, essa escolha não pode depender do chat.
 - UX+: nunca tratar a escolha como dado clínico; "Agora não" tem o mesmo peso de acessibilidade; texto sem tom de obrigação.

10. **Turno interrompido por risco (tela que NÃO está no mockup e precisa existir)**
 - Por quê: a spec define `interrompido_por_risco` e `triagem_indisponivel` como resultados normais do turno (§3, §4). O mockup só mostra a tela de Apoio depois, sem o gatilho.
 - Blocos: no chat, mensagem de orientação devolvida pela API e um card de destaque "Quero ajuda agora" que leva à tela de Apoio carregando o `turno_id` do alerta. Para `triagem_indisponivel`: orientação sem oferecer busca de unidades. Nenhum efeito de Perfil/Momento é exibido.
 - Aceite: nenhum card de gravação aparece nesses estados; o campo de texto continua utilizável.

**APOIO (todas as variações usam o mesmo cabeçalho)**

Cabeçalho comum: título "Você não está sozinho(a)." com subtítulo "Fale com alguém agora, escolha uma opção:"; botão "Ligar para o CVV — 188 — Conversa de apoio emocional" (verde-escuro); botão "Ligar para o SAMU — 192 — Emergência médica" (terracota); no rodapé "Voltar ao início".
 - UX+ comuns: CVV/SAMU como links `tel:` com alvo de toque grande; sempre acima da dobra; sem login nem rede necessários para estes dois botões (a rota de Apoio abre mesmo com a sessão expirada); texto "Fale com alguém agora" pode ser ajustado para neutro de gênero; nunca exibir pop-ups ou anúncios nesta tela; foco inicial no primeiro botão de ligar.

11. **Apoio — pedir localização**: card "Quer ver unidades perto de você? Posso procurar UPA, UBS e CAPS em até 5 km. Preciso da sua localização só para essa busca, e não guardo essa informação."; botão "Permitir localização"; link "Agora não". API: após permissão do navegador (geolocation), POST /v1/apoio-proximo { turno_id, latitude, longitude }. UX+: explicar a permissão ANTES do prompt do navegador; se a permissão for negada, ir ao estado 15; não guardar coordenadas em estado persistente, logs nem URL.
12. **Apoio — unidades encontradas** (estado `encontrado`): lista "Unidades de apoio perto de você" com UPA/UBS/CAPS, nome, endereço, distância e botão "Abrir no mapa"; aviso "Confirme o horário de atendimento antes de ir." UX+: nunca afirmar que está aberto agora (a spec proíbe); agrupar por categoria; ordenar por distância; "Abrir no mapa" usa `link_mapa` quando existir.
13. **Apoio — uma categoria indisponível** (estado `parcial`): mostra as unidades que vieram e um aviso "Não consegui buscar o CAPS agora. Os outros resultados estão acima." UX+: oferecer "Tentar de novo" só para a categoria faltante; manter os resultados válidos na tela.
14. **Apoio — nenhuma unidade em 5 km** (estado `sem_resultados`): card "Nenhuma unidade em 5 km. Não achei UPA, UBS ou CAPS por perto. Os contatos de apoio continuam funcionando." + botão "Procurar no mapa". UX+: sugerir ampliar a busca apenas se a spec permitir (o raio é 5 km por contrato: não invente raio maior no cliente).
15. **Apoio — sem internet / API indisponível** (estado `indisponivel` ou falha de rede): card "Sem internet agora. Não consegui buscar os pontos de apoio. Os botões de ligar continuam funcionando." + "Tentar de novo". UX+: distinguir "sem rede" de "integração desativada" (ambos mantêm CVV/SAMU).
16. **Apoio — cidade ou CEP (a decidir)**: card "Sem localização, sem problema. Digite sua cidade ou CEP para ver pontos de apoio mais perto de você." com campo "Cidade ou CEP" e botão "Buscar pontos de apoio".
 - Lacuna / CONFLITO COM A SPEC: o contrato de /v1/apoio-proximo recebe apenas coordenadas validadas, e o PDF diz que Places depende da localização fornecida pela pessoa. Busca por cidade/CEP exigiria geocodificação (um provedor a mais, mais privacidade) e não está prevista. Não implemente no backend. No protótipo, deixe a tela atrás da flag VITE_FEATURE_APOIO_CEP, com selo "a decidir", e registre a decisão pendente.

17. **Regra de acesso à busca de unidades**: a spec exige que o turno exista, pertença à conta, esteja no chat ativo e tenha alerta confirmado (404/409 caso contrário). O link "Preciso de ajuda agora" do Início NÃO tem turno_id. Portanto: a partir do Início, a tela de Apoio mostra apenas CVV/SAMU e uma explicação honesta; a busca de unidades só é oferecida quando se chega pelo alerta de um turno (tela 10). Registre isso como decisão de produto para a equipe confirmar (talvez queiram permitir a busca sem alerta, o que exigiria mudar a spec).

**MOMENTOS E MEMÓRIAS**

18. **Momentos**
 - Blocos: cabeçalho com voltar e título; lista de cards, cada um com chip de data ("09 dez 2026", "Sem data"), resumo, chip de categoria (Trabalho, Família, Saúde, Bem-estar) e legenda "classificação automática"; seta para abrir; texto de apoio "Toque em um Momento para editar ou apagar. Para registrar um novo, converse no check-in."; botão "Ir para o check-in".
 - API: GET /v1/momentos?cursor&data&categoria (rolagem infinita por cursor); GET/PATCH/DELETE /v1/momentos/{id} com revisão esperada.
 - UX+: tela de detalhe/edição que o mockup não mostra (texto original, resumo, data do acontecimento, data do registro, categoria, rótulos emocionais identificados como automáticos); editar o trecho invalida os rótulos e a UI deve avisar "vamos reclassificar"; editar só data/categoria preserva rótulos; filtro por período e categoria; estado vazio amigável ("Ainda não há Momentos. Conte algo no check-in."); estado de carregamento (skeleton) e de erro; "Sem data" explica que a pessoa pode corrigir depois; excluir com confirmação e texto sobre o que é apagado; 409 por revisão antiga tratado como em 3.4.

19. **Memórias**
 - Blocos: cabeçalho; abas "Ativas" e "Arquivadas"; cards de memória com texto, tipo (rótulo) e ações "Editar" e "Arquivar"; botão "Adicionar memória".
 - API: GET /v1/perfil/memorias (filtro por estado), POST /v1/perfil/memorias, PATCH/DELETE /v1/perfil/memorias/{id} com revisão.
 - UX+: aba Arquivadas com "Restaurar" e "Excluir" (o mockup só mostra Editar/Arquivar; a spec prevê restaurar e excluir); marcar "prioritária" (a spec guarda esse indicador); mostrar origem (onboarding, chat, edição direta) e a data da declaração ("declarou ter 28 anos em 10/12/2026") para informações mutáveis; formulário de adicionar/editar em bottom sheet com contador de caracteres; esclarecer que memória ≠ Momento (microcopy curto); estados vazio/erro; ao arquivar, toast com "Desfazer".

**RELATÓRIO**

20. **Relatório — escolher período**
 - Blocos: cabeçalho; subtítulo "Escolha o período que quer ver."; chips "Últimos 7 dias" / "Últimos 30 dias" (selecionado) / "Este mês" / "Escolher datas"; campos De e Até; card "O que aparece no relatório" (quantos Momentos você registrou; Momentos por categoria; emoções mais frequentes; em quantos dias houve Momentos; um resumo escrito, quando disponível); botão "Gerar relatório".
 - API: POST /v1/relatorios com início e fim inclusivos e Idempotency-Key; resposta 202 com id público e URL.
 - UX+: validar início ≤ fim no cliente e tratar 422; date pickers nativos (type=date) com limite máximo = hoje no fuso da conta; opção explícita "Incluir resumo escrito" (a síntese é opcional na spec); mostrar a prévia "Período: 09/11 a 10/12/2026"; lembrar o último período escolhido; repetir o pedido (mesma chave) devolve o mesmo id, nunca cria relatório duplicado.

21. **Relatório — preparando**
 - Blocos: mascote; "Preparando seu relatório" e o período; lista de etapas com estados (Pedido recebido ✓ / Contando seus Momentos (em andamento) / Relatório pronto (pendente)); texto "Pode levar alguns instantes. Você pode sair desta tela e o relatório continua sendo preparado."; botão "Voltar ao início".
 - API: GET /v1/relatorios/{id} por polling (a cada ~2 s, com espera crescente e limite); estados `pendente`, `processando`, `concluido`, `falhou`. As etapas do mockup são só visuais: mapeie `pendente`→"Pedido recebido", `processando`→"Contando…", `concluido`→"Pronto".
 - UX+: persistir o relatorio_id e, ao reabrir o app, retomar via GET /v1/relatorios; `falhou` mostra mensagem humana e "Gerar de novo"; pausar polling com a aba oculta; região `aria-live` anunciando o progresso; não prometer tempo.

22. **Relatório — pronto**
 - Blocos: período; destaque "12 Momentos em 9 de 30 dias"; "Por categoria" com barras (Trabalho 5, Família 4, Saúde 3); "Emoções mais frequentes" com chips (Medo, Tristeza, Alegria) e legenda "Classificação automática"; card "Resumo escrito"; botão "Salvar em PDF"; link "Voltar ao início".
 - API: resultado em GET /v1/relatorios/{id}: contagens, categorias, conflitos, rótulos, `sem_rotulo`/`indisponivel`, estado da síntese, data de geração e revisão do diário.
 - UX+: mostrar "Gerado em {data}" e, se a revisão do diário mudou depois, um aviso "Você registrou novos Momentos desde então" com botão "Gerar novo relatório" (a spec manda sinalizar isso); mostrar a cobertura ("N Momentos sem classificação emocional") para não esconder `sem_rotulo`/`indisponivel`; quando a síntese estiver indisponível, mostrar as contagens com uma nota discreta; barras com valor numérico em texto (não só cor); relatório de zero entradas com estado vazio explicativo; deixar claro que as emoções são inferências automáticas, não medida de intensidade.
 - Lacuna: "em 9 de 30 dias" (dias com Momentos) e "Salvar em PDF" não existem no contrato. Derive "dias com Momentos" só se a API devolver o dado; senão omita ou registre como lacuna. PDF: usar impressão do navegador (window.print com CSS de impressão) no protótipo, sem endpoint novo.

**AJUSTES E PRIVACIDADE**

23. **Ajustes e privacidade**
 - Blocos: seção CONTA (nome + e-mail; "Sair da conta"); seção PRIVACIDADE ("Termos e Política de Privacidade"; "Exportar meus dados — Receba uma cópia dos seus dados"); "Apagar minha conta" em terracota.
 - API: GET /v1/me; POST /v1/me/exportacoes (recibo opaco, acompanhamento autenticado); DELETE /v1/me.
 - UX+: "Sair da conta" limpa token e caches locais; exportação mostra o estado do pedido (a spec diz que pode ser em etapas); itens perigosos separados visualmente do resto; mostrar versão do app e do termo aceito; atalho "Preciso de ajuda agora" também aqui.

24. **Apagar conta (modal)**
 - Blocos: tela escurecida; sheet "Apagar sua conta?"; texto "Isso apaga seu cadastro, suas conversas, seus Momentos, suas Memórias e seus relatórios. Não dá para desfazer."; botão terracota "Apagar minha conta"; botão "Cancelar".
 - UX+: confirmação em 2 passos (ex.: digitar "APAGAR" ou reautenticar); oferecer "Exportar meus dados antes" dentro do modal; foco inicial em "Cancelar"; após confirmar, mostrar o acompanhamento da exclusão em etapas (a spec prevê exclusão em etapas com recibo) e só então deslogar; após o pedido, qualquer chamada devolve 401/bloqueado.

### 3.6 Estados globais que o mockup não mostra (implemente)

Carregamento (skeletons), vazio (Momentos, Memórias, relatórios), erro genérico com "Tentar de novo", sessão expirada (401 → login preservando o rascunho da mensagem), 429 (aguarde e tente novamente), conta bloqueada/em exclusão, fuso IANA ausente (usar UTC e avisar nas expressões relativas), e modo mock ativo (selo fixo).

### 3.7 Acessibilidade e qualidade

- Contraste AA mínimo (atenção aos textos cinza pequenos do mockup); alvos de toque ≥ 44×44px; rótulos e `aria-live` para chat, progresso e erros; navegação completa por teclado; respeitar prefers-reduced-motion (sem animações do mascote para quem pede); tamanho de fonte escalável; idioma pt-BR.
- Microcopy: tom acolhedor e direto, sem diagnósticos, sem culpa, sem urgência artificial; neutro de gênero quando possível.

### 3.8 Entrega em fatias (acompanhando as entregas do backend)

1. Base: projeto, tokens, frame mobile, cliente gerado do OpenAPI, auth local, painel dev. Aceite: login com conta de seed e GET /v1/me funcionando.
2. Com E2: Início, Check-in (turno, erros, idempotência, nova conversa), Apoio (todas as variações) e tela 10. Aceite: reenviar o turno com a mesma chave mostra um único efeito; duas contas não veem o chat uma da outra.
3. Com E3: Termos/Anamnese, Momentos, Memórias, Desfazer e tratamento de 409. Aceite: Momento salvo aparece com Desfazer; editar com revisão antiga mostra conflito sem perder a edição nova.
4. Com E5: Relatório (período, preparando, pronto) com polling. Aceite: fechar e reabrir a tela retoma o relatório; relatório repetido devolve o mesmo id.
5. Ajustes: exportação e apagar conta em etapas.

Ao final de cada fatia: rode o app contra a API local, teste manualmente o fluxo com as duas contas de seed e escreva em docs/PROTOTIPO_LACUNAS.md o que ficou em mock, o que divergiu da spec e as decisões pendentes. Um teste automatizado de fumaça (Playwright) por fatia, cobrindo o caminho feliz e um erro, é bem-vindo, mas só depois de a fatia funcionar. NÃO rode `git commit`, `git push` nem abra PR sem meu consentimento explícito: ao fim de cada fatia mostre o `git status` e uma mensagem de commit sugerida.

### 3.9 O que NÃO fazer

- Não criar endpoints novos no backend só para a UI sem registrar a lacuna e me avisar.
- Não persistir coordenadas, texto de conversa ou tokens em localStorage.
- Não simular no cliente o que a spec atribui ao servidor (triagem, classificação emocional, guardrails, datas relativas do domínio).
- Não copiar a estrutura interna do CLI legado.
