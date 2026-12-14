# IA, chat e triagem

Esta página explica como uma mensagem do paciente percorre o pipeline de IA (`backend/app/services/ia/`): detecção de emergência, fluxo guiado de agendamento, escolha de modelo, billing, limites e canais de entrada. É para quem mantém o chat, ajusta prompts ou precisa entender custo e riscos do uso de LLM.

## Visão geral do pipeline

O `ChatService` (`backend/app/services/ia/chat_service.py`) é o orquestrador. O estado da conversa fica no Redis (`chat:session:<token>`, validade de 30 minutos, renovada a cada gravação); o banco guarda só o registro da sessão (`sessoes_chat`) e o consumo de tokens.

```mermaid
flowchart TD
    M[Mensagem do paciente<br/>WebSocket ou WhatsApp] --> L{Limites<br/>tamanho, taxa}
    L -- emergência passa sempre --> LK[Lock da sessão no Redis]
    LK --> E{Emergência?<br/>regras fixas, sem LLM}
    E -- sim --> SAMU[Orientação SAMU 192 ou CVV 188<br/>e bloqueio de agendamento]
    E -- não --> ST{Estado da máquina}
    ST -- coleta de nome, convênio, slots, contato, confirmação --> DIR[Resposta direta<br/>sem LLM]
    ST -- OUVINDO_SINTOMAS --> LLM[LLM via LangChain<br/>timeout e billing]
    LLM --> NX[Próximo estado<br/>especialidade validada]
    DIR --> SV[Salvar sessão no Redis]
    NX --> SV
```

Ordem exata em `processar_mensagem` e `_processar_mensagem`:

1. Mensagem acima do limite de caracteres é recusada; excesso de mensagens por hora também. **Emergência nunca é barrada** por tamanho ou taxa.
2. Lock por sessão (`SET NX` com validade curta) serializa mensagens da mesma conversa. Se estiver ocupado e a mensagem for emergência, o bloqueio é gravado numa chave própria (`chat:emergencia:<token>`), que `_carregar_sessao` aplica depois.
3. `classificar_emergencia` (regras e expressões regulares em `triagem.py`, com tratamento de negação e de expressões idiomáticas) roda **antes** de qualquer LLM. Detectada, a sessão fica bloqueada para agendamento até ser encerrada. Veja [Emergência e segurança do paciente](../seguranca/emergencia.md).
4. Estados que dependem do banco (`APRESENTANDO_SLOTS`, `OFERECENDO_FILA`, `COLETANDO_CONTATO`, `CONFIRMANDO`) têm tratadores próprios.
5. Estados de coleta têm resposta direta, sem custo de LLM.
6. Só então escolhe-se o modelo, monta-se o histórico, chama-se o LLM com timeout e registra-se o billing.

## Fluxo guiado de agendamento

A máquina de estados está em `backend/app/services/ia/state_machine.py`. O fluxo atual ("v2") é:

```mermaid
stateDiagram-v2
    [*] --> START
    START --> COLETANDO_NOME
    COLETANDO_NOME --> COLETANDO_CONVENIO
    COLETANDO_CONVENIO --> OUVINDO_SINTOMAS
    OUVINDO_SINTOMAS --> SUGERINDO_ESPECIALIDADE
    SUGERINDO_ESPECIALIDADE --> APRESENTANDO_SLOTS
    SUGERINDO_ESPECIALIDADE --> OFERECENDO_FILA
    APRESENTANDO_SLOTS --> COLETANDO_CONTATO
    APRESENTANDO_SLOTS --> OFERECENDO_FILA
    OFERECENDO_FILA --> COLETANDO_CONTATO
    OFERECENDO_FILA --> FINALIZADO
    COLETANDO_CONTATO --> CONFIRMANDO
    COLETANDO_CONTATO --> FINALIZADO
    CONFIRMANDO --> FINALIZADO
    FINALIZADO --> [*]
```

