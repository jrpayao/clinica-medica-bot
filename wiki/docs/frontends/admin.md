# Painel administrativo

O `frontend-admin/` é o painel interno da clínica e da plataforma: a mesma aplicação serve a quatro perfis (`ADMIN_GLOBAL`, `ADMIN_ESTABELECIMENTO`, `RECEPCIONISTA`, `MEDICO`), cada um com menu e rotas próprios. Esta página é para quem mantém o código do painel; convenções, build e configuração comuns estão em [Frontends](index.md).

## Estrutura

```text
frontend-admin/src/app/
  app.config.ts, app.routes.ts, app.ts
  core/guards/      authGuard, perfilGuard, alteracoesPendentesGuard
  core/services/    auth-admin, auth.interceptor, tenant.interceptor, perfil, api, toast, vocabulario, dashboard, ...
  core/utils/       jwt, date, pdf-popup, triagem
  shared/shell/     ShellComponent (menu lateral + barra superior)
  shared/components/ confirm-dialog, empty-state, page-header, rota-vazia
  features/         uma pasta por tela
```

A interface usa Angular Material (sidenav, toolbar, dialogs, menus) e Chart.js (gráficos do dashboard). O `app.config.ts` registra o locale `pt-BR` para datas e números, as animações assíncronas e o pré-carregamento de todas as rotas (`PreloadAllModules`).

## Shell e menu por perfil

Todas as telas, exceto login e seleção de unidade, ficam como filhas de `ShellComponent` (`shared/shell/shell.component.ts`). O menu é uma lista fixa `NAV_ITEMS`, e cada item declara em quais **modos** aparece:

| Modo | Quem | Itens do menu |
|---|---|---|
| `global` | `ADMIN_GLOBAL` sem unidade ativa | Dashboard da plataforma, Estabelecimentos, Licenças, Usuários, Billing Global, Auditoria |
| `escopado` | `ADMIN_GLOBAL` dentro de uma unidade | telas da unidade: Dashboard, Recepção, Lista de espera, Relatórios, Agenda, Atendimentos, Clientes, Profissionais, Especialidades, Convênios, Catálogo, Vocabulário, Receituário, Billing IA, Documentos RAG |
| `estabelecimento` | `ADMIN_ESTABELECIMENTO` | as mesmas da unidade, mais Usuários e Minha Licença |
| `recepcao` | `RECEPCIONISTA` | Recepção, Lista de espera, Agenda, Atendimentos, Clientes, Profissionais |
| `profissional` | `MEDICO` | Meu dia, Minha agenda, Meus pacientes |

Os rótulos de Atendimentos, Clientes, Profissionais e Especialidades vêm do **vocabulário** configurado pela unidade (G27): fora do modo global, o shell troca o texto padrão pelo termo da unidade (por exemplo, "Pacientes" em vez de "Clientes"). Ao mudar de unidade o vocabulário é recarregado; no modo plataforma vale o padrão.

### Allowlist por perfil

O menu só esconde itens; quem impede abrir uma tela digitando a URL é o `perfilGuard` (`canActivateChild` do shell), que consulta `core/services/perfil.ts`. Lá há uma lista de rotas liberadas por perfil (primeiro segmento da URL); **perfil ausente da lista não acessa nada**.

| Perfil | Rótulo exibido | Rotas liberadas |
|---|---|---|
| `ADMIN_GLOBAL` | Administrador da plataforma | rotas da unidade + `/platform-dashboard`, `/estabelecimentos`, `/licencas`, `/auditoria` |
| `ADMIN_ESTABELECIMENTO` | Gestor da unidade | rotas da unidade + `/minha-licenca` |
| `RECEPCIONISTA` | Recepção | `/recepcao`, `/fila-espera`, `/agenda`, `/atendimentos`, `/clientes`, `/profissionais` |
| `MEDICO` | Profissional | `/meu-dia`, `/atender`, `/agenda`, `/meus-pacientes` |

Todos os perfis conhecidos também acessam `/recarregar`, uma rota vazia usada para recriar a tela atual. Se o perfil abre uma rota proibida, o guard redireciona para a rota inicial do modo (`/platform-dashboard` para `ADMIN_GLOBAL` sem unidade, `/recepcao` para recepção, `/meu-dia` para médico, `/dashboard` para os demais), com proteção contra laço.

`RECEPCIONISTA` e `MEDICO` são tratados como **somente leitura em cadastros** (`perfilSomenteLeituraDeCadastros`). A segurança real continua no backend (RBAC em cada endpoint); a allowlist é conforto e defesa em profundidade. Veja [Autenticação e papéis](../seguranca/autenticacao.md).

!!! note "Rótulo `ADMIN`"
    `perfil.ts` ainda traz o rótulo "Administrador" para um perfil `ADMIN`, mas esse perfil não consta do tipo `AdminUser.role` nem de nenhuma allowlist: hoje não abriria nenhuma tela.

## Telas (features)

Rotas em `frontend-admin/src/app/app.routes.ts`; cada uma carrega sob demanda.

