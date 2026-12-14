# Operação

Esta seção reúne o que é preciso para rodar, testar e publicar o MedBot: como montar o ambiente local, como executar os testes e o que falta e o que conferir para o deploy em produção. É para quem desenvolve e para quem opera o servidor.

## Visão geral

| Ambiente | Onde roda | Estado |
|---|---|---|
| Desenvolvimento | máquina do desenvolvedor: Docker (PostgreSQL, Redis, Qdrant), backend com `uv`, frontends com `ng serve`, Ollama local | funcional; ver [Ambiente local](ambiente-local.md) |
| Demonstração | Railway (fase 1 da ADR-007) | planejado (T48), sem arquivos no repositório |
| Produção (MVP) | Hostinger KVM 4 com CapRover e Docker (fase 2) | **não implantado**: o grupo G9 (T47 a T50) está pendente; ver [Deploy e produção](deploy.md) |

## Componentes que rodam

```mermaid
flowchart LR
    P[Portal Angular] -->|/v1 REST + WebSocket| API[API FastAPI]
    A[Painel Angular] -->|/v1 REST| API
    API --> PG[(PostgreSQL 16)]
    API --> R[(Redis 7)]
    API --> Q[(Qdrant)]
    API --> L[LLM: Ollama em dev, OpenRouter em produção]
    API --> W[Evolution API - WhatsApp]
    C[Celery worker e beat] --> R
    C --> PG
    API -.métricas.-> Pr[Prometheus + Grafana]
    API -.erros.-> G[GlitchTip]
    API --> J[Jitsi Meet próprio]
```

Os serviços de apoio opcionais ficam em `infra/`: `infra/jitsi/` (vídeo da telemedicina), `infra/observabilidade/` (Prometheus e Grafana) e `infra/glitchtip/` (erros). Cada um tem um `configurar.py` que gera o `.env` e um `docker-compose.yml` próprio; a arquitetura está em [Observabilidade](../arquitetura/observabilidade.md) e [Telemedicina](../arquitetura/telemedicina.md).

## Páginas

- [Ambiente local](ambiente-local.md): subir a infraestrutura, o backend, os frontends, o Ollama e os serviços opcionais, com os cuidados de Windows.
- [Testes](testes.md): como rodar os testes do backend (pytest) e dos frontends (Vitest, Playwright) e a política de TDD.
- [Deploy e produção](deploy.md): alvo (Hostinger + CapRover), checklist de configuração de produção, o que ainda não existe e as lacunas de backup e CI.

## Referências no repositório

| Arquivo | Para quê |
|---|---|
| `CLAUDE.md` | comandos do ambiente local e resumo das regras |
| `README.md` | stack, comandos básicos e links locais |
| `backend/.env.example` | todas as variáveis de ambiente do backend (copie para `.env`) |
| `docs/deploy-configuracao.md` | checklist de configuração de produção |
| `docs/decisoes-tecnicas.md` | ADRs (ver [Decisões técnicas](../desenvolvimento/decisoes.md)) |
| `postman/` | coleção e ambiente do Postman para a API |
| `backend/scripts/` | `seed.py`, `demo_teleconsulta.py`, `testar_jornada.py` e `testar_jornada.sh` |
| `tools/video/` | scripts Node de gravação de vídeos explicativos e de sondas do Jitsi e do Grafana |

!!! warning "Divergência"
    O `README.md` está desatualizado em relação ao `CLAUDE.md` e ao `TASK.md`: mostra 95% e 124/129 tasks, com G14, G15 e G23 em andamento e G24 em backlog. O `CLAUDE.md` indica 97% e 150/154; o `TASK.md` indica 90% e 150/167, porque passou a contar as tasks de G32 (EVS Saúde Digital). Em todos, a pendência de produção é o G9.
