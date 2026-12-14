# Arquitetura: visão geral

Esta página mostra os componentes do MedBot, como eles se falam e quais tecnologias (e versões) o sistema usa. É o ponto de partida para quem vai mexer no código ou operar o deploy; as páginas seguintes da seção detalham cada parte.

## Componentes

O MedBot é um backend FastAPI único que atende dois frontends Angular e o webhook do WhatsApp. Estado de conversa, filas e cache ficam no Redis; dados de negócio no PostgreSQL; protocolos clínicos (RAG) no Qdrant. Tarefas periódicas rodam em um worker e um beat do Celery, a partir da mesma imagem da API.

```mermaid
flowchart LR
    subgraph Clientes
        P[Portal do paciente<br/>Angular, :4200]
        A[Painel admin<br/>Angular, :4201]
        W[WhatsApp do paciente]
    end
    W --> EV[Evolution API]
    EV -- webhook --> API
    P -- HTTPS e WebSocket --> API
    A -- HTTPS --> API
    subgraph Backend
        API[FastAPI<br/>backend/app]
        CW[Celery worker]
        CB[Celery beat]
    end
    API --> PG[(PostgreSQL)]
    API --> RD[(Redis)]
    API --> QD[(Qdrant)]
    API -- LangChain, API compatível com OpenAI --> LLM[Ollama local<br/>ou OpenRouter]
    API -- embeddings --> OL[Ollama]
    API -- JWT da sala --> JI[Jitsi próprio]
    API -- envio --> EV
    CB -- agenda --> RD
    RD -- fila --> CW
    CW --> PG
    CW --> EV
    API -- /metrics --> PR[Prometheus]
    PR --> GR[Grafana]
    GR -- leitura restrita --> PG
    API -. erros .-> GT[GlitchTip]
    CW -. erros .-> GT
    P -. vídeo .-> JI
```

| Componente | Função | Onde está no repositório |
|---|---|---|
| FastAPI | API REST `/v1`, WebSocket do chat, webhook do WhatsApp, `/health`, `/metrics` | `backend/app/` |
| PostgreSQL 16 | Dados de negócio, billing de IA, auditoria | `backend/docker-compose.yml` |
| Redis 7 | Sessão do chat, limites e locks, cache da licença, versão de token, fila do Celery, pendências de WhatsApp | `backend/app/core/redis.py` |
| Qdrant | Vetores dos protocolos clínicos, filtrados por unidade | `backend/app/services/ia/rag.py` |
| Celery worker e beat | Lembretes, fila de espera, reagendamento, avaliações, resumo ao médico, alerta de custo | `backend/app/workers/` |
| Ollama ou OpenRouter | Modelos de linguagem via `langchain-openai` (endpoint compatível com OpenAI); embeddings sempre pelo Ollama | `backend/app/services/ia/` |
| Jitsi Meet próprio | Vídeo das teleconsultas, com marca do MedBot e logo da unidade | `infra/jitsi/` |
| Evolution API | Provedor de WhatsApp (envio e webhook), uma instância por unidade | `backend/app/services/whatsapp/` |
| Prometheus e Grafana | Métricas e painel "MedBot — visão geral" | `infra/observabilidade/` |
| GlitchTip | Coleta de erros da API e do worker, sem dados pessoais | `infra/glitchtip/` |
| Portal e painel admin | Dois projetos Angular independentes | `frontend-portal/`, `frontend-admin/` |

## Fluxo de uma requisição

1. O frontend chama `/v1/...` com `Authorization: Bearer <JWT>`. O paciente anônimo no chat não tem JWT; a unidade vem do corpo da requisição.
2. `get_current_user` valida o JWT e confere no Redis se a versão do token ainda vale (revogação imediata).
3. `require_role` e `get_estabelecimento_id` aplicam o papel e o isolamento por unidade (o `estabelecimento_id` vem do token).
4. Nos routers de domínio, `verificar_licenca_ativa` bloqueia unidade sem licença válida (402 ou 403); a licença válida fica em cache por 60 s.
5. O endpoint chama um service (`backend/app/services/`), que usa os models SQLAlchemy. A sessão do banco confirma (`commit`) ao fim da requisição ou desfaz (`rollback`) se houver exceção.
6. Toda chamada a LLM grava uso e custo em `token_usage` pelo `billing`.

Detalhes em [Backend](backend.md), [IA, chat e triagem](ia.md) e [Multiunidade e licenças](multiunidade.md).

## Stack e versões

Versões lidas de `backend/pyproject.toml`, `backend/uv.lock` (resolvidas), `backend/docker-compose.yml`, `infra/*/docker-compose.yml` e dos `package.json` dos frontends.

| Camada | Tecnologia | Versão |
|---|---|---|
| Linguagem | Python | 3.12 ou superior |
| Gerenciador de pacotes | uv | `uv.lock` versionado |
| Framework web | FastAPI | 0.135.3 (mínimo 0.135) |
| ORM | SQLAlchemy 2.0 assíncrono com `asyncpg` | 2.0.49 e 0.31.0 |
| Migrações | Alembic | 1.18.4 |
| Configuração | pydantic-settings | 2.13.1 |
| IA | LangChain, `langchain-openai`, `langchain-ollama` | 1.2.15, 1.1.12, 1.0.1 |
| Vetores | `qdrant-client` | 1.17.1 |
| Redis (cliente) | `redis` | 6.4.0 |
| Tarefas | Celery com Redis | 5.6.3 |
| Logs | structlog | 25.5.0 |
| Erros | `sentry-sdk` (GlitchTip) | 2.57.0 |
| Métricas | `prometheus-client` e `prometheus-fastapi-instrumentator` | 0.26.0 e mínimo 7.1 |
| PDF | `fpdf2` (Pillow vem como dependência dele) | 2.9.0 |
| Testes | pytest, pytest-asyncio (`asyncio_mode = "auto"`), httpx, ruff | mínimos no `pyproject.toml` |
| PostgreSQL | imagem `postgres` | 16 |
| Redis | imagem `redis` | 7-alpine |
| Qdrant | imagem `qdrant/qdrant` | `latest` |
| Prometheus e Grafana | imagens | v3.5.0 e 12.1.1 |
| GlitchTip | imagem (com Postgres 17 e Valkey 8 próprios) | 7.0.0 |
| Frontends | Angular, TypeScript, Vitest | 21.2, 5.9, 4.1 |
| Painel admin | Angular Material e Chart.js | 21.2 e 4.4 |

!!! warning "Divergência"
    `pyproject.toml` ainda lista `twilio`, e `config.py` tem as variáveis `TWILIO_*`, mas nenhum código usa Twilio. O código de acesso do paciente sai por WhatsApp. Veja [WhatsApp e notificações](mensageria.md).

## Mapa da seção

| Página | Assunto |
|---|---|
| [Backend](backend.md) | Camadas, pastas, dependências de autenticação, configuração, logs, erros |
| [Modelo de dados](dados.md) | Tabelas, relações, índices e migrações |
| [IA, chat e triagem](ia.md) | Pipeline do chat, modelos, RAG, billing, limites |
| [Multiunidade e licenças](multiunidade.md) | Unidades, licença, cotas, vocabulário, convênios |
| [Telemedicina](telemedicina.md) | Jitsi, sala, termo, sala de espera |
| [WhatsApp e notificações](mensageria.md) | Provedores, webhook, código de login, ofertas |
| [Tarefas agendadas](workers.md) | Celery, agenda e idempotência |
| [Observabilidade](observabilidade.md) | Health, métricas, painéis, erros, cache |