| Estado | O que acontece | LLM? |
|---|---|---|
| `START`, `COLETANDO_NOME` | Saudação fixa e captura do nome (extrai o nome de frases como "meu nome é...") | Não |
| `COLETANDO_CONVENIO` | Pergunta convênio e plano usando os convênios cadastrados da unidade; ou particular | Não |
| `OUVINDO_SINTOMAS` | Conversa sobre sintomas; a resposta do modelo é lida para identificar uma especialidade da lista real da unidade | Sim |
| `SUGERINDO_ESPECIALIDADE` | Paciente confirma que quer agendar (ou recusa e recebe orientação de urgência) | Não |
| `APRESENTANDO_SLOTS` | Busca horários livres (`AgendaService`); o paciente escolhe com `confirmar:<slot_id>` | Não |
| `OFERECENDO_FILA` | Sem horário livre: convida para a lista de espera (aviso pelo WhatsApp) | Não |
| `COLETANDO_CONTATO`, `CONFIRMANDO` | CPF e contato, modalidade presencial ou online, criação do atendimento | Não |
| `FINALIZADO` | Fim; a sessão pode ser encerrada | Não |

Na confirmação, o agendamento passa pela cota mensal da licença e pela tomada atômica do horário (`slot_reserva.py`). Atendimento online cria também a sala de teleconsulta e o link do paciente ([Telemedicina](telemedicina.md)). O relato de sintomas vira o **resumo de triagem** do profissional (`resumo_triagem.py`).

!!! note "Estados legados"
    Os estados da versão 1 (`COLETANDO_SINTOMAS`, `TRIAGEM`, `SUGESTAO_ESPECIALIDADE`, `ESCOLHA_*`, `CONFIRMACAO`) continuam no enum e na tabela de transições só para sessões já em andamento. Em sessões novas não aparecem.

## Modelos por etapa

O roteamento está em `ROUTING_RULES` (`backend/app/core/config.py`) e é resolvido por `router.selecionar_modelo`. Cada função usa uma variável de ambiente, então a troca entre local e produção é só configuração.

| Função (feature) | Variável do modelo | Padrão local (Ollama) | Onde é usada |
|---|---|---|---|
| `saudacao`, `coleta_dados`, `agendamento` | `MODEL_ECONOMICO` | `llama3.1:8b` | Conversa em `OUVINDO_SINTOMAS` e resumo de triagem |
| `triagem_clinica` | `MODEL_MEDICO` | `cniongolo/biomistral:latest` | Estados legados `TRIAGEM` e `SUGESTAO_ESPECIALIDADE` |
| `rag_protocolo` | `MODEL_RAG` | `cniongolo/biomistral:latest` | Reservado ao RAG |
| `caso_complexo` | `MODEL_PREMIUM` | `llama3.1:8b` | Reservado |
| Embeddings | `MODEL_EMBED` | `nomic-embed-text` | Ingestão de documentos (sempre pelo Ollama) |

Em desenvolvimento, `OPENROUTER_BASE_URL` aponta para o Ollama local (compatível com OpenAI) e não há custo de tokens. Em produção, aponta para o OpenRouter com a chave em `OPENROUTER_API_KEY`. O cliente é sempre `ChatOpenAI` do LangChain, com `max_tokens` de 500 na conversa e parâmetros por modelo em `prompts.py`. O prompt de conversa é montado com a lista de especialidades reais da unidade; a resposta de triagem é validada contra uma lista fixa (`ESPECIALIDADES_WHITELIST`), com "Clínica Geral" como padrão.

!!! warning "Divergência"
    `CLAUDE.md` e `docs/medbot_arquitetura.md` descrevem o BioMistral como o modelo da triagem clínica. No fluxo guiado atual, a conversa de sintomas usa a função `coleta_dados`, portanto o modelo econômico. O BioMistral só entra nos estados legados da versão 1.

