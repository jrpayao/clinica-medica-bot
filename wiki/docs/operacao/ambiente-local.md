# Ambiente local

Passo a passo para subir o MedBot na máquina de desenvolvimento: infraestrutura em Docker, backend, banco populado, frontends, modelos de IA e os serviços opcionais (vídeo, métricas e erros). Os comandos vêm do `CLAUDE.md` (seção "AMBIENTE LOCAL") e do `README.md`; as notas de Windows foram observadas na prática.

## Pré-requisitos

| Ferramenta | Para quê |
|---|---|
| Docker Desktop | PostgreSQL, Redis, Qdrant e os serviços opcionais |
| `uv` | gerenciador de pacotes Python do backend (nunca `pip`; Python 3.12) |
| Node.js e npm | frontends Angular 21 (`packageManager: npm@11.6.2`) |
| Angular CLI (`ng`) | opcional: os `package.json` têm `npm start` |
| Ollama | LLM local (em produção o gateway é o OpenRouter) |
| Python 3 | scripts de configuração em `infra/` |

## 1. Infraestrutura (PostgreSQL, Redis, Qdrant)

```bash
cd backend && docker compose up -d
```

O `backend/docker-compose.yml` sobe três contêineres: `postgres:16` (porta 5432, banco e usuário `medbot`), `redis:7-alpine` (6379) e `qdrant/qdrant` (6333 e 6334), com volumes para o PostgreSQL e o Qdrant. É um compose de **desenvolvimento**: o Redis não tem persistência ligada (em produção precisa ter; ver [Deploy](deploy.md)).

## 2. Configuração do backend

Copie `backend/.env.example` para `backend/.env` e ajuste. O exemplo traz `DEBUG=true` e aponta para o Ollama local; todas as chaves de `backend/app/core/config.py` constam nele. Nunca versione o `.env`.

## 3. Migrações e backend

```bash
cd backend
uv run alembic upgrade head                  # cria/atualiza o schema
uv run fastapi dev app/main.py --port 8100   # API em http://localhost:8100
```

- O schema é gerenciado só pelo Alembic (nunca `create_all`); rode `alembic upgrade head` em banco novo e depois de trazer migrações novas.
- Use `--port 8100`: os frontends em desenvolvimento apontam para `http://localhost:8100/v1`. O comando do `CLAUDE.md` omite a porta, mas o `README.md` e os links do projeto usam 8100.
- A documentação interativa fica em `http://localhost:8100/docs`.
- Na subida, a API valida se os modelos do Ollama configurados estão instalados e avisa no log quando faltam (`ollama_modelos_ausentes`).

## 4. Dados de demonstração (seed)

```bash
cd backend && uv run python scripts/seed.py
```

!!! danger "O seed apaga os dados"
    O primeiro passo do script é um `TRUNCATE ... RESTART IDENTITY CASCADE` em **todas** as tabelas do schema `public`, exceto `alembic_version`. Use só em banco de desenvolvimento e nunca em um ambiente com dados que importem.

O seed cria uma rede com duas unidades (Hospital São Lucas, id 1, e Clínica Vida, id 2) com licença ativa, especialidades, profissionais com vínculo em mais de uma unidade, slots dos próximos dias úteis, clientes com carteirinha de convênio, convênios com planos, catálogo de serviços, atendimentos de hoje e dos próximos dias, e usuários internos (`ADMIN_GLOBAL`, administradores de unidade e recepcionistas). Os e-mails e senhas de login ficam no próprio script; esta wiki não os reproduz.

Outros scripts úteis em `backend/scripts/`:

| Script | Uso |
|---|---|
| `demo_teleconsulta.py` | cria uma teleconsulta de demonstração que começa em minutos (a sala só abre 30 min antes do horário): `uv run python scripts/demo_teleconsulta.py [email-do-profissional] [minutos]` |
| `testar_jornada.py` e `testar_jornada.sh` | percorrem a jornada do usuário contra a API em `localhost:8100` |

## 5. Tarefas assíncronas (opcional)

Lembretes, reagendamento, avaliação, resumo ao médico e alertas de custo rodam no Celery (`backend/app/workers/`, aplicação em `app.workers.celery_app`). Para exercitá-los localmente é preciso subir um worker e o beat apontando para essa aplicação. Veja [Tarefas agendadas](../arquitetura/workers.md).

## 6. Frontends

