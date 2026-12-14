# Backend

Esta página descreve como o backend FastAPI (`backend/app/`) é organizado: camadas, pastas, dependências de autenticação, configuração, logs, inicialização e tratamento de erros. Serve a quem vai criar endpoints ou serviços novos e precisa seguir os padrões do projeto.

## Camadas

O fluxo é sempre `endpoint → service → model`. Os endpoints só validam entrada (schemas Pydantic), aplicam dependências de segurança e traduzem exceções de negócio em HTTP. A regra de negócio fica nos services, que usam a sessão assíncrona do SQLAlchemy 2.0 (`Mapped[]`).

```mermaid
flowchart LR
    R[api/v1/endpoints<br/>rotas e HTTPException] --> S[services<br/>regras de negócio]
    S --> M[models<br/>SQLAlchemy 2.0]
    R --> SC[schemas<br/>Pydantic]
    R --> D[api/v1/dependencies.py<br/>JWT, papel, unidade, licença]
    S --> C[core<br/>config, cache, redis, tempo]
```

## Mapa de pastas

| Pasta ou arquivo | Conteúdo |
|---|---|
| `backend/app/main.py` | Criação do `FastAPI`, CORS, `lifespan`, `/health`, `/health/ready`, instalação das métricas |
| `backend/app/api/v1/router.py` | Monta o `api_router` com todos os routers sob o prefixo `/v1` |
| `backend/app/api/v1/dependencies.py` | Dependências de autenticação, papel, unidade e licença |
| `backend/app/api/v1/endpoints/` | Um módulo por área: `auth`, `agenda`, `chat`, `telemedicina`, `casos`, `billing`, `rag`, `recepcao`, `relatorios` e outros |
| `backend/app/services/` | Regras de negócio. Subpastas `ia/` (chat, triagem, RAG, billing) e `whatsapp/` (provedores) |
| `backend/app/models/` | Tabelas SQLAlchemy. `__init__.py` importa todas para o mapper resolver relações |
| `backend/app/schemas/` | Modelos Pydantic de entrada e saída |
| `backend/app/workers/` | App Celery e as tarefas agendadas |
| `backend/app/core/` | Configuração, banco, Redis, cache, segurança (JWT e bcrypt), logs, métricas, erros, fuso e IP |
| `backend/alembic/` | Migrações |
| `backend/scripts/` | `seed.py`, `demo_teleconsulta.py` e scripts de teste de jornada |
| `backend/tests/` | Testes (pytest, `asyncio_mode = "auto"`) |

## Dependências de autenticação

Todas ficam em `backend/app/api/v1/dependencies.py`.

| Dependência | O que faz |
|---|---|
| `get_current_user` | Valida o JWT (HS256), exige `type == "access"` e consulta a versão do token no Redis. Versão diferente da vigente significa sessão encerrada (401) |
| `require_role(*papeis)` | Fábrica que devolve 403 se o papel do token não está na lista |
| `require_staff` e `require_staff_sem_medico` | Atalhos para a equipe (`ADMIN_GLOBAL`, `ADMIN_ESTABELECIMENTO`, `RECEPCIONISTA`, `MEDICO`); o paciente (`PACIENTE_EXTERNO`) fica de fora |
| `get_cliente_atual` | Para rotas `/paciente/*`: resolve o cliente pelo `sub` opaco (`cliente:<id>`) e pela unidade do token; paciente desativado perde acesso na hora |
| `get_profissional_restrito` | Para `MEDICO`, devolve o `profissional_id` do token (403 se não houver vínculo); outros papéis recebem `None` |
| `get_estabelecimento_id` e `require_estabelecimento` | Devolvem a unidade do token. `ADMIN_GLOBAL` sem unidade no token pode mandar o header `X-Estabelecimento-ID`; sem ele, 400 |
| `get_estabelecimento_id_opcional` | Igual, mas `ADMIN_GLOBAL` sem contexto recebe `None` (modo "todas as unidades") |
| `get_estabelecimento_id_chat` | Opcional, para criar sessão de chat: sem token devolve `None` e a unidade vem do corpo |
| `verificar_licenca_ativa` | Exige licença válida da unidade (402 sem licença ou expirada, 403 suspensa) |
| `require_quota_medico` e `require_quota_consulta` | Bloqueiam criação quando a cota do plano acabou (402) |

