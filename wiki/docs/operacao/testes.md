# Testes

Como rodar e escrever testes no MedBot: o backend usa pytest contra o banco real de desenvolvimento com rollback, os frontends usam Vitest e há um teste de ponta a ponta com Playwright no painel. A página é para quem desenvolve; a política de TDD vem da CONSTITUTION e do `CLAUDE.md`.

## Backend (pytest)

```bash
cd backend
uv run pytest tests/ -q                    # tudo
uv run pytest tests/unit -q                # só unitários
uv run pytest tests/integration -q         # só integração
uv run pytest tests/unit/test_recepcao.py  # um arquivo
```

Pré-requisito: a infraestrutura de [Ambiente local](ambiente-local.md) no ar (PostgreSQL e Redis) e o schema migrado (`uv run alembic upgrade head`). No Windows com Git Bash o `uv` pode não estar no PATH; use o PowerShell.

### Configuração

Em `backend/pyproject.toml`: `asyncio_mode = "auto"` e `testpaths = ["tests"]`. Por regra da CONSTITUTION, **nunca** use `@pytest.mark.asyncio`: toda função `async def test_...` já roda no loop. Dependências de teste: `pytest`, `pytest-asyncio`, `httpx` e `ruff` (linha de 100 colunas, regras E, F, I, N e W).

### Organização

| Pasta | Conteúdo |
|---|---|
| `backend/tests/unit/` | serviços, modelos, máquina de estados, prompts, triagem, billing, isolamento de módulos |
| `backend/tests/integration/` | endpoints HTTP e WebSocket: autenticação, autorização por papel, isolamento entre unidades, chat público, webhook de WhatsApp, reserva atômica, telemedicina, login do paciente |
| `backend/tests/test_health.py` | verificação de saúde |
| `backend/tests/fabrica.py` | fábrica de dados e dublês |
| `backend/tests/conftest.py` | fixtures |

### Banco real com rollback

Os testes **usam o banco de desenvolvimento** (`settings.database_url`), não um banco descartável. O isolamento vem da fixture `db_session` (`conftest.py`): abre uma conexão, inicia uma transação, entrega uma sessão presa a ela e faz **rollback** no fim do teste, então nada fica gravado. A fixture `async_client` é um `httpx.AsyncClient` sobre a aplicação com `get_db` substituído por essa sessão.

Consequências práticas:

- o banco de desenvolvimento precisa estar migrado e acessível; testes em paralelo na mesma base não são o padrão;
- o banco tem dados de demonstração (seed). Por isso os jobs rodam só nas unidades criadas pelo próprio teste, via `nas_unidades_do_teste` em `fabrica.py`, para não alcançar os dados da demonstração.

### Fábrica de dados (`tests/fabrica.py`)

Funções assíncronas que criam registros válidos com valores únicos (CNPJ, slug, CPF com dígitos verificadores corretos), sempre via `db_session` e sem `commit`:

| Função | Cria |
|---|---|
| `criar_estabelecimento` | unidade com licença `pro` ativa (e a registra em `UNIDADES_DO_TESTE`) |
| `criar_especialidade`, `criar_profissional` | especialidade e profissional vinculado à unidade |
| `criar_convenio`, `criar_cliente` | convênio e paciente |
| `criar_slot`, `criar_atendimento` | horário e atendimento (com status e modalidade parametrizáveis) |
| `cabecalho(est, role, ...)` | cabeçalho `Authorization` com JWT de um usuário da unidade, para chamadas HTTP |
| `cpf_valido()` | CPF sintético válido |
| `Caixa` | coleta mensagens (WhatsApp ou e-mail) no lugar do provedor real |

### Dublês de Redis

- `RedisFalso` (em `fabrica.py`) implementa em memória o subconjunto de Redis usado pelos serviços (`get`, `set` com `ex` e `nx` e demais operações de chave e pipeline).
- Há dois `autouse`: `_cache_em_memoria` troca o cliente de cache por um `RedisFalso` novo por teste, e `_redis_de_acesso_em_memoria` faz o mesmo para a checagem de revogação de token (`get_redis`), substituindo a dependência na aplicação. Assim, nada do Redis de desenvolvimento vaza entre testes e não há conexão presa a outro event loop.
- A fixture `redis_client` entrega um `AsyncMock` com pipeline (`com_pipeline`) para testes unitários.

