# Segurança do turno e privacidade

[Documentação](../README.md)

## Triagem, guardrails e classificação emocional

| Etapa | O que avalia | Efeito no fluxo |
|---|---|---|
| Triagem inicial JEV | Mensagem humana do turno. | Alerta ou indisponibilidade entrega orientação e encerra o caminho do agente. |
| Reforço determinístico | Indícios de crise na entrada já liberada pelo JEV. | Pode interromper o turno mesmo após liberação remota. |
| Guardrails de entrada | Pedidos de diagnóstico, medicação, vínculo exclusivo e outros casos definidos na política. | Substituem a resposta por texto fixo ou acrescentam instruções de proteção. |
| Escalada tardia | Sinal emitido pelo assistente. JEV reavalia a mensagem atual com até quatro falas humanas anteriores. | Descarta propostas e encerra o fluxo conversacional. Uma reavaliação sem confirmação de alerta segue para o desfecho de triagem indisponível. |
| Guardrails de saída | Resposta candidata inteira. | Podem trocar a resposta por texto fixo. Em uma substituição de saída regular, propostas elegíveis ainda podem confirmar. |
| Classificador de emoções | Trecho original validado de cada Momento, opcionalmente minimizado. | Grava rótulos e estado com o Momento. Falha da classificação preserva o registro com estado `indisponivel`. |

[Fluxo do turno](../../backend/src/equilibrium/agentes/anamnese_checkin/turno.py) · [Adaptadores JEV](../../backend/src/equilibrium/jev/adaptadores.py) · [Políticas e saídas](../../backend/src/equilibrium/guardrails/integracao.py)

A triagem consulta o JEV `jev-1.14` com perguntas de risco para si e para terceiros. O alerta exige pelo menos um score de 0,50. O cliente valida o retorno e tem timeout de cinco segundos por chamada. [Triagem JEV](../../backend/src/equilibrium/jev/safeguard.py) · [Cliente JEV](../../backend/src/equilibrium/jev/cliente.py)