!!! warning "Divergência"
    `docs/medbot_arquitetura.md` prevê uma classificação de intenção por LLM antes do roteador. O código tem `intent_classifier.py` (por palavras-chave, sem LLM), mas o `ChatService` não o chama. O mesmo vale para `sugestao.py` (sugestão de especialidade por palavras-chave).

## RAG com Qdrant

`backend/app/services/ia/rag.py` mantém a coleção `protocolos_clinicos` (vetores de 768 dimensões, compatíveis com `nomic-embed-text`). A ingestão divide o texto em blocos de 500 caracteres com sobreposição de 50. Todo ponto leva `estabelecimento_id` no conteúdo e todo `buscar_contexto` filtra por ele; o identificador do ponto também inclui a unidade, para que o mesmo documento em duas unidades não se sobrescreva. A busca devolve até 3 blocos com pontuação mínima 0,7.

Os endpoints são `POST /v1/rag/documentos` (ingestão, só administradores, restrita à unidade do token) e `GET /v1/rag/health`.

!!! warning "Divergência"
    A ingestão existe, mas nenhum ponto do chat chama `buscar_contexto`. Hoje o RAG não influencia as respostas do paciente.

## Billing de toda chamada de LLM

Regra inviolável do projeto: toda chamada de LLM é registrada por `billing.registrar_uso` (`backend/app/services/ia/billing.py`), que grava em `token_usage` o modelo, a função (`TRIAGEM`, `AGENDAMENTO`, `RAG`, `RESUMO`, `GERAL`), os tokens, o custo em dólares e a unidade. O custo vem de `MODEL_PRICING` (modelos locais custam zero), somado aos preços de produção informados em `PRECOS_MODELOS`. Modelo sem preço registra custo zero, gera aviso no log e incrementa `medbot_ia_modelo_sem_preco`.

No chat, a conversa é registrada como `GERAL` (ou `TRIAGEM` nos estados legados) e o resumo de triagem como `RESUMO`. O mesmo módulo oferece resumos por dia, modelo, função e ranking por unidade, usados pelos endpoints de billing e pelo painel. Limites e alertas: [Tarefas agendadas](workers.md).

## Limites do chat e lock da sessão

`backend/app/services/ia/limites_chat.py`, com valores em [Backend](backend.md#configuracao):

| Proteção | Como funciona |
|---|---|
| Mensagens por sessão | Contador por hora no Redis (`CHAT_MENSAGENS_POR_HORA`) |
| Tamanho da mensagem | Recusa acima de `CHAT_MENSAGEM_MAX_CARACTERES` (exceto emergência) |
| Sessões por IP | `POST /v1/chat/sessao` conta por IP (`CHAT_SESSOES_POR_HORA_POR_IP`); excedido devolve 429 |
| Lock por sessão | `SET NX` com validade (`CHAT_LOCK_TTL_SEGUNDOS`); a segunda mensagem espera até `CHAT_LOCK_ESPERA_SEGUNDOS` e depois recebe "ainda processando" |
| Timeout do LLM | `CHAT_LLM_TIMEOUT_SEGUNDOS`; estourou, o paciente recebe mensagem de espera |
| Falha do Redis | Limites e lock falham abertos, com aviso no log |

## Endpoints do chat

Definidos em `backend/app/api/v1/endpoints/chat.py`, todos públicos (a licença é validada na criação da sessão):

| Rota | Função |
|---|---|
| `POST /v1/chat/sessao` | Cria a sessão: exige unidade (do token ou do corpo), aplica limite por IP e valida licença |
| `WS /v1/chat/ws/{session_token}` | Conversa em tempo real. Cliente envia `{"mensagem": "..."}` ou `confirmar_slot_id`; servidor responde o resultado do `ChatService`. Falha do modelo vira mensagem de fallback sem fechar o socket; sessão expirada fecha com código 1000 |
| `POST /v1/chat/encerrar` | Apaga a sessão do Redis |
| `POST /v1/chat/webhook/whatsapp` | Entrada do WhatsApp; usa o mesmo `ChatService`. Ver [WhatsApp e notificações](mensageria.md) |
