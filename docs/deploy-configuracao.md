# Checklist de configuração de produção (G9)

Tudo o que precisa estar configurado antes de publicar o MedBot no VPS (CapRover). Cada item diz **o que quebra em silêncio** se for esquecido: vários não geram erro na subida, só um comportamento errado depois. A lista completa de variáveis do backend está em `backend/.env.example` (todas as chaves de `backend/app/core/config.py` constam lá).

## 1. Backend (variáveis de ambiente)

| Variável | Valor em produção | Se esquecer |
|---|---|---|
| `DEBUG` | `false` (o `.env.example` traz `true`) | Em `true` a API aceita a chave de exemplo, deixa o webhook do WhatsApp aberto sem token e o `/metrics` sem token. |
| `SECRET_KEY` | aleatória, 32 caracteres ou mais | Com `DEBUG=false` a API **recusa subir** (erro explícito). Atenção: o worker e o beat do Celery não validam; confira a mesma chave nos três. Trocar a chave invalida todos os tokens. |
| `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL` | endereços internos da rede do CapRover | O padrão aponta para `localhost`; a API sobe, mas toda chamada falha. |
| `ALLOWED_ORIGINS` | JSON com as origens HTTPS do portal e do admin | O navegador bloqueia as chamadas por CORS. |
| `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `MODEL_*` | chave e modelos do OpenRouter (em dev vale o Ollama) | O padrão aponta para o Ollama local: o chat responde erro. `OLLAMA_BASE_URL` e `MODEL_EMBED` continuam necessários para os embeddings do RAG. |
| `PRECOS_MODELOS` | JSON `{"modelo": {"input": ..., "output": ...}}` em dólares por token | Modelos de produção sem preço contam custo zero: o billing e os limites diários/mensais (`DAILY_LIMIT_USD`, `MONTHLY_LIMIT_USD`) nunca disparam. |
| `TRUSTED_PROXY` | `true` atrás do CapRover | Com `false` todo visitante tem o IP do proxy: `POST /chat/sessao` passa a devolver 429 após 20 sessões por hora **para a plataforma inteira**. Com `true` a API usa o último IP do `X-Forwarded-For`, o que só vale com **um** proxy confiável e a **porta da API não exposta** direto (publique só pelo proxy). Se entrar Cloudflare ou um segundo proxy, revisar. |
| `API_PUBLIC_URL` | `https://api.<dominio>` | Sem ela, fora do DEBUG, o logo da unidade não aparece na sala de vídeo. |
| `PORTAL_URL` | `https://portal.<dominio>` | O link da teleconsulta enviado ao paciente aponta para `localhost`. |
| `METRICS_TOKEN` | segredo aleatório | Fora do DEBUG, sem token o `GET /metrics` responde 404 e o Prometheus fica sem dados. O mesmo valor vai no scrape do Prometheus (`infra/observabilidade/configurar.py --apontar-backend` faz isso). |
| `SENTRY_DSN`, `SENTRY_AMBIENTE` | DSN do GlitchTip; ambiente `producao` | Vazio = erros não são reportados (sem aviso). |
| `TELECONSULTA_SALA_HORAS_APOS_FIM` | padrão 4 | Horas em que o paciente ainda entra na sala depois do fim do horário. |
| `TELECONSULTA_DOCUMENTOS_DIAS` | padrão 30 | Dias em que receita/atestado ficam baixáveis pelo link depois da consulta. |
| `APP_TIMEZONE`, `LEMBRETE_D1_HORA_INICIO/FIM` | fuso da unidade e faixa do lembrete | Fuso errado desloca os lembretes. |
| `CHAT_*` | padrões sensatos (ver `.env.example`) | Só ajustar se houver abuso ou LLM mais lento (mantenha `CHAT_LOCK_TTL_SEGUNDOS` >= `CHAT_LLM_TIMEOUT_SEGUNDOS`). |

## 2. WhatsApp (Evolution API)

