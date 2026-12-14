# Frontends

O MedBot tem dois aplicativos Angular 21 independentes: o **portal do paciente** (`frontend-portal/`) e o **painel administrativo** (`frontend-admin/`). Esta página reúne o que os dois têm em comum (convenções, configuração em tempo de execução, build); os detalhes de cada um estão em [Portal do paciente](portal.md) e [Painel administrativo](admin.md).

## Por que dois apps

A separação é uma decisão irreversível da CONSTITUTION (ADR-002): o portal fica exposto à internet e o painel atende só a equipe da clínica, com superfícies de ataque, ciclos de release e bundles distintos. O custo aceito é que código compartilhado é duplicado, não publicado como biblioteca.

| | Portal | Painel |
|---|---|---|
| Pasta | `frontend-portal/` | `frontend-admin/` |
| Quem usa | paciente (sem cadastro prévio no app) | `ADMIN_GLOBAL`, `ADMIN_ESTABELECIMENTO`, `RECEPCIONISTA`, `MEDICO` |
| Login | CPF + código enviado por WhatsApp | e-mail + senha |
| Porta em dev | 4200 | 4201 |
| UI | HTML/SCSS próprios | Angular Material + Chart.js |
| PWA | sim (`public/sw.js`, manifest) | não |
| Configuração em runtime | `public/config.json` | só `environment.prod.ts` (build) |

## Convenções comuns

Valem para os dois apps e vêm da CONSTITUTION (seção Frontend):

- componentes `standalone: true`, sem `@NgModule`;
- `ChangeDetectionStrategy.OnPush` em todos os componentes e `provideZonelessChangeDetection()` em `app.config.ts`;
- estado local com `signal()`, `computed()` e `effect()`; serviços `providedIn: 'root'` expõem sinais;
- rotas com `loadComponent` (carregamento sob demanda por tela);
- `HttpClient` com `withFetch()` e interceptors funcionais (`withInterceptors`);
- testes com Vitest (via `@analogjs/vitest-angular`, ambiente `jsdom`), nunca Karma/Jasmine;
- `strict: true` no TypeScript e `@use` (não `@import`) no SCSS;
- textos de interface em pt-BR; identificadores de código em inglês ou português de domínio conforme o resto do repositório (métodos de negócio em português, como `solicitarSms`, `renovar`).

Cada app tem uma camada `core/` (serviços de API, autenticação, guards, interceptors, utilitários) e uma pasta `features/` com uma subpasta por tela. Lógica pura de tela (regras, rótulos, validações) fica em arquivos `*.model.ts` ao lado do componente, o que permite testá-la sem montar o componente (por exemplo `recepcao.model.ts`, `atender.model.ts`, `teleconsulta.model.ts`).

## Ambientes e configuração

Os dois apps têm `src/app/environments/environment.ts` (desenvolvimento) e `environment.prod.ts`; o `angular.json` troca um pelo outro no build de produção (`fileReplacements`).

| Campo | Desenvolvimento | Produção (padrão) |
|---|---|---|
| `apiUrl` | `http://localhost:8100/v1` | `/v1` (mesma origem, via proxy reverso) |
| `wsUrl` (só portal) | `ws://localhost:8100/v1/chat/ws` | `/v1/chat/ws` |
| `estabelecimentoId` (só portal) | `1` | `1` |
| Hosts do Jitsi | portal: `jitsiHosts` com `localhost:8443` e `meet.jit.si`; painel: `jitsiOrigens` com as mesmas origens em https | `meet.jit.si` nos dois |

### Configuração em tempo de execução (portal)

O portal lê `/config.json` ao iniciar (`provideAppInitializer` chama `carregarConfig()` em `frontend-portal/src/app/core/config/app-config.ts`) e sobrescreve só os campos válidos: `apiUrl`, `wsUrl`, `estabelecimentoId` (inteiro) e `jitsiHosts` (lista de strings não vazias). O arquivo é entregue como `{}`; se faltar ou estiver ilegível, valem os valores do `environment`. Assim o mesmo build serve qualquer unidade ou ambiente sem recompilar. Uma `wsUrl` relativa vira `ws://` ou `wss://` conforme o protocolo da página.

O painel **não** tem esse mecanismo: `apiUrl` e `jitsiOrigens` são fixados na compilação. Trocar o host do Jitsi no painel exige novo build (ver [Deploy](../operacao/deploy.md)).

!!! warning "Divergência"
    O CLAUDE.md e o PLAN descrevem o portal como "acesso por CPF+SMS". No código o código de acesso é enviado por **WhatsApp**; os endpoints continuam com o nome `/auth/sms/request` e `/auth/sms/verify`, e os métodos do `AuthService` se chamam `solicitarSms` e `verificarSms`.

## Build e execução

```bash
# portal
cd frontend-portal && npm ci && npm start          # ng serve, porta 4200
npm run build                                      # produção, saída em dist/
npm test                                           # ng test --no-watch (Vitest)

# painel
cd frontend-admin && npm ci --legacy-peer-deps && npm start   # ng serve --port 4201
npm run build
npm test
```

Notas:

- O painel precisa de `npm ci --legacy-peer-deps`; sem a flag a instalação pode falhar por conflito de peer dependencies.
- O build de produção do portal tem orçamento de 500 kB (aviso) e 1 MB (erro) para o bundle inicial e 4 kB/8 kB por estilo de componente.
- Em produção cada app é servido como arquivos estáticos por Nginx atrás do CapRover, com proxy de `/v1` (incluindo upgrade de WebSocket em `/v1/chat/ws`) para a API. Os Dockerfiles dos frontends ainda não existem (task T47, ver [Deploy](../operacao/deploy.md)).
- Os testes de cada app estão descritos em [Testes](../operacao/testes.md).

## Comunicação com o backend

Todas as chamadas REST passam por um `ApiService` fino (`get`, `post`, `patch`, `delete`; o painel acrescenta `put` e `getBlob` para PDFs) que prefixa `apiUrl`. A autenticação é por JWT em `Authorization: Bearer`, com refresh token. O desenho de papéis e escopo por unidade está em [Autenticação e papéis](../seguranca/autenticacao.md) e [Isolamento entre unidades](../seguranca/isolamento.md); o contrato dos endpoints, em [API](../api/index.md).
