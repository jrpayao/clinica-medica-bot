# Desenvolvimento

Esta página explica como o MedBot é desenvolvido: a metodologia SDD (Spec-Driven Development), as convenções de código e de documentação, o fluxo de branches e como acrescentar uma funcionalidade. É para quem vai contribuir com o código. As decisões técnicas registradas estão em [Decisões técnicas (ADRs)](decisoes.md).

## Metodologia: SDD

O projeto segue o padrão SDD (Automaxia v2.0): nenhuma funcionalidade nasce no código, ela nasce nos documentos da raiz do repositório e o código as obedece.

| Artefato | Arquivo | Papel |
|---|---|---|
| Constituição | `CONSTITUTION.md` | regras invioláveis, stack fixada, glossário; **congelada**: mudar exige aprovação explícita do responsável técnico |
| Especificação | `SPEC-MEDBOT.md` | requisitos funcionais no formato GEARS |
| Plano técnico | `PLAN.md` | arquitetura, modelo de dados, contratos de API |
| Tasks | `TASK.md` | tarefas atômicas, agrupadas em grupos (G0, G1, ...) com status e progresso |
| ADRs | `docs/decisoes-tecnicas.md` | decisões não previstas no plano, uma por seção |
| Planos de execução | `docs/superpowers/plans/` e `docs/superpowers/specs/` | desenho e plano passo a passo de funcionalidades maiores (G22, G25, G26, G27) |

Ordem de leitura antes de agir (do `CLAUDE.md`): CONSTITUTION, PLAN e TASK; depois a seção do SPEC correspondente à task. Em caso de ambiguidade: SPEC primeiro; se não resolver, perguntar; e registrar o resultado como ADR.

!!! note "Sem OpenSpec neste repositório"
    As instruções globais do autor preveem OpenSpec (`openspec/changes/`) para projetos novos, mas o MedBot é anterior a isso e não tem a pasta `openspec/`; aqui o equivalente são os artefatos SDD acima. A wiki está em `wiki/` (publicada pelo workflow `.github/workflows/wiki.yml`).

### Ciclo por task

1. Ler a task no `TASK.md` (dependências, arquivos, ação, critério de verificação).
2. **TDD:** escrever os testes que falham (o projeto chama o passo de TDAD).
3. Implementar o mínimo para ficar verde.
4. Revisar o diff (ver abaixo) e rodar a suíte.
5. Marcar a task como concluída no `TASK.md` (e o painel de progresso no `CLAUDE.md`).
6. Resumo pós-task.

Revisões: o projeto usa as habilidades do plugin Superpowers (`superpowers:subagent-driven-development` ou `superpowers:executing-plans` para executar um plano, `superpowers:systematic-debugging` para bugs e `superpowers:finishing-a-development-branch` para fechar a branch). A ADR-019 registra uma passada de `/simplify` nos frontends antes do deploy, e o `TASK.md` tem grupos inteiros de revisão (G13 e G28, por exemplo).

!!! warning "Divergência"
    O `CLAUDE.md` cita uma etapa "Builder-Verifier (ver CONSTITUTION.md)", que a CONSTITUTION não descreve. O `TASK.md` também registra uma revisão (2026-11-19) em que tasks marcadas como concluídas não tinham código em nenhuma branch e foram reabertas: o status do `TASK.md` deve ser conferido contra o código.

## Regras inegociáveis

Resumo da CONSTITUTION; o texto completo manda.

**Backend**

- Python 3.12, FastAPI, type hints obrigatórios em tudo.
- **`uv`** como gerenciador, nunca `pip`.
- **`lifespan`** (`@asynccontextmanager`), nunca `@app.on_event`.
- **SQLAlchemy 2.0** com `Mapped[]` e `mapped_column()`, nunca a sintaxe 1.x; toda query é `async` com `AsyncSession`.
- **Alembic** para toda mudança de schema, nunca `create_all()`.
- `Depends()` para injeção; nada de instanciar service dentro do handler.
- **`structlog`**, nunca `print()`.
- `asyncio_mode = "auto"` no pytest, nunca `@pytest.mark.asyncio`.
- Lógica de negócio no service, não no handler; credenciais só via `pydantic-settings` e `.env`.

**Frontend**

- `standalone: true`, `OnPush`, detecção de mudanças zoneless, estado com Signals, Vitest, `strict: true`, `@use` no SCSS (ver [Frontends](../frontends/index.md)).

**IA**