```bash
# Portal do paciente: http://localhost:4200
cd frontend-portal && npm ci && npx ng serve --port 4200

# Painel administrativo: http://localhost:4201
cd frontend-admin && npm ci --legacy-peer-deps && npx ng serve --port 4201
```

Em ambos, `npm start` também funciona (o do painel já fixa a porta 4201). O portal lê `public/config.json` ao iniciar (entregue como `{}`; vale o `environment.ts`). Detalhes em [Frontends](../frontends/index.md).

## 7. Modelos de IA (Ollama)

```bash
ollama serve   # http://localhost:11434
ollama pull llama3.1:8b
ollama pull cniongolo/biomistral:latest
ollama pull nomic-embed-text
```

| Modelo | Uso (ADR-009 e ADR-010) |
|---|---|
| `llama3.1:8b` | saudação, coleta de dados e agendamento (`MODEL_ECONOMICO`, `MODEL_PREMIUM`) |
| `cniongolo/biomistral:latest` | triagem clínica e RAG (`MODEL_MEDICO`, `MODEL_RAG`) |
| `nomic-embed-text` | embeddings do RAG no Qdrant (`MODEL_EMBED`) |

Em desenvolvimento o Ollama substitui o OpenRouter, sem custo de tokens. A referência de hardware do projeto é uma GPU de 32 GB de VRAM; o `llama3.1:8b` cabe inteiro na VRAM. Sem os modelos instalados, o chat responde erro.

## 8. Vídeo da telemedicina (Jitsi próprio)

```bash
python infra/jitsi/configurar.py                 # gera infra/jitsi/.env (https://localhost:8443)
(cd infra/jitsi && docker compose up -d)         # 4 serviços
python infra/jitsi/apontar_backend.py            # grava endereço e segredo no backend/.env
```

Reinicie o backend. O certificado local é autoassinado: abra `https://localhost:8443` uma vez em cada navegador e aceite o aviso, senão o vídeo embutido fica em branco. Sem o Jitsi próprio vale o `meet.jit.si`, só para demonstração. Mais em `infra/jitsi/README.md`.

## 9. Observabilidade (opcional)

```bash
# Prometheus + Grafana (Grafana em http://localhost:3000, Prometheus em http://localhost:9090)
python infra/observabilidade/configurar.py --aplicar-banco --apontar-backend
(cd infra/observabilidade && docker compose up -d)

# GlitchTip (erros, http://localhost:8020)
python infra/glitchtip/configurar.py
(cd infra/glitchtip && docker compose up -d)
python infra/glitchtip/configurar.py --preparar --apontar-backend
```

O `--apontar-backend` grava `METRICS_TOKEN` (ou o DSN do GlitchTip) no `backend/.env`; reinicie o backend e o worker depois. A senha do Grafana e do administrador do GlitchTip ficam nos `.env` gerados em cada pasta de `infra/`. Veja [Observabilidade](../arquitetura/observabilidade.md).

## 10. Links locais

| Serviço | URL |
|---|---|
| API (docs) | `http://localhost:8100/docs` |
| Portal | `http://localhost:4200` |
| Painel | `http://localhost:4201` |
| Qdrant | `http://localhost:6333/dashboard` |
| Ollama | `http://localhost:11434` |
| Grafana, Prometheus, GlitchTip | portas 3000, 9090 e 8020 |
| Jitsi | `https://localhost:8443` |

A coleção do Postman está em `postman/MedBot-API.postman_collection.json`, com o ambiente `postman/MedBot-Local.postman_environment.json`.

## Notas para Windows

- **`uv` fora do PATH no Git Bash.** O `uv` costuma estar instalado e funcionar no PowerShell, mas não no `PATH` do Git Bash. Rode os comandos `uv run ...` no PowerShell ou adicione a pasta do `uv` ao `PATH` do bash.
- **Painel com `--legacy-peer-deps`.** `npm ci` sozinho pode falhar no `frontend-admin`; use `npm ci --legacy-peer-deps`.
- **Docker Desktop instável.** Se um contêiner não responde após reiniciar o Docker, suba de novo com `docker compose up -d` e confira `docker compose ps` antes de investigar o código.
- **Ollama e modelos.** Confirme com `ollama list` que os três modelos estão instalados; é a causa mais comum de erro no chat em máquina nova.
- **Scripts Python de `infra/`.** Rode a partir da raiz do repositório, como nos exemplos acima (`python infra/...`).