1. `WHATSAPP_PROVIDER=evolution`, `EVOLUTION_API_URL` (endereço interno do Evolution no CapRover) e `EVOLUTION_API_KEY`.
2. `WHATSAPP_WEBHOOK_TOKEN`: segredo aleatório. O **mesmo valor** deve ser configurado no webhook do Evolution como header `X-Webhook-Token`. Se faltar, ou for diferente, com `DEBUG=false` todo webhook recebe 401 e nenhuma mensagem chega ao chat. Confirme que a versão do Evolution instalada aceita headers customizados no webhook.
3. **Instância por unidade.** Cada unidade precisa da sua `whatsapp_instance`; só `ADMIN_GLOBAL` define, e não há tela, script nem item no Postman para isso. Enquanto não houver, as mensagens recebidas são ignoradas ("instância desconhecida") e as enviadas caem na instância global `WHATSAPP_INSTANCE`:

```bash
# 1) token do ADMIN_GLOBAL
TOKEN=$(curl -s -X POST https://api.<dominio>/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"<admin-global>","senha":"<senha>"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

# 2) liga a instância do Evolution à unidade (id 1); a instância é única por unidade (409 se já usada)
curl -X PUT https://api.<dominio>/v1/admin/estabelecimentos/1/whatsapp-instance \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"instancia":"clinica-centro"}'

# para limpar: {"instancia": null}
```

O nome da instância é o mesmo criado no Evolution (QR Code escaneado) e o webhook dessa instância aponta para `https://api.<dominio>/v1/chat/webhook/whatsapp`.

## 3. Telemedicina: o host do Jitsi precisa ser o mesmo em três lugares

| Onde | Campo | Observação |
|---|---|---|
| Backend | `JITSI_BASE_URL` (+ `JITSI_APP_ID` e `JITSI_APP_SECRET` para exigir JWT nas salas) | Padrão `https://meet.jit.si`, que serve só para demonstração (exige login e corta chamadas embutidas em 5 minutos). |
| Portal | `public/config.json` → `jitsiHosts` (ex.: `["meet.<dominio>"]`, host com porta se houver) | Não precisa recompilar: o arquivo é lido ao abrir o app. |
| Admin | `src/app/environments/environment.prod.ts` → `jitsiOrigens` (ex.: `['https://meet.<dominio>']`, origem exata em https) | Vale **em tempo de compilação**: precisa de novo build. |

Os dois frontends vêm com `meet.jit.si`. Ao subir o Jitsi próprio (G29) e esquecer um dos três, o vídeo é recusado naquele lado, sem erro na API.

## 4. Frontends

- **Portal `public/config.json`** é entregue como `{}` e `environment.prod.ts` traz `estabelecimentoId: 1`. Defina `estabelecimentoId` da unidade que o portal atende (cada implantação/subdomínio tem o seu). Esquecido, o portal conversa e cadastra pacientes na unidade 1.
- **`apiUrl` e `wsUrl`** de produção são `/v1` e `/v1/chat/ws` (mesma origem). O proxy do CapRover/Nginx de cada frontend precisa encaminhar `/v1` (incluindo o upgrade de WebSocket em `/v1/chat/ws`) para a API. Sem isso, o app abre mas nenhuma chamada funciona. Confira que o `dist` não contém `localhost:8100`.
- Admin: `apiUrl: '/v1'` em `environment.prod.ts`, mesmo proxy.

## 5. Redis com persistência

O Redis guarda estado que não pode sumir: contadores de versão de token (`auth:tv:*`, que revogam sessões), limites de taxa, sessões de chat e ofertas pendentes do WhatsApp. Sem persistência, um reinício derruba a revogação de tokens (e força novo login de todos) e perde as conversas em andamento. Suba o Redis com AOF (`--appendonly yes`) e volume persistente. O `backend/docker-compose.yml` é de desenvolvimento; reproduza a opção no app do CapRover.

## 6. Verificação rápida depois do deploy

1. A API sobe com `DEBUG=false` (senão a `SECRET_KEY` está fraca).
2. `GET /health` responde 200; `GET /metrics` sem token responde 404 e com `Authorization: Bearer <METRICS_TOKEN>` responde 200.
3. Duas sessões de chat de IPs diferentes não compartilham o limite (prova de `TRUSTED_PROXY`).
4. Uma mensagem de teste pelo WhatsApp chega ao chat (webhook, token e instância da unidade).
5. Uma teleconsulta de demonstração abre nos dois frontends (host do Jitsi) e mostra o logo da unidade (`API_PUBLIC_URL`).