- Toda chamada de LLM passa pelo `billing_service` (tokens e custo em `token_usage`) e pelo roteador de modelos; nunca direto ao provedor.
- **Emergência tem prioridade absoluta:** detectada, mostra o SAMU (192) e **bloqueia o agendamento** (ver [Emergência](../seguranca/emergencia.md)).
- RAG é contexto, não resposta: trechos de protocolos nunca vão crus ao paciente.

**Segurança**

- JWT obrigatório em rota protegida e RBAC em todo endpoint interno.
- CPF sempre mascarado em logs, respostas e qualquer saída externa (ver [LGPD](../seguranca/lgpd.md)).
- Nenhuma chave de API no frontend; credenciais nunca em arquivo versionado.
- Limites de taxa: código de acesso do paciente e mensagens do chat por sessão.

**Arquitetura**

- API-first; dois frontends separados; PostgreSQL (nunca SQLite), Qdrant para RAG, Evolution API para WhatsApp, Celery com Redis para jobs longos (nunca `BackgroundTasks`).

## Convenções

| Tema | Convenção |
|---|---|
| Código e identificadores | inglês para infraestrutura (tabelas, colunas, variáveis de ambiente); métodos de negócio em português (`agendar`, `cancelar`, `buscar_disponibilidade`); CRUD de frontend em português (`listar`, `criar`, `atualizar`, `desativar`) |
| Mensagens de commit | inglês, no imperativo, curtas (por exemplo "Add risk triage service, open-case unique index and single consent"); prefixos `feat(...)` e `fix(...)` também aparecem no histórico |
| Documentação e comentários | pt-BR |
| Migrações | uma revisão Alembic por mudança de schema, em `backend/alembic/versions/` |
| Lint | `ruff` (linha de 100 colunas, regras E, F, I, N, W) |
| Variáveis de ambiente | toda chave nova entra em `backend/app/core/config.py` **e** em `backend/.env.example` |
| Logs | `structlog` com eventos nomeados e dados pessoais mascarados |

## Branches e entrega

O histórico mostra uma branch por grupo ou por tema, a partir de `main`: `feature/g15-diferenciais`, `feature/g25-refatoracao-agnostica`, `feature/g26-convenios`, `feature/g27-vocabulario`, `feature/telemedicina`, `feature/observabilidade-cache`, `feature/evs-saude-digital` e `fix/hardening-seguranca`. Commits pequenos, no imperativo; ao terminar, a branch é integrada em `main` depois de testes verdes e revisão. A branch `docs/wiki` publica esta documentação.

## Como acrescentar uma funcionalidade

1. **Entenda o pedido** e confira se já existe no `SPEC-MEDBOT.md` e no `TASK.md`. Se for novo, converse e escreva o desenho antes (os planos em `docs/superpowers/` mostram o formato: especificação de desenho e plano de execução).
2. **Registre o que mudou** na spec e no `PLAN.md` (contratos de API, modelo de dados) e crie as tasks no `TASK.md` com dependências, arquivos e critério de verificação. Decisão técnica não prevista vira ADR em `docs/decisoes-tecnicas.md` (nunca edite ADRs antigas; acrescente uma nova).
3. **Crie a branch** a partir de `main`.
4. **Banco:** altere o modelo em `backend/app/models/` (SQLAlchemy 2.0) e gere a migração com Alembic (`uv run alembic revision --autogenerate -m "..."`); revise o arquivo gerado e aplique com `uv run alembic upgrade head`.
5. **Testes primeiro:** escreva testes unitários do service e de integração do endpoint em `backend/tests/` (veja [Testes](../operacao/testes.md); use `tests/fabrica.py`).
6. **Implemente** em camadas: model, schema Pydantic, service (regra de negócio), endpoint fino com `Depends()` e autorização por papel; registre o router em `backend/app/api/v1/router.py`. Em dados de unidade, aplique sempre o filtro de `estabelecimento_id` (ver [Isolamento](../seguranca/isolamento.md)).
7. **Frontend:** componente standalone com `OnPush`, estado em signals, regra pura em `*.model.ts` com spec; no painel, inclua a rota em `app.routes.ts`, o item em `NAV_ITEMS` do shell e a rota na allowlist de `core/services/perfil.ts`.
8. **Configuração nova:** documente em `.env.example` e, se afetar produção, no `docs/deploy-configuracao.md`.
9. **Verifique:** `uv run pytest tests/ -q`, `npm test` nos frontends tocados e teste manual no ambiente local.
10. **Feche:** atualize `TASK.md` e `CLAUDE.md`, revise o diff e integre.

Para documentar na wiki, escreva em `wiki/docs/` seguindo `wiki/GUIA-DE-ESCRITA.md` (pt-BR, afirmações vindas do código, nunca segredos).
