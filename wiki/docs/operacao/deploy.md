# Deploy e produção

Esta página descreve o alvo de produção do MedBot, o checklist de configuração (nomes das variáveis, nunca os valores) e o que ainda falta para publicar. É para quem vai operar o servidor. A fonte do checklist é `docs/deploy-configuracao.md`; o plano de fases é a ADR-007.

!!! warning "Estado atual"
    O grupo **G9 Deploy** (tasks T47 a T50 do `TASK.md`) está em 0%. Não há Dockerfile de frontend, `railway.toml`, `vercel.json` nem pasta `infra/hostinger/` no repositório. O sistema roda hoje só em ambiente local; o que está pronto para produção é o `backend/Dockerfile`, o checklist abaixo e os compose de `infra/` (Jitsi, Prometheus e Grafana, GlitchTip).

## Alvo e fases (ADR-007)

| Fase | Onde | Para quê |
|---|---|---|
| 1. Demonstração | Railway (teste gratuito de 30 dias) | demo com zero configuração |
| 2. MVP | Hostinger KVM 4 (4 vCPU, 16 GB, 200 GB NVMe, Ubuntu 24.04, Campinas) com CapRover e Docker | produção do MedBot |
| 3. Plataforma | o mesmo KVM 4, com vários bots | custo de infraestrutura adicional praticamente zero |

Stack no VPS, tudo via CapRover e Docker: FastAPI, Celery worker e beat, PostgreSQL 16, Redis 7, Qdrant, Evolution API (WhatsApp) e os dois frontends servidos por Nginx. Trade-off aceito na ADR: PostgreSQL e Redis em contêiner no VPS, não serviços gerenciados. Os segredos ficam nas variáveis de ambiente do CapRover (ADR-008).

URLs previstas (a preencher depois do deploy): `portal.`, `admin.`, `api.` e `qdrant.` sob `medbot.<domínio>`; o vídeo usa um subdomínio próprio (ver Jitsi abaixo).

!!! warning "Divergência"
    A CONSTITUTION lista orquestração em Kubernetes (NKP Zello) e CI/CD no GitLab CI. O `CLAUDE.md` e a ADR-007 definem CapRover no Hostinger, e a única automação no repositório é o workflow `.github/workflows/wiki.yml`, que publica esta wiki. Vale o plano mais recente (CapRover); a CONSTITUTION não foi atualizada.

## O que falta (G9)

| Task | Entrega | Situação |
|---|---|---|
| T47 | Dockerfiles do backend e dos frontends, mais `infra/nginx/default.conf` com fallback de SPA | só `backend/Dockerfile` existe |
| T48 | `railway.toml` e `.env.railway.example` (demo) | não existe |
| T49 | `vercel.json` nos dois frontends | não existe |
| T50 | `infra/hostinger/` (captain-definition, `docker-compose.prod.yml`, compose do Evolution API, `setup.sh`) e execução do setup no VPS | não existe |

Roteiro de T50 no `TASK.md`: instalar Docker no VPS, instalar CapRover, configurar domínio e senha, publicar cada app pelo painel ou CLI e criar o app do Evolution API (QR Code do WhatsApp).

### Imagem do backend

O `backend/Dockerfile` usa build em dois estágios (`uv sync --frozen --no-dev`), roda como usuário sem privilégios e expõe a porta 8000 com `fastapi run`. Tem `HEALTHCHECK` em `GET /health`. O worker e o beat do Celery usam a **mesma imagem**, mas não servem HTTP: neles, desligue o healthcheck ou troque o comando, como o próprio Dockerfile avisa.

## Checklist de configuração de produção

Resumo do `docs/deploy-configuracao.md`, que continua sendo a referência completa. A lista de todas as variáveis está em `backend/.env.example`. Vários itens não geram erro na subida: só um comportamento errado depois.

### Backend