A revogação de token usa `backend/app/services/sessao_token.py`: cada token carrega o claim `tv`; desativar o usuário ou trocar a senha incrementa a versão no Redis. Se o Redis estiver fora, a checagem é ignorada (fail-open, com log). O isolamento entre unidades é tratado em [Isolamento entre unidades](../seguranca/isolamento.md) e a autenticação em [Autenticação e papéis](../seguranca/autenticacao.md).

## Montagem dos routers e licença

`backend/app/api/v1/router.py` separa os routers em três grupos:

- **Sem verificação de licença:** `auth`, `estabelecimentos`, `licenca`, `acoes`, `billing`, `admin_dashboard`, `admin_plataforma`, `admin_usuarios` e `rag`. Precisam funcionar para quem está com licença vencida (por exemplo, ver a própria licença).
- **Com `dependencies=[Depends(verificar_licenca_ativa)]`:** convênios, especialidades, profissionais, clientes, agenda, paciente, tipos de atendimento, recepção, painel do profissional, casos, fila de espera, relatórios e as rotas de telemedicina da equipe. Também as rotas de carteirinha e de vínculo profissional e catálogo, definidas no próprio `router.py`.
- **Públicos:** `chat` (HTTP e WebSocket) e as rotas `publico` e `salas` da telemedicina. O chat valida a licença dentro de `criar_sessao`, pela unidade da sessão; a página da teleconsulta é autorizada pelo token do link.

## Configuração

`backend/app/core/config.py` define `Settings` (pydantic-settings), lida do ambiente e do `.env`, sem diferenciar maiúsculas. Só nomes aqui; valores ficam fora da documentação.

| Grupo | Variáveis | Significado |
|---|---|---|
| App | `DEBUG`, `APP_NAME` | Modo de desenvolvimento (liga `/docs` e logs legíveis) e nome da API |
| Infra | `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL` | Conexões com Postgres, Redis e Qdrant |
| Segurança | `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `ALLOWED_ORIGINS`, `TRUSTED_PROXY` | Chave do JWT, validade dos tokens, CORS, confiança no `X-Forwarded-For` |
| IA | `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OLLAMA_BASE_URL`, `MODEL_ECONOMICO`, `MODEL_MEDICO`, `MODEL_PREMIUM`, `MODEL_RAG`, `MODEL_EMBED` | Endpoint e chave do LLM, endpoint de embeddings e o modelo de cada função |
| Custo | `DAILY_LIMIT_USD`, `MONTHLY_LIMIT_USD`, `ALERT_THRESHOLD_PCT`, `PRECOS_MODELOS` | Limites e alerta de custo (padrões; o ADMIN_GLOBAL pode sobrescrever no banco) e preços de modelos de produção |
| Chat | `CHAT_MENSAGENS_POR_HORA`, `CHAT_MENSAGEM_MAX_CARACTERES`, `CHAT_LLM_TIMEOUT_SEGUNDOS`, `CHAT_SESSOES_POR_HORA_POR_IP`, `CHAT_LOCK_TTL_SEGUNDOS`, `CHAT_LOCK_ESPERA_SEGUNDOS` | Limites do chat público e lock por sessão |
| Tempo | `APP_TIMEZONE`, `LEMBRETE_D1_HORA_INICIO`, `LEMBRETE_D1_HORA_FIM` | Fuso padrão e faixa horária do lembrete D-1 |
| WhatsApp | `WHATSAPP_PROVIDER`, `EVOLUTION_API_URL`, `EVOLUTION_API_KEY`, `WHATSAPP_INSTANCE`, `WHATSAPP_WEBHOOK_TOKEN` | Provedor, endereço e chave da Evolution API, instância global de reserva e segredo do webhook |
| Telemedicina | `JITSI_BASE_URL`, `JITSI_APP_ID`, `JITSI_APP_SECRET`, `PORTAL_URL`, `API_PUBLIC_URL`, `TELECONSULTA_SALA_HORAS_APOS_FIM`, `TELECONSULTA_DOCUMENTOS_DIAS` | Servidor de vídeo, URLs públicas e prazos do link do paciente |
| Observabilidade | `METRICS_TOKEN`, `SENTRY_DSN`, `SENTRY_AMBIENTE`, `SENTRY_AMOSTRAGEM_TRACES` | Proteção do `/metrics` e envio de erros |
| E-mail | `SENDGRID_API_KEY`, `SENDGRID_FROM_EMAIL` | Envio de e-mail transacional |
| Sem uso | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` | Declaradas, mas nenhum código as lê |

