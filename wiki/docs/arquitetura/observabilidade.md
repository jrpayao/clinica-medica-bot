# Observabilidade

Esta página mostra como acompanhar o MedBot em execução: verificações de saúde, métricas no Prometheus, painéis no Grafana, captura de erros no GlitchTip e o cache em Redis. É para quem opera o sistema e precisa saber onde olhar quando algo falha ou fica caro.

## Verificações de saúde

Definidas em `backend/app/main.py`, fora do prefixo `/v1`:

| Rota | Uso | Resposta |
|---|---|---|
| `GET /health` | Vivacidade: o processo está de pé. É a usada pelo `HEALTHCHECK` do Dockerfile | `{"status": "ok"}` |
| `GET /health/ready` | Prontidão: faz `SELECT 1` no banco, `PING` no Redis e consulta `/readyz` do Qdrant | 200 com `status: ok` quando banco **e** Redis respondem; 503 caso contrário. O Qdrant aparece em `componentes` mas é só informativo e não derruba a prontidão |

Falhas de componente são registradas no log com o tipo do erro, sem detalhes sensíveis.

## Métricas (`/metrics`)

`backend/app/core/metricas.py` usa `prometheus-fastapi-instrumentator` (requisições, erros e latência por rota, excluindo `/metrics` e `/health`) e publica contadores próprios.

| Métrica | O que conta |
|---|---|
| `http_requests_total`, `http_request_duration_*` | Requisições por rota, método e faixa de status; latência |
| `medbot_ia_tokens_total{modelo,feature,tipo}` | Tokens de entrada e de saída |
| `medbot_ia_chamadas_total`, `medbot_ia_custo_usd_total` | Chamadas e custo estimado de IA |
| `medbot_ia_latencia_segundos{feature}` | Tempo de resposta do modelo |
| `medbot_ia_modelo_sem_preco_total{modelo}` | Chamadas a modelo sem preço cadastrado (custo aparece zerado) |
| `medbot_cache_total{area,resultado}` | Acerto, falta e erro do cache por área |
| `medbot_celery_fila_tamanho` | Tarefas esperando na fila do Celery (-1 se o Redis está fora) |

Acesso: com `METRICS_TOKEN` definido, a rota exige `Authorization: Bearer <token>` (401 se faltar). **Sem token, a rota só existe em `DEBUG`**; fora dele responde 404. Em produção ela deve ficar acessível apenas à rede interna do Prometheus. Os contadores vivem na memória do processo: a API roda com um worker do uvicorn, e mais de um exigiria o modo multiprocesso do `prometheus_client`; reiniciar a API zera os totais (o Prometheus lida com isso nas taxas).

Os registros de IA são alimentados por `billing.registrar_uso` ([IA, chat e triagem](ia.md)). Modelos de produção precisam de preço em `PRECOS_MODELOS` para o custo sair certo.

## Prometheus e Grafana (`infra/observabilidade/`)

- `docker-compose.yml` sobe `prom/prometheus` (retenção padrão de 30 dias, porta publicada só em `127.0.0.1:9090`) e `grafana/grafana` (porta 3000, cadastro e acesso anônimo desligados, idioma e fuso configurados). O token do `/metrics` é montado como arquivo no Prometheus.
- `configurar.py` gera o `.env`, aplica o usuário de banco de leitura (`--aplicar-banco`) e grava `METRICS_TOKEN` no backend (`--apontar-backend`).
- O painel **MedBot — visão geral** (`grafana/dashboards/medbot.json`) é provisionado como página inicial.

| Bloco do painel | Conteúdo | Fonte |
|---|---|---|
| API | Requisições por minuto, erros 5xx e 4xx, mediana e p95 de latência, rotas mais lentas | Prometheus |
| Inteligência artificial | Custo, tokens e chamadas no período, chamadas sem preço, tokens por hora por modelo, latência, uso por unidade | Banco e Prometheus |
| Cache e fila | Acerto do cache, falhas do Redis, fila do Celery | Prometheus |
| Operação | Agendamentos criados por dia, por canal | Banco |