| Pasta em `features/` | Rota | O que faz |
|---|---|---|
| `auth` | `/login` | login por e-mail e senha; direciona `ADMIN_GLOBAL` à seleção de unidade |
| `selecionar-estabelecimento` | `/selecionar-estabelecimento` | `ADMIN_GLOBAL` escolhe a unidade em que vai operar (ou segue no modo plataforma) |
| `dashboard` | `/dashboard` | indicadores do dia, alertas e custo de IA por modelo (Chart.js) |
| `platform-dashboard` | `/platform-dashboard` | visão consolidada da plataforma, para `ADMIN_GLOBAL` sem unidade |
| `recepcao` | `/recepcao`, `/meu-dia` | fila do dia por etapa; a mesma tela serve ao profissional em `/meu-dia` |
| `atender` | `/atender/:id` | tela de atendimento do profissional (prontuário, vídeo, receita e atestado) |
| `meus-pacientes` | `/meus-pacientes` | pacientes que o profissional já atendeu ou tem agendados na unidade |
| `agenda` | `/agenda` | calendário de slots e consultas, com diálogo de detalhe do slot |
| `atendimentos` | `/atendimentos` | lista de atendimentos com filtros e cancelamento (pergunta quem pediu o cancelamento) |
| `fila-espera` | `/fila-espera` | lista de espera da unidade e remarcações que ainda pedem contato |
| `clientes` | `/clientes` | cadastro de pacientes, com edição em diálogo |
| `profissionais` | `/profissionais` | cadastro de profissionais e vínculos, com diálogo de criação e edição |
| `especialidades` | `/especialidades` | cadastro de especialidades |
| `convenios` | `/convenios` | convênios e planos da unidade (G26) |
| `catalogo` | `/catalogo` | catálogo de serviços da unidade (G27) |
| `vocabulario` | `/vocabulario` | termos do negócio exibidos nos rótulos (G27) |
| `receituario` | `/receituario` | personalização de receitas e atestados: logo, marca-d'água e rodapé |
| `relatorios` | `/relatorios` | ocupação, comparecimento, procura, lista de espera, custo de IA e satisfação |
| `billing` | `/billing`, `/billing/config` | consumo e custo de IA (por unidade para `ADMIN_GLOBAL`) e configuração de limites |
| `documentos` | `/documentos` | documentos do RAG (protocolos clínicos) |
| `licenca` | `/minha-licenca` | licença da própria unidade (`ADMIN_ESTABELECIMENTO`) |
| `licencas` | `/licencas` | gestão das licenças de todas as unidades (`ADMIN_GLOBAL`) |
| `estabelecimentos` | `/estabelecimentos` | cadastro de unidades, incluindo fuso (`ADMIN_GLOBAL`) |
| `usuarios` | `/usuarios` | usuários internos |
| `auditoria` | `/auditoria` | trilha de auditoria da plataforma (`ADMIN_GLOBAL`) |

## Autenticação

Implementada em `core/services/auth-admin.service.ts`, `auth.interceptor.ts` e `tenant.interceptor.ts`.

- **Login.** `POST /auth/login` com e-mail e senha. O perfil e a unidade vêm do payload do JWT (`role`, `estabelecimento_id`), decodificado sem validar assinatura (`core/utils/jwt.ts`). Token ilegível encerra a sessão em vez de virar um perfil padrão. Os tokens ficam em `localStorage` (`admin_token`, `admin_refresh_token`); o modo super admin e o filtro de unidade ficam em `sessionStorage`.
- **`authGuard`.** Sem sessão, vai ao login. Com access token vencido, renova antes de abrir a tela; refresh recusado leva ao login com `?expirada=1`. Falha de rede mantém a sessão.
- **Interceptor de sessão.** Anexa o token e, em 401, renova **uma vez**; chamadas simultâneas compartilham um único `POST /auth/refresh`. Se outra requisição já renovou enquanto esta estava em voo, basta repetir com o token novo. Resultado `sessao_invalida` (400/401/403 no refresh) faz logout; `sem_conexao` mantém a sessão e só propaga o erro, sinalizando `semConexao` ao painel.
- **Reemissão de escopo no refresh.** O refresh token nasce no login e não conhece a unidade escolhida depois. Por isso, se o usuário estava escopado (`ADMIN_GLOBAL` numa unidade ou `MEDICO` em outra unidade), `_renovar` chama em seguida `POST /admin/selecionar-estabelecimento` ou `POST /profissional/selecionar-unidade` para recuperar o escopo. Nada é gravado até os dois passos darem certo.
- **`SEM_INTERCEPTOR_DE_SESSAO`.** A reemissão acima usa o token recém-recebido, ainda não gravado, no cabeçalho explícito. O `HttpContextToken` `SEM_INTERCEPTOR_DE_SESSAO` (`core/services/http-context.ts`) faz o `authInterceptor` ignorar essa chamada: sem isso ela tentaria renovar a sessão enquanto a própria renovação está pendente, esperando por si mesma.
- **Modos do `ADMIN_GLOBAL`.** Pode operar escopado (token com `estabelecimento_id`, via `/admin/selecionar-estabelecimento`), voltar ao modo global (`/admin/modo-global`) ou, no modo global, filtrar por unidade na barra superior. Nesse último caso o `tenantInterceptor` acrescenta o cabeçalho `X-Estabelecimento-ID` em todas as requisições. Ao trocar o filtro, o shell recarrega a tela inicial do modo (passando por `/recarregar`), porque só o dashboard e a agenda reagem à unidade ativa; as outras manteriam dados da unidade anterior.
- **Profissional em várias unidades.** `MEDICO` com vínculo em mais de uma unidade vê um seletor na barra (`GET /profissional/unidades`) e troca com `POST /profissional/selecionar-unidade`.