### Isolamento do ambiente

O `conftest.py` ainda garante, por `autouse`, que os testes não dependam da máquina:

- `SENTRY_DSN` e `METRICS_TOKEN` são esvaziados antes de importar a aplicação (sem envio de erros ao GlitchTip local nem exigência de token no `/metrics`);
- o resumo de triagem por IA levanta erro propositalmente (`IA desligada nos testes`): **nenhum teste chama modelo de verdade**;
- `JITSI_*` e `PORTAL_URL` voltam a valores fixos, para não depender do `.env`.

## Frontends (Vitest)

```bash
cd frontend-portal && npm test    # ng test --no-watch
cd frontend-admin  && npm test    # idem
npm run test:watch                # modo contínuo (ng test)
```

Os dois apps usam Vitest com `@analogjs/vitest-angular` e ambiente `jsdom` (`vite.config.ts`, `include: ['src/**/*.spec.ts']`). O painel carrega `src/test-setup.ts`. Os specs ficam ao lado do código e cobrem principalmente a **lógica fora dos componentes**: guards, interceptors, serviços de autenticação, utilitários e os arquivos `*.model.ts`; há specs de componente para chat, autenticação, agendamentos, recepção, receituário e configuração de billing. Karma e Jasmine são proibidos pela CONSTITUTION.

## Ponta a ponta (Playwright)

O painel traz `@playwright/test` e `frontend-admin/playwright.config.ts`: `testDir: ./e2e`, um worker, sem paralelismo, `baseURL` `http://localhost:4201`, locale `pt-BR`, com trace, captura de tela e vídeo sempre ligados e relatório HTML em `playwright-report`. Hoje existe um spec, `frontend-admin/e2e/admin-global-toolbar.spec.ts`, que exercita o `ADMIN_GLOBAL` (login, modo global e filtro de unidade na barra superior).

Para rodar é preciso ter backend, banco semeado (`scripts/seed.py`) e o painel em `ng serve --port 4201` no ar:

```bash
cd frontend-admin && npx playwright test
```

!!! warning "Atenção"
    O spec E2E faz login com o usuário `ADMIN_GLOBAL` do seed, cujas credenciais estão escritas no próprio arquivo de teste. Mantenha essa base só em desenvolvimento.

O portal não tem E2E. Em `tools/video/` há scripts Playwright que **gravam** vídeos explicativos e sondas do Jitsi e do Grafana (`sonda-jitsi.mjs`, `sonda-jitsi-marca.mjs`, `sonda-grafana.mjs`); servem de conferência manual e demonstração, não fazem parte da suíte automática. O script `backend/scripts/testar_jornada.py` também percorre a jornada contra uma API no ar.

## Política de TDD

Do `CLAUDE.md` e da CONSTITUTION:

1. **Teste vermelho antes do código** (o `TASK.md` e o `CLAUDE.md` chamam esse passo de TDAD): cada task lista o seu critério de teste.
2. Implementar o mínimo para ficar verde.
3. Refatorar com a suíte verde.
4. Só marcar a task como concluída com os testes passando.

Exceção declarada: tasks de infraestrutura que se verificam por outro meio (por exemplo `docker build` ou o painel do CapRover), marcadas "TDAD: não se aplica".

O histórico do projeto registra casos em que a regra foi quebrada e consertada depois (ADR-037, sobre uma sessão de depuração de demonstração feita sem spec nem teste); a consequência foi exigir spec aprovada antes de mexer no `chat_service.py`. Mais em [Desenvolvimento](../desenvolvimento/index.md).

!!! warning "Divergência"
    O `CLAUDE.md` cita uma etapa "Builder-Verifier (ver CONSTITUTION.md)", mas a CONSTITUTION não a descreve. Na prática, a verificação por task é o critério de teste do `TASK.md` e a revisão antes de fechar a branch.