| Variável | O que fazer em produção | Se esquecer |
|---|---|---|
| `DEBUG` | `false` | em `true` a API aceita a chave de exemplo e deixa abertos o webhook do WhatsApp e o `/metrics` |
| `SECRET_KEY` | aleatória, 32+ caracteres, **a mesma** na API, no worker e no beat | com `DEBUG=false` a API recusa subir; worker e beat não validam; trocar a chave invalida todos os tokens |
| `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL` | endereços internos do CapRover | o padrão é `localhost`: a API sobe e toda chamada falha |
| `ALLOWED_ORIGINS` | origens HTTPS do portal e do painel (JSON) | CORS bloqueia o navegador |
| `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `MODEL_*` | gateway e modelos de produção (`OLLAMA_BASE_URL` e `MODEL_EMBED` seguem necessários para embeddings) | o padrão aponta para o Ollama local: o chat responde erro |
| `PRECOS_MODELOS` | preço por token de cada modelo de produção | modelo sem preço conta custo zero e os limites `DAILY_LIMIT_USD` e `MONTHLY_LIMIT_USD` nunca disparam |
| `TRUSTED_PROXY` | `true` atrás do CapRover, com a porta da API não exposta direto | com `false` todos os visitantes têm o IP do proxy e o limite de sessões de chat vale para a plataforma inteira; revisar se entrar Cloudflare ou segundo proxy |
| `API_PUBLIC_URL` | URL pública da API | o logo da unidade não aparece na sala de vídeo |
| `PORTAL_URL` | URL pública do portal | o link da teleconsulta enviado ao paciente aponta para `localhost` |
| `METRICS_TOKEN` | segredo aleatório, o mesmo no scrape do Prometheus | sem token, `GET /metrics` responde 404 e o Prometheus fica sem dados |
| `SENTRY_DSN`, `SENTRY_AMBIENTE` | DSN do GlitchTip; ambiente `producao` | erros não são reportados, sem aviso |
| `TELECONSULTA_SALA_HORAS_APOS_FIM`, `TELECONSULTA_DOCUMENTOS_DIAS` | opcionais (padrões 4 h e 30 dias) | janela de entrada na sala e de download de receita e atestado |
| `APP_TIMEZONE`, `LEMBRETE_D1_HORA_INICIO`, `LEMBRETE_D1_HORA_FIM` | fuso da unidade e faixa do lembrete | fuso errado desloca os lembretes |
| `CHAT_*` | padrões servem; ajustar só diante de abuso ou LLM lento (`CHAT_LOCK_TTL_SEGUNDOS` deve ser maior ou igual a `CHAT_LLM_TIMEOUT_SEGUNDOS`) | |

### WhatsApp (Evolution API)

1. `WHATSAPP_PROVIDER=evolution`, `EVOLUTION_API_URL` (endereço interno) e `EVOLUTION_API_KEY`.
2. `WHATSAPP_WEBHOOK_TOKEN`: o mesmo valor configurado no webhook do Evolution como cabeçalho `X-Webhook-Token`. Se faltar ou diferir, com `DEBUG=false` todo webhook recebe 401 e nenhuma mensagem chega ao chat. Confirme que a versão instalada do Evolution aceita cabeçalhos personalizados no webhook.
3. **Uma instância por unidade.** Só o `ADMIN_GLOBAL` associa a instância, por `PUT /v1/admin/estabelecimentos/{id}/whatsapp-instance` (não há tela, script nem item do Postman). Sem ela, as mensagens recebidas são ignoradas e as enviadas caem na instância global `WHATSAPP_INSTANCE`. O webhook de cada instância aponta para `/v1/chat/webhook/whatsapp` da API. Mais em [WhatsApp e notificações](../arquitetura/mensageria.md).

### Telemedicina: o host do Jitsi em três lugares

| Onde | Campo | Quando vale |
|---|---|---|
| Backend | `JITSI_BASE_URL` (mais `JITSI_APP_ID` e `JITSI_APP_SECRET` para exigir JWT nas salas) | em execução |
| Portal | `public/config.json`, campo `jitsiHosts` (host com porta, se houver) | em execução, sem recompilar |
| Painel | `src/app/environments/environment.prod.ts`, campo `jitsiOrigens` (origem exata em https) | **em compilação**: exige novo build |

O padrão dos dois frontends é `meet.jit.si`, que serve só para demonstração. Esquecer um dos três faz o vídeo ser recusado naquele lado, sem erro na API. A instalação do Jitsi no servidor (portas 80/TCP, 443/TCP e 10000/UDP) está em `infra/jitsi/README.md`. Veja [Telemedicina](../arquitetura/telemedicina.md).

### Frontends

- **Portal:** `public/config.json` é entregue como `{}` e `estabelecimentoId` vale 1 no `environment.prod.ts`. Defina o `estabelecimentoId` da unidade que o portal atende (cada implantação ou subdomínio tem o seu); esquecido, o portal conversa e cadastra pacientes na unidade 1.
- **`apiUrl` e `wsUrl`** de produção são `/v1` e `/v1/chat/ws` (mesma origem). O proxy de cada frontend (Nginx no CapRover) precisa encaminhar `/v1`, **incluindo o upgrade de WebSocket** em `/v1/chat/ws`, para a API. Sem isso o app abre mas nenhuma chamada funciona. Confira que o `dist` não contém `localhost:8100`.
- **Painel:** `apiUrl: '/v1'` em `environment.prod.ts`, com o mesmo proxy.

### Redis com persistência

O Redis guarda estado que não pode sumir: contadores de versão de token (que revogam sessões), limites de taxa, sessões de chat e ofertas pendentes do WhatsApp. Suba com AOF (`--appendonly yes`) e volume persistente; o `backend/docker-compose.yml` é de desenvolvimento e não faz isso. Sem persistência, um reinício derruba a revogação de tokens e força novo login de todos.

## Verificação depois do deploy

1. A API sobe com `DEBUG=false` (senão a `SECRET_KEY` está fraca).
2. `GET /health` responde 200; `GET /metrics` sem token responde 404 e com `Authorization: Bearer <METRICS_TOKEN>` responde 200.
3. Duas sessões de chat de IPs diferentes não compartilham o limite (prova de `TRUSTED_PROXY`).
4. Uma mensagem de teste pelo WhatsApp chega ao chat (webhook, token e instância da unidade).
5. Uma teleconsulta de demonstração abre nos dois frontends (host do Jitsi) e mostra o logo da unidade (`API_PUBLIC_URL`).

## Observabilidade em produção

As pilhas de `infra/observabilidade/` e `infra/glitchtip/` foram montadas e testadas em ambiente local. Subir no VPS depende do G9 (o `CLAUDE.md` registra "falta subir no VPS" para G29 e G30). Em produção o Prometheus precisa do `METRICS_TOKEN` e a API só deve ser publicada pelo proxy. Veja [Observabilidade](../arquitetura/observabilidade.md).

## Lacunas conhecidas

| Lacuna | Detalhe |
|---|---|
| Sem CI de aplicação | não há pipeline de testes, build ou deploy; a CONSTITUTION prevê "test → build → push → deploy" no GitLab CI, mas só existe o workflow da wiki (`.github/workflows/wiki.yml`) |
| Sem rotina de backup própria | nenhum script ou documento no repositório trata de `pg_dump`, snapshot do Qdrant ou cópia do Redis; a ADR-007 cita apenas os **backups semanais do plano do Hostinger**, que são do servidor inteiro. Defina e teste a restauração do PostgreSQL (dados clínicos) e do Qdrant (RAG) antes de entrar em produção |
| Dockerfiles dos frontends e Nginx | T47 pendente; sem eles não há como publicar os apps estáticos |
| Instância de WhatsApp por unidade | sem tela de administração; só pelo endpoint (ver acima) |
| Jitsi próprio no VPS | previsto no `infra/jitsi/README.md`, depende de subdomínio e das portas liberadas |
| Receita sem assinatura ICP-Brasil | a receita emitida vale só impressa e assinada (ADR-039) |
| Contadores de métricas em memória | ficam na memória da API (um worker); ao escalar para vários workers, reavaliar (ADR-040) |