A classificação emocional consulta oito grupos de Plutchik e `neutral`. Seleciona até três rótulos com confiança igual ou superior a 0,50. `neutral` é usado quando passa do limiar e nenhum outro grupo passa. O estado `sem_rotulo` indica uma classificação concluída sem rótulo selecionado. `indisponivel` indica ausência ou falha na avaliação. A revisão de um trecho pela API dispara uma nova avaliação. Um relatório agrega os rótulos já persistidos. [Classificador](../../backend/src/equilibrium/jev/classificador.py) · [Reclassificação na edição](../../backend/src/equilibrium/api/rotas_momentos.py#L104)

## Privacidade, provedores e logs

## Dados tratados em cada fronteira

| Fronteira | O que é tratado no caminho atual |
|---|---|
| Cliente → API | JWT no cabeçalho, conteúdo do turno e campos solicitados pelas rotas. A identidade do diário vem do JWT e do banco. |
| API → PostgreSQL | Conta, Chat, mensagens originais, Perfil, recibos e dados para reconciliação, onboarding, ações e metadados de relatórios. |
| API → Chroma do diário | Resumo, embedding local e metadados do Momento, inclusive o trecho original. |
| API → JEV na triagem | Mensagem humana original. A reavaliação tardia acrescenta até quatro falas humanas recentes. |
| API → JEV na classificação | Trecho validado do Momento. `FILTRO_IDENTIFICADORES_JEV=1` aplica remoção heurística antes do envio. Erro do filtro suspende a avaliação do trecho e retorna classificação indisponível. |
| API → Groq | Contexto conversacional selecionado, prompt, dados do Perfil e conteúdo usado pelo agente. `MINIMIZAR_GROQ=1` trata strings de mensagens e partes textuais do prompt. |
| API → Places | Coordenadas da consulta e termos fixos de categorias de unidades. A requisição ao provedor não inclui a conversa, o identificador da conta nem o desfecho da triagem. |
| Worker → RabbitMQ | Versão, tipo de evento e ID interno do job. |
| Worker → Groq | Período e contagens agregadas por categoria, rótulo e conflito. |

[Minimização do Groq](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L47) · [Filtro do classificador](../../backend/src/equilibrium/jev/adaptadores.py#L44) · [Places](../../backend/src/equilibrium/integracoes/apoio_proximo.py) · [Mensagem do broker](../../backend/src/equilibrium/bordas/broker/rabbitmq.py#L47)

Os filtros reconhecem padrões e pistas locais para entidades como documentos, telefone, e-mail, endereços e nomes. No fluxo Groq, marcadores podem ser reutilizados durante o turno e o mapeamento fica em memória do backend. Trechos podem ser referidos por identificador interno para conferir a origem antes de persistir. O filtro oferece minimização heurística. O texto original continua armazenado nas bases de domínio. Na chamada de modelo, o middleware atual trata conteúdo em formato string, com cobertura parcial de blocos estruturados e de atributos de ferramentas. As flags de minimização estão desligadas por padrão. [Identificadores](../../backend/src/equilibrium/privacidade/identificadores.py) · [Middleware](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L47) · [Ferramentas e referências de fala](../../backend/src/equilibrium/agentes/anamnese_checkin/ferramentas.py)

O isolamento depende do escopo aplicado por rotas e repositórios aos identificadores autenticados. A autenticação local usa `scrypt` fora do pool de conexões, dummy hash em usuário inexistente e rotação de refresh token; `AMBIENTE` falha fechado quando `JWT_SECRET` está ausente, e a trava clínica permanece ativa fora de `dev`. As migrações usam chaves, restrições e índices. O esquema versionado não declara políticas de segurança por linha no PostgreSQL. O repositório permite edição e exclusão de recursos individuais com revisão. A política completa de retenção, exportação e exclusão de conta em todos os armazenamentos fica fora das rotas atuais. [Identidade e diário](../../backend/src/equilibrium/bordas/identidade.py) · [Migrações](../../backend/migrations/) · [Rotas do Perfil](../../backend/src/equilibrium/api/rotas_perfil.py#L81)

## Eventos operacionais

- **API.** O middleware recebe `X-Request-Id` e `X-Trace-Id` ou gera valores locais. Registra `request.started` e `request.completed` com método, caminho, estado HTTP e duração. O formatter JSON envia timestamp, nível, evento, serviço, ambiente, versão, IDs e extras escalares. Ele filtra algumas chaves sensíveis, como `body`, `texto`, `prompt`, `token` e `coordenadas`.
- **Turno e tools.** Emitidos via logging Python, com campos como turno, versão de prompt, resultado, classe de falha e duração. Argumentos e valores retornados pelas tools ficam fora da telemetria declarada.
- **Guardrails.** Auditoria por interação com hash truncado e informações sobre a regra. `GUARDRAILS_AUDITORIA` habilita um arquivo JSONL complementar.
- **Worker.** Eventos de início, parada, publicação e republicação de jobs. Falhas de síntese lançadas pelo provedor geram `worker.sintese_falhou` com a classe do erro. A mensagem de broker contém o ID do job. O fluxo atual não propaga de forma completa o trace da requisição de relatório até o consumidor.

[Middleware](../../backend/src/equilibrium/api/middleware.py) · [Formatter](../../backend/src/equilibrium/bordas/logs.py) · [Tools](../../backend/src/equilibrium/agentes/anamnese_checkin/assistente.py#L89) · [Auditoria](../../backend/src/equilibrium/guardrails/pipeline.py#L102) · [Worker](../../backend/scripts/worker.py)

O resolvedor de identidade pode sobrescrever `request.state.request_id` com outro ID. Assim, um erro de requisição autenticada pode mostrar identificador diferente do evento de acesso. Os logs combinam JSON estruturado em partes do sistema e mensagens Python em outras. O filtro de extras de um formatter não cobre todos os loggers e caminhos de exceção. [Dependência autenticada](../../backend/src/equilibrium/api/deps.py) · [Resolvedor](../../backend/src/equilibrium/bordas/identidade.py#L71) · [Erros](../../backend/src/equilibrium/api/erros.py)

## Destinos externos e dados enviados

```mermaid
flowchart LR
    Chat["Fala do turno e contexto selecionado"] -->|Fala e contexto de crise, quando aplicável| Triagem["JEV · triagem"]
    Momento["Trecho validado do Momento"] -->|Trecho com filtro opcional| Classificacao["JEV · classificação emocional"]
    Chat -->|Histórico, Perfil e contexto recuperado| GroqChat["Groq · assistente"]
    Apoio["Busca de apoio próximo"] -->|Coordenadas e termos fixos de busca| Places["Google Places"]
    Agregado["Agregados do worker"] -->|Período e contagens| GroqA2["Groq · síntese"]
```