**Privacidade.** O Grafana lê o banco com o usuário `grafana_leitura`, somente leitura e restrito a colunas sem dado de paciente: em `token_usage` (modelo, tipo, tokens, custo, data, unidade), `estabelecimentos` (nome e se está ativo) e `atendimentos` (status, canal, modalidade, motivo de cancelamento, data e unidade). Nome, CPF, telefone, sintomas e observações ficam inacessíveis.

**Produção.** Publique só o Grafana (atrás do HTTPS do CapRover); Prometheus e `/metrics` ficam na rede interna; troque o alvo `host.docker.internal:8100` no `prometheus.yml` pelo serviço da API. Consumo estimado: 300 a 500 MB para os dois serviços.

!!! warning "Divergência"
    Não há alertas por e-mail ou mensagem no Grafana ou no alerta de custo: o painel mostra, mas não avisa. Só os erros avisam, pelo GlitchTip.

## Erros: GlitchTip (compatível com Sentry)

`backend/app/core/erros.py` liga o SDK do Sentry quando `SENTRY_DSN` está definido (vazio desliga). A API chama `erros.iniciar("api")` e o worker, `erros.iniciar("worker")`. Trocar o `SENTRY_DSN` basta para usar o Sentry pago no lugar do GlitchTip.

Antes de qualquer evento sair do servidor, `limpar_evento` mascara CPF, e-mail, telefone, JWT e tokens, o código do link da teleconsulta (`/teleconsulta/[oculto]`) e os valores de consultas SQL em erros do SQLAlchemy (`[parameters: [oculto]]`). Além disso:

- descarta corpo de requisição e cookies, e remove os cabeçalhos `Authorization`, `Cookie` e chaves de API;
- roda sem variáveis locais e sem identificação do usuário (`send_default_pii=False`);
- limpa também os rastros (breadcrumbs).

Limite conhecido: um nome de paciente escrito à mão numa mensagem de erro não pode ser reconhecido; as mensagens de erro do código não devem citar nomes. Mais em [LGPD e dados pessoais](../seguranca/lgpd.md).

A infraestrutura fica em `infra/glitchtip/`: contêiner único `glitchtip/glitchtip:7.0.0` (páginas, recebimento e tarefas) com Postgres e Valkey próprios, em `http://localhost:8020`. `configurar.py --preparar --apontar-backend` cria o administrador, a organização **MedBot**, o projeto **medbot-api** e o alerta "Erro novo" por e-mail (sem SMTP, o e-mail só aparece no log do contêiner). Retenção padrão de 30 dias. Em produção, publique a porta 8020 atrás do HTTPS e o backend precisa alcançar o endereço.

## Cache em Redis

`backend/app/core/cache.py` guarda JSON com validade (prefixo `cache:`). Regra: **o cache nunca derruba nada**; se o Redis falhar ou devolver valor inválido, a leitura vai direto ao banco e o erro vai só para o log. Quem altera o dado de origem apaga a chave; a validade limita o tempo de um valor desatualizado. Cada leitura alimenta `medbot_cache_total`.

| Área | Chave | Validade | Invalidação |
|---|---|---|---|
| Licença válida | `cache:licenca:<unidade>` | 60 s (`TTL_LICENCA`) | Toda alteração de licença apaga antes e depois do commit |

!!! warning "Divergência"
    O docstring de `metricas.py` cita cache de "licença, catálogo do chat, relatórios", mas o código só tem a área `licenca`. O README de `infra/observabilidade` confirma: "hoje só a licença".

Outros usos do Redis (sessão do chat, limites, lock, versão de token, pendências de WhatsApp) não passam por `cache.py`; estão em [Backend](backend.md), [IA, chat e triagem](ia.md) e [WhatsApp e notificações](mensageria.md).