Além das variáveis, o mesmo arquivo guarda constantes de negócio: `ROUTING_RULES` (modelo por função de IA), `PLANO_QUOTAS` (cotas por plano), `TRIAL_DIAS`, `MODEL_PRICING` (preço por modelo) e `FEATURES`. `validar_configuracao` recusa subir fora do modo debug com a `SECRET_KEY` de exemplo ou com menos de 32 caracteres.

## Logs

`backend/app/core/logging.py` configura o structlog: JSON em produção, console legível em `DEBUG`. Um processador mascara dados pessoais em todo evento antes de gravar, descendo em dicionários e listas (com proteção contra ciclos e profundidade) e convertendo exceções em texto mascarado. Os padrões (CPF, e-mail, telefone, JWT, parâmetros de SQL) são definidos em `backend/app/core/erros.py`, o mesmo módulo que limpa os eventos enviados ao GlitchTip. Se algo inesperado ocorrer no mascaramento, os valores saem como `[oculto]`. Nunca use `print()`; use `structlog.get_logger`. Detalhes de LGPD em [LGPD e dados pessoais](../seguranca/lgpd.md).

## Inicialização (lifespan)

`main.py` usa `lifespan` (nunca `@app.on_event`). Na subida:

1. `setup_logging(debug)`.
2. `validar_configuracao` (chave JWT insegura derruba a API fora do debug).
3. `get_whatsapp_provider()`: `WHATSAPP_PROVIDER` inválido derruba o startup.
4. `validar_modelos_ollama()`: só quando o endpoint é o Ollama local; compara os modelos configurados com `/api/tags` e apenas registra alerta se faltar algum (não interrompe).

Fora do `lifespan`, o módulo liga o envio de erros (`erros.iniciar("api")`), instala o CORS (origens do portal, do painel e do servidor Jitsi), inclui o router em `/v1` e instala as métricas. `/docs` e `/redoc` só existem com `DEBUG=true`.

## Tratamento de erros

- Services levantam exceções de domínio próprias (por exemplo `SlotIndisponivelError`, `QuotaConsultasExcedidaError`, `ConsentimentoPendenteError`). O endpoint captura e traduz: não encontrado em 404, conflito de estado em 409, cota ou licença em 402, papel em 403.
- Não há `exception_handler` global; cada endpoint faz o seu `try/except`.
- A sessão do banco (`get_db`) confirma ao fim da requisição e faz `rollback` se qualquer exceção sair do endpoint.
- Redis e cache nunca derrubam uma requisição: cache, limites do chat, lock da sessão e revogação de token falham abertos e só registram aviso.
- Chat: falha do modelo ou da infra vira a mensagem de fallback ao paciente (no WebSocket, a conversa continua); timeout do LLM tem mensagem própria.
- Erros não tratados chegam ao GlitchTip (com `SENTRY_DSN`), já sem dados pessoais.