## Recepção

`/recepcao` (`RecepcaoComponent`, `recepcao.model.ts`) mostra o painel do dia vindo de `GET /recepcao/painel?data=`:

- resumo em contadores (total, a chegar, na recepção, em atendimento, realizados, faltas, cancelados, urgentes) e filtro por etapa (`a_chegar`, `na_recepcao`, `em_atendimento`, `encerrados`);
- cada linha traz paciente (CPF mascarado), profissional, convênio, urgência, canal e modalidade (presencial ou online);
- as **ações** de cada linha (registrar chegada, confirmar, marcar falta, chamar...) são as que a API devolve em `acoes`: a tela não decide a máquina de estados. A mudança é `PATCH /recepcao/atendimentos/{id}/status` com `status_novo`;
- atualiza sozinha a cada 60 s, recalcula o dia a cada carga (para não ficar preso no dia anterior) e avisa quando a última atualização falhou.

`/meu-dia` reutiliza o mesmo componente com `data.modo = 'profissional'`, trocando a base da API para `/profissional` (somente os atendimentos do profissional logado) e acrescentando o resumo de triagem do chat.

## Atendimento do médico

`/atender/:id` (`AtenderComponent`, `atender.model.ts`) concentra o trabalho do profissional, sobre `/profissional/atendimentos/{id}`:

- **Sala.** `GET /sala` traz paciente, triagem, status, ações permitidas, teleconsulta (se online), registro e documentos. Mudança de status via `PATCH /status`.
- **Teleconsulta.** Em atendimento online mostra a sala de vídeo (embutida apenas se a origem estiver em `jitsiOrigens` do `environment`), o estado do paciente (não abriu o link, aceitou o termo, na sala, entrou e saiu) e permite reenviar o link por WhatsApp (`POST /enviar-link`).
- **Registro do atendimento.** Queixa, evolução e conduta com **salvamento automático**: cerca de 1,5 s depois da última digitação, via `PUT /registro`. Se o profissional continua digitando durante o envio, agenda outro. O `alteracoesPendentesGuard` (`canDeactivate`) salva o que estiver pendente ao sair da tela e só pergunta se quer descartar quando o salvamento falha.
- **Receituário e atestado.** `POST /documentos` com receita (lista de medicamento e posologia, validada por `erroDaReceita`) ou atestado (1 a 90 dias, CID opcional). Só é permitido com o atendimento iniciado (`EM_ATENDIMENTO` ou `REALIZADA`). O PDF abre por `GET /documentos/{id}.pdf` (Blob). `core/utils/pdf-popup.ts` abre a janela de forma síncrona dentro do clique, antes de qualquer `await`, porque Safari e Firefox bloqueiam o popup aberto depois de esperar a rede; se for bloqueado, o arquivo é baixado.

A personalização visual dos documentos fica em `/receituario` (logo, marca-d'água, rodapé e PDF de exemplo); o logo também aparece na sala de vídeo da unidade. Veja [Telemedicina](../arquitetura/telemedicina.md).

## Dashboards e relatórios

- `dashboard`: para a unidade. Os cartões levam a `/atendimentos` já filtrado (`irParaConsultas`). Mostra uso de orçamento de IA e alertas, e um gráfico de barras Chart.js com custo (USD) e chamadas por modelo.
- `platform-dashboard`: visão da plataforma para `ADMIN_GLOBAL`.
- `relatorios`: indicadores da unidade. Os gráficos dos relatórios são em HTML e CSS, não em Chart.js (ADR-038).

## Billing

- `/billing` mostra o consumo de IA (`GET /billing/dashboard`) e, para `ADMIN_GLOBAL`, o ranking por unidade (`GET /billing/por-estabelecimento`) com filtro de unidade. O menu mostra "Billing Global" no modo global e "Billing IA" dentro de uma unidade.
- `/billing/config` edita `daily_limit_usd`, `monthly_limit_usd` e `alert_threshold` (`GET` e `PATCH /billing/config`). Os limites são da plataforma: só `ADMIN_GLOBAL` salva; os outros perfis veem o formulário desabilitado (o backend responde 403 de qualquer forma).

O modelo de custo e a regra de que toda chamada de IA passa pelo billing estão em [IA, chat e triagem](../arquitetura/ia.md).

## Testes

Specs unitários cobrem guards, interceptor, serviço de autenticação, perfil, JWT, utilitários de PDF e triagem, e os modelos de recepção, atendimento, fila de espera, receituário e relatórios. Há também um teste E2E em `frontend-admin/e2e/` (Playwright). Veja [Testes](../operacao/testes.md).
